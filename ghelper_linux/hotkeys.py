"""ASUS hotkeys (M4/ROG key, Fn+F5, Fn+F4) read straight from the asus-nb-wmi input device,
like G-Helper listens to ASUS ACPI events. A udev rule (installed by install.sh) gives the
logged-in user read access to just this device. Keys above 255 (Fn+F5) can't be KDE shortcuts,
which is why this reader exists."""
from __future__ import annotations

import os
import struct
import threading

from PySide6.QtCore import QObject, Signal

DEVICE = "/dev/input/by-path/platform-asus-nb-wmi-event"
EV_KEY = 1
KEYS = {202: "m4", 470: "fn_f5", 203: "fn_f4"}  # KEY_PROG3, KEY_FN_F5, KEY_PROG4
ACTIONS = {"none": "Do nothing", "app": "Open G-Helper window", "mode": "Toggle performance mode",
           "aura": "Toggle Aura mode", "screen": "Toggle refresh rate", "gpu": "Toggle Eco / Standard"}
DEFAULT_BINDINGS = {"m4": "app", "fn_f5": "mode", "fn_f4": "aura"}
_FMT = "llHHi"
_SIZE = struct.calcsize(_FMT)


def available() -> tuple[bool, str]:
    if not os.path.exists(DEVICE):
        return False, "asus-nb-wmi hotkey device not found"
    if not os.access(DEVICE, os.R_OK):
        return False, "No read access to the ASUS hotkey device (run install.sh for the udev rule, then log out and in)"
    return True, ""


class HotkeyReader(QObject):
    pressed = Signal(str)

    def start(self):
        ok, _ = available()
        if ok:
            threading.Thread(target=self._run, daemon=True).start()
        return ok

    def _run(self):
        try:
            with open(DEVICE, "rb", buffering=0) as f:
                while True:
                    data = f.read(_SIZE)
                    if len(data) < _SIZE:
                        return
                    _s, _us, typ, code, value = struct.unpack(_FMT, data)
                    if typ == EV_KEY and value == 1 and code in KEYS:
                        self.pressed.emit(KEYS[code])
        except OSError:
            return
