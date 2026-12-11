"""ASUS headsets over hidraw: the port of app/Peripherals/Headset (AsusHeadset.cs, AsusHeadsetSettings.cs and
Models/*.cs): ROG Delta II (and KJP), Pelta, Clavis, Delta S, Cetra RGB, Cetra SpeedNova and Strix Go 2.4, from
upstream's source. None has been tried on a real headset here yet.

Protocol (upstream): 64-byte reports with id 0xCC on the headset's vendor HID interface. Some headsets (the ROG
Delta S's control interface, the Delta S Wireless receiver) have 64-byte reports without a report id instead:
Windows then drops the 0xCC that sits in the report-id slot, so the command starts one byte earlier on the wire;
here the 0xCC becomes hidraw's 0 for "no report id" (and answers get the 0 back in front, so indices stay the
same). Every command is echoed
back (bytes 1-2 match the command); FF AA at bytes 1-2 or 5-6 is the firmware refusing it. Upstream ignores every
answer of a Delta S sequence, so a refused command is recorded (for diagnostics) and the sequence goes on, as on
Windows; only silence stops it. The Delta S has no readable state, so its lighting and noise cancellation settings
live in the config, as upstream keeps them.

Each earcup's LEDs sit behind their own controller (0xCC, 0xCE) on an I2C bridge: a lighting change pauses the
bus, writes the LED colours (R, B, G order) and the effect to both controllers, commits with 55 then AA and
resumes the bus. One change is up to 40 request/answer pairs, so the first one that gets no answer stops the
change instead of waiting out every timeout."""
from __future__ import annotations

import logging
import os
import threading
import time
from collections import deque
from enum import IntEnum

from ... import hid
from .channel import Channel, ChannelTimeout

log = logging.getLogger("ghelper")

Color = tuple[int, int, int]
BLACK: Color = (0, 0, 0)
RED: Color = (255, 0, 0)


class LightMode(IntEnum):
    """HeadsetLightingMode."""
    OFF = 0
    STATIC = 1
    BREATHING = 2
    STROBING = 3
    COLOR_CYCLE = 4
    RAINBOW = 5
    MQA = 6
    MUSIC = 7


MODE_NAMES = {LightMode.OFF: "Off", LightMode.STATIC: "Static", LightMode.BREATHING: "Breathe",
              LightMode.STROBING: "Strobe", LightMode.COLOR_CYCLE: "Color Cycle", LightMode.RAINBOW: "Rainbow",
              LightMode.MQA: "MQA Indicator", LightMode.MUSIC: "Music"}
NC_LEVELS = ["Low", "Medium", "High"]
EQ_BANDS = 10
EQ_LABELS = ["32", "64", "125", "250", "500", "1K", "2K", "4K", "8K", "16K"]
MIC_TYPES = ["Boom", "Inline", "External"]
VOICE_PROMPTS = [(1, "English"), (2, "Chinese"), (0, "Prompt sound")]      # value sent, label
ANC_MODES = ["Off", "On", "Ambient"]
ANC_LEVELS = ["Auto", "Low", "Medium", "High"]
DEFAULT_EQ_PRESETS: tuple[tuple[str, tuple[int, ...]], ...] = (
    ("Default", (50, 50, 50, 50, 50, 50, 50, 50, 50, 50)),
    ("Classic", (50, 50, 100, 100, 50, 50, 50, 50, 66, 66)),
    ("Hip hop", (50, 50, 90, 58, 40, 40, 50, 50, 82, 82)),
    ("Jazz", (50, 50, 50, 74, 74, 74, 50, 66, 82, 82)),
    ("Metal", (50, 50, 50, 50, 50, 50, 74, 50, 74, 58)),
    ("Rock", (50, 50, 66, 74, 40, 40, 50, 50, 82, 82)),
    ("Techno", (50, 50, 82, 40, 40, 32, 50, 50, 90, 90)),
    ("Vocal", (50, 50, 66, 58, 50, 50, 50, 50, 32, 8)),
)
PELTA_EQ_PRESETS: tuple[tuple[str, tuple[int, ...]], ...] = (
    ("Default", (12, 12, 12, 12, 12, 12, 12, 12, 12, 12)),
    ("Classic", (12, 12, 16, 16, 12, 12, 12, 12, 14, 14)),
    ("Hip hop", (11, 16, 17, 13, 12, 12, 12, 12, 16, 16)),
    ("Jazz", (12, 12, 12, 15, 15, 15, 12, 14, 16, 16)),
    ("Metal", (10, 12, 12, 12, 12, 12, 15, 12, 15, 13)),
    ("Rock", (11, 13, 14, 15, 11, 11, 12, 12, 16, 16)),
    ("Techno", (10, 13, 16, 11, 11, 10, 12, 12, 16, 16)),
    ("Vocal", (10, 12, 14, 13, 12, 12, 12, 12, 10, 7)),
    ("Communication", (2, 10, 10, 11, 13, 14, 14, 13, 8, 9)),
    ("Immersive", (14, 14, 15, 14, 12, 13, 13, 14, 13, 13)),
    ("Movie", (15, 16, 15, 13, 11, 14, 14, 14, 11, 11)),
    ("Music", (14, 14, 14, 12, 11, 12, 13, 14, 14, 13)),
    ("CS2", (12, 12, 12, 15, 12, 13, 14, 18, 13, 13)),
    ("FPS", (0, 8, 10, 9, 12, 13, 15, 15, 10, 10)),
)
CUSTOM_PRESETS = 3
# laptop Aura mode -> headset effect (SyncFromLaptopAura); anything else is Static
AURA_TO_HEADSET = {1: LightMode.BREATHING, 2: LightMode.COLOR_CYCLE, 3: LightMode.RAINBOW, 10: LightMode.STROBING}


class HeadsetError(RuntimeError):
    """A request got no answer (or no echo of its command)."""


def argb(color: Color) -> int:
    """Color.ToArgb() as upstream stores it in the config (a signed 32-bit int)."""
    r, g, b = color
    v = (0xFF << 24) | (r << 16) | (g << 8) | b
    return v - (1 << 32)


def hexs(b: bytes) -> str:
    return "-".join(f"{x:02X}" for x in b)


class AsusHeadset:
    """AsusHeadset: the transport and the settings every model shares; its defaults are the ROG Delta II's
    (battery, lighting, equalizer, sidetone, noise reduction, voice prompts, power settings). Models override the
    capabilities (has_*) and what their firmware does differently."""
    name = "ASUS headset"
    pid = 0
    report_id = 0xCC
    packet_size = 64
    timeout = 2.0                       # USBTimeout 2000 ms
    write_only = False                  # Cetra RGB: nothing answers, every packet is just written
    modes: tuple[LightMode, ...] = (LightMode.STATIC, LightMode.BREATHING, LightMode.STROBING,
                                    LightMode.COLOR_CYCLE, LightMode.RAINBOW)
    battery_headset = True              # HasBattery
    has_rgb = True
    has_brightness = True
    has_equalizer = True
    max_eq_gain = 100
    eq_presets: tuple[tuple[str, tuple[int, ...]], ...] = DEFAULT_EQ_PRESETS
    has_sidetone = True
    max_sidetone = 20
    has_noise_reduction = True
    has_noise_level = True
    has_mic_type = False
    has_voice_prompt = True
    has_anc = False
    has_dirac = False
    has_low_battery_warning = True
    sleep_timers: tuple[int, ...] = (2, 3, 5, 10, 15, 0)
    has_reset = True

    @classmethod
    def fits(cls, dev) -> bool:
        """FindVendorDevice: the node that takes packet_size output reports, with the report id or without one
        (GetMaxOutputReportLength >= packet_size either way). The report descriptor's first usage page is often
        Consumer Control on headsets, so the output report decides: only the control interface has one this big."""
        return has_numbered_report(cls, dev) or dev.reports.output.get(0, 0) >= cls.packet_size

    def __init__(self, dev: hid.Device, cfg: dict | None = None, save=None):
        self.dev = dev
        self.cfg = cfg if cfg is not None else {}
        self._save = save or (lambda: None)
        self.numbered = has_numbered_report(type(self), dev)
        self.framing: str | None = None        # without a report id: DROP or KEEP, once the headset answered
        if self.write_only and not self.numbered:
            self.framing = self.DROP               # nothing answers to tell: 0xCC dropped, as most headsets take it
        self.channel = (Channel(dev, self.report_id, self.packet_size, timeout=self.timeout) if self.numbered else
                        Channel(dev, 0, self.packet_size + 1, timeout=self.timeout))
        self.lock = threading.RLock()          # one request/answer at a time
        self.op_lock = threading.RLock()       # one whole change at a time (window, Aura sync, music)
        self.ready = False
        self.battery = -1
        self.charging = False
        self.mode = LightMode.STATIC
        self.effect = LightMode.STATIC
        self.brightness = 100
        self.color: Color = RED
        self.eq_enabled = False
        self.eq_gains: list[int] = [0] * EQ_BANDS
        self.sidetone_enabled = False
        self.sidetone = 0
        self.nc_enabled = False
        self.nc_level = 0
        self.mic_type = 0
        self.voice_prompt = 0
        self.anc_mode = -1
        self.anc_level = -1
        self.adaptive_anc = False
        self.dirac = False
        self.sleep_timer = 0
        self.low_battery_warning = 0
        self.low_battery_prompt = True
        self.open_error = ""
        self.last_echo: bool | None = None          # did the last request get its echo (diagnostics)
        self.trace: deque[str] = deque(maxlen=100)  # last requests and answers (diagnostics): one whole change
        self.refused: deque[str] = deque(maxlen=8)   # commands the firmware answered with FF AA
        self.on_change = None
        self._music: threading.Thread | None = None
        self._music_stop = threading.Event()
        self._capture = None

    # ---------------------------------------------------------------- identity
    @property
    def path(self) -> str:
        return self.dev.node

    @property
    def key(self):
        return (type(self).__name__, self.dev.node)

    def has_battery(self) -> bool:
        return self.battery_headset

    @property
    def has_power_settings(self) -> bool:
        return self.battery_headset

    def battery_text(self) -> str:
        return f"{self.battery}%"

    def _cfg_key(self, what: str) -> str:
        return f"headset_{what}_{type(self).__name__}"

    def _set(self, what: str, value):
        self.cfg[self._cfg_key(what)] = value
        self._save()

    def _cfg_int(self, what: str, default: int) -> int:
        try:
            return int(self.cfg.get(self._cfg_key(what), default))
        except (TypeError, ValueError):
            return default

    def ask(self, *cmd: int) -> bytes | None:
        """A read (WriteForResponse whose answer is used): None when the firmware refuses it (FF AA), as upstream's
        null. No answer at all raises HeadsetError, so a headset that stopped answering stops the whole sequence
        at once instead of waiting out every read."""
        resp = self.write_for_response(bytes([self.report_id, *cmd]))
        if len(resp) < 7 or b"\xff\xaa" in (resp[1:3], resp[5:7]):
            return None
        return resp

    def send(self, *cmd: int):
        self.write_for_response(bytes([self.report_id, *cmd]))

    # ---------------------------------------------------------------- transport
    # Without a report id, which of two framings the headset takes isn't known from Windows G-Helper's source: the
    # 0xCC in the report-id slot dropped (as Windows drops a report-id byte; the Delta S Wireless's receiver works
    # so), or kept as the first byte of the 64. The first exchange tries the first and, when nothing answers, the
    # second; the one that answers is kept (self.framing).
    DROP, KEEP = "0xCC dropped", "0xCC kept"

    def _wire(self, packet: bytes, framing: str | None = None) -> bytes:
        """A protocol packet (0xCC first, 64 bytes) as hidraw takes it: as is with a numbered report; without a
        report id, 0 ("no report id", which the kernel doesn't send) and 64 bytes of report."""
        if self.numbered:
            return packet
        if (framing or self.framing or self.DROP) == self.KEEP:
            return b"\0" + packet
        return b"\0" + packet[1:] + b"\0"

    def _align(self, raw: bytes, framing: str | None = None) -> bytes:
        """An answer laid out as upstream reads it (report id slot first, the command echo at bytes 1-2). The
        channel already puts a 0 in front of a report without id; with 0xCC kept, the 0xCC is in the data."""
        if not self.numbered and (framing or self.framing) == self.KEEP:
            return raw[1:] + b"\0"
        return raw

    def _exchange(self, packet: bytes, framing: str | None) -> bytes:
        """One request and its echo (up to three stray reports skipped). ChannelTimeout when nothing answers;
        the aligned answer otherwise (its echo is checked by the caller)."""
        ch = self.channel
        ch.drain()
        wire = self._wire(packet, framing)
        self.trace.append("OUT " + hexs(wire[:17]) + (f" ({framing})" if framing else ""))
        log.debug("%s OUT: %s", self.name, hexs(wire[:17]))
        ch.write(wire)
        raw = ch.read()
        resp = self._align(raw, framing)
        for _ in range(3):
            if resp[1:3] == packet[1:3] or resp[1:3] == b"\xff\xaa":
                break
            self.trace.append("EVT " + hexs(raw[:17]))
            raw = ch.read()
            resp = self._align(raw, framing)
        self.trace.append("IN  " + hexs(raw[:17]))
        log.debug("%s IN:  %s", self.name, hexs(raw[:17]))
        return resp

    def write_for_response(self, packet: bytes) -> bytes:
        """WriteForResponse: send one report and read until its echo. Raises HeadsetError when nothing answers; a
        refusal (FF AA) is recorded and returned, since upstream's sequences carry on past it. A write-only headset
        (Cetra RGB) is only written to, and b"" comes back."""
        size = self.packet_size
        packet = bytes(packet)[:size].ljust(size, b"\0")
        if self.write_only:
            with self.lock:
                self.trace.append("OUT " + hexs(self._wire(packet)[:17]))
                try:
                    self.channel.write(self._wire(packet))
                except ChannelTimeout as e:
                    raise HeadsetError(f"{self.name} did not take the command") from e
            return b""
        with self.lock:
            tries = [None] if self.numbered or self.framing else [self.DROP, self.KEEP]
            resp = b""
            for framing in tries:
                try:
                    resp = self._exchange(packet, framing)
                except ChannelTimeout as e:
                    self.trace.append("no answer")
                    if framing != tries[-1]:
                        continue
                    self.last_echo = False
                    raise HeadsetError(f"{self.name} did not answer") from e
                except hid.HidError:
                    self.last_echo = False
                    self.trace.append("I/O error")
                    raise
                if framing and (resp[1:3] == packet[1:3] or b"\xff\xaa" in (resp[1:3], resp[5:7])):
                    self.framing = framing
                    log.info("%s: answers with %s", self.name, framing)
                break
            if resp[1:3] == b"\xff\xaa" or resp[5:7] == b"\xff\xaa":
                self.last_echo = True
                self.refused.append(hexs(packet[:8]))
                log.info("%s: refused %s", self.name, hexs(packet[:8]))
                return resp
            if resp[1:3] != packet[1:3]:
                self.last_echo = False
                raise HeadsetError(f"{self.name} did not answer")
            self.last_echo = True
            return resp

    def write_stream(self, packet: bytes):
        """WriteStream: music frames, sent without waiting for (or logging) their echo."""
        size = self.packet_size
        with self.lock:
            try:
                self.channel.write(self._wire(bytes(packet)[:size].ljust(size, b"\0")))
            except (ChannelTimeout, hid.HidError):
                pass

    # ---------------------------------------------------------------- connection
    def synchronize(self):
        """SynchronizeDevice: open the control interface; a headset with a battery is ready when it answers the
        battery query (a wireless one whose headset is off doesn't), one without when the interface opens."""
        try:
            self.channel.open()
        except hid.HidError as e:
            self.open_error = str(e)
            self.ready = False
            raise
        self.open_error = ""
        if self.has_battery():
            self.read_battery()
        else:
            self.ready = True
        if not self.ready:
            return
        try:
            self.read_lighting()
            self.read_audio()
        except HeadsetError as e:
            log.info("%s: settings not read: %s", self.name, e)
        if self.has_rgb and self._cfg_int("music", 0):
            self.mode = LightMode.MUSIC
            try:
                self.start_music()
            except Exception as e:  # noqa: BLE001
                log.info("%s: music lighting not restored: %s", self.name, e)

    def read_battery(self):
        """ReadBattery (12 07, then 12 08 for charging). Without a battery: opened again if it wasn't ready (the
        panel calls this on hover)."""
        if not self.has_battery():
            if not self.ready:
                self.synchronize()
            return
        with self.op_lock:
            try:
                resp = self.ask(0x12, 0x07)
                ok = resp is not None and self.battery_valid(resp)
                self.battery, self.charging = -1, False
                if ok:
                    self.parse_battery(resp)
                    charging = self.ask(0x12, 0x08)
                    if charging is not None:
                        self.charging = self.parse_charging(charging)
            except HeadsetError:
                ok, self.battery, self.charging = False, -1, False
        self.ready = ok

    def battery_valid(self, resp: bytes) -> bool:
        return resp[6] <= 100

    def parse_battery(self, resp: bytes):
        self.battery = resp[6]
        self.sleep_timer = resp[5]
        self.low_battery_warning = resp[7]
        self.low_battery_prompt = resp[8] == 1

    def parse_charging(self, resp: bytes) -> bool:
        return resp[5] == 1

    def close(self):
        self._stop_music_thread()
        self.channel.close()

    # ---------------------------------------------------------------- lighting
    def read_lighting(self):
        """ReadLighting: on/off (12 13) and the effect, brightness and colour (12 03)."""
        if not self.has_rgb:
            return
        status = self.ask(0x12, 0x13)
        config = self.ask(0x12, 0x03)
        if config is not None:
            self.parse_lighting(config)
        self.mode = LightMode.OFF if status is not None and status[5] == 0 else self.effect

    def parse_lighting(self, config: bytes):
        if 1 <= config[5] <= 5:
            self.effect = LightMode(config[5])
        self.brightness = min(config[6], 100)
        self.color = (config[7], config[8], config[9])

    def read_lighting_from_config(self):
        """Headsets whose lighting can't be read back (Delta S, Cetra RGB) keep the last setting in the config."""
        try:
            mode = LightMode(self._cfg_int("mode", int(LightMode.STATIC)))
        except ValueError:
            mode = LightMode.STATIC
        self.mode = mode
        if mode not in (LightMode.OFF, LightMode.MUSIC):
            self.effect = mode
        from ..aura_proto import int_color
        self.color = int_color(self.cfg.get(self._cfg_key("color")), RED)

    def lighting_packet(self, mode: LightMode, brightness: int, color: Color) -> bytes:
        r, g, b = color
        return bytes([self.report_id, 0x51, 0x28, 0x00, 0x00, int(mode), brightness & 0xFF, r, g, b])

    def apply_lighting(self):
        pass

    def write_lighting(self, mode: LightMode, color: Color):
        self.write_for_response(self.lighting_packet(mode, self.brightness, color))
        self.apply_lighting()

    def turn_lighting_on(self):
        self.send(0x51, 0x10, 0x00, 0x00, 0x01)

    def turn_lighting_off(self):
        self.send(0x51, 0x10, 0x00, 0x00, 0x00)

    def enter_music(self):
        pass

    def exit_music(self):
        pass

    def write_music_color(self, color: Color):
        self.write_stream(self.lighting_packet(LightMode.STATIC, self.brightness, color))

    def set_lighting(self, mode: LightMode, color: Color, brightness: int | None = None):
        """SetLighting: Off, Music or an effect in a colour (and brightness, where the headset has it)."""
        with self.op_lock:
            if brightness is not None and self.has_brightness:
                self.brightness = max(0, min(int(brightness), 100))
            self._set_lighting(LightMode(mode), color)

    def _set_lighting(self, mode: LightMode, color: Color):
        if mode != LightMode.MUSIC:
            self.stop_music()
        if mode == LightMode.OFF:
            self.turn_lighting_off()
        else:
            if self.mode == LightMode.OFF:
                self.turn_lighting_on()
            if mode == LightMode.MUSIC:
                self.start_music()
            else:
                self.write_lighting(mode, color)
                self.effect = mode
            self.color = tuple(color)  # type: ignore[assignment]
        self.mode = mode
        log.info("%s: lighting %s color=%s", self.name, mode.name, self.color)

    def sync_from_keyboard_aura(self, aura_mode: int, color: Color) -> bool:
        """SyncFromLaptopAura: copy the laptop keyboard's effect and colour."""
        if not self.ready or not self.has_rgb:
            return False
        mode = AURA_TO_HEADSET.get(int(aura_mode), LightMode.STATIC)
        if mode not in self.modes:
            mode = LightMode.STATIC
        self.set_lighting(mode, color)
        return True

    # ---------------------------------------------------------------- music
    def start_music(self):
        """StartMusic: the earcups follow the system audio (dominant frequency -> hue, loudness -> brightness)."""
        if self._music is not None:
            return
        from ... import audio
        cap = audio.shared()
        cap.start()                                  # RuntimeError when parec is missing
        try:
            self.enter_music()
        except Exception:
            cap.stop()
            raise
        self._capture = cap
        self._set("music", 1)
        self._music_stop.clear()
        self._music = threading.Thread(target=self._music_loop, name="headset-music", daemon=True)
        self._music.start()

    def _music_loop(self):
        from ... import audio
        from .. import aura_proto as P
        decay = int(self.cfg.get("audio_decay", 70)) / 100 * 1.3      # DecayMultiplier = 1.3
        levels = P.AudioLevels(decay=decay)
        while not self._music_stop.wait(0.05):
            if not self.ready or self._capture is None:
                continue
            try:
                if levels.update(P.fft_bars(self._capture.spectrum(), audio.RATE)):
                    self.write_music_color(levels.dominant_color(self.color))
            except Exception:  # noqa: BLE001 - never kill the music thread on one bad frame
                log.debug("%s: music frame failed", self.name, exc_info=True)

    def _stop_music_thread(self) -> bool:
        t = self._music
        if t is None:
            return False
        self._music_stop.set()
        t.join(timeout=1)
        self._music = None
        if self._capture is not None:
            self._capture.stop()
            self._capture = None
        return True

    def stop_music(self):
        """StopMusic: back to the stored effect."""
        if self._stop_music_thread():
            self._set("music", 0)
            self.exit_music()

    # ---------------------------------------------------------------- audio
    def read_audio(self):
        """ReadAudio: equalizer (12 21), sidetone (12 24, level 12 19), noise reduction, voice prompt (12 28)."""
        if self.has_equalizer:
            eq = self.ask(0x12, 0x21)
            if eq is not None:
                self.eq_enabled = eq[5] == 1
                self.eq_gains = list(eq[6:6 + EQ_BANDS])
        if self.has_sidetone:
            st = self.ask(0x12, 0x24)
            if st is not None:
                self.sidetone_enabled = st[5] == 1
            level = self.ask(0x12, 0x19)
            if level is not None:
                self.sidetone = min(level[5], self.max_sidetone)
        if self.has_noise_reduction:
            self.read_noise_reduction()
        if self.has_voice_prompt:
            vp = self.ask(0x12, 0x28)
            if vp is not None:
                self.voice_prompt = vp[5]

    def read_noise_reduction(self):
        nc = self.ask(0x41, 0x20)
        if nc is not None:
            self.nc_enabled = nc[5] == 1
            self.nc_level = min(nc[6], len(NC_LEVELS) - 1)

    def read_noise_reduction_from_config(self):
        """Write-only noise reduction (Clavis, Delta S): the last setting is kept in the config (-1 = off)."""
        stored = self._cfg_int("nc", -1)
        self.nc_enabled = stored >= 0
        self.nc_level = max(0, min(stored, len(NC_LEVELS) - 1))

    def set_noise_reduction(self, enabled: bool, level: int):
        level = max(0, min(int(level), len(NC_LEVELS) - 1))
        with self.op_lock:
            self.send(0x41, 0x02, 0x00, 0x00, 1 if enabled else 0)
            if self.has_noise_level:
                self.send(0x41, 0x10, 0x00, 0x00, level)
        self.nc_enabled, self.nc_level = bool(enabled), level

    def set_mic_type(self, mic_type: int):
        raise NotImplementedError

    def set_equalizer(self, enabled: bool):
        with self.op_lock:
            self.send(0x41, 0x03, 0x00, 0x00, 1 if enabled else 0)
        self.eq_enabled = bool(enabled)

    def set_eq_band(self, band: int, gain: int):
        gain = max(0, min(int(gain), self.max_eq_gain))
        with self.op_lock:
            if not self.eq_enabled:
                self.set_equalizer(True)
            self.send(0x41, 0x06, 0x00, 0x00, band, gain)
        self.eq_gains[band] = gain

    def set_eq_gains(self, gains):
        """SetEqualizerGains: the table right after the enable is ignored by the firmware, so pause, send the
        table and then every band as well."""
        gains = [max(0, min(int(g), self.max_eq_gain)) for g in gains][:EQ_BANDS]
        with self.op_lock:
            self.send(0x41, 0x03, 0x00, 0x00, 0x01)
            time.sleep(0.1)
            self.send(0x41, 0x04, 0x00, 0x00, *gains)
            for band, gain in enumerate(gains):
                self.send(0x41, 0x06, 0x00, 0x00, band, gain)
        self.eq_enabled, self.eq_gains = True, list(gains)

    def custom_preset(self, slot: int) -> list[int]:
        """GetCustomPreset: 'a,b,...' in headset_eq<slot>_<Model>; flat (half the range) when unset."""
        flat = [self.max_eq_gain // 2] * EQ_BANDS
        saved = self.cfg.get(f"headset_eq{slot}_{type(self).__name__}")
        if not isinstance(saved, str):
            return flat
        gains = []
        for v in saved.split(","):
            try:
                gains.append(max(0, min(int(v), 255)))
            except ValueError:
                gains.append(0)
        return gains if len(gains) == EQ_BANDS else flat

    def save_custom_preset(self, slot: int, gains):
        self.cfg[f"headset_eq{slot}_{type(self).__name__}"] = ",".join(str(int(g)) for g in gains)
        self._save()

    def set_sidetone(self, enabled: bool, level: int):
        level = max(0, min(int(level), self.max_sidetone))
        with self.op_lock:
            self.send(0x41, 0x11, 0x00, 0x00, 1 if enabled else 0)
            self.send(0x61, 0x11, 0x00, 0x00, level)
        self.sidetone_enabled, self.sidetone = bool(enabled), level

    def set_voice_prompt(self, value: int):
        with self.op_lock:
            self.send(0x41, 0x0A, 0x00, 0x00, value)
        self.voice_prompt = value

    def set_anc(self, mode: int):
        """ANC Off / On / Ambient. The level is only kept while ANC is on, so it is sent again when it comes back."""
        with self.op_lock:
            self.send(0x41, 0x08, 0x00, 0x00, mode)
            self.anc_mode = mode
            if mode == 1 and self.anc_level >= 0:
                self.set_anc_level(self.adaptive_anc, self.anc_level)

    def set_anc_level(self, adaptive: bool, level: int):
        with self.op_lock:
            self.send(0x41, 0x0D, 0x00, 0x00, 1 if adaptive else 0)
            self.send(0x41, 0x0C, 0x00, 0x00, level)
        self.adaptive_anc, self.anc_level = bool(adaptive), level

    def set_dirac(self, enabled: bool):
        with self.op_lock:
            self.send(0x41, 0x05, 0x00, 0x00, 1 if enabled else 0)
        self.dirac = bool(enabled)

    def set_energy(self, low_battery_warning: int, sleep_timer: int):
        """SetEnergySettings: auto power off (minutes, 0 = never) and the low battery warning (%)."""
        with self.op_lock:
            self.send(0x51, 0x37, 0x00, 0x00, sleep_timer, low_battery_warning, 1 if self.low_battery_prompt else 0)
        self.sleep_timer, self.low_battery_warning = sleep_timer, low_battery_warning

    def reset_to_defaults(self):
        """ResetToDefaults."""
        with self.op_lock:
            self.send(0x50, 0x40)
        log.info("%s: reset to defaults", self.name)

    # ---------------------------------------------------------------- diagnostics
    def diagnostics(self) -> list[str]:
        d = self.dev
        rows = [f"{self.name} on {d.node} (usb interface {d.interface or '?'})",
                f"output reports {sorted(f'{k:#04x}:{v}' for k, v in d.reports.output.items())} "
                f"input reports {sorted(f'{k:#04x}:{v}' for k, v in d.reports.input.items())}, "
                f"{self.layout()}",
                f"report descriptor {descriptor_hex(d)}",
                f"opened: {'yes' if self.ready else 'no ' + self.open_error}",
                f"last request answered: {({True: 'yes', False: 'no', None: 'none sent'})[self.last_echo]}",
                f"refused commands: {', '.join(self.refused) or 'none'}"]
        if self.has_battery():
            rows.append(f"battery {self.battery_text()}{' charging' if self.charging else ''}")
        if self.has_rgb:
            rows.append(f"lighting {self.mode.name} {self.color} brightness {self.brightness}")
        if self.has_noise_reduction:
            rows.append(f"noise reduction {NC_LEVELS[self.nc_level] if self.nc_enabled else 'off'}")
        if self.has_equalizer:
            rows.append(f"equalizer {'on' if self.eq_enabled else 'off'} {self.eq_gains}")
        return rows + list(self.trace)

    def layout(self) -> str:
        if self.numbered:
            return f"report id {self.report_id:#04x}"
        if self.write_only:
            return f"no report id, {self.framing} (write only, not confirmed)"
        return "no report id, " + (self.framing or "framing not found yet")


class DeltaII(AsusHeadset):
    """Models/DeltaII.cs: the base headset as it is."""
    name = "ROG Delta II"
    pid = 0x1AFA


class DeltaIIKjp(DeltaII):
    name = "ROG Delta II KJP"
    pid = 0x1D41


class Pelta(AsusHeadset):
    """Models/Pelta.cs: its own equalizer scale (0-24) and presets, sidetone up to 100, no noise level."""
    name = "ROG Pelta"
    pid = 0x1B84
    modes = (LightMode.STATIC, LightMode.BREATHING, LightMode.STROBING, LightMode.COLOR_CYCLE)
    max_eq_gain = 24
    has_noise_level = False
    max_sidetone = 100
    eq_presets = PELTA_EQ_PRESETS


class Clavis(AsusHeadset):
    """Models/Clavis.cs: AI noise cancellation and the microphone type through a DSP register transaction (write
    only, so kept in the config), no battery, equalizer, sidetone or voice prompts, its own lighting packet."""
    name = "ROG Clavis"
    pid = 0x195B
    battery_headset = False
    has_voice_prompt = False
    has_equalizer = False
    has_sidetone = False
    has_mic_type = True
    has_brightness = False
    modes = (LightMode.STATIC, LightMode.BREATHING, LightMode.STROBING, LightMode.COLOR_CYCLE, LightMode.MUSIC,
             LightMode.MQA)

    def _write_ai_nc(self, parameter: int, value: int):
        """DSP register transaction: 0x10 = value, 0x0C = parameter, 0x08 = apply, then a read back."""
        rid = self.report_id
        head = bytes([rid, 0x80, 0x00, 0xBA, 0x00, 0x04, 0x2A, 0x0C, 0x20])
        self.write_for_response(head + bytes([0x10, 0x04, value & 0xFF]))
        self.write_for_response(head + bytes([0x0C, 0x04, parameter & 0xFF, 0x00, 0x00, 0x21]))
        self.write_for_response(head + bytes([0x08, 0x04, 0x01]))
        self.write_for_response(bytes([rid, 0x80, 0x01, 0xBA, 0x00, 0x04, 0x2A, 0x0C, 0x20, 0x08, 0x04]))

    def read_noise_reduction(self):
        self.mic_type = max(self._cfg_int("mic", 0), 0)
        self.read_noise_reduction_from_config()

    def set_noise_reduction(self, enabled: bool, level: int):
        """The registers are write only, so the setting is also kept in the config."""
        level = max(0, min(int(level), len(NC_LEVELS) - 1))
        with self.op_lock:
            self._write_ai_nc(0x00, 1 if enabled else 0)
            if enabled:
                self._write_ai_nc(0x14, level + 1)
        self._set("nc", level if enabled else -1)
        self.nc_enabled, self.nc_level = bool(enabled), level
        log.info("%s: AI noise cancellation %s level=%d", self.name, "on" if enabled else "off", level)

    def set_mic_type(self, mic_type: int):
        with self.op_lock:
            self._write_ai_nc(0x0C, mic_type)
        self._set("mic", int(mic_type))
        self.mic_type = int(mic_type)

    def parse_lighting(self, config: bytes):
        if 1 <= config[5] <= 6:
            self.effect = LightMode(config[5])
        self.color = (config[10], config[11], config[12])

    def lighting_packet(self, mode: LightMode, brightness: int, color: Color) -> bytes:
        r, g, b = color
        animated = 1 if mode in (LightMode.BREATHING, LightMode.COLOR_CYCLE) else 0
        return bytes([self.report_id, 0x51, 0x28, 0x00, 0x00, int(mode), animated, 0x04, 0x00, 0x00, r, g, b])

    def apply_lighting(self):
        self.send(0x50, 0x55)

    def write_lighting(self, mode: LightMode, color: Color):
        """The mode only starts when it is first written with the colour zeroed."""
        self.write_for_response(self.lighting_packet(mode, self.brightness, BLACK))
        self.apply_lighting()
        self.write_for_response(self.lighting_packet(mode, self.brightness, color))
        self.apply_lighting()

    def turn_lighting_off(self):
        """No LED switch: off is Static in black."""
        self.write_for_response(self.lighting_packet(LightMode.STATIC, 0, BLACK))
        self.apply_lighting()


class DeltaS(Clavis):
    """Models/DeltaS.cs: LEDs behind two I2C controllers, one per earcup (write only, so the setting is kept in
    the config); no microphone type."""
    name = "ROG Delta S"
    pid = 0x1943
    modes = (LightMode.STATIC, LightMode.BREATHING, LightMode.STROBING, LightMode.COLOR_CYCLE,
             LightMode.RAINBOW, LightMode.MUSIC)
    has_mic_type = False
    CONTROLLERS = (0xCC, 0xCE)

    def read_lighting(self):
        """Write-only lighting: the last setting from the config, as upstream keeps it."""
        self.read_lighting_from_config()

    def turn_lighting_on(self):
        pass

    def write_register(self, controller: int, register: int, *data: int):
        rid = self.report_id
        self.write_for_response(bytes([rid, 0x80, 0x00, controller, 0x00, 0x01, register, len(data), *data]))

    def pause_bus(self, paused: bool):
        self.write_for_response(bytes([self.report_id, 0x60, 0x10, 0x00, 0x00, 0 if paused else 1]))

    def write_frame(self, mode: LightMode, color: Color | None):
        """WriteFrame: colours (if any), then the effect, committed with 55 and then AA, with the bus paused."""
        self.pause_bus(True)
        try:
            if color is not None:
                r, g, b = color
                leds = bytes([0x18]) + bytes([r, b, g]) * 8
                for c in self.CONTROLLERS:
                    self.write_register(c, 0x00, 0x81, 0x60)
                    self.write_register(c, 0x03, *leds)
                self.pause_bus(False)
                self.pause_bus(True)
            config = bytearray(17)
            config[0] = 0x10
            config[2] = int(mode)
            config[16] = 0x01
            for c in self.CONTROLLERS:
                self.write_register(c, 0x00, 0x80, 0x20)
                self.write_register(c, 0x03, *config)
            for commit in (0x55, 0xAA):
                for c in self.CONTROLLERS:
                    self.write_register(c, 0x00, 0x80, 0xA0)
                    self.write_register(c, 0x01, commit)
                time.sleep(0.02)
        except HeadsetError:
            try:                                     # don't leave the bus paused if the headset still answers
                self.pause_bus(False)
            except HeadsetError:
                pass
            raise
        self.pause_bus(False)

    def write_lighting(self, mode: LightMode, color: Color):
        """Each change is written twice, first in black: the effect only starts that way."""
        has_color = mode not in (LightMode.COLOR_CYCLE, LightMode.RAINBOW)
        self.write_frame(mode, BLACK if has_color else None)
        self.write_frame(mode, tuple(color) if has_color else None)
        self._set("mode", int(mode))
        self._set("color", argb(tuple(color)))

    def turn_lighting_off(self):
        """No LED switch: off is Static in black."""
        self.write_frame(LightMode.STATIC, BLACK)
        self.write_frame(LightMode.STATIC, BLACK)
        self._set("mode", int(LightMode.OFF))

    def _direct_mode(self, enabled: bool):
        for c in self.CONTROLLERS:
            self.write_register(c, 0x00, 0x80, 0x20)
            self.write_register(c, 0x01, 1 if enabled else 0)
            self.write_register(c, 0x00, 0x80, 0x2F)
            self.write_register(c, 0x01, 0x01)

    def enter_music(self):
        """The bus stays paused while music frames stream."""
        self.pause_bus(True)
        self._direct_mode(True)

    def exit_music(self):
        self.pause_bus(True)
        self._direct_mode(False)
        self.pause_bus(False)

    def write_music_color(self, color: Color):
        """One packet carries the 8 LEDs of both earcups, in R B G order."""
        r, g, b = color
        self.write_stream(bytes([self.report_id, 0x60, 0x20, 0x00, 0x00]) + bytes([r, b, g]) * 16)


class CetraRgb(AsusHeadset):
    """Models/CetraRgb.cs: 32-byte packets that nothing answers (every one is just written), lighting kept in the
    config; no battery, brightness, equalizer, sidetone, noise reduction or voice prompts."""
    name = "ROG Cetra RGB"
    pid = 0x1965
    packet_size = 32
    write_only = True
    battery_headset = False
    has_brightness = False
    has_equalizer = False
    has_sidetone = False
    has_noise_reduction = False
    has_voice_prompt = False
    modes = (LightMode.STATIC, LightMode.BREATHING, LightMode.COLOR_CYCLE, LightMode.MUSIC)

    def read_lighting(self):
        self.read_lighting_from_config()

    def lighting_packet(self, mode: LightMode, brightness: int, color: Color) -> bytes:
        """Color cycle is ignored unless the colour is zero."""
        animated = 1 if mode in (LightMode.BREATHING, LightMode.COLOR_CYCLE) else 0
        r, g, b = BLACK if mode == LightMode.COLOR_CYCLE else color
        return bytes([self.report_id, 0x51, 0x28, 0x00, 0x00, int(mode), animated, 0x00, 0xFF, 0x00, r, g, b])

    def apply_lighting(self):
        self.send(0x50, 0x55)

    def write_lighting(self, mode: LightMode, color: Color):
        super().write_lighting(mode, color)
        self._set("mode", int(mode))
        self._set("color", argb(tuple(color)))

    def turn_lighting_on(self):
        pass

    def turn_lighting_off(self):
        """No LED switch: off is Static in black."""
        self.write_for_response(self.lighting_packet(LightMode.STATIC, 0, BLACK))
        self.apply_lighting()
        self._set("mode", int(LightMode.OFF))


class CetraSpeedNova(AsusHeadset):
    """Models/CetraSpeedNova.cs: earbuds with a battery each and one in the case, ANC and Dirac; no brightness,
    sidetone, noise reduction or power settings."""
    name = "ROG Cetra SpeedNova"
    pid = 0x1AD3
    modes = (LightMode.STATIC, LightMode.BREATHING, LightMode.STROBING, LightMode.COLOR_CYCLE)
    has_brightness = False
    has_sidetone = False
    has_noise_reduction = False
    has_anc = True
    has_dirac = True

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.battery_left = self.battery_right = self.battery_case = -1

    @property
    def has_power_settings(self) -> bool:
        return False

    def parse_lighting(self, config: bytes):
        if 1 <= config[6] <= 4:
            self.effect = LightMode(config[6])
        self.color = (config[7], config[8], config[9])

    def lighting_packet(self, mode: LightMode, brightness: int, color: Color) -> bytes:
        r, g, b = color
        return bytes([self.report_id, 0x51, 0x28, 0x00, 0x00, 0x01, int(mode), r, g, b])

    def apply_lighting(self):
        self.send(0x50, 0x55)

    def parse_battery(self, resp: bytes):
        self.battery_left, self.battery_right, self.battery_case = resp[6], resp[7], resp[8]
        self.battery = min(self.battery_left, self.battery_right)

    def parse_charging(self, resp: bytes) -> bool:
        return (resp[5] & 0x03) != 0

    def battery_text(self) -> str:
        return f"L {self.battery_left}%  R {self.battery_right}%  Case {self.battery_case}%"


class StrixGo24(AsusHeadset):
    """Models/StrixGo24.cs: its 2.4 GHz dongle talks through feature reports with id 0xFF (set, 35 ms, get); the
    battery comes as millivolts. AI noise cancellation without a level (kept in the config) and auto power off;
    no lighting, equalizer, sidetone, voice prompts, low battery warning or reset."""
    name = "ROG Strix Go 2.4"
    pid = 0x18D6
    report_id = 0xFF
    has_rgb = False
    has_equalizer = False
    has_sidetone = False
    has_noise_level = False
    has_voice_prompt = False
    has_low_battery_warning = False
    sleep_timers = (2, 3, 5, 10, 15, 30)
    has_reset = False

    @classmethod
    def fits(cls, dev) -> bool:
        """WindowsUsbProvider picks the node whose feature report is at least 64 bytes; here, report 0xFF."""
        return dev.reports.feature.get(cls.report_id, 0) >= cls.packet_size - 1

    def layout(self) -> str:
        return "feature reports, id 0xFF"

    def write_for_response(self, packet: bytes) -> bytes:
        size = self.dev.feature_len(self.report_id, self.packet_size)
        packet = bytes(packet)[:size].ljust(size, b"\0")
        with self.lock:
            self.trace.append("SET " + hexs(packet[:17]))
            try:
                self.dev.set_feature(packet, pad=False)
                time.sleep(0.035)
                resp = self.dev.get_feature(self.report_id, size)
            except hid.HidError as e:
                self.last_echo = False
                self.trace.append("I/O error")
                raise HeadsetError(f"{self.name}: {e}") from e
            self.trace.append("GET " + hexs(resp[:17]))
            self.last_echo = True
            return bytes(resp).ljust(self.packet_size, b"\0")

    def read_battery(self):
        with self.op_lock:
            try:
                resp = self.write_for_response(bytes([0xFF, 0x08, 0x00, 0xFD, 0x04, 0x12, 0xF1, 0x03, 0x52, 0x01]))
            except HeadsetError:
                resp = None
        ok = resp is not None and resp[1] == 0x1B
        mv = (resp[12] << 8) | resp[11] if ok else 0
        self.battery = (100 if mv >= 4100 else 75 if mv >= 3800 else 50 if mv >= 3700 else 25 if mv >= 3500
                        else 10 if ok else -1)
        self.charging = ok and resp[9] == 0x0A
        self.ready = ok
        if ok:
            self.sleep_timer = ((resp[22] << 8) | resp[21]) // 60

    def set_energy(self, low_battery_warning: int, sleep_timer: int):
        seconds = int(sleep_timer) * 60
        with self.op_lock:
            self.write_for_response(bytes([0xFF, 0x0A, 0x00, 0xFF, 0x04, 0x12, 0xF1, 0x05, 0x52, 0x0B,
                                           seconds & 0xFF, (seconds >> 8) & 0xFF]))
        self.sleep_timer = int(sleep_timer)

    def read_noise_reduction(self):
        self.nc_enabled = self._cfg_int("nc", 0) == 1

    def set_noise_reduction(self, enabled: bool, level: int = 0):
        with self.op_lock:
            self.write_for_response(bytes([0xFF, 0x08, 0x00, 0xFF, 0x04, 0x12, 0xF1, 0x03, 0x52,
                                           0x0D if enabled else 0x0C]))
        self._set("nc", 1 if enabled else 0)
        self.nc_enabled = bool(enabled)


# ported models, by product id (DetectAllAsusHeadsets)
HEADSETS: dict[int, type[AsusHeadset]] = {c.pid: c for c in (DeltaII, DeltaIIKjp, Pelta, Clavis, DeltaS, CetraRgb,
                                                             CetraSpeedNova, StrixGo24)}


def descriptor_hex(dev) -> str:
    """The node's raw HID report descriptor (diagnostics: settles report ids and sizes without guessing)."""
    try:
        with open(os.path.join(dev.sys, "device", "report_descriptor"), "rb") as f:
            return f.read().hex(" ")
    except (OSError, TypeError):
        return "(unreadable)"


def has_numbered_report(cls: type[AsusHeadset], dev: hid.Device) -> bool:
    return dev.reports.output.get(cls.report_id, 0) >= cls.packet_size - 1


def matches(cls: type[AsusHeadset], dev: hid.Device) -> bool:
    """The hidraw node of a headset model that its transport can use (AsusHeadset.fits)."""
    if dev.vid != hid.ASUS_VID or dev.pid != cls.pid:
        return False
    return cls.fits(dev)
