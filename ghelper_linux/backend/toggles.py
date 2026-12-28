"""Hardware/desktop toggles behind the hotkey actions (G-Helper InputDispatcher.cs, TouchscreenHelper.cs,
Audio.cs): Fn lock, camera, touchpad, touchscreen, microphone mute, screen off/lock, volume, media keys.

Every function raises ToggleError (never anything else) with a readable message."""
from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess

from .. import sysfs
from .display import DisplayError

WMI = "/sys/devices/platform/asus-nb-wmi"


class ToggleError(RuntimeError):
    pass


def _run(argv: list[str], timeout: float = 5, check: bool = True, c_locale: bool = False) -> str:
    from ..desktop.base import run
    try:
        return run(argv, timeout=timeout, check=check, c_locale=c_locale)
    except DisplayError as e:
        raise ToggleError(str(e)) from e


def _desktop() -> str:
    from .. import desktop
    return desktop.get().name


# ---------------------------------------------------------------- Fn lock
def fnlock_path() -> str | None:
    """asus-nb-wmi fnlock_default, or the hid-asus keyboard's fn_lock attribute."""
    for p in (f"{WMI}/fnlock_default", *sysfs.glob("/sys/bus/hid/drivers/asus/*/fn_lock")):
        if sysfs.exists(p):
            return p
    return None


def fnlock_supported() -> bool:
    return fnlock_path() is not None


def fnlock_get(inverted: bool = False) -> bool | None:
    p = fnlock_path()
    v = sysfs.read_int(p) if p else None
    return None if v is None else bool(v) ^ (inverted and "asus-nb-wmi" in p)


def fnlock_set(on: bool, inverted: bool = False):
    """HardwareFnLock: DeviceSet(FnLock, fnLock ^ IsInvertedFNLock). The hid-asus attribute is not inverted."""
    p = fnlock_path()
    if not p:
        raise ToggleError("This keyboard has no Fn lock switch (needs asus-nb-wmi fnlock_default or hid-asus fn_lock)")
    try:
        sysfs.write(p, int(on ^ (inverted and "asus-nb-wmi" in p)))
    except sysfs.SysfsError as e:
        raise ToggleError(str(e)) from e


# ---------------------------------------------------------------- camera
def camera_attr() -> str | None:
    p = f"{WMI}/camera"
    return p if sysfs.exists(p) else None


CAMERA_STATE = "/run/ghelper-linux-cameras"      # written by helper/ghelper-linux-helper


def uvc_cameras() -> list[str]:
    """USB video-class camera devices (sysfs dir names under /sys/bus/usb/devices) on the internal bus."""
    out = []
    for d in sysfs.glob("/sys/bus/usb/devices/*/product"):
        base = os.path.dirname(d)
        for intf in sysfs.glob(base + ":*/bInterfaceClass"):
            if sysfs.read(intf) == "0e":
                out.append(os.path.basename(base))
                break
    # a de-authorised camera has no interfaces left: the root helper keeps a list of the ones it switched off
    for name in (sysfs.read(CAMERA_STATE, "") or "").split():
        if sysfs.exists(f"/sys/bus/usb/devices/{name}/authorized"):
            out.append(name)
    return sorted(set(out))


def camera_supported() -> bool:
    return camera_attr() is not None or bool(uvc_cameras())


def camera_enabled() -> bool | None:
    p = camera_attr()
    if p:
        v = sysfs.read_int(p)
        return None if v is None else bool(v)
    cams = uvc_cameras()
    if cams:
        v = sysfs.read_int(f"/sys/bus/usb/devices/{cams[0]}/authorized")
        return None if v is None else bool(v)
    return None


def camera_set(on: bool):
    """asus-wmi camera attribute when present, else USB 'authorized' of the UVC camera (the camera
    disappears from every app, like the upstream shutter). Writes go through the root helper."""
    p = camera_attr()
    targets = [p] if p else [f"/sys/bus/usb/devices/{c}/authorized" for c in uvc_cameras()]
    if not targets:
        raise ToggleError("No camera switch found")
    try:
        for t in targets:
            sysfs.write(t, int(on))
    except sysfs.SysfsError as e:
        raise ToggleError(str(e)) from e


def camera_toggle() -> bool:
    cur = camera_enabled()
    new = not (True if cur is None else cur)
    camera_set(new)
    return new


# ---------------------------------------------------------------- touchpad
def _touchpad_devices_x11() -> list[str]:
    out = _run(["xinput", "list", "--name-only"]).splitlines()
    return [n for n in out if re.search(r"touchpad|trackpad", n, re.I)]


def _x11_enabled(name: str) -> bool:
    return re.search(r"Device Enabled \(\d+\):\s+1", _run(["xinput", "list-props", name])) is not None


def touchpad_enabled() -> bool | None:
    d = _desktop()
    try:
        if d == "kde":
            devs = [pr for _p, pr in _kwin_devices() if pr.get("touchpad")]
            return all(bool(pr.get("enabled")) for pr in devs) if devs else None
        if d == "gnome":
            return _run(["gsettings", "get", "org.gnome.desktop.peripherals.touchpad", "send-events"]).strip(
                "' \n") == "enabled"
        if d == "x11":
            names = _touchpad_devices_x11()
            return _x11_enabled(names[0]) if names else None
    except (ToggleError, DisplayError):
        return None
    return None


def touchpad_toggle() -> bool:
    """Toggle the touchpad through the desktop: KWin input devices, GNOME gsettings, X11 xinput.
    Returns the new state (True = enabled)."""
    d = _desktop()
    try:
        if d == "kde":
            return _kwin_toggle("touchpad")
        if d == "gnome":
            new = not touchpad_enabled()
            _run(["gsettings", "set", "org.gnome.desktop.peripherals.touchpad", "send-events",
                  "enabled" if new else "disabled"])
            return new
        if d == "x11":
            names = _touchpad_devices_x11()
            if not names:
                raise ToggleError("No touchpad found")
            new = not _x11_enabled(names[0])
            _run(["xinput", "enable" if new else "disable", names[0]])
            return new
    except DisplayError as e:
        raise ToggleError(str(e)) from e
    raise ToggleError(f"Touchpad toggle is not supported on {d}")


# ---------------------------------------------------------------- touchscreen
def _kwin_devices() -> list[tuple[str, dict]]:
    """[(object path, properties)] for KWin's input devices (org.kde.KWin.InputDevice)."""
    from ..desktop.base import dbus_call, session_bus
    bus = session_bus()
    names = dbus_call(bus, "org.kde.KWin", "/org/kde/KWin/InputDevice", "org.freedesktop.DBus.Properties",
                      "Get", "org.kde.KWin.InputDeviceManager", "devicesSysNames")
    out = []
    for n in names:
        p = f"/org/kde/KWin/InputDevice/{n}"
        props = dbus_call(bus, "org.kde.KWin", p, "org.freedesktop.DBus.Properties", "GetAll",
                          "org.kde.KWin.InputDevice")
        out.append((p, {str(k): v for k, v in props.items()}))
    return out


def _kwin_toggle(kind: str) -> bool:
    from ..desktop.base import dbus_call, session_bus
    devs = [(p, pr) for p, pr in _kwin_devices() if bool(pr.get(kind))]
    if not devs:
        raise ToggleError(f"No {kind} found")
    new = not all(bool(pr.get("enabled")) for _p, pr in devs)
    bus = session_bus()
    for p, _pr in devs:
        dbus_call(bus, "org.kde.KWin", p, "org.freedesktop.DBus.Properties", "Set", "org.kde.KWin.InputDevice",
                  "enabled", __import__("dbus").Boolean(new), signature="ssv")
    return new


def touchscreen_supported() -> bool:
    d = _desktop()
    try:
        if d == "kde":
            return any(bool(pr.get("touch")) for _p, pr in _kwin_devices())
        if d == "x11" and shutil.which("xinput"):
            return bool(_touch_x11())
    except (DisplayError, Exception):  # noqa: BLE001
        return False
    return False


def _touch_x11() -> list[str]:
    return [n for n in _run(["xinput", "list", "--name-only"]).splitlines() if re.search(r"touchscreen|touch screen", n, re.I)]


def touchscreen_toggle() -> bool:
    """TouchscreenHelper.ToggleTouchscreen. Returns the new state (True = on)."""
    d = _desktop()
    try:
        if d == "kde":
            return _kwin_toggle("touch")
        if d == "x11":
            names = _touch_x11()
            if not names:
                raise ToggleError("No touchscreen found")
            cur = _x11_enabled(names[0])
            for n in names:
                _run(["xinput", "disable" if cur else "enable", n])
            return not cur
    except DisplayError as e:
        raise ToggleError(str(e)) from e
    raise ToggleError(f"Touchscreen toggle is not supported on {d}")


# ---------------------------------------------------------------- audio
def _pw() -> bool:
    return shutil.which("wpctl") is not None


def mic_muted() -> bool | None:
    try:
        if _pw():
            return "[MUTED]" in _run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SOURCE@"])
        if shutil.which("pactl"):
            return "yes" in _run(["pactl", "get-source-mute", "@DEFAULT_SOURCE@"], c_locale=True)
    except ToggleError:
        return None
    return None


def mic_toggle() -> bool:
    """Audio.ToggleMicMute. Returns True when the microphone is now muted."""
    if _pw():
        _run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SOURCE@", "toggle"])
    elif shutil.which("pactl"):
        _run(["pactl", "set-source-mute", "@DEFAULT_SOURCE@", "toggle"])
    else:
        raise ToggleError("wpctl or pactl is required to mute the microphone")
    return bool(mic_muted())


def volume(action: str):
    """action: mute | up | down (5 % steps) on the default sink."""
    if _pw():
        sink = "@DEFAULT_AUDIO_SINK@"
        argv = {"mute": ["wpctl", "set-mute", sink, "toggle"],
                "up": ["wpctl", "set-volume", "-l", "1.0", sink, "5%+"],
                "down": ["wpctl", "set-volume", sink, "5%-"]}[action]
    elif shutil.which("pactl"):
        argv = {"mute": ["pactl", "set-sink-mute", "@DEFAULT_SINK@", "toggle"],
                "up": ["pactl", "set-sink-volume", "@DEFAULT_SINK@", "+5%"],
                "down": ["pactl", "set-sink-volume", "@DEFAULT_SINK@", "-5%"]}[action]
    else:
        raise ToggleError("wpctl or pactl is required for volume control")
    _run(argv)


def media_play_pause():
    if shutil.which("playerctl"):
        _run(["playerctl", "play-pause"])
        return
    try:
        import dbus
        bus = dbus.SessionBus()
        names = [n for n in bus.list_names() if str(n).startswith("org.mpris.MediaPlayer2.")]
        if not names:
            raise ToggleError("No media player is running")
        dbus.Interface(bus.get_object(names[0], "/org/mpris/MediaPlayer2"),
                       "org.mpris.MediaPlayer2.Player").PlayPause()
    except ToggleError:
        raise
    except Exception as e:  # noqa: BLE001
        raise ToggleError(f"play/pause: {e}") from e


# ---------------------------------------------------------------- screen, session
def lock_screen():
    try:
        _run(["loginctl", "lock-session"])
    except ToggleError:
        _run(["xdg-screensaver", "lock"])


def screen_off():
    """NativeMethods.TurnOffScreen."""
    d = _desktop()
    if d == "kde" and shutil.which("kscreen-doctor"):
        _run(["kscreen-doctor", "--dpms", "off"])
    elif d == "x11" and shutil.which("xset"):
        _run(["xset", "dpms", "force", "off"])
    elif d == "gnome":
        _run(["busctl", "--user", "set-property", "org.gnome.Mutter.DisplayConfig", "/org/gnome/Mutter/DisplayConfig",
              "org.gnome.Mutter.DisplayConfig", "PowerSaveMode", "i", "1"])
    elif d == "niri":
        _run(["niri", "msg", "action", "power-off-monitors"])       # any key or the mouse turns them on again
    elif shutil.which("wlr-randr") and d == "wlroots":
        from ..desktop.base import detect_panel
        _run(["wlr-randr", "--output", detect_panel() or "eDP-1", "--off"])
    else:
        raise ToggleError(f"Turning the screen off is not supported on {d}")


def screenshot():
    for tool, argv in (("spectacle", ["spectacle", "-r", "-b"]), ("gnome-screenshot", ["gnome-screenshot", "-i"]),
                       ("flameshot", ["flameshot", "gui"]), ("grim", ["sh", "-c", "grim - | wl-copy"])):
        if shutil.which(tool):
            subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            return
    raise ToggleError("No screenshot tool found (spectacle, gnome-screenshot, flameshot or grim)")


def launch(command: str):
    """LaunchProcess: run a user command detached."""
    import shlex
    if not command.strip():
        return
    try:
        subprocess.Popen(shlex.split(command), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    except (OSError, ValueError) as e:
        raise ToggleError(f"{command}: {e}") from e


def calculator():
    for t in ("kcalc", "gnome-calculator", "mate-calc", "qalculate-gtk", "galculator"):
        if shutil.which(t):
            launch(t)
            return
    raise ToggleError("No calculator application found")


def main_backlight(devs: list[str]) -> str | None:
    """The built-in screen's backlight: never the ScreenPad (asus_screenpad sorts before intel_backlight), the
    kernel's preferred kinds first (raw/firmware over platform such as acpi_video), nvidia last."""
    rank = {"raw": 0, "firmware": 1, "platform": 2}
    devs = [d for d in devs if os.path.exists(d + "/brightness") and "screenpad" not in os.path.basename(d)]
    if not devs:
        return None

    def key(d):
        try:
            with open(d + "/type") as f:
                kind = f.read().strip()
        except OSError:
            kind = ""
        return (os.path.basename(d).startswith("nvidia"), rank.get(kind, 3), d)
    return sorted(devs, key=key)[0]


def screen_brightness_step(delta_percent: int) -> int:
    """Built-in panel brightness +/- percent through logind (no root needed). Returns the new percent."""
    dev = main_backlight(glob.glob("/sys/class/backlight/*"))
    if dev is None:
        raise ToggleError("No backlight device")
    mx = int(open(dev + "/max_brightness").read())
    cur = int(open(dev + "/brightness").read())
    new = max(1, min(mx, cur + round(mx * delta_percent / 100)))
    try:
        import dbus
        bus = dbus.SystemBus()
        s = dbus.Interface(bus.get_object("org.freedesktop.login1", "/org/freedesktop/login1/session/auto"),
                           "org.freedesktop.login1.Session")
        s.SetBrightness("backlight", os.path.basename(dev), dbus.UInt32(new))
    except Exception as e:  # noqa: BLE001
        raise ToggleError(f"brightness: {e}") from e
    return round(new * 100 / mx)
