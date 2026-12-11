"""Render the UI as another laptop model would see it, from a fake sysfs tree (tests/fixtures/sysfs/<name>).

    ghelper-linux --simulate amd_ga403            # open the main window for a GA403
    ghelper-linux --simulate ally_rc71l --shots DIR   # save PNGs of every window and exit

The simulation is fully offline: no asusd/cardwired, the generic desktop backend, a throwaway
config directory, and every write fails safely (the root helper is never called under a fake root).
"""
from __future__ import annotations

import os
import sys
import tempfile

FIXTURES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tests", "fixtures", "sysfs")


def fixtures() -> list[str]:
    try:
        return sorted(d for d in os.listdir(FIXTURES) if os.path.isdir(os.path.join(FIXTURES, d)))
    except OSError:
        return []


def setup_env(name: str):
    """Must run before any ghelper_linux backend module is imported."""
    root = name if os.path.isdir(name) else os.path.join(FIXTURES, name)
    if not os.path.isdir(root):
        raise SystemExit(f"unknown fixture {name!r}; available: {', '.join(fixtures())}")
    os.environ["GHELPER_SYSFS_ROOT"] = root
    os.environ["GHELPER_OFFLINE"] = "1"
    os.environ.setdefault("GHELPER_DESKTOP", "generic")
    os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp(prefix="ghelper-sim-")
    canned = os.path.join(os.path.dirname(FIXTURES), "updates", "GetPDBIOS.json")   # the Updates window, offline
    if os.path.exists(canned):
        os.environ.setdefault("GHELPER_UPDATES_JSON", canned)


def make(name, ctl):
    from .autostart import Autostart
    if name == "settings":
        from .ui.settings import SettingsWindow
        return SettingsWindow(ctl, autostart=Autostart())
    from .ui import windows
    return windows.create(name, ctl)


def run(fixture: str, shots: str | None = None, windows=None) -> int:
    """Open (or screenshot) windows for a fixture. Returns the number of windows that failed to build."""
    setup_env(fixture)
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from .controller import Controller
    from .ui import theme
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyleSheet(theme.QSS)
    ctl = Controller()
    from .ui import windows as registry
    failed, built = 0, {}
    for n in windows or (["settings", *registry.names()] if shots else ["settings"]):
        try:
            w = make(n, ctl)
            w.setWindowTitle(f"[{fixture}] {w.windowTitle()}")
            w.show()
            built[n] = w
        except Exception:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            failed += 1
    if not shots:
        app.exec()
        return failed
    os.makedirs(shots, exist_ok=True)

    def snap():
        for n, w in built.items():
            fit = getattr(w, "fit", None)
            if callable(fit):
                fit()               # the main window re-fits its height on a 2 s timer; panels may have appeared
            if n != "fans":
                w.adjustSize()
                w.resize(w.width(), max(w.height(), w.sizeHint().height()))  # offscreen's 800x800 screen caps it
            app.processEvents()
            if w.height() < w.minimumSizeHint().height():
                print(f"{n}: squashed, {w.height()} px tall for {w.minimumSizeHint().height()} px of content",
                      file=sys.stderr)
            w.grab().save(os.path.join(shots, f"{os.path.basename(fixture)}-{n}.png"))
        app.quit()
    QTimer.singleShot(1500, snap)
    app.exec()
    return failed
