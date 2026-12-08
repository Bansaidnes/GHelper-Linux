"""Register G-Helper's global shortcuts right away (KDE otherwise only reads kglobalshortcutsrc at login).
Run by install.sh: python3 -m ghelper_linux.shortcuts

M4 (ROG key) on the GU605 comes from the built-in keyboard as KEY_PROG1 = Qt "Launch (1)",
not from the asus-nb-wmi device, so it is bound here as a normal shortcut. The desktop decides how:
KDE kglobalaccel, GNOME custom keybindings, the GlobalShortcuts portal elsewhere (Sway/Hyprland users
bind keys in their compositor config instead)."""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

COMPONENT, FRIENDLY = "ghelper-linux.desktop", "G-Helper Linux"


def _bin() -> str:
    p = Path.home() / ".local/bin/ghelper-linux"
    return str(p) if p.exists() else (shutil.which("ghelper-linux") or "ghelper-linux")


def mapping() -> dict:
    """{action_id: (description, default key, command argv)}"""
    b = _bin()
    return {"_launch": ("G-Helper Linux", "Ctrl+Shift+F12", [b, "--show"]),
            "mode": ("Toggle performance mode", "Ctrl+Shift+F5", [b, "--mode", "next"]),
            "m4": ("M4 key (open G-Helper)", "Launch (1)", [b, "--key", "m4"])}


def shortcuts():
    """[(action, description, Qt key int)] (kept for callers of the old API)."""
    from .desktop.kde import KDE
    return [(a, d, KDE.qt_key(k)) for a, (d, k, _c) in mapping().items()]


def register() -> bool:
    from . import desktop
    try:
        return desktop.get().register_shortcuts(mapping())
    except Exception as e:
        print(f"shortcuts not registered: {e}", file=sys.stderr)
        return False


def unregister() -> bool:
    from . import desktop
    try:
        return desktop.get().unregister_shortcuts()
    except Exception as e:
        print(f"shortcuts not removed: {e}", file=sys.stderr)
        return False


if __name__ == "__main__":
    if "--remove" in sys.argv[1:]:
        unregister()
        sys.exit(0)
    sys.exit(0 if register() else 1)
