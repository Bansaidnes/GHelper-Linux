"""X11: xrandr for refresh rates, XScreenSaver (libXss via ctypes) for idle time."""
from __future__ import annotations

import ctypes
import ctypes.util
import os
import re

from ..backend.display import DisplayError
from .base import Desktop, PollingIdleWatcher, pick_panel, run

MODE_RE = re.compile(r"^\s+(\d+x\d+\S*)\s+(.*)$")
RATE_RE = re.compile(r"(\d+(?:\.\d+)?)([*+]*)")


def parse_xrandr(text: str, hint: str | None = None) -> dict | None:
    """Panel info from `xrandr` output: {'name','width','height','current','rates','raw':{hz: '59.88'}}."""
    outputs: dict[str, list[tuple[str, list[tuple[str, bool]]]]] = {}
    cur_out = None
    for line in text.splitlines():
        m = re.match(r"^(\S+) (connected|disconnected)", line)
        if m:
            cur_out = m.group(1) if m.group(2) == "connected" else None
            if cur_out:
                outputs[cur_out] = []
            continue
        mm = MODE_RE.match(line)
        if mm and cur_out:
            rates = [(r.group(1), "*" in r.group(2)) for r in RATE_RE.finditer(mm.group(2))]
            outputs[cur_out].append((mm.group(1), rates))
    name = pick_panel(list(outputs), hint)
    if not name:
        return None
    modes = outputs[name]
    cur = next(((res, r) for res, rs in modes for r, star in rs if star), None)
    if not cur:
        return None
    res, rate = cur
    mm = re.match(r"(\d+)x(\d+)", res)
    w, h = int(mm.group(1)), int(mm.group(2))
    raw: dict[int, str] = {}
    for r, rs in modes:
        if r == res:
            for val, _star in rs:
                raw.setdefault(round(float(val)), val)
    return {"name": name, "width": w, "height": h, "current": round(float(rate)), "rates": sorted(raw),
            "mode": res, "raw": raw}


class XIdle:
    """XScreenSaver idle time in ms (own Display connection; use from a single thread)."""

    class Info(ctypes.Structure):
        _fields_ = [("window", ctypes.c_ulong), ("state", ctypes.c_int), ("kind", ctypes.c_int),
                    ("til_or_since", ctypes.c_ulong), ("idle", ctypes.c_ulong), ("event_mask", ctypes.c_ulong)]

    def __init__(self):
        x11 = ctypes.util.find_library("X11") or "libX11.so.6"
        xss = ctypes.util.find_library("Xss") or "libXss.so.1"
        try:
            self.x, self.xss = ctypes.CDLL(x11), ctypes.CDLL(xss)
        except OSError as e:
            raise DisplayError(f"libXss not available: {e}") from e
        self.x.XOpenDisplay.restype = ctypes.c_void_p
        self.x.XOpenDisplay.argtypes = [ctypes.c_char_p]
        self.x.XDefaultRootWindow.restype = ctypes.c_ulong
        self.x.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
        self.x.XCloseDisplay.argtypes = [ctypes.c_void_p]
        self.x.XFree.argtypes = [ctypes.c_void_p]
        self.xss.XScreenSaverAllocInfo.restype = ctypes.POINTER(self.Info)
        self.xss.XScreenSaverQueryInfo.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(self.Info)]
        self.dpy = self.x.XOpenDisplay(None)
        if not self.dpy:
            raise DisplayError("cannot open the X display")
        self.root = self.x.XDefaultRootWindow(self.dpy)
        self.info = self.xss.XScreenSaverAllocInfo()

    def read(self) -> int:
        if not self.xss.XScreenSaverQueryInfo(self.dpy, self.root, self.info):
            raise DisplayError("XScreenSaverQueryInfo failed")
        return int(self.info.contents.idle)

    def close(self):
        if self.dpy:
            self.x.XFree(ctypes.cast(self.info, ctypes.c_void_p))
            self.x.XCloseDisplay(self.dpy)
            self.dpy = None


class X11(Desktop):
    name = "x11"

    def _panel_info(self) -> dict | None:
        return parse_xrandr(run(["xrandr", "--query"]), self.panel())

    def _apply_rate(self, info: dict, hz: int):
        rate = info.get("raw", {}).get(hz, str(hz))
        run(["xrandr", "--output", info["name"], "--mode", info.get("mode", f"{info['width']}x{info['height']}"),
             "--rate", rate])

    # ---- colour: colord (needs a session agent such as gnome-settings-daemon, colord-kde or xiccd)
    def icc_supported(self) -> bool:
        return self._colord_supported()

    def icc_set(self, path: str | None, restore: dict | None = None):
        self._colord_set(path)

    def idle_supported(self) -> bool:
        return bool(os.environ.get("DISPLAY")) and bool(ctypes.util.find_library("Xss"))

    def idle_watcher(self, on_idle=None, on_resume=None):
        return PollingIdleWatcher(XIdle, on_idle, on_resume, interval=2.0) if self.idle_supported() else None
