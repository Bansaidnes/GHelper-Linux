"""power-profiles-daemon (and tuned-ppd, which serves the same API) over the system D-Bus.

When one of them runs it owns /sys/firmware/acpi/platform_profile: it restores its own profile on
start/resume and follows kernel changes. Writing the sysfs file behind its back works, but its state
(and the desktop's power slider) then disagrees with ours, so without asusd the app sets the profile
through the daemon instead (no root helper needed: the daemon's polkit rule allows active sessions).
With asusd running, asusd writes the kernel attribute and the daemon follows the change.
"""
from __future__ import annotations

import os

NAMES = (("org.freedesktop.UPower.PowerProfiles", "/org/freedesktop/UPower/PowerProfiles"),
         ("net.hadess.PowerProfiles", "/net/hadess/PowerProfiles"))
PROPS = "org.freedesktop.DBus.Properties"
# G-Helper mode -> PPD profile
TO_PPD = {"silent": "power-saver", "balanced": "balanced", "turbo": "performance"}
FROM_PPD = {v: k for k, v in TO_PPD.items()}


class PPDError(RuntimeError):
    pass


def _bus():
    if os.environ.get("GHELPER_OFFLINE"):
        raise PPDError("offline (simulation)")
    try:
        import dbus
        return dbus.SystemBus()
    except Exception as e:  # noqa: BLE001 - dbus missing or no system bus
        raise PPDError(str(e)) from e


def _service() -> tuple[str, str] | None:
    try:
        bus = _bus()
        for name, path in NAMES:
            if bus.name_has_owner(name):
                return name, path
    except Exception:  # noqa: BLE001
        return None
    return None


def daemon() -> str | None:
    """'power-profiles-daemon' / 'tuned-ppd' when one owns the API, else None."""
    svc = _service()
    if not svc:
        return None
    try:
        bus = _bus()
        pid = int(bus.get_object("org.freedesktop.DBus", "/org/freedesktop/DBus")
                  .GetConnectionUnixProcessID(svc[0], dbus_interface="org.freedesktop.DBus"))
        with open(f"/proc/{pid}/comm") as f:
            comm = f.read().strip()
        return "tuned-ppd" if "tuned" in comm else "power-profiles-daemon"
    except Exception:  # noqa: BLE001
        return "power-profiles-daemon"


def available() -> bool:
    return _service() is not None


def _props():
    svc = _service()
    if not svc:
        raise PPDError("power-profiles-daemon is not running")
    import dbus
    name, path = svc
    try:
        return dbus.Interface(_bus().get_object(name, path), PROPS), name
    except dbus.DBusException as e:
        raise PPDError(e.get_dbus_message()) from e


def active() -> str:
    """Current PPD profile name (power-saver / balanced / performance)."""
    import dbus
    p, name = _props()
    try:
        return str(p.Get(name, "ActiveProfile"))
    except dbus.DBusException as e:
        raise PPDError(e.get_dbus_message()) from e


def mode() -> str | None:
    return FROM_PPD.get(active())


def profiles() -> list[str]:
    import dbus
    p, name = _props()
    try:
        return [str(d["Profile"]) for d in p.Get(name, "Profiles")]
    except dbus.DBusException as e:
        raise PPDError(e.get_dbus_message()) from e


def set_mode(mode: str):
    """Switch the daemon's profile for a G-Helper base mode."""
    import dbus
    want = TO_PPD.get(mode, "balanced")
    p, name = _props()
    try:
        if want not in profiles():
            want = "balanced"
        p.Set(name, "ActiveProfile", dbus.String(want))
    except dbus.DBusException as e:
        raise PPDError(e.get_dbus_message()) from e


def owns_platform_profile() -> bool:
    """The daemon runs and the machine has an ACPI platform profile for it to drive."""
    from .. import sysfs
    return sysfs.exists("/sys/firmware/acpi/platform_profile") and available()
