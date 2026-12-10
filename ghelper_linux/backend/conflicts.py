"""Other tools that fight G-Helper Linux over the same settings (shiftray's conflict check).

- tlp, auto-cpufreq, TuneD: switch the CPU governor / energy preference / platform profile on their own, so
  performance modes don't stick.
- envycontrol: its modprobe blacklist takes the NVIDIA driver away, so GPU modes and the GPU panel break.
- UPower's charge threshold (GNOME's "Preserve battery health"): a second charge limit that overrides ours.

Each conflict carries a fix the user can press: disabling a service goes through the root helper
(`disable-conflict UNIT`, allowlisted units only); the UPower limit is turned off over D-Bus."""
from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass

DEV = "org.freedesktop.UPower.Device"
UNITS = {"tlp.service": "TLP", "auto-cpufreq.service": "auto-cpufreq", "tuned.service": "TuneD"}
ENVY_FILES = ("/etc/modprobe.d/blacklist-nvidia.conf", "/lib/udev/rules.d/50-remove-nvidia.rules",
              "/etc/udev/rules.d/50-remove-nvidia.rules")


@dataclass
class Conflict:
    key: str            # unit name, "envycontrol" or "upower"
    text: str           # one line for the Extra window
    fix: str = ""       # button label, '' = nothing we can fix


def _active(unit: str) -> bool:
    try:
        return subprocess.run(["systemctl", "is-active", "--quiet", unit], stdin=subprocess.DEVNULL,
                              timeout=5).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _envycontrol() -> bool:
    for f in ENVY_FILES:
        try:
            with open(f) as fh:
                if "envycontrol" in fh.read().lower():
                    return True
        except OSError:
            continue
    return False


def _with_battery(fn):
    """fn(device_object, properties) on UPower's laptop battery, over a private bus (called from worker
    threads); None when there is no such battery."""
    import dbus
    bus = dbus.SystemBus(private=True)
    try:
        up = dbus.Interface(bus.get_object("org.freedesktop.UPower", "/org/freedesktop/UPower"),
                            "org.freedesktop.UPower")
        for path in up.EnumerateDevices():
            obj = bus.get_object("org.freedesktop.UPower", path)
            props = dbus.Interface(obj, "org.freedesktop.DBus.Properties")
            try:
                if int(props.Get(DEV, "Type")) == 2 and bool(props.Get(DEV, "PowerSupply")):
                    return fn(obj, props)
            except dbus.DBusException:
                continue
        return None
    finally:
        bus.close()


def upower_threshold() -> int | None:
    """UPower's end threshold while its charge limit is on (UPower 1.90+), else None."""
    def read(_obj, props):
        if not bool(props.Get(DEV, "ChargeThresholdEnabled")):
            return None
        return int(props.Get(DEV, "ChargeEndThreshold"))
    try:
        return _with_battery(read)
    except Exception:  # noqa: BLE001 - no UPower, an older one, no battery
        return None


def find(charge_limit: int | None) -> list[Conflict]:
    if os.environ.get("GHELPER_OFFLINE"):
        return []
    out = [Conflict(unit, f"{name} is running: it changes CPU and power settings behind the performance modes",
                    f"Turn {name} off")
           for unit, name in UNITS.items() if _active(unit)]
    if _envycontrol():
        out.append(Conflict("envycontrol", "envycontrol's NVIDIA blacklist is installed: GPU modes can't work "
                            "(undo it with: sudo envycontrol --reset)"))
    up = upower_threshold()
    if up is not None and charge_limit and up != int(charge_limit):
        out.append(Conflict("upower", f"The desktop's battery protection limits charging to {up}%, "
                            f"over this app's {charge_limit}%", "Turn the desktop's limit off"))
    return out


def fix(c: Conflict, set_limit=None) -> str:
    """Blocking (pkexec / polkit may ask for the password): call it off the GUI thread. set_limit(): the app's
    own charge limit, set again after UPower's is off (UPower writes 100 when it turns its limit off)."""
    if c.key in UNITS:
        from .. import sysfs
        sysfs.run_helper("disable-conflict", c.key)
        return f"{UNITS[c.key]} turned off"
    if c.key == "upower":
        import dbus
        if _with_battery(lambda obj, _p: dbus.Interface(obj, DEV).EnableChargeThreshold(False) or True) is None:
            raise RuntimeError("UPower battery not found")
        if set_limit:
            set_limit()
        return "The desktop's charge limit is off"
    raise RuntimeError("nothing to fix automatically")

