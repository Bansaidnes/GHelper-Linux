"""AMD Ryzen tuning through ryzenadj (run as root by the polkit helper's `ryzenadj` subcommand), the Linux
counterpart of G-Helper's PawnIO/SMU code (app/Pawn/RyzenSmu.cs, app/Pawn/CpuInfo.cs, ModeControl.SetRyzen):
APU power limits (STAPM / slow / fast), CPU temperature limit (Tctl) and Curve Optimizer for all CPU cores
and the iGPU. ryzenadj takes limits in mW and Curve Optimizer values in the SMU encoding (0x100000 - steps),
exactly what RyzenSmu.cs sends.
"""
from __future__ import annotations

from .. import sysfs
from .power import cpu_name, is_amd_cpu

RYZENADJ = ("/usr/bin/ryzenadj", "/usr/local/bin/ryzenadj")   # the helper only runs these

# CpuInfo defaults (AppConfig overrides min_uv, max_uv, min_igpu_uv, max_igpu_uv, min_temp, max_temp)
MIN_CPU_UV, MAX_CPU_UV = -40, 0
MIN_IGPU_UV, MAX_IGPU_UV = -30, 0
MIN_TEMP, DEFAULT_TEMP = 75, 96


def installed() -> bool:
    return any(sysfs.exists(p) for p in RYZENADJ)


def available() -> bool:
    """AMD CPU and ryzenadj installed (G-Helper: CpuInfo.IsAMD and the SMU driver loaded)."""
    return is_amd_cpu() and installed()


def ranges(cfg: dict | None = None) -> dict:
    c = cfg or {}
    return {"cpu_uv": (int(c.get("min_uv", MIN_CPU_UV)), int(c.get("max_uv", MAX_CPU_UV))),
            "igpu_uv": (int(c.get("min_igpu_uv", MIN_IGPU_UV)), int(c.get("max_igpu_uv", MAX_IGPU_UV))),
            "cpu_temp": (int(c.get("min_temp", MIN_TEMP)), int(c.get("max_temp", DEFAULT_TEMP)))}


def supports_uv(name: str | None = None) -> bool:
    """CpuInfo.IsSupportedUV."""
    n = cpu_name() if name is None else name
    return any(s in n for s in ("RYZEN AI MAX", "Ryzen AI 9", "Ryzen 9", "4900H", "4800H", "4600H"))


def supports_uv_igpu(name: str | None = None) -> bool:
    """CpuInfo.IsSupportedUViGPU."""
    n = cpu_name() if name is None else name
    return "6900H" in n


def encode_curve(steps: int) -> int:
    """RyzenSmu.EncodeCurve: (uint)(0x100000 - (uint)(-steps)) for 0 >= steps."""
    return (0x100000 - (-int(steps))) & 0xFFFFFFFF


def build_args(stapm: int | None = None, fast: int | None = None, slow: int | None = None,
               tctl: int | None = None, coall: int | None = None, cogfx: int | None = None,
               apu_slow: int | None = None) -> list[str]:
    """ryzenadj argv tail (power limits in watts here, mW on the command line)."""
    out = []
    for flag, w in (("--stapm-limit", stapm), ("--fast-limit", fast), ("--slow-limit", slow),
                    ("--apu-slow-limit", apu_slow)):
        if w is not None:
            out.append(f"{flag}={int(w) * 1000}")
    if tctl is not None:
        out.append(f"--tctl-temp={int(tctl)}")
    if coall is not None:
        out.append(f"--set-coall={encode_curve(coall)}")
    if cogfx is not None:
        out.append(f"--set-cogfx={encode_curve(cogfx)}")
    return out


def apply(**kw) -> str:
    """Run ryzenadj once with every given setting. Raises sysfs.SysfsError."""
    args = build_args(**kw)
    if not args:
        return ""
    if sysfs.ROOT:
        raise sysfs.SysfsError("ryzenadj disabled under a fake sysfs root")
    return sysfs.run_helper("ryzenadj", *args)
