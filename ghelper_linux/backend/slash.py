"""Slash lighting (GA403 / GA605 / GU605 and the SlashLong 16" models), ported from G-Helper's
app/AnimeMatrix/SlashDevice.cs.

Two transports, as in the brief:
  * asusd (xyz.ljones.Slash): built-in animations, brightness, interval, boot/sleep/battery flags;
  * raw hidraw (vendor report 0x5D on 0b05:19b6, or 0x5E on 0b05:193b): custom frames (Static pattern,
    Battery level, Audio) and the records asusd has no property for (battery indicator, dim on low battery,
    sleep pattern, FX1-3, Dark).
Packet builders are pure functions so tests can compare them with the byte sequences in SlashDevice.cs.
"""
from __future__ import annotations

import logging

from .. import hid
from . import asusd

log = logging.getLogger("ghelper")

PACKET_LEN = 128

# SlashMode enum order == SlashDevice.Modes order == comboMatrixRunning index (matrix_running).
# (enum name, label shown, mode code or None for software modes)
MODES: list[tuple[str, str, int | None]] = [
    ("Bounce", "Bounce", 0x10), ("Slash", "Slash", 0x12), ("Loading", "Loading", 0x13),
    ("BitStream", "Bit Stream", 0x1D), ("Transmission", "Transmission", 0x1A),
    ("Flow", "Flow", 0x19), ("Flux", "Flux", 0x25), ("Phantom", "Phantom", 0x24), ("Spectrum", "Spectrum", 0x26),
    ("Hazard", "Hazard", 0x32), ("Interfacing", "Interfacing", 0x33), ("Ramp", "Ramp", 0x34),
    ("GameOver", "Game Over", 0x42), ("Start", "Start", 0x43), ("Buzzer", "Buzzer", 0x44),
    ("Static", "Static", 0x06),
    ("FX1", "FX1", 0x60), ("FX2", "FX2", 0x61), ("FX3", "FX3", 0x62),
    ("BatteryLevel", "Battery Level", None), ("Audio", "Audio", None), ("Dark", "Dark", None),
]
AUDIO_SPECTRUM = 22          # SlashMode.AudioSpectrum: in the enum, not in the combo
IDX = {n: i for i, (n, _l, _c) in enumerate(MODES)}
IDX["AudioSpectrum"] = AUDIO_SPECTRUM
LABELS = [label for _n, label, _c in MODES]
DIM_LEVELS = [10, 20, 30, 40, 50, 100]


def mode_code(index: int) -> int:
    """SlashDevice.GetModeCode: 0 for software modes."""
    if 0 <= index < len(MODES):
        return MODES[index][2] or 0
    return 0


def brightness_byte(level: int) -> int:
    """(byte)(brightness * 85.333): levels 1..3 -> 85, 170, 255."""
    return int(level * 85.333) & 0xFF


# ------------------------------------------------------------------ packets (SlashPacket: report id + command, 128 bytes)
def packet(command: bytes | list[int], report_id: int = 0x5D) -> bytes:
    """Packet.AppendData never writes the last byte of the buffer, so at most 126 command bytes fit."""
    data = bytearray(PACKET_LEN)
    data[0] = report_id
    cmd = bytes(command)[:PACKET_LEN - 2]
    data[1:1 + len(cmd)] = cmd
    return bytes(data)


WAKE_UP = [b"ASUS Tech.Inc.", bytes([0xC2]), bytes([0xD1, 0x01, 0x00, 0x01])]
INIT = [bytes([0xD7, 0x00, 0x00, 0x01, 0xAC]), bytes([0xD2, 0x02, 0x01, 0x08, 0xAB])]
SAVE = bytes([0xD4, 0x00, 0x00, 0x01, 0xAB])
CUSTOM_PREAMBLE = [bytes([0xD2, 0x02, 0x01, 0x08, 0xAC]),
                   bytes([0xD3, 0x03, 0x01, 0x08, 0xAC, 0xFF, 0xFF, 0x01, 0x05, 0xFF, 0xFF]),
                   bytes([0xD4, 0x00, 0x00, 0x01, 0xAC])]


def enabled_cmd(on: bool) -> bytes:
    return bytes([0xD8, 0x02, 0x00, 0x01, 0x00 if on else 0x80])


def mode_fallback_cmd(code: int) -> bytes:
    """SetMode when the current record can't be read back."""
    return bytes([0xD3, 0x04, 0x00, 0x0C, 0x01, code, 0x02, 0x42, 0x03, 0x13, 0x04, 0x11, 0x05, 0x12, 0x06, 0x13])


def options_cmd(status: bool, brightness: int = 0, interval: int = 0) -> bytes:
    return bytes([0xD3, 0x03, 0x01, 0x08, 0xAB, 0xFF, 0x01, 0x01 if status else 0x00, 0x06,
                  brightness_byte(brightness), 0xFF, interval & 0xFF])


def power_saving_cmd(status: bool, percentage: int = 20) -> bytes:
    pct = 0xFF if percentage >= 100 else percentage
    return bytes([0xD5, 0x00, 0x00, 0x03, 0x00 if status else 0x80, pct])


def on_battery_cmd(status: bool) -> bytes:
    return bytes([0xD8, 0x01, 0x00, 0x01, 0x00 if status else 0x80])


def on_lid_close_cmd(status: bool) -> bytes:
    return bytes([0xD8, 0x00, 0x00, 0x02, 0xA5, 0x00 if status else 0x80])


def battery_animation_cmds(status: bool) -> list[bytes]:
    return [bytes([0xD2, 0x02, 0x01, 0x08, 0xA3]),
            bytes([0xD3, 0x03, 0x01, 0x08, 0xA3, 0x02, 0xFF, 0x01 if status else 0x00, 0x02, 0xFF, 0x02])]


def custom_frame_cmd(data: bytes, length: int) -> bytes:
    """ContinueCustom: D3 00 00 <len> <data[:len]>."""
    return bytes([0xD3, 0x00, 0x00, length]) + bytes(data[:length])


def record_request(region: int) -> bytes:
    return bytes([0xD2, 0x02, 0x01, 0x08, region])


# ------------------------------------------------------------------ patterns (software modes)
def percentage_pattern(brightness: int, percentage: float, length: int) -> bytes:
    step = 100.0 / length
    bracket = int(percentage // step)
    full = brightness_byte(brightness)
    if bracket >= length:
        return bytes([full]) * length
    pat = bytearray(length)
    for i in range(length - 1, length - 1 - bracket, -1):
        pat[i] = full
    pat[length - 1 - bracket] = int(((percentage % step) * brightness * 85.333) / step) & 0xFF
    return bytes(pat)


def audio_pattern(brightness: int, bass: float, treble: float, length: int) -> bytes:
    pay = bytearray(length)
    step = 100.0 / length
    for i in range(length):
        s, e = step * i, step * (i + 1)
        if bass > s:
            pay[length - 1 - i] |= int(min((bass - s) / (e - s), 1) * brightness * 0x20) & 0xFF
        if treble > s:
            pay[length - 1 - i] |= int(min((treble - s) / (e - s), 1) * brightness * 0x50) & 0xFF
    return bytes(pay)


def spectrum_pattern(bars: list[float], max_average: float) -> bytes:
    """AudioSpectrum: 7 columns from 14 bars."""
    pay = bytearray(7)
    for i in range(7):
        v = (bars[2 * i] + bars[2 * i + 1]) / 2 / max_average
        pay[6 - i] = int(min(255, v * v * 0x8F)) & 0xFF
    return bytes(pay)


def parse_custom(text: str) -> bytes:
    """AppConfig.StringToBytes: 'AA-BB-CC' hex."""
    return bytes(int(p, 16) for p in text.strip().split("-") if p) if text and text.strip() else b""


# ------------------------------------------------------------------ device
def detect() -> hid.Device | None:
    """SlashDevice.Detect: 19B6 with report 0x5D first, then 193B with 0x5E (both need >= 128-byte features)."""
    d = hid.find(hid.ASUS_VID, [0x19B6], report_id=0x5D, min_feature_len=PACKET_LEN)
    return d or hid.find(hid.ASUS_VID, [0x193B], report_id=0x5E, min_feature_len=PACKET_LEN)


class SlashDevice:
    """hidraw side of the Slash. All methods raise hid.HidError on failure."""

    def __init__(self, dev: hid.Device, long: bool):
        self.dev = dev
        self.report_id = 0x5D if dev.pid == 0x19B6 else 0x5E
        self.length = 35 if long else 7

    def pkt(self, command: bytes) -> bytes:
        return packet(command, self.report_id)

    def send(self, command: bytes):
        self.dev.set_feature(self.pkt(command), pad=False)

    def wake_up(self):
        for c in WAKE_UP:
            self.send(c)

    def init(self):
        for c in INIT:
            self.send(c)

    def set_enabled(self, on: bool):
        self.send(enabled_cmd(on))

    def save(self):
        self.send(SAVE)

    def set_options(self, status: bool, brightness: int = 0, interval: int = 0):
        self.send(options_cmd(status, brightness, interval))

    def set_mode(self, index: int):
        code = mode_code(index)
        self.send(bytes([0xD2, 0x03, 0x00, 0x0C]))
        pool = self.dev.get_feature(self.report_id, PACKET_LEN)
        if len(pool) > 6 and pool[5] == 0x01:
            pool = bytearray(pool.ljust(PACKET_LEN, b"\0"))
            pool[1], pool[2], pool[6] = 0xD3, 0x04, code
            self.dev.set_feature(bytes(pool), pad=False)
        else:
            self.send(mode_fallback_cmd(code))

    def set_custom(self, data: bytes):
        for c in CUSTOM_PREAMBLE:
            self.send(c)
        self.continue_custom(data)

    def continue_custom(self, data: bytes):
        self.send(custom_frame_cmd(data, self.length))

    def set_empty(self):
        self.set_custom(percentage_pattern(0, 0, self.length))

    def set_power_saving(self, status: bool, percentage: int = 20):
        self.send(power_saving_cmd(status, percentage))

    def set_on_battery(self, status: bool):
        self.send(on_battery_cmd(status))

    def set_on_lid_close(self, status: bool):
        self.send(on_lid_close_cmd(status))

    def set_battery_animation(self, status: bool):
        for c in battery_animation_cmds(status):
            self.send(c)

    def get_record(self, region: int) -> bytes | None:
        self.send(record_request(region))
        rec = self.dev.get_feature(self.report_id, PACKET_LEN)
        if len(rec) < 12 or (rec[6] | rec[7] | rec[8] | rec[9] | rec[10] | rec[11]) == 0:
            return None
        return rec

    def get_flag(self, region: int) -> bool:
        rec = self.get_record(region)
        return rec is not None and rec[8] == 0x01

    def set_record_byte(self, region: int, index: int, value: int):
        rec = self.get_record(region)
        if rec is None:
            return
        rec = bytearray(rec.ljust(PACKET_LEN, b"\0"))
        rec[1], rec[2], rec[index] = 0xD3, 0x03, value
        self.dev.set_feature(bytes(rec), pad=False)

    def set_flag(self, region: int, status: bool):
        self.set_record_byte(region, 8, 0x01 if status else 0x00)


# ------------------------------------------------------------------ facade used by the UI and the service
class Slash:
    """asusd first, hidraw where asusd has nothing. `model` is ctl.model (for is_slash_long)."""

    def __init__(self, ctl):
        self.ctl = ctl
        self.asusd = ctl.slash
        dev = None
        try:
            dev = detect()
        except Exception:  # noqa: BLE001
            log.exception("slash detect")
        self.hid = SlashDevice(dev, ctl.model.is_slash_long) if dev else None

    @property
    def present(self) -> bool:
        return bool(self.asusd.path) or self.hid is not None

    @property
    def length(self) -> int:
        return 35 if self.ctl.model.is_slash_long else 7

    def has_hid(self) -> bool:
        return self.hid is not None

    def _ad(self, prop: str, value) -> bool:
        if not self.asusd.path or not self.asusd.has(prop):
            return False
        self.asusd.set(prop, value)
        return True

    def read_state(self) -> tuple[bool, int, int] | None:
        """(enabled, brightness byte, mode code) from asusd, if it is there."""
        try:
            return (bool(self.asusd.get("Enabled")), int(self.asusd.get("Brightness")), int(self.asusd.get("Mode")))
        except asusd.AsusdError:
            return None

    # --- the combinations upstream does through HID
    def set_enabled(self, on: bool):
        if not self._ad("Enabled", on) and self.hid:
            self.hid.set_enabled(on)

    def set_builtin(self, index: int, brightness: int, interval: int):
        """Built-in animation: asusd Enabled/Mode/Brightness/Interval; hidraw Init+SetMode+SetOptions+Save otherwise."""
        code = mode_code(index)
        if self.asusd.path and self.asusd.has("Mode") and code in asusd.SLASH_CODES.values():
            self.asusd.set("Enabled", True)
            self.asusd.set_mode(next(n for n, c in asusd.SLASH_CODES.items() if c == code))
            self.asusd.set("Brightness", brightness_byte(brightness))
            if self.asusd.has("Interval"):
                self.asusd.set("Interval", interval)
            return
        if self.hid:
            self.hid.init()
            self.hid.set_mode(index)
            self.hid.set_options(True, brightness, interval)
            self.hid.save()
            return
        raise asusd.AsusdError("Slash: no backend for this animation")

    def set_dark(self):
        if self.hid:
            self.hid.init()
            self.hid.set_flag(0xAB, False)

    def set_custom(self, data: bytes):
        if not self.hid:
            raise asusd.AsusdError("Slash custom frames need hidraw access (udev rule)")
        self.hid.set_custom(data)

    def continue_custom(self, data: bytes):
        if self.hid:
            self.hid.continue_custom(data)

    def wake_up(self):
        if self.hid:
            self.hid.wake_up()

    # --- Slash window options
    def set_on_battery(self, show: bool):
        if not self._ad("ShowOnBattery", show) and self.hid:
            self.hid.set_on_battery(show)

    def set_on_lid_closed(self, show: bool):
        if not self._ad("ShowOnLidClosed", show) and self.hid:
            self.hid.set_on_lid_close(show)

    FLAG_PROPS = {0xA0: ("ShowOnBoot", "ShowOnShutdown"), 0xA1: ("ShowOnSleep",), 0xA2: ("ShowBatteryWarning",)}

    def set_flag(self, region: int, status: bool):
        """Regions 0xA0 (+0xA4) boot/shutdown, 0xA1 sleep, 0xA2 low battery go through asusd when it has the
        property; the rest (0xA3/0xA5 battery indicator, 0xA8 dimming) are hidraw only."""
        props = self.FLAG_PROPS.get(region)
        if props and self.asusd.path and all(self.asusd.has(p) for p in props):
            for p in props:
                self.asusd.set(p, status)
        elif self.hid:
            self.hid.set_flag(region, status)
            if region == 0xA0:
                self.hid.set_flag(0xA4, status)

    def get_flag(self, region: int) -> bool | None:
        props = self.FLAG_PROPS.get(region)
        if props and self.asusd.path and self.asusd.has(props[0]):
            return bool(self.asusd.get(props[0]))
        if self.hid:
            return self.hid.get_flag(region)
        return None
