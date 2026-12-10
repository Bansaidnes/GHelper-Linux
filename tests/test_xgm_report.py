"""The XG Mobile diagnostics report: read-only, built from sysfs and a few commands, all faked here."""
import subprocess

from ghelper_linux import sysfs
from ghelper_linux.backend import updates, xgm_report

ATTR = "sys/class/firmware-attributes/asus-armoury/attributes"


def _machine(root):
    for name, val in (("egpu_enable", "2"), ("egpu_connected", "1"), ("dgpu_disable", "1"), ("gpu_mux_mode", "1")):
        (root / ATTR / name).mkdir(parents=True)
        (root / ATTR / name / "current_value").write_text(val + "\n")
    (root / ATTR / "egpu_enable/possible_values").write_text("0;1;2;3\n")
    (root / ATTR / "pending_reboot").write_text("0\n")
    gpu = root / "sys/bus/pci/devices/0000:05:00.0"
    gpu.mkdir(parents=True)
    for f, v in (("class", "0x030000"), ("vendor", "0x1002"), ("device", "0x73df"), ("subsystem_vendor", "0x1043"),
                 ("subsystem_device", "0x16c2"), ("power_state", "D0"), ("d3cold_allowed", "1")):
        (gpu / f).write_text(v + "\n")
    nic = root / "sys/bus/pci/devices/0000:02:00.0"
    nic.mkdir(parents=True)
    (nic / "class").write_text("0x028000\n")


def test_report_has_the_switches_gpus_and_logs(tmp_path, monkeypatch):
    _machine(tmp_path)
    monkeypatch.setattr(sysfs, "ROOT", str(tmp_path))
    monkeypatch.setattr(xgm_report, "_dock", lambda: ["USB: ASUS XG Mobile(GC32)"])
    monkeypatch.setattr(updates, "tool_version", lambda b: "6.5.0")

    def run(cmd, **_kw):
        if cmd[0] == "journalctl" and "ghelper-linux-xgm@*" in cmd:
            return subprocess.CompletedProcess(cmd, 0, "[ 9.0] helper: egpu_enable -> 2 (no NVIDIA card bound)", "")
        out = {"journalctl": "[ 1.0] k: NVRM: nvAssertOkFailedNoLog: chatter\n[ 2.0] k: amdgpu 0000:05:00.0: ok"}
        return subprocess.CompletedProcess(cmd, 0, out.get(cmd[0], "active"), "")
    monkeypatch.setattr(subprocess, "run", run)
    r = xgm_report.build()
    assert "egpu_enable = 2  [asus-armoury]  (possible: 0;1;2;3)" in r
    assert "egpu_connected = 1" in r and "pending_reboot = 0" in r
    assert "0000:05:00.0  class 0x030000  1002:73df (sub 1043:16c2)" in r
    assert "0000:02:00.0" not in r                     # only GPUs and their audio functions
    assert "USB: ASUS XG Mobile(GC32)" in r and "asusctl 6.5.0" in r
    assert "amdgpu 0000:05:00.0: ok" in r and "nvAssertOkFailedNoLog" not in r
    assert "**Live switch runs (this boot)**" in r and "egpu_enable -> 2 (no NVIDIA card bound)" in r   # every run


def test_asusctl_version_from_info(monkeypatch):
    """asusctl 6.5 dropped --version; `asusctl info` starts with 'asusctl v6.5.0'."""
    monkeypatch.setattr(updates.shutil, "which", lambda b: "/usr/bin/" + b)
    monkeypatch.setattr(updates, "_run", lambda *a: "asusctl v6.5.0\n\nSoftware version: 6.5.0" if a[-1] == "info"
                        else "Unrecognized argument: --version")
    assert updates.tool_version("asusctl") == "6.5.0"


def test_report_shows_kwins_gpus(tmp_path):
    from ghelper_linux.backend import xgm_report
    assert xgm_report._kwin_drm_devices(str(tmp_path)) == "no KWin running"
    for pid, comm, env in (("10", "plasmashell", b"KWIN_DRM_DEVICES=/x\0"), ("20", "kwin_wayland", b"A=1\0")):
        (tmp_path / pid).mkdir()
        (tmp_path / pid / "comm").write_text(comm + "\n")
        (tmp_path / pid / "environ").write_bytes(env)
    assert xgm_report._kwin_drm_devices(str(tmp_path)) == "not set (every GPU)"
    (tmp_path / "20" / "environ").write_bytes(b"A=1\0KWIN_DRM_DEVICES=/dev/dri/card2\0")
    assert xgm_report._kwin_drm_devices(str(tmp_path)) == "/dev/dri/card2"
