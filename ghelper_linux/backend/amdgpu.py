"""AMD dGPU tuning through amdgpu sysfs (pp_od_clk_voltage, power_dpm_force_performance_level).

G-Helper has no AMD dGPU clock or power controls (app/Gpu/AMD/AmdGpuControl.cs only reads sensors and
Fans.InitGPU hides the GPU tab for non-NVIDIA GPUs), so the Fans window doesn't show these either; this
module is the backend for them, gated on amdgpu overdrive being enabled (amdgpu.ppfeaturemask bit 14).
Writes go through sysfs.write, which the root helper allows for AMD cards only.
"""
from __future__ import annotations

from .. import sysfs
from . import pci


def dgpu() -> pci.GPU | None:
    return pci.dgpu(pci.AMD)


def _dev(g: pci.GPU | None = None) -> str | None:
    g = g or dgpu()
    if g is None or not g.card:
        return None
    return f"/sys/class/drm/{g.card}/device"


def od_table(g: pci.GPU | None = None) -> dict[str, list[str]]:
    """pp_od_clk_voltage parsed into sections: {"OD_SCLK": [...], "OD_RANGE": [...], ...}."""
    d = _dev(g)
    text = sysfs.read(f"{d}/pp_od_clk_voltage", "") if d else ""
    out: dict[str, list[str]] = {}
    cur = None
    for line in (text or "").splitlines():
        s = line.strip()
        if s.endswith(":") and s[:-1].isupper():
            cur = s[:-1]
            out[cur] = []
        elif cur and s:
            out[cur].append(s)
    return out


def od_available(g: pci.GPU | None = None) -> bool:
    return bool(od_table(g))


def od_range(name: str, g: pci.GPU | None = None) -> tuple[int, int] | None:
    """OD_RANGE line such as 'SCLK:     500Mhz       3000Mhz' or 'SCLK_OFFSET: -500Mhz 1000Mhz'."""
    for line in od_table(g).get("OD_RANGE", []):
        label, _, rest = line.partition(":")
        if label.strip().upper() == name.upper():
            vals = [int(v.lower().replace("mhz", "").replace("mv", "")) for v in rest.split()]
            if len(vals) >= 2:
                return vals[0], vals[1]
    return None


def core_offset_supported(g: pci.GPU | None = None) -> bool:
    """RDNA3+: OD_SCLK_OFFSET section (a clock offset like NVIDIA's)."""
    return "OD_SCLK_OFFSET" in od_table(g)


def commands_for(core_offset: int | None = None, max_sclk: int | None = None,
                 max_mclk: int | None = None) -> list[str]:
    """pp_od_clk_voltage commands, committed with 'c'."""
    cmds = []
    if core_offset is not None:
        cmds.append(f"s {int(core_offset)}")
    if max_sclk is not None:
        cmds.append(f"s 1 {int(max_sclk)}")
    if max_mclk is not None:
        cmds.append(f"m 1 {int(max_mclk)}")
    if cmds:
        cmds.append("c")
    return cmds


def apply(core_offset: int | None = None, max_sclk: int | None = None, max_mclk: int | None = None):
    d = _dev()
    if not d:
        raise sysfs.SysfsError("no AMD dGPU")
    sysfs.write(f"{d}/power_dpm_force_performance_level", "manual")
    for c in commands_for(core_offset, max_sclk, max_mclk):
        sysfs.write(f"{d}/pp_od_clk_voltage", c)


def reset():
    d = _dev()
    if not d:
        raise sysfs.SysfsError("no AMD dGPU")
    sysfs.write(f"{d}/pp_od_clk_voltage", "r")
    sysfs.write(f"{d}/pp_od_clk_voltage", "c")
    sysfs.write(f"{d}/power_dpm_force_performance_level", "auto")


def power_cap_w(g: pci.GPU | None = None) -> tuple[float, float, float] | None:
    """(current, min, max) board power cap in W from the card's hwmon, if it has one."""
    g = g or dgpu()
    h = g.hwmon() if g else None
    if not h:
        return None
    cur, lo, hi = (sysfs.read_int(f"{h}/power1_cap{s}") for s in ("", "_min", "_max"))
    if cur is None:
        return None
    return cur / 1e6, (lo or 0) / 1e6, (hi or cur) / 1e6
