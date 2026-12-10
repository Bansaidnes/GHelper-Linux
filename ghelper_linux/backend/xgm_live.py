"""XG Mobile on/off without a reboot, through the root helper (`ghelper-linux-helper xgm`).

Writing egpu_enable on a running system, the way G-Helper does on Windows, is not safe on Linux while the NVIDIA
driver is bound: on a ROG Flow X16 GV601RE it reset the machine (kernel 7.2, "data fabric sync flood") or left the
driver wedged until a reboot (kernel 7.3, "remove device with non-zero usage count"). The helper does the sequence
ported from Asus GPU Tray and tested on that laptop: stop the services holding the card, refuse while anything
else holds it, unbind, secondary bus reset, remove, link down/up around egpu_enable, rescan. It runs as the
ghelper-linux-xgm@<mode>.service unit, so it finishes even if the app goes away.

KWin must not hold the NVIDIA card either: `ghelper-linux --xgm-kde` keeps it on the integrated GPU in KDE Plasma
(packaging/kde, opt-in). Otherwise the helper reports the compositor as the holder and changes nothing.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import time

from .. import sysfs

UNITS = ("/etc/systemd/system/ghelper-linux-xgm@.service", "/usr/lib/systemd/system/ghelper-linux-xgm@.service")
PROGRESS = "/run/ghelper-linux/xgm-progress"
TIMEOUT_S = 330                     # the unit's own TimeoutStartSec is 300
COMPOSITORS = ("kwin_wayland", "Xwayland", "gnome-shell", "Xorg", "kwin_x11")
# While a switch runs the app opens no NVIDIA device (sensors, overlay): the helper refuses while anything holds it.
busy = False
last_code = 0                       # the helper's exit code of the last switch (8: the firmware finishes it at reboot)
NOT_LIVE = 8


def available() -> bool:
    """The helper, its unit and pkexec are installed."""
    return (os.path.exists(sysfs.HELPER) and any(os.path.exists(u) for u in UNITS)
            and shutil.which("pkexec") is not None)


def progress() -> str:
    """The helper's last step, e.g. '12:00:01 egpu_enable -> 1'."""
    try:
        with open(PROGRESS, encoding="utf-8", errors="replace") as f:
            lines = f.read().strip().splitlines()
    except OSError:
        return ""
    return lines[-1] if lines else ""


def switch(on: bool, value: int = 1) -> tuple[bool, str]:
    """Blocking (~45 s): switch the XG Mobile, return (ok, message). Call it off the GUI thread.
    value 2 is asus-armoury's activation value for the 6850M dock (0x101)."""
    global busy, last_code
    last_code = 1
    mode = ("on2" if value == 2 else "on") if on else "off"
    busy = True
    try:
        time.sleep(0.5)             # a sensor read that already opened NVML finishes and closes it
        p = subprocess.run(["pkexec", sysfs.HELPER, "xgm", mode], stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, timeout=TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, f"XG Mobile switch: {e}"
    finally:
        busy = False
    last_code = p.returncode
    msg = (p.stdout.strip() or p.stderr.strip()).splitlines()
    text = msg[-1] if msg else f"XG Mobile switch failed (exit {p.returncode})"
    if p.returncode == 4 and any(c in text for c in COMPOSITORS):
        text += ("\n\nThe desktop itself uses the NVIDIA GPU. On KDE Plasma, `ghelper-linux --xgm-kde` keeps it on "
                 "the integrated GPU (log in again after it).")
    return p.returncode == 0, text
