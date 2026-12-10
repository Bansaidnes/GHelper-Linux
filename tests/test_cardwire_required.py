"""GPU modes go through cardwire only; the app keeps cardwired running and re-detects a missing Eco once."""
from types import SimpleNamespace as NS

import pytest

from ghelper_linux import sysfs
from ghelper_linux.backend import gfx, gpu_switch, pci


@pytest.fixture
def real(monkeypatch):
    """As on the real machine (no fake root, not offline), with every outside call faked."""
    monkeypatch.setattr(sysfs, "ROOT", None)
    monkeypatch.delenv("GHELPER_OFFLINE", raising=False)
    st = {"cw": None, "avail": [0, 1, 3], "helper": [], "installed": True, "sgfx": False}
    def cardwire(method=None):                      # None while cardwired isn't running
        if st["cw"] is None:
            return None
        return st["avail"] if method == "AvailableModes" else st["cw"]
    monkeypatch.setattr(gfx, "_cardwire", cardwire)
    monkeypatch.setattr(gfx, "cardwire_installed", lambda: st["installed"])
    monkeypatch.setattr(gfx, "supergfxd_active", lambda: st["sgfx"])
    monkeypatch.setattr(sysfs, "helper_available", lambda: (True, ""))
    monkeypatch.setattr(gfx, "_use_cardwire", lambda: st["helper"].append("use-cardwire"))
    monkeypatch.setattr(sysfs, "run_helper", lambda *a: st["helper"].append(" ".join(a)) or "")
    monkeypatch.setattr(__import__("time"), "sleep", lambda s: None)       # gfx imports time where it waits
    monkeypatch.setattr(gfx, "_redetected", [False])
    return st


def test_no_gpu_modes_without_cardwire(real):
    assert gfx.backend() == "" and gfx.available() == (False, gfx.NONE_MSG)
    with pytest.raises(gfx.GfxError, match="cardwire"):
        gfx.set_mode("eco")


def test_ensure_starts_an_installed_cardwire_again(real):
    assert gfx.ensure_cardwire() == "cardwired started again" and real["helper"] == ["use-cardwire"]


def test_ensure_leaves_a_running_cardwire_alone(real):
    real["cw"] = 1
    assert gfx.ensure_cardwire() == "" and real["helper"] == []


def test_ensure_turns_supergfxd_off_again(real):
    real["cw"], real["sgfx"] = 1, True
    assert gfx.ensure_cardwire() and real["helper"] == ["use-cardwire"]


def test_ensure_does_nothing_without_cardwire_installed(real):
    real["installed"] = False
    assert gfx.ensure_cardwire() == "" and real["helper"] == []


def test_missing_eco_restarts_cardwired_once(real, monkeypatch):
    real["cw"], real["avail"] = 1, [1, 2]           # cardwire's Manual type: no Integrated
    monkeypatch.setattr(gfx, "_attr", lambda name: "dgpu" if name == "dgpu_disable" else None)

    def restart(*a):
        real["helper"].append(" ".join(a))
        real["avail"] = [0, 1, 3]
        return ""
    monkeypatch.setattr(sysfs, "run_helper", restart)
    assert gfx.redetect_eco() and real["helper"] == ["restart-cardwire"]
    real["avail"] = [1, 2]
    assert not gfx.redetect_eco() and real["helper"] == ["restart-cardwire"]      # once per app run


def test_no_restart_without_a_switchable_dgpu(real, monkeypatch):
    real["cw"], real["avail"] = 1, [1]
    monkeypatch.setattr(gfx, "_attr", lambda name: None)
    assert not gfx.redetect_eco() and real["helper"] == []


def test_leftover_firmware_eco_is_undone_at_start(real, monkeypatch):
    real["cw"] = 1
    flags = {"dgpu_disable": 1, "egpu_enable": 0}
    monkeypatch.setattr(gfx, "_attr", lambda name: name if name in flags else None)
    monkeypatch.setattr(sysfs, "read_int", lambda path, default=None: flags.get(path, default))
    monkeypatch.setattr(pci, "dgpu", lambda: None)
    ctl = NS(model=NS(is_standard_force_fix=False, is_force_set_gpu_mode=False), cfg={})
    assert "left over" in gpu_switch.boot_probe(ctl, False) and real["helper"] == ["use-cardwire"]
    flags["egpu_enable"] = 1                         # the XG Mobile keeps the built-in dGPU off: right as it is
    real["helper"].clear()
    assert gpu_switch.boot_probe(ctl, False) == "" and real["helper"] == []


def test_panel_offers_cardwire_only_where_needed(real, monkeypatch):
    from ghelper_linux.ui.sections import gpu
    monkeypatch.setattr(pci, "dgpu", lambda: object())
    ctl = NS(model=NS(no_gpu=False, is_ally=False))
    assert gpu.needs_cardwire(ctl)
    real["cw"] = 1
    assert not gpu.needs_cardwire(ctl)
    real["sgfx"] = True
    assert gpu.needs_cardwire(ctl)
    real["cw"], real["sgfx"] = None, False
    assert not gpu.needs_cardwire(NS(model=NS(no_gpu=True, is_ally=False)))


def test_simulation_follows_the_fixture_firmware(monkeypatch):
    monkeypatch.setenv("GHELPER_OFFLINE", "1")
    flags = {"dgpu_disable": 1}
    monkeypatch.setattr(gfx, "_attr", lambda name: name if name in flags else None)
    monkeypatch.setattr(sysfs, "read_int", lambda path, default=None: flags.get(path, default))
    monkeypatch.setattr(gfx, "_SIM", {})
    assert gfx._sim_cardwire(None) == gfx.CW_INTEGRATED
    assert gfx._sim_cardwire("AvailableModes") == [0, 1, 3]


def test_start_brings_the_dgpu_back_before_cardwire_detects(real, monkeypatch):
    """A leftover firmware Eco hides the dGPU: the bus fix runs before the one cardwired restart is spent."""
    order = []
    monkeypatch.setattr(gfx, "ensure_cardwire", lambda: order.append("ensure") or "")
    monkeypatch.setattr(gpu_switch, "boot_probe", lambda ctl, b: order.append("bus") or "")
    monkeypatch.setattr(gfx, "redetect_eco", lambda: order.append("redetect") or True)
    gpu_switch.startup(NS(cfg={}), False)
    assert order == ["ensure", "bus", "redetect"]


def test_leftover_eco_without_cardwire_powers_the_dgpu_on(real, monkeypatch):
    """Upgrading from a firmware Eco without cardwire installed: no mode buttons, so the dGPU must not stay off."""
    real["installed"] = False
    flags = {"dgpu_disable": 1, "egpu_enable": 0}
    monkeypatch.setattr(gfx, "_attr", lambda name: name if name in flags else None)
    monkeypatch.setattr(sysfs, "read_int", lambda path, default=None: flags.get(path, default))
    monkeypatch.setattr(pci, "dgpu", lambda: None)
    monkeypatch.setattr(gfx, "_dgpu_helper", lambda state: real["helper"].append(f"dgpu {state}"))
    ctl = NS(model=NS(is_standard_force_fix=False, is_force_set_gpu_mode=False), cfg={})
    assert gpu_switch.boot_probe(ctl, False) and real["helper"] == ["dgpu on"]
