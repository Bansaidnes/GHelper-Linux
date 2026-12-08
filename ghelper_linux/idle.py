"""Keyboard backlight timeout (G-Helper Extra > Backlight > Timeout).

G-Helper times out on the last keyboard/mouse input, ignoring apps that keep the screen awake.
KDE doesn't tell apps the idle time on Wayland, so a tiny Wayland client (idle-helper/ghelper-idle,
built by install.sh) asks KWin for an *input* idle notification (ext_idle_notifier_v1 v2) and
prints "idle" / "resume"; a thread here turns those into keyboard off / restore."""
from __future__ import annotations

import subprocess
import threading
from pathlib import Path

TIMEOUTS = [0, 15, 30, 60, 120, 300]  # seconds, 0 = never (G-Helper's choices)
CANDIDATES = [Path.home() / ".local/lib/ghelper-linux/ghelper-idle",
              Path(__file__).resolve().parent.parent / "idle-helper/ghelper-idle"]


def _exe() -> Path | None:
    return next((p for p in CANDIDATES if p.exists()), None)


def available() -> tuple[bool, str]:
    return (True, "") if _exe() else (False, "idle helper not built (run install.sh)")


class IdleWatcher:
    def __init__(self, on_idle=None, on_resume=None):
        self.on_idle, self.on_resume = on_idle, on_resume
        self.proc: subprocess.Popen | None = None
        self.seconds = 0

    def set_timeout(self, seconds: int):
        if seconds == self.seconds and (self.proc is not None) == (seconds > 0):
            return
        self.stop()
        self.seconds = seconds
        exe = _exe()
        if seconds <= 0 or not exe:
            return
        self.proc = subprocess.Popen([str(exe), str(seconds)], stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True)
        threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()

    def _read(self, proc):
        for line in proc.stdout:
            cb = self.on_idle if line.strip() == "idle" else self.on_resume
            if cb:
                try:
                    cb()
                except Exception:
                    pass

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None
