"""Sensors / PCI discovery / sysfs / gfx against fake sysfs trees (tests/fixtures/sysfs/<model>)."""
import os
import subprocess
from pathlib import Path
from unittest import mock

import pytest

from ghelper_linux import sysfs
from ghelper_linux.backend import gfx, nvgpu, pci, sensors

FIX = Path(__file__).parent / "fixtures" / "sysfs"
MODELS = ["gu605cw", "amd_ga403", "ally_rc71l", "tuf_fa507"]


@pytest.fixture
def model(monkeypatch):
    def use(name):
        monkeypatch.setattr(sysfs, "ROOT", str(FIX / name))
    return use


def test_sysfs_p_and_read(model):
    model("gu605cw")
    assert sysfs.p("/sys/x") == str(FIX / "gu605cw") + "/sys/x"
    assert sysfs.read("/sys/class/power_supply/ACAD/type") == "Mains"
    assert sysfs.read_int("/sys/bus/pci/devices/0000:01:00.0/class") == 0x030000
    assert sysfs.read("/nope", "d") == "d"
    assert "/sys/class/hwmon/hwmon6" in sysfs.glob("/sys/class/hwmon/hwmon*")


def test_sysfs_write_fake_root(model, tmp_path, monkeypatch):
    monkeypatch.setattr(sysfs, "ROOT", str(tmp_path))
    f = tmp_path / "sys" / "x"
    f.parent.mkdir()
    f.write_text("1")
    sysfs.write("/sys/x", 5)
    assert f.read_text() == "5"
    with pytest.raises(sysfs.SysfsError):  # missing file, helper disabled under a fake root
        sysfs.write("/sys/missing", 1)


def test_sysfs_write_escalates_to_helper(monkeypatch):
    monkeypatch.setattr(sysfs, "ROOT", "")
    with mock.patch.object(sysfs, "run_helper") as rh, mock.patch("os.access", return_value=False):
        sysfs.write("/sys/firmware/acpi/platform_profile", "quiet")
    rh.assert_called_once_with("write", "/sys/firmware/acpi/platform_profile", "quiet")


def test_helper_missing_raises(monkeypatch):
    monkeypatch.setattr(sysfs, "ROOT", "")
    monkeypatch.setattr(sysfs, "HELPER", "/nonexistent/helper")
    with pytest.raises(sysfs.SysfsError):
        sysfs.run_helper("serial")


@pytest.mark.parametrize("name,dgpu,vendor,igpu", [
    ("gu605cw", "0000:01:00.0", pci.NVIDIA, "0000:00:02.0"),
    ("amd_ga403", "0000:01:00.0", pci.NVIDIA, "0000:65:00.0"),
    ("ally_rc71l", None, None, "0000:64:00.0"),
    ("tuf_fa507", "0000:03:00.0", pci.AMD, "0000:07:00.0"),
])
def test_pci(model, name, dgpu, vendor, igpu):
    model(name)
    d = pci.dgpu()
    assert (d.bdf if d else None) == dgpu
    if d:
        assert d.vendor == vendor and not d.integrated and d.render_node.startswith("/dev/dri/renderD")
    assert pci.igpu().bdf == igpu


def test_pci_details(model):
    model("gu605cw")
    g = pci.dgpu()
    assert (g.card, g.render, g.bus_id, g.runtime_status) == ("card0", "renderD129", "00000000:01:00.0", "active")
    assert pci.nvidia().bdf == "0000:01:00.0"
    assert pci.igpu().render_node == "/dev/dri/renderD128"
    assert len(pci.gpus()) == 2  # audio device class 0x04 ignored


def test_gpu_present_follows_pci(model, tmp_path, monkeypatch):
    model("gu605cw")
    assert nvgpu.gpu_present()
    model("ally_rc71l")
    assert not nvgpu.gpu_present()
    monkeypatch.setattr(sysfs, "ROOT", str(tmp_path))  # empty bus (Eco: dGPU removed)
    assert pci.gpus() == [] and pci.dgpu() is None


@pytest.mark.parametrize("name,cpu", [("gu605cw", 61), ("amd_ga403", 66), ("ally_rc71l", 58), ("tuf_fa507", 71)])
def test_cpu_temp(model, name, cpu):
    model(name)
    assert sensors.cpu_temp_c() == cpu


def test_cpu_temp_fallbacks(tmp_path, monkeypatch):
    monkeypatch.setattr(sysfs, "ROOT", str(tmp_path))
    assert sensors.cpu_temp_c() is None
    z = tmp_path / "sys/class/thermal/thermal_zone3"
    z.mkdir(parents=True)
    (z / "type").write_text("x86_pkg_temp\n")
    (z / "temp").write_text("55000\n")
    assert sensors.cpu_temp_c() == 55
    h = tmp_path / "sys/class/hwmon/hwmon0"
    h.mkdir(parents=True)
    (h / "name").write_text("acpitz\n")
    (h / "temp1_input").write_text("49000\n")
    assert sensors.cpu_temp_c() == 49  # acpitz wins over the thermal zone
    k = tmp_path / "sys/class/hwmon/hwmon1"
    k.mkdir()
    (k / "name").write_text("k10temp\n")
    (k / "temp2_label").write_text("Tdie\n")
    (k / "temp2_input").write_text("60000\n")
    assert sensors.cpu_temp_c() == 60  # k10temp Tdie when no Tctl, beats acpitz


def test_fans(model):
    model("gu605cw")
    assert sensors.fans() == {"cpu_fan": 2400, "gpu_fan": 2600}
    model("amd_ga403")
    assert sensors.fans()["mid_fan"] == 2900 and len(sensors.fans()) == 3


def test_ac_and_battery(model):
    model("gu605cw")
    assert sensors.ac_online() and not sensors.usb_c_power()
    assert [b.rsplit("/", 1)[1] for b in sensors.batteries()] == ["BAT1"]
    model("amd_ga403")
    assert not sensors.ac_online()
    model("ally_rc71l")  # only a USB-C source online; the gamepad battery (scope=Device) is not the laptop battery
    assert sensors.ac_online() and sensors.usb_c_power()
    assert [b.rsplit("/", 1)[1] for b in sensors.batteries()] == ["BAT0"]


def test_no_battery_desktop(tmp_path, monkeypatch):
    monkeypatch.setattr(sysfs, "ROOT", str(tmp_path))
    s = sensors.Sensors().read()
    assert s.has_battery is False and s.on_battery is False


def test_battery_watts(model):
    model("amd_ga403")  # power_now preferred, sign from status
    assert sensors.battery_watts("/sys/class/power_supply/BAT0", "Discharging") == pytest.approx(-23.1)
    model("gu605cw")  # no power_now, current_now == 0
    assert sensors.battery_watts("/sys/class/power_supply/BAT1", "Full") is None
    model("ally_rc71l")  # current * voltage
    assert sensors.battery_watts("/sys/class/power_supply/BAT0", "Charging") == pytest.approx(15.6)


def test_snapshot_amd_dgpu(model):
    model("tuf_fa507")
    s = sensors.Sensors().read()
    assert (s.gpu_temp, s.gpu_power_w, s.gpu_usage) == (58, 42.0, 71)
    assert s.on_battery is False and s.ac_online and s.battery_pct == 88
    assert s.cpu_fan_rpm == 2900 and s.gpu_fan_rpm == 3000 and s.mid_fan_rpm is None


def test_snapshot_amd_igpu_fallback(model):
    model("ally_rc71l")
    s = sensors.Sensors().read()
    assert (s.gpu_temp, s.gpu_power_w, s.gpu_usage) == (52, 9.0, 33)
    assert s.usb_c and not s.on_battery


def test_amd_uma_igpu_flagged_as_igpu(tmp_path, monkeypatch):
    """AMD APU without boot_vga (class 0x038000, bus != 00) is an iGPU via sysfs `uma`, labelled iGPU in UI/tray."""
    from ghelper_linux import tray
    dev = tmp_path / "sys/bus/pci/devices/0000:65:00.0"
    (dev / "uma").mkdir(parents=True)
    (dev / "hwmon/hwmon1").mkdir(parents=True)
    (dev / "class").write_text("0x038000\n")
    (dev / "vendor").write_text("0x1002\n")
    (dev / "hwmon/hwmon1/temp1_input").write_text("43000\n")
    monkeypatch.setattr("ghelper_linux.sysfs.ROOT", str(tmp_path))

    assert pci.dgpu() is None and pci.igpu() is not None and pci.igpu().bdf == "0000:65:00.0"
    r = sensors.gpu_reading()
    assert r.temp == 43 and r.igpu is True
    snap = sensors.Sensors().read(r)
    assert snap.gpu_is_igpu is True
    assert "iGPU: 43°C" in tray.tooltip("Silent", "eco", snap)


def test_suspended_nvidia_not_woken(model):
    model("amd_ga403")  # NVIDIA dGPU runtime-suspended
    with mock.patch.object(sensors, "_nvidia", side_effect=AssertionError("woke dGPU")):
        s = sensors.Sensors().read()
    assert s.gpu_temp is None and s.on_battery is True and s.battery_w == pytest.approx(-23.1)
    assert s.fans["mid_fan"] == 2900 and s.mid_fan_rpm == 2900


def test_active_nvidia_uses_nvml(model):
    model("gu605cw")
    fake = sensors.GpuReading(70, 55.0, 9)
    with mock.patch.object(sensors, "_nvidia", return_value=fake) as n:
        s = sensors.Sensors().read()
    assert n.call_args[0][0].bdf == "0000:01:00.0"
    assert (s.gpu_temp, s.gpu_power_w, s.gpu_usage) == (70, 55.0, 9)


def test_fan_pct_overridable():
    assert sensors.Snapshot.pct(3400) == 50
    assert sensors.Snapshot.pct(3000, 6000) == 50
    assert sensors.Snapshot.pct(None) is None
    sensors.set_fan_max_rpm(5000)
    try:
        assert sensors.Snapshot.pct(2500) == 50
    finally:
        sensors.set_fan_max_rpm(None)
    assert sensors.FAN_MAX_RPM == 6800


def test_nvml_selects_by_bus_id(model):
    from ghelper_linux.backend import nvml
    model("gu605cw")
    calls = []

    class Lib:
        def __getattr__(self, name):
            def f(*a):
                calls.append((name, a))
                return 0
            return f

    with mock.patch("ctypes.CDLL", return_value=Lib()):
        nvml.Nvml()
    names = [c[0] for c in calls]
    assert "nvmlDeviceGetHandleByPciBusId_v2" in names and "nvmlDeviceGetHandleByIndex_v2" not in names
    assert [c for c in calls if c[0] == "nvmlDeviceGetHandleByPciBusId_v2"][0][1][0].value == b"00000000:01:00.0"


# ---------------------------------------------------------------- gfx
def test_gfx_only_gfxerror_escapes(monkeypatch):
    # no cardwired and no firmware GPU switches: every call must raise GfxError only
    monkeypatch.setattr(gfx, "_attr", lambda n: None)
    for fn in (gfx.supported, gfx.mode, gfx.pending_mode, gfx.pending_action, lambda: gfx.set_mode("eco")):
        with pytest.raises(gfx.GfxError):
            fn()
    ok, why = gfx.available()
    assert not ok and "cardwire" in why
    with pytest.raises(gfx.GfxError):
        gfx.set_mode("bogus")


def _fake_proc(root, pid, comm, targets):
    d = root / "proc" / str(pid)
    (d / "fd").mkdir(parents=True)
    (d / "comm").write_text(comm + "\n")
    for i, t in enumerate(targets):
        os.symlink(t, d / "fd" / str(i))


def test_gpu_processes_dri_render_node(model, tmp_path, monkeypatch):
    # fake root = copy of nothing: reuse the fixture's PCI data via a second root is awkward, so build proc
    # under the fixture-independent tmp root and point pci at the fixture through mocks.
    monkeypatch.setattr(sysfs, "ROOT", str(tmp_path))
    node = pci.GPU("0000:03:00.0", pci.AMD, False, False, "active", "card0", "renderD129")
    P = 9_000_000     # above the kernel's pid_max: never this test's own pid, which gpu_processes skips
    _fake_proc(tmp_path, P+1, "game", ["/dev/dri/renderD129"])
    _fake_proc(tmp_path, P+2, "other", ["/dev/dri/renderD128"])
    _fake_proc(tmp_path, P+3, "cuda-app", ["/dev/nvidia0"])
    _fake_proc(tmp_path, P+4, "kwin_wayland", ["/dev/dri/renderD129"])
    _fake_proc(tmp_path, P+5, "Xwayland", ["/dev/nvidiactl"])     # compositors may hold /dev/nvidia* too
    with mock.patch.object(pci, "dgpu", return_value=node):
        got = dict(gfx.gpu_processes())
    assert got == {P+1: "game", P+3: "cuda-app"}


def test_gpu_processes_cut_utf8_name_and_card_node(model, tmp_path, monkeypatch):
    monkeypatch.setattr(sysfs, "ROOT", str(tmp_path))
    node = pci.GPU("0000:03:00.0", pci.AMD, False, False, "active", "card0", "renderD129")
    P = 9_000_100
    _fake_proc(tmp_path, P+1, "x", ["/dev/dri/card0"])        # the dGPU's card node counts too (as in the helper)
    (tmp_path / f"proc/{P+1}/comm").write_bytes("КиберПанк.exe".encode()[:15] + b"\n")
    with mock.patch.object(pci, "dgpu", return_value=node):
        got = dict(gfx.gpu_processes())
    assert list(got) == [P+1] and got[P+1].startswith("КиберПа")




def _cw_root(tmp_path, monkeypatch, cw_mode=1, avail=(0, 1, 3), flag="0"):
    att = tmp_path / "sys/class/firmware-attributes/asus-armoury/attributes"
    for name, val in (("dgpu_disable", "0"), ("gpu_mux_mode", "1")):
        (att / name).mkdir(parents=True)
        (att / name / "current_value").write_text(val + "\n")
    (att / "pending_reboot").write_text(flag + "\n")
    monkeypatch.setattr(sysfs, "ROOT", str(tmp_path))
    monkeypatch.setattr(gfx, "gpu_processes", lambda: [])
    state = {"mode": cw_mode}
    monkeypatch.setattr(gfx, "_cardwire", lambda method=None: list(avail) if method else state["mode"])
    gfx._pending.clear()
    return att, state


def test_gfx_cardwire_switches_without_a_reboot(tmp_path, monkeypatch):
    """cardwired: Eco/Standard live through `cardwire set`, Ultimate stays the firmware MUX."""
    _att, state = _cw_root(tmp_path, monkeypatch)
    calls = []

    def run(cmd, **_kw):
        calls.append(cmd)
        state["mode"] = {"integrated": 0, "hybrid": 1}[cmd[-1]]
        return subprocess.CompletedProcess(cmd, 0, "", "")
    monkeypatch.setattr(subprocess, "run", run)
    assert gfx.backend() == "cardwire" and gfx.supported() == ["eco", "standard", "ultimate"]
    assert gfx.mode() == "standard"
    assert gfx.set_mode("eco") == "nothing" and calls == [["cardwire", "set", "integrated"]]
    assert gfx.mode() == "eco" and gfx.pending_action() == "nothing"
    assert gfx.set_mode("standard") == "nothing" and calls[-1] == ["cardwire", "set", "hybrid"]
    state["mode"] = 3
    assert gfx.mode() == "standard"                         # smart: the dGPU on demand
    assert gfx.set_mode("ultimate") == "reboot" and gfx.pending_action() == "reboot"
    gfx._pending.clear()


def test_gfx_cardwire_switches_eco_while_apps_use_the_dgpu(tmp_path, monkeypatch):
    """cardwire blocks the dGPU first; the GPU panel stops the apps after, so a restarted GPU process (Chrome)
    lands on the iGPU instead of grabbing the dGPU again."""
    _att, state = _cw_root(tmp_path, monkeypatch)
    monkeypatch.setattr(gfx, "gpu_processes", lambda: [(1, "chrome")])
    calls = []

    def run(cmd, **_kw):
        calls.append(cmd)
        state["mode"] = {"integrated": gfx.CW_INTEGRATED, "hybrid": gfx.CW_HYBRID, "smart": gfx.CW_SMART}[cmd[2]]
        return subprocess.CompletedProcess(cmd, 0, "", "")
    monkeypatch.setattr(subprocess, "run", run)
    assert gfx.set_mode("eco") == "nothing"
    assert ["cardwire", "set", "integrated"] in calls


def test_gfx_cardwire_switch_that_did_not_happen_is_an_error(tmp_path, monkeypatch):
    """Issue #3: `cardwire set` exited 0 but the mode stayed: say so instead of showing the new mode."""
    _cw_root(tmp_path, monkeypatch)                     # stays Hybrid whatever is set
    monkeypatch.setattr(gfx, "CW_CONFIRM_TRIES", 2)
    monkeypatch.setattr(gfx.time, "sleep", lambda s: None)
    monkeypatch.setattr(subprocess, "run", lambda cmd, **_kw: subprocess.CompletedProcess(cmd, 0, "", ""))
    with pytest.raises(gfx.GfxError, match="cardwire accepted the switch to Integrated, but it is still in Hybrid mode"):
        gfx.set_mode("eco")


def test_gfx_stale_pending_reboot_flag_is_not_a_pending_reboot(tmp_path, monkeypatch):
    """asus-armoury's pending_reboot stays 1 after XG Mobile switches (GV601RE): Optimized must keep switching."""
    _cw_root(tmp_path, monkeypatch, flag="1")
    assert gfx.pending_action() == "nothing"






def test_gfx_cardwire_with_integrated_stays_on_cardwire(tmp_path, monkeypatch):
    _cw_root(tmp_path, monkeypatch, avail=(0, 1, 3))
    assert gfx.backend() == "cardwire"


@pytest.mark.parametrize("name", ["tuf_fa507", "ally_rc71l", "amd_ga403", "gu605cw"])
def test_cheap_battery_readers_match_the_snapshot_without_touching_the_gpu(model, name):
    """on_battery()/battery_pct() answer what Sensors().read() does, without the ~25 ms NVML read."""
    model(name)
    s = sensors.Sensors().read()
    with mock.patch.object(sensors, "gpu_reading", side_effect=AssertionError("GPU read")):
        assert sensors.on_battery() == s.on_battery
        assert sensors.battery_pct() == s.battery_pct


def test_cheap_battery_readers_on_a_desktop(tmp_path, monkeypatch):
    monkeypatch.setattr(sysfs, "ROOT", str(tmp_path))
    assert sensors.on_battery() is False and sensors.battery_pct() is None


def test_gpu_processes_skip_shared_nvidia_nodes_unless_asked(model, tmp_path, monkeypatch):
    monkeypatch.setattr(sysfs, "ROOT", str(tmp_path))
    node = pci.GPU("0000:01:00.0", pci.NVIDIA, False, False, "active", "card0", "renderD129")
    P = 9_000_200
    _fake_proc(tmp_path, P+1, "chrome", ["/dev/nvidiactl", "/dev/dri/renderD128"])   # renders on the iGPU
    _fake_proc(tmp_path, P+2, "game", ["/dev/nvidiactl", "/dev/nvidia0"])
    with mock.patch.object(pci, "dgpu", return_value=node):
        assert dict(gfx.gpu_processes()) == {P+2: "game"}
        assert dict(gfx.gpu_processes(shared=True)) == {P+1: "chrome", P+2: "game"}


def test_gpu_is_read_once_a_minute_while_the_window_is_hidden(monkeypatch):
    from types import SimpleNamespace

    from ghelper_linux import events
    reads, bat = [], [False]
    monkeypatch.setattr(sensors, "gpu_reading", lambda: reads.append(1) or sensors.GpuReading(temp=50))
    monkeypatch.setattr(sensors, "on_battery", lambda: bat[0])
    ms = [2000]
    ev = SimpleNamespace(timer=SimpleNamespace(interval=lambda: ms[0]), _gpu=None, _gpu_at=-1e9,
                         HIDDEN_MS=events.Events.HIDDEN_MS, HIDDEN_GPU_S=events.Events.HIDDEN_GPU_S)
    read = lambda: events.Events._gpu_reading(ev)                  # noqa: E731
    read(), read()
    assert len(reads) == 2                                         # window open: every time
    ms[0] = 10000
    assert read().temp == 50 and len(reads) == 2                   # hidden: the last reading
    ev._gpu_at -= 61
    read()
    assert len(reads) == 3
    bat[0] = True
    ev._gpu_at -= 61
    assert read().temp is None and len(reads) == 3                 # on battery: leave the GPU asleep
