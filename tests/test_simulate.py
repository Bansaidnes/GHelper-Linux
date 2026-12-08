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
