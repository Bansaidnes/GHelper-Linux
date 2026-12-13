"""Kernel sysfs fallbacks for laptops without asusd (asusctl): same interfaces as asusd.Platform,
asusd.Armoury and asusd.FanCurves, backed by the ACPI platform profile, the asus-armoury
firmware attributes and the asus_custom_fan_curve hwmon. Writes go through sysfs.write (root
helper when the file isn't writable by the user).

Differences to asusd: the kernel holds one custom fan curve (for the active profile), so curves
for other modes are kept in the app config by the caller and written when that mode is applied.
"""
from __future__ import annotations

import errno

from .. import sysfs
from .asusd import AsusdError, FanCurve, Limit

PROFILE = "/sys/firmware/acpi/platform_profile"
CHOICES = "/sys/firmware/acpi/platform_profile_choices"
ARMOURY = "/sys/class/firmware-attributes/asus-armoury/attributes"
# kernel platform_profile names -> G-Helper modes (low-power stands in for quiet on some models)
PROFILE_TO_MODE = {"quiet": "silent", "low-power": "silent", "balanced": "balanced", "performance": "turbo"}


def _write(path: str, value):
    try:
        sysfs.write(path, value)
    except sysfs.SysfsError as e:
        raise AsusdError(str(e)) from e


def _busy(e: Exception) -> bool:
    """EBUSY from a direct write or through the root helper ("write failed: [Errno 16] ...")."""
    cause = e.__cause__
    while cause is not None:
        if isinstance(cause, OSError) and cause.errno == errno.EBUSY:
            return True
        cause = cause.__cause__
    msg = str(e)
    return "Errno 16" in msg or "resource busy" in msg.lower()


def available() -> bool:
    return sysfs.exists(PROFILE)


class SysfsPlatform:
    native_auto_switch = False      # asusd switches modes on AC/battery itself; the kernel doesn't

    def mode(self) -> str:
        cur = sysfs.read(PROFILE)
        if cur is None:
            raise AsusdError("no ACPI platform profile")
        return PROFILE_TO_MODE.get(cur, "balanced")

    def choices(self) -> list[str]:
        return (sysfs.read(CHOICES) or "").split()

    def profile_for(self, mode: str) -> str:
        ch = self.choices()
        if mode == "silent":
            return "quiet" if "quiet" in ch or not ch else "low-power"
        return {"balanced": "balanced", "turbo": "performance"}.get(mode, "balanced")

    def set_mode(self, mode: str):
        _write(PROFILE, self.profile_for(mode))

    def next_mode(self, current: str, reverse: bool = False) -> str:
        order = ["silent", "balanced", "turbo"]
        i = order.index(current) + (-1 if reverse else 1)
        return order[i % 3]

    def tuning(self) -> bool:
        return True                 # the kernel takes power limits directly

    def set_tuning(self, on: bool):
        pass

    def epp(self, mode: str) -> int:
        raise AsusdError("Energy preference per mode needs asusd")

    def set_epp(self, mode: str, value: int):
        raise AsusdError("Energy preference per mode needs asusd")

    @staticmethod
    def _battery() -> str | None:
        for b in sysfs.glob("/sys/class/power_supply/BAT*/charge_control_end_threshold"):
            return b
        return None

    def charge_limit(self) -> int:
        b = self._battery()
        v = sysfs.read_int(b) if b else None
        if v is None:
            raise AsusdError("This battery has no charge limit control")
        return v

    def set_charge_limit(self, pct: int):
        b = self._battery()
        if not b:
            raise AsusdError("This battery has no charge limit control")
        _write(b, max(20, min(100, int(pct))))

    def full_charge_once(self):
        self.set_charge_limit(100)  # the caller restores the limit once the battery is full

    def auto_switch(self) -> dict:
        return {"on_ac": False, "on_battery": False, "ac_mode": "balanced", "battery_mode": "balanced"}

    def set_auto_switch(self, on_ac, on_battery, ac_mode, battery_mode, using_battery=False):
        pass                        # the controller switches modes itself (native_auto_switch = False)


class SysfsArmoury:
    """asus-armoury firmware attributes read straight from sysfs."""

    def keys(self) -> list[str]:
        return [n for n in sysfs.listdir(ARMOURY) if sysfs.exists(f"{ARMOURY}/{n}/current_value")]

    def has(self, key: str) -> bool:
        return sysfs.exists(f"{ARMOURY}/{key}/current_value")

    def get(self, key: str) -> Limit:
        d = f"{ARMOURY}/{key}"
        cur = sysfs.read_int(f"{d}/current_value")
        if cur is None:
            raise AsusdError(f"{key}: not available")
        opts = []
        pv = sysfs.read(f"{d}/possible_values")
        if pv:
            opts = [int(x) for x in pv.replace(",", ";").split(";") if x.strip().lstrip("-").isdigit()]
        lo = sysfs.read_int(f"{d}/min_value", min(opts) if opts else 0)
        hi = sysfs.read_int(f"{d}/max_value", max(opts) if opts else 0)
        return Limit(key, cur, lo, hi, sysfs.read_int(f"{d}/default_value", cur),
                     max(1, sysfs.read_int(f"{d}/scalar_increment", 1)), opts)

    def set(self, key: str, value: int):
        """Since Linux 7.3 asus-armoury refuses power limits (EBUSY) on ~30 models unless a custom fan curve is
        active, like asusd does. Then the curves already in the firmware are switched on and the write retried."""
        path = f"{ARMOURY}/{key}/current_value"
        try:
            _write(path, int(value))
        except AsusdError as e:
            if not (key.startswith("ppt_") and _busy(e)):
                raise
            curves = SysfsFanCurves()
            if not curves.available():
                raise
            curves.set_enabled("", True)
            try:
                _write(path, int(value))
            except AsusdError as e2:
                if _busy(e2):
                    raise AsusdError("The firmware refuses power limits on this model unless the custom fan curve "
                                     "is on: turn on Apply Fan Curve") from e2
                raise

    def restore_default(self, key: str):
        self.set(key, self.get(key).default)


class SysfsFanCurves:
    """asus_custom_fan_curve hwmon: pwm1 = CPU, pwm2 = GPU, pwm3 = mid fan; 8 points each.
    pwmN_enable: 1 = custom curve, 2 = firmware curve, 3 = reset the custom curve to defaults."""
    FANS = {1: "CPU", 2: "GPU", 3: "MID"}

    @staticmethod
    def _hwmon() -> str | None:
        for n in sysfs.glob("/sys/class/hwmon/hwmon*/name"):
            if sysfs.read(n) == "asus_custom_fan_curve":
                return n.rsplit("/", 1)[0]
        return None

    def available(self) -> bool:
        return self._hwmon() is not None

    def get(self, mode: str) -> list[FanCurve]:
        h = self._hwmon()
        if not h:
            raise AsusdError("This laptop has no custom fan curves")
        out = []
        for i, fan in self.FANS.items():
            if not sysfs.exists(f"{h}/pwm{i}_auto_point1_temp"):
                continue
            temps = [sysfs.read_int(f"{h}/pwm{i}_auto_point{p}_temp", 0) for p in range(1, 9)]
            pwm = [sysfs.read_int(f"{h}/pwm{i}_auto_point{p}_pwm", 0) for p in range(1, 9)]
            out.append(FanCurve(fan, temps, pwm, sysfs.read_int(f"{h}/pwm{i}_enable", 2) == 1))
        return out

    def _index(self, fan: str) -> int:
        for i, name in self.FANS.items():
            if name == fan.upper():
                return i
        raise AsusdError(f"unknown fan {fan}")

    def set(self, mode: str, curve: FanCurve):
        h = self._hwmon()
        if not h:
            raise AsusdError("This laptop has no custom fan curves")
        i = self._index(curve.fan)
        for p in range(8):
            _write(f"{h}/pwm{i}_auto_point{p + 1}_temp", int(curve.temps[p]))
            _write(f"{h}/pwm{i}_auto_point{p + 1}_pwm", int(curve.pwm[p]))
        _write(f"{h}/pwm{i}_enable", 1 if curve.enabled else 2)

    def set_enabled(self, mode: str, enabled: bool):
        h = self._hwmon()
        if not h:
            raise AsusdError("This laptop has no custom fan curves")
        for i in self.FANS:
            if sysfs.exists(f"{h}/pwm{i}_enable"):
                _write(f"{h}/pwm{i}_enable", 1 if enabled else 2)

    def reset(self, mode: str):
        h = self._hwmon()
        if not h:
            raise AsusdError("This laptop has no custom fan curves")
        for i in self.FANS:
            if sysfs.exists(f"{h}/pwm{i}_enable"):
                _write(f"{h}/pwm{i}_enable", 3)
