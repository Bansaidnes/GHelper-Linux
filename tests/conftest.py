"""Every test: never reach the real cardwired over D-Bus (a test switching GPU modes would switch the machine's)."""
import pytest


@pytest.fixture(autouse=True)
def _no_real_cardwire(monkeypatch):
    from ghelper_linux.backend import gfx
    monkeypatch.setattr(gfx, "_cardwire", lambda method=None: None)


@pytest.fixture(autouse=True)
def _no_real_conflict_check(monkeypatch):
    """The Extra window runs the conflict check on a worker: never the real systemctl / UPower in tests."""
    from ghelper_linux.backend import conflicts
    monkeypatch.setattr(conflicts, "_active", lambda unit: False)
    monkeypatch.setattr(conflicts, "_envycontrol", lambda: False)
    monkeypatch.setattr(conflicts, "upower_threshold", lambda: None)
