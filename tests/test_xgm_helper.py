"""The root helper's XG Mobile live switch (ported from Asus GPU Tray's switch_live.rs and its tests), against a fake
ROG Flow X16 GV601RE: the dGPU (GPU + audio) behind root port 0000:00:01.1, setpci and services faked."""
import errno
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
        answer = None if best is None else self.answers[best]
        return answer() if callable(answer) else answer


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


def test_use_cardwire_leaves_dgpu_disable_while_the_xg_mobile_is_on(helper, x16):
    """The firmware keeps the built-in dGPU off while the XG Mobile is on: dgpu_disable=1 is right then."""
    root, m = x16
    m.answers.update({"systemctl cat cardwired.service": "", "systemctl enable": ""})
    attr(root, "dgpu_disable", "1")
    attr(root, "egpu_enable", "1")
    assert helper.use_cardwire() == ["cardwired enabled"]
    assert read_attr(root, "dgpu_disable") == "1"


def test_firmware_eco_is_retired(helper, x16, monkeypatch, capsys):
    monkeypatch.setattr(helper.os, "geteuid", lambda: 0)
    with pytest.raises(SystemExit) as e:
        helper.main(["dgpu", "off"])
    assert e.value.code == 3 and "cardwire" in capsys.readouterr().err
    with pytest.raises(helper.XgmAbort, match="cardwire"):
        helper.DgpuSwitch().switch_dgpu("off")


def test_restart_cardwire(helper, x16, monkeypatch, capsys):
    _root, m = x16
    monkeypatch.setattr(helper.os, "geteuid", lambda: 0)
    m.answers.update({"systemctl cat cardwired.service": "", "systemctl restart": ""})
    helper.main(["restart-cardwire"])
    assert "systemctl restart cardwired.service" in m.calls and "restarted" in capsys.readouterr().out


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


# -- the 6850M dock on an iGPU-only laptop (GV301RA, issue #1): the link needs ~8 s, pciehp gives up after ~1 s
IGPU, DOCK = "0000:00:02.0", "0000:03:00.0"
CARD_PRESENT = f"pcieport {PORT}: pciehp: Slot(0): Card present\npcieport {PORT}: pciehp: Slot(0): No link"
JOURNAL = "journalctl -k -b -q --no-pager -o cat"


def _empty_dock_port(root: Path):
    """The dock is off: nothing below its root port, which is a PCI bridge."""
    import shutil
    for func in ("0000:01:00.0", "0000:01:00.1"):
        (root / "sys/bus/pci/devices" / func).unlink()
        shutil.rmtree(root / "sys/devices/pci0000:00" / PORT / func)
    (root / "sys/devices/pci0000:00" / PORT / "class").write_text("0x060400\n")


def _link_trains_after_enable(m):
    """The dock's link: down after the firmware switch (pciehp gave up), up once the helper enables it."""
    m.answers[f"setpci -s {PORT} CAP_EXP+0x12.w"] = lambda: (
        "7103" if f"setpci -s {PORT} CAP_EXP+0x10.w=0000:0010" in m.calls else "5103")


def _link_writes(m):
    return [c.removeprefix(f"setpci -s {PORT} ") for c in m.calls
            if c.startswith(f"setpci -s {PORT} ") and "=" in c]


def test_amd_dock_on_brings_the_link_up_on_the_port_that_reported_the_card(helper, x16, monkeypatch):
    root, m = x16
    _empty_dock_port(root)
    m.answers[JOURNAL] = CARD_PRESENT
    _link_trains_after_enable(m)
    _bus(monkeypatch, helper, {IGPU}, {IGPU}, {IGPU}, {IGPU}, {IGPU, DOCK})
    assert helper.XgmSwitch().run("on2") == 0
    assert result(root) == f"0 XG Mobile on without a reboot ({DOCK})"
    assert _link_writes(m) == ["ECAP_AER+0x08.l=00000020:00000020", "CAP_EXP+0x10.w=0010:0010",
                               "CAP_EXP+0x10.w=0000:0010", "ECAP_AER+0x04.l=ffffffff", "ECAP_AER+0x08.l=00400000"]
    assert (root / "var/lib/ghelper-linux/xgm-dock-port").read_text() == PORT + "\n"


def test_amd_dock_on_uses_the_saved_port(helper, x16, monkeypatch):
    root, m = x16
    _empty_dock_port(root)
    (root / "var/lib/ghelper-linux").mkdir(parents=True)
    (root / "var/lib/ghelper-linux/xgm-dock-port").write_text(PORT + "\n")
    _link_trains_after_enable(m)
    _bus(monkeypatch, helper, {IGPU}, {IGPU}, {IGPU}, {IGPU}, {IGPU, DOCK})
    assert helper.XgmSwitch().run("on2") == 0
    assert "CAP_EXP+0x10.w=0010:0010" in _link_writes(m)


@pytest.mark.parametrize("prep", [
    lambda root: (root / "sys/devices/pci0000:00" / PORT / "0000:01:00.0").mkdir(),     # something below it
    lambda root: (root / "sys/devices/pci0000:00" / PORT / "class").write_text("0x010802\n"),  # not a bridge
])
def test_amd_dock_never_cycles_a_port_that_is_not_an_empty_bridge(helper, x16, monkeypatch, prep):
    root, m = x16
    _empty_dock_port(root)
    prep(root)
    m.answers[JOURNAL] = CARD_PRESENT
    _bus(monkeypatch, helper, {IGPU})
    assert helper.XgmSwitch().run("on2") == 8
    assert _link_writes(m) == []
    assert "not an empty PCI bridge" in "\n".join(progress(root))


def test_amd_dock_without_a_known_port_keeps_the_reboot_answer(helper, x16, monkeypatch):
    root, m = x16
    _empty_dock_port(root)
    (root / ATTR / "pending_reboot").write_text("1\n")
    _bus(monkeypatch, helper, {IGPU})
    assert helper.XgmSwitch().run("on2") == 8
    assert "finishes it only after a reboot" in result(root)
    assert _link_writes(m) == []


def test_amd_dock_off_remembers_the_port_above_the_docks_switch(helper, x16, monkeypatch):
    root, _m = x16
    _empty_dock_port(root)
    attr(root, "egpu_enable", "2")
    gpu = root / "sys/devices/pci0000:00" / PORT / "0000:01:00.0/0000:02:00.0" / DOCK
    gpu.mkdir(parents=True)
    (root / "sys/bus/pci/devices" / DOCK).symlink_to(gpu)
    _bus(monkeypatch, helper, {IGPU, DOCK}, {IGPU})
    assert helper.XgmSwitch().run("off") == 0
    assert (root / "var/lib/ghelper-linux/xgm-dock-port").read_text() == PORT + "\n"


def test_root_port_of(helper, x16):
    root, _m = x16
    gpu = root / "sys/devices/pci0000:00" / PORT / "0000:01:00.0/0000:02:00.0" / DOCK
    gpu.mkdir(parents=True)
    (root / "sys/bus/pci/devices" / DOCK).symlink_to(gpu)
    igpu = root / "sys/devices/pci0000:00" / IGPU
    igpu.mkdir(parents=True)
    (root / "sys/bus/pci/devices" / IGPU).symlink_to(igpu)
    assert helper.root_port_of(DOCK) == PORT
    assert helper.root_port_of(IGPU) is None
    assert helper.root_port_of("0000:09:00.0") is None


def test_amd_dock_that_comes_up_by_itself_is_left_alone(helper, x16, monkeypatch):
    root, m = x16
    _empty_dock_port(root)
    m.answers[JOURNAL] = CARD_PRESENT
    _link_trains_after_enable(m)
    _bus(monkeypatch, helper, {IGPU}, {IGPU}, {IGPU}, {IGPU, DOCK})        # appears on the third check
    assert helper.XgmSwitch().run("on2") == 0
    assert result(root) == f"0 XG Mobile on without a reboot ({DOCK})"
    assert _link_writes(m) == []


def test_amd_dock_link_that_is_already_up_is_never_cut(helper, x16, monkeypatch):
    root, m = x16
    _empty_dock_port(root)
    m.answers[JOURNAL] = CARD_PRESENT                       # the fake's link status says up
    _bus(monkeypatch, helper, {IGPU}, {IGPU}, {IGPU}, {IGPU}, {IGPU, DOCK})
    assert helper.XgmSwitch().run("on2") == 0
    assert _link_writes(m) == []
    assert f"link on {PORT} is up - rescanning only" in progress(root)
    assert (root / "var/lib/ghelper-linux/xgm-dock-port").read_text() == PORT + "\n"


# -- switching the 6850M dock off after it was switched on live (GV301RA, issue #1): the firmware call failed after
# ~40 s and the GPU was never removed. The layout is the tester's: dock switch 01:00.0 -> 02:00.0 -> GPU 03:00.0
# behind root port 00:01.1 (hotplug slot 0, bus 0000:01); the iGPU 08:00.0 behind its own bridge 00:08.1.
IGPU_PORT, DOCK_AUDIO = "0000:00:08.1", "0000:03:00.1"


def _gv301ra(root: Path):
    _empty_dock_port(root)
    attr(root, "egpu_enable", "1")
    devs, pci = root / "sys/devices/pci0000:00", root / "sys/bus/pci/devices"
    amdgpu, hda, pcieport = root / "drivers/amdgpu", root / "drivers/snd_hda_intel", root / "drivers/pcieport"
    for d in (amdgpu, pcieport):
        d.mkdir(parents=True, exist_ok=True)

    def func(path, cls, drv=None):
        path.mkdir(parents=True)
        (path / "class").write_text(cls + "\n")
        (path / "remove").write_text("")
        if drv:
            (path / "driver").symlink_to(drv)
        (pci / path.name).symlink_to(path)
        return path

    (devs / PORT / "pci_bus/0000:01").mkdir(parents=True)
    sw = func(devs / PORT / "0000:01:00.0", "0x060400", pcieport)
    down = func(sw / "0000:02:00.0", "0x060400", pcieport)
    gpu = func(down / DOCK, "0x038000", amdgpu)
    func(down / DOCK_AUDIO, "0x040300", hda)
    (gpu / "drm/card0").mkdir(parents=True)
    (gpu / "drm/renderD128").mkdir()
    for n in ("card0", "renderD128"):
        (root / "dev/dri" / n).write_text("")
        os.chmod(root / "dev/dri" / n, 0o666)
    func(devs / IGPU_PORT, "0x060400", pcieport)
    func(devs / IGPU_PORT / IGPU, "0x030000", amdgpu)
    (devs / IGPU_PORT / "pci_bus/0000:08").mkdir(parents=True)
    slot = root / "sys/bus/pci/slots/0"
    slot.mkdir(parents=True)
    (slot / "address").write_text("0000:01:00\n")


def _firmware(monkeypatch, helper, *results):
    """egpu_enable writes: each entry None (works) or an errno (fails after ~20 s); the last one repeats."""
    seq, real = list(results), helper._write_sys_err

    def write(path, value):
        if not path.endswith("egpu_enable/current_value"):
            return real(path, value)
        r = seq.pop(0) if len(seq) > 1 else seq[0]
        return (None, 1.0) if r is None else (OSError(r, os.strerror(r)), 20.0)
    monkeypatch.setattr(helper, "_write_sys_err", write)


def _steps(root):
    return "\n".join(progress(root))


def test_gv301ra_layout(helper, x16):
    root, _m = x16
    _gv301ra(root)
    assert helper.slot_ports() == [PORT]
    assert helper.root_port_of(IGPU) == IGPU_PORT                     # the iGPU sits behind a bridge too
    assert XgmSwitchPort(helper) == PORT
    names = [os.path.basename(d) for d in helper.functions_below(PORT)]
    assert set(names) == {"0000:01:00.0", "0000:02:00.0", DOCK, DOCK_AUDIO} and names[-1] == "0000:01:00.0"


def XgmSwitchPort(helper):
    return helper.XgmSwitch().dock_gpu_port()


def test_dock_off_that_works_never_releases_anything(helper, x16, monkeypatch):
    root, m = x16
    _gv301ra(root)
    _bus(monkeypatch, helper, {IGPU, DOCK}, {IGPU})
    assert helper.XgmSwitch().run("off") == 0
    assert "unbind" not in _steps(root) and _link_writes(m) == []


def _holds(root, pid, comm, node="/dev/dri/card0"):
    fd = root / f"proc/{pid}/fd"
    fd.mkdir(parents=True)
    (root / f"proc/{pid}/comm").write_text(comm + "\n")
    (fd / "7").symlink_to(node)


def _writes(monkeypatch, helper, results, on_write=None):
    """egpu_enable writes counted: results as in _firmware; on_write(value) runs before each answer."""
    seq, real, calls = list(results), helper._write_sys_err, []

    def write(path, value):
        if not path.endswith("egpu_enable/current_value"):
            return real(path, value)
        calls.append(value)
        if on_write:
            on_write(value)
        r = seq.pop(0) if len(seq) > 1 else seq[0]
        return (None, 1.0) if r is None else (OSError(r, os.strerror(r)), 20.0)
    monkeypatch.setattr(helper, "_write_sys_err", write)
    return calls


def _port_pm(root, control="auto", status="suspended"):
    d = root / "sys/devices/pci0000:00" / PORT / "power"
    d.mkdir(exist_ok=True)
    (d / "control").write_text(control + "\n")
    (d / "runtime_status").write_text(status + "\n")
    return d


def test_dock_off_that_fails_is_written_once_and_asks_for_a_restart(helper, x16, monkeypatch):
    """KrAzYGEEK32's 0.5.5 run: releasing the GPU (unbind, remove, link down) and writing again failed the same way,
    so it is not tried any more: one write, then the answer that works (restart with the dock on, then off)."""
    root, m = x16
    _gv301ra(root)
    _holds(root, 1597, "kwin_wayland")                                 # the desktop alone is not "an app"
    calls = _writes(monkeypatch, helper, [errno.EBUSY])
    assert helper.XgmSwitch().run("off") == 10
    assert calls == ["0"]
    assert result(root).startswith("10 The firmware refused to switch the XG Mobile off (EBUSY: Device or resource "
                                   "busy). Restart with the XG Mobile on")
    assert "unbind" not in _steps(root) and "remove" not in _steps(root) and _link_writes(m) == []


def test_dock_off_that_fails_names_the_apps_holding_the_gpu(helper, x16, monkeypatch):
    root, m = x16
    _gv301ra(root)
    _holds(root, 1597, "kwin_wayland")
    _holds(root, 4242, "steam", "/dev/dri/renderD128")
    _writes(monkeypatch, helper, [errno.EBUSY])
    assert helper.XgmSwitch().run("off") == 4
    assert result(root) == "4 Switching off failed, and the XG Mobile's GPU is still in use by: steam (4242)"


def test_dock_off_after_a_partial_switch_on_is_not_tried(helper, x16, monkeypatch):
    root, m = x16
    _gv301ra(root)
    (root / "run/ghelper-linux").mkdir(parents=True, exist_ok=True)
    (root / "run/ghelper-linux/xgm-partial").write_text("12:00:00\n")
    calls = _writes(monkeypatch, helper, [None])
    assert helper.XgmSwitch().run("off") == 10
    assert calls == []
    assert "refuses to switch it off until a restart" in result(root)


def test_dock_off_logs_which_acpi_node_each_function_is_bound_to(helper, x16, monkeypatch):
    root, m = x16
    _gv301ra(root)
    for bdf, path in (("0000:01:00.0", r"\_SB_.PCI0.GPP0.SWUS"), (DOCK, r"\_SB_.PCI0.GPP0.SWUS.SWDS.VGA_")):
        fw = root / f"sys/bus/pci/devices/{bdf}/firmware_node"
        fw.mkdir()
        (fw / "path").write_text(path + "\n")
    _bus(monkeypatch, helper, {IGPU, DOCK}, {IGPU})
    assert helper.XgmSwitch().run("off") == 0
    steps = _steps(root)
    assert r"firmware node 0000:01:00.0 -> \_SB_.PCI0.GPP0.SWUS" in steps
    assert r"firmware node 0000:03:00.0 -> \_SB_.PCI0.GPP0.SWUS.SWDS.VGA_" in steps
    assert "firmware node 0000:02:00.0 -> -" in steps


def _slot(root):
    (root / "sys/bus/pci/slots/0").mkdir(parents=True)
    (root / "sys/bus/pci/slots/0/address").write_text("0000:01:00\n")
    (root / "sys/devices/pci0000:00" / PORT / "pci_bus/0000:01").mkdir(parents=True, exist_ok=True)


def test_dock_root_port_stays_awake_while_the_dock_is_on(helper, x16, monkeypatch):
    """The firmware polls the dock through its root port for 20 s: a runtime-suspended port answers nothing and the
    switch-on ends "partial" (GV301RA tables). The port stays awake while the dock is on, as in the GV301QH fix
    (asusctl #320), and gets its old setting back when the dock is switched off."""
    root, m = x16
    _empty_dock_port(root)
    _slot(root)
    pm = _port_pm(root)
    seen = []
    _writes(monkeypatch, helper, [None], on_write=lambda v: seen.append((pm / "control").read_text().strip()))
    _bus(monkeypatch, helper, {IGPU}, {IGPU, DOCK})
    assert helper.XgmSwitch().run("on2") == 0
    assert seen == ["on"]                                              # awake during the firmware call
    assert (pm / "control").read_text().strip() == "on"                # and while the dock is on
    assert (root / "run/ghelper-linux/xgm-awake").read_text() == f"{PORT} auto\n"
    steps = _steps(root)
    assert f"root port {PORT}: power/control auto, runtime_status suspended, power_state ?" in steps
    assert f"keeping {PORT} awake while the XG Mobile is on" in steps

    attr(root, "egpu_enable", "2")                                     # the fake firmware write doesn't store it
    _bus(monkeypatch, helper, {IGPU, DOCK}, {IGPU})                    # switched off: the old setting is back
    assert helper.XgmSwitch().run("off") == 0
    assert (pm / "control").read_text().strip() == "auto"
    assert not (root / "run/ghelper-linux/xgm-awake").exists()


def test_failed_switch_on_lets_the_port_sleep_again(helper, x16, monkeypatch):
    root, m = x16
    _empty_dock_port(root)
    _slot(root)
    pm = _port_pm(root)
    _writes(monkeypatch, helper, [errno.ETIMEDOUT])
    assert helper.XgmSwitch().run("on2") == 6
    assert (pm / "control").read_text().strip() == "auto"
    assert not (root / "run/ghelper-linux/xgm-awake").exists()


def test_refused_switch_off_keeps_the_port_as_it_was(helper, x16, monkeypatch):
    root, m = x16
    _gv301ra(root)
    pm = _port_pm(root, "on", "active")
    (root / "run/ghelper-linux").mkdir(parents=True, exist_ok=True)
    (root / "run/ghelper-linux/xgm-awake").write_text(f"{PORT} auto\n")
    _writes(monkeypatch, helper, [errno.EBUSY])
    assert helper.XgmSwitch().run("off") == 10
    assert (pm / "control").read_text().strip() == "on"                # the dock is still on
    assert (root / "run/ghelper-linux/xgm-awake").read_text() == f"{PORT} auto\n"


def test_port_that_is_already_awake_is_left_alone(helper, x16, monkeypatch):
    root, m = x16
    _empty_dock_port(root)
    _slot(root)
    pm = _port_pm(root, "on", "active")
    _writes(monkeypatch, helper, [None])
    _bus(monkeypatch, helper, {IGPU}, {IGPU, DOCK})
    assert helper.XgmSwitch().run("on2") == 0
    assert (pm / "control").read_text().strip() == "on"
    assert "kept" not in _steps(root) and not (root / "run/ghelper-linux/xgm-awake").exists()


def test_partial_switch_on_is_remembered_and_said(helper, x16, monkeypatch):
    root, m = x16
    _empty_dock_port(root)
    (root / ATTR / "pending_reboot").write_text("0\n")
    _writes(monkeypatch, helper, [None],
            on_write=lambda v: (root / ATTR / "pending_reboot").write_text("1\n"))
    _bus(monkeypatch, helper, {IGPU}, {IGPU, DOCK})
    assert helper.XgmSwitch().run("on2") == 0
    assert result(root) == f"0 XG Mobile on without a reboot ({DOCK}) - restart before switching it off"
    assert (root / "run/ghelper-linux/xgm-partial").exists()


def test_partial_switch_on_is_read_from_the_kernel_log_too(helper, x16, monkeypatch):
    """pending_reboot stays 1 for the rest of the boot, so a second switch-on can't tell by it: the kernel line."""
    root, m = x16
    _empty_dock_port(root)
    (root / ATTR / "pending_reboot").write_text("1\n")
    m.answers[JOURNAL] = "asus_armoury: Success changing the eGPU status, a reboot is strongly advised"
    _writes(monkeypatch, helper, [None])
    _bus(monkeypatch, helper, {IGPU}, {IGPU, DOCK})
    assert helper.XgmSwitch().run("on2") == 0
    assert (root / "run/ghelper-linux/xgm-partial").exists()


def test_full_switch_on_leaves_no_partial_mark(helper, x16, monkeypatch):
    root, m = x16
    _empty_dock_port(root)
    (root / ATTR / "pending_reboot").write_text("0\n")
    m.answers[JOURNAL] = CARD_PRESENT                                  # other kernel lines don't count
    _writes(monkeypatch, helper, [None])
    _bus(monkeypatch, helper, {IGPU}, {IGPU, DOCK})
    assert helper.XgmSwitch().run("on2") == 0
    assert result(root) == f"0 XG Mobile on without a reboot ({DOCK})"
    assert not (root / "run/ghelper-linux/xgm-partial").exists()


def test_dock_on_failure_names_the_error(helper, x16, monkeypatch):
    root, _m = x16
    _empty_dock_port(root)
    _firmware(monkeypatch, helper, errno.ETIMEDOUT)
    assert helper.XgmSwitch().run("on2") == 6
    assert result(root) == "6 Writing egpu_enable failed (ETIMEDOUT: Connection timed out)"


def test_a_holder_with_a_cut_utf8_name_still_aborts_cleanly(helper, x16):
    root, m = x16
    fd = root / "proc/4243/fd"
    fd.mkdir(parents=True)
    (root / "proc/4243/comm").write_bytes("КиберПанк.exe".encode()[:15] + b"\n")     # comm ends mid-character
    (fd / "7").symlink_to("/dev/dri/card1")
    assert helper.XgmSwitch().run("on") == 4
    assert "still in use by: КиберПа\ufffd (4243)" in result(root)
    assert os.stat(root / "dev/dri/card1").st_mode & 0o7777 == 0o666


def test_an_unexpected_error_still_puts_everything_back(helper, x16, monkeypatch):
    root, m = x16
    monkeypatch.setattr(helper.XgmSwitch, "switch", lambda self, mode: 1 / 0)
    assert helper.XgmSwitch().run("on") == 9
    assert result(root).startswith("9 Unexpected error in the switch: ZeroDivisionError")


def _bind(root, bdf, path):
    fw = root / f"sys/bus/pci/devices/{bdf}/firmware_node"
    fw.mkdir()
    (fw / "path").write_text(path + "\n")


def _acpi(root, *paths):
    """ACPI devices the firmware declares (/sys/bus/acpi/devices/*/path)."""
    for i, path in enumerate(paths):
        d = root / f"sys/bus/acpi/devices/DEV{i}"
        d.mkdir(parents=True)
        (d / "path").write_text(path + "\n")


def test_sysfs_write_that_fails_reaches_the_kernel_once(helper, tmp_path, monkeypatch):
    """A buffered text file sends a failed write again when it is closed: the firmware's 20 s egpu_enable call ran
    twice, 40 s and two eject requests in KrAzYGEEK32's 0.5.15 log."""
    target = tmp_path / "current_value"
    target.write_text("")
    calls = []

    def failing_write(fd, data):
        calls.append(data)
        raise OSError(errno.EBUSY, "busy")
    monkeypatch.setattr(helper.os, "write", failing_write)
    with pytest.raises(OSError):
        helper.write_once(str(target), 0)
    assert calls == [b"0"]


def test_dock_off_bound_to_pegp_is_not_tried(helper, x16, monkeypatch):
    """After a live switch-on, kernel 7.3.8 (commit b91ad39f) binds the dock's switch to PEGP and its GPU to no node:
    the firmware's eject request goes to SWUS.SWDS.VGA, which nobody answers, so egpu_enable=0 can only fail."""
    root, _m = x16
    _gv301ra(root)
    _acpi(root, r"\_SB_.PCI0.GPP0.PEGP", r"\_SB_.PCI0.GPP0.SWUS")
    _bind(root, "0000:01:00.0", r"\_SB_.PCI0.GPP0.PEGP")
    calls = _writes(monkeypatch, helper, [None])
    _bus(monkeypatch, helper, {IGPU, DOCK})
    assert helper.XgmSwitch().run("off") == 10
    assert calls == []
    assert result(root) == "10 " + helper.XGM_EJECT_UNANSWERED
    assert "bound to PEGP" in _steps(root)


def test_dock_off_bound_to_swus_is_tried(helper, x16, monkeypatch):
    root, _m = x16
    _gv301ra(root)
    _bind(root, "0000:01:00.0", r"\_SB_.PCI0.GPP0.SWUS")
    _bind(root, "0000:02:00.0", r"\_SB_.PCI0.GPP0.SWUS.SWDS")
    _bind(root, DOCK, r"\_SB_.PCI0.GPP0.SWUS.SWDS.VGA_")
    calls = _writes(monkeypatch, helper, [None])
    _bus(monkeypatch, helper, {IGPU, DOCK}, {IGPU})
    assert helper.XgmSwitch().run("off") == 0
    assert calls == ["0"]


def test_nvidia_dock_gpu_on_pegp_is_not_mistaken(helper, x16):
    """An NVIDIA dock's GPU is PEGP itself (no switch in between): its eject request is answered."""
    root, _m = x16
    _bind(root, "0000:01:00.0", r"\_SB_.PCI0.GPP0.PEGP")
    (root / "sys/bus/pci/devices/0000:01:00.0/class").write_text("0x030200\n")
    assert not helper.eject_unanswerable(PORT)


def test_dock_on_bound_to_pegp_says_restart_first(helper, x16, monkeypatch):
    root, _m = x16
    _gv301ra(root)
    attr(root, "egpu_enable", "0")
    _acpi(root, r"\_SB_.PCI0.GPP0.PEGP", r"\_SB_.PCI0.GPP0.SWUS")
    _bind(root, "0000:01:00.0", r"\_SB_.PCI0.GPP0.PEGP")
    _writes(monkeypatch, helper, [None])
    _bus(monkeypatch, helper, {IGPU}, {IGPU, DOCK})
    assert helper.XgmSwitch().run("on2") == 0
    assert result(root) == f"0 XG Mobile on without a reboot ({DOCK}) - restart before switching it off"


def test_dock_on_pegp_without_a_swus_node_is_tried(helper, x16, monkeypatch):
    """Firmware with PEGP alone at that address: PEGP is where its eject request goes, and Linux answers it."""
    root, _m = x16
    _gv301ra(root)
    _acpi(root, r"\_SB_.PCI0.GPP0.PEGP")
    _bind(root, "0000:01:00.0", r"\_SB_.PCI0.GPP0.PEGP")
    calls = _writes(monkeypatch, helper, [None])
    _bus(monkeypatch, helper, {IGPU, DOCK}, {IGPU})
    assert helper.XgmSwitch().run("off") == 0
    assert calls == ["0"]


PEGP, SWUS = r"\_SB_.PCI0.GPP0.PEGP", r"\_SB_.PCI0.GPP0.SWUS"


def _gv301ra_live_on(root, model="GV301RA"):
    """KrAzYGEEK32's state after a live switch-on (issue #1): the dock's switch bound to PEGP (status 0), its GPU
    to no node, SWUS present."""
    _gv301ra(root)
    dmi = root / "sys/class/dmi/id"
    dmi.mkdir(parents=True, exist_ok=True)
    (dmi / "board_name").write_text(model + "\n")
    (root / "sys/bus/pci/devices" / DOCK / "vendor").write_text("0x1002\n")
    _acpi(root, PEGP, SWUS)
    (root / "sys/bus/acpi/devices/DEV0/status").write_text("0\n")
    (root / "sys/bus/acpi/devices/DEV1/status").write_text("15\n")
    _bind(root, "0000:01:00.0", PEGP)


def _all_writes(monkeypatch, helper, root, pegp_after="15", dgpu_secs=0.3):
    """dgpu_disable and egpu_enable writes, in order. dgpu_disable sets PEGP's status to pegp_after."""
    calls, real = [], helper._write_sys_err

    def write(path, value):
        name = path.split("/")[-2] if path.endswith("current_value") else path.split("/")[-1]
        if name not in ("dgpu_disable", "egpu_enable"):
            return real(path, value)
        calls.append((name, str(value)))
        if name == "dgpu_disable":
            (root / "sys/bus/acpi/devices/DEV0/status").write_text(pegp_after + "\n")
            return None, dgpu_secs
        return None, 1.0
    monkeypatch.setattr(helper, "_write_sys_err", write)
    monkeypatch.setattr(helper.XgmSwitch, "pause", lambda self, s: None)
    return calls


def test_gv301ra_points_the_eject_at_pegp_then_switches_off(helper, x16, monkeypatch):
    """KrAzYGEEK32's hand test: dgpu_disable=0 made PEGP present, then egpu_enable=0 worked in 3.7 s."""
    root, _m = x16
    _gv301ra_live_on(root)
    calls = _all_writes(monkeypatch, helper, root)
    _bus(monkeypatch, helper, {IGPU, DOCK}, {IGPU, DOCK}, {IGPU})
    assert helper.XgmSwitch().run("off") == 0
    assert calls == [("dgpu_disable", "0"), ("egpu_enable", "0")]
    assert result(root) == f"0 XG Mobile off without a reboot ({DOCK})"
    assert "PEGP status 15, SWUS status 15 after" in _steps(root)


def test_gv301ra_pegp_that_stays_absent_is_not_switched(helper, x16, monkeypatch):
    root, _m = x16
    _gv301ra_live_on(root)
    calls = _all_writes(monkeypatch, helper, root, pegp_after="0")
    _bus(monkeypatch, helper, {IGPU, DOCK})
    assert helper.XgmSwitch().run("off") == 10
    assert calls == [("dgpu_disable", "0")]
    assert result(root) == "10 " + helper.XGM_EJECT_UNANSWERED


def test_gv301ra_slow_dgpu_write_counts_as_failed(helper, x16, monkeypatch):
    """asus-armoury takes the firmware's 20 s WAT2 timeout as success: a slow write means the switch didn't answer."""
    root, _m = x16
    _gv301ra_live_on(root)
    calls = _all_writes(monkeypatch, helper, root, dgpu_secs=20.0)
    _bus(monkeypatch, helper, {IGPU, DOCK})
    assert helper.XgmSwitch().run("off") == 10
    assert calls == [("dgpu_disable", "0")]


def test_pegp_prep_only_on_gv301ra(helper, x16, monkeypatch):
    root, _m = x16
    _gv301ra_live_on(root, model="GV302XV")
    calls = _all_writes(monkeypatch, helper, root)
    _bus(monkeypatch, helper, {IGPU, DOCK})
    assert helper.XgmSwitch().run("off") == 10
    assert calls == []


def test_pegp_prep_never_with_an_nvidia_gpu(helper, x16, monkeypatch):
    root, _m = x16
    _gv301ra_live_on(root)
    assert helper.pegp_prep_possible(PORT)
    (root / "sys/bus/pci/devices" / DOCK / "vendor").write_text("0x10de\n")     # the write would power it on
    assert not helper.pegp_prep_possible(PORT)


def test_dock_on_since_boot_gets_no_dgpu_write(helper, x16, monkeypatch):
    root, _m = x16
    _gv301ra_live_on(root)
    for bdf, node in (("0000:01:00.0", SWUS), ("0000:02:00.0", SWUS + ".SWDS"), (DOCK, SWUS + ".SWDS.VGA_")):
        fw = root / f"sys/bus/pci/devices/{bdf}/firmware_node"
        fw.mkdir(exist_ok=True)
        (fw / "path").write_text(node + "\n")
    calls = _all_writes(monkeypatch, helper, root)
    _bus(monkeypatch, helper, {IGPU, DOCK}, {IGPU})
    assert helper.XgmSwitch().run("off") == 0
    assert calls == [("egpu_enable", "0")]


def test_pegp_prep_waits_for_apps_to_let_go(helper, x16, monkeypatch):
    root, _m = x16
    _gv301ra_live_on(root)
    monkeypatch.setattr(helper.XgmSwitch, "dock_apps", lambda self: "blender (42)")
    calls = _all_writes(monkeypatch, helper, root)
    _bus(monkeypatch, helper, {IGPU, DOCK})
    assert helper.XgmSwitch().run("off") == 4
    assert calls == []


def test_gv301ra_live_on_no_longer_says_restart_first(helper, x16, monkeypatch):
    root, _m = x16
    _gv301ra_live_on(root)
    attr(root, "egpu_enable", "0")
    _writes(monkeypatch, helper, [None])
    _bus(monkeypatch, helper, {IGPU}, {IGPU, DOCK})
    assert helper.XgmSwitch().run("on2") == 0
    assert result(root) == f"0 XG Mobile on without a reboot ({DOCK})"


def test_pegp_prep_goes_on_once_stopped_apps_let_go(helper, x16, monkeypatch):
    """KrAzYGEEK32 (0.5.17): the app stops the dock's apps right before the switch; they can take a moment to exit,
    and the first switch-off used to stop with 'still in use'."""
    root, _m = x16
    _gv301ra_live_on(root)
    answers = ["chrome (7)", "chrome (7)", ""]
    monkeypatch.setattr(helper.XgmSwitch, "dock_apps", lambda self: answers.pop(0) if len(answers) > 1 else answers[0])
    calls = _all_writes(monkeypatch, helper, root)
    _bus(monkeypatch, helper, {IGPU, DOCK}, {IGPU, DOCK}, {IGPU})
    assert helper.XgmSwitch().run("off") == 0
    assert calls == [("dgpu_disable", "0"), ("egpu_enable", "0")]


# ---------------------------------------------------------------- the firmware's Eco left on by Windows, at boot
def left_in_eco(root):
    """What a GU605CW shows after a shutdown in Eco on Windows: dgpu_disable=1, the dead GPU still on the bus, no
    NVIDIA driver on it (its probe failed)."""
    eco_ready(root)
    attr(root, "dgpu_disable", "1")
    (root / "sys/bus/pci/devices/0000:01:00.0/driver").unlink()


def boot(helper, monkeypatch):
    monkeypatch.setattr(helper.os, "geteuid", lambda: 0)
    helper.main(["dgpu-boot"])


def test_boot_powers_the_gpu_windows_left_in_eco_back_on(helper, x16, monkeypatch):
    root, m = x16
    left_in_eco(root)
    pci, port = root / "sys/bus/pci/devices", root / "sys/devices/pci0000:00" / PORT
    real, writes = helper._write_sys, []

    def write(path, value):
        writes.append((path.removeprefix("/sys/bus/pci/"), value))
        if path.endswith("/remove"):
            (pci / path.split("/")[-2]).unlink()
            return True
        if path == "/sys/bus/pci/rescan" and read_attr(root, "dgpu_disable") == "0":
            for f in ("0000:01:00.0", "0000:01:00.1"):
                (pci / f).symlink_to(port / f)
        return real(path, value)
    monkeypatch.setattr(helper, "_write_sys", write)
    boot(helper, monkeypatch)
    # the dead device goes first, then the power, then the rescan that finds the GPU again
    assert writes == [("devices/0000:01:00.1/remove", "1"), ("devices/0000:01:00.0/remove", "1"),
                      (f"/{ATTR}/dgpu_disable/current_value", "0"), ("rescan", "1")]
    assert (pci / "0000:01:00.0").exists() and progress(root)[-1].endswith("dGPU on")


def test_boot_reports_a_gpu_that_stays_away(helper, x16, monkeypatch, capsys):
    root, _m = x16
    left_in_eco(root)
    pci, real = root / "sys/bus/pci/devices", helper._write_sys

    def write(path, value):
        if path.endswith("/remove"):
            (pci / path.split("/")[-2]).unlink()
            return True
        return real(path, value)
    monkeypatch.setattr(helper, "_write_sys", write)
    with pytest.raises(SystemExit) as e:
        boot(helper, monkeypatch)
    assert e.value.code == 6 and "reboot" in capsys.readouterr().err
    assert read_attr(root, "dgpu_disable") == "0"           # so the next start has the GPU


@pytest.mark.parametrize("case", ["normal", "xg mobile", "off the bus", "driver runs it", "supergfxd", "amd", "no attr"])
def test_boot_leaves_everything_else_alone(helper, x16, monkeypatch, case):
    root, m = x16
    left_in_eco(root)
    pci = root / "sys/bus/pci/devices"
    if case == "normal":
        attr(root, "dgpu_disable", "0")
    elif case == "xg mobile":
        attr(root, "egpu_enable", "1")
    elif case == "off the bus":
        for f in ("0000:01:00.0", "0000:01:00.1"):
            (pci / f).unlink()
    elif case == "driver runs it":
        (pci / "0000:01:00.0/driver").symlink_to(root / "drivers/nvidia")
    elif case == "supergfxd":
        m.answers["systemctl -q is-enabled supergfxd.service"] = ""
    elif case == "amd":
        for f in ("0000:01:00.0", "0000:01:00.1"):
            (pci / f / "vendor").write_text("0x1002\n")
    elif case == "no attr":
        import shutil
        shutil.rmtree(root / ATTR / "dgpu_disable")
    monkeypatch.setattr(helper, "_write_sys", lambda p, v: pytest.fail(f"wrote {v} to {p}"))
    boot(helper, monkeypatch)


def test_restore_does_nothing_while_the_firmware_has_the_gpu_off(helper, x16, monkeypatch, capsys):
    """The boot unit failed with 'NVML init failed' on a GPU without power."""
    root, _m = x16
    left_in_eco(root)
    monkeypatch.setattr(helper.os, "geteuid", lambda: 0)
    monkeypatch.setattr(helper, "load_state", lambda: {"core": 100, "clock_limit": 2000})
    monkeypatch.setattr(helper, "nvml", lambda: pytest.fail("NVML used"))
    helper.main(["restore"])
    assert "powered off" in capsys.readouterr().out


def test_the_boot_unit_runs_before_the_boot_waits_for_the_driver():
    unit = (ROOT / "packaging/ghelper-linux-dgpu-on.service").read_text()
    before = " ".join(line for line in unit.splitlines() if line.startswith("Before="))
    assert "drm-module-load.target" in before and "display-manager.service" in before
    assert "DefaultDependencies=no" in unit and "ghelper-linux-helper dgpu-boot" in unit
    assert "RemainAfterExit=yes" in unit
    assert "ghelper-linux-dgpu-on.service" in (ROOT / "install.sh").read_text()
