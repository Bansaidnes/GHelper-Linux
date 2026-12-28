"""Desktop abstraction layer. `desktop.get()` returns the cached Desktop for this session.

Override detection with GHELPER_DESKTOP=kde|gnome|niri|wlroots|x11|generic."""
from __future__ import annotations

import os
import re
import shutil
import threading

from .base import Desktop

NAMES = ("kde", "gnome", "niri", "wlroots", "x11", "generic")
WLROOTS_DESKTOPS = {"sway", "swayfx", "hyprland", "river", "labwc", "wayfire", "dwl", "wlroots", "scroll", "mango"}

_lock = threading.Lock()
_cached: Desktop | None = None


def detect(env=None, have=shutil.which) -> str:
    """Pick a backend name from XDG_CURRENT_DESKTOP / XDG_SESSION_TYPE / WAYLAND_DISPLAY and installed tools."""
    env = os.environ if env is None else env
    forced = env.get("GHELPER_DESKTOP", "").strip().lower()
    if forced in NAMES:
        return forced
    cur = {t for t in re.split(r"[:;]", env.get("XDG_CURRENT_DESKTOP", "").lower()) if t}
    wayland = bool(env.get("WAYLAND_DISPLAY")) or env.get("XDG_SESSION_TYPE", "").lower() == "wayland"
    if "kde" in cur or env.get("KDE_FULL_SESSION") == "true":
        return "kde"
    if any(t.startswith("gnome") for t in cur):
        return "gnome"
    if "niri" in cur or env.get("NIRI_SOCKET"):
        return "niri"
    if cur & WLROOTS_DESKTOPS or env.get("SWAYSOCK") or env.get("HYPRLAND_INSTANCE_SIGNATURE"):
        return "wlroots"
    if wayland:
        return "wlroots" if have("wlr-randr") or have("hyprctl") else "generic"
    if env.get("DISPLAY") or env.get("XDG_SESSION_TYPE", "").lower() == "x11":
        return "x11"
    return "generic"


def create(name: str) -> Desktop:
    if name == "kde":
        from .kde import KDE
        return KDE()
    if name == "gnome":
        from .gnome import GNOME
        return GNOME()
    if name == "niri":
        from .niri import Niri
        return Niri()
    if name == "wlroots":
        from .wlroots import Wlroots
        return Wlroots()
    if name == "x11":
        from .x11 import X11
        return X11()
    return Desktop()


def get() -> Desktop:
    global _cached
    with _lock:
        if _cached is None:
            _cached = create(detect())
        return _cached


def reset():
    """Forget the cached desktop (tests, changed GHELPER_DESKTOP)."""
    global _cached
    with _lock:
        _cached = None


__all__ = ["Desktop", "get", "detect", "create", "reset", "NAMES"]
