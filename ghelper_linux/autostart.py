"""'Run on Startup' = an XDG autostart entry (Startup.Schedule), plus the user unit that re-applies the charge limit at
login (Startup.ScheduleCharge) when it is installed."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

FILE = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "autostart" / "ghelper-linux.desktop"
CHARGE_UNIT = "ghelper-linux-charge.service"
UNIT_FILE = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "systemd" / "user" / CHARGE_UNIT


def _exec() -> str:
    return f"{sys.executable} -m ghelper_linux --tray"


def entry(exe: str) -> str:
    return ("[Desktop Entry]\nType=Application\nName=G-Helper Linux\nComment=ASUS laptop control (tray)\n"
            f"Exec={exe}\nIcon=ghelper-linux\nTerminal=false\nStartupNotify=false\n"
            "X-KDE-autostart-after=panel\nX-GNOME-Autostart-enabled=true\n")


def _charge_unit(on: bool):
    """enable/disable the charge-limit user unit if install.sh put it there; never fails."""
    if not UNIT_FILE.exists() or not shutil.which("systemctl") or os.environ.get("GHELPER_SYSFS_ROOT"):
        return
    try:
        subprocess.run(["systemctl", "--user", "enable" if on else "disable", CHARGE_UNIT], capture_output=True,
                       timeout=10)
    except (OSError, subprocess.SubprocessError):
        pass


class Autostart:
    def enabled(self) -> bool:
        return FILE.exists()

    def set_enabled(self, on: bool):
        if on:
            FILE.parent.mkdir(parents=True, exist_ok=True)
            root = Path(__file__).resolve().parent.parent
            bin_ = Path.home() / ".local/bin/ghelper-linux"
            from .services import appimage
            img = appimage.path()             # never record the AppImage's mount path: it changes every start
            if bin_.exists():
                exe = f"{bin_} --tray"
            elif img:
                exe = f'"{img}" --tray'
            else:
                exe = f"env PYTHONPATH={root} {_exec()}"
            FILE.write_text(entry(exe))
        elif FILE.exists():
            FILE.unlink()
        _charge_unit(on)
