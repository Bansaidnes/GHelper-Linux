"""Keyboard backlight timeout (G-Helper Extra > Backlight > Timeout).

G-Helper times out on the last keyboard/mouse input, ignoring apps that keep the screen awake.
The desktop picks the mechanism (desktop.get().idle_watcher): Wayland ext-idle-notify helper
(idle-helper/ghelper-idle, built by install.sh) on KDE/wlroots, Mutter IdleMonitor on GNOME,
XScreenSaver on X11."""
from __future__ import annotations

from . import desktop
from .desktop.base import IDLE_CANDIDATES as CANDIDATES  # noqa: F401
from .desktop.base import idle_helper as _exe  # noqa: F401

TIMEOUTS = [0, 15, 30, 60, 120, 300]  # seconds, 0 = never (G-Helper's choices)


def available() -> tuple[bool, str]:
    if desktop.get().idle_supported():
        return True, ""
    return False, "idle detection unavailable (build the idle helper with install.sh, or needs GNOME/X11)"


class IdleWatcher:
    def __init__(self, on_idle=None, on_resume=None):
        self.on_idle, self.on_resume = on_idle, on_resume
        self._impl = None
        self.seconds = 0

    def set_timeout(self, seconds: int):
        if self._impl is None:
            if seconds <= 0:
                self.seconds = 0
                return
            self._impl = desktop.get().idle_watcher(self.on_idle, self.on_resume)
            if self._impl is None:
                return
        self.seconds = seconds
        self._impl.set_timeout(seconds)

    def stop(self):
        if self._impl is not None:
            self._impl.stop()
