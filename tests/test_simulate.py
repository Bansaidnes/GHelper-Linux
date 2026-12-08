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
