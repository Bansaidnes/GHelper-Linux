"""Value types of the ASUS mouse protocol (app/Peripherals/Mouse/AsusMouse.cs): enums, lighting and DPI
records, and the GMP1 profile blob they export to. Colours are (r, g, b) tuples."""
from __future__ import annotations

import struct
from dataclasses import dataclass
from enum import IntEnum

Color = tuple[int, int, int]


class PowerOff(IntEnum):
    MINUTES1 = 0
    MINUTES2 = 1
    MINUTES3 = 2
    MINUTES5 = 3
    MINUTES10 = 4
    NEVER = 0xFF


class Debounce(IntEnum):
    OFF = 0x00
    MS8 = 0x01
    MS12 = 0x02
    MS16 = 0x03
    MS20 = 0x04
    MS24 = 0x05
    MS28 = 0x06
    MS32 = 0x07


DEBOUNCE_MS = {Debounce.MS8: 8, Debounce.MS12: 12, Debounce.MS16: 16, Debounce.MS20: 20, Debounce.MS24: 24,
               Debounce.MS28: 28, Debounce.MS32: 32}


class PollingRate(IntEnum):
    HZ125 = 0
    HZ250 = 1
    HZ500 = 2
    HZ1000 = 3
    HZ2000 = 4
    HZ4000 = 5
    HZ8000 = 6
    HZ16000 = 7


POLLING_NAMES = ["125 Hz", "250 Hz", "500 Hz", "1000 Hz", "2000 Hz", "4000 Hz", "8000 Hz", "16000 Hz"]
BOOSTER_RATES = (PollingRate.HZ125, PollingRate.HZ250, PollingRate.HZ500, PollingRate.HZ1000, PollingRate.HZ2000,
                 PollingRate.HZ4000, PollingRate.HZ8000)


class LiftOff(IntEnum):
    LOW = 0
    HIGH = 1


class Direction(IntEnum):
    CLOCKWISE = 0
    COUNTER_CLOCKWISE = 1


class Speed(IntEnum):
    SLOW = 0x9
    MEDIUM = 0x7
    FAST = 0x5


class Mode(IntEnum):
    OFF = 0xF0
    STATIC = 0x0
    BREATHING = 0x1
    COLOR_CYCLE = 0x2
    RAINBOW = 0x3
    REACT = 0x4
    COMET = 0x5
    BATTERY_STATE = 0x6


class Zone(IntEnum):
    LOGO = 0
    SCROLLWHEEL = 1
    UNDERGLOW = 2
    ALL = 3
    DOCK = 4


MODE_NAMES = {Mode.STATIC: "Static", Mode.BREATHING: "Breathe", Mode.COLOR_CYCLE: "Color Cycle",
              Mode.RAINBOW: "Rainbow", Mode.REACT: "React", Mode.COMET: "Comet",
              Mode.BATTERY_STATE: "Battery State", Mode.OFF: "Off"}
ZONE_NAMES = {Zone.LOGO: "Logo", Zone.SCROLLWHEEL: "Scrollwheel", Zone.UNDERGLOW: "Underglow", Zone.ALL: "All",
              Zone.DOCK: "Dock"}


def argb(c: Color) -> int:
    """Color.ToArgb() as an unsigned int (alpha 255)."""
    return 0xFF000000 | (c[0] << 16) | (c[1] << 8) | c[2]


def from_argb(v: int) -> Color:
    return ((v >> 16) & 0xFF, (v >> 8) & 0xFF, v & 0xFF)


@dataclass
class LightingSetting:
    mode: Mode = Mode.STATIC
    brightness: int = 25
    color: Color = (255, 0, 0)
    random_color: bool = False
    speed: Speed = Speed.MEDIUM
    direction: Direction = Direction.CLOCKWISE

    def export(self) -> bytes:
        """12 bytes: mode, brightness i32, ARGB i32, random bool, speed, direction."""
        return (bytes([int(self.mode) & 0xFF]) + struct.pack("<i", self.brightness)
                + struct.pack("<I", argb(self.color)) + bytes([1 if self.random_color else 0, int(self.speed),
                                                               int(self.direction)]))

    def load(self, blob: bytes) -> bool:
        if len(blob) != 12:
            return False
        try:
            self.mode = Mode(blob[0])
            self.brightness = struct.unpack_from("<i", blob, 1)[0]
            self.color = from_argb(struct.unpack_from("<I", blob, 5)[0])
            self.random_color = blob[9] != 0
            self.speed = Speed(blob[10])
            self.direction = Direction(blob[11])
        except ValueError:
            return False
        return True

    def copy(self) -> LightingSetting:
        return LightingSetting(self.mode, self.brightness, self.color, self.random_color, self.speed, self.direction)

    def __eq__(self, o):
        return isinstance(o, LightingSetting) and (self.mode, self.brightness, self.color, self.random_color,
                                                   self.speed, self.direction) == \
            (o.mode, o.brightness, o.color, o.random_color, o.speed, o.direction)

    __hash__ = None  # type: ignore[assignment]

    def __str__(self):
        return (f"LightingMode: {self.mode.name}, Color {self.color}, Brightness: {self.brightness}%, "
                f"Speed: {self.speed.name}, Random: {self.random_color}, Direction: {self.direction.name}")


@dataclass
class DpiSetting:
    dpi: int = 800
    color: Color = (255, 0, 0)

    def export(self) -> bytes:
        return struct.pack("<I", self.dpi) + struct.pack("<I", argb(self.color))

    def load(self, blob: bytes) -> bool:
        if len(blob) != 8:
            return False
        self.dpi = struct.unpack_from("<I", blob, 0)[0]
        self.color = from_argb(struct.unpack_from("<I", blob, 4)[0])
        return True

    def copy(self) -> DpiSetting:
        return DpiSetting(self.dpi, self.color)
