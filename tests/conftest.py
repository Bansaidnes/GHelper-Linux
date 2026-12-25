"""Every test: never reach the real cardwired over D-Bus (a test switching GPU modes would switch the machine's)."""
import pytest


@pytest.fixture(autouse=True)
def _no_real_cardwire(monkeypatch):
    from ghelper_linux.backend import gfx
    monkeypatch.setattr(gfx, "_cardwire", lambda method=None: None)


@pytest.fixture(autouse=True)
def _no_running_app(monkeypatch, tmp_path):
    """`main(["--key", ...])` in a test must not reach the tray app running on this machine."""
    from ghelper_linux import ipc
    monkeypatch.setattr(ipc, "path", lambda name: str(tmp_path / name))


@pytest.fixture(autouse=True)
def _no_real_conflict_check(monkeypatch):
    """The Extra window runs the conflict check on a worker: never the real systemctl / UPower in tests."""
    from ghelper_linux.backend import conflicts
    monkeypatch.setattr(conflicts, "_active", lambda unit: False)
    monkeypatch.setattr(conflicts, "_envycontrol", lambda: False)
    monkeypatch.setattr(conflicts, "upower_threshold", lambda: None)


@pytest.fixture(autouse=True)
def _no_real_gpu_commands(monkeypatch):
    """`cardwire set` / pkexec would switch the real machine's GPU or ask for a password: a test that needs them
    stubs subprocess.run itself (its patch replaces this guard)."""
    import subprocess
    real = subprocess.run

    def guard(cmd, *a, **kw):
        first = cmd[0] if isinstance(cmd, (list, tuple)) and cmd else str(cmd).split(" ")[0]
        if first in ("cardwire", "pkexec", "sudo"):
            raise RuntimeError(f"test tried to run {cmd!r} for real")
        return real(cmd, *a, **kw)
    monkeypatch.setattr(subprocess, "run", guard)


def pytest_sessionfinish(session, exitstatus):
    """The sysfs fixtures are shared: a test that writes to one (instead of a fixture_copy) changes what later
    tests and runs see. Fail the run when any of them changed."""
    import os
    import subprocess
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    try:
        out = subprocess.run(["git", "status", "--porcelain", "tests/fixtures"], cwd=root, capture_output=True,
                             text=True, timeout=30).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return
    if out:
        print("\nA test changed the shared fixtures (use fixture_copy):\n" + out[:2000])
        session.exitstatus = 1
