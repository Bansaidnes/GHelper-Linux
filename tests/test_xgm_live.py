"""XG Mobile switch from the app: availability, the helper call and its messages."""
import subprocess

import pytest

from ghelper_linux.backend import xgm_live


def setup(tmp_path, monkeypatch, unit=True, helper=True):
    h, u = tmp_path / "helper", tmp_path / "unit"
    if helper:
        h.write_text("")
    if unit:
        u.write_text("")
    monkeypatch.setattr(xgm_live.sysfs, "HELPER", str(h))
    monkeypatch.setattr(xgm_live, "UNITS", (str(u),))
    monkeypatch.setattr(xgm_live, "PROGRESS", str(tmp_path / "xgm-progress"))
    monkeypatch.setattr(xgm_live.shutil, "which", lambda _n: "/usr/bin/pkexec")
    return str(h)


def fake_run(monkeypatch, rc, out="", err="", calls=None):
    def run(cmd, **_kw):
        if calls is not None:
            calls.append(cmd)
        return subprocess.CompletedProcess(cmd, rc, out, err)
    monkeypatch.setattr(subprocess, "run", run)


def test_available(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch)
    assert xgm_live.available()


def test_not_available_without_unit_or_helper(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch, unit=False)
    assert not xgm_live.available()
    other = tmp_path / "x"
    other.mkdir()
    setup(other, monkeypatch, helper=False)
    assert not xgm_live.available()


def test_switch_on_ok(tmp_path, monkeypatch):
    h = setup(tmp_path, monkeypatch)
    calls = []
    fake_run(monkeypatch, 0, "XG Mobile on without a reboot (0000:01:00.0)\n", calls=calls)
    assert xgm_live.switch(True) == (True, "XG Mobile on without a reboot (0000:01:00.0)")
    assert calls == [["pkexec", h, "xgm", "on"]]


def test_switch_6850m_and_off(tmp_path, monkeypatch):
    h = setup(tmp_path, monkeypatch)
    calls = []
    fake_run(monkeypatch, 0, "ok", calls=calls)
    xgm_live.switch(True, 2)
    xgm_live.switch(False, 0)
    assert [c[-1] for c in calls] == ["on2", "off"] and calls[0][1] == h


def test_switch_aborted_by_holder(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch)
    fake_run(monkeypatch, 4, "Aborted, the NVIDIA card is still in use by: steam (123)\n")
    ok, msg = xgm_live.switch(False)
    assert not ok and msg == "Aborted, the NVIDIA card is still in use by: steam (123)"


def test_switch_lock_taken(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch)
    fake_run(monkeypatch, 1, err="Another GPU switch is already running, or the switch did not start\n")
    ok, msg = xgm_live.switch(True)
    assert not ok and msg.startswith("Another GPU switch is already running")


def test_progress_last_line(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch)
    (tmp_path / "xgm-progress").write_text("12:00:00 XG Mobile on: stopping services\n12:00:05 egpu_enable -> 1\n")
    assert xgm_live.progress() == "12:00:05 egpu_enable -> 1"


def test_sensors_skip_nvml_while_switching(monkeypatch):
    from ghelper_linux.backend import pci, sensors

    monkeypatch.setattr(xgm_live, "busy", True)
    opened = []
    monkeypatch.setattr("ghelper_linux.backend.nvml.Nvml", lambda **_k: opened.append(1))
    assert sensors._nvidia(pci.GPU.__new__(pci.GPU)) == sensors.GpuReading()
    assert not opened


def test_snapshot_xg_state_is_not_read_while_switching(monkeypatch):
    from ghelper_linux.backend import screenpad, sensors

    reads = []
    monkeypatch.setattr(screenpad.XG_MOBILE, "available", lambda: True)
    monkeypatch.setattr(screenpad, "xg_active", lambda: reads.append(1) or True)
    s = sensors.Sensors()
    assert s.xg_mobile() is True and len(reads) == 1
    monkeypatch.setattr(xgm_live, "busy", True)
    assert s.xg_mobile() is True and len(reads) == 1      # last known state, no firmware read


def test_compositor_holder_points_to_the_kde_setup(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch)
    fake_run(monkeypatch, 4, "Aborted, the NVIDIA card is still in use by: kwin_wayland (1600)\n")
    ok, msg = xgm_live.switch(True)
    assert not ok and "ghelper-linux --xgm-kde" in msg


def test_timeout_waits_for_the_unit_and_reads_its_result(tmp_path, monkeypatch):
    """pkexec timed out (a slow password entry): the unit's own result counts, no second switch is offered."""
    setup(tmp_path, monkeypatch)
    res = tmp_path / "xgm-result"
    monkeypatch.setattr(xgm_live, "RESULT", str(res))
    monkeypatch.setattr(xgm_live.time, "sleep", lambda s: None)
    state = {"active": 2}

    def run(cmd, **kw):
        if cmd[0] == "pkexec":
            raise subprocess.TimeoutExpired(cmd, kw.get("timeout"))
        state["active"] -= 1
        if state["active"] == 0:
            res.write_text("0 XG Mobile on without a reboot (0000:01:00.0)\n")
        return subprocess.CompletedProcess(cmd, 0 if state["active"] > 0 else 3)
    monkeypatch.setattr(subprocess, "run", run)
    assert xgm_live.switch(True) == (True, "XG Mobile on without a reboot (0000:01:00.0)")
    assert xgm_live.last_code == 0 and not xgm_live.busy


@pytest.mark.parametrize("exc", ["timeout", "perm"])
def test_timeout_without_a_result_is_unknown(tmp_path, monkeypatch, exc):
    setup(tmp_path, monkeypatch)
    monkeypatch.setattr(xgm_live, "RESULT", str(tmp_path / "none"))
    monkeypatch.setattr(xgm_live.time, "sleep", lambda s: None)

    def run(cmd, **kw):
        if cmd[0] == "pkexec":       # "perm": subprocess.run's kill() of the root-owned child after the timeout
            raise subprocess.TimeoutExpired(cmd, 1) if exc == "timeout" else PermissionError(1, "not permitted")
        return subprocess.CompletedProcess(cmd, 3)
    monkeypatch.setattr(subprocess, "run", run)
    ok, msg = xgm_live.switch(False)
    assert not ok and xgm_live.last_code == xgm_live.UNKNOWN and "didn't report back" in msg
