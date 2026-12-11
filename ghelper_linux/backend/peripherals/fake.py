"""A simulated mouse (and headset) firmware for fixtures: answers the read commands of mouse.py with plausible data so the
panel and the settings window render without hardware. Installed as channel.RESPONDER when GHELPER_SYSFS_ROOT
is set. Writes (0x50 / 0x51 / 0x52 commands) are only echoed, the same as a mouse that accepts them; the
FAKE_LOG in hid.py records them. Tests can replace `channel.RESPONDER` or a Channel's `responder`."""
from __future__ import annotations

from ... import hid
from . import bindings as bd
from .headset import HEADSETS
from .models import HARPE2_PID, MODELS, OMNI_MODELS, OMNI_PID
from .spec import MouseSpec
from .values import Mode, Zone

# receiver pair list the fake OMNI reports (pids in the receiver's slots)
PAIRED = [0x1C0E]
BOOSTER = True
DPI_SAMPLE = [800, 1600, 3200, 6400]
COLORS = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 200, 0)]
BATTERY_PERCENT = 87


def spec_for(dev: hid.Device) -> MouseSpec | None:
    if dev.pid == OMNI_PID:
        return OMNI_MODELS.get(PAIRED[0]) if PAIRED else None
    for s in MODELS.values():
        if s.pid == dev.pid:
            return s
    return None


def respond(dev: hid.Device, packet: bytes) -> bytes | None:
    if dev.pid in HEADSETS:
        return headset_response(dev, packet)
    if dev.pid == OMNI_PID and packet[0] == 0x01:           # pair list
        out = bytearray(64)
        out[0:4] = packet[0:4]
        for i, pid in enumerate(PAIRED[:12]):
            out[5 + i * 4] = pid & 0xFF
            out[6 + i * 4] = pid >> 8
        return bytes(out)
    if dev.pid == OMNI_PID and packet[1:4] == b"\x7d\x20\x02":   # booster query
        out = bytearray(64)
        out[0:4] = packet[0:4]
        out[5] = 1 if BOOSTER else 0
        return bytes(out)
    spec = spec_for(dev)
    if spec is None:
        return None
    return mouse_response(spec, packet)


def mouse_response(spec: MouseSpec, packet: bytes) -> bytes:
    n = len(packet)
    out = bytearray(n)
    out[0:4] = packet[0:4]
    cmd, sub = packet[1], packet[2]
    if cmd != 0x12:
        return bytes(out)                                   # a write: echo the header
    legacy = "poll9" in spec.quirks
    if sub == 0x07:                                         # battery / energy
        carry = "carry_power" in spec.quirks
        if carry:
            out[5], out[7] = 3, 3
        else:
            out[5] = 3 if spec.battery_scale == 25 else BATTERY_PERCENT
            out[6] = 3
            out[7] = 1 if spec.lowbatt_scale == 25 else 20
        out[10] = 0
    elif sub == 0x00:                                       # profile
        out[10] = out[11] = 0
        out[12] = 1
        out[19] = 4
        if "profile_10_11" in spec.quirks:
            out[10], out[11] = 0, 1
    elif sub == 0x04 and packet[3] == 0x00:                 # dpi (plain), polling, angle, debounce
        if not spec.xy_dpi:
            for i in range(spec.dpi_profiles):
                d = min(DPI_SAMPLE[i], spec.max_dpi) // spec.dpi_inc - 1
                out[5 + i * 2], out[6 + i * 2] = d & 0xFF, d >> 8
        if "angle13" in spec.quirks:
            out[9], out[11], out[13] = 3, 3, 0
        elif legacy:
            out[9] = 3
        else:
            out[13], out[15], out[17] = 3, 3, 0
    elif sub == 0x04 and packet[3] == 0x02:                 # xy dpi
        for i in range(spec.dpi_profiles):
            d = min(DPI_SAMPLE[i], spec.max_dpi) // spec.dpi_inc - 1
            out[5 + i * 4], out[6 + i * 4] = d & 0xFF, d >> 8
            out[7 + i * 4], out[8 + i * 4] = d & 0xFF, d >> 8
    elif sub == 0x04 and packet[3] == 0x03:                 # dpi colours
        for i in range(spec.dpi_profiles):
            out[5 + i * 3:8 + i * 3] = bytes(COLORS[i])
    elif sub == 0x04 and packet[3] == 0x01:                 # acceleration
        out[5], out[7] = 3, 2
    elif sub == 0x04 and packet[3] == 0x04:                 # motion sync
        out[5] = 0
    elif sub == 0x06:                                       # lift-off distance
        out[5] = out[8] = 0
    elif sub == 0x14:                                       # zone mode
        out[5], out[6] = 0, 5
        out[7] = (1600 // spec.dpi_inc - 1) & 0xFF
        out[8] = (1600 // spec.dpi_inc - 1) >> 8
    elif sub == 0x03:                                       # lighting
        bright = spec.max_brightness if spec.max_brightness <= 4 else 80
        if spec.light_read == "balteus":
            out[5], out[7], out[10:13] = 0, bright, bytes((0, 128, 255))
        elif spec.light_read in ("multi", "pink"):
            for i, z in enumerate(spec.zones):
                off = 5 + int(z) * 5
                out[off:off + 5] = bytes([0, bright, *COLORS[i % 4]])
            out[23] = 7
        else:
            idx = packet[3]
            out[5], out[6] = 0, bright
            out[7:10] = bytes(COLORS[idx % 4])
            out[13] = 7
    elif sub == 0x05:                                       # button bindings
        slots = bd.SLOTS[spec.slots]
        for slot, (src, _n) in slots.items():
            if 5 + slot * 2 + 1 < n:
                out[5 + slot * 2], out[6 + slot * 2] = src & 0xFF, src >> 8
    return bytes(out)


def headset_response(dev: hid.Device, packet: bytes) -> bytes:
    """Headsets echo every command; the reads answer with upstream's test data (AsusHeadset.FakeResponse)."""
    out = bytearray(len(packet))
    out[0:5] = packet[0:5]
    # the protocol bytes start after the report id slot; without a report id the channel puts a 0 in front
    cmd = bytes(packet[1:3])
    speednova = dev.pid == 0x1AD3
    if cmd == b"\x12\x07":
        out[5:9] = bytes([0, 80, 75, 60]) if speednova else bytes([5, 77, 20, 1])
    elif cmd == b"\x12\x08":
        out[5] = 1
    elif cmd == b"\x12\x13":
        out[5] = 1
    elif cmd == b"\x12\x03":
        out[5:10] = bytes([0, 2, 255, 0, 64]) if speednova else bytes([1, 100, 255, 0, 64])
    elif cmd == b"\x12\x21":
        out[5] = 1
        out[6:16] = bytes([50, 50, 100, 100, 50, 50, 50, 50, 66, 66])
    elif cmd == b"\x12\x24":
        out[5] = 1
    elif cmd == b"\x12\x19":
        out[5] = 10
    elif cmd == b"\x41\x20":
        out[5:7] = bytes([1, 1])
    elif cmd == b"\x12\x28":
        out[5] = 1
    return bytes(out)


def feature_response(dev: hid.Device, rid: int, n: int) -> bytes | None:
    """The Strix Go 2.4 dongle's battery answer: 3.9 V (75 %), auto power off after 10 minutes."""
    if dev.pid != 0x18D6 or rid != 0xFF:
        return None
    out = bytearray(n)
    out[0], out[1] = 0xFF, 0x1B
    out[11], out[12] = 3900 & 0xFF, 3900 >> 8
    out[21], out[22] = 600 & 0xFF, 600 >> 8
    return bytes(out)


def install():
    from . import channel
    if channel.RESPONDER is None:
        channel.RESPONDER = respond
    if hid.FEATURE_RESPONDER is None:
        hid.FEATURE_RESPONDER = feature_response


_ = (Mode, Zone, HARPE2_PID)
