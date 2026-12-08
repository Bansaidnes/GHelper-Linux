"""Loads place.js into KWin so G-Helper's windows open where they do on Windows."""
from __future__ import annotations

import logging
import os
from pathlib import Path

log = logging.getLogger("ghelper")
SCRIPT = Path(__file__).parent / "place.js"
NAME = "ghelper-linux-placement"


def _script(topmost: bool) -> Path:
    """place.js with the 'Keep app window always on top' flag filled in."""
    out = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "ghelper-linux-place.js"
    out.write_text(f"const TOPMOST = {'true' if topmost else 'false'};\n" + SCRIPT.read_text())
    return out


def load(topmost: bool = False) -> bool:
    try:
        import dbus
        bus = dbus.SessionBus()
        sc = dbus.Interface(bus.get_object("org.kde.KWin", "/Scripting"), "org.kde.kwin.Scripting")
        if sc.isScriptLoaded(NAME):
            sc.unloadScript(NAME)
        sid = int(sc.get_dbus_method("loadScript", "org.kde.kwin.Scripting")(str(_script(topmost)), NAME, signature="ss"))
        if sid < 0:
            return False
        for path in (f"/Scripting/Script{sid}", f"/{sid}"):
            try:
                dbus.Interface(bus.get_object("org.kde.KWin", path), "org.kde.kwin.Script").run()
                return True
            except dbus.DBusException:
                continue
        sc.start()
        return True
    except Exception as e:  # not KDE / KWin not reachable
        log.info("window placement script not loaded: %s", e)
        return False


def unload():
    try:
        import dbus
        sc = dbus.Interface(dbus.SessionBus().get_object("org.kde.KWin", "/Scripting"), "org.kde.kwin.Scripting")
        sc.unloadScript(NAME)
    except Exception:
        pass
