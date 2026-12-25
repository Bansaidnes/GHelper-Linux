"""colord (org.freedesktop.ColorManager, system bus): assign an ICC profile to the built-in display.

GNOME (gnome-settings-daemon's color plugin applies the profile's VCGT) and X11 sessions with a colord session
agent use this. The profile is created from an open file descriptor in the `temp` scope, so it needs no copy in
~/.local/share/icc and disappears with the daemon; the service re-applies it at start."""
from __future__ import annotations

import logging
import os

from .display import DisplayError

log = logging.getLogger("ghelper")

NAME, PATH = "org.freedesktop.ColorManager", "/org/freedesktop/ColorManager"
IFACE, DEVICE_IFACE, PROFILE_IFACE = NAME, NAME + ".Device", NAME + ".Profile"
PROPS = "org.freedesktop.DBus.Properties"


def _bus():
    try:
        import dbus
        return dbus.SystemBus()
    except Exception as e:  # noqa: BLE001
        raise DisplayError(f"system bus unavailable: {e}") from e


def _call(bus, path: str, iface: str, method: str, *args, signature: str | None = None):
    try:
        obj = bus.get_object(NAME, path, introspect=False)
        kw = {"timeout": 5}
        if signature:
            kw["signature"] = signature
        return obj.get_dbus_method(method, iface)(*args, **kw)
    except Exception as e:  # noqa: BLE001 - DBusException, missing service
        raise DisplayError(f"colord {method}: {e}") from e


def _prop(bus, path: str, iface: str, name: str):
    return _call(bus, path, PROPS, "Get", iface, name, signature="ss")


def available(bus=None) -> bool:
    """colord answers on the system bus (it is bus-activated, so asking starts it)."""
    try:
        _call(bus or _bus(), PATH, IFACE, "GetDevicesByKind", "display")
        return True
    except DisplayError:
        return False


def find_device(connector: str | None, bus=None) -> str | None:
    """Object path of the colord display device for this connector (matches the XRANDR_name metadata that
    gnome-settings-daemon and colord-session set), else the only embedded display, else None."""
    bus = bus or _bus()
    devices = [str(p) for p in _call(bus, PATH, IFACE, "GetDevicesByKind", "display")]
    embedded = []
    for d in devices:
        try:
            meta = {str(k): str(v) for k, v in _prop(bus, d, DEVICE_IFACE, "Metadata").items()}
        except DisplayError:
            meta = {}
        name = meta.get("XRANDR_name") or meta.get("OutputName") or ""
        if connector and name.replace("-", "").lower() == connector.replace("-", "").lower():
            return d
        try:
            if bool(_prop(bus, d, DEVICE_IFACE, "Embedded")):
                embedded.append(d)
        except DisplayError:
            pass
    return embedded[0] if len(embedded) == 1 else None


def assign(path: str, connector: str | None, profile_id: str, bus=None) -> str:
    """Create the profile from `path` and make it the default for the display. Returns the profile object path."""
    import dbus
    bus = bus or _bus()
    dev = find_device(connector, bus)
    if not dev:
        raise DisplayError("colord has no display device for the built-in panel")
    try:
        prof = str(_call(bus, PATH, IFACE, "FindProfileById", profile_id))
    except DisplayError:
        prof = None
    if prof is None:
        fd = os.open(path, os.O_RDONLY)
        try:
            prof = str(_call(bus, PATH, IFACE, "CreateProfileWithFd", profile_id, "temp", dbus.types.UnixFd(fd),
                             {"Filename": path}, signature="ssha{ss}"))
        finally:
            os.close(fd)
    if prof not in [str(p) for p in _prop(bus, dev, DEVICE_IFACE, "Profiles")]:     # colord refuses a second add
        _call(bus, dev, DEVICE_IFACE, "AddProfile", "hard", prof, signature="so")
    _call(bus, dev, DEVICE_IFACE, "MakeProfileDefault", prof, signature="o")
    return prof


def clear(connector: str | None, id_prefix: str, bus=None):
    """Remove every profile of ours (id starting with id_prefix) from the display; the previous default returns."""
    bus = bus or _bus()
    dev = find_device(connector, bus)
    if not dev:
        return
    for p in _prop(bus, dev, DEVICE_IFACE, "Profiles"):
        try:
            pid = str(_prop(bus, str(p), PROFILE_IFACE, "ProfileId"))
        except DisplayError:
            continue
        if pid.startswith(id_prefix):
            _call(bus, dev, DEVICE_IFACE, "RemoveProfile", str(p), signature="o")
