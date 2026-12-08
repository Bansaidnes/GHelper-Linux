"""All mouse models of G-Helper (app/Peripherals/Mouse/Models/*.cs), in PeripheralsProvider.DetectAllAsusMice order.

Each entry is a MouseSpec; sub-classes upstream (wired variants, special editions) are `variant()`s."""
from __future__ import annotations

from . import values as v
from .spec import ALL_MODES, LEGACY, R4, HZ, MouseSpec, q
from .values import Mode, Zone

M = Mode
Z = Zone
S, B, CC, RB, RE, CO, BS, OFF = (M.STATIC, M.BREATHING, M.COLOR_CYCLE, M.RAINBOW, M.REACT, M.COMET,
                                 M.BATTERY_STATE, M.OFF)
SBCR = frozenset({S, B, CC, RE})
SBCR_BS_OFF = frozenset({S, B, CC, RE, BS, OFF})
ZONES3 = (Z.LOGO, Z.SCROLLWHEEL, Z.UNDERGLOW)

MODELS: dict[str, MouseSpec] = {}


def add(key: str, spec: MouseSpec) -> MouseSpec:
    MODELS[key] = spec
    return spec


# ------------------------------------------------------------------------------------------ ROG Chakram
chakram = add("chakram", MouseSpec(
    "ROG Chakram (Wireless)", 0x18E5, iface=0, wireless=True, profiles=3, dpi_profiles=4, max_dpi=16_000, dpi_inc=100,
    polling=R4, debounce=True, lift_off=True, rgb=True, max_brightness=4, zones=ZONES3, auto_off=True,
    angle_snap=True, low_batt=True, low_batt_step=25, low_batt_max=100, battery_scale=25, lowbatt_scale=25,
    light_read="multi", light_extras=True, dpi_switch=False, bindings="chakram", slots="chakram",
    write_only=frozenset({8, 9, 10, 11})))
add("chakram_wired", chakram.variant(name="ROG Chakram (Wired)", pid=0x18E3, wireless=False))
add("chakram_x", MouseSpec(
    "ROG Chakram X (Wireless)", 0x1A1A, iface=0, wireless=True, profiles=5, dpi_profiles=4, max_dpi=36_000, xy_dpi=True,
    polling=(HZ.HZ250, HZ.HZ500, HZ.HZ1000), debounce=True, lift_off=True, rgb=True, zones=ZONES3, auto_off=True,
    angle_snap=True, angle_tune=True, low_batt=True, dpi_colors=True, bindings="chakramx", slots="chakramx",
    write_only=frozenset({6, 7, 8, 9}), bindings_read="chakramx"))
add("chakram_x_wired", MODELS["chakram_x"].variant(
    name="ROG Chakram X (Wired)", pid=0x1A18, wireless=False,
    polling=(HZ.HZ250, HZ.HZ500, HZ.HZ1000, HZ.HZ2000, HZ.HZ4000, HZ.HZ8000)))

# ------------------------------------------------------------------------------------------ Gladius III
gl3_aim = add("gladius3_aimpoint", MouseSpec(
    "ROG Gladius III Aimpoint (Wireless)", 0x1A72, iface=0, wireless=True, profiles=5, dpi_profiles=4, max_dpi=36_000,
    xy_dpi=True, polling=R4, booster=True, debounce=True, lift_off=True, rgb=True, zones=ZONES3, auto_off=True,
    angle_snap=True, angle_tune=True, low_batt=True, dpi_colors=True))
add("gladius3_aimpoint_wired", gl3_aim.variant(name="ROG Gladius III Aimpoint (Wired)", pid=0x1A70, wireless=False))
gl3_eva2 = add("gladius3_eva2", gl3_aim.variant(
    name="ROG Gladius III Eva 2 (Wireless)", pid=0x1B0C, zones=(Z.LOGO,),
    modes=frozenset({S, B, CC, RE, CO, BS})))
add("gladius3_eva2_wired", gl3_eva2.variant(name="ROG Gladius III Eva 2 (Wired)", pid=0x1B0A, wireless=False))

# ------------------------------------------------------------------------------------------ Gladius II
gl2_origin = add("gladius2_origin", MouseSpec(
    "Gladius II Origin", 0x1877, iface=2, profiles=1, dpi_profiles=2, max_dpi=12_000, dpi_inc=100, polling=R4,
    rgb=True, max_brightness=4, zones=ZONES3, modes=frozenset({S, B, CC, RB, RE, CO}), has_battery=False,
    angle_snap=True, debounce=True, lift_off=True, quirks=LEGACY, light_read="multi", light_extras=True,
    light_write="gladius", dpi_switch=True))
add("gladius2_origin_pink", gl2_origin.variant(
    name="Gladius II PNK LTD", pid=0x18CD, profiles=3, zones=(Z.SCROLLWHEEL, Z.UNDERGLOW),
    light_read="pink", light_write="pink"))
add("gladius2_origin_cod", gl2_origin.variant(name="Gladius II Origin COD", pid=0x18B1))
add("gladius2", gl2_origin.variant(name="Gladius II Origin", pid=0x1845, profiles=3))
impact2 = MouseSpec(
    "ROG Strix Impact II", 0x18E1, iface=0, profiles=3, dpi_profiles=4, max_dpi=6_200, dpi_inc=100, polling=R4,
    rgb=True, max_brightness=4, zones=ZONES3, modes=SBCR, react_index=0x03, has_battery=False, angle_snap=True,
    debounce=True, light_read="multi", dpi_switch=True)
add("gladius2_core", impact2.variant(name="ROG Gladius II Core", pid=0x18DD, zones=(Z.LOGO, Z.SCROLLWHEEL)))
add("gladius2_wireless", MouseSpec(
    "Gladius II Wireless", 0x18A0, iface=2, wireless=True, profiles=1, dpi_profiles=2, max_dpi=16_000, dpi_inc=100,
    polling=R4, rgb=True, max_brightness=4, zones=(Z.LOGO, Z.SCROLLWHEEL),
    modes=frozenset({S, B, CC, RE, BS}), auto_off=True, angle_snap=True, angle_tune=True, debounce=True,
    low_batt=True, low_batt_step=25, battery_scale=25, quirks=LEGACY, light_read="multi", light_extras=True,
    light_write="gladius", dpi_switch=True))

# ------------------------------------------------------------------------------------------ Keris
keris_w = add("keris_wireless", MouseSpec(
    "ROG Keris (Wireless)", 0x1960, iface=0, wireless=True, profiles=3, dpi_profiles=4, max_dpi=16_000, dpi_inc=100,
    polling=R4, lift_off=True, rgb=True, max_brightness=4, zones=(Z.LOGO, Z.SCROLLWHEEL), modes=SBCR_BS_OFF,
    off_index=0xFF, auto_off=True, angle_snap=True, low_batt=True, battery_scale=25, lowbatt_scale=25,
    debounce=True, dpi_switch=False, quirks=q("liftoff5")))
add("keris_wireless_wired", keris_w.variant(name="ROG Keris (Wired)", pid=0x195E, wireless=False))
add("keris", keris_w.variant(name="ROG Keris", pid=0x195C, wireless=False, has_battery=False, low_batt=False,
                             auto_off=False))
add("keris_eva", keris_w.variant(name="ROG Keris EVA Edition", pid=0x1A59))
add("keris_eva_wired", keris_w.variant(name="ROG Keris EVA Edition (Wired)", pid=0x1A57, wireless=False))

# ------------------------------------------------------------------------------------------ TUF M4 / TX
m4_air = add("tuf_m4_air", MouseSpec(
    "TUF GAMING M4 Air", 0x1A03, iface=0, profiles=3, dpi_profiles=4, max_dpi=16_000, dpi_inc=100, polling=R4,
    lift_off=True, angle_snap=True, has_battery=False))
m4w = MouseSpec(
    "TUF GAMING M4 (Wireless)", 0x19F4, iface=0, wireless=True, profiles=3, dpi_profiles=4, max_dpi=12_000,
    dpi_inc=100, polling=R4, debounce=True, auto_off=True, angle_snap=True, low_batt=True, dpi_switch=True)
add("tuf_m4_wireless", m4w)
add("tx_gaming_cn", m4w.variant(name="TX GAMING MOUSE (Wireless)", pid=0x1A8D))
tx_mini = m4w.variant(name="TX GAMING MOUSE Mini (Wireless)", pid=0x1AF5, dpi_inc=50, xy_dpi=True)
add("tx_mini", tx_mini)
add("tx_mini_wired", tx_mini.variant(name="TX GAMING MOUSE Mini (Wired)", pid=0x1AF3, wireless=False))
miku = tx_mini.variant(name="TUF GAMING Mini Miku Edition (Wireless)", pid=0x1C57, rgb=True)
add("tuf_miku", miku)
add("tuf_miku_wired", miku.variant(name="TUF GAMING Mini Miku Edition (Wired)", pid=0x1C56, wireless=False))

# ------------------------------------------------------------------------------------------ Strix Impact II
add("strix_impact2_wireless", MouseSpec(
    "ROG Strix Impact II (Wireless)", 0x1949, iface=0, wireless=True, profiles=3, dpi_profiles=4, max_dpi=16_000,
    dpi_inc=100, polling=R4, lift_off=True, rgb=True, max_brightness=4, zones=(Z.LOGO, Z.SCROLLWHEEL),
    modes=SBCR_BS_OFF, off_index=0xFF, auto_off=True, angle_snap=True, low_batt=True, battery_scale=25,
    lowbatt_scale=25, debounce=True, dpi_switch=False, light_read="multi", quirks=q("liftoff5")))
add("strix_impact2_wired", MODELS["strix_impact2_wireless"].variant(
    name="ROG Strix Impact II (Wired)", pid=0x1947, wireless=False))

# ------------------------------------------------------------------------------------------ Gladius III (non-Aimpoint)
gl3w = add("gladius3_wireless", MouseSpec(
    "ROG Gladius III (Wireless)", 0x197F, iface=0, wireless=True, profiles=5, dpi_profiles=4, max_dpi=26_000,
    polling=R4, debounce=True, lift_off=True, rgb=True, zones=ZONES3, auto_off=True, angle_snap=True, low_batt=True))
add("gladius3_wired", gl3w.variant(name="ROG Gladius III (Wired)", pid=0x197D, wireless=False))
add("gladius3", gl3w.variant(
    name="ROG Gladius III", pid=0x197B, wireless=False, auto_off=False, low_batt=False, has_battery=False,
    modes=frozenset({S, B, CC, RB, RE, CO})))

# ------------------------------------------------------------------------------------------ Harpe
aimlab = MouseSpec(
    "ROG Harpe Ace Aim Lab Edition (Wireless)", 0x1A94, iface=0, wireless=True, profiles=5, dpi_profiles=4,
    max_dpi=36_000, min_dpi=50, xy_dpi=True, polling=R4, booster=True, debounce=True, lift_off=True, rgb=True,
    zones=(Z.SCROLLWHEEL,), modes=SBCR_BS_OFF, auto_off=True, angle_snap=True, angle_tune=True, tune_min=-30,
    tune_max=30, low_batt=True, dpi_colors=True, accel=True, decel=True, max_accel=9, max_decel=9)
add("harpe_ace_aimlab", aimlab)
add("harpe_ace_aimlab_wired", aimlab.variant(name="ROG Harpe Ace Aim Lab Edition (Wired)", pid=0x1A92, wireless=False))
add("harpe_ace_extreme_wired", aimlab.variant(name="ROG Harpe Ace Extreme (Wired)", pid=0x1B67, wireless=False,
                                              max_dpi=42_000))
mini = MouseSpec(
    "Harpe Ace Mini (Wired)", 0x1B63, iface=0, packet_size=64, profiles=5, dpi_profiles=4, change_dpi_count=True,
    max_dpi=42_000, xy_dpi=True, polling=R4, booster=True, lift_off=True, rgb=True, zones=(Z.SCROLLWHEEL,),
    modes=SBCR_BS_OFF, auto_off=True, angle_snap=True, angle_tune=True, tune_step=5, low_batt=True, dpi_colors=True)
add("harpe_ace_mini_wired", mini)
add("harpe_mini_core", mini.variant(
    name="ROG Harpe Mini Core", pid=0x1C8F, max_dpi=12_000, xy_dpi=False, has_battery=False, auto_off=False,
    low_batt=False, modes=frozenset({S, B, CC, RE, OFF})))

# ------------------------------------------------------------------------------------------ TUF M3 / M5
tuf_m3 = add("tuf_m3", MouseSpec(
    "TUF GAMING M3", 0x1910, iface=1, profiles=1, dpi_profiles=4, max_dpi=7_000, dpi_inc=100, polling=R4,
    has_battery=False, rgb=True, max_brightness=4, zones=(Z.LOGO,), modes=SBCR, react_index=0x03, angle_snap=True,
    debounce=True, dpi_switch=True))
add("tuf_m3_gen2", tuf_m3.variant(
    name="TUF GAMING M3 (Gen II)", pid=0x1A9B, iface=2, max_brightness=100, max_dpi=8_000, min_dpi=100, dpi_inc=50,
    dpi_colors=True, quirks=q("dpi_plus1", "dpi_alt_cmds")))
add("tuf_m5", MouseSpec(
    "TUF GAMING M5", 0x1898, iface=2, profiles=3, dpi_profiles=2, max_dpi=6_200, dpi_inc=100, polling=R4,
    has_battery=False, rgb=True, max_brightness=4, zones=(Z.LOGO,), modes=SBCR, react_index=0x03, angle_snap=True,
    debounce=True, dpi_switch=True, quirks=LEGACY))

# ------------------------------------------------------------------------------------------ Keris Aimpoint / II
aim_k = add("keris_aimpoint", MouseSpec(
    "ROG Keris Wireless Aimpoint (Wireless)", 0x1A68, iface=0, wireless=True, profiles=5, dpi_profiles=4,
    max_dpi=36_000, xy_dpi=True, polling=R4, booster=True, debounce=True, lift_off=True, rgb=True, zones=(Z.LOGO,),
    modes=frozenset({S, B, CC, BS, RE}), auto_off=True, angle_snap=True, angle_tune=True, low_batt=True,
    dpi_colors=True))
add("keris_aimpoint_wired", aim_k.variant(name="ROG Keris Wireless Aimpoint (Wired)", pid=0x1A66, wireless=False))
k2ace = add("keris2_ace", MouseSpec(
    "ROG Keris II Ace (Wired)", 0x1B16, iface=0, wireless=True, profiles=5, dpi_profiles=4, max_dpi=42_000,
    xy_dpi=True, polling=R4, booster=True, lift_off=True, rgb=True, zones=(Z.LOGO,),
    modes=SBCR_BS_OFF, auto_off=True, angle_snap=True, angle_tune=True, tune_step=5, low_batt=True,
    dpi_colors=True))
k2o = add("keris2_origin", MouseSpec(
    "ROG Keris II Origin (Wired)", 0x1C0C, iface=0, wireless=True, packet_size=64, profiles=5, dpi_profiles=4,
    change_dpi_count=True, max_dpi=42_000, xy_dpi=True, polling=R4, booster=True, lift_off=True, rgb=True,
    zones=ZONES3, modes=SBCR_BS_OFF, zone_any_mode=True, auto_off=True, angle_snap=True, angle_tune=True,
    tune_step=5, low_batt=True, dpi_colors=True))
add("keris2_origin_kjp", k2o.variant(name="ROG Keris II Origin KJP (Wired)", pid=0x1D4C))
add("harpe2_ace_wired", MouseSpec(
    "ROG HARPE II ACE (Wired)", 0x1C69, iface=0, packet_size=64, profiles=5, dpi_profiles=4, max_dpi=42_000,
    xy_dpi=True, dpi_colors=True, change_dpi_count=True, auto_off=True, low_batt=True,
    polling=(HZ.HZ125, HZ.HZ250, HZ.HZ500, HZ.HZ1000, HZ.HZ2000, HZ.HZ4000, HZ.HZ8000), lift_off=True,
    angle_snap=True, angle_tune=True, motion_sync=True, rgb=True, zones=(Z.SCROLLWHEEL,), modes=SBCR_BS_OFF))

# ------------------------------------------------------------------------------------------ Pugio
pugio2 = MouseSpec(
    "ROG Pugio II (Wireless)", 0x1908, iface=0, wireless=True, profiles=3, dpi_profiles=4, max_dpi=16_000,
    dpi_inc=100, polling=R4, debounce=True, lift_off=True, rgb=True, max_brightness=4, zones=ZONES3, auto_off=True,
    angle_snap=True, low_batt=True, low_batt_step=25, low_batt_max=100, battery_scale=25, lowbatt_scale=25,
    light_read="multi", light_extras=True, dpi_switch=False)
add("pugio2", pugio2)
add("pugio2_wired", pugio2.variant(name="ROG Pugio II (Wired)", pid=0x1906, wireless=False))
add("strix_impact2", impact2)
add("strix_impact2_electropunk", impact2.variant(name="ROG Strix Impact II Electro Punk", pid=0x1956))
add("strix_impact2_moonlight", impact2.variant(name="ROG Strix Impact II Moonlight White", pid=0x19D2))
add("chakram_core", MouseSpec(
    "ROG Chakram Core", 0x1958, iface=0, profiles=3, dpi_profiles=4, max_dpi=16_000, dpi_inc=100, polling=R4,
    lift_off=True, rgb=True, max_brightness=4, zones=(Z.LOGO, Z.SCROLLWHEEL), modes=SBCR, react_index=0x03,
    has_battery=False, angle_snap=True, light_read="multi", light_extras=True, dpi_switch=False,
    quirks=q("liftoff5")))
add("spatha_x", MouseSpec(
    "ROG Spatha X (Wireless)", 0x1979, iface=0, wireless=True, profiles=5, dpi_profiles=4, max_dpi=19_000,
    polling=(HZ.HZ250, HZ.HZ500, HZ.HZ1000), angle_snap=True, lift_off=True, rgb=True, zones=ZONES3,
    auto_off=True, low_batt=True, dpi_colors=True, bindings="spathax", slots="spathax", bindings_read="spathax"))
add("spatha_x_wired", MODELS["spatha_x"].variant(name="ROG Spatha X (Wired)", pid=0x1977, wireless=False))
add("strix_carry", MouseSpec(
    "ROG Strix Carry (Wireless)", 0x18B4, iface=1, wireless=True, profiles=3, dpi_profiles=2, max_dpi=7_200,
    min_dpi=50, polling=R4, debounce=True, lift_off=True, auto_off=True, angle_snap=True, dpi_switch=False,
    battery_scale=25, quirks=LEGACY | q("profile_10_11", "carry_power")))
add("strix_impact3", MouseSpec(
    "ROG Strix Impact III", 0x1A88, iface=0, profiles=3, dpi_profiles=4, max_dpi=12_000, polling=R4, rgb=True,
    zones=(Z.LOGO, Z.SCROLLWHEEL), modes=frozenset({S, B, CC, RE, OFF}), has_battery=False, angle_snap=True))
add("strix_impact", MouseSpec(
    "Strix Impact", 0x1847, iface=2, profiles=1, dpi_profiles=2, max_dpi=5_000, polling=R4, rgb=True,
    max_brightness=4, has_battery=False, debounce=True, modes=SBCR, zones=(Z.LOGO,), dpi_switch=True,
    angle_snap=False, quirks=LEGACY, light_read="multi", light_extras=True, light_write="impact"))
add("pugio", MouseSpec(
    "ROG Pugio", 0x1846, iface=2, profiles=3, dpi_profiles=2, max_dpi=7_200, min_dpi=50, polling=R4,
    lift_off=True, rgb=True, angle_snap=True, dpi_switch=True, has_battery=False, max_brightness=4, zones=ZONES3,
    modes=frozenset({S, B, CC, RB, RE, CO}), quirks=q("poll9"), light_read="multi", light_extras=True,
    light_write="gladius"))
add("md200", MouseSpec(
    "ASUS Mouse MD200", 0x1A24, iface=2, wireless=True, profiles=4, dpi_profiles=2, max_dpi=4_200,
    polling=(HZ.HZ125, HZ.HZ250), debounce=True))
md301 = add("md301", MouseSpec(
    "ProArt Mouse MD301 (Wireless)", 0x1CD3, iface=3, wireless=True, profiles=3, dpi_profiles=3, max_dpi=8_000,
    polling=R4, debounce=True, auto_off=True))
add("md301_wired", md301.variant(name="ProArt Mouse MD301 (Wired)", pid=0x1CD5, wireless=False))
add("balteus_qi", MouseSpec(
    "ROG Balteus Qi", 0x1890, iface=None, report_id=0xEE, has_profiles=False, has_battery=False, rgb=True,
    max_brightness=4, modes=frozenset({S, B, CC, RB, CO}), bindings="", light_read="balteus", light_write="balteus",
    dpi_profiles=0, profiles=1))
add("balteus", MODELS["balteus_qi"].variant(name="ROG Balteus", pid=0x1891))
add("bulwark_dock", MouseSpec(
    "ROG Bulwark Dock", 0x1C7F, iface=1, report_id=0xEC, icon="dock", has_profiles=False, has_battery=False,
    rgb=True, modes=frozenset({S, B, CC, RB}), bindings="", light_read="none", light_write="dock",
    dpi_profiles=0, profiles=1))

# ------------------------------------------------------------------------------------------ OMNI receiver
OMNI_PID = 0x1ACE
OMNI_PAIR_QUERY = bytes([0x01, 0xA0, 0x00, 0x00])
OMNI_BOOSTER_QUERY = bytes([0x03, 0x7D, 0x20, 0x02])


def _omni(spec: MouseSpec, name: str, **kw) -> MouseSpec:
    kw.setdefault("packet_size", 64)
    return spec.variant(name=name, pid=OMNI_PID, iface=2, wireless=True, report_id=0x03, omni=True, **kw)


OMNI_MODELS: dict[int, MouseSpec] = {
    0x1B65: _omni(mini, "Harpe Ace Mini (OMNI)"),
    0x1C0E: _omni(k2o, "ROG Keris II Origin (OMNI)"),
    0x1D4E: _omni(k2o, "ROG Keris II Origin KJP (OMNI)"),
    0x1A94: _omni(aimlab, "ROG Harpe Ace Aim Lab Edition (OMNI)", packet_size=64),
    0x1AD7: _omni(MouseSpec(
        "Strix Impact III Wireless (OMNI)", OMNI_PID, profiles=5, dpi_profiles=4, max_dpi=36_000, xy_dpi=True,
        polling=R4, lift_off=True, rgb=True, zones=(Z.SCROLLWHEEL,), modes=SBCR_BS_OFF, auto_off=True,
        angle_snap=True, angle_tune=True, tune_step=5, low_batt=True, dpi_colors=True),
        "Strix Impact III Wireless (OMNI)"),
    0x1A72: _omni(gl3_aim, "ROG Gladius III Aimpoint (OMNI)"),
    0x1A68: _omni(aim_k, "Keris Wireless Aimpoint (OMNI)"),
    0x1A6A: _omni(aim_k, "Keris Wireless Aimpoint (OMNI)"),
    0x1B1A: _omni(k2ace, "ROG Keris II Ace (OMNI)"),
    0x1B18: _omni(k2ace, "ROG Keris II Ace (OMNI)"),
    0x1B68: _omni(aimlab.variant(max_dpi=42_000), "ROG Harpe Ace Extreme (OMNI)"),
    0x1B69: _omni(aimlab.variant(max_dpi=42_000), "ROG Harpe Ace Extreme (OMNI)"),
}

# HarpeII wireless receiver (own PID, not the OMNI one)
HARPE2_PID = 0x1AD0
_h2 = MODELS["harpe2_ace_wired"]
HARPE2_WIRELESS = _h2.variant(name="ROG HARPE II ACE (Wireless)", pid=HARPE2_PID, iface=2, wireless=True,
                              report_id=0x03, zone_mode=True, bindings="speedshift", speed_shift=True)
HARPE2_EXTREME = HARPE2_WIRELESS.variant(name="HARPE II EXTREME EDITION 20 (Wireless)", max_dpi=65_000, dpi_inc=1)

# Models that are detected by plain VID/PID, in upstream's detection order. Entries whose key is missing above
# (StrixEvolve, StrixArion) are not part of the detection list upstream either / need SCSI.
DETECT = ["chakram_x", "chakram_x_wired", "gladius3_aimpoint", "gladius3_aimpoint_wired", "gladius2_origin",
          "gladius2_origin_pink", "gladius2_origin_cod", "gladius2", "gladius2_core", "gladius2_wireless",
          "keris_wireless", "keris_wireless_wired", "keris", "keris_eva", "keris_eva_wired", "tuf_m4_air",
          "tuf_m4_wireless", "tx_gaming_cn", "strix_impact2_wireless", "strix_impact2_wired", "gladius3_wireless",
          "gladius3_wired", "gladius3", "gladius3_eva2", "gladius3_eva2_wired", "harpe_ace_aimlab",
          "harpe_ace_aimlab_wired", "harpe_ace_extreme_wired", "harpe_ace_mini_wired", "harpe_mini_core",
          "harpe2_ace_wired", "tuf_m3", "tuf_m3_gen2", "tuf_m5", "keris_aimpoint", "keris_aimpoint_wired",
          "keris2_ace", "keris2_origin", "keris2_origin_kjp", "pugio2", "pugio2_wired", "strix_impact2",
          "strix_impact2_electropunk", "strix_impact2_moonlight", "chakram", "chakram_wired", "chakram_core",
          "spatha_x", "spatha_x_wired", "strix_carry", "strix_impact3", "strix_impact", "tx_mini",
          "tx_mini_wired", "tuf_miku", "tuf_miku_wired", "pugio", "md200", "md301", "md301_wired", "balteus_qi",
          "balteus", "bulwark_dock"]

_ = (v, ALL_MODES)
