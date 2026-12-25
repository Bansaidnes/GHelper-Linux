"""Bugs found by reading through all the code (December 2026), one test each."""
import importlib.util
import json
import os
import subprocess
import sys
from importlib.machinery import SourceFileLoader
from types import SimpleNamespace as NS

import pytest

from ghelper_linux import cli_ops, config, hotkeys, status, sysfs
from ghelper_linux.backend import battery, gfx, gpu_switch, pci, power, sensors, winconfig
from ghelper_linux.backend import input as inp
from ghelper_linux.desktop import wlroots
from ghelper_linux.desktop.base import DisplayError

from .test_perf import ctl  # noqa: F401 - fixture
from .test_shell import ROOT, sim


# ------------------------------------------------------------------ hotkeys, modes, backlight
def test_the_refresh_rate_hotkey_is_not_upstreams_screen_off():
    assert "screen" not in hotkeys.UPSTREAM_IDS


class Backlight:
    path = "x"

    def __init__(self):
        self.level, self.log = 2, []

    def brightness(self):
        return self.level

    def set_brightness(self, v):
        self.level = v
        self.log.append(v)


def test_backlight_comes_back_when_timeout_and_lid_overlap(ctl):  # noqa: F811
    c = ctl()
    c.aura = Backlight()
    c.kbd_off("idle")
    c.kbd_off("lid")                    # used to save the 0 of the timeout as the level to go back to
    c.kbd_on("lid")
    assert c.aura.level == 0            # still timed out
    c.set_kbd_brightness(3)             # e.g. the charger's level: waits
    assert c.aura.level == 0
    c.kbd_on("idle")
    assert c.aura.level == 3


def test_cpu_boost_off_in_one_mode_stays_there(ctl, monkeypatch):  # noqa: F811
    c = ctl()
    got = []
    monkeypatch.setattr(c, "set_cpu_boost", got.append)
    c.apply_os_settings("turbo")
    assert got == []                    # nobody uses it: never touched
    config.mode_cfg(c.cfg, "silent")["cpu_boost"] = 0
    c.apply_os_settings("silent")
    c.apply_os_settings("turbo")
    assert got == [False, True]


def test_a_custom_modes_power_mode_leaves_the_built_in_one_alone(ctl):  # noqa: F811
    c = ctl(backend="asusd")
    epp = {"turbo": 1}
    c.platform.epp = lambda m: epp[m]
    c.platform.set_epp = lambda m, v: epp.__setitem__(m, v)
    config.mode_cfg(c.cfg, "custom3")["base"] = "turbo"
    c.set_mode_epp("custom3", 4)
    assert epp["turbo"] == 4
    c.apply_os_settings("turbo")
    assert epp["turbo"] == 1
    c.apply_os_settings("custom3")
    assert epp["turbo"] == 4
    c.set_mode_epp("turbo", 2)          # picked for Turbo itself: that's its own now
    c.apply_os_settings("turbo")
    assert epp["turbo"] == 2


def test_removing_a_mode_resets_its_gpu_clocks_once(ctl, monkeypatch):  # noqa: F811
    from ghelper_linux import controller
    c = ctl()
    monkeypatch.setattr(controller.nvgpu, "gpu_present", lambda: True)
    got = []
    monkeypatch.setattr(controller.nvgpu, "apply_offsets", lambda a, b: got.append((a, b)))
    monkeypatch.setattr(controller.nvgpu, "set_clock_limit", lambda v: got.append(v))
    config.mode_cfg(c.cfg, "custom3").update(base="turbo", gpu_core=150, gpu_clock_limit=1800)
    monkeypatch.setattr(c, "set_mode", lambda *a, **k: None)
    c.remove_mode("custom3")
    c.apply_gpu_clocks("balanced")
    c.apply_gpu_clocks("balanced")
    assert got == [(0, 0), 0]


@pytest.mark.parametrize("battery,reads", [(True, 0), (False, 1)])
def test_status_on_battery_does_not_wake_the_gpu(ctl, monkeypatch, battery, reads):  # noqa: F811
    asked = []
    monkeypatch.setattr(sensors, "on_battery", lambda: battery)
    monkeypatch.setattr(sensors, "gpu_reading", lambda: asked.append(1) or sensors.GpuReading())
    c = ctl()
    c.platform.charge_limit = lambda: 80
    status.collect(c)
    assert len(asked) == reads


# ------------------------------------------------------------------ GPU
class SwitchCtl:
    def __init__(self, cfg, fail=None):
        self.cfg, self.fail = cfg, fail

    def save(self):
        pass


def test_monitors_that_did_not_come_back_are_tried_again(monkeypatch):
    from ghelper_linux import desktop

    def enable(name, on):
        if name == "DP-1":
            raise DisplayError("not listed yet")
    monkeypatch.setattr(desktop, "get", lambda: NS(set_output_enabled=enable))
    c = SwitchCtl({"eco_outputs_off": ["DP-1", "HDMI-A-1"]})
    gpu_switch.outputs_on(c)
    assert c.cfg["eco_outputs_off"] == ["DP-1"] and gpu_switch.outputs_waiting(c)


def test_the_laptops_own_panel_is_not_a_monitor_on_the_dgpu(tmp_path, monkeypatch):
    monkeypatch.setattr(sysfs, "ROOT", str(tmp_path))
    for name in ("card1-eDP-1", "card1-HDMI-A-1"):
        d = tmp_path / "sys/class/drm" / name
        d.mkdir(parents=True)
        (d / "status").write_text("connected\n")
    monkeypatch.setattr(pci, "dgpu", lambda: NS(card="card1"))
    assert gpu_switch.dgpu_displays() == ["HDMI-A-1"]


def test_optimized_leaves_ultimate_alone(monkeypatch):
    monkeypatch.setattr(gfx, "mode", lambda: "ultimate")
    assert "Ultimate" in gpu_switch.auto_skip_reason()


def gpu_tree(root, gpus, mux):
    for bdf, (vendor, boot, vram) in gpus.items():
        d = root / "sys/bus/pci/devices" / bdf
        d.mkdir(parents=True)
        (d / "class").write_text("0x030000")
        (d / "vendor").write_text(vendor)
        (d / "boot_vga").write_text(boot)
        if vram:
            (d / "mem_info_vram_total").write_text(str(vram))
    d = root / "sys/devices/platform/asus-nb-wmi"
    d.mkdir(parents=True)
    (d / "gpu_mux_mode").write_text(mux)


@pytest.mark.parametrize("gpus,mux,dgpu", [
    ({"0000:01:00.0": ("0x10de", "1", 0), "0000:65:00.0": ("0x1002", "0", 0)}, "0", "0000:01:00.0"),
    ({"0000:03:00.0": ("0x1002", "1", 8 << 30), "0000:65:00.0": ("0x1002", "0", 1 << 29)}, "0", "0000:03:00.0"),
    ({"0000:03:00.0": ("0x1002", "0", 8 << 30), "0000:65:00.0": ("0x1002", "1", 1 << 29)}, "1", "0000:03:00.0"),
    ({"0000:03:00.0": ("0x1002", "0", 8 << 30), "0000:65:00.0": ("0x1002", "1", 1 << 29)}, "0", "0000:03:00.0"),
])
def test_which_gpu_is_the_discrete_one(tmp_path, monkeypatch, gpus, mux, dgpu):
    monkeypatch.setattr(sysfs, "ROOT", str(tmp_path))
    gpu_tree(tmp_path, gpus, mux)
    assert pci.dgpu().bdf == dgpu


def test_gpu_temperature_without_a_power_reading(monkeypatch):
    from ghelper_linux.backend import nvml

    class Card:
        def __init__(self, bus_id):
            pass

        def temperature(self):
            return 55

        def power_w(self):
            raise RuntimeError("not supported")

        def utilization(self):
            return 7

        def close(self):
            pass
    monkeypatch.setattr(nvml, "Nvml", Card)
    r = sensors._nvidia(NS(bus_id="x"))
    assert (r.temp, r.power_w, r.usage) == (55, None, 7)


# ------------------------------------------------------------------ smaller backends
def test_key_names_that_look_like_hex():
    assert inp.parse_combo("f5") == inp.parse_combo("F5") and len(inp.parse_combo("f5")) == 1
    assert inp.parse_combo("d") == inp.parse_combo("D") and len(inp.parse_combo("d")) == 1


def test_windows_import_keeps_gpu_power():
    assert winconfig.custom_modes({"mode_name_3": "x", "gpu_power_3": 0})[3]["limits"] == {"nv_tgp_raw": 0}


def test_full_charge_remembers_a_limit_set_elsewhere():
    log = []
    p = NS(charge_limit=lambda: 80, full_charge_once=lambda: None, set_charge_limit=log.append)
    c = NS(cfg={}, platform=p, save=lambda: None, model=NS(snap_charge_limit=lambda v: v))
    f = battery.FullCharge(c)
    f.toggle()
    f.toggle()
    assert log == [80]


def test_overlay_from_the_command_line_without_the_app():
    code = ("import os\nfrom ghelper_linux.simulate import setup_env\nsetup_env('gu605cw')\n"
            "from ghelper_linux.controller import Controller\nfrom ghelper_linux import cli_ops\n"
            "c = Controller()\nprint(cli_ops.run_ops(c, [('overlay', 'on')]), c.cfg['overlay'])\n")
    r = subprocess.run([sys.executable, "-c", code], env={**os.environ, "PYTHONPATH": ROOT}, capture_output=True,
                       text=True, timeout=60)
    assert r.returncode == 0 and "['overlay on'] 1" in r.stdout, r.stderr[-800:]
    assert cli_ops and power


# ------------------------------------------------------------------ Hyprland
@pytest.mark.parametrize("lua", [True, False])
def test_hyprland_rate_keeps_rotation_and_depth(monkeypatch, lua):
    calls = []

    def run(argv, **kw):
        calls.append(argv)
        if argv[1] == "eval" and not lua:
            return "eval is only supported with the lua config manager"
        return "ok"
    monkeypatch.setattr(wlroots, "run", run)
    info = {"name": "eDP-1", "x": 0, "y": 0, "scale": 1.5, "transform": 1, "ten_bit": True}
    wlroots.Wlroots._hypr_monitor(info, "2560x1600@60.00")
    assert calls[0] == ["hyprctl", "eval", 'hl.monitor({ output = "eDP-1", mode = "2560x1600@60.00", '
                        'position = "0x0", scale = 1.5, transform = 1, bitdepth = 10 })']
    assert calls[1:] == ([] if lua else [["hyprctl", "keyword", "monitor",
                                          "eDP-1,2560x1600@60.00,0x0,1.5,transform,1,bitdepth,10"]])


# ------------------------------------------------------------------ root helper
@pytest.fixture
def helper():
    loader = SourceFileLoader("ghelper_helper_rev", os.path.join(ROOT, "helper", "ghelper-linux-helper"))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("ghelper_helper_rev", loader))
    loader.exec_module(mod)
    return mod


def nvml(helper, monkeypatch, mem_rc=0):
    done = []

    class Lib:
        def nvmlDeviceGetClockOffsets(self, dev, ref):
            o = ref._obj
            if o.type == helper.MEM and mem_rc:
                return mem_rc
            o.minClockOffsetMHz, o.maxClockOffsetMHz = -500, 500
            return 0

        def nvmlDeviceSetClockOffsets(self, dev, ref):
            done.append((ref._obj.type, ref._obj.clockOffsetMHz))
            return 0

        def nvmlShutdown(self):
            pass
    monkeypatch.setattr(helper, "nvml", lambda: (Lib(), None))
    return done


def test_helper_sets_both_offsets_or_none(helper, monkeypatch):
    done = nvml(helper, monkeypatch)
    with pytest.raises(SystemExit):
        helper.set_offsets(100, 5000)
    assert done == []
    helper.set_offsets(100, 200)
    assert done == [(helper.GRAPHICS, 100), (helper.MEM, 200)]


def test_helper_core_offset_without_memory_support(helper, monkeypatch):
    done = nvml(helper, monkeypatch, mem_rc=3)
    helper.set_offsets(100, 0)
    assert done == [(helper.GRAPHICS, 100)]


def test_helper_restores_the_clock_limit_when_the_offsets_fail(helper, monkeypatch):
    limits = []
    monkeypatch.setattr(helper, "load_state", lambda: {"core": 100, "clock_limit": 1800})
    monkeypatch.setattr(helper, "find_nvidia_bdf", lambda: "0000:01:00.0")
    monkeypatch.setattr(helper, "set_offsets", lambda *a: helper.die("no"))
    monkeypatch.setattr(helper, "set_clock_limit", limits.append)
    monkeypatch.setattr(helper.os, "geteuid", lambda: 0)
    with pytest.raises(SystemExit):
        helper.main(["restore"])
    assert limits == [1800]


# ------------------------------------------------------------------ installer
def test_an_update_keeps_autostart_off(tmp_path):
    home, stubs = tmp_path / "home", tmp_path / "stubs"
    home.mkdir()
    stubs.mkdir()
    log = tmp_path / "log"
    for tool in ("systemctl", "kwriteconfig6", "kbuildsycoca6", "update-desktop-database", "gsettings", "make"):
        (stubs / tool).write_text(f'#!/bin/sh\necho "{tool} $*" >> "{log}"\nexit 0\n')
        (stubs / tool).chmod(0o755)
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("DBUS_", "XDG_", "KDE", "DESKTOP_SESSION", "WAYLAND", "DISPLAY"))}
    env.update(HOME=str(home), PATH=f"{stubs}:{os.environ['PATH']}", XDG_CONFIG_HOME=str(home / "conf"),
               DBUS_SESSION_BUS_ADDRESS="unix:path=/nonexistent", QT_QPA_PLATFORM="offscreen",
               GHELPER_PYTHON=sys.executable)
    auto = home / "conf/autostart/ghelper-linux.desktop"

    def install():
        log.write_text("")
        r = subprocess.run(["bash", os.path.join(ROOT, "install.sh"), "--user"], env=env, capture_output=True,
                           text=True, timeout=120)
        assert r.returncode == 0, r.stderr + r.stdout
        return log.read_text()
    first = install()
    assert auto.exists() and "enable ghelper-linux-charge" in first and "kwriteconfig6" in first
    auto.unlink()                       # Run on Startup turned off, a shortcut changed
    again = install()
    assert not auto.exists() and "enable ghelper-linux-charge" not in again and "kwriteconfig6" not in again


# ------------------------------------------------------------------ windows
def test_fans_window_fixes():
    out = json.loads(sim("gu605cw", """
        import json, time
        from PySide6.QtCore import Qt, QEvent, QPoint, QPointF
        from PySide6.QtGui import QWheelEvent
        from PySide6.QtTest import QTest
        from ghelper_linux import config
        from ghelper_linux.ui.fans import FansWindow
        ctl._apply_mode = lambda *a, **k: None
        config.mode_cfg(ctl.cfg, ctl.mode())["gpu_memory"] = 1000
        w = FansWindow(ctl); w.show()
        out = {"memory": w.row_mem.value()}
        order = []
        ctl.auto_fans = lambda m, force=False: order.append("fans")
        ctl.auto_power = lambda m: order.append("power")
        mc = config.mode_cfg(ctl.cfg, w.mode)
        mc["auto_apply"] = mc["auto_apply_power"] = False
        key = w.cpu_keys[0]
        row = w.cpu_rows[key]
        w.limit_changed(key, row.value())        # both boxes were off: the curve goes first
        end = time.monotonic() + 5
        while len(order) < 2 and time.monotonic() < end:
            app.processEvents(); time.sleep(0.01)
        out["order"] = list(order)
        got = []
        row.released.connect(got.append)
        before = row.value()
        def wheel():
            app.sendEvent(row.s, QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, -120),
                                             Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False))
        row.s.clearFocus(); wheel()
        out["wheel"] = row.value() == before
        QTest.keyClick(row.s, Qt.Key_Left); QTest.qWait(600)
        out["key"] = got == [row.value()] and row.value() != before
        w._calib_controls(False)
        out["locked"] = [row.isEnabled(), w.check_power.isEnabled()]
        w._calib_controls(True)
        out["unlocked"] = [row.isEnabled(), w.check_power.isEnabled()]
        w.rename_toggle()
        out["completer"] = w.combo_mode.completer() is None
        print(json.dumps(out))
    """).splitlines()[-1])
    assert out == {"memory": 1000, "order": ["fans", "power"], "wheel": True, "key": True, "locked": [False, False],
                   "unlocked": [True, True], "completer": True}


def test_opening_the_mouse_window_writes_nothing():
    out = sim("gu605cw_mice", """
        from PySide6.QtTest import QTest
        from ghelper_linux.ui import peripherals as ui
        ui.provider(ctl).scan()
        sent = []
        ui.MouseWindow.io = lambda self, fn: None if self.loading else sent.append(fn)
        for m in ui.provider(ctl).snapshot():
            w = ui.MouseWindow(ctl, m); w.show(); w.visualize(); QTest.qWait(500)
            w.close()
        print(len(ui.provider(ctl).snapshot()), len(sent))
    """).split()
    assert int(out[-2]) >= 1 and out[-1] == "0"


def test_charge_limit_shows_the_real_value_after_an_error():
    out = sim("gu605cw", """
        from ghelper_linux.backend import asusd
        from ghelper_linux.ui.settings import SettingsWindow
        from ghelper_linux.ui.sections.battery import BatterySection
        from types import SimpleNamespace as NS
        win = SettingsWindow(ctl, autostart=NS(enabled=lambda: False, set_enabled=lambda v: None))
        b = next(s for s in win.sections if isinstance(s, BatterySection))
        win.err = lambda *a: None
        def fail(v): raise asusd.AsusdError("no")
        ctl.set_charge_limit = fail
        real = ctl.platform.charge_limit()
        b.slider.setValue(60 if real != 60 else 80); b.set_limit()
        print(b.slider.value() == real)
        read = ctl.platform.charge_limit
        ctl.platform.charge_limit = lambda: fail(0)
        b.refresh(); print(b.btn_full.isEnabled())
        ctl.platform.charge_limit = read
        b.refresh(); print(b.btn_full.isEnabled(), b.btn_full.toolTip())
    """).splitlines()
    assert out[-3:] == ["True", "False", "True One time charge to 100%"]
