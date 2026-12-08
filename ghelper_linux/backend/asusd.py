"""asusd (asusctl 6.x) over the system D-Bus: performance modes, fan curves,
power limits (asus-armoury), Aura keyboard lighting, Slash bar, battery limit.

Everything here runs as the normal user; asusd does the privileged writes.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import dbus

BUS = "xyz.ljones.Asusd"
ROOT = "/xyz/ljones"
ARMOURY = "/xyz/ljones/asus_armoury"
PROPS = "org.freedesktop.DBus.Properties"

# asusd PlatformProfile enum -> G-Helper mode names
PROFILE_BALANCED, PROFILE_PERFORMANCE, PROFILE_QUIET = 0, 1, 2
MODE_TO_PROFILE = {"silent": PROFILE_QUIET, "balanced": PROFILE_BALANCED, "turbo": PROFILE_PERFORMANCE}
PROFILE_TO_MODE = {v: k for k, v in MODE_TO_PROFILE.items()}

# asusd Aura basic modes (names as G-Helper shows them)
AURA_MODES = {0: "Static", 1: "Breathe", 2: "Color Cycle", 3: "Rainbow", 4: "Star", 5: "Rain",
              6: "Highlight", 7: "Laser", 8: "Ripple", 10: "Strobe", 11: "Comet", 12: "Flash"}
AURA_SPEEDS = ["Low", "Med", "High"]


class AsusdError(RuntimeError):
    pass


def _bus():
    return dbus.SystemBus()


def _iface(path: str, iface: str):
    try:
        return dbus.Interface(_bus().get_object(BUS, path), iface)
    except dbus.DBusException as e:
        raise AsusdError(f"asusd not reachable: {e.get_dbus_message()}") from e


def _get(path: str, iface: str, prop: str):
    try:
        return _iface(path, PROPS).Get(iface, prop)
    except dbus.DBusException as e:
        raise AsusdError(f"{prop}: {e.get_dbus_message()}") from e


def _set(path: str, iface: str, prop: str, value):
    try:
        _iface(path, PROPS).Set(iface, prop, value)
    except dbus.DBusException as e:
        raise AsusdError(f"{prop}: {e.get_dbus_message()}") from e


def available() -> tuple[bool, str]:
    try:
        str(_get(ROOT, "xyz.ljones.Platform", "Version"))
        return True, ""
    except AsusdError as e:
        return False, f"asusd is not running ({e})"


# ---------------------------------------------------------------- platform
class Platform:
    IF = "xyz.ljones.Platform"

    def mode(self) -> str:
        return PROFILE_TO_MODE.get(int(_get(ROOT, self.IF, "PlatformProfile")), "balanced")

    def set_mode(self, mode: str):
        _set(ROOT, self.IF, "PlatformProfile", dbus.UInt32(MODE_TO_PROFILE[mode]))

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
        _iface(ROOT, self.IF).OneShotFullCharge()

    def auto_switch(self) -> dict:
        g = lambda p: _get(ROOT, self.IF, p)  # noqa: E731
        return {"on_ac": bool(g("ChangePlatformProfileOnAc")), "on_battery": bool(g("ChangePlatformProfileOnBattery")),
                "ac_mode": PROFILE_TO_MODE[int(g("PlatformProfileOnAc"))],
                "battery_mode": PROFILE_TO_MODE[int(g("PlatformProfileOnBattery"))]}

    def set_auto_switch(self, on_ac: bool, on_battery: bool, ac_mode: str, battery_mode: str):
        _set(ROOT, self.IF, "ChangePlatformProfileOnAc", dbus.Boolean(on_ac))
        _set(ROOT, self.IF, "ChangePlatformProfileOnBattery", dbus.Boolean(on_battery))
        _set(ROOT, self.IF, "PlatformProfileOnAc", dbus.UInt32(MODE_TO_PROFILE[ac_mode]))
        _set(ROOT, self.IF, "PlatformProfileOnBattery", dbus.UInt32(MODE_TO_PROFILE[battery_mode]))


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

    def get(self, mode: str) -> list[FanCurve]:
        data = _iface(ROOT, self.IF).FanCurveData(dbus.UInt32(MODE_TO_PROFILE[mode]))
        return [FanCurve(str(name), [int(t) for t in temp], [int(p) for p in pwm], bool(en))
                for name, pwm, temp, en in data]

    def set(self, mode: str, curve: FanCurve):
        payload = dbus.Struct((dbus.String(curve.fan),
                               dbus.Struct([dbus.Byte(p) for p in curve.pwm], signature="yyyyyyyy"),
                               dbus.Struct([dbus.Byte(t) for t in curve.temps], signature="yyyyyyyy"),
                               dbus.Boolean(curve.enabled)), signature="s(yyyyyyyy)(yyyyyyyy)b")
        _iface(ROOT, self.IF).SetFanCurve(dbus.UInt32(MODE_TO_PROFILE[mode]), payload)

    def set_enabled(self, mode: str, enabled: bool):
        _iface(ROOT, self.IF).SetFanCurvesEnabled(dbus.UInt32(MODE_TO_PROFILE[mode]), dbus.Boolean(enabled))

    def reset(self, mode: str):
        _iface(ROOT, self.IF).SetCurvesToDefaults(dbus.UInt32(MODE_TO_PROFILE[mode]))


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
        try:
            xml = _iface(ARMOURY, "org.freedesktop.DBus.Introspectable").Introspect()
        except dbus.DBusException:
            return []
        import re
        return re.findall(r'<node name="([a-z0-9_]+)"', str(xml))

    def has(self, key: str) -> bool:
        return key in self.keys()

    def get(self, key: str) -> Limit:
        p = f"{ARMOURY}/{key}"
        props = _iface(p, PROPS).GetAll(self.IF)
        return Limit(key, int(props["CurrentValue"]), int(props["MinValue"]), int(props["MaxValue"]),
                     int(props["DefaultValue"]), max(1, int(props.get("ScalarIncrement", 1))),
                     [int(v) for v in props.get("PossibleValues", [])])

    def set(self, key: str, value: int):
        _set(f"{ARMOURY}/{key}", self.IF, "CurrentValue", dbus.Int32(int(value)))

    def restore_default(self, key: str):
        _iface(f"{ARMOURY}/{key}", self.IF).RestoreDefault()


# ---------------------------------------------------------------- aura / slash
def _aura_path() -> str | None:
    try:
        xml = str(_iface("/xyz/ljones/aura", "org.freedesktop.DBus.Introspectable").Introspect())
    except AsusdError:
        return None
    import re
    nodes = re.findall(r'<node name="([^"]+)"', xml)
    return f"/xyz/ljones/aura/{nodes[0]}" if nodes else None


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
        _set(self.path, self.IF, "Brightness", dbus.UInt32(max(0, min(3, int(level)))))


SLASH_MODES = ["Static", "Bounce", "Slash", "Loading", "BitStream", "Transmission", "Flow", "Flux",
               "Phantom", "Spectrum", "Hazard", "Interfacing", "Ramp", "GameOver", "Start", "Buzzer"]


EPP = {"performance": 1, "balance_performance": 2, "balance_power": 3, "power": 4}


class Slash:
    IF = "xyz.ljones.Slash"

    def __init__(self):
        p = _aura_path()
        self.path = None
        if p:
            try:
                _get(p, self.IF, "Enabled")
                self.path = p
            except AsusdError:
                pass

    def available(self) -> tuple[bool, str]:
        return (self.path is not None, "" if self.path else "This laptop has no Slash lighting")

    def get(self, prop: str):
        v = _get(self.path, self.IF, prop)
        return bool(v) if isinstance(v, dbus.Boolean) else int(v)

    def mode(self) -> str:
        """Current animation name (asusd's numeric ids don't follow the list order)."""
        import subprocess
        out = subprocess.run(["asusctl", "slash", "get"], capture_output=True, text=True).stdout
        for line in out.splitlines():
            if line.startswith("Mode:"):
                return line.split(":", 1)[1].strip()
        return SLASH_MODES[0]

    def set_mode(self, name: str):
        import subprocess
        if name not in SLASH_MODES:
            raise AsusdError(f"unknown Slash mode {name}")
        r = subprocess.run(["asusctl", "slash", "set", "--mode", name], capture_output=True, text=True)
        if r.returncode:
            raise AsusdError(r.stderr.strip() or "asusctl slash set failed")

    def set(self, prop: str, value):
        current = _get(self.path, self.IF, prop)
        if isinstance(current, dbus.Boolean):
            value = dbus.Boolean(bool(value))
        else:
            value = dbus.Byte(int(value))
        _set(self.path, self.IF, prop, value)
