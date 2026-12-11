"""ASUS headsets over hidraw: the port of app/Peripherals/Headset (AsusHeadset.cs, Models/Clavis.cs and
Models/DeltaS.cs). Only the ROG Delta S is ported so far, from upstream's source: it has not been tried on a
real headset yet.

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
    """AsusHeadset: the transport and the settings every model shares. Subclasses give the product id and
    override what their firmware does differently."""
    name = "ASUS headset"
    pid = 0
    report_id = 0xCC
    packet_size = 64
    timeout = 2.0                       # USBTimeout 2000 ms
    modes: tuple[LightMode, ...] = (LightMode.STATIC, LightMode.BREATHING, LightMode.STROBING,
                                    LightMode.COLOR_CYCLE, LightMode.RAINBOW)
    has_noise_reduction = True
    has_noise_level = True
    has_reset = True

    def __init__(self, dev: hid.Device, cfg: dict | None = None, save=None):
        self.dev = dev
        self.cfg = cfg if cfg is not None else {}
        self._save = save or (lambda: None)
        self.numbered = has_numbered_report(type(self), dev)
        self.framing: str | None = None        # without a report id: DROP or KEEP, once the headset answered
        self.channel = (Channel(dev, self.report_id, self.packet_size, timeout=self.timeout) if self.numbered else
                        Channel(dev, 0, self.packet_size + 1, timeout=self.timeout))
        self.lock = threading.RLock()          # one request/answer at a time
        self.op_lock = threading.RLock()       # one whole change at a time (window, Aura sync, music)
        self.ready = False
        self.battery = -1
        self.charging = False
        self.mode = LightMode.STATIC
        self.effect = LightMode.STATIC
        self.color: Color = RED
        self.nc_enabled = False
        self.nc_level = 0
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
        return False

    def _cfg_key(self, what: str) -> str:
        return f"headset_{what}_{type(self).__name__}"

    def _set(self, what: str, value):
        self.cfg[self._cfg_key(what)] = value
        self._save()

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
        refusal (FF AA) is recorded and returned, since upstream's sequences carry on past it."""
        size = self.packet_size
        packet = bytes(packet)[:size].ljust(size, b"\0")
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
        """SynchronizeDevice for a headset without battery: it is ready when its control interface opens."""
        try:
            self.channel.open()
        except hid.HidError as e:
            self.open_error = str(e)
            self.ready = False
            raise
        self.open_error = ""
        self.ready = True
        self.read_lighting()
        self.read_noise_reduction()
        if int(self.cfg.get(self._cfg_key("music"), 0) or 0):
            self.mode = LightMode.MUSIC
            try:
                self.start_music()
            except Exception as e:  # noqa: BLE001
                log.info("%s: music lighting not restored: %s", self.name, e)

    def read_battery(self):
        """Devices without a battery are re-checked by opening them again (the panel calls this on hover)."""
        if not self.ready:
            self.synchronize()

    def close(self):
        self._stop_music_thread()
        self.channel.close()

    # ---------------------------------------------------------------- lighting
    def read_lighting(self):
        """The Delta S lighting is write-only: take the last setting from the config, as upstream does."""
        stored = self.cfg.get(self._cfg_key("mode"), int(LightMode.STATIC))
        try:
            mode = LightMode(int(stored))
        except (TypeError, ValueError):
            mode = LightMode.STATIC
        self.mode = mode
        if mode not in (LightMode.OFF, LightMode.MUSIC):
            self.effect = mode
        from ..aura_proto import int_color
        self.color = int_color(self.cfg.get(self._cfg_key("color")), RED)

    def write_lighting(self, mode: LightMode, color: Color):
        raise NotImplementedError

    def turn_lighting_on(self):
        pass

    def turn_lighting_off(self):
        raise NotImplementedError

    def enter_music(self):
        pass

    def exit_music(self):
        pass

    def write_music_color(self, color: Color):
        raise NotImplementedError

    def set_lighting(self, mode: LightMode, color: Color):
        """SetLighting: Off, Music or an effect in a colour."""
        with self.op_lock:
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
        if not self.ready:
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
    def read_noise_reduction(self):
        try:
            stored = int(self.cfg.get(self._cfg_key("nc"), -1))
        except (TypeError, ValueError):
            stored = -1
        self.nc_enabled = stored >= 0
        self.nc_level = max(0, min(stored, len(NC_LEVELS) - 1))

    def set_noise_reduction(self, enabled: bool, level: int):
        raise NotImplementedError

    def reset_to_defaults(self):
        """ResetToDefaults."""
        with self.op_lock:
            self.write_for_response(bytes([self.report_id, 0x50, 0x40]))
        log.info("%s: reset to defaults", self.name)

    # ---------------------------------------------------------------- diagnostics
    def diagnostics(self) -> list[str]:
        d = self.dev
        rows = [f"{self.name} on {d.node} (usb interface {d.interface or '?'})",
                f"output reports {sorted(f'{k:#04x}:{v}' for k, v in d.reports.output.items())} "
                f"input reports {sorted(f'{k:#04x}:{v}' for k, v in d.reports.input.items())}, "
                f"{'report id 0xCC' if self.numbered else 'no report id, ' + (self.framing or 'framing not found yet')}",
                f"report descriptor {descriptor_hex(d)}",
                f"opened: {'yes' if self.ready else 'no ' + self.open_error}",
                f"last request answered: {({True: 'yes', False: 'no', None: 'none sent'})[self.last_echo]}",
                f"refused commands: {', '.join(self.refused) or 'none'}",
                f"lighting {self.mode.name} {self.color}, noise cancellation "
                f"{NC_LEVELS[self.nc_level] if self.nc_enabled else 'off'}"]
        return rows + list(self.trace)


class Clavis(AsusHeadset):
    """Models/Clavis.cs: AI noise cancellation through a DSP register transaction, no battery, no equalizer,
    no sidetone and no voice prompts."""
    name = "ROG Clavis"
    pid = 0x195B

    def _write_ai_nc(self, parameter: int, value: int):
        """DSP register transaction: 0x10 = value, 0x0C = parameter, 0x08 = apply, then a read back."""
        rid = self.report_id
        head = bytes([rid, 0x80, 0x00, 0xBA, 0x00, 0x04, 0x2A, 0x0C, 0x20])
        self.write_for_response(head + bytes([0x10, 0x04, value & 0xFF]))
        self.write_for_response(head + bytes([0x0C, 0x04, parameter & 0xFF, 0x00, 0x00, 0x21]))
        self.write_for_response(head + bytes([0x08, 0x04, 0x01]))
        self.write_for_response(bytes([rid, 0x80, 0x01, 0xBA, 0x00, 0x04, 0x2A, 0x0C, 0x20, 0x08, 0x04]))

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


class DeltaS(Clavis):
    """Models/DeltaS.cs: LEDs behind two I2C controllers, one per earcup; no microphone type."""
    name = "ROG Delta S"
    pid = 0x1943
    modes = (LightMode.STATIC, LightMode.BREATHING, LightMode.STROBING, LightMode.COLOR_CYCLE,
             LightMode.RAINBOW, LightMode.MUSIC)
    CONTROLLERS = (0xCC, 0xCE)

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


# ported models, by product id (DetectAllAsusHeadsets); the others in upstream's list are not ported yet
HEADSETS: dict[int, type[AsusHeadset]] = {DeltaS.pid: DeltaS}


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
    """FindVendorDevice: the hidraw node of the headset that takes 64-byte output reports, with id 0xCC or
    without a report id (GetMaxOutputReportLength >= 64 either way). The report descriptor's first usage page is
    often Consumer Control on headsets, so the output report decides: only the control interface has one this
    big (the Delta S's audio-control and button interfaces have none)."""
    if dev.vid != hid.ASUS_VID or dev.pid != cls.pid:
        return False
    return has_numbered_report(cls, dev) or dev.reports.output.get(0, 0) >= cls.packet_size
