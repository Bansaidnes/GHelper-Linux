"""Keyboard backlight timeout (G-Helper Extra > Backlight > Timeout). KDE doesn't tell apps the idle
time on Wayland, so this runs swayidle, which uses the Wayland idle-notify protocol KWin supports,
and has it message the running app on idle / activity."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

TIMEOUTS = [0, 15, 30, 60, 120, 300]  # seconds, 0 = never (G-Helper's choices)
BIN = Path.home() / ".local/bin/ghelper-linux"


def available() -> tuple[bool, str]:
    if not shutil.which("swayidle"):
        return False, "Needs swayidle: sudo pacman -S swayidle"
    return True, ""


class IdleWatcher:
    def __init__(self):
        self.proc: subprocess.Popen | None = None
        self.seconds = 0

    def set_timeout(self, seconds: int):
        if seconds == self.seconds and (self.proc is None) == (seconds == 0):
            return
        self.stop()
        self.seconds = seconds
        if seconds <= 0 or not available()[0]:
            return
        exe = str(BIN) if BIN.exists() else f"{sys.executable} -m ghelper_linux"
        self.proc = subprocess.Popen(
            ["swayidle", "-w", "timeout", str(seconds), f"{exe} --action kbd_idle", "resume", f"{exe} --action kbd_wake"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None
