"""Loads place.js into KWin so G-Helper's windows open where they do on Windows (KDE only; place.js lives here,
the loader is desktop/kde.py). No-ops elsewhere."""
from __future__ import annotations

from pathlib import Path

SCRIPT = Path(__file__).parent / "place.js"
NAME = "ghelper-linux-placement"


def load(topmost: bool = False) -> bool:
    from .. import desktop
    return desktop.get().place_windows(topmost)


def unload():
    from .. import desktop
    desktop.get().unplace_windows()
