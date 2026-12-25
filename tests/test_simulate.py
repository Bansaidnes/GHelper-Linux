"""Every window must build for every fixture model (offscreen, offline). Each run is a subprocess
because the fixture root has to be set before the backends are imported."""
import os
import subprocess
import sys
import tempfile

import pytest

from ghelper_linux.simulate import fixtures

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.mark.parametrize("fixture", fixtures())
def test_windows_build(fixture):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONPATH=ROOT)
    with tempfile.TemporaryDirectory() as shots:
        code = ("import sys; from ghelper_linux.simulate import run; "
                f"sys.exit(run({fixture!r}, {shots!r}, ['settings', 'fans', 'extra', 'slash']))")
        r = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120)
        assert r.returncode == 0, r.stderr[-3000:]
        assert len(os.listdir(shots)) == 4, r.stderr[-3000:]
        assert "squashed" not in r.stderr, r.stderr[-3000:]      # the docs pictures must show whole windows


FOLLOW_MODE = r"""
import sys
from ghelper_linux.simulate import setup_env
setup_env("gu605cw")
from PySide6.QtWidgets import QApplication
from ghelper_linux.controller import Controller
from ghelper_linux.ui import windows
app = QApplication(sys.argv)
ctl = Controller()
cur = {"m": "balanced"}
ctl.mode = lambda: cur["m"]
w = windows.create("fans", ctl)
ctl.set_mode_curve("turbo", "cpu", [30, 40, 50, 60, 70, 80, 90, 100, 11, 22, 33, 44, 55, 66, 77, 88])
w.show(); app.processEvents()
assert w.combo_mode.currentData() == "balanced"
cur["m"] = "turbo"
ctl.on_applied()                      # what Controller.set_mode / the apply sequence call
app.processEvents()
assert w.combo_mode.currentData() == "turbo", w.combo_mode.currentData()
assert w.charts["cpu"].curve()[8:] == [11, 22, 33, 44, 55, 66, 77, 88], w.charts["cpu"].curve()
cur["m"] = "silent"                   # changed outside the app (asusctl, Fn+F5): the 1 s watch picks it up
w.check_mode()
assert w.combo_mode.currentData() == "silent", w.combo_mode.currentData()
w.close()
"""


def test_fans_window_follows_mode():
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONPATH=ROOT)
    r = subprocess.run([sys.executable, "-c", FOLLOW_MODE], env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-3000:]


LATE_SECTION = r"""
import sys
from ghelper_linux.simulate import setup_env
setup_env("gu605cw")
from PySide6.QtWidgets import QApplication
from ghelper_linux.controller import Controller
from ghelper_linux.simulate import make
app = QApplication(sys.argv)
w = make("settings", Controller())
screen = next(s for s in w.sections if type(s).__name__ == "ScreenSection")
screen.refresh = screen.hide          # at boot the desktop has not reported its displays yet
w.refresh(); w.show(); app.processEvents()
before = w.height()
screen.refresh = screen.show          # displays known: the panel appears on the next refresh
w.refresh(); app.processEvents()
need = w.layout().minimumSize().height()
assert screen.isVisible()
assert w.height() >= need and w.height() > before, (before, w.height(), need)
# min == max height: a Wayland compositor (the KWin placement script) can't squash it to an older size
assert w.minimumHeight() == w.maximumHeight() == w.height()
grown = w.height()
screen.refresh = screen.hide          # and the window shrinks back when a panel goes away
w.refresh(); app.processEvents()
assert w.height() < grown and w.height() == w.sizeHint().height(), (grown, w.height())
"""


def test_main_window_grows_when_a_section_appears():
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONPATH=ROOT)
    r = subprocess.run([sys.executable, "-c", LATE_SECTION], env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-3000:]


SHOW_FIRST = r"""
import sys, threading, time
from ghelper_linux.simulate import setup_env
setup_env("gu605cw")
from PySide6.QtWidgets import QApplication
from ghelper_linux.controller import Controller
from ghelper_linux.simulate import make
app = QApplication(sys.argv)
w = make("settings", Controller())
screen = next(s for s in w.sections if type(s).__name__ == "ScreenSection")
gate, log = threading.Event(), []
def prefetch():
    log.append("read on worker" if threading.current_thread() is not threading.main_thread() else "read on GUI")
    gate.wait(20)
screen.prefetch, screen.refresh = prefetch, lambda: log.append("refresh")
w.show(); app.processEvents()
assert w.isVisible() and "refresh" not in log, log       # shown while the slow read is still running
w.refresh_soon(); w.refresh_soon()                       # changes meanwhile: one more round, not two
gate.set()
end = time.monotonic() + 20
while log.count("refresh") < 2 and time.monotonic() < end:
    app.processEvents(); time.sleep(0.005)
time.sleep(0.1); app.processEvents()
assert log == ["read on worker", "refresh"] * 2, log
"""


def test_main_window_shows_before_the_slow_panels_are_read():
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONPATH=ROOT)
    r = subprocess.run([sys.executable, "-c", SHOW_FIRST], env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-3000:]
