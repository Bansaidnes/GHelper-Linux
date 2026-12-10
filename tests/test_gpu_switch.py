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

    def apply_mode_settings(self, m):
        self.st["log"].append(("apply", m))


@pytest.fixture
def st(monkeypatch):
    st = {"mode": "standard", "backend": "cardwire", "procs": [(10, "chrome")], "log": [], "pending": "nothing",
          "xg": False, "display": False}

    def stop(timeout=3.0, include_vms=False):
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
    monkeypatch.setattr(xgm, "connected", lambda: st["xg"])
    return st


def test_cardwire_switches_first_then_stops_apps(st):
    gpu_switch.run(Ctl(st), "eco", False)
    assert st["log"] == [("ctl", "eco"), ("stop", ["chrome"])]


def test_firmware_path_stops_apps_first(st):
    st["backend"] = "sysfs"
    gpu_switch.run(Ctl(st), "eco", False)
    assert st["log"] == [("stop", ["chrome"]), ("ctl", "eco")]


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
