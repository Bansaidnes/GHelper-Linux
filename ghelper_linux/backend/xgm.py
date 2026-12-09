"""XG Mobile dock over USB HID, ported from G-Helper app/USB/XGM.cs (seerge/g-helper, GPL-3.0; payloads first
found by RomanYazvinsky).

The dock is a USB HID device (vendor 0x0B05) taking 300-byte feature reports with id 0x5E: a handshake, its
fan curve, its light (on/off, brightness, Aura mode) and a "laptop is going to sleep" notice. Turning the
eGPU itself on and off is a firmware switch (asus-armoury / asus-nb-wmi `egpu_enable`, `egpu_connected`),
see backend/screenpad.py XG_MOBILE / XG_CONNECTED.

Packet builders are pure (checked byte for byte in tests); the senders never raise, like upstream's Write.
Untested on hardware: nobody on the project owns an XG Mobile.
"""
from __future__ import annotations

import logging

from .. import hid
from . import aura_proto as P
from . import power

log = logging.getLogger("ghelper")

REPORT_ID = 0x5E                                   # XGM_REPORT_ID
PIDS = [0x1970, 0x1A9A, 0x1C28, 0x1C29, 0x1BC1]   # deviceIds
PAYLOAD = 300                                      # upstream pads every write to 300 bytes
FAN_MAX = 72                                       # FanSensorControl.XGM_FAN_MAX (x100 RPM)


# ---------------------------------------------------------------- packets
HANDSHAKE = b"^ASUS Tech.Inc."                     # "^" is the report id 0x5E
INIT = bytes([REPORT_ID, 0xE4, 0x02])
SHUTDOWN = bytes([REPORT_ID, 0xE4, 0x01])          # NotifyShutdown
RESET_FAN = bytes([REPORT_ID, 0xD1, 0x02])         # back to the dock's own fan curve


def light_cmds(on: bool) -> list[bytes]:
    return [bytes([REPORT_ID, 0xC5, 0x50 if on else 0x00]), bytes([REPORT_ID, 0xBD, 0x00, 0x01 if on else 0x00])]


def brightness_cmd(level: int) -> bytes:
    return bytes([REPORT_ID, 0xBA, 0xC5, 0xC4, max(0, min(255, int(level)))])


def light_mode_cmds(mode: int, color: P.Color, color2: P.Color, speed: int) -> list[bytes]:
    """LightMode: the keyboard's Aura message with the dock's report id, then SET and APPLY."""
    msg = bytearray(P.aura_message(mode, color, color2, P.speed_byte(speed)))
    msg[0] = REPORT_ID
    return [bytes(msg), bytes([REPORT_ID, 0xB4]), bytes([REPORT_ID, 0xB5])]


def fan_cmd(curve: list[int]) -> bytes | None:
    """SetFan: 8 temperatures + 8 percentages; None for an invalid curve (AsusACPI.IsInvalidCurve)."""
    if not power.valid_curve(curve):
        return None
    return bytes([REPORT_ID, 0xD1, 0x01, *[max(0, min(255, int(v))) for v in curve]])


def init_cmds(light: bool) -> list[bytes]:
    return [HANDSHAKE, INIT, *light_cmds(light)]


# ---------------------------------------------------------------- transport
def device() -> hid.Device | None:
    """GetDevice: an ASUS device from the list whose largest feature report holds 300 bytes."""
    try:
        for d in hid.find_all(hid.ASUS_VID, PIDS):
            if d.reports.feature and max(d.reports.feature.values()) + 1 >= PAYLOAD:
                return d
    except Exception as e:  # noqa: BLE001
        log.warning("XG Mobile lookup: %s", e)
    return None


def connected() -> bool:
    return device() is not None


SPECIAL_MODELS = ("GC32",)        # 2022 XG Mobile, Radeon RX 6850M XT: activated with ACPI 0x101


def special_model() -> bool:
    """The dock names its model in its USB product string ("ASUS XG Mobile(GC34)"), so the 6850M dock is known
    before its GPU is switched on."""
    d = device()
    return bool(d and any(m in d.name.upper() for m in SPECIAL_MODELS))


def send(packets: list[bytes]) -> bool:
    dev = device()
    if dev is None:
        log.info("XG Mobile not found")
        return False
    try:
        for p in packets:
            dev.set_feature(bytes(p).ljust(PAYLOAD, b"\0"), pad=False)
        return True
    except hid.HidError as e:
        log.warning("XG Mobile write: %s", e)
        return False


def init(light: bool) -> bool:
    """Init: handshake, 'laptop awake', then the saved light state."""
    return send(init_cmds(light))


def set_light(on: bool) -> bool:
    return send(light_cmds(on))


def set_brightness(level: int) -> bool:
    return send([brightness_cmd(level)])


def set_light_mode(mode: int, color: P.Color, color2: P.Color, speed: int) -> bool:
    return send(light_mode_cmds(mode, color, color2, speed))


def set_fan(curve: list[int]) -> bool:
    cmd = fan_cmd(curve)
    return send([cmd]) if cmd else False


def reset_fan() -> bool:
    return send([RESET_FAN])


def notify_shutdown() -> bool:
    return send([SHUTDOWN]) if connected() else False
