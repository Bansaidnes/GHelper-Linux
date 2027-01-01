"""One GPU switch path (backend/gpu_switch): order per backend, VMs, Optimized guards, re-apply after waking."""
import subprocess

import pytest

from ghelper_linux.backend import gfx, gpu_switch, xgm


class Model:
    def __init__(self, reapply=True):
        self.reapply = reapply

    @property
    def is_mode_reapply(self):          # a property, like model.Model's
        return self.reapply


_AWAKE_REASONS = gpu_switch.awake_reasons      # the st fixture replaces it


class Ctl:
    def __init__(self, st, cfg=None, reapply=True):
        self.st, self.cfg, self.model = st, {"gpu_stop_apps": True, **(cfg or {})}, Model(reapply)

    def optimized_target(self, on_battery):
        return "eco" if on_battery else "standard"

    def set_gpu_mode(self, name, on_battery):
        t = self.optimized_target(on_battery) if name == "optimized" else name
        self.st["log"].append(("ctl", name))
        self.st["mode"] = t
        return "nothing"

    def mode(self):
        return "balanced"

    def save(self):
        pass

    def apply_mode_settings(self, m):
        self.st["log"].append(("apply", m))


@pytest.fixture
def st(monkeypatch):
    st = {"mode": "standard", "backend": "cardwire", "procs": [(10, "chrome")], "log": [], "pending": "nothing",
          "xg": False, "display": False}

    def stop(timeout=3.0, include_vms=False, procs=None):
        gone = [p for p in st["procs"] if include_vms or not gfx.is_vm(p[1])]
        st["procs"] = [p for p in st["procs"] if p not in gone]
        st["log"].append(("stop", [n for _, n in gone]))
        return [n for _, n in gone]

    def set_mode(t):
        st["log"].append(("switch", t))
        st["mode"] = t
        return "nothing"

    monkeypatch.setattr(gfx, "mode", lambda: st["mode"])
    monkeypatch.setattr(gfx, "backend", lambda: st["backend"])
    monkeypatch.setattr(gfx, "gpu_processes", lambda: list(st["procs"]))
    monkeypatch.setattr(gfx, "stop_gpu_apps", stop)
    monkeypatch.setattr(gfx, "set_mode", set_mode)
    monkeypatch.setattr(gfx, "pending_action", lambda: st["pending"])
    monkeypatch.setattr(gfx, "cardwire_battery_auto", lambda: st.get("cw_auto", False))
    monkeypatch.setattr(gfx, "disable_cardwire_battery_auto", lambda: st["log"].append(("cw_auto", False)) or True)
    monkeypatch.setattr(gpu_switch, "REAPPLY_DELAY_S", 0)
    monkeypatch.setattr(gpu_switch, "dgpu_display_connected", lambda: st["display"])
    monkeypatch.setattr(gpu_switch, "dgpu_displays", lambda: list(st.get("displays", [])))
    monkeypatch.setattr(gpu_switch, "wait_asleep", lambda timeout=None: not st.get("awake"))
    monkeypatch.setattr(gpu_switch, "awake_reasons", lambda displays=None: list(st.get("why", [])))
    monkeypatch.setattr(gfx, "cardwire_display_switch", lambda: st.get("cw_display", False))
    monkeypatch.setattr(gfx, "set_cardwire_display_switch",
                        lambda on: st["log"].append(("cw_display", on)) or st.update(cw_display=on) or True)
    monkeypatch.setattr(xgm, "connected", lambda: st["xg"])
    monkeypatch.setattr(gpu_switch, "dgpu_holders", lambda: [])          # never this machine's cardwire
    monkeypatch.setattr(gpu_switch, "active_monitor_units", lambda: [])
    return st


def test_cardwire_switches_first_then_stops_apps(st):
    gpu_switch.run(Ctl(st), "eco", False)
    assert st["log"] == [("ctl", "eco"), ("stop", ["chrome"])]




def test_a_vm_needs_confirmation_and_is_never_stopped_silently(st):
    st["procs"] = [(10, "chrome"), (11, "qemu-system-x86")]
    ctl = Ctl(st)
    p = gpu_switch.plan(ctl, "eco", False)
    assert p.vms == [(11, "qemu-system-x86")] and gpu_switch.needs_confirm(ctl, p)
    res = gpu_switch.run(ctl, "eco", False)
    assert res.skipped and st["log"] == [] and st["mode"] == "standard"
    res = gpu_switch.run(ctl, "eco", False, confirmed=True)
    assert ("stop", ["chrome", "qemu-system-x86"]) in st["log"] and st["mode"] == "eco"


def test_asks_when_automatic_stopping_is_off(st):
    ctl = Ctl(st, {"gpu_stop_apps": False})
    assert gpu_switch.needs_confirm(ctl, gpu_switch.plan(ctl, "eco", False))
    assert gpu_switch.run(ctl, "eco", False).skipped and st["mode"] == "standard"


@pytest.mark.parametrize("guard", ["xg", "display", "pending"])
def test_optimized_guards(st, guard):
    st[guard] = "reboot" if guard == "pending" else True
    res = gpu_switch.run(Ctl(st), "optimized", True, auto=True)
    assert res.skipped and st["mode"] == "standard" and st["log"] == []


def test_optimized_never_stops_a_vm_on_its_own(st):
    st["procs"] = [(11, "qemu-system-x86")]
    res = gpu_switch.run(Ctl(st), "optimized", True, auto=True)
    assert "qemu" in res.skipped and st["mode"] == "standard"


def test_optimized_switches_without_touching_the_config(st):
    res = gpu_switch.run(Ctl(st), "optimized", True, auto=True)
    assert res.target == "eco" and ("switch", "eco") in st["log"] and not any(e[0] == "ctl" for e in st["log"])
    st["log"].clear()
    assert gpu_switch.run(Ctl(st), "optimized", True, auto=True).action == "nothing" and st["log"] == []


def test_mode_settings_reapplied_after_the_dgpu_wakes(st):
    st["mode"], st["procs"] = "eco", []
    gpu_switch.run(Ctl(st), "standard", False)
    assert st["log"] == [("ctl", "standard"), ("apply", "balanced")]
    st["mode"], st["log"] = "eco", []
    gpu_switch.run(Ctl(st, reapply=False), "standard", False)
    assert ("apply", "balanced") not in st["log"]
    st["log"] = []
    gpu_switch.run(Ctl(st), "standard", False)                  # already standard: nothing to re-apply
    assert st["log"] == [("ctl", "standard")]


def test_choosing_optimized_turns_cardwires_own_auto_switch_off(st):
    st["cw_auto"] = True
    gpu_switch.run(Ctl(st), "optimized", False)
    assert ("cw_auto", False) in st["log"]


def test_describe():
    assert gpu_switch.describe(gpu_switch.Result("eco", stopped=["chrome", "chrome"])) == "GPU Eco (stopped chrome)"
    assert gpu_switch.describe(gpu_switch.Result("eco", error="boom")) == "boom"
    assert gpu_switch.describe(gpu_switch.Result("eco", action="reboot")) == "GPU Eco: reboot to finish"


def test_vm_comms():
    assert gfx.is_vm("qemu-system-x86") and gfx.is_vm("VBoxHeadless") and not gfx.is_vm("chrome")


def test_cardwire_returns_to_smart_after_eco(monkeypatch):
    """Optimized going Eco -> Standard must not drop a cardwire Smart user into Hybrid."""
    calls, raw = [], {"v": gfx.CW_SMART}
    monkeypatch.setattr(gfx, "mode", lambda: "eco" if raw["v"] == gfx.CW_INTEGRATED else "standard")
    monkeypatch.setattr(gfx, "_cardwire", lambda method=None: raw["v"])
    monkeypatch.setattr(gfx, "_attr", lambda name: None)
    monkeypatch.setattr(gfx, "sync_asusd", lambda values=None: None)

    def run(args, **_kw):
        calls.append(args[-1])
        raw["v"] = {"integrated": gfx.CW_INTEGRATED, "hybrid": gfx.CW_HYBRID, "smart": gfx.CW_SMART}[args[-1]]
        return subprocess.CompletedProcess(args, 0, "", "")
    monkeypatch.setattr(gfx.subprocess, "run", run)
    gfx._cw_memory.clear()
    gfx._cardwire_set_mode("eco")
    gfx._cardwire_set_mode("standard")
    raw["v"] = gfx.CW_HYBRID
    gfx._cardwire_set_mode("eco")                           # from Hybrid this time
    gfx._cardwire_set_mode("standard")
    assert calls == ["integrated", "smart", "integrated", "hybrid"]


class FakeDesktop:
    def __init__(self, st, fail=None):
        self.st, self.fail = st, fail

    def set_output_enabled(self, name, on):
        if self.fail:
            raise RuntimeError(self.fail)
        self.st["log"].append(("output", name, on))


@pytest.fixture
def desk(st, monkeypatch):
    from ghelper_linux import desktop
    d = FakeDesktop(st)
    monkeypatch.setattr(desktop, "get", lambda: d)
    return d


def test_a_monitor_on_the_dgpu_needs_confirmation_and_is_turned_off_then_back_on(st, desk):
    st["procs"], st["displays"] = [], ["HDMI-A-1"]
    ctl = Ctl(st)
    p = gpu_switch.plan(ctl, "eco", False)
    assert gpu_switch.needs_confirm(ctl, p) and "HDMI-A-1" in gpu_switch.confirm_text(ctl, p)
    assert gpu_switch.run(ctl, "eco", False).skipped.startswith("a monitor")      # a hotkey never cuts it
    res = gpu_switch.run(ctl, "eco", False, confirmed=True)
    assert ("output", "HDMI-A-1", False) in st["log"] and not res.warning
    assert ctl.cfg["eco_outputs_off"] == ["HDMI-A-1"]
    gpu_switch.run(ctl, "standard", False)
    assert ("output", "HDMI-A-1", True) in st["log"] and "eco_outputs_off" not in ctl.cfg


def test_eco_that_leaves_the_dgpu_powered_says_why(st, desk):
    st["procs"], st["awake"], st["why"] = [], True, ["a monitor is connected to its port (HDMI-A-1)"]
    assert not gpu_switch.run(Ctl(st), "eco", False).warning       # no waiting on the hotkey / --gpu paths
    st["mode"] = "standard"
    res = gpu_switch.run(Ctl(st), "eco", False, check_sleep=True)
    assert res.warning.startswith("Eco is on, but the NVIDIA GPU is still powered: a monitor")
    assert "still powered" in gpu_switch.describe(res)


def test_a_monitor_that_cant_be_turned_off_is_reported(st, monkeypatch):
    from ghelper_linux import desktop
    monkeypatch.setattr(desktop, "get", lambda: FakeDesktop(st, fail="it's the only screen in use"))
    st["procs"], st["displays"] = [], ["HDMI-A-1"]
    ctl = Ctl(st)
    res = gpu_switch.run(ctl, "eco", False, confirmed=True)
    assert "only screen" in res.warning and "Unplug" in res.warning and "eco_outputs_off" not in ctl.cfg


def test_dgpu_displays_names_connected_connectors(tmp_path, monkeypatch):
    from ghelper_linux import sysfs
    from ghelper_linux.backend import pci
    for name, state in (("HDMI-A-1", "connected"), ("DP-1", "disconnected"), ("eDP-2", "disconnected")):
        d = tmp_path / "sys/class/drm" / f"card0-{name}"
        d.mkdir(parents=True)
        (d / "status").write_text(state + "\n")
    monkeypatch.setattr(sysfs, "ROOT", str(tmp_path))
    monkeypatch.setattr(pci, "dgpu", lambda: type("G", (), {"card": "card0", "bdf": "0000:64:00.0"})())
    assert gpu_switch.dgpu_displays() == ["HDMI-A-1"]


def test_no_reason_found_means_no_warning(st, desk):
    st["procs"], st["awake"], st["why"] = [], True, []
    assert not gpu_switch.run(Ctl(st), "eco", False, check_sleep=True).warning


def test_cardwires_display_switch_is_paused_in_eco_and_restored(st, desk):
    st["procs"], st["displays"], st["cw_display"] = [], ["HDMI-A-1"], True
    ctl = Ctl(st)
    gpu_switch.run(ctl, "eco", False, confirmed=True)
    assert st["log"].index(("cw_display", False)) < st["log"].index(("ctl", "eco"))     # before the switch
    assert ctl.cfg["eco_cw_display_switch"] is True
    gpu_switch.run(ctl, "standard", False)
    assert ("cw_display", True) in st["log"] and "eco_cw_display_switch" not in ctl.cfg


def test_cardwire_list_and_lsof_parsing(monkeypatch):
    out = {("list",): "ID  NAME  PCI  RENDER  CARD  DEFAULT DISCRETE  BLOCKED\n--\n"
                      "0   Intel  0000:00:02.0  renderD128  card1  (*)      ( )      false\n"
                      "1   NVIDIA GeForce RTX 5080 Laptop GPU  0000:01:00.0  renderD129  card0  ( )      (*)      true\n",
           ("gpu", "--power", "1"): "D3Cold\n\n",
           ("gpu", "--lsof", "1"): '  /dev/nvidia0: ["cardwired", "lact"]\n  /dev/dri/card0: ["systemd", "kwin_wayland"]\n'}
    monkeypatch.setattr(gfx, "_cardwire_cli", lambda *a: out.get(a))
    assert gfx.cardwire_dgpu_id() == "1" and gfx.cardwire_dgpu_power() == "D3Cold"
    assert gfx.cardwire_dgpu_users() == ["cardwired", "kwin_wayland", "lact", "systemd"]


def test_shared_nvidia_nodes_dont_count_as_dgpu_users(monkeypatch):
    out = {("list",): "ID  NAME  PCI  RENDER  CARD  DEFAULT DISCRETE  BLOCKED\n--\n"
                      "1   NVIDIA GeForce RTX 5080 Laptop GPU  0000:01:00.0  renderD129  card0  ( )      (*)      true\n",
           ("gpu", "--lsof", "1"): '  /dev/dri/renderD129: ["kwin_wayland", "cardwired"]\n'
                                   '  /dev/dri/card0: ["systemd", "systemd-logind", "kwin_wayland"]\n'
                                   '  /dev/nvidia0: ["kwin_wayland", "cardwired", "lact"]\n'
                                   '  /dev/nvidiactl: ["kwin_wayland", "cardwired", "chrome", "Discord"]\n'
                                   '  /dev/nvidia-uvm: ["ollama"]\n'}
    monkeypatch.setattr(gfx, "_cardwire_cli", lambda *a: out.get(a))
    monkeypatch.setattr(gfx, "backend", lambda: "cardwire")
    assert gfx.cardwire_dgpu_users() == ["cardwired", "kwin_wayland", "lact", "systemd", "systemd-logind"]
    assert gpu_switch.dgpu_holders() == ["lact"]


def test_is_shared_nvidia_node():
    for n in ("/dev/nvidiactl", "/dev/nvidia-uvm", "/dev/nvidia-uvm-tools", "/dev/nvidia-modeset",
              "/dev/nvidia-caps/nvidia-cap1"):
        assert gfx.is_shared_nvidia_node(n)
    for n in ("/dev/nvidia0", "/dev/nvidia1", "/dev/dri/renderD129"):
        assert not gfx.is_shared_nvidia_node(n)


def test_lact_is_restarted_in_eco_and_again_on_leaving_it(st, desk, monkeypatch):
    from ghelper_linux import sysfs
    st["procs"] = []
    calls = []
    monkeypatch.setattr(gpu_switch, "dgpu_holders", lambda: ["lact"])
    monkeypatch.setattr(gpu_switch, "active_monitor_units", lambda: ["lactd.service"])
    monkeypatch.setattr(sysfs, "run_helper", lambda *a: calls.append(a) or "")
    ctl = Ctl(st)
    res = gpu_switch.run(ctl, "eco", False)         # every path, not only the ones that wait for sleep
    assert calls == [("restart-gpu-monitor", "lactd.service")] and not res.warning
    gpu_switch.run(ctl, "standard", False)          # LACT doesn't pick the dGPU up again by itself
    assert len(calls) == 2
    gpu_switch.run(ctl, "standard", False)          # Standard to Standard: nothing
    assert len(calls) == 2


def test_lact_restart_can_be_turned_off_and_is_named_in_the_warning(st, desk, monkeypatch):
    from ghelper_linux import sysfs
    st["procs"], st["awake"] = [], True
    calls = []
    monkeypatch.setattr(gpu_switch, "dgpu_holders", lambda: ["lact"])
    monkeypatch.setattr(gpu_switch, "awake_reasons", _AWAKE_REASONS)
    monkeypatch.setattr(gfx, "cardwire_dgpu_users", lambda: ["lact"])
    monkeypatch.setattr(gpu_switch.pci, "dgpu", lambda: None)
    monkeypatch.setattr(sysfs, "run_helper", lambda *a: calls.append(a) or "")
    res = gpu_switch.run(Ctl(st, {"eco_restart_gpu_monitors": False}), "eco", False, check_sleep=True)
    assert calls == [] and "lactd.service system service" in res.warning


def test_only_known_daemons_are_restarted(monkeypatch):
    from ghelper_linux import sysfs
    calls = []
    monkeypatch.setattr(sysfs, "run_helper", lambda *a: calls.append(a) or "")
    assert gpu_switch.release_monitors(["chrome", "lact", "lact"]) == ["lactd.service"]
    assert calls == [("restart-gpu-monitor", "lactd.service")]


CW_LIST = ("ID  NAME  PCI  RENDER  CARD  DEFAULT DISCRETE  BLOCKED\n--\n"
           "0   AMD Radeon 780M Graphics  0000:65:00.0  renderD128  card1  (*)      ( )      false\n"
           "1   NVIDIA GeForce RTX 4070 Laptop GPU  0000:01:00.0  renderD129  card0  ( )      (*)      true\n")


def test_cardwire_bdf_and_full_lsof(monkeypatch):
    out = {("list",): CW_LIST,
           ("gpu", "--lsof", "1"): '  /dev/nvidia0:   ["kwin_wayland", "cardwired"]\n\n  /dev/dri/card0: ["Xwayland"]\n'}
    monkeypatch.setattr(gfx, "_cardwire_cli", lambda *a: out.get(a))
    assert gfx.cardwire_dgpu_bdf() == "0000:01:00.0"
    assert gfx.cardwire_dgpu_lsof() == ['/dev/nvidia0: ["kwin_wayland", "cardwired"]', '/dev/dri/card0: ["Xwayland"]']


def test_cardwired_log_keeps_warnings_without_noise(monkeypatch):
    import subprocess
    journal = ("[INFO ] IOMMU detected\n"
               "[WARN ] DRM nodes (card/render) for PCI 0000:00:02.0 not fully ready, attempt 1/10\n"
               "[WARN ] Failed to load sys_exit_getdents64. Lockdown status: true\n"
               "[WARN ] the BPF_PROG_LOAD syscall returned Invalid argument (os error 22). Verifier output: 0: R1\n"
               "    0: (bf) r6 = r1\n"
               "[WARN ] falling back to a weakened cardwired...\n"
               "[ERROR] failed to apply mode at startup: switching to hybrid...\n"
               "[WARN ] Failed to load sys_exit_getdents64. Lockdown status: true\n")
    monkeypatch.setattr(gfx.sysfs, "ROOT", "")
    monkeypatch.delenv("GHELPER_OFFLINE", raising=False)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, journal, ""))
    rows = gfx.cardwired_log()
    assert rows == ["[WARN ] Failed to load sys_exit_getdents64. Lockdown status: true",
                    "[WARN ] the BPF_PROG_LOAD syscall returned Invalid argument (os error 22). Verifier output: ...",
                    "[WARN ] falling back to a weakened cardwired...",
                    "[ERROR] failed to apply mode at startup: switching to hybrid..."]


def test_diagnostics_show_cardwires_view_in_eco(monkeypatch):
    from ghelper_linux.backend import diagnostics
    out = {("list",): CW_LIST, ("gpu", "--power", "1"): "D0\n",
           ("gpu", "--lsof", "1"): '  /dev/nvidia0: ["kwin_wayland"]\n'}
    monkeypatch.setattr(gfx, "_cardwire_cli", lambda *a: out.get(a))
    monkeypatch.setattr(gfx, "backend", lambda: "cardwire")
    monkeypatch.setattr(gfx, "cardwired_log", lambda *a, **k: ["[ERROR] failed to apply mode at startup"])
    monkeypatch.setattr(diagnostics.R, "_pci", lambda: [])
    import ghelper_linux.backend.pci as pci
    monkeypatch.setattr(pci, "dgpu", lambda: None)
    rows = diagnostics._dgpu_power()
    assert rows[0] == "cardwire dGPU 0000:01:00.0  power D0"
    assert '  /dev/nvidia0: ["kwin_wayland"]' in rows and "  [ERROR] failed to apply mode at startup" in rows
    assert rows[-1] == "no dGPU on the bus (cardwire hides it in Eco)"


# ---------------------------------------------------------------- KWin started while Eco hid the dGPU (issue #5)
@pytest.fixture
def kwin(monkeypatch):
    """KDE on Wayland; KWin gets the card once the helper announces it, as KWin 6.8's handleUdevEvent does."""
    from ghelper_linux import sysfs
    k = {"holders": ["systemd-logind", "cardwired"], "calls": [], "cw": gfx.CW_HYBRID, "opens": True}

    def helper(*a):
        k["calls"].append(a)
        if k["opens"]:
            k["holders"].append("kwin_wayland")
        return ""
    monkeypatch.setenv("GHELPER_DESKTOP", "kde")
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    monkeypatch.delenv("KWIN_DRM_DEVICES", raising=False)
    monkeypatch.setattr(gfx, "_cardwire", lambda method=None: k["cw"])
    monkeypatch.setattr(gfx, "cardwire_dgpu_lsof", lambda: [
        '/dev/nvidia0: ["kwin_wayland"]', "/dev/dri/card0: [%s]" % ", ".join(f'"{h}"' for h in k["holders"])])
    monkeypatch.setattr(sysfs, "run_helper", helper)
    monkeypatch.setattr(gpu_switch, "KWIN_OPEN_WAIT_S", 0.01)
    monkeypatch.setattr(gpu_switch.time, "sleep", lambda s: None)
    return k


def test_kwin_is_told_about_the_dgpu_once(kwin):
    assert "ports work now" in gpu_switch.give_desktop_the_dgpu()
    assert kwin["calls"] == [("announce-gpu", "card0")]
    assert gpu_switch.give_desktop_the_dgpu() == ""         # it has the card: nothing to do
    assert len(kwin["calls"]) == 1


def test_kwin_that_doesnt_take_the_dgpu_is_reported(kwin):
    kwin["opens"] = False
    assert "new login" in gpu_switch.give_desktop_the_dgpu()


@pytest.mark.parametrize("why", ["eco", "smart", "gnome", "x11", "kept off"])
def test_kwin_isnt_told_when_it_cant_or_shouldnt_open_the_dgpu(kwin, monkeypatch, why):
    if why in ("eco", "smart"):
        kwin["cw"] = gfx.CW_INTEGRATED if why == "eco" else gfx.CW_SMART
    elif why == "gnome":
        monkeypatch.setenv("GHELPER_DESKTOP", "gnome")
    elif why == "x11":
        monkeypatch.delenv("WAYLAND_DISPLAY")
    else:
        monkeypatch.setenv("KWIN_DRM_DEVICES", "/dev/dri/card1")
    assert gpu_switch.give_desktop_the_dgpu() == "" and kwin["calls"] == []


def test_leaving_eco_gives_kwin_the_dgpu_before_monitors_come_back(st, desk, kwin, monkeypatch):
    st["procs"], st["mode"] = [], "eco"
    monkeypatch.setattr(gpu_switch, "active_monitor_units", lambda: [])
    monkeypatch.setattr(gpu_switch, "outputs_on", lambda ctl: st["log"].append(("outputs_on", len(kwin["calls"]))))
    ctl = Ctl(st, {"eco_outputs_off": ["HDMI-A-1"]})
    res = gpu_switch.run(ctl, "optimized", False, auto=True)        # the charger was plugged in
    assert res.target == "standard" and not res.error
    assert kwin["calls"] == [("announce-gpu", "card0")] and ("outputs_on", 1) in st["log"]


def test_an_older_root_helper_doesnt_fail_the_switch(st, desk, kwin, monkeypatch):
    from ghelper_linux import sysfs

    def old(*a):
        raise sysfs.SysfsError("usage")
    st["procs"], st["mode"] = [], "eco"
    monkeypatch.setattr(gpu_switch, "active_monitor_units", lambda: [])
    monkeypatch.setattr(sysfs, "run_helper", old)
    res = gpu_switch.run(Ctl(st), "standard", False)
    assert res.target == "standard" and not res.error and not res.warning


def _stub_startup_steps(monkeypatch):
    sleeps = []
    monkeypatch.setattr(gfx, "ensure_cardwire", lambda: "")
    monkeypatch.setattr(gpu_switch, "boot_probe", lambda ctl, on_bat: "")
    monkeypatch.setattr(gpu_switch, "give_desktop_the_dgpu", lambda: "")
    monkeypatch.setattr(gfx, "redetect_eco", lambda: True)
    monkeypatch.setattr(gpu_switch.time, "sleep", lambda s: sleeps.append(s))
    return sleeps


def test_startup_restores_saved_gpu_mode_after_delay(st, monkeypatch):
    sleeps = _stub_startup_steps(monkeypatch)
    st["mode"], st["procs"] = "standard", []
    res = gpu_switch.startup(Ctl(st, {"gpu_mode": "eco"}), False)
    assert sleeps == [gpu_switch.RESTORE_DELAY_S]
    assert res.target == "eco" and not res.error and not res.skipped
    assert st["mode"] == "eco" and ("switch", "eco") in st["log"]
    assert not any(e[0] == "ctl" for e in st["log"])


@pytest.mark.parametrize("case", ["already_eco", "ultimate", "unset", "no_backend"])
def test_startup_does_not_sleep_or_switch_when_nothing_to_restore(st, monkeypatch, case):
    sleeps = _stub_startup_steps(monkeypatch)
    st["procs"] = []
    if case == "already_eco":
        st["mode"], cfg = "eco", {"gpu_mode": "eco"}
    elif case == "ultimate":
        st["mode"], cfg = "ultimate", {"gpu_mode": "eco"}
    elif case == "unset":
        st["mode"], cfg = "standard", {}
    else:
        cfg = {"gpu_mode": "eco"}
        monkeypatch.setattr(gfx, "mode", lambda: (_ for _ in ()).throw(gfx.GfxError("no cardwire")))
    res = gpu_switch.startup(Ctl(st, cfg), False)
    assert sleeps == [] and st["log"] == [] and not res.error


def test_startup_restore_respects_auto_guards(st, monkeypatch):
    sleeps = _stub_startup_steps(monkeypatch)
    st["mode"], st["procs"] = "standard", [(10, "chrome")]
    res = gpu_switch.startup(Ctl(st, {"gpu_mode": "eco", "gpu_stop_apps": False}), False)
    assert sleeps == [gpu_switch.RESTORE_DELAY_S]
    assert "chrome" in res.skipped and st["mode"] == "standard" and st["log"] == []


def test_startup_optimized_runs_without_restore_delay(st, monkeypatch):
    sleeps = _stub_startup_steps(monkeypatch)
    st["mode"], st["procs"] = "standard", []
    res = gpu_switch.startup(Ctl(st, {"gpu_auto": True, "gpu_mode": "standard"}), True)
    assert sleeps == [] and res.target == "eco" and st["mode"] == "eco"
