"""Performance workstream: modes (Modes.cs), apply sequencing (ModeControl.cs), limits mapping, fan curve
helpers (AsusACPI.FixFanCurve / Fans.AdjustAllLevels), ryzenadj encoding (RyzenSmu.cs), PPD sync,
amdgpu overdrive parsing and the sysfs fan-curve write order."""
import shutil
import threading
from pathlib import Path

import pytest

from ghelper_linux import config, model, sysfs
from ghelper_linux.backend import amdgpu, asusd, power, power_profiles, ryzen, sensors

FIX = Path(__file__).parent / "fixtures" / "sysfs"


# ------------------------------------------------------------------ Modes.cs
def test_mode_list_add_copy_rename_remove_cycle():
    cfg = {"modes": {"turbo": {"auto_apply": True, "limits": {"ppt_pl1_spl": 90}, "fan_cpu": [1] * 16}}}
    assert power.ids(cfg) == ["silent", "balanced", "turbo"]
    m = power.add(cfg, "turbo")
    assert m == "custom3"
    assert power.base(cfg, m) == "turbo" and power.name(cfg, m) == "Custom 1"
    # Add copies the current mode's settings (not base/name)
    assert cfg["modes"][m]["limits"] == {"ppt_pl1_spl": 90} and cfg["modes"][m]["auto_apply"] is True
    cfg["modes"][m]["limits"]["ppt_pl1_spl"] = 50          # deep copy
    assert cfg["modes"]["turbo"]["limits"]["ppt_pl1_spl"] == 90
    m2 = power.add(cfg, m)
    assert m2 == "custom4" and power.base(cfg, m2) == "turbo" and power.name(cfg, m2) == "Custom 2"
    power.rename(cfg, m, "Gaming")
    assert power.name(cfg, m) == "Gaming"
    # GetNext: Silent -> Balanced -> Turbo -> customs -> Silent
    assert power.next_mode(cfg, "turbo") == "custom3"
    assert power.next_mode(cfg, "custom4") == "silent"
    assert power.next_mode(cfg, "silent", back=True) == "custom4"
    power.remove(cfg, m)
    assert power.ids(cfg) == ["silent", "balanced", "turbo", "custom4"]
    assert power.add(cfg, "silent") == "custom3"           # first free slot again
    power.remove(cfg, "turbo")                              # built-in modes can't be removed
    assert power.exists(cfg, "turbo")


def test_max_custom_modes():
    cfg = {}
    made = [power.add(cfg, "balanced") for _ in range(20)]
    assert made[:17] == [f"custom{i}" for i in range(3, 20)] and made[17:] == [None] * 3


# ------------------------------------------------------------------ fan curves
def test_fix_curve_like_upstream():
    # duplicate temperatures from ASUS defaults are pushed up by 6; a curve starting at >= 40 gets a 30 °C point
    c = [40, 40, 50, 60, 70, 80, 90, 100, 10, 20, 30, 40, 50, 60, 70, 80]
    # (traced by hand through AsusACPI.FixFanCurve: the 4th original point is dropped for the new 30 °C one)
    assert power.fix_curve(c, clamp=False) == [30, 40, 46, 50, 70, 80, 90, 100, 0, 10, 20, 30, 50, 60, 70, 80]
    assert power.fix_curve([30, 40, 50, 60, 70, 80, 90, 100] + [0] * 8, clamp=True)[:8] == \
        [30, 40, 50, 60, 70, 80, 90, 100]


def test_default_curves_are_upstream_bytes():
    assert power.default_curve("turbo", "gpu") == [0x1E, 0x3F, 0x44, 0x48, 0x4C, 0x50, 0x54, 0x62,
                                                   0x16, 0x1F, 0x26, 0x2D, 0x39, 0x47, 0x55, 0x5F]
    assert power.default_curve("silent", "cpu")[8:] == [0, 0, 3, 12, 20, 28, 34, 41]
    assert power.valid_curve(power.default_curve("balanced", "cpu"))
    assert not power.valid_curve([0] * 16) and not power.valid_curve([1] * 8)


def test_adjust_levels_keeps_curve_monotonic():
    from ghelper_linux.ui.fans import adjust_levels
    temps = [30, 40, 50, 60, 70, 80, 90, 100]
    pct = [0, 10, 20, 30, 40, 50, 60, 70]
    pct[2] = 55
    adjust_levels(temps, pct, 2, 50, 55)
    assert pct == [0, 10, 55, 55, 55, 55, 60, 70]
    pct[5] = 5
    adjust_levels(temps, pct, 5, 80, 5)
    assert pct == [0, 5, 5, 5, 5, 5, 60, 70]


def test_fan_limits_by_model():
    assert sensors.fan_max("ROG Zephyrus G16 GU605CW_GU605CW", 0) == 62
    assert sensors.fan_max("ROG Zephyrus G16 GU605CW_GU605CW", 2) == 92
    assert sensors.fan_min("ROG Zephyrus G16 GU605CW_GU605CW", 0) == 22
    assert sensors.fan_max("ROG Zephyrus G14 GA401IV", 0) == 78          # GA401I before GA401
    assert sensors.fan_max("ROG Zephyrus G14 GA401QM", 1) == 73
    assert sensors.fan_max("Unknown", 1) == 58 and sensors.fan_min("Unknown", 1) == 18
    assert sensors.fan_max("GU605CW", 0, {"fan_max_0": 66}) == 66        # calibrated
    assert sensors.fan_max("GU605CW", 0, {"fan_max_0": 200}) == 58       # INADEQUATE_MAX -> default
    assert sensors.fan_max("GU605CW", 3) == 72                           # XG Mobile


# ------------------------------------------------------------------ limits
def test_limit_mapping_by_wmi_device_id():
    # include/linux/platform_data/x86/asus-wmi.h vs AsusACPI.cs endpoints
    ids = {s.key: s.wmi for s in power.LIMITS}
    assert ids["ppt_pl1_spl"] == 0x001200A3 and ids["ppt_pl2_sppt"] == 0x001200A0
    assert ids["ppt_pl3_fppt"] == 0x001200C1 and ids["ppt_apu_sppt"] == 0x001200B0
    assert ids["nv_dynamic_boost"] == 0x001200C0 and ids["nv_temp_target"] == 0x001200C2
    assert ids["nv_tgp"] == 0x00120098
    assert power.resolve("ppt_pl3_fppt", ["ppt_fppt"]) == "ppt_fppt"     # older attribute name
    assert power.resolve("ppt_pl3_fppt", ["ppt_pl1_spl"]) is None


def test_limit_labels_and_visibility():
    gu = model.Model({"product_name": "ROG Zephyrus G16 GU605CW_GU605CW"})
    keys = ["ppt_pl1_spl", "ppt_pl2_sppt", "nv_tgp", "nv_dynamic_boost"]
    assert not power.is_all_amd(keys, gu)
    assert power.visible_cpu_keys(keys, False, False, False) == ["ppt_pl1_spl", "ppt_pl2_sppt"]
    assert power.cpu_label("ppt_pl1_spl", False, False) == "PL1 (CPU sustained)"
    assert power.cpu_label("ppt_pl2_sppt", True, False) == "sPPT (CPU long boost)"
    g513 = model.Model({"product_name": "ROG Strix G513QY_G513QY"})
    amd_keys = ["ppt_pl1_spl", "ppt_apu_sppt"]
    assert power.is_all_amd(amd_keys, g513)
    assert power.visible_cpu_keys(amd_keys, True, True, False) == ["ppt_pl1_spl", "ppt_apu_sppt"]
    assert power.cpu_label("ppt_pl1_spl", True, True) == "Platform (CPU + GPU)"
    # AMD without ASUS PPT attributes: SPL/sPPT/fPPT through ryzenadj
    assert power.visible_cpu_keys([], True, False, True) == ["ppt_pl1_spl", "ppt_pl2_sppt", "ppt_pl3_fppt"]
    assert power.visible_cpu_keys([], True, False, False) == []


def test_model_ranges_and_tgp_text():
    lim = model.Model({"product_name": "ROG Zephyrus G16 GU605CW_GU605CW"}).limits
    assert power.model_range("nv_dynamic_boost", lim) == (5, 20, 20)
    assert power.model_range("ppt_pl1_spl", lim)[:2] == (5, 150)
    # kernel tables: nv_tgp starts at the base -> total with the extra part
    cap = power.tgp_cap(175, 20)                                  # upstream: GPU max minus Dynamic Boost
    assert cap == 155
    assert power.tgp_text(80, 80, 80, cap, added=True) == "155W"  # GU605CW: added to the 80 W base, pinned
    assert power.tgp_pinned(80, 80, cap, True)
    assert power.tgp_text(110, 80, 80) == "110W"                  # unmeasured models: the kernel's total
    assert not power.tgp_pinned(80, 80, cap, False)
    assert power.tgp_text(30, 80, 0, cap) == "110W"               # range below the base: base + value
    # upstream semantics (0..75 on top of the base)
    assert power.tgp_text(25, 80, 0) == "105W"
    assert power.tgp_text(25, None, 0) == "25W"


# ------------------------------------------------------------------ ryzenadj
def test_ryzenadj_args_match_ryzensmu_encoding():
    # RyzenSmu.EncodeCurve: 0x100000 - (-steps); limits in mW
    assert ryzen.encode_curve(-30) == 0x100000 - 30 == 1048546
    assert ryzen.encode_curve(0) == 0x100000
    assert ryzen.encode_curve(5) == 0x100005
    assert ryzen.build_args(stapm=45, fast=65, slow=54, tctl=90, coall=-20, cogfx=-10) == [
        "--stapm-limit=45000", "--fast-limit=65000", "--slow-limit=54000", "--tctl-temp=90",
        "--set-coall=1048556", "--set-cogfx=1048566"]
    assert ryzen.build_args() == []


def test_ryzenadj_args_pass_the_helper_allowlist():
    import importlib.machinery
    import importlib.util
    path = str(Path(__file__).parent.parent / "helper" / "ghelper-linux-helper")
    loader = importlib.machinery.SourceFileLoader("ghelper_helper_perf", path)
    spec = importlib.util.spec_from_loader("ghelper_helper_perf", loader)
    h = importlib.util.module_from_spec(spec)
    loader.exec_module(h)
    args = ryzen.build_args(stapm=45, fast=65, slow=54, tctl=90, coall=-40, cogfx=-30, apu_slow=40)
    assert h.validate_ryzenadj(args) == args


def test_uv_support_by_cpu_name():
    assert ryzen.supports_uv("AMD Ryzen 9 8945HS w/ Radeon 780M Graphics")
    assert ryzen.supports_uv("AMD RYZEN AI MAX+ 395 w/ Radeon 8060S")
    assert not ryzen.supports_uv("AMD Ryzen 7 7735HS")
    assert ryzen.supports_uv_igpu("AMD Ryzen 9 6900HS") and not ryzen.supports_uv_igpu("AMD Ryzen 9 5900HX")


def test_cpu_vendor_from_fixture(monkeypatch):
    monkeypatch.setattr(sysfs, "ROOT", str(FIX / "amd_ga403"))
    assert power.is_amd_cpu() and ryzen.available()
    assert "8945HS" in power.cpu_name()
    monkeypatch.setattr(sysfs, "ROOT", str(FIX / "gu605cw"))
    assert not power.is_amd_cpu() and power.is_intel_cpu() and not ryzen.available()


def test_ryzen_apply_never_runs_under_fake_root(monkeypatch):
    monkeypatch.setattr(sysfs, "ROOT", str(FIX / "amd_ga403"))
    with pytest.raises(sysfs.SysfsError):
        ryzen.apply(stapm=30)


# ------------------------------------------------------------------ amdgpu
def test_amdgpu_overdrive_parsing(monkeypatch):
    monkeypatch.setattr(sysfs, "ROOT", str(FIX / "amd_g513qy"))
    g = amdgpu.dgpu()
    assert g is not None and g.bdf == "0000:03:00.0"
    assert amdgpu.od_available()
    assert amdgpu.od_range("SCLK") == (500, 2800) and amdgpu.od_range("MCLK") == (674, 1200)
    assert not amdgpu.core_offset_supported()
    assert amdgpu.commands_for(core_offset=-50) == ["s -50", "c"]
    assert amdgpu.commands_for(max_sclk=2400, max_mclk=1100) == ["s 1 2400", "m 1 1100", "c"]
    assert amdgpu.commands_for() == []


# ------------------------------------------------------------------ controller sequencing
class FakePlatform:
    native_auto_switch = False

    def __init__(self, log, mode="balanced"):
        self.log, self._mode = log, mode

    def mode(self):
        return self._mode

    def set_mode(self, m):
        self.log.append(("profile", m))
        self._mode = m

    def tuning(self):
        return True

    def epp(self, m):
        return 2

    def set_epp(self, m, v):
        self.log.append(("epp", m, v))


class FakeFans:
    def __init__(self, log, fans=("CPU", "GPU")):
        self.log, self.names, self.enabled = log, fans, False

    def get(self, mode):
        return [asusd.FanCurve(n, [30, 40, 50, 60, 70, 80, 90, 100], [0, 20, 40, 60, 80, 100, 120, 140],
                               self.enabled) for n in self.names]

    def set(self, mode, curve):
        self.log.append(("curve", mode, curve.fan, curve.enabled))

    def set_enabled(self, mode, on):
        self.enabled = on
        self.log.append(("enable", mode, on))


class FakeArmoury:
    def __init__(self, log, keys):
        self.log = log
        self.vals = dict(keys)

    def keys(self):
        return list(self.vals)

    def get(self, k):
        lo, hi = {"nv_dynamic_boost": (5, 20)}.get(k, (5, 150))
        return asusd.Limit(k, self.vals[k], lo, hi, hi)

    def set(self, k, v):
        self.log.append(("limit", k, v))
        self.vals[k] = v


@pytest.fixture
def ctl(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "PATH", tmp_path / "config.json")
    monkeypatch.setattr(sysfs, "ROOT", str(FIX / "gu605cw"))
    monkeypatch.setattr(power_profiles, "owns_platform_profile", lambda: False)
    monkeypatch.setattr(sensors, "FAN_MAX_RPM", sensors.FAN_MAX_RPM)   # the controller sets it per model
    from ghelper_linux import controller
    monkeypatch.setattr(controller.nvgpu, "gpu_present", lambda: False)

    def make(product="ROG Zephyrus G16 GU605CW_GU605CW", keys=None, fans=("CPU", "GPU"), backend="sysfs"):
        monkeypatch.setattr(model, "_current", model.Model({"product_name": product}))
        c = controller.Controller()
        c.log = []
        c.backend = backend
        c.platform = FakePlatform(c.log)
        c.fans = FakeFans(c.log, fans)
        c.armoury = FakeArmoury(c.log, keys or {"ppt_pl1_spl": 80, "ppt_pl2_sppt": 110, "nv_dynamic_boost": 20})
        c.sync, c.delay_scale = True, 0
        monkeypatch.setattr(c, "remember_mode", lambda m: None)
        return c
    return make


def test_set_mode_sequence_profile_then_curves_then_limits(ctl):
    c = ctl()
    mc = config.mode_cfg(c.cfg, "turbo")
    mc.update(auto_apply=True, auto_apply_power=True, limits={"ppt_pl1_spl": 70, "nv_dynamic_boost": 15})
    c.set_mode("turbo")
    kinds = [e[0] for e in c.log]
    assert kinds[0] == "profile"
    assert kinds.index("curve") < kinds.index("enable") < kinds.index("limit")
    assert ("limit", "ppt_pl1_spl", 70) in c.log and ("limit", "nv_dynamic_boost", 15) in c.log
    assert ("limit", "ppt_pl2_sppt", 110) not in c.log                   # not set for this mode
    assert c.custom_fans and c.custom_power == 70
    assert c.mode_label() == "Mode: Turbo+ 70W"


def test_custom_mode_uses_base_and_is_reported(ctl):
    c = ctl()
    m = power.add(c.cfg, "turbo")
    c.set_mode(m)
    assert ("profile", "turbo") in c.log
    assert c.mode() == m and c.mode_name() == "Custom 1" and c.mode_base() == "turbo"
    c.platform._mode = "silent"                     # changed elsewhere (Fn+F5 via asusd, PPD, asusctl)
    assert c.mode() == "silent"
    c.platform._mode = "turbo"
    assert c.mode() == m


def test_cycle_includes_custom_modes(ctl):
    c = ctl()
    m = power.add(c.cfg, "balanced")
    c.platform._mode = "turbo"
    c.cfg["performance_mode"] = "turbo"
    assert c.cycle_mode() == m
    assert c.cycle_mode() == "silent"


def test_curves_disabled_when_mode_does_not_apply_them(ctl):
    c = ctl(backend="asusd")
    c.fans.enabled = True                            # asusd re-applies its stored curve on every switch
    config.mode_cfg(c.cfg, "balanced")["auto_apply"] = False
    c.set_mode("balanced")
    assert ("enable", "balanced", False) in c.log
    assert not any(e[0] == "curve" and e[3] for e in c.log)


def test_fan_required_forces_curves_for_power(ctl):
    # GU605 is in IsFanRequired: power limits without 'Apply Fan Curve' still write the curve first
    c = ctl()
    config.mode_cfg(c.cfg, "turbo").update(auto_apply=False, auto_apply_power=True, limits={"ppt_pl1_spl": 60})
    c.set_mode("turbo")
    i_curve = next(i for i, e in enumerate(c.log) if e[0] == "curve" and e[3])
    i_limit = c.log.index(("limit", "ppt_pl1_spl", 60))
    assert i_curve < i_limit


def test_reset_required_switches_away_first(ctl):
    c = ctl(product="ROG Zephyrus G14 GA403UV_GA403UV")
    c.custom_power = 55                              # limits were customised before
    c.cfg["performance_mode"] = "balanced"
    config.mode_cfg(c.cfg, "balanced")["auto_apply_power"] = False
    c.set_mode("balanced")
    profiles = [e[1] for e in c.log if e[0] == "profile"]
    assert profiles == ["turbo", "balanced"]         # ModeReset, then the real mode


def test_mid_fan_written_when_present(ctl):
    c = ctl(product="ROG Zephyrus G14 GA403UV_GA403UV", fans=("CPU", "GPU", "MID"))
    config.mode_cfg(c.cfg, "turbo")["auto_apply"] = True
    c.set_mode("turbo")
    assert {e[2] for e in c.log if e[0] == "curve"} == {"CPU", "GPU", "MID"}
    assert "mid" in c.fan_names()


def test_newer_apply_cancels_older_steps(ctl):
    c = ctl()
    config.mode_cfg(c.cfg, "turbo")["auto_apply"] = True
    c._gen = 5
    c._sequence("turbo", 4, False, "turbo", True)    # stale generation: stops after the GPU clocks
    assert not any(e[0] == "curve" for e in c.log)


def test_ppd_owns_profile_without_asusd(ctl, monkeypatch):
    c = ctl()
    sent = []
    monkeypatch.setattr(power_profiles, "owns_platform_profile", lambda: True)
    monkeypatch.setattr(power_profiles, "set_mode", lambda m: sent.append(m))
    monkeypatch.setattr(power_profiles, "daemon", lambda: "tuned-ppd")
    c.set_mode("silent")
    assert sent == ["silent"] and ("profile", "silent") not in c.log
    assert c.profile_owner() == "tuned-ppd"
    c.backend = "asusd"                              # asusd writes the kernel; PPD follows
    c.set_mode("turbo")
    assert ("profile", "turbo") in c.log and sent == ["silent"]


def test_ppd_profile_names():
    assert power_profiles.TO_PPD == {"silent": "power-saver", "balanced": "balanced", "turbo": "performance"}
    assert power_profiles.FROM_PPD["power-saver"] == "silent"


def test_ppd_offline(monkeypatch):
    monkeypatch.setenv("GHELPER_OFFLINE", "1")
    assert not power_profiles.available() and power_profiles.daemon() is None


def test_seed_takes_backend_curves_and_state(ctl):
    c = ctl(backend="asusd")
    c.fans.enabled = True
    c.seed_mode("turbo")
    mc = config.mode_cfg(c.cfg, "turbo")
    assert mc["auto_apply"] is True
    assert mc["fan_cpu"][:8] == [30, 40, 50, 60, 70, 80, 90, 100]
    assert mc["fan_cpu"][8:] == asusd.FanCurve("CPU", [0] * 8, [0, 20, 40, 60, 80, 100, 120, 140]).percent


def test_old_fppt_key_migrates(ctl):
    c = ctl()
    config.mode_cfg(c.cfg, "turbo")["limits"] = {"ppt_fppt": 90}
    assert c.mode_limits("turbo") == {"ppt_pl3_fppt": 90}


def test_remove_custom_mode_returns_to_balanced(ctl):
    c = ctl()
    m = c.add_mode()
    assert c.cfg["performance_mode"] == m
    c.remove_mode(m)
    assert c.cfg["performance_mode"] == "balanced" and not power.exists(c.cfg, m)


# ------------------------------------------------------------------ sysfs fan-curve write order
def test_sysfs_curve_write_leaves_custom_curve_enabled(monkeypatch, tmp_path):
    """asus-wmi clears a fan's 'enabled' on every point write and on any pwmN_enable=2, so points go
    first and enable=1 last, per fan, with no '2' in between (kernel asus-wmi.c fan_curve_*_store)."""
    root = tmp_path / "fix"
    shutil.copytree(FIX / "gu605cw", root)
    monkeypatch.setattr(sysfs, "ROOT", str(root))
    from ghelper_linux.backend.platform_sysfs import SysfsFanCurves
    writes = []
    real = sysfs.write
    monkeypatch.setattr(sysfs, "write", lambda p, v: (writes.append((p.rsplit("/", 1)[1], str(v))), real(p, v)))
    f = SysfsFanCurves()
    for name in ("CPU", "GPU"):
        f.set("turbo", asusd.FanCurve(name, [30, 40, 50, 60, 70, 80, 90, 100], [10] * 8, True))
    f.set_enabled("turbo", True)
    assert ("pwm1_enable", "2") not in writes and ("pwm2_enable", "2") not in writes
    last_point = max(i for i, w in enumerate(writes) if w[0].startswith("pwm1_auto"))
    assert writes.index(("pwm1_enable", "1")) > last_point
    assert all(c.enabled for c in f.get("turbo"))


# ------------------------------------------------------------------ threaded path, resume, old config
def test_threaded_apply_runs_the_whole_sequence(ctl):
    c = ctl()
    c.sync = False
    config.mode_cfg(c.cfg, "turbo").update(auto_apply=True, auto_apply_power=True, limits={"ppt_pl1_spl": 70})
    t = c.apply_mode("turbo")
    assert t is not None and not t.daemon
    t.join(10)
    assert not t.is_alive()
    kinds = [e[0] for e in c.log]
    assert kinds[0] == "profile" and kinds.index("enable") < kinds.index("limit")


def test_resume_reapplies_ryzen_settings(ctl, monkeypatch):
    c = ctl(product="ROG Zephyrus G14 GA403UV_GA403UV")
    monkeypatch.setattr(sysfs, "ROOT", str(FIX / "amd_ga403"))
    monkeypatch.setattr(ryzen, "available", lambda: True)
    sent = []
    monkeypatch.setattr(ryzen, "apply", lambda **kw: sent.append(kw) or "")
    config.mode_cfg(c.cfg, "balanced").update(auto_uv=True, cpu_uv=-10, igpu_uv=-5, cpu_temp=85)
    c.apply_mode_settings("balanced")                # app.py on_resume
    assert sent and sent[-1]["coall"] == -10 and sent[-1]["tctl"] == 85
    assert ("profile", "balanced") not in c.log      # resume doesn't switch the firmware mode


def test_pre_port_config_keeps_working(ctl):
    """Config written before custom modes: base modes only, limits incl. the old ppt_fppt name, no curves."""
    c = ctl(backend="asusd")
    c.cfg.update({"performance_mode": "turbo", "modes": {
        "turbo": {"auto_apply_power": True, "limits": {"ppt_pl1_spl": 70, "ppt_fppt": 100, "nv_dynamic_boost": 15},
                  "cpu_boost": 1, "gpu_core": 100, "gpu_memory": 200, "gpu_clock_limit": 0}}})
    c.fans.enabled = True
    c.platform._mode = "turbo"
    assert c.modes() == ["silent", "balanced", "turbo"] and c.mode() == "turbo"
    c.set_mode("turbo")
    mc = config.mode_cfg(c.cfg, "turbo")
    assert mc["auto_apply"] is True and len(mc["fan_cpu"]) == 16      # seeded from asusd
    assert c.mode_limits("turbo")["ppt_pl3_fppt"] == 100
    assert ("limit", "ppt_pl1_spl", 70) in c.log and ("limit", "nv_dynamic_boost", 15) in c.log


def test_cycle_debounce_applies_only_the_last_press(ctl):
    c = ctl()
    c.sync = False
    c.cfg["mode_delay"] = 50
    shown = []
    c.platform._mode = "balanced"
    assert c.cycle_mode(notify=shown.append) == "turbo"
    assert c.cycle_mode(notify=shown.append) == "silent"    # counts from the pending mode, not the firmware
    timer = c._cycle_timer
    assert shown == ["Turbo mode", "Silent mode"] and not any(e[0] == "profile" for e in c.log)
    timer.join(5)
    for t in threading.enumerate():
        if t.name == "ghelper-mode":
            t.join(5)
    assert [e[1] for e in c.log if e[0] == "profile"] == ["silent"]


def test_asusd_unused_points_spread_to_100():
    c = [58, 62, 66, 70, 75, 80, 255, 255, 1, 6, 10, 17, 24, 35, 35, 35]
    assert power.spread_unused(c) == [58, 62, 66, 70, 75, 80, 90, 100, 1, 6, 10, 17, 24, 35, 35, 35]
    full = [20, 25, 39, 48, 59, 68, 80, 96] + [10] * 8
    assert power.spread_unused(full) == full


def test_limits_outside_the_firmware_range_are_clamped(ctl):
    """A Silent limit saved on battery (25 W) is below the charger's minimum: write the nearest allowed value."""
    c = ctl()
    c.armoury.get = lambda k: asusd.Limit(k, c.armoury.vals[k], 45, 85, 85)
    c.set_limit("ppt_pl1_spl", 25)
    c.set_limit("ppt_pl2_sppt", 200)
    assert ("limit", "ppt_pl1_spl", 45) in c.log and ("limit", "ppt_pl2_sppt", 85) in c.log
    c.log.clear()
    c.set_limit("ppt_pl1_spl", 30)                     # clamps to 45 again, which is already set: no write
    assert c.log == []


def test_slider_info_icon_shows_its_text(monkeypatch):
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QEnterEvent
    from PySide6.QtWidgets import QApplication, QToolTip

    from ghelper_linux.ui.fans import SliderRow
    QApplication.instance() or QApplication([])
    shown = []
    monkeypatch.setattr(QToolTip, "showText", lambda pos, text, w=None: shown.append(text))
    r = SliderRow("GPU Power")
    r.set_info("Linux can't lower this here.")
    assert not r.info.isHidden()
    r.s.setEnabled(False)                                  # the slider is greyed out, the icon isn't
    assert r.info.isEnabled()
    r.info.enterEvent(QEnterEvent(QPointF(1, 1), QPointF(1, 1), QPointF(1, 1)))
    assert len(shown) == 1 and "Linux can't lower this here." in shown[0]   # at once, no hover delay
    assert "<table width=" in shown[0]                     # wraps instead of running across the screen
    r.set_info(None)
    assert r.info.isHidden()


# ------------------------------------------------------------------ GPU Power through the firmware's own setter
def test_lockdown_level_and_raw_state(monkeypatch, tmp_path):
    (tmp_path / "sys/kernel/security").mkdir(parents=True)
    monkeypatch.setattr(sysfs, "ROOT", str(tmp_path))
    gu605cw = model.Model({"product_name": "ROG Zephyrus G16 GU605CW_GU605CW"})
    assert power.lockdown_level() == "none"                     # no lockdown LSM: not locked
    assert power.raw_tgp_state(gu605cw) == "raw"
    (tmp_path / "sys/kernel/security/lockdown").write_text("none [integrity] confidentiality\n")
    assert power.lockdown_level() == "integrity"
    assert power.raw_tgp_state(gu605cw) == "locked"
    (tmp_path / "sys/kernel/security/lockdown").write_text("[none] integrity confidentiality\n")
    assert power.raw_tgp_state(gu605cw) == "raw"
    assert power.raw_tgp_state(model.Model({"product_name": "ROG Zephyrus G16 GU605CP"})) is None
    assert power.raw_tgp_max(175, 80, 20) == 75                 # upstream: max - base - Dynamic Boost max
    assert power.raw_tgp_max(None, 80, 20) == power.RAW_TGP_FALLBACK_MAX
    monkeypatch.setattr("platform.release", lambda: "7.3.8-1-cachyos-eac")
    assert power.lockdown_by_eac()
    monkeypatch.setattr("platform.release", lambda: "7.3.8-1-cachyos")
    assert not power.lockdown_by_eac()


def test_raw_tgp_bypasses_the_kernel_range(ctl, monkeypatch):
    c = ctl(keys={"nv_tgp": 110, "nv_base_tgp": 80, "nv_dynamic_boost": 20})
    c._raw_tgp_state = "raw"
    monkeypatch.setattr(c, "raw_tgp_range", lambda: (0, 75, 20))
    sent = []
    monkeypatch.setattr(controller_mod().sysfs, "ROOT", "")     # past the simulation guard
    monkeypatch.setattr(controller_mod().nvgpu, "_helper", lambda *a: sent.append(a) or "")
    monkeypatch.setattr(controller_mod().sensors, "on_battery", lambda: False)
    assert c.limit_range("nv_tgp") == (0, 75, 20)
    lim = c.mode_limits(c.mode())
    lim["nv_tgp"] = 110                                         # an old value in the kernel's 80-110 units
    c.set_gpu_power(c.mode())
    assert sent == []                                           # never sent as watts over the base
    assert not [x for x in c.log if x[:2] == ("limit", "nv_tgp")]   # nor written to asus-armoury
    lim["nv_tgp_raw"] = 90
    c.set_gpu_power(c.mode())
    assert sent == [("tgp-raw", 75)]                            # clamped to the Windows range, through the helper
    c.set_gpu_power(c.mode())
    assert sent[-1] == ("tgp-raw", 75) and len(sent) == 2        # rewritten every time: the firmware resets it
    monkeypatch.setattr(controller_mod().sensors, "on_battery", lambda: True)
    c.set_gpu_power(c.mode())
    assert len(sent) == 2                                       # on battery the firmware's value stays


def test_raw_tgp_probe_failure_greys_it_out(ctl, monkeypatch):
    c = ctl(keys={"nv_tgp": 110, "nv_base_tgp": 80, "nv_dynamic_boost": 20})
    monkeypatch.setattr(controller_mod().sysfs, "ROOT", "")
    monkeypatch.setattr(power, "raw_tgp_state", lambda m: "raw")

    def old_helper(*a):
        raise RuntimeError("Root helper for G-Helper Linux (run through pkexec). ...")
    monkeypatch.setattr(controller_mod().nvgpu, "_helper", old_helper)
    assert c.raw_tgp() == "unavailable" and c.raw_tgp_error.startswith("Root helper")
    c2 = ctl(keys={"nv_tgp": 110, "nv_base_tgp": 80, "nv_dynamic_boost": 20})
    monkeypatch.setattr(controller_mod().nvgpu, "_helper", lambda *a: "20 75")
    assert c2.raw_tgp() == "raw" and c2.raw_tgp_now == 20 and c2.raw_tgp_range() == (0, 75, 20)


def test_raw_tgp_never_reaches_pkexec_on_simulated_hardware(ctl, monkeypatch):
    c = ctl(keys={"nv_tgp": 110, "nv_base_tgp": 80, "nv_dynamic_boost": 20})
    c._raw_tgp_state = "raw"
    monkeypatch.setattr(c, "raw_tgp_range", lambda: (0, 75, 20))
    monkeypatch.setattr(controller_mod().nvgpu, "_helper", lambda *a: pytest.fail("pkexec in a simulation"))
    c.set_raw_tgp(40)


def controller_mod():
    from ghelper_linux import controller
    return controller


def test_gpu_power_locked_by_eac_message(monkeypatch):
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from ghelper_linux.ui import fans as fans_ui
    texts = []
    monkeypatch.setattr(fans_ui.SliderRow, "set_info", lambda self, t: texts.append(t))
    row = fans_ui.SliderRow("GPU Power")
    row.set(110, 80, 110)

    class Ctl:
        model = model.Model({"product_name": "ROG Zephyrus G16 GU605CW_GU605CW"})

        @staticmethod
        def raw_tgp():
            return "locked"

    class Win:
        gpu_rows = {"nv_tgp": row}
        base_tgp, gpu_max_w, ctl = 80, 175, Ctl()
    for eac, needle in ((True, "locked down by the EAC (anti-cheat) kernel"), (False, "kernel's lockdown mode")):
        monkeypatch.setattr(power, "lockdown_by_eac", lambda e=eac: e)
        w = Win()
        w._tgp_args = lambda w=w: fans_ui.FansWindow._tgp_args(w)
        w._tgp_fmt = lambda v, w=w: fans_ui.FansWindow._tgp_fmt(w, v)
        fans_ui.FansWindow._tgp_tooltip(w)
        assert needle in texts[-1] and "Core Clock Limit" in texts[-1]
        assert not row.s.isEnabled()


def test_no_gpu_limit_writes_in_eco(ctl, monkeypatch):
    """Each one wakes the NVIDIA GPU for ~20 s; they are applied when Eco ends (App.update_tray)."""
    c = ctl()
    config.mode_cfg(c.cfg, "balanced")["limits"] = {"nv_dynamic_boost": 15}
    monkeypatch.setattr(controller_mod().gfx, "mode", lambda: "eco")
    c.set_gpu_power("balanced")
    assert c.log == []
    monkeypatch.setattr(controller_mod().gfx, "mode", lambda: "standard")
    c.set_gpu_power("balanced")
    assert c.log == [("limit", "nv_dynamic_boost", 15)]


def test_following_an_outside_change_does_not_write_the_profile_again(ctl, monkeypatch):
    c = ctl()
    monkeypatch.setattr(controller_mod().sensors, "on_battery", lambda: False)
    config.mode_cfg(c.cfg, "turbo").update(auto_apply=True)
    c.platform._mode = "turbo"                          # Fn+F5 in the kernel
    c.follow_mode("turbo")
    assert c.cfg["performance_mode"] == "turbo"
    assert not [x for x in c.log if x[0] == "profile"]
    assert [x for x in c.log if x[0] == "curve"]        # the profile write dropped the fan curve: applied again
    n = len(c.log)
    c.follow_mode("turbo")                              # the same change, already handled as a charger change
    assert len(c.log) == n


def test_mode_reset_is_marked_as_a_hop(ctl):
    c = ctl(product="ROG Zephyrus G14 GA403UV_GA403UV")
    if not c.model.is_reset_required:
        pytest.skip("model rule changed")
    c.set_mode("turbo")
    c.custom_power, seen = 70, []
    real = c.platform.set_mode
    c.platform.set_mode = lambda m: (seen.append((m, c.mode_hops)), real(m))
    c.set_mode("turbo")
    assert seen[0] == ("balanced", 1) and c.mode_hops == 0 and c.platform.mode() == "turbo"


def test_a_new_mode_cancels_the_last_ones_gpu_power(ctl):
    import threading
    c = ctl()
    fired = []
    c._raw_tgp_timer = t = threading.Timer(30, fired.append, args=(1,))
    t.start()
    c.set_mode("silent")
    assert t.finished.is_set() and not fired


def test_slider_queue_keeps_order_and_only_the_newest_value():
    import threading
    import time
    from PySide6.QtWidgets import QApplication

    from ghelper_linux.ui.peripherals_widgets import Queue
    app = QApplication.instance() or QApplication([])
    q, gate, ran, done = Queue(), threading.Event(), [], []

    def slow():
        gate.wait(10)
        ran.append("first")
    q.submit("cpu", slow)
    time.sleep(0.05)
    for v in (1, 2, 3):
        q.submit("cpu", lambda v=v: ran.append(v) or v, done.append)
    q.submit("gpu", lambda: 1 / 0, done.append)
    gate.set()
    end = time.monotonic() + 10
    while len(done) < 2 and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.002)
    assert ran == ["first", 3]
    assert done[0] == 3 and isinstance(done[1], ZeroDivisionError)


def test_sub_minimum_cpu_power_limits_use_ryzenadj(ctl, monkeypatch):
    from ghelper_linux.backend.asusd import Limit
    c = ctl(product="ROG Zephyrus G14 GA403WR_GA403WR")
    fw = {"ppt_pl1_spl": Limit("ppt_pl1_spl", 15, 15, 80, 80),
          "ppt_pl2_sppt": Limit("ppt_pl2_sppt", 25, 25, 80, 80),
          "ppt_pl3_fppt": Limit("ppt_pl3_fppt", 35, 35, 80, 80)}
    monkeypatch.setattr(c.armoury, "keys", lambda: list(fw))
    monkeypatch.setattr(c.armoury, "get", lambda k: fw[k])

    # Intel / no ryzenadj: firmware floor is preserved
    monkeypatch.setattr(ryzen, "available", lambda: False)
    assert c.limit_range("ppt_pl1_spl") == (15, 80, 80)

    # AMD with ryzenadj: slider floor drops to model minimum (5W), sub-min limits apply via ryzenadj
    monkeypatch.setattr(ryzen, "available", lambda: True)
    applied = []
    monkeypatch.setattr(ryzen, "apply", lambda **kw: applied.append(kw) or "")
    assert c.limit_range("ppt_pl1_spl") == (5, 80, 80)

    config.mode_cfg(c.cfg, "silent")["limits"] = {"ppt_pl1_spl": 0, "ppt_pl2_sppt": 14, "ppt_pl3_fppt": 15}
    c.set_power("silent")
    assert applied == [{"stapm": 5, "slow": 14, "fast": 15}]
    assert c.custom_power == 5

    # Back up to exactly the firmware's minimum: the attributes hold it already, so only ryzenadj can raise the CPU
    applied.clear()
    config.mode_cfg(c.cfg, "silent")["limits"] = {"ppt_pl1_spl": 15, "ppt_pl2_sppt": 25, "ppt_pl3_fppt": 35}
    c.set_power("silent")
    assert applied == [{"stapm": 15, "slow": 25, "fast": 35}] and c.custom_power == 15

    # the same when the lower limit is from before this app started
    applied.clear()
    c._ryzen_low = False
    c.set_power("silent")
    assert applied == [{"stapm": 15, "slow": 25, "fast": 35}]

    # one limit below, another above what the firmware allows on battery: that one stays within the firmware's range
    applied.clear()
    fw["ppt_pl3_fppt"] = Limit("ppt_pl3_fppt", 35, 35, 45, 45)
    config.mode_cfg(c.cfg, "silent")["limits"] = {"ppt_pl1_spl": 10, "ppt_pl2_sppt": 30, "ppt_pl3_fppt": 80}
    c.set_power("silent")
    assert applied == [{"stapm": 10, "slow": 30, "fast": 45}]
    fw["ppt_pl3_fppt"] = Limit("ppt_pl3_fppt", 35, 35, 80, 80)

    # Above firmware floor: once more to lift the lower limit, then ryzenadj is not invoked
    config.mode_cfg(c.cfg, "balanced")["limits"] = {"ppt_pl1_spl": 35, "ppt_pl2_sppt": 45, "ppt_pl3_fppt": 45}
    c.set_power("balanced")
    applied.clear()
    config.mode_cfg(c.cfg, "balanced")["limits"] = {"ppt_pl1_spl": 35, "ppt_pl2_sppt": 45, "ppt_pl3_fppt": 45}
    c.set_power("balanced")
    assert applied == []

    # Failure (e.g. Kernel Lockdown) is shown until the next apply, and only when something is really wrong
    monkeypatch.setattr(ryzen, "apply", lambda **kw: (_ for _ in ()).throw(RuntimeError("lockdown")))
    mc = config.mode_cfg(c.cfg, "silent")
    mc.update(auto_apply_power=True, limits={"ppt_pl1_spl": 10})
    c.auto_power("silent")
    assert "ryzenadj" in c.power_result
    mc["limits"] = {"ppt_pl1_spl": 15}          # the firmware's own minimum, already set: nothing failed
    c.auto_power("silent")
    assert c.power_result == ""


def test_fans_window_hides_gpu_tab_in_eco(ctl, monkeypatch):
    from PySide6.QtWidgets import QApplication
    from ghelper_linux.ui import fans
    app = QApplication.instance() or QApplication([])
    c = ctl(product="ROG Zephyrus G14 GA403WR_GA403WR")
    monkeypatch.setattr(c.armoury, "keys", lambda: ["nv_tgp", "ppt_pl1_spl"])
    monkeypatch.setattr(fans.nvgpu, "gpu_present", lambda: False)
    eco = [False]
    monkeypatch.setattr(c, "gpu_off", lambda: eco[0])

    win = fans.FansWindow(c)
    try:
        assert not win.btn_gpu.isHidden()
        win.show_tab(1)
        assert win.pages.currentIndex() == 1
        eco[0] = True
        win._update_gpu_tab()
        assert win.btn_gpu.isHidden() and win.pages.currentIndex() == 0
        eco[0] = False
        win._update_gpu_tab()
        assert not win.btn_gpu.isHidden()

        # the 1 s timer goes by the mode the tray read last and never asks cardwired itself
        def asked():
            raise AssertionError("cardwired asked from the timer")
        monkeypatch.setattr(c, "gpu_off", asked)
        monkeypatch.setattr(fans.gfx, "mode", asked)
        win._shown_mode = win.mode
        for last, hidden in (("eco", True), ("eco", True), ("standard", False), (None, False)):
            monkeypatch.setattr(fans.gfx, "_last_mode", [last])
            win.check_mode()
            assert win.btn_gpu.isHidden() is hidden

        # a power limit error goes away once a later apply works, with or without a fan curve
        c.power_result = "ryzenadj: lockdown"
        win.after_apply()
        assert "lockdown" in win.lab_result.text()
        c.power_result = ""
        win.after_apply()
        assert win.lab_result.text() == ""
    finally:
        win.close()
        app.processEvents()
