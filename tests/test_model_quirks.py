"""Upstream per-model quirks wired in: boot GPU fixes, sleep/shutdown hooks, always-Ultimate, FA401K backlight,
LampArray power re-apply."""
from types import SimpleNamespace as NS

import pytest

from ghelper_linux import logind, sysfs
from ghelper_linux.backend import aura, gfx, gpu_switch, pci

QUIRKS = dict(is_standard_force_fix=False, is_eco_boot_fix=False, is_force_set_gpu_mode=False,
              is_sleep_reset=False, is_shutdown_reset=False, is_standard_mode_fix=False, is_mode_reapply=True)


def model(**kw):
    return NS(**{**QUIRKS, **kw})


@pytest.fixture
def fw(monkeypatch):
    st = {"dgpu_disable": 0, "egpu_enable": 0, "present": True, "helper": []}
    monkeypatch.setattr(sysfs, "ROOT", None)
    monkeypatch.setattr(sysfs, "helper_available", lambda: (True, ""))
    monkeypatch.setattr(gfx, "_attr", lambda name: name if name in ("dgpu_disable", "egpu_enable") else None)
    monkeypatch.setattr(sysfs, "read_int", lambda path, default=None: st.get(path, default))
    monkeypatch.setattr(pci, "dgpu", lambda: object() if st["present"] else None)
    monkeypatch.setattr(gfx, "_dgpu_helper", lambda state: st["helper"].append(state))
    return st


def test_gu605_standard_half_state_powers_the_dgpu_on(fw):
    fw["present"] = False
    ctl = NS(model=model(is_standard_force_fix=True), cfg={})
    assert "powered on again" in gpu_switch.boot_probe(ctl, False)
    assert fw["helper"] == ["on"]


def test_half_state_left_alone_while_the_xg_mobile_is_on(fw):
    fw["present"], fw["egpu_enable"] = False, 1
    ctl = NS(model=model(is_standard_force_fix=True), cfg={})
    assert gpu_switch.boot_probe(ctl, False) == "" and fw["helper"] == []


def test_eco_boot_fix_turns_the_dgpu_off_again(fw):
    fw["dgpu_disable"] = 1
    ctl = NS(model=model(is_eco_boot_fix=True), cfg={})
    assert "turned off again" in gpu_switch.boot_probe(ctl, False)
    assert fw["helper"] == ["off"]


def test_healthy_boot_does_nothing(fw):
    ctl = NS(model=model(is_standard_force_fix=True, is_eco_boot_fix=True), cfg={})
    assert gpu_switch.boot_probe(ctl, False) == "" and fw["helper"] == []


def test_force_set_gpu_mode_sets_the_saved_mode_again(fw, monkeypatch):
    calls = []
    monkeypatch.setattr(gfx, "mode", lambda: "standard")
    monkeypatch.setattr(gpu_switch, "run", lambda ctl, name, on_bat, auto=False: calls.append((name, auto))
                        or gpu_switch.Result(name))
    ctl = NS(model=model(is_force_set_gpu_mode=True), cfg={"gpu_mode": "eco"})
    gpu_switch.boot_probe(ctl, False)
    assert calls == [("eco", True)]
    calls.clear()
    ctl.cfg["gpu_auto"] = True                      # Optimized decides instead
    gpu_switch.boot_probe(ctl, False)
    assert calls == []


# ---------------------------------------------------------------- logind hooks
class Mgr:
    def __init__(self):
        self.taken = 0

    def Inhibit(self, what, who, why, mode):         # noqa: N802 - D-Bus method name
        assert mode == "delay"
        self.taken += 1
        self.what = what
        import os
        r, w = os.pipe()
        os.close(w)
        return NS(take=lambda: r)


def test_sleep_hook_runs_then_releases_and_retakes_the_lock():
    ran = []
    h = logind.Hooks(before_sleep=lambda: ran.append("sleep"))
    h._mgr = Mgr()
    h._take()
    assert h._fd is not None and h._mgr.what == "sleep"
    h.on_prepare_for_sleep(True)
    assert ran == ["sleep"] and h._fd is None
    h.on_prepare_for_sleep(False)
    assert h._fd is not None and h._mgr.taken == 2
    h.stop()


def test_a_failing_hook_still_releases_the_lock():
    h = logind.Hooks(before_shutdown=lambda: 1 / 0)
    h._mgr = Mgr()
    h._take()
    h.on_prepare_for_shutdown(True)
    assert h._fd is None


def test_model_hooks_only_where_needed():
    class Platform:
        modes = []
        def set_mode(self, m):
            self.modes.append(m)
    ctl = NS(model=model(), platform=Platform())
    h = logind.model_hooks(ctl)
    assert h._what() == "" and not h.start()
    ctl.model = model(is_sleep_reset=True)
    h = logind.model_hooks(ctl)
    assert h._what() == "sleep"
    h.before_sleep()
    assert Platform.modes == ["balanced"] and h.reset_done


def test_standard_mode_fix_undoes_eco_in_the_firmware(monkeypatch):
    writes = []
    monkeypatch.setattr(gfx, "_attr", lambda name: "dgpu" if name == "dgpu_disable" else None)
    monkeypatch.setattr(sysfs, "read_int", lambda path, default=None: 1)
    monkeypatch.setattr(gfx, "_write", lambda p, v: writes.append((p, v)))
    monkeypatch.setattr(gfx, "sync_asusd", lambda values=None: writes.append(("asusd", values)))
    gfx.firmware_standard_for_boot()
    assert writes == [("dgpu", 0), ("asusd", {"dgpu_disable": 0})]


# ---------------------------------------------------------------- GPU panel, lighting
def test_always_ultimate_models_show_only_ultimate(monkeypatch):
    from ghelper_linux.ui.sections import gpu
    monkeypatch.setattr(gfx, "available", lambda: (True, ""))
    monkeypatch.setattr(gfx, "supported", lambda: ["eco", "standard", "ultimate"])
    m = NS(no_gpu=False, is_ally=False, is_always_ultimate=True)
    assert gpu.gpu_modes(NS(model=m)) == ["ultimate"]
    m.is_always_ultimate = False
    assert gpu.gpu_modes(NS(model=m)) == ["eco", "standard", "ultimate", "optimized"]


FLAGS = NS(awake_keyb=True, boot_keyb=True, sleep_keyb=False, shutdown_keyb=False)


def test_fa401k_backlight_without_the_save_bit(monkeypatch):
    writes = []
    monkeypatch.setattr(sysfs, "exists", lambda p: True)
    monkeypatch.setattr(aura.SysfsBackend, "_w", lambda self, a, v: writes.append(v))
    aura.SysfsBackend(NS(is_no_backlight_save=True)).apply_power(FLAGS, None)
    aura.SysfsBackend(NS(is_no_backlight_save=False)).apply_power(FLAGS, None)
    assert writes == ["0 1 1 0 0", "1 1 1 0 0"]


def test_backlight_retried_without_the_save_bit_when_refused(monkeypatch):
    writes = []

    def w(self, a, v):
        writes.append(v)
        if v.startswith("1 "):
            raise aura.AsusdError("refused")
    monkeypatch.setattr(sysfs, "exists", lambda p: True)
    monkeypatch.setattr(aura.SysfsBackend, "_w", w)
    aura.SysfsBackend(NS(is_no_backlight_save=False)).apply_power(FLAGS, None)
    assert writes == ["1 1 1 0 0", "0 1 1 0 0"]


def test_lamparray_control_reapplies_the_power_flags(monkeypatch):
    b = aura.HidBackend.__new__(aura.HidBackend)
    b._power = None
    calls = []
    la = NS(controlled=False, lamps=[], take_control=lambda dev: calls.append("control"),
            set_lamps=lambda c: calls.append("lamps"))
    monkeypatch.setattr(aura.HidBackend, "lamp_array", lambda self: la)
    monkeypatch.setattr(aura.HidBackend, "aura_device", lambda self: None)
    monkeypatch.setattr(aura.HidBackend, "apply_power", lambda self, f, fam: calls.append(("power", f)))
    b._power = ("flags", "fam")
    assert b._lamp_direct([(1, 2, 3)], keys=True)
    assert calls == ["control", ("power", "flags"), "lamps"]


def test_half_state_left_alone_in_cardwires_eco(fw, monkeypatch):
    """cardwire Integrated with dgpu_disable=0 and no dGPU on the bus is Eco, not the GU605 half-state."""
    fw["present"] = False
    monkeypatch.setattr(gfx, "_cardwire", lambda method=None: gfx.CW_INTEGRATED if method is None else None)
    ctl = NS(model=model(is_standard_force_fix=True), cfg={})
    assert gpu_switch.boot_probe(ctl, False) == "" and fw["helper"] == []
