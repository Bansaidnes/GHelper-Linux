"""The root helper's XG Mobile live switch (ported from Asus GPU Tray's switch_live.rs and its tests), against a fake
ROG Flow X16 GV601RE: the dGPU (GPU + audio) behind root port 0000:00:01.1, setpci and services faked."""
import importlib.util
import os
from importlib.machinery import SourceFileLoader
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PORT = "0000:00:01.1"
ATTR = "sys/class/firmware-attributes/asus-armoury/attributes"


@pytest.fixture
def helper(monkeypatch):
    loader = SourceFileLoader("ghelper_helper_xgm", str(ROOT / "helper" / "ghelper-linux-helper"))
    spec = importlib.util.spec_from_loader("ghelper_helper_xgm", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def attr(root: Path, name: str, value: str):
    d = root / ATTR / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "current_value").write_text(value + "\n")


def read_attr(root: Path, name: str) -> str:
    return (root / ATTR / name / "current_value").read_text().strip()


class Machine:
    """setpci, systemctl, journalctl and cardwire: answers by longest matching command prefix; None = failed."""

    def __init__(self):
        self.answers = {
            "setpci --version": "setpci version 3.15.0",
            f"setpci -s {PORT} CAP_EXP+0x10.w=": "",
            f"setpci -s {PORT} CAP_EXP+0x10.w": "0040",
            f"setpci -s {PORT} CAP_EXP+0x12.w": "7103",
            f"setpci -s {PORT} ECAP_AER+0x08.l=": "",
            f"setpci -s {PORT} ECAP_AER+0x04.l=": "",
            f"setpci -s {PORT} ECAP_AER+0x08.l": "00400000",
            "systemctl -q is-active cardwired": "",
            "systemctl -q is-active nvidia-powerd": "",
            "systemctl stop": "",
            "systemctl start": "",
            "cardwire": "",
        }
        self.calls = []
        self.interrupt_on = None

    def run(self, args, timeout=60):
        cmd = " ".join(args)
        self.calls.append(cmd)
        best = max((k for k in self.answers if cmd.startswith(k)), key=len, default=None)
        return None if best is None else self.answers[best]


@pytest.fixture
def x16(tmp_path, monkeypatch, helper):
    root = tmp_path
    monkeypatch.setenv("GHELPER_HELPER_TEST", "1")
    monkeypatch.setenv("GHELPER_SYSFS_ROOT", str(root))
    attr(root, "egpu_enable", "0")
    attr(root, "egpu_connected", "1")
    attr(root, "dgpu_disable", "0")
    attr(root, "gpu_mux_mode", "1")
    pci = root / "sys/bus/pci/devices"
    pci.mkdir(parents=True)
    (root / "sys/bus/pci/rescan").write_text("")
    (root / "sys/bus/pci/drivers_probe").write_text("")
    port = root / "sys/devices/pci0000:00" / PORT
    port.mkdir(parents=True)
    (port / "reset_subordinate").write_text("")
    (pci / PORT).symlink_to(port)
    nvidia, hda = root / "drivers/nvidia", root / "drivers/snd_hda_intel"
    nvidia.mkdir(parents=True)
    hda.mkdir(parents=True)
    for func, drv in (("0000:01:00.0", nvidia), ("0000:01:00.1", hda)):
        d = port / func
        d.mkdir()
        (d / "vendor").write_text("0x10de\n")
        (d / "remove").write_text("")
        (d / "d3cold_allowed").write_text("1\n")
        (d / "driver").symlink_to(drv)
        (pci / func).symlink_to(d)
    (pci / "0000:01:00.0/drm/card1").mkdir(parents=True)
    (root / "dev/dri").mkdir(parents=True)
    (root / "dev/dri/card1").write_text("")
    os.chmod(root / "dev/dri/card1", 0o666)
    (root / "proc").mkdir()
    (root / "run").mkdir()
    m = Machine()
    monkeypatch.setattr(helper, "xgm_run", m.run)

    def sleep(_s):
        if m.interrupt_on and any(m.interrupt_on in step for step in progress(root)):
            helper._interrupted = True
    monkeypatch.setattr(helper, "xgm_sleep", sleep)
    return root, m


def progress(root: Path) -> list[str]:
    p = root / "run/ghelper-linux/xgm-progress"
    if not p.exists():
        return []
    return [line.split(" ", 1)[1] for line in p.read_text().splitlines()]


def result(root: Path) -> str:
    return (root / "run/ghelper-linux/xgm-result").read_text().strip()


def test_switches_on_like_asus_gpu_tray(helper, x16):
    root, m = x16
    assert helper.XgmSwitch().run("on") == 0
    assert read_attr(root, "egpu_enable") == "1"
    assert result(root) == "0 XG Mobile on without a reboot (0000:01:00.0)"
    assert (root / "var/lib/ghelper-linux/xgm-root-port").read_text().strip() == PORT
    assert progress(root) == [
        "XG Mobile on: stopping services",
        "Nobody holds the card; unbinding drivers",
        "unbind 0000:01:00.0 from nvidia",
        "unbind 0000:01:00.1 from snd_hda_intel",
        "secondary bus reset below 0000:00:01.1",
        "remove 0000:01:00.0",
        "remove 0000:01:00.1",
        "link down/up cycle on 0000:00:01.1 (Surprise Down mask not supported)",
        "egpu_enable -> 1",
        "enable link on 0000:00:01.1",
        "Rescanning PCI",
        "XG Mobile on without a reboot (0000:01:00.0)",
    ]
    setpci = [c.removeprefix(f"setpci -s {PORT} ") for c in m.calls if c.startswith(f"setpci -s {PORT} ")]
    assert setpci == [                                  # the same register sequence as Asus GPU Tray
        "CAP_EXP+0x10.w",
        "ECAP_AER+0x08.l",
        "ECAP_AER+0x08.l=00000020:00000020",
        "ECAP_AER+0x08.l",
        "CAP_EXP+0x10.w=0010:0010",
        "CAP_EXP+0x10.w=0000:0010",
        "CAP_EXP+0x12.w",
        "ECAP_AER+0x04.l=ffffffff",
        "ECAP_AER+0x08.l=00400000",
    ]
    svc = [c for c in m.calls if c.startswith(("systemctl stop", "systemctl start"))]
    assert svc == ["systemctl stop cardwired.service", "systemctl stop nvidia-powerd.service",
                   "systemctl start cardwired.service", "systemctl start nvidia-powerd.service"]
    assert m.calls[-1] == "cardwire debug refresh-gpu"
    assert (root / "sys/bus/pci/devices/0000:00:01.1/reset_subordinate").read_text() == "1"
    assert (root / "sys/bus/pci/rescan").read_text() == "1"
    assert os.stat(root / "dev/dri/card1").st_mode & 0o7777 == 0o666, "node restored"
    assert (root / "sys/bus/pci/devices/0000:01:00.0/d3cold_allowed").read_text() == "0"


def test_switches_off(helper, x16):
    root, _m = x16
    attr(root, "egpu_enable", "1")
    assert helper.XgmSwitch().run("off") == 0
    assert read_attr(root, "egpu_enable") == "0"
    assert read_attr(root, "dgpu_disable") == "0"
    assert "egpu_enable -> 0" in progress(root)


def test_6850m_value(helper, x16):
    root, _m = x16
    assert helper.XgmSwitch().run("on2") == 0
    assert read_attr(root, "egpu_enable") == "2"


def test_holder_aborts_before_anything_is_unplugged(helper, x16):
    root, m = x16
    fd = root / "proc/4242/fd"
    fd.mkdir(parents=True)
    (root / "proc/4242/comm").write_text("kwin_wayland\n")
    (fd / "7").symlink_to("/dev/dri/card1")
    assert helper.XgmSwitch().run("on") == 4
    assert result(root) == "4 Aborted, the NVIDIA card is still in use by: kwin_wayland (4242)"
    assert read_attr(root, "egpu_enable") == "0"
    assert not any("unbind" in s or "egpu_enable ->" in s for s in progress(root))
    assert "systemctl start cardwired.service" in m.calls
    assert os.stat(root / "dev/dri/card1").st_mode & 0o7777 == 0o666


def test_failed_unbind_reattaches_without_touching_the_link(helper, x16):
    root, _m = x16
    (root / "drivers/nvidia/unbind").mkdir()              # writing a directory fails
    assert helper.XgmSwitch().run("on") == 5
    assert result(root) == "5 Unbind of 0000:01:00.0 failed"
    assert "Rescanning PCI" in progress(root)
    assert not any(s.startswith("enable link") for s in progress(root))
    assert read_attr(root, "egpu_enable") == "0"


def test_interrupted_before_the_firmware_call_puts_everything_back(helper, x16):
    root, m = x16
    m.interrupt_on = "link down/up cycle"
    assert helper.XgmSwitch().run("on") == 7
    assert read_attr(root, "egpu_enable") == "0", "firmware not touched"
    assert progress(root)[-3:] == ["enable link on 0000:00:01.1", "Rescanning PCI", helper.XGM_INTERRUPTED]
    assert "systemctl start cardwired.service" in m.calls


def test_failed_bus_reset_stops_before_the_firmware(helper, x16):
    root, _m = x16
    rs = root / "sys/devices/pci0000:00" / PORT / "reset_subordinate"
    rs.unlink()
    rs.mkdir()                                              # exists, but can't be written
    assert helper.XgmSwitch().run("on") == 8
    assert read_attr(root, "egpu_enable") == "0"


@pytest.mark.parametrize("mode,prep,code,msg", [
    ("bogus", lambda r, m: None, 2, "Unknown mode: 'bogus'"),
    ("on", lambda r, m: attr(r, "egpu_connected", "0"), 3, "XG Mobile is not connected and locked"),
    ("off", lambda r, m: None, 0, "XG Mobile already off"),
    ("on", lambda r, m: attr(r, "gpu_mux_mode", "0"), 1,
     "MUX mode is active (the dGPU drives the panel) - switch with a reboot"),
    ("on", lambda r, m: m.answers.pop("setpci --version"), 1,
     "setpci (pciutils) is required for switching without a reboot"),
    ("off", lambda r, m: (attr(r, "egpu_enable", "1"), attr(r, "egpu_connected", "0")), 1,
     "The XG Mobile was unlocked while in use - its GPU is being removed; reboot instead"),
    ("on", lambda r, m: m.answers.__setitem__("journalctl", "NVRM: GPU 0000:01:00.0 has fallen off the bus"), 1,
     "The NVIDIA driver lost a GPU in this boot - only a reboot gets out of this"),
])
def test_refusals_change_nothing(helper, x16, mode, prep, code, msg):
    root, m = x16
    prep(root, m)
    before = read_attr(root, "egpu_enable")
    assert helper.XgmSwitch().run(mode) == code
    assert result(root) == f"{code} {msg}"
    assert read_attr(root, "egpu_enable") == before
    assert not any("unbind" in c for c in progress(root))


def test_lock_held_by_asus_gpu_tray_refuses_and_keeps_its_progress(helper, x16):
    import fcntl
    root, _m = x16
    (root / "run/ghelper-linux").mkdir()
    (root / "run/ghelper-linux/xgm-progress").write_text("12:00:00 earlier step\n")
    fd = os.open(root / "run/asus-gpu-tray.lock", os.O_WRONLY | os.O_CREAT)
    fcntl.flock(fd, fcntl.LOCK_EX)
    try:
        assert helper.XgmSwitch().run("on") == 1
    finally:
        os.close(fd)
    assert progress(root) == ["earlier step"]
    assert read_attr(root, "egpu_enable") == "0"


def test_already_off_brings_back_a_missing_dgpu(helper, x16):
    """Unlocked with nothing holding the GPU: the firmware switched back by itself but left the link down."""
    root, _m = x16
    pci = root / "sys/bus/pci/devices"
    for f in ("0000:01:00.0", "0000:01:00.1"):
        (pci / f).unlink()
    (root / "var/lib/ghelper-linux").mkdir(parents=True)
    (root / "var/lib/ghelper-linux/xgm-root-port").write_text(PORT + "\n")
    port = root / "sys/devices/pci0000:00" / PORT

    def rescan_brings_it_back(path, value):          # the rescan finds the card again
        if path == "/sys/bus/pci/rescan":
            (pci / "0000:01:00.0").symlink_to(port / "0000:01:00.0")
        return True
    helper._write_sys = rescan_brings_it_back
    assert helper.XgmSwitch().run("off") == 0
    assert result(root) == "0 Built-in dGPU is back (0000:01:00.0)"


def test_egpu_power_only_in_xg_mode(helper, x16):
    root, _m = x16
    knob = root / "sys/bus/pci/devices/0000:01:00.0/d3cold_allowed"
    assert helper.egpu_power() == []
    assert knob.read_text().strip() == "1"
    attr(root, "egpu_enable", "1")
    assert helper.egpu_power() == ["XG Mobile: D3cold disabled for 0000:01:00.0",
                                   "XG Mobile: D3cold disabled for 0000:01:00.1"]
    assert helper.egpu_power() == []


# ---------------------------------------------------------------- GPU Eco without cardwire
def eco_ready(root):
    pci = root / "sys/bus/pci/devices"
    (pci / "0000:01:00.0/class").write_text("0x030000\n")
    (pci / "0000:01:00.0/boot_vga").write_text("0\n")
    (pci / "0000:01:00.1/class").write_text("0x040300\n")


def test_eco_stops_services_unplugs_and_sets_dgpu_disable(helper, x16):
    root, m = x16
    eco_ready(root)
    sw = helper.DgpuSwitch()
    assert sw.run("off") == 0 and sw.last_msg == "dGPU off (Eco)"
    assert read_attr(root, "dgpu_disable") == "1"
    assert progress(root) == [
        "Eco: stopping services",
        "Nobody holds the dGPU; unbinding drivers",
        "unbind 0000:01:00.0 from nvidia",
        "unbind 0000:01:00.1 from snd_hda_intel",
        "remove 0000:01:00.0",
        "remove 0000:01:00.1",
        "dgpu_disable -> 1",
        "dGPU off (Eco)",
    ]
    assert (root / "sys/bus/pci/rescan").read_text() == "", "the dGPU stays off the bus"
    assert not any(c.startswith("setpci -s") for c in m.calls), "no bus reset or link cycle for Eco"
    assert "systemctl start nvidia-powerd.service" in m.calls


def test_eco_refuses_while_a_service_or_app_holds_the_card(helper, x16):
    root, m = x16
    eco_ready(root)
    fd = root / "proc/777/fd"
    fd.mkdir(parents=True)
    (root / "proc/777/comm").write_text("cardwired\n")      # e.g. a holder that is not one of the known services
    (fd / "3").symlink_to("/dev/dri/card1")
    sw = helper.DgpuSwitch()
    assert sw.run("off") == 4 and sw.last_msg == "Aborted, the dGPU is still in use by: cardwired (777)"
    assert read_attr(root, "dgpu_disable") == "0"
    assert not any("remove" in s or "unbind" in s for s in progress(root))
    assert os.stat(root / "dev/dri/card1").st_mode & 0o7777 == 0o666


def test_eco_refused_while_the_xg_mobile_is_on(helper, x16):
    root, _m = x16
    eco_ready(root)
    attr(root, "egpu_enable", "1")
    sw = helper.DgpuSwitch()
    assert sw.run("off") == 1 and sw.last_msg == "The XG Mobile is on - switch it off first"
    assert read_attr(root, "dgpu_disable") == "0"


def test_eco_back_on_rescans(helper, x16):
    root, _m = x16
    eco_ready(root)
    attr(root, "dgpu_disable", "1")
    sw = helper.DgpuSwitch()
    assert sw.run("on") == 0 and sw.last_msg == "dGPU on"
    assert read_attr(root, "dgpu_disable") == "0"
    assert (root / "sys/bus/pci/rescan").read_text() == "1"
    again = helper.DgpuSwitch()                           # a new helper process each time
    assert again.run("on") == 0 and again.last_msg == "dGPU already on"


def _amd_dock(root: Path):
    """The 6850M XT dock: its GPU is AMD, so no NVIDIA function is on the bus."""
    import shutil
    for func in ("0000:01:00.0", "0000:01:00.1"):
        (root / "sys/bus/pci/devices" / func).unlink()
    shutil.rmtree(root / "sys/devices/pci0000:00" / PORT / "0000:01:00.0")


def _bus(monkeypatch, helper, *states):
    """display_gpus() answers: the first state before the write, then one per check (the last one repeats)."""
    seq = list(states)
    monkeypatch.setattr(helper, "display_gpus", lambda: set(seq.pop(0) if len(seq) > 1 else seq[0]))


def test_amd_dock_switches_off_with_the_plain_firmware_write(helper, x16, monkeypatch):
    root, m = x16
    attr(root, "egpu_enable", "2")
    _amd_dock(root)
    _bus(monkeypatch, helper, {"0000:00:02.0", "0000:05:00.0"}, {"0000:00:02.0", "0000:05:00.0"}, {"0000:00:02.0"})
    assert helper.XgmSwitch().run("off") == 0
    assert read_attr(root, "egpu_enable") == "0"
    assert result(root) == "0 XG Mobile off without a reboot (0000:05:00.0)"
    assert not any(c.startswith("setpci -s") for c in m.calls)


def test_amd_dock_on_is_checked_on_the_bus(helper, x16, monkeypatch):
    root, _m = x16
    _amd_dock(root)
    _bus(monkeypatch, helper, {"0000:00:02.0"}, {"0000:00:02.0", "0000:05:00.0"})
    assert helper.XgmSwitch().run("on2") == 0
    assert read_attr(root, "egpu_enable") == "2"
    assert result(root) == "0 XG Mobile on without a reboot (0000:05:00.0)"


def test_switch_that_does_not_happen_is_reported_not_claimed(helper, x16, monkeypatch):
    root, _m = x16
    _amd_dock(root)
    _bus(monkeypatch, helper, {"0000:00:02.0"})
    assert helper.XgmSwitch().run("on2") == 8
    assert "no GPU appeared - reboot to finish it" in result(root)


def test_firmware_waiting_for_a_reboot_says_so(helper, x16, monkeypatch):
    root, _m = x16
    _amd_dock(root)
    (root / ATTR / "pending_reboot").write_text("1\n")
    _bus(monkeypatch, helper, {"0000:00:02.0"})
    assert helper.XgmSwitch().run("on2") == 8
    assert "finishes it only after a reboot" in result(root)


def test_display_gpus_reads_the_pci_class(helper, x16):
    root, _m = x16
    (root / "sys/bus/pci/devices/0000:01:00.0/class").write_text("0x030000\n")
    (root / "sys/bus/pci/devices/0000:01:00.1/class").write_text("0x040300\n")
    assert helper.display_gpus() == {"0000:01:00.0"}


def test_use_cardwire_disables_supergfxd_and_powers_the_dgpu_back_on(helper, x16):
    root, m = x16
    m.answers.update({"systemctl cat": "", "systemctl disable": "", "systemctl enable": ""})
    attr(root, "dgpu_disable", "1")
    assert helper.use_cardwire() == ["supergfxd stopped and disabled", "dGPU powered back on", "cardwired enabled"]
    assert read_attr(root, "dgpu_disable") == "0"
    assert (root / "sys/bus/pci/rescan").read_text() == "1"
    assert m.calls.index("systemctl disable --now supergfxd.service") < \
        m.calls.index("systemctl enable --now cardwired.service")


def test_use_cardwire_without_supergfxd_only_starts_cardwired(helper, x16):
    root, m = x16
    m.answers.update({"systemctl cat cardwired.service": "", "systemctl enable": ""})
    assert helper.use_cardwire() == ["cardwired enabled"]
    assert read_attr(root, "dgpu_disable") == "0"


def test_use_cardwire_refuses_when_cardwire_is_missing(helper, x16):
    root, m = x16
    m.answers.update({"systemctl cat supergfxd.service": "", "systemctl disable": ""})
    with pytest.raises(helper.XgmAbort, match="not installed"):
        helper.use_cardwire()
    assert not any("disable" in c for c in m.calls)


def test_eco_waits_while_the_kernel_answers_ebusy(helper, x16, monkeypatch):
    """Linux 7.4: dgpu_disable answers EBUSY until the dGPU has left D0."""
    root, _m = x16
    eco_ready(root)
    real, tries = helper._write_sys, {"n": 0}

    def busy_twice(path, value):
        if path.endswith("dgpu_disable/current_value") and tries["n"] < 2:
            tries["n"] += 1
            return False
        return real(path, value)
    monkeypatch.setattr(helper, "_write_sys", busy_twice)
    sw = helper.DgpuSwitch()
    assert sw.run("off") == 0 and read_attr(root, "dgpu_disable") == "1" and tries["n"] == 2


def test_standard_half_state_powers_the_missing_dgpu_on_again(helper, x16, monkeypatch):
    """GU605/H7606 (upstream CheckStandardHalfState): dgpu_disable=0 but no dGPU on the bus -> the firmware call
    and a rescan again, instead of 'already on'."""
    root, _m = x16
    eco_ready(root)                                     # class files on the real device dirs, kept after unlink
    pci = root / "sys/bus/pci/devices"
    for f in ("0000:01:00.0", "0000:01:00.1"):
        (pci / f).unlink()
    port = root / "sys/devices/pci0000:00" / PORT
    real, writes = helper._write_sys, []

    def write(path, value):
        writes.append((path, value))
        if path == "/sys/bus/pci/rescan" and not (pci / "0000:01:00.0").exists():
            (pci / "0000:01:00.0").symlink_to(port / "0000:01:00.0")
            return True
        return real(path, value)
    monkeypatch.setattr(helper, "_write_sys", write)
    sw = helper.DgpuSwitch()
    assert sw.run("on") == 0 and sw.last_msg == "dGPU on"
    assert any(p.endswith("dgpu_disable/current_value") and v == "0" for p, v in writes)


def test_eco_boot_fix_turns_a_still_present_dgpu_off_again(helper, x16):
    """dgpu_disable=1 but the dGPU still on the bus (upstream Eco boot fix): the Eco sequence runs again."""
    root, _m = x16
    eco_ready(root)
    attr(root, "dgpu_disable", "1")
    sw = helper.DgpuSwitch()
    assert sw.run("off") == 0 and sw.last_msg == "dGPU off (Eco)"
    assert "dgpu_disable -> 1" in progress(root)


def test_already_on_and_present_is_left_alone(helper, x16):
    root, _m = x16
    eco_ready(root)
    sw = helper.DgpuSwitch()
    assert sw.run("on") == 0 and sw.last_msg == "dGPU already on"


def test_dgpu_on_leaves_the_bus_alone_while_the_xg_mobile_is_on(helper, x16):
    root, _m = x16
    pci = root / "sys/bus/pci/devices"
    for f in ("0000:01:00.0", "0000:01:00.1"):
        (pci / f).unlink()
    attr(root, "egpu_enable", "1")
    sw = helper.DgpuSwitch()
    assert sw.run("on") == 0 and "XG Mobile is on" in sw.last_msg
