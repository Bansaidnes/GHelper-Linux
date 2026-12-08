"""Register G-Helper's KDE global shortcuts with kglobalaccel right away (otherwise KDE only reads
kglobalshortcutsrc at login). Run by install.sh: python3 -m ghelper_linux.shortcuts

M4 (ROG key) on the GU605 comes from the built-in keyboard as KEY_PROG1 = Qt "Launch (1)",
not from the asus-nb-wmi device, so it is bound here as a normal KDE shortcut."""
from __future__ import annotations

import sys

COMPONENT, FRIENDLY = "ghelper-linux.desktop", "G-Helper Linux"


def shortcuts():
    from PySide6.QtCore import Qt
    cs = Qt.KeyboardModifier.ControlModifier.value | Qt.KeyboardModifier.ShiftModifier.value
    return [("_launch", "G-Helper Linux", cs | Qt.Key.Key_F12.value),
            ("mode", "Toggle performance mode", cs | Qt.Key.Key_F5.value),
            ("m4", "M4 key (open G-Helper)", Qt.Key.Key_Launch1.value)]


def register() -> bool:
    try:
        import dbus
        ka = dbus.Interface(dbus.SessionBus().get_object("org.kde.kglobalaccel", "/kglobalaccel"),
                            "org.kde.KGlobalAccel")
        for action, name, key in shortcuts():
            aid = dbus.Array([COMPONENT, action, FRIENDLY, name], signature="s")
            ka.doRegister(aid)
            ka.setShortcut(aid, dbus.Array([key], signature="i"), dbus.UInt32(4))  # 4 = NoAutoloading
        return True
    except Exception as e:  # not KDE
        print(f"shortcuts not registered: {e}", file=sys.stderr)
        return False


if __name__ == "__main__":
    sys.exit(0 if register() else 1)
