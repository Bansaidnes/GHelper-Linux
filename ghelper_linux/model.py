"""Model detection and per-model quirks, ported from G-Helper's app/AppConfig.cs and the limit
overrides in app/AsusACPI.cs (seerge/g-helper, GPL-3.0).

G-Helper reads WMI Win32_ComputerSystem.Model (e.g. "ROG Zephyrus G16 GU605CW_GU605CW") and
Win32_BIOS.SMBIOSBIOSVersion ("GU605CW.311"). On Linux the same strings are DMI product_name and
bios_version. Every predicate is a case-insensitive substring match, exactly like upstream's
ContainsModel(), so the model lists below can be copied from AppConfig.cs as-is.

Testing/simulation: GHELPER_DMI=<file.json> (keys product_name, bios_version, sys_vendor,
chassis_type) or GHELPER_MODEL="<product name>" overrides what is read from /sys.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from functools import cached_property

DMI = "/sys/class/dmi/id"


def _read(name: str) -> str:
    from . import sysfs   # honours GHELPER_SYSFS_ROOT, so fixtures carry their own DMI
    return sysfs.read(os.path.join(DMI, name), "") or ""


def read_dmi() -> dict:
    """product_name, bios_version, sys_vendor, chassis_type (strings)."""
    path = os.environ.get("GHELPER_DMI")
    if path:
        with open(path) as f:
            d = json.load(f)
    else:
        d = {k: _read(k) for k in ("product_name", "bios_version", "sys_vendor", "chassis_type", "board_name")}
    if os.environ.get("GHELPER_MODEL"):
        d["product_name"] = os.environ["GHELPER_MODEL"]
    return {k: str(d.get(k, "")) for k in ("product_name", "bios_version", "sys_vendor", "chassis_type", "board_name")}


@dataclass
class Limits:
    """AsusACPI power-limit ranges (watts / degrees), after the per-model overrides."""
    min_total: int = 5
    max_total: int = 150
    default_total: int = 80
    min_cpu: int = 5
    max_cpu: int = 100
    default_cpu: int = 80
    min_gpu_boost: int = 5
    max_gpu_boost: int = 25
    min_gpu_power: int = 0
    max_gpu_power: int = 75
    min_gpu_temp: int = 75
    max_gpu_temp: int = 87
    min_gpu_to_cpu: int = 0
    max_gpu_to_cpu: int = 10
    min_cross_load: int = 0
    max_cross_load: int = 40
    min_cpu_temp: int = 75
    max_cpu_temp: int = 97


class Model:
    """One laptop model. `cfg` is the app config dict (for upstream's Is("flag") overrides)."""

    def __init__(self, dmi: dict | None = None, cfg: dict | None = None):
        self.dmi = dmi if dmi is not None else read_dmi()
        self.cfg = cfg if cfg is not None else {}
        self.name = self.dmi.get("product_name", "")
        raw = self.dmi.get("bios_version", "")
        parts = raw.split(".")
        # LoadBios: "GU605CW.311" -> bios "311", model short "GU605CW"
        self.bios, self.bios_model = (parts[1], parts[0]) if len(parts) > 1 else ("", raw)

    # ------------------------------------------------------------------ helpers
    def has(self, *subs: str) -> bool:
        """ContainsModel for any of the substrings."""
        n = self.name.lower()
        return any(s.lower() in n for s in subs)

    @property
    def short(self) -> str:
        """GetModelShort: product name without the trailing _SUFFIX."""
        i = self.name.rfind("_")
        return self.name[:i] if i > 0 else self.name

    def is_(self, flag: str) -> bool:
        """AppConfig.Is: config flag set to a truthy value (1/true)."""
        v = self.cfg.get(flag)
        return bool(v) and v not in (0, "0", "false")

    def is_not_false(self, flag: str) -> bool:
        """AppConfig.IsNotFalse: missing counts as true; only an explicit 0/false disables."""
        v = self.cfg.get(flag, 1)
        return v not in (0, False, "0", "false")

    @property
    def is_desktop(self) -> bool:
        return self.dmi.get("chassis_type", "") in ("3", "4", "5", "6", "7", "13", "15", "16", "35", "36")

    # ------------------------------------------------------------------ families
    @property
    def is_ally(self): return self.has("RC7")
    @property
    def is_xbox_ally(self): return self.has("RC73")
    @property
    def is_arcnm(self): return self.has("GZ301VIC")
    @property
    def no_m_keys(self):
        return (self.has("Z13") and not self.is_arcnm) or self.has("FX706", "FA706", "FA506", "FX506", "Duo", "FX505")
    @property
    def is_tuf(self): return self.has("TUF", "TX Gaming", "TX Air")
    @property
    def is_fn_numpad(self): return self.is_tuf and not self.has("FA401W")
    @property
    def is_proart(self): return self.has("ProArt")
    @property
    def is_vivo_zenbook(self): return self.has("Vivobook", "Zenbook", "EXPERTBOOK", " V16", "ASUSLaptop")
    @property
    def is_vivo_zen_pro(self): return self.is_vivo_zenbook or self.is_proart
    @property
    def is_number_pad(self): return self.is_strix or self.is_vivo_zen_pro or self.is_duo
    @property
    def is_hardware_fn_lock(self): return self.is_vivo_zen_pro or self.has("GZ302EA")
    @property
    def swapped_brightness(self):
        return self.has("FA506IEB", "FA506IH", "FA506IC", "FA506II", "FX506LU", "FX506IC", "FX506LH", "FA506IV",
                        "FA706IC", "FA706IH")
    @property
    def is_duo(self): return self.has("Duo", "GX550", "GX551", "GX650", "UX840", "UX482")
    @property
    def is_m4_button(self): return self.is_duo or self.has("GZ302EA")
    @property
    def no_aura(self):
        return (self.has("GA401I") and not self.has("GA401IHR")) or self.has("GA502IU", "HN7306", "H760", "H740",
                                                                             "M6500X")
    @property
    def media_keys(self): return (self.has("GA401I") and not self.has("GA401IHR")) or self.has("G712L", "GX502L")
    @property
    def is_white(self):
        return (self.has("GA401", "FX517Z", "FX516P", "X13", "FA617N", "FA617X") or self.is_arcnm or self.no_aura
                or self.is_("no_rgb"))
    @property
    def is_sleep_backlight(self): return self.has("FA617", "FX507", "FA507", "FA401")
    @property
    def is_no_backlight_save(self): return self.has("FA401K")
    @property
    def is_anime_matrix(self): return self.has("GA401", "GA402", "GU604V", "G835", "G815", "G635", "G615")
    @property
    def is_slash(self): return self.has("GA403", "GU605", "GA605") or self.is_slash_long
    @property
    def is_slash_long(self): return self.has("GA405", "GU405", "GU606", "GX651")
    @property
    def is_inverted_fn_lock(self): return self.has("M140", "S550", "K650", "P540") or self.is_tuf
    @property
    def is_oled(self):
        return self.has("OLED", "M7600", "UX64", "UX34", "UX53", "K360", "X150", "M340", "M350", "K650", "UM53",
                        "K660", "UX84", "M650", "M550", "M540", "K340", "K350", "M140", "S540", "S550", "M7400",
                        "N650", "HN7306", "H760", "H740", "UX5406", "M5606", "X513", "N7400", "UX760", "Q530VJ",
                        "TP3407", "HT7407", "3607") or self.is_slash
    @property
    def is_no_overdrive(self): return self.is_("no_overdrive")
    @property
    def is_strix(self): return self.has("Strix", "Scar", "G703G")
    @property
    def is_eco_boot_fix(self): return self.has("G635L", "G615L", "G835L", "G815L", "FA506", "FX608")
    @property
    def is_elmb(self): return self.has("G835LXG", "G835LWG")
    @property
    def is_standard_force_fix(self): return self.has("GU605", "H7606") and self.is_not_false("standard_force_fix")
    @property
    def is_backlight_zones(self): return self.is_strix or self.is_z13
    @property
    def is_lamp_array(self):
        return self.has("G614", "G615", "G634", "G635", "G814", "G815", "G834", "G835") or self.is_slash
    @property
    def is_hardware_hotkeys(self): return self.has("FX506")
    @property
    def no_wmi(self): return self.has("GL704G", "GM501G", "GX501G")
    @property
    def is_no_direct_rgb(self): return self.has("GA503", "GU502") or self.is_slash
    @property
    def is_strix_numpad(self): return self.has("G713R")
    @property
    def is_strix_4zone_flipped(self): return self.has("G513")
    @property
    def is_z1325(self): return self.has("GZ302E")
    @property
    def is_z13(self): return self.has("Z13")
    @property
    def is_detachable_keyboard(self): return self.has("Z13", "UX8406", "UX8407")
    @property
    def has_rear_light(self): return self.is_z13
    @property
    def is_pz13(self): return self.has("PZ13")
    @property
    def is_s17(self): return self.has("S17")
    @property
    def has_tablet_mode(self): return self.has("X16", "X13", "Z13")
    @property
    def is_x13(self): return self.has("X13")
    @property
    def is_g14_amd(self): return self.has("GA402R")
    @property
    def dynamic_boost5(self): return self.has("GZ301ZE")
    @property
    def dynamic_boost15(self):
        return self.has("FX507ZC4", "GA403UM", "GA403UH", "GU605CP", "FX608J", "FX608L", "FA608U", "FA608P", "FA401K",
                        "FA401UM", "FA401UH", "GA403GM", "GU405AM", "GU405AP", "GU606AM", "GU606AP")
    @property
    def dynamic_boost20(self): return self.has("GU605", "GA605", "GU405")
    @property
    def is_advantage_edition(self): return self.has("13QY")
    @property
    def is_always_ultimate(self): return self.has("FA507NUR", "FA506NCR", "FA507NVR")
    @property
    def is_manual_mode_required(self): return self.is_("manual_mode") or self.has("G733")
    @property
    def is_reset_required(self): return self.has("GA403UI", "GA403UU", "GA403UV", "FA507XV")
    @property
    def is_fan_required(self):
        return self.has("GA402X", "GU604", "G513", "G713R", "G713P", "GU605", "GA605", "G634J", "G834J", "G614J",
                        "G814J", "FX507V", "FX507Z", "FX608", "FA608P", "G614F", "G614R", "G733", "H7606")
    @property
    def is_cpu_light(self):
        return (self.has("GA402X", "GA605", "GA403", "FA507N", "FA707N", "FA707X", "GZ302", "GU405", "GX651")
                or "FA507X" in self.short)
    @property
    def is_power_required(self): return self.has("GU605M", "FX507", "FX517", "FX707")
    @property
    def is_mode_reapply(self): return self.is_not_false("mode_reapply")
    @property
    def is_standard_mode_fix(self):
        return self.is_("shutdown_gpu") or (self.has("FX506HC", "FA808U") and self.is_not_false("shutdown_gpu"))
    @property
    def is_shutdown_reset(self): return self.is_("shutdown_reset") or self.has("FX507Z")
    @property
    def is_force_set_gpu_mode(self):
        return self.is_("gpu_mode_force_set") or (self.has("503") and self.is_not_false("gpu_mode_force_set"))
    @property
    def is_only_aimax(self): return self.has("FA401EA", "HN7306EA")
    @property
    def is_amd_igpu(self): return self.has("GV301RA", "GV302XA", "GZ302") or self.is_only_aimax or self.is_ally
    @property
    def no_gpu(self): return self.is_("no_gpu") or self.has("UX540", "UX5606", "M560", "GZ302") or self.is_only_aimax
    @property
    def is_hardware_touchpad_toggle(self): return "FA507" in self.short
    @property
    def is_intel_hx(self): return self.has("G814", "G614", "G834", "G634", "G835", "G635", "G815", "G615")
    @property
    def is_8_ecores(self): return self.has("FX507Z", "GU603ZV")
    @property
    def is_no_fnv(self): return self.has("FX507", "FX707")
    @property
    def is_rog(self): return self.has("ROG")
    @property
    def is_asus(self): return self.has("ROG", "TUF", "Vivobook", "Zenbook") or "ASUS" in self.dmi.get("sys_vendor", "")
    @property
    def is_stop_ac(self): return self.is_ally or self.is_("stop_ac")
    @property
    def is_charge_limit_6080(self):
        return self.has("GU405", "GU606", "H760", "GA403", "GU605", "GA605", "GA503R") or (
            self.is_tuf and not self.has("FX507Z", "FA617", "FA607", "FX607"))
    @property
    def is_force_miniled(self):
        return self.has("G834JYR", "G834JZR", "G634JZR", "G634JYR", "G835L", "G635L") or self.is_("force_miniled")
    @property
    def is_keystone(self): return self.has("G531", "G731", "G532", "G732", "G533", "G733")
    @property
    def is_sleep_reset(self): return self.is_("sleep_reset") or self.has("GU605MI", "GU605MV", "GU605CR")

    # ------------------------------------------------------------------ limits
    @cached_property
    def limits(self) -> Limits:
        """AsusACPI constructor overrides, applied in upstream's order (later ones win)."""
        lim = Limits()
        if self.is_advantage_edition:
            lim.max_total = 250
        if self.is_g14_amd:
            lim.default_total = 125
        if self.is_x13:
            lim.max_total, lim.default_total = 75, 50
        if self.is_ally:
            lim.max_total, lim.default_total = 50, 30
        if self.is_intel_hx:
            lim.max_total, lim.max_cross_load, lim.max_cpu_temp = 175, 125, 103
        if self.has("GU606"):
            lim.max_cross_load = 50
        if self.dynamic_boost5:
            lim.max_gpu_boost = 5
        if self.dynamic_boost20:
            lim.max_gpu_boost = 20
        if self.dynamic_boost15:
            lim.max_gpu_boost = 15
        if self.is_cpu_light:
            lim.max_total = 90
        if self.is_z1325:
            lim.max_total = 93
        if self.is_only_aimax:
            lim.max_total = lim.max_cpu = 115
        if self.has("H7607"):
            lim.max_total = 95
        return lim

    def charge_limits(self) -> list[int]:
        """Charge-limit slider stops (40-100 step 5, or 60/80/100 models)."""
        if self.is_charge_limit_6080:
            return [60, 65, 70, 75, 80, 100]
        return list(range(40, 101, 5))

    def snap_charge_limit(self, pct: int) -> int:
        """BatteryControl.SetBatteryChargeLimit snapping for IsChargeLimit6080 models."""
        if not self.is_charge_limit_6080:
            return pct
        if pct > 85:
            return 100
        if pct >= 80:
            return 80
        return max(60, pct)


_current: Model | None = None


def current(cfg: dict | None = None) -> Model:
    """The running machine's model (cached). Pass cfg once at startup for config-flag overrides."""
    global _current
    if _current is None:
        _current = Model(cfg=cfg)
    elif cfg is not None:
        _current.cfg = cfg
    return _current
