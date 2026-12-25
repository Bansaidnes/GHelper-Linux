"""The quick client behind the desktop shortcuts: standard library only, and understood by the app's QLocalServer."""
import os
import subprocess
import sys

import pytest

from ghelper_linux import hotkeys, ipc

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER = r"""
import sys
from PySide6.QtCore import QCoreApplication, QTimer
from PySide6.QtNetwork import QLocalServer
app = QCoreApplication(sys.argv)
s = QLocalServer()
def got():
    c = s.nextPendingConnection(); c.waitForReadyRead(300)
    print(bytes(c.readAll()).decode(), flush=True); app.quit()
s.newConnection.connect(got)
assert s.listen(sys.argv[1]), s.errorString()
print("ready", flush=True)
QTimer.singleShot(15000, app.quit)
app.exec()
"""


@pytest.mark.parametrize("sock", [ipc.own(), ipc.NAME])         # NAME: an app from before 0.6.1 still running
@pytest.mark.parametrize("cmd", [["-I", "-S", os.path.join(ROOT, "ghelper_linux", "ipc.py")], ["-m", "ghelper_linux"]])
def test_shortcut_reaches_the_app(tmp_path, cmd, sock):
    env = dict(os.environ, TMPDIR=str(tmp_path), PYTHONPATH=ROOT)
    srv = subprocess.Popen([sys.executable, "-c", SERVER, sock], env=env, stdout=subprocess.PIPE, text=True)
    try:
        assert srv.stdout.readline() == "ready\n"
        r = subprocess.run([sys.executable, "-X", "importtime", *cmd, "--key", "m4"], env=env, capture_output=True,
                           text=True, timeout=20)
        assert r.returncode == 0, r.stderr[-2000:]
        assert "PySide6" not in r.stderr and "argparse" not in r.stderr          # nothing heavy was imported
        assert srv.stdout.readline() == "key:m4\n"
    finally:
        srv.kill()
        srv.wait()


def test_client_says_when_the_app_is_not_running(tmp_path):
    env = dict(os.environ, TMPDIR=str(tmp_path))
    r = subprocess.run([sys.executable, "-I", "-S", os.path.join(ROOT, "ghelper_linux", "ipc.py"), "--key", "m4"], env=env)
    assert r.returncode == 3


def test_only_plain_shortcut_commands_skip_the_parser():
    assert ipc.message([]) == ipc.message(["--show"]) == "show"
    assert ipc.message(["--key", "m4"]) == "key:m4"
    for argv in (["--key", "nope"], ["--key"], ["--tray"], ["--mode", "next"], ["--show", "-v"]):
        assert ipc.message(argv) is None
    assert set(ipc.KEYS) == set(hotkeys.DEFAULTS)
