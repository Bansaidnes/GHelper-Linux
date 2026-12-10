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


def _upower_battery():
    import dbus
    bus = dbus.SystemBus()
    up = dbus.Interface(bus.get_object("org.freedesktop.UPower", "/org/freedesktop/UPower"),
                        "org.freedesktop.UPower")
    for path in up.EnumerateDevices():
        obj = bus.get_object("org.freedesktop.UPower", path)
        props = dbus.Interface(obj, "org.freedesktop.DBus.Properties")
        try:
            if int(props.Get("org.freedesktop.UPower.Device", "Type")) == 2 and \
                    bool(props.Get("org.freedesktop.UPower.Device", "PowerSupply")):
                return obj, props
        except dbus.DBusException:
            continue
    return None, None


def upower_threshold() -> int | None:
    """UPower's end threshold while its charge limit is on (UPower 1.90+), else None."""
    try:
        _obj, props = _upower_battery()
        if props is None:
            return None
        if not bool(props.Get("org.freedesktop.UPower.Device", "ChargeThresholdEnabled")):
            return None
        return int(props.Get("org.freedesktop.UPower.Device", "ChargeEndThreshold"))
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


def fix(c: Conflict) -> str:
    """Blocking (pkexec / polkit may ask for the password): call it off the GUI thread."""
    if c.key in UNITS:
        from .. import sysfs
        sysfs.run_helper("disable-conflict", c.key)
        return f"{UNITS[c.key]} turned off"
    if c.key == "upower":
        import dbus
        obj, _props = _upower_battery()
        if obj is None:
            raise RuntimeError("UPower battery not found")
        dbus.Interface(obj, "org.freedesktop.UPower.Device").EnableChargeThreshold(False)
        return "The desktop's charge limit is off"
    raise RuntimeError("nothing to fix automatically")

