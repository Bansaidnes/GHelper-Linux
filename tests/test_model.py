"""Model predicates and limits, checked against upstream AppConfig/AsusACPI behaviour."""
from ghelper_linux.model import Model


def m(name, bios="", cfg=None):
    return Model({"product_name": name, "bios_version": bios}, cfg or {})


def test_gu605cw():
    x = m("ROG Zephyrus G16 GU605CW_GU605CW", "GU605CW.311")
    assert (x.bios, x.bios_model, x.short) == ("311", "GU605CW", "ROG Zephyrus G16 GU605CW")
    assert x.is_slash and not x.is_slash_long and x.is_oled and x.is_charge_limit_6080 and x.is_fan_required
    assert x.dynamic_boost20 and x.limits.max_gpu_boost == 20
    assert not (x.is_tuf or x.is_ally or x.is_strix or x.is_anime_matrix or x.no_gpu)
    assert x.charge_limits()[0] == 60 and x.snap_charge_limit(83) == 80 and x.snap_charge_limit(90) == 100


def test_dynamic_boost_order():
    # GU605CP is in both DynamicBoost20 (GU605) and DynamicBoost15; upstream applies 15 last
    assert m("ROG Zephyrus G16 GU605CP").limits.max_gpu_boost == 15


def test_families():
    assert m("ROG Zephyrus G14 GA402XV").is_anime_matrix
    assert m("ROG Zephyrus G14 GA402XV").limits.max_total == 90          # IsCPULight
    assert m("ASUS TUF Gaming A15 FA507NV").is_tuf and m("ASUS TUF Gaming A15 FA507NV").is_inverted_fn_lock
    ally = m("ROG Ally RC71L_RC71L")
    assert ally.is_ally and ally.is_amd_igpu and ally.limits.max_total == 50 and not ally.is_xbox_ally
    assert m("ROG Xbox Ally X RC73XA").is_xbox_ally
    strix = m("ROG Strix SCAR 16 G634JZR")
    assert strix.is_strix and strix.is_intel_hx and strix.is_force_miniled and strix.limits.max_total == 175
    assert m("ROG Zephyrus G16 GU606AP").is_slash_long
    assert m("Zenbook 14 UX3405MA").is_vivo_zen_pro and m("Zenbook 14 UX3405MA").is_hardware_fn_lock
    assert m("ROG Flow Z13 GZ302EA").no_gpu and m("ROG Flow Z13 GZ302EA").limits.max_total == 93


def test_charge_limit_tuf_exceptions():
    assert m("ASUS TUF Gaming A15 FA507NV").is_charge_limit_6080
    assert not m("ASUS TUF Gaming A16 FA617XS").is_charge_limit_6080
    assert m("Zenbook 14").charge_limits() == list(range(40, 101, 5))


def test_config_flags():
    assert m("Zenbook", cfg={"no_rgb": 1}).is_white
    assert m("ROG Zephyrus G16 GU605CW").is_standard_force_fix
    assert not m("ROG Zephyrus G16 GU605CW", cfg={"standard_force_fix": 0}).is_standard_force_fix
    assert m("ROG Strix G513QY", cfg={"no_gpu": 1}).no_gpu
