"""'Run on Startup' = an XDG autostart entry."""
from __future__ import annotations

import os
import sys
from pathlib import Path

FILE = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "autostart" / "ghelper-linux.desktop"


def _exec() -> str:
    return f"{sys.executable} -m ghelper_linux --tray"


class Autostart:
    def enabled(self) -> bool:
        return FILE.exists()

    def set_enabled(self, on: bool):
        if on:
            FILE.parent.mkdir(parents=True, exist_ok=True)
            root = Path(__file__).resolve().parent.parent
            bin_ = Path.home() / ".local/bin/ghelper-linux"
            exe = f"{bin_} --tray" if bin_.exists() else f"env PYTHONPATH={root} {_exec()}"
            FILE.write_text("[Desktop Entry]\nType=Application\nName=G-Helper Linux\n"
                            f"Exec={exe}\nIcon=ghelper-linux\n"
                            "X-KDE-autostart-after=panel\nX-GNOME-Autostart-enabled=true\n")
        elif FILE.exists():
            FILE.unlink()
