"""Performance modes and power limits, ported from G-Helper's app/Mode/Modes.cs, the limit handling in
app/Mode/ModeControl.cs / app/Fans.cs and app/Pawn/CpuInfo.cs (seerge/g-helper, GPL-3.0).

Modes: the three built-in modes keep their G-Helper names ("silent", "balanced", "turbo"); custom modes
are "custom3" .. "custom19" (upstream ids 3..19) with a base mode and a name. Every mode keeps its own
settings in cfg["modes"][id] (fan curves, power limits, GPU clocks, CPU boost, undervolt).

Limits: upstream's WMI PPT endpoints map to the kernel's asus-armoury attributes by WMI device id
(include/linux/platform_data/x86/asus-wmi.h). Slider ranges come from the firmware attribute when it
reports min/max, else from the per-model AsusACPI ranges in model.Limits.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass

from .. import sysfs

BASES = ("silent", "balanced", "turbo")
MAX_MODES = 20                              # Modes.maxModes
DEFAULT_TEMPS = [30, 40, 50, 60, 70, 80, 90, 100]
FANS = ("cpu", "gpu", "mid", "xgm")          # AsusFan order: CPU, GPU, Mid, XGM

# Settings copied from the current mode when a custom mode is added (Modes.settings, minus mode_base/name)
COPY_KEYS = ("auto_apply", "auto_apply_power", "limits", "fan_cpu", "fan_gpu", "fan_mid", "fan_xgm", "gpu_core",
             "gpu_memory", "gpu_clock_limit", "cpu_boost", "epp", "auto_apply_gpu")


# ------------------------------------------------------------------ modes (Modes.cs)
def custom_id(i: int) -> str:
    return f"custom{i}"


def is_custom(mode: str) -> bool:
    return isinstance(mode, str) and mode.startswith("custom")


def _modes(cfg: dict) -> dict:
    return cfg.setdefault("modes", {})


def exists(cfg: dict, mode: str) -> bool:
    if mode in BASES:
        return True
    m = _modes(cfg).get(mode)
    return bool(is_custom(mode) and isinstance(m, dict) and m.get("base") in BASES)


def base(cfg: dict, mode: str) -> str:
    """GetBase: the firmware mode behind a (custom) mode."""
    if mode in BASES:
        return mode
    b = _modes(cfg).get(mode, {}).get("base")
    return b if b in BASES else "balanced"


def name(cfg: dict, mode: str) -> str:
    if mode in BASES:
        return mode.capitalize()
    return str(_modes(cfg).get(mode, {}).get("name") or mode)


def ids(cfg: dict) -> list[str]:
    """GetList: Silent, Balanced, Turbo, then custom modes in id order."""
    return list(BASES) + [custom_id(i) for i in range(3, MAX_MODES) if exists(cfg, custom_id(i))]


def add(cfg: dict, current: str) -> str | None:
    """Add: a new custom mode on the current mode's base, copying the current mode's settings."""
    for i in range(3, MAX_MODES):
        mid = custom_id(i)
        if exists(cfg, mid):
            continue
        new = {"base": base(cfg, current), "name": f"Custom {i - 2}"}
        src = _modes(cfg).get(current)
        if exists(cfg, current) and isinstance(src, dict):
            for k in COPY_KEYS:
                if k in src:
                    new[k] = copy.deepcopy(src[k])
        _modes(cfg)[mid] = new
        return mid
    return None


def remove(cfg: dict, mode: str):
    if is_custom(mode):
        _modes(cfg).pop(mode, None)


def rename(cfg: dict, mode: str, new_name: str):
    if is_custom(mode) and exists(cfg, mode) and new_name.strip():
        _modes(cfg)[mode]["name"] = new_name.strip()


def next_mode(cfg: dict, current: str, back: bool = False) -> str:
    """GetNext: cycle through every mode, wrapping around."""
    lst = ids(cfg)
    i = lst.index(current) if current in lst else lst.index(base(cfg, current))
    return lst[(i + (-1 if back else 1)) % len(lst)]


# ------------------------------------------------------------------ fan curves (16 bytes like upstream)
def valid_curve(curve) -> bool:
    """!AsusACPI.IsInvalidCurve: 8 temperatures + 8 percentages, not all zero."""
    return isinstance(curve, list) and len(curve) == 16 and any(curve) and all(isinstance(v, int) for v in curve)


def spread_unused(curve: list[int], top: int = 100) -> list[int]:
    """asusd fills unused trailing points with 255 °C (e.g. GU605 Silent: ..., 80, 255, 255). Spread them
    evenly up to 100 °C at the last used point's speed: same fan behaviour, and they fit the chart."""
    curve = list(curve)
    used = next((i for i in range(8) if curve[i] > top), 8)
    if used == 8 or used == 0:
        return curve
    last, n = curve[used - 1], 8 - used
    for k, i in enumerate(range(used, 8), 1):
        curve[i] = min(top, last + round((top - last) * k / n)) if last < top else top
        curve[i + 8] = curve[used - 1 + 8]
    return curve


def fix_curve(curve: list[int], clamp: bool = True) -> list[int]:
    """AsusACPI.FixFanCurve: strictly rising temperatures, an extra 30 °C point when the curve starts
    at 40 °C or later, and (Clamp to Grid) each point kept within its 10 °C column."""
    curve = list(curve)
    pts: dict[int, int] = {}
    old = 0
    for i in range(8):
        if curve[i] <= old:
            curve[i] = min(100, old + 6)
        pts[curve[i]] = curve[i + 8]
        old = curve[i]
    fixed: list[tuple[int, int]] = []
    fix = False
    for n, (t, p) in enumerate(sorted(pts.items())):
        if n == 0 and t >= 40:
            fix = True
            fixed.append((30, 0))
        if n != 3 or not fix:
            fixed.append((t, p))
    for n, (t, p) in enumerate(sorted(fixed)[:8]):
        if clamp:
            t = max(30 + n * 10, min(30 + n * 10 + 10, t))
        curve[n], curve[n + 8] = t, p
    return curve


# ------------------------------------------------------------------ CPU (CpuInfo.cs)
def cpu_name() -> str:
    for line in (sysfs.read("/proc/cpuinfo", "") or "").splitlines():
        if line.startswith("model name"):
            return line.split(":", 1)[1].strip()
    return ""


def is_amd_cpu() -> bool:
    for line in (sysfs.read("/proc/cpuinfo", "") or "").splitlines():
        if line.startswith("vendor_id"):
            return "AuthenticAMD" in line
    return False


def is_intel_cpu() -> bool:
    return "GenuineIntel" in (sysfs.read("/proc/cpuinfo", "") or "")


# ------------------------------------------------------------------ limits
@dataclass(frozen=True)
class LimitSpec:
    key: str                # canonical config key (= kernel asus-armoury attribute name)
    wmi: int                # ASUS_WMI_DEVID_* / AsusACPI endpoint
    upstream: str           # AppConfig mode key in G-Helper
    aliases: tuple = ()     # older attribute names (asusd < 6 / asus-wmi platform attributes)
    group: str = "cpu"
    unit: str = "W"


LIMITS = [
    LimitSpec("ppt_pl1_spl", 0x001200A3, "limit_total"),                       # PPT_APUA3: SPL / PL1
    LimitSpec("ppt_pl2_sppt", 0x001200A0, "limit_slow"),                       # PPT_APUA0: sPPT / PL2
    LimitSpec("ppt_pl3_fppt", 0x001200C1, "limit_fast", ("ppt_fppt",)),        # PPT_APUC1: fPPT
    LimitSpec("ppt_apu_sppt", 0x001200B0, "limit_cpu"),                        # PPT_CPUB0: CPU on all-AMD
    LimitSpec("nv_tgp", 0x00120098, "gpu_power", group="gpu"),                 # GPU_POWER (base: 0x00120099)
    LimitSpec("nv_dynamic_boost", 0x001200C0, "gpu_boost", group="gpu"),       # PPT_GPUC0
    LimitSpec("nv_temp_target", 0x001200C2, "gpu_temp", group="gpu", unit="°C"),  # PPT_GPUC2
]
SPEC = {s.key: s for s in LIMITS}
CPU_KEYS = [s.key for s in LIMITS if s.group == "cpu"]
GPU_KEYS = [s.key for s in LIMITS if s.group == "gpu"]
BASE_TGP = "nv_base_tgp"


def resolve(key: str, keys) -> str | None:
    """The attribute name this firmware uses for a canonical limit key (or None)."""
    spec = SPEC.get(key)
    for k in (key, *(spec.aliases if spec else ())):
        if k in keys:
            return k
    return None


def model_range(key: str, lim) -> tuple[int, int, int]:
    """(min, max, default) from the per-model AsusACPI ranges (model.Limits)."""
    if key in ("ppt_pl1_spl", "ppt_pl2_sppt", "ppt_pl3_fppt"):
        return lim.min_total, lim.max_total, lim.default_total
    if key == "ppt_apu_sppt":
        return lim.min_cpu, lim.max_cpu, lim.default_cpu
    if key == "nv_dynamic_boost":
        return lim.min_gpu_boost, lim.max_gpu_boost, lim.max_gpu_boost
    if key == "nv_temp_target":
        return lim.min_gpu_temp, lim.max_gpu_temp, lim.max_gpu_temp
    if key == "nv_tgp":
        return lim.min_gpu_power, lim.max_gpu_power, lim.max_gpu_power
    if key == "cpu_temp":
        return lim.min_cpu_temp, lim.max_cpu_temp, lim.max_cpu_temp
    return 0, 100, 0


def is_all_amd(keys, model) -> bool:
    """AsusACPI.IsAllAmdPPT: CPU PPT (B0) without NVIDIA Dynamic Boost (C0), not an AMD-iGPU-only model."""
    return resolve("ppt_apu_sppt", keys) is not None and resolve("nv_dynamic_boost", keys) is None \
        and not model.is_amd_igpu


def cpu_label(key: str, amd: bool, all_amd: bool) -> str:
    """Fans.InitPower labels."""
    if all_amd:
        return {"ppt_pl1_spl": "Platform (CPU + GPU)", "ppt_apu_sppt": "CPU"}.get(key, key)
    if amd:
        return {"ppt_pl1_spl": "SPL (CPU sustained)", "ppt_pl2_sppt": "sPPT (CPU long boost)",
                "ppt_pl3_fppt": "fPPT (CPU short boost)", "ppt_apu_sppt": "CPU"}.get(key, key)
    return {"ppt_pl1_spl": "PL1 (CPU sustained)", "ppt_pl2_sppt": "PL2 (CPU long boost)",
            "ppt_pl3_fppt": "fPPT (CPU short boost)", "ppt_apu_sppt": "CPU"}.get(key, key)


def visible_cpu_keys(keys, amd: bool, all_amd: bool, ryzen_power: bool) -> list[str]:
    """Which CPU limit sliders G-Helper shows (Fans.InitPower), restricted to what the firmware exposes.
    ryzen_power: AMD CPU without ASUS PPT attributes, limits go through ryzenadj (SPL/sPPT/fPPT)."""
    if all_amd:
        return [k for k in ("ppt_pl1_spl", "ppt_apu_sppt") if resolve(k, keys)]
    if resolve("ppt_pl1_spl", keys) is None and ryzen_power:
        return ["ppt_pl1_spl", "ppt_pl2_sppt", "ppt_pl3_fppt"]
    out = [k for k in ("ppt_pl1_spl", "ppt_pl2_sppt") if resolve(k, keys)]
    # FPPT: AMD only upstream (panelFast hidden on Intel); show it on Intel too when the firmware has it,
    # as the previous Linux release did.
    if resolve("ppt_pl3_fppt", keys):
        out.append("ppt_pl3_fppt")
    return out


BOOST_OFF_BELOW = 5


def boost_text(value: int) -> str:
    """Dynamic Boost label. Below 5 W the firmware turns Dynamic Boost off instead of setting a value (DEVS
    0x001200C0 in the GV301RA's and GU605CW's tables: DBAC/DBDC = 1, AMAT = 0), so 1-4 W would be wrong."""
    return "Off" if value < BOOST_OFF_BELOW else f"{value}W"


# Models measured to add nv_tgp on top of the base even though the kernel's range starts at the base:
# on a GU605CW (kernel range 80-110) a raw sweep gave 20 -> 90 W, 40 -> 124, 60 -> 143, 75 and up -> ~164 W.
TGP_ADDED_MODELS = ("GU605CW",)


LOCKDOWN = "/sys/kernel/security/lockdown"
RAW_TGP_FALLBACK_MAX = 25      # upstream's slider top when the GPU's maximum is unknown (125 W - 80 W base - 20 W boost)


def lockdown_level() -> str:
    """The kernel's lockdown level: none, integrity or confidentiality (none without the lockdown LSM)."""
    import re
    m = re.search(r"\[(\w+)\]", sysfs.read(LOCKDOWN, "") or "")
    return m.group(1) if m else "none"


def lockdown_by_eac() -> bool:
    """CachyOS's anti-cheat kernel (linux-cachyos-eac) forces lockdown for Easy Anti-Cheat."""
    import platform
    return "eac" in platform.release().split("-")


def raw_tgp_state(model) -> str | None:
    """GPU Power through the firmware's own setter (root helper tgp-raw): "raw" where it can be written, "locked"
    where kernel lockdown hides the debug interface it needs, None on models that don't need it."""
    if not model.has(*TGP_ADDED_MODELS):
        return None
    return "raw" if lockdown_level() == "none" else "locked"


def raw_tgp_max(gpu_max_w: int | None, base_tgp: int | None, boost_max_w: int | None) -> int:
    """Upstream's raw slider range 0..max: the GPU's maximum - base - Dynamic Boost maximum (Fans.InitGPUPower)."""
    if not gpu_max_w or not base_tgp:
        return RAW_TGP_FALLBACK_MAX
    return max(0, min(gpu_max_w - base_tgp - (boost_max_w or 25), 120))


def tgp_cap(gpu_max_w: int | None, boost_max_w: int | None) -> int | None:
    """Upstream's top of the GPU Power slider: the GPU's maximum minus the Dynamic Boost headroom
    (Fans.InitGPUPower: MaxGPUPower = max - base - MaxGPUBoost, shown as base + value)."""
    return gpu_max_w - (boost_max_w or 25) if gpu_max_w else None


def tgp_total(value: int, base_tgp: int | None, lo: int, cap: int | None = None, added: bool = False) -> int:
    """Total GPU power for an nv_tgp value. The firmware adds it to nv_base_tgp, as upstream's label does
    (VisualiseGPUSettings: base + value). Where the kernel's range starts at the base, the value is taken as
    the total unless the model was measured to add it (TGP_ADDED_MODELS)."""
    if not base_tgp:
        total = value
    elif lo < base_tgp or added:
        total = base_tgp + value
    else:
        total = value
    return min(total, cap) if cap else total


def tgp_pinned(base_tgp: int | None, lo: int, cap: int | None, added: bool) -> bool:
    """Every value the kernel allows already reaches the GPU's maximum: the slider can't change anything."""
    return bool(base_tgp and cap and added and base_tgp + lo >= cap)


def tgp_text(value: int, base_tgp: int | None, lo: int = 0, cap: int | None = None, added: bool = False) -> str:
    return f"{tgp_total(value, base_tgp, lo, cap, added)}W"


def _hex(s: str) -> list[int]:
    return [int(b, 16) for b in s.split("-")]


# AppConfig.GetDefaultCurve: used when neither the config nor the firmware has a curve
_DEFAULT_CURVES = {
    "turbo": {"gpu": "1E-3F-44-48-4C-50-54-62-16-1F-26-2D-39-47-55-5F",
              "cpu": "1E-3F-44-48-4C-50-54-62-11-1A-22-29-34-43-51-5A"},
    "silent": {"gpu": "1E-31-3B-42-47-50-5A-64-00-00-04-11-1B-23-28-2D",
               "cpu": "1E-31-3B-42-47-50-5A-64-00-00-03-0C-14-1C-22-29"},
    "balanced": {"gpu": "3A-3D-40-44-48-4D-51-62-0C-16-1D-1F-26-2D-34-4A",
                 "cpu": "3A-3D-40-44-48-4D-51-62-08-11-16-1A-22-29-30-45"},
}


def default_curve(base_mode: str, fan: str) -> list[int]:
    table = _DEFAULT_CURVES.get(base_mode, _DEFAULT_CURVES["balanced"])
    return _hex(table["gpu" if fan == "gpu" else "cpu"])
