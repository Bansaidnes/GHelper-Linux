"""asusd (asusctl 6.x) over the system D-Bus: performance modes, fan curves,
power limits (asus-armoury), Aura keyboard lighting, Slash bar, battery limit.

Everything here runs as the normal user; asusd does the privileged writes.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field

import dbus

BUS = "xyz.ljones.Asusd"
ROOT = "/xyz/ljones"
ARMOURY = "/xyz/ljones/asus_armoury"
PROPS = "org.freedesktop.DBus.Properties"
READ_TIMEOUT_S = 5          # D-Bus waits 25 s by default, and reads run on the GUI thread: a hung daemon froze the window

# asusd PlatformProfile enum (rog-platform/src/platform.rs) -> G-Helper mode names
PROFILE_BALANCED, PROFILE_PERFORMANCE, PROFILE_QUIET, PROFILE_LOWPOWER, PROFILE_CUSTOM = 0, 1, 2, 3, 4
MODE_TO_PROFILE = {"silent": PROFILE_QUIET, "balanced": PROFILE_BALANCED, "turbo": PROFILE_PERFORMANCE}
PROFILE_TO_MODE = {PROFILE_QUIET: "silent", PROFILE_LOWPOWER: "silent", PROFILE_BALANCED: "balanced",
                   PROFILE_PERFORMANCE: "turbo", PROFILE_CUSTOM: "balanced"}

# asusd Aura basic modes (names as G-Helper shows them)
AURA_MODES = {0: "Static", 1: "Breathe", 2: "Color Cycle", 3: "Rainbow", 4: "Star", 5: "Rain",
              6: "Highlight", 7: "Laser", 8: "Ripple", 10: "Strobe", 11: "Comet", 12: "Flash"}
AURA_SPEEDS = ["Low", "Med", "High"]


class AsusdError(RuntimeError):
    pass


def _bus():
    if os.environ.get("GHELPER_OFFLINE"):
        raise AsusdError("offline (simulation)")
    try:
        return dbus.SystemBus()
    except dbus.DBusException as e:
        raise AsusdError(f"system bus not reachable: {e.get_dbus_message()}") from e


def _iface(path: str, iface: str, introspect: bool = True):
    try:
        return dbus.Interface(_bus().get_object(BUS, path, introspect=introspect), iface)
    except dbus.DBusException as e:
        raise AsusdError(f"asusd not reachable: {e.get_dbus_message()}") from e


def _get(path: str, iface: str, prop: str):
    try:
        # Get takes two strings: no introspection needed (it cost a round trip and an XML parse on each read)
        return _iface(path, PROPS, introspect=False).Get(iface, prop, timeout=READ_TIMEOUT_S)
    except dbus.DBusException as e:
        raise AsusdError(f"{prop}: {e.get_dbus_message()}") from e


def _set(path: str, iface: str, prop: str, value):
    try:
        _iface(path, PROPS).Set(iface, prop, value)
    except dbus.DBusException as e:
        raise AsusdError(f"{prop}: {e.get_dbus_message()}") from e


def _call(path: str, iface: str, method: str, *args):
    """Call an asusd method; every D-Bus failure becomes AsusdError."""
    try:
        return getattr(_iface(path, iface), method)(*args)
    except dbus.DBusException as e:
        raise AsusdError(f"{method}: {e.get_dbus_message()}") from e


_objects: dict | None = None


def objects(refresh: bool = False) -> dict[str, dict[str, dict]]:
    """asusd's object tree via ObjectManager: {path: {interface: {prop: value}}}. Cached; {} if asusd is absent.
    Object paths differ per machine (e.g. /xyz/ljones/aura/19b6_3_6), so never hardcode them."""
    global _objects
    if _objects is None or refresh:
        try:
            om = dbus.Interface(_bus().get_object(BUS, "/"), "org.freedesktop.DBus.ObjectManager")
            raw = om.GetManagedObjects()
            _objects = {str(p): {str(i): {str(k): v for k, v in props.items()} for i, props in ifs.items()}
                        for p, ifs in raw.items()}
        except (dbus.DBusException, AsusdError):
            return {}           # don't cache a failure: asusd may still be starting
    return _objects


def find(iface: str) -> list[str]:
    """Object paths exposing an interface, sorted."""
    return sorted(p for p, ifs in objects().items() if iface in ifs)


def available() -> tuple[bool, str]:
    try:
        str(_get(ROOT, "xyz.ljones.Platform", "Version"))
        return True, ""
    except AsusdError as e:
        return False, f"asusd is not running ({e})"


def version() -> str:
    try:
        return str(_get(ROOT, "xyz.ljones.Platform", "Version"))
    except AsusdError:
        return ""


# ---------------------------------------------------------------- platform
class Platform:
    IF = "xyz.ljones.Platform"

    def mode(self) -> str:
        return PROFILE_TO_MODE.get(int(_get(ROOT, self.IF, "PlatformProfile")), "balanced")

    def choices(self) -> list[int]:
        try:
            return [int(c) for c in _get(ROOT, self.IF, "PlatformProfileChoices")]
        except AsusdError:
            return [PROFILE_QUIET, PROFILE_BALANCED, PROFILE_PERFORMANCE]

    def profile_for(self, mode: str) -> int:
        """asusd profile for a G-Helper base mode; Silent falls back to LowPower where Quiet is missing."""
        p = MODE_TO_PROFILE.get(mode, PROFILE_BALANCED)
        ch = self.choices()
        if p == PROFILE_QUIET and PROFILE_QUIET not in ch and PROFILE_LOWPOWER in ch:
            return PROFILE_LOWPOWER
        return p

    def set_mode(self, mode: str):
        _set(ROOT, self.IF, "PlatformProfile", dbus.UInt32(self.profile_for(mode)))

    def next_mode(self, current: str, reverse: bool = False) -> str:
        order = ["silent", "balanced", "turbo"]
        i = order.index(current) + (-1 if reverse else 1)
        return order[i % 3]

    def tuning(self) -> bool:
        """asusd only accepts power-limit writes while 'PPT group' tuning is on for the current profile."""
        return bool(_get(ROOT, self.IF, "EnablePptGroup"))

    def set_tuning(self, on: bool):
        _set(ROOT, self.IF, "EnablePptGroup", dbus.Boolean(on))

    # Energy Performance Preference per mode (G-Helper's "Windows Power Mode" counterpart)
    EPP_PROP = {"silent": "ProfileQuietEpp", "balanced": "ProfileBalancedEpp", "turbo": "ProfilePerformanceEpp"}

    def epp(self, mode: str) -> int:
        return int(_get(ROOT, self.IF, self.EPP_PROP[mode]))

    def set_epp(self, mode: str, value: int):
        _set(ROOT, self.IF, self.EPP_PROP[mode], dbus.UInt32(value))

    def charge_limit(self) -> int:
        return int(_get(ROOT, self.IF, "ChargeControlEndThreshold"))

    def set_charge_limit(self, pct: int):
        _set(ROOT, self.IF, "ChargeControlEndThreshold", dbus.Byte(max(20, min(100, int(pct)))))

    def full_charge_once(self):
        _call(ROOT, self.IF, "OneShotFullCharge")

    def auto_switch(self) -> dict:
        g = lambda p: _get(ROOT, self.IF, p)  # noqa: E731
        return {"on_ac": bool(g("ChangePlatformProfileOnAc")), "on_battery": bool(g("ChangePlatformProfileOnBattery")),
                "ac_mode": PROFILE_TO_MODE.get(int(g("PlatformProfileOnAc")), "balanced"),
                "battery_mode": PROFILE_TO_MODE.get(int(g("PlatformProfileOnBattery")), "balanced")}

    def set_auto_switch(self, on_ac: bool, on_battery: bool, ac_mode: str, battery_mode: str,
                        using_battery: bool = False):
        """asusd applies a per-source profile the moment it's written, whichever source the laptop is on
        (writing the battery profile on AC switched this GU605CW to Quiet for half a second, which also
        resets the fan curves and GPU Power). So write only what changed, and if the other source's
        profile had to change, write the current source's profile last so it's the one left applied."""
        cur = self.auto_switch()
        if cur["on_ac"] != on_ac:
            _set(ROOT, self.IF, "ChangePlatformProfileOnAc", dbus.Boolean(on_ac))
        if cur["on_battery"] != on_battery:
            _set(ROOT, self.IF, "ChangePlatformProfileOnBattery", dbus.Boolean(on_battery))
        mine, other = ("PlatformProfileOnBattery", "PlatformProfileOnAc") if using_battery else \
                      ("PlatformProfileOnAc", "PlatformProfileOnBattery")
        want = {"PlatformProfileOnAc": ac_mode, "PlatformProfileOnBattery": battery_mode}
        have = {"PlatformProfileOnAc": cur["ac_mode"], "PlatformProfileOnBattery": cur["battery_mode"]}
        other_changed = want[other] != have[other]
        if other_changed:
            _set(ROOT, self.IF, other, dbus.UInt32(self.profile_for(want[other])))
        if other_changed or want[mine] != have[mine]:
            _set(ROOT, self.IF, mine, dbus.UInt32(self.profile_for(want[mine])))


# ---------------------------------------------------------------- fan curves
@dataclass
class FanCurve:
    fan: str                      # "CPU" | "GPU" | "MID"
    temps: list[int]              # 8 points, degrees C
    pwm: list[int]                # 8 points, 0-255
    enabled: bool = False

    @property
    def percent(self) -> list[int]:
        return [round(p * 100 / 255) for p in self.pwm]

    @staticmethod
    def pwm_from_percent(pct: list[int]) -> list[int]:
        return [max(0, min(255, round(p * 255 / 100))) for p in pct]


class FanCurves:
    IF = "xyz.ljones.FanCurves"

    def available(self) -> bool:
        return ROOT in find(self.IF)

    def get(self, mode: str) -> list[FanCurve]:
        data = _call(ROOT, self.IF, "FanCurveData", dbus.UInt32(Platform().profile_for(mode)))
        return [FanCurve(str(name), [int(t) for t in temp], [int(p) for p in pwm], bool(en))
                for name, pwm, temp, en in data]

    def set(self, mode: str, curve: FanCurve):
        payload = dbus.Struct((dbus.String(curve.fan),
                               dbus.Struct([dbus.Byte(p) for p in curve.pwm], signature="yyyyyyyy"),
                               dbus.Struct([dbus.Byte(t) for t in curve.temps], signature="yyyyyyyy"),
                               dbus.Boolean(curve.enabled)), signature="s(yyyyyyyy)(yyyyyyyy)b")
        _call(ROOT, self.IF, "SetFanCurve", dbus.UInt32(Platform().profile_for(mode)), payload)

    def set_enabled(self, mode: str, enabled: bool):
        _call(ROOT, self.IF, "SetFanCurvesEnabled", dbus.UInt32(Platform().profile_for(mode)), dbus.Boolean(enabled))

    def reset(self, mode: str):
        _call(ROOT, self.IF, "SetCurvesToDefaults", dbus.UInt32(Platform().profile_for(mode)))


# ---------------------------------------------------------------- power limits
@dataclass
class Limit:
    key: str
    value: int
    min: int
    max: int
    default: int
    step: int = 1
    options: list[int] = field(default_factory=list)


class Armoury:
    """asus-armoury firmware attributes (ppt_*, nv_*, panel_overdrive, ...)."""
    IF = "xyz.ljones.AsusArmoury"

    def keys(self) -> list[str]:
        return [p.rsplit("/", 1)[1] for p in find(self.IF) if p.startswith(ARMOURY + "/")]

    def has(self, key: str) -> bool:
        return key in self.keys()

    def get(self, key: str) -> Limit:
        props = _call(f"{ARMOURY}/{key}", PROPS, "GetAll", self.IF)
        return Limit(key, int(props["CurrentValue"]), int(props["MinValue"]), int(props["MaxValue"]),
                     int(props["DefaultValue"]), max(1, int(props.get("ScalarIncrement", 1))),
                     [int(v) for v in props.get("PossibleValues", [])])

    def set(self, key: str, value: int):
        _set(f"{ARMOURY}/{key}", self.IF, "CurrentValue", dbus.Int32(int(value)))

    def restore_default(self, key: str):
        _call(f"{ARMOURY}/{key}", self.IF, "RestoreDefault")


ARMOURY_SYSFS = "/sys/class/firmware-attributes/asus-armoury/attributes"
GPU_ATTRS = ("egpu_enable", "dgpu_disable", "gpu_mux_mode")


def sync_gpu_attrs(values: dict | None = None) -> list[str]:
    """After G-Helper switched a GPU firmware attribute itself, give asusd the same values.

    asusd 6.5 never writes egpu_enable / dgpu_disable / gpu_mux_mode on a running system: it queues them and its
    asus-shutdown service applies the queue while the machine shuts down. A value still queued there (from an
    earlier click in G-Helper 0.2.10, asusctl or ROG Control Center) would undo our switch at shutdown. Setting the
    value that is already current makes asusd drop its queue ("already X, clearing any deferred queue"); setting
    another value only queues what we wrote. `values` overrides the current value (the MUX takes effect at boot).
    Never raises. Returns the attributes synced."""
    from .. import sysfs
    if os.environ.get("GHELPER_OFFLINE") or sysfs.ROOT:
        return []
    done = []
    try:
        arm = Armoury()
        keys = set(arm.keys())
    except Exception:  # noqa: BLE001 - no asusd, nothing queued
        return []
    for key in GPU_ATTRS:
        if key not in keys:
            continue
        try:
            value = (values or {}).get(key)
            if value is None:
                value = sysfs.read_int(f"{ARMOURY_SYSFS}/{key}/current_value")
            if value is None:
                continue
            arm.set(key, int(value))
            done.append(key)
        except Exception:  # noqa: BLE001
            continue
    return done


# ---------------------------------------------------------------- aura / slash
# rog-aura AuraDeviceType: which asusd Aura object is the laptop keyboard
# rog-aura AuraDeviceType: LaptopKeyboard2021=0, LaptopKeyboardPre2021=1, LaptopKeyboardTuf=2,
# ScsiExtDisk=3, Ally=4, AnimeOrSlash=5, Unknown=255
AURA_LAPTOP_TYPES = (0, 1, 2, 4)   # the built-in keyboard (or the Ally's lighting) comes first


def aura_paths() -> list[str]:
    """All asusd Aura devices (keyboard, lightbar, Ally, external), laptop keyboards first."""
    paths = find("xyz.ljones.Aura")

    def rank(p):
        t = objects().get(p, {}).get("xyz.ljones.Aura", {}).get("DeviceType")
        return (0 if t is not None and int(t) in AURA_LAPTOP_TYPES else 1, p)
    return sorted(paths, key=rank)


def _aura_path() -> str | None:
    paths = aura_paths()
    return paths[0] if paths else None


@dataclass
class AuraState:
    mode: int
    colour1: tuple[int, int, int]
    colour2: tuple[int, int, int]
    speed: str
    direction: str
    brightness: int  # 0-3


class Aura:
    IF = "xyz.ljones.Aura"

    def __init__(self):
        self.path = _aura_path()

    def available(self) -> tuple[bool, str]:
        return (self.path is not None, "" if self.path else "No Aura keyboard found by asusd")

    def supported_modes(self) -> list[int]:
        return [int(m) for m in _get(self.path, self.IF, "SupportedBasicModes")]

    def state(self) -> AuraState:
        mode, _zone, c1, c2, speed, direction = _get(self.path, self.IF, "LedModeData")
        return AuraState(int(mode), tuple(int(x) for x in c1), tuple(int(x) for x in c2), str(speed), str(direction),
                         int(_get(self.path, self.IF, "Brightness")))

    def set(self, mode: int, colour1, colour2=(0, 0, 0), speed: str = "Med", direction: str = "Right"):
        data = dbus.Struct((dbus.UInt32(mode), dbus.UInt32(0),
                            dbus.Struct([dbus.Byte(c) for c in colour1], signature="yyy"),
                            dbus.Struct([dbus.Byte(c) for c in colour2], signature="yyy"),
                            dbus.String(speed), dbus.String(direction)), signature="uu(yyy)(yyy)ss")
        _set(self.path, self.IF, "LedModeData", data)

    def brightness(self) -> int:
        return int(_get(self.path, self.IF, "Brightness"))

    def max_brightness(self) -> int:
        try:
            return max(int(b) for b in _get(self.path, self.IF, "SupportedBrightness"))
        except (AsusdError, ValueError):
            return 3

    def supported_power_zones(self) -> list[int]:
        try:
            return [int(z) for z in _get(self.path, self.IF, "SupportedPowerZones")]
        except AsusdError:
            return []

    # Lighting per power state: zone -> [boot, awake, sleep, shutdown]
    def power_states(self) -> dict[int, list[bool]]:
        data = _get(self.path, self.IF, "LedPower")
        return {int(z): [bool(b) for b in (boot, awake, sleep, shut)] for z, boot, awake, sleep, shut in data[0]}

    def set_power_states(self, zone: int, states: list[bool]):
        cur = self.power_states()
        cur[zone] = list(states)
        arr = dbus.Array([dbus.Struct((dbus.UInt32(z), *[dbus.Boolean(b) for b in v]), signature="ubbbb")
                          for z, v in cur.items()], signature="(ubbbb)")
        _set(self.path, self.IF, "LedPower", dbus.Struct((arr,), signature="a(ubbbb)"))

    def set_brightness(self, level: int):
        _set(self.path, self.IF, "Brightness", dbus.UInt32(max(0, min(self.max_brightness(), int(level)))))


# Slash animation codes (G-Helper app/AnimeMatrix/SlashDevice.cs; asusd's Slash.Mode byte uses the same ids)
SLASH_CODES = {"Static": 0x06, "Bounce": 0x10, "Slash": 0x12, "Loading": 0x13, "BitStream": 0x1D,
               "Transmission": 0x1A, "Flow": 0x19, "Flux": 0x25, "Phantom": 0x24, "Spectrum": 0x26,
               "Hazard": 0x32, "Interfacing": 0x33, "Ramp": 0x34, "GameOver": 0x42, "Start": 0x43, "Buzzer": 0x44}
SLASH_MODES = list(SLASH_CODES)


EPP = {"performance": 1, "balance_performance": 2, "balance_power": 3, "power": 4}


class Slash:
    IF = "xyz.ljones.Slash"

    def __init__(self):
        paths = find(self.IF)
        self.path = paths[0] if paths else None

    def available(self) -> tuple[bool, str]:
        return (self.path is not None, "" if self.path else "This laptop has no Slash lighting")

    def get(self, prop: str):
        v = _get(self.path, self.IF, prop)
        return bool(v) if isinstance(v, dbus.Boolean) else int(v)

    def has(self, prop: str) -> bool:
        return prop in objects().get(self.path or "", {}).get(self.IF, {})

    def mode(self) -> str:
        code = int(_get(self.path, self.IF, "Mode"))
        return next((n for n, c in SLASH_CODES.items() if c == code), SLASH_MODES[0])

    def set_mode(self, name: str):
        if name not in SLASH_CODES:
            raise AsusdError(f"unknown Slash mode {name}")
        _set(self.path, self.IF, "Mode", dbus.Byte(SLASH_CODES[name]))

    def set(self, prop: str, value):
        current = _get(self.path, self.IF, prop)
        if isinstance(current, dbus.Boolean):
            value = dbus.Boolean(bool(value))
        else:
            value = dbus.Byte(int(value))
        _set(self.path, self.IF, prop, value)


class Anime:
    """AniMe Matrix (xyz.ljones.Anime): display on/off, brightness, built-in animations, raw frames."""
    IF = "xyz.ljones.Anime"

    def __init__(self):
        paths = find(self.IF)
        self.path = paths[0] if paths else None

    def available(self) -> tuple[bool, str]:
        return (self.path is not None, "" if self.path else "This laptop has no AniMe Matrix")

    def get(self, prop: str):
        return _get(self.path, self.IF, prop)

    def set(self, prop: str, value):
        _set(self.path, self.IF, prop, value)

    def call(self, method: str, *args):
        return _call(self.path, self.IF, method, *args)


class Backlight:
    """xyz.ljones.Backlight on /xyz/ljones: primary panel and ScreenPad brightness."""
    IF = "xyz.ljones.Backlight"

    def available(self) -> bool:
        return ROOT in find(self.IF)

    def has_screenpad(self) -> bool:
        try:
            return int(_get(ROOT, self.IF, "ScreenpadBrightness")) >= 0
        except AsusdError:
            return False

    def get(self, prop: str):
        return _get(ROOT, self.IF, prop)

    def set(self, prop: str, value):
        _set(ROOT, self.IF, prop, value)
