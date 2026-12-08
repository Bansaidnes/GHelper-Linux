"""ASUS ROG / TUF / ProArt mouse protocol, a port of app/Peripherals/Mouse/AsusMouse.cs.

Packets are `[report id, command, sub-command, ...]` padded to the model's packet size, written as an output
report; the mouse answers with an input report that starts with the same three bytes. One class serves every
model; MouseSpec (spec.py / models.py) holds what differs between them."""
from __future__ import annotations

import logging
import struct
import threading
import time

from ... import hid
from . import bindings as bd
from .channel import Channel, ChannelTimeout
from .spec import MouseSpec
from .values import (BOOSTER_RATES, DEBOUNCE_MS, POLLING_NAMES, Color, Debounce, Direction, DpiSetting, LiftOff,
                     LightingSetting, Mode, PollingRate, PowerOff, Speed, Zone)

log = logging.getLogger("ghelper")

MAGIC = b"GMP1"          # G-Helper Mouse Profile v1
BALTEUS_RAINBOW = bytes([0xF5, 0x00, 0xFF, 0x00, 0x06, 0xFF, 0x00, 0xFA, 0xFF, 0x01, 0xFF, 0x00, 0xFF, 0xF6, 0x00,
                         0xFF, 0x78, 0x07, 0xFF, 0x00, 0x0D])
SPEEDS = (Speed.SLOW, Speed.MEDIUM, Speed.FAST)


def _valid_speed(b: int) -> Speed:
    return Speed(b) if b in (0x9, 0x7, 0x5) else Speed.MEDIUM


def _valid_direction(b: int) -> Direction:
    return Direction(b) if b in (0, 1) else Direction.CLOCKWISE


class AsusMouse:
    def __init__(self, spec: MouseSpec, dev: hid.Device, cfg: dict | None = None, save=None):
        self.spec = spec
        self.dev = dev
        self.cfg = cfg if cfg is not None else {}
        self._save = save or (lambda: None)
        self.channel = Channel(dev, spec.report_id, spec.packet_size)
        self.lock = threading.RLock()
        self.busy = 0
        self.io_ended = 0.0
        self.path = dev.node
        # --- state, same names as upstream (snake_case)
        self.ready = False
        self.battery = 0
        self.charging = False
        self.lighting = [LightingSetting() for _ in range(max(1, len(spec.zones)))]
        self.low_battery_warning = 0
        self.power_off = PowerOff.NEVER
        self.lift_off = LiftOff.LOW
        self.dpi_profile = 1
        self.dpi_count = spec.dpi_profiles
        self.dpi = [DpiSetting() for _ in range(spec.dpi_profiles)]
        self.profile = 0
        self.polling = PollingRate.HZ125
        self.angle_snapping = False
        self.angle_adjust = 0
        self.debounce = Debounce.MS12
        self.acceleration = 0
        self.deceleration = 0
        self.motion_sync = False
        self.zone_mode = False
        self.zone_dpi = 1600
        self.zone_polling = PollingRate.HZ4000
        self.bindings = [0] * 16
        self.bindings_ready = False
        self.booster = False
        self.on_disconnect = None       # callable(mouse)
        self.on_change = None           # callable(mouse): battery / readiness changed

    # ================================================================= identity
    @property
    def name(self) -> str:
        return self.spec.name

    @property
    def key(self):
        return (self.spec.vid, self.spec.pid, self.path)

    def __repr__(self):
        return f"<AsusMouse {self.name} {self.path}>"

    def close(self):
        self.channel.close()

    # capability accessors, named after upstream's Has*/Max* methods -------------------------------
    def has_battery(self): return self.spec.has_battery
    def has_auto_power_off(self): return self.spec.auto_off
    def has_low_battery_warning(self): return self.spec.low_batt
    def has_profiles(self): return self.spec.has_profiles
    def has_angle_snapping(self): return self.spec.angle_snap
    def has_angle_tuning(self): return self.spec.angle_tune
    def has_acceleration(self): return self.spec.accel
    def has_deceleration(self): return self.spec.decel
    def has_lift_off(self): return self.spec.lift_off
    def has_debounce(self): return self.spec.debounce
    def has_motion_sync(self): return self.spec.motion_sync
    def has_zone_mode(self): return self.spec.zone_mode
    def has_rgb(self): return self.spec.rgb
    def has_dpi_colors(self): return self.spec.dpi_colors
    def has_xy_dpi(self): return self.spec.xy_dpi
    def has_bindings(self): return bool(self.spec.bindings)
    def has_speed_shift(self): return self.spec.speed_shift
    def can_change_dpi_count(self): return self.spec.change_dpi_count
    def can_set_polling(self): return bool(self.spec.polling)
    def profile_count(self): return self.spec.profiles
    def dpi_profile_count(self): return self.spec.dpi_profiles
    def max_dpi(self): return self.spec.max_dpi
    def min_dpi(self): return self.spec.min_dpi
    def dpi_increment(self): return self.spec.dpi_inc
    def max_brightness(self): return self.spec.max_brightness
    def low_battery_step(self): return self.spec.low_batt_step
    def low_battery_max(self): return self.spec.low_batt_max
    def angle_min(self): return self.spec.tune_min
    def angle_max(self): return self.spec.tune_max
    def angle_step(self): return self.spec.tune_step
    def max_acceleration(self): return self.spec.max_accel
    def max_deceleration(self): return self.spec.max_decel
    def zones(self): return list(self.spec.zones)
    def binding_groups(self): return bd.GROUPS[self.spec.bindings] if self.spec.bindings else []
    def button_slots(self): return bd.SLOTS[self.spec.slots]

    def can_change_dpi_profile(self) -> bool:
        s = self.spec
        return s.dpi_switch if s.dpi_switch is not None else s.dpi_profiles > 1

    def supported_polling(self) -> list[PollingRate]:
        if self.spec.booster and self.booster:
            return list(BOOSTER_RATES)
        return list(self.spec.polling)

    def polling_name(self, rate: PollingRate) -> str:
        return POLLING_NAMES[int(rate)]

    def polling_index(self, rate: PollingRate) -> int:
        try:
            return self.supported_polling().index(rate)
        except ValueError:
            return -1

    def debounce_ms(self, d: Debounce) -> int:
        return DEBOUNCE_MS.get(d, 0)

    min_debounce = Debounce.MS12
    max_debounce = Debounce.MS32

    # ================================================================= low level
    def _set_ready(self, ready: bool):
        changed = ready != self.ready
        self.ready = ready
        if changed and self.on_change:
            self.on_change(self)

    def _gone(self):
        log.info("%s: disconnected", self.name)
        self.channel.close()
        if self.on_disconnect:
            self.on_disconnect(self)

    @staticmethod
    def hexs(p: bytes) -> str:
        return " ".join(f"{b:02x}" for b in p)

    def write_for_response(self, packet: bytes, match: int = 3) -> bytes | None:
        """AsusMouse.WriteForResponse: send, then read until the answer echoes the command bytes."""
        with self.lock:
            self.busy += 1
            try:
                return self._exchange(bytes(packet), match)
            finally:
                self.io_ended = time.monotonic()
                self.busy -= 1

    def _exchange(self, packet: bytes, match: int) -> bytes | None:
        ch = self.channel
        size = self.spec.packet_size
        packet = packet[:size].ljust(size, b"\0")
        ch.drain()
        for _ in range(3):
            try:
                ch.write(packet)
                resp = ch.read()
                if resp[1] == 0xFF and resp[2] == 0xAA:              # IsMouseError
                    if not (packet[1] == 0x12 and packet[2] == 0x07):
                        log.info("%s: mouse returned error (FF AA), packet not supported by the firmware",
                                 self.name)
                    return resp
                if resp[1] == 0 and resp[2] == 0 and resp[3] == 0:
                    log.info("%s: received empty packet", self.name)
                    return None
                stale = 0
                while (resp[0] != packet[0] or resp[1] != packet[1] or resp[2] != packet[2]
                       or (match >= 4 and resp[3] != packet[3])):
                    stale += 1
                    if stale > 16:
                        return None
                    resp = ch.read()
                return resp
            except ChannelTimeout:
                continue
            except hid.HidError as e:
                log.info("%s: %s", self.name, e)
                self._gone()
                return None
        return None

    def _pkt(self, *body: int) -> bytes:
        return bytes([self.spec.report_id, *body])

    # ================================================================= synchronise
    def synchronize(self):
        """SynchronizeDevice(): everything the settings window shows."""
        s = self.spec
        if s.light_write == "dock":
            self.dpi = []
            self._set_ready(True)
            return
        self.dpi = [DpiSetting() for _ in range(s.dpi_profiles)]
        if s.light_read == "balteus":
            self._set_ready(True)
            self.read_lighting()
            return
        self.read_battery()
        if s.has_battery and self.battery <= 0 and not self.charging:
            self._set_ready(False)       # only the receiver answers: the mouse sleeps or is off
            return
        self._set_ready(True)
        self.read_profile()
        self.read_dpi()
        self.read_polling()
        self.read_lift_off()
        self.read_debounce()
        self.read_acceleration()
        self.read_lighting()
        self.read_motion_sync()
        self.read_zone_mode()
        self.read_bindings()

    # ================================================================= battery
    def parse_battery(self, p: bytes) -> int:
        if p[1] == 0x12 and p[2] == 0x07:
            return (p[7] if "carry_power" in self.spec.quirks else p[5]) * self.spec.battery_scale
        return -1

    def read_battery(self):
        s = self.spec
        if not s.has_battery and not s.auto_off:
            return
        p = self.write_for_response(self._pkt(0x12, 0x07))
        if p is None:
            return
        ok = p[1] == 0x12 and p[2] == 0x07
        if s.has_battery:
            self.battery = self.parse_battery(p)
            self.charging = ok and p[10] > 0
            was = self.ready
            self._set_ready(self.battery > 0)
            if not self.ready:
                if was:
                    log.info("%s: device gone", self.name)
                return
            log.info("%s: battery %d%% charging=%s", self.name, self.battery, self.charging)
            if self.on_change:
                self.on_change(self)
        if s.auto_off:
            b = p[5] if "carry_power" in s.quirks else p[6]
            self.power_off = PowerOff(b) if b in PowerOff._value2member_map_ else PowerOff.NEVER
            if not ok:
                self.power_off = PowerOff.NEVER
        if s.low_batt:
            self.low_battery_warning = (p[7] * s.lowbatt_scale) if ok else 0

    def energy_packet(self, low: int, off: PowerOff) -> bytes:
        rid = 0 if "carry_power" in self.spec.quirks else self.spec.report_id
        return bytes([rid, 0x51, 0x37, 0x00, 0x00, int(off) & 0xFF, 0x00, (low // self.spec.lowbatt_scale) & 0xFF])

    def set_energy(self, low: int, off: PowerOff):
        if not self.spec.auto_off and not self.spec.low_batt:
            return
        self.write_for_response(self.energy_packet(low, off))
        self.flush()
        self.power_off = off
        self.low_battery_warning = low

    # ================================================================= profile
    def read_profile(self):
        if not self.spec.has_profiles:
            return
        p = self.write_for_response(self._pkt(0x12, 0x00), 4)
        if p is None:
            return
        carry = "profile_10_11" in self.spec.quirks
        if p[1] == 0x12 and p[2] == 0x00 and p[3] == 0x00:
            self.profile = p[10] if carry else p[11]
        else:
            self.profile = 0
        if self.spec.dpi_profiles > 1:
            if p[1] == 0x12 and p[2] == 0x00 and p[3] == 0x00:
                self.dpi_profile = (p[11] if carry else p[12]) + (1 if "dpi_plus1" in self.spec.quirks else 0)
            else:
                self.dpi_profile = 1
            self.dpi_profile = max(1, self.dpi_profile)
            if self.spec.change_dpi_count and 2 <= p[19] <= 4:
                self.dpi_count = p[19]

    def set_profile(self, profile: int):
        if not self.spec.has_profiles:
            return
        if profile > self.spec.profiles or profile < 0:
            log.info("%s: profile %d is invalid", self.name, profile)
            return
        self.write_for_response(self._pkt(0x50, 0x02, profile))
        self.flush()
        self.profile = profile

    # ================================================================= polling / angle
    def _hdr04(self, p) -> bool:
        return p[1] == 0x12 and p[2] == 0x04 and p[3] == 0x00

    def parse_polling(self, p: bytes) -> PollingRate:
        q = self.spec.quirks
        if "poll9" in q:
            return self._rate(p[9]) if self._hdr04(p) else PollingRate.HZ125
        if self._hdr04(p):
            raw = p[13]
            if self.booster:
                hi = (raw >> 4) & 0x0F
                r = self._rate(hi if hi > 0 else raw & 7)
            else:
                r = self._rate(raw & 7)
        else:
            r = PollingRate.HZ125
        sup = self.supported_polling()
        if sup and r not in sup:
            return max(sup)
        return r

    @staticmethod
    def _rate(b: int) -> PollingRate:
        return PollingRate(b) if 0 <= b <= 7 else PollingRate.HZ125

    def read_polling(self):
        if not self.can_set_polling():
            return
        p = self.write_for_response(self._pkt(0x12, 0x04, 0x00), 4)
        if p is None:
            return
        self.polling = self.parse_polling(p)
        if self.spec.angle_snap:
            legacy = "angle13" in self.spec.quirks
            self.angle_snapping = self._hdr04(p) and p[13 if legacy else 17] == 0x01
            if self.spec.angle_tune:
                v = (p[20] << 8 | p[19]) if self._hdr04(p) else 0
                self.angle_adjust = struct.unpack("<h", struct.pack("<H", v))[0]

    def set_polling(self, rate: PollingRate):
        if not self.can_set_polling() or rate not in self.supported_polling():
            return
        sub = 0x02 if "poll_cmd02" in self.spec.quirks else 0x04
        self.write_for_response(self._pkt(0x51, 0x31, sub, 0x00, int(rate)))
        self.flush()
        self.polling = rate

    def set_angle_snapping(self, on: bool):
        if not self.spec.angle_snap:
            return
        sub = 0x04 if "angle_cmd04" in self.spec.quirks else 0x06
        self.write_for_response(self._pkt(0x51, 0x31, sub, 0x00, 1 if on else 0))
        self.flush()
        self.angle_snapping = on

    def set_angle_adjust(self, deg: int):
        if not self.spec.angle_tune:
            return
        if deg < self.spec.tune_min or deg > self.spec.tune_max:
            return
        self.write_for_response(self._pkt(0x51, 0x31, 0x0B, 0x00, deg & 0xFF, (deg >> 8) & 0xFF))
        self.flush()
        self.angle_adjust = deg

    # ================================================================= acceleration
    def read_acceleration(self):
        if not self.spec.accel and not self.spec.decel:
            return
        p = self.write_for_response(self._pkt(0x12, 0x04, 0x01))
        if p is None:
            return
        ok = p[1] == 0x12 and p[2] == 0x04 and p[3] == 0x01
        if self.spec.accel:
            self.acceleration = p[5] if ok else 0
        if self.spec.decel:
            self.deceleration = p[7] if ok else 0

    def set_acceleration(self, v: int):
        if not self.spec.accel or v > self.spec.max_accel or v < 0:
            return
        self.write_for_response(self._pkt(0x51, 0x31, 0x07, 0x00, v))
        self.flush()
        self.acceleration = v

    def set_deceleration(self, v: int):
        if not self.spec.decel or v > self.spec.max_decel or v < 0:
            return
        self.write_for_response(self._pkt(0x51, 0x31, 0x08, 0x00, v))
        self.flush()
        self.deceleration = v

    # ================================================================= DPI
    def set_dpi_profile(self, profile: int):
        """Profiles count from 1."""
        if not self.can_change_dpi_profile():
            self.dpi_profile = profile
            return
        if profile > self.dpi_count or profile < 1:
            return
        value = profile - 1 if "dpi_alt_cmds" in self.spec.quirks else profile
        self.write_for_response(self._pkt(0x51, 0x31, 0x09, 0x00, value))
        self.flush()
        self.dpi_profile = profile

    def read_dpi(self):
        s = self.spec
        p = self.write_for_response(self._pkt(0x12, 0x04, 0x02 if s.xy_dpi else 0x00), 4)
        if p is None:
            return
        if p[1] == 0x12 and p[2] == 0x04 and p[3] == (0x02 if s.xy_dpi else 0x00):
            for i in range(s.dpi_profiles):
                off = 5 + i * (4 if s.xy_dpi else 2)
                self.dpi[i].dpi = (p[off + 1] << 8 | p[off]) * s.dpi_inc + s.dpi_inc
        if s.dpi_colors:
            p = self.write_for_response(self._pkt(0x12, 0x04, 0x03), 4)
            if p is None:
                return
            if p[1] == 0x12 and p[2] == 0x04 and p[3] == 0x03:
                for i in range(s.dpi_profiles):
                    off = 5 + i * 3
                    self.dpi[i].color = (p[off], p[off + 1], p[off + 2])

    def dpi_packet(self, d: DpiSetting, profile: int) -> bytes | None:
        s = self.spec
        if d is None or d.dpi > s.max_dpi or d.dpi < s.min_dpi:
            return None
        enc = (d.dpi - s.dpi_inc) // s.dpi_inc
        pk = [0x51, 0x31, profile - 1, 0x00, enc & 0xFF, (enc >> 8) & 0xFF]
        if s.dpi_colors:
            pk += list(d.color)
        return self._pkt(*pk)

    def set_dpi(self, d: DpiSetting, profile: int):
        """SetDPIForProfile; `profile` counts from 1."""
        if profile > self.spec.dpi_profiles or profile < 1:
            return
        pk = self.dpi_packet(d, profile)
        if pk is None:
            return
        self.write_for_response(pk)
        self.flush()
        self.dpi[profile - 1] = d

    def set_dpi_count(self, count: int):
        if count < 2 or count > 4:
            return
        self.write_for_response(self._pkt(0x51, 0x31, 0x0A, 0x00, count))
        for i in range(count):
            pk = self.dpi_packet(self.dpi[i], i + 1) if i < len(self.dpi) else None
            if pk:
                self.write_for_response(pk)
        self.flush()
        self.dpi_count = count

    def add_dpi_profile(self):
        if self.dpi_count >= 4:
            return
        i = self.dpi_count
        if i == 2:
            self.dpi[i] = DpiSetting(1600, (0, 0, 255))
        elif i == 3:
            self.dpi[i] = DpiSetting(3200, (0, 128, 0))
        self.set_dpi_count(self.dpi_count + 1)

    def delete_dpi_profile(self, index: int):
        if self.dpi_count <= 2 or index < 0 or index >= self.dpi_count:
            return
        for i in range(index, self.dpi_count - 1):
            self.dpi[i] = self.dpi[i + 1].copy()
        self.dpi[self.dpi_count - 1] = DpiSetting()
        self.set_dpi_count(self.dpi_count - 1)
        if self.dpi_profile > self.dpi_count:
            self.dpi_profile = self.dpi_count

    # ================================================================= lift-off / debounce / motion sync / zone
    def read_lift_off(self):
        if not self.spec.lift_off:
            return
        p = self.write_for_response(self._pkt(0x12, 0x06))
        if p is None:
            return
        if p[1] != 0x12 or p[2] != 0x06:
            self.lift_off = LiftOff.LOW
        else:
            b = p[5] if "liftoff5" in self.spec.quirks else p[8]
            self.lift_off = LiftOff(b) if b in (0, 1) else LiftOff.HIGH

    def set_lift_off(self, v: LiftOff):
        if not self.spec.lift_off:
            return
        if "liftoff5" in self.spec.quirks:
            pk = bytes([0x00, 0x51, 0x35, 0x00, 0x00, int(v)])
        else:                                       # also resets the calibration to default
            pk = self._pkt(0x51, 0x35, 0xFF, 0x00, 0xFF, int(v))
        self.write_for_response(pk)
        self.flush()
        self.lift_off = v

    def read_debounce(self):
        if not self.spec.debounce:
            return
        p = self.write_for_response(self._pkt(0x12, 0x04, 0x00))
        if p is None:
            return
        if not self._hdr04(p):
            self.debounce = self.min_debounce
            return
        b = p[11] if "debounce11" in self.spec.quirks else p[15]
        self.debounce = Debounce(min(max(b, int(self.min_debounce)), int(self.max_debounce)))

    def set_debounce(self, d: Debounce):
        if not self.spec.debounce:
            return
        sub = 0x03 if "debounce_cmd03" in self.spec.quirks else 0x05
        self.write_for_response(self._pkt(0x51, 0x31, sub, 0x00, int(d)))
        self.flush()
        self.debounce = d

    def read_motion_sync(self):
        if not self.spec.motion_sync:
            return
        p = self.write_for_response(self._pkt(0x12, 0x04, 0x04))
        if p is not None:
            self.motion_sync = p[1] == 0x12 and p[2] == 0x04 and p[3] == 0x04 and p[5] == 0x01

    def set_motion_sync(self, on: bool):
        if not self.spec.motion_sync:
            return
        if self.polling == PollingRate.HZ8000 and on:     # not possible at 8000 Hz
            return
        self.write_for_response(self._pkt(0x51, 0x31, 0x12, 0x00, 1 if on else 0))
        self.flush()
        self.motion_sync = on

    def zone_mode_packet(self, enabled: bool) -> bytes:
        v = (self.zone_dpi - self.spec.dpi_inc) // self.spec.dpi_inc
        return self._pkt(0x51, 0x44, 0x00, 0x00, 1 if enabled else 0, int(self.zone_polling), v & 0xFF,
                         (v >> 8) & 0xFF)

    def read_zone_mode(self):
        if not self.spec.zone_mode:
            return
        p = self.write_for_response(self._pkt(0x12, 0x14))
        if p is not None and p[1] == 0x12 and p[2] == 0x14:
            self.zone_mode = p[5] == 0x01
            self.zone_polling = self._rate(p[6])
            self.zone_dpi = (p[7] | (p[8] << 8)) * self.spec.dpi_inc + self.spec.dpi_inc

    def set_zone_mode(self, on: bool):
        if not self.spec.zone_mode:
            return
        self.write_for_response(self.zone_mode_packet(on))
        self.flush()
        self.zone_mode = on

    def update_zone_dpi(self, dpi: int):
        if not self.spec.zone_mode or not self.zone_mode:
            return
        self.zone_dpi = dpi
        self.write_for_response(self.zone_mode_packet(True))
        self.flush()

    def update_zone_polling(self, rate: PollingRate):
        if not self.spec.zone_mode or not self.zone_mode:
            return
        self.zone_polling = rate
        self.write_for_response(self.zone_mode_packet(True))
        self.flush()

    # ================================================================= lighting
    def index_for_mode(self, m: Mode) -> int:
        s = self.spec
        if s.light_write == "dock":
            return {Mode.COLOR_CYCLE: 0x04, Mode.RAINBOW: 0x05}.get(m, int(m) & 0xFF)
        if m == Mode.OFF and s.off_index is not None:
            return s.off_index
        if m == Mode.REACT:
            return s.react_index
        return int(m) & 0xFF

    def mode_for_index(self, b: int) -> Mode:
        s = self.spec
        if s.light_read == "balteus":
            return Mode(b) if b <= 6 and Mode(b) in s.modes else Mode.OFF
        if s.react_index != 0x04 and b == s.react_index:
            return Mode.REACT
        return Mode.OFF if b > 0x06 else Mode(b)

    def mode_supported(self, m: Mode) -> bool:
        return m in self.spec.modes

    def mode_supported_for_zone(self, m: Mode, z: Zone) -> bool:
        if z == Zone.ALL or self.spec.zone_any_mode:
            return True
        return m in (Mode.STATIC, Mode.BREATHING, Mode.COLOR_CYCLE, Mode.REACT)

    def supports_random(self, m: Mode) -> bool:
        return m == (Mode.BREATHING if self.spec.light_write == "balteus" else Mode.COMET)

    def supports_direction(self, m: Mode) -> bool:
        if self.spec.light_write == "balteus":
            return False
        return m in (Mode.RAINBOW, Mode.COMET)

    def supports_speed(self, m: Mode) -> bool:
        return m == Mode.RAINBOW and self.spec.light_write not in ("balteus", "dock")

    def supports_color(self, m: Mode) -> bool:
        return m in (Mode.STATIC, Mode.BREATHING, Mode.COMET, Mode.REACT)

    def zone_index(self, z: Zone) -> int:
        zs = self.spec.zones
        return zs.index(z) if z in zs else 0

    def lighting_for(self, z: Zone) -> LightingSetting:
        return self.lighting[0 if z == Zone.ALL else self.zone_index(z)]

    def is_zoned(self) -> bool:
        return len(self.lighting) >= 2 and any(self.lighting[i] != self.lighting[i - 1]
                                               for i in range(1, len(self.lighting)))

    def read_lighting_packet(self, zone: Zone) -> bytes:
        if self.spec.light_read in ("multi", "pink"):
            return bytes([0x00, 0x12, 0x03, 0x00])
        idx = 0 if zone == Zone.ALL else self.zone_index(zone)
        return self._pkt(0x12, 0x03, idx)

    def _parse_light(self, p: bytes) -> LightingSetting | None:
        """Standard single-zone answer (also Balteus)."""
        if p[1] != 0x12 or p[2] != 0x03:
            return None
        s = self.spec
        if s.light_read == "balteus":
            m = self.mode_for_index(p[5])
            return LightingSetting(mode=m, brightness=min(p[7], s.max_brightness),
                                   random_color=(p[5] == int(Mode.BREATHING) and p[8] == 2),
                                   color=(p[10], p[11], p[12]))
        m = self.mode_for_index(p[5])
        return LightingSetting(
            mode=m, brightness=p[6], color=(p[7], p[8], p[9]),
            direction=_valid_direction(p[11]) if self.supports_direction(m) else Direction.CLOCKWISE,
            random_color=self.supports_random(m) and p[12] == 1,
            speed=_valid_speed(p[13]) if self.supports_speed(m) else Speed.MEDIUM)

    def _parse_multi(self, p: bytes, zone: Zone) -> LightingSetting | None:
        if p[1] != 0x12 or p[2] != 0x03:
            return None
        off = 5 + int(zone) * 5
        m = self.mode_for_index(p[off])
        ls = LightingSetting(mode=m, brightness=p[off + 1], color=(p[off + 2], p[off + 3], p[off + 4]))
        if self.spec.light_extras:
            ls.direction = _valid_direction(p[21]) if self.supports_direction(m) else Direction.CLOCKWISE
            ls.random_color = self.supports_random(m) and p[22] == 1
            ls.speed = _valid_speed(p[23]) if self.supports_speed(m) else Speed.MEDIUM
        return ls

    def _parse_pink(self, p: bytes, zone: Zone) -> LightingSetting | None:
        if p[1] != 0x12 or p[2] != 0x03:
            return None
        off = 5 + 9 + int(zone) * 9
        m = self.mode_for_index(p[off])
        ls = LightingSetting(mode=m, brightness=p[off + 1], color=(p[off + 3], p[off + 4], p[off + 5]))
        ls.direction = _valid_direction(p[32]) if self.supports_direction(m) else Direction.CLOCKWISE
        ls.random_color = self.supports_random(m) and p[33] == 1
        if p[12] == 0x03:       # rainbow uses other speed values on this mouse
            ls.speed = {0x3F: Speed.FAST, 0x64: Speed.MEDIUM, 0x8C: Speed.SLOW}.get(p[34], Speed.MEDIUM)
        else:
            ls.speed = _valid_speed(p[34]) if self.supports_speed(m) else Speed.MEDIUM
        return ls

    def read_lighting(self):
        s = self.spec
        if not s.rgb or s.light_read == "none":
            return
        zones = s.zones
        if s.light_read in ("multi", "pink"):
            p = self.write_for_response(self.read_lighting_packet(Zone.ALL))
            if p is None:
                return
            for i, z in enumerate(zones):
                ls = self._parse_multi(p, z) if s.light_read == "multi" else self._parse_pink(p, z)
                if ls is not None:
                    self.lighting[i] = ls
            return
        for i, z in enumerate(zones):
            p = self.write_for_response(self.read_lighting_packet(z))
            if p is None:
                return
            ls = self._parse_light(p)
            if ls is not None:
                self.lighting[i] = ls

    def lighting_packet(self, ls: LightingSetting, zone: Zone) -> bytes:
        s = self.spec
        w = s.light_write
        m = ls.mode
        if w == "balteus":
            speed = {Mode.STATIC: 0, Mode.RAINBOW: 14, Mode.COMET: 2}.get(m, 1)
            pattern = ((2 if ls.random_color else 0) if m == Mode.BREATHING else
                       0x71 if m == Mode.RAINBOW else 1 if m == Mode.COMET else 0xFF)
            pk = bytes([s.report_id, 0x51, 0x28, 0x00, 0x00, self.index_for_mode(m), speed,
                        min(ls.brightness, s.max_brightness), pattern, 0x00, *ls.color])
            return pk[:10] + BALTEUS_RAINBOW if m == Mode.RAINBOW else pk
        if w == "dock":
            speed = 0xFF if m == Mode.STATIC else 0x01
            direction = 0xFF if not self.supports_direction(m) else (1 if ls.direction == Direction.CLOCKWISE else 0)
            return bytes([s.report_id, 0x51, 0x00, 0x00, 0x00, self.index_for_mode(m),
                          min(ls.brightness, s.max_brightness), *ls.color, 0, 0, 0, speed, 0, 0, direction])
        if w == "impact":
            return self._pkt(0x51, 0x28, 0x00, 0x00, self.index_for_mode(m), ls.brightness & 0xFF, *ls.color)
        if w == "pink":
            speed = int(ls.speed) if self.supports_speed(m) else 0
            if m == Mode.RAINBOW:
                speed = 0x64
            speed = {Speed.SLOW: 0x8C, Speed.MEDIUM: 0x64, Speed.FAST: 0x3F}[ls.speed]
            return self._pkt(0x51, 0x28, int(zone), 0x00, self.index_for_mode(m), ls.brightness & 0xFF, 0x00,
                             *ls.color, 0x00, 0x00, 0x00,
                             int(ls.direction) if self.supports_direction(m) else 0,
                             1 if (ls.random_color and self.supports_random(m)) else 0, speed)
        if w == "gladius" and m == Mode.RAINBOW:
            speed = {Speed.SLOW: 0x3F, Speed.MEDIUM: 0x64, Speed.FAST: 0x8C}[ls.speed]
            return self._pkt(0x51, 0x28, int(zone), 0x00, self.index_for_mode(m), ls.brightness & 0xFF,
                             0xFF, 0x00, 0x00,
                             int(ls.direction) if self.supports_direction(m) else 0,
                             1 if (ls.random_color and self.supports_random(m)) else 0,
                             speed if self.supports_speed(m) else 0)
        if ls.brightness < 0 or ls.brightness > s.max_brightness:
            ls.brightness = s.max_brightness // 4
        if not self.mode_supported(ls.mode):
            ls.mode = Mode.COLOR_CYCLE
        m = ls.mode
        return self._pkt(0x51, 0x28, int(zone), 0x00, self.index_for_mode(m), ls.brightness, *ls.color,
                         int(ls.direction) if self.supports_direction(m) else 0,
                         1 if (ls.random_color and self.supports_random(m)) else 0,
                         int(ls.speed) if self.supports_speed(m) else 0)

    def set_lighting(self, ls: LightingSetting, zone: Zone):
        if not self.spec.rgb or ls is None:
            return
        self.write_for_response(self.lighting_packet(ls, zone))
        self.flush()
        if zone == Zone.ALL:
            self.lighting = [ls.copy() for _ in self.lighting]
        else:
            self.lighting[self.zone_index(zone)] = ls

    def write_color_direct(self, color: Color):
        """Streamed colour (software lighting modes): one static-colour packet, no answer awaited, skipped
        while another exchange runs or ran in the last 200 ms."""
        if not self.spec.rgb or not self.ready or self.busy or time.monotonic() - self.io_ended < 0.2:
            return
        if not self.lock.acquire(blocking=False):
            return
        try:
            cached = self.lighting_for(Zone.ALL)
            tmp = LightingSetting(Mode.STATIC, cached.brightness if cached else 25, color)
            self.channel.write(self.lighting_packet(tmp, Zone.ALL))
        except (hid.HidError, ChannelTimeout):
            pass
        finally:
            self.lock.release()

    def sync_from_keyboard_aura(self, aura_mode: int, color: Color, speed: int) -> bool:
        """SyncFromKeyboardAura: aura_mode 0 static 1 breathe 2 colour cycle 3 rainbow 11 comet; speed
        0 slow 1 normal 2 fast (the laptop Aura values)."""
        if not self.spec.rgb or not self.ready:
            return False
        lm = {1: Mode.BREATHING, 2: Mode.COLOR_CYCLE, 3: Mode.RAINBOW, 11: Mode.COMET}.get(aura_mode, Mode.STATIC)
        if lm == Mode.RAINBOW and not self.mode_supported(Mode.RAINBOW):
            lm = Mode.COLOR_CYCLE
        if not self.mode_supported(lm):
            return False
        ls = self.lighting_for(Zone.ALL)
        ls.mode = lm
        if self.supports_color(lm):
            ls.color = color
        if self.supports_speed(lm):
            ls.speed = {2: Speed.FAST, 0: Speed.SLOW}.get(speed, Speed.MEDIUM)
        self.set_lighting(ls, Zone.ALL)
        return True

    def flush(self):
        """Persist the settings in the mouse (GetSaveProfilePacket)."""
        pk = self._pkt(0x52) if self.spec.light_write == "dock" else self._pkt(0x50, 0x03)
        self.write_for_response(pk)

    # ================================================================= buttons
    def _slot_key(self, slot: int) -> str:
        return f"mouse_binding_{self.spec.pid:04X}_{slot}"

    def _shift_key(self, slot: int) -> str:
        return f"mouse_shift_binding_{self.spec.pid:04X}_{slot}"

    def query_bindings(self, group: int = 0) -> bytes | None:
        return self.write_for_response(self._pkt(0x12, 0x05, group, 0x00, 0x00))

    def read_bindings(self):
        if not self.has_bindings():
            return
        self.bindings_ready = False
        slots = self.button_slots()
        kind = self.spec.bindings_read
        if kind == "std":
            r = self.query_bindings(0)
            if r is None or r[1] != 0x12 or r[2] != 0x05:
                return
            for slot in range(min(len(self.bindings), len(slots))):
                src = slots[slot][0]
                if slot in self.spec.write_only:
                    self.bindings[slot] = int(self.cfg.get(self._slot_key(slot), src))
                    continue
                off = 5 + slot * 2
                if off + 1 >= len(r):
                    continue
                self.bindings[slot] = r[off] | (r[off + 1] << 8)
            self.bindings_ready = True
            return
        r0, r1 = self.query_bindings(0), self.query_bindings(1)
        if any(r is None or r[1] != 0x12 or r[2] != 0x05 for r in (r0, r1)):
            return
        for slot, (src, _name) in slots.items():
            if slot in self.spec.write_only:
                self.bindings[slot] = int(self.cfg.get(self._slot_key(slot), src))
                continue
            if kind == "chakramx":
                resp = r0 if slot < 6 else r1
                pos = 5 + ((slot if slot < 3 else slot + 2) if slot < 6 else (slot - 10 + 2)) * 2
            else:       # spathax: group 0 holds 0-7, group 1 holds 8-13
                resp = r0 if slot < 8 else r1
                pos = 5 + (slot if slot < 8 else slot - 8) * 2
            if pos + 1 < len(resp):
                self.bindings[slot] = resp[pos] | (resp[pos + 1] << 8)
        self.bindings_ready = True

    @staticmethod
    def binding_packet(rid: int, src: int, dst: int, sub: int = 0x21) -> bytes:
        return bytes([rid, 0x51, sub, 0x00, 0x00, src & 0xFF, (src >> 8) & 0xFF, dst & 0xFF, (dst >> 8) & 0xFF])

    def set_binding(self, slot: int, code: int):
        slots = self.button_slots()
        if not self.has_bindings() or slot not in slots:
            return
        src = slots[slot][0]
        self.write_for_response(self.binding_packet(self.spec.report_id, src, code))
        if code in bd.RAPIDFIRE:
            left = int(self.cfg.get("mouse_rapidfire_left", 50))
            right = int(self.cfg.get("mouse_rapidfire_right", 0))
            scroll = int(self.cfg.get("mouse_rapidfire_scroll", 0))
            self.write_for_response(self._pkt(0x51, 0x22, 0x00, 0x00, left & 0xFF, left >> 8, right & 0xFF,
                                              right >> 8, scroll & 0xFF, scroll >> 8))
        self.flush()
        self.bindings[slot] = code
        if slot in self.spec.write_only:
            self.cfg[self._slot_key(slot)] = code
            self._save()

    def reset_bindings(self):
        if not self.has_bindings():
            return
        for slot, (src, _n) in self.button_slots().items():
            self.write_for_response(self.binding_packet(self.spec.report_id, src, src))
            self.bindings[slot] = src
        self.flush()

    def shift_binding(self, slot: int) -> int:
        slots = self.button_slots()
        return int(self.cfg.get(self._shift_key(slot), slots[slot][0] if slot in slots else 0))

    def set_shift_binding(self, slot: int, code: int):
        slots = self.button_slots()
        if slot not in slots:
            return
        self.write_for_response(self.binding_packet(self.spec.report_id, slots[slot][0], code, 0x23))
        self.flush()
        self.cfg[self._shift_key(slot)] = code
        self._save()

    # ================================================================= profile files (GMP1)
    def export_profile(self) -> bytes:
        data = bytearray(MAGIC)
        for ls in self.lighting:
            data += ls.export()
        data += struct.pack("<i", self.low_battery_warning) + bytes([int(self.power_off) & 0xFF, int(self.lift_off)])
        for d in self.dpi:
            data += d.export()
        data += (bytes([int(self.polling), 1 if self.angle_snapping else 0]) + struct.pack("<h", self.angle_adjust)
                 + bytes([int(self.debounce)]) + struct.pack("<ii", self.acceleration, self.deceleration))
        return bytes(data)

    def import_profile(self, blob: bytes) -> bool:
        """Parse a GMP1 blob and apply it to the mouse. Unlike upstream (which skips the debounce byte and so
        reads acceleration from the wrong offset) every field is read at its exported offset."""
        s = self.spec
        want = 4 + len(self.lighting) * 12 + 6 + len(self.dpi) * 8 + 13
        if len(blob) != want or blob[:4] != MAGIC:
            return False
        off = 4
        lights = []
        for _ in self.lighting:
            ls = LightingSetting()
            if not ls.load(blob[off:off + 12]):
                return False
            lights.append(ls)
            off += 12
        low = struct.unpack_from("<i", blob, off)[0]
        off += 4
        b = blob[off]
        power = PowerOff(b) if b in PowerOff._value2member_map_ else PowerOff.NEVER
        lift = LiftOff(blob[off + 1]) if blob[off + 1] in (0, 1) else LiftOff.LOW
        off += 2
        dpis = []
        for _ in self.dpi:
            d = DpiSetting()
            if not d.load(blob[off:off + 8]):
                return False
            dpis.append(d)
            off += 8
        rate = self._rate(blob[off])
        angle = blob[off + 1] != 0
        adj = struct.unpack_from("<h", blob, off + 2)[0]
        deb = blob[off + 4]
        acc, dec = struct.unpack_from("<ii", blob, off + 5)
        self.lighting, self.dpi = lights, dpis
        self.low_battery_warning, self.power_off, self.lift_off = low, power, lift
        self.polling, self.angle_snapping, self.angle_adjust = rate, angle, adj
        self.debounce = Debounce(min(max(deb, 2), 7))
        self.acceleration, self.deceleration = acc, dec
        # apply
        if s.has_battery:
            self.set_energy(low, power)
        self.set_polling(rate)
        if s.lift_off:
            self.set_lift_off(lift)
        if s.angle_snap:
            self.set_angle_snapping(angle)
        if s.angle_tune:
            self.set_angle_adjust(adj)
        if s.debounce:
            self.set_debounce(self.debounce)
        if s.accel:
            self.set_acceleration(acc)
        if s.decel:
            self.set_deceleration(dec)
        if s.rgb:
            for i, z in enumerate(s.zones):
                self.set_lighting(self.lighting[i], z)
        for i, d in enumerate(self.dpi):
            self.set_dpi(d, i + 1)
        return True
