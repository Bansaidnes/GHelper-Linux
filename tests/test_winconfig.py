"""Import of custom modes from Windows G-Helper's config.json."""
import json

from ghelper_linux.backend import power, winconfig

WIN = {
    "mode_base_3": 1, "mode_name_3": "Custom 1",
    "fan_profile_cpu_3": "14-3F-44-48-4C-50-54-62-11-1A-22-29-34-43-51-5A",
    "fan_profile_gpu_3": "14-3F-44-48-4C-50-54-62-16-1F-26-2D-39-47-55-5F",
    "limit_total_3": 80, "limit_slow_3": 80, "limit_fast_3": 80, "limit_cpu_3": 80,
    "auto_apply_power_3": 1, "gpu_core_3": 100,
    "limit_total_1": 120,                                   # built-in Turbo: not imported
}


def test_custom_mode_converted():
    m = winconfig.custom_modes(WIN)[3]
    assert m["base"] == "turbo" and m["name"] == "Custom 1"
    assert m["fan_cpu"] == [20, 63, 68, 72, 76, 80, 84, 98, 17, 26, 34, 41, 52, 67, 81, 90]
    assert m["limits"] == {"ppt_pl1_spl": 80, "ppt_pl2_sppt": 80, "ppt_pl3_fppt": 80, "ppt_apu_sppt": 80}
    assert m["auto_apply_power"] is True and "auto_apply" not in m
    assert m["gpu_core"] == 100


def test_import_adds_once(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps(WIN), encoding="utf-8-sig")     # upstream writes a BOM
    cfg = {"modes": {"turbo": {"limits": {"ppt_pl1_spl": 75}}}}
    assert winconfig.import_file(cfg, str(p)) == ["Custom 1"]
    assert power.exists(cfg, "custom3") and power.name(cfg, "custom3") == "Custom 1"
    assert cfg["modes"]["turbo"] == {"limits": {"ppt_pl1_spl": 75}}
    assert winconfig.import_file(cfg, str(p)) == []          # same name: not added twice


def test_bad_curve_ignored():
    assert winconfig.parse_curve("zz-00") is None
    assert winconfig.parse_curve("00-" * 15 + "00") is None
