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


def _pci(root, path, cls, node=None):
    d = root / "sys/devices/pci0000:00" / path
    d.mkdir(parents=True)
    (d / "class").write_text(cls + "\n")
    if node:
        (d / "firmware_node").mkdir()
        (d / "firmware_node/path").write_text(node + "\n")
    link = root / "sys/bus/pci/devices" / d.name
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(d)


def _pegp_bound(root):
    _pci(root, "0000:00:01.1", "0x060400", r"\_SB_.PCI0.GPP0")
    _pci(root, "0000:00:01.1/0000:01:00.0", "0x060400", r"\_SB_.PCI0.GPP0.PEGP")
    _pci(root, "0000:00:01.1/0000:01:00.0/0000:02:00.0", "0x060400")
    _pci(root, "0000:00:01.1/0000:01:00.0/0000:02:00.0/0000:03:00.0", "0x038000")


def _acpi(root, *paths):
    for i, path in enumerate(paths):
        d = root / f"sys/bus/acpi/devices/DEV{i}"
        d.mkdir(parents=True)
        (d / "path").write_text(path + "\n")


def test_off_needs_restart_when_the_dock_is_bound_to_pegp(tmp_path, monkeypatch):
    monkeypatch.setattr(xgm_live.sysfs, "ROOT", str(tmp_path))
    monkeypatch.setattr(xgm_live, "PARTIAL", str(tmp_path / "xgm-partial"))
    _acpi(tmp_path, r"\_SB_.PCI0.GPP0.PEGP", r"\_SB_.PCI0.GPP0.SWUS")
    _pegp_bound(tmp_path)
    assert xgm_live.off_needs_restart() == "eject"


def test_pegp_without_a_swus_node_needs_no_restart(tmp_path, monkeypatch):
    monkeypatch.setattr(xgm_live.sysfs, "ROOT", str(tmp_path))
    monkeypatch.setattr(xgm_live, "PARTIAL", str(tmp_path / "xgm-partial"))
    _acpi(tmp_path, r"\_SB_.PCI0.GPP0.PEGP")
    _pegp_bound(tmp_path)
    assert xgm_live.off_needs_restart() is None


def test_off_needs_no_restart_for_a_dock_on_since_boot(tmp_path, monkeypatch):
    monkeypatch.setattr(xgm_live.sysfs, "ROOT", str(tmp_path))
    monkeypatch.setattr(xgm_live, "PARTIAL", str(tmp_path / "xgm-partial"))
    _pci(tmp_path, "0000:00:01.1", "0x060400", r"\_SB_.PCI0.GPP0")
    _pci(tmp_path, "0000:00:01.1/0000:01:00.0", "0x060400", r"\_SB_.PCI0.GPP0.SWUS")
    _pci(tmp_path, "0000:00:01.1/0000:01:00.0/0000:02:00.0", "0x060400", r"\_SB_.PCI0.GPP0.SWUS.SWDS")
    _pci(tmp_path, "0000:00:01.1/0000:01:00.0/0000:02:00.0/0000:03:00.0", "0x038000",
         r"\_SB_.PCI0.GPP0.SWUS.SWDS.VGA_")
    assert xgm_live.off_needs_restart() is None


def _gv301ra(root, vendor="0x1002", dgpu=True):
    _acpi(root, r"\_SB_.PCI0.GPP0.PEGP", r"\_SB_.PCI0.GPP0.SWUS")
    _pegp_bound(root)
    (root / "sys/bus/pci/devices/0000:03:00.0/vendor").write_text(vendor + "\n")
    dmi = root / "sys/class/dmi/id"
    dmi.mkdir(parents=True)
    (dmi / "board_name").write_text("GV301RA\n")
    if dgpu:
        a = root / "sys/class/firmware-attributes/asus-armoury/attributes/dgpu_disable"
        a.mkdir(parents=True)
        (a / "current_value").write_text("0\n")


def test_gv301ra_bound_to_pegp_is_switched_off_by_the_helper(tmp_path, monkeypatch):
    """The helper points the firmware's eject request at PEGP first: no restart message, the switch runs."""
    monkeypatch.setattr(xgm_live.sysfs, "ROOT", str(tmp_path))
    monkeypatch.setattr(xgm_live, "PARTIAL", str(tmp_path / "xgm-partial"))
    _gv301ra(tmp_path)
    assert xgm_live.eject_unanswerable()
    assert xgm_live.off_needs_restart() is None


def test_gv301ra_without_dgpu_disable_still_needs_a_restart(tmp_path, monkeypatch):
    monkeypatch.setattr(xgm_live.sysfs, "ROOT", str(tmp_path))
    monkeypatch.setattr(xgm_live, "PARTIAL", str(tmp_path / "xgm-partial"))
    _gv301ra(tmp_path, dgpu=False)
    assert xgm_live.off_needs_restart() == "eject"


def test_pegp_prep_not_offered_with_an_nvidia_gpu(tmp_path, monkeypatch):
    monkeypatch.setattr(xgm_live.sysfs, "ROOT", str(tmp_path))
    monkeypatch.setattr(xgm_live, "PARTIAL", str(tmp_path / "xgm-partial"))
    _gv301ra(tmp_path, vendor="0x10de")
    assert xgm_live.off_needs_restart() == "eject"


def test_partial_switch_on_still_needs_a_restart_on_gv301ra(tmp_path, monkeypatch):
    monkeypatch.setattr(xgm_live.sysfs, "ROOT", str(tmp_path))
    monkeypatch.setattr(xgm_live, "PARTIAL", str(tmp_path / "xgm-partial"))
    _gv301ra(tmp_path)
    (tmp_path / "xgm-partial").write_text("1\n")
    assert xgm_live.off_needs_restart() == "partial"
