"""Every test: never reach the real cardwired over D-Bus (a test switching GPU modes would switch the machine's)."""
import pytest


@pytest.fixture(autouse=True)
def _no_real_cardwire(monkeypatch):
    from ghelper_linux.backend import gfx
    monkeypatch.setattr(gfx, "_cardwire", lambda method=None: None)
