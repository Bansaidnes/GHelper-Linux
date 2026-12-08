"""GPU tuning that goes beyond asusd: NVML clock offsets (root, via the helper) and
the vBIOS power-limit info. Setting the NVML power limit is refused by NVIDIA's
driver on laptop GPUs, so that control is reported unavailable with the reason."""
from __future__ import annotations

import os
import shutil
import subprocess

from .nvml import NVML_CLOCK_GRAPHICS, NVML_CLOCK_MEM, Nvml, NvmlError

HELPER = "/usr/local/libexec/ghelper-linux-helper"
DGPU_PM = "/sys/bus/pci/devices/0000:01:00.0/power/runtime_status"

POWER_LIMIT_REASON = ("NVIDIA's driver does not allow changing the power limit on laptop GPUs "
                      "(NVML: not supported), whatever the vBIOS. Use GPU Power (TGP) and Dynamic Boost.")


def helper_available() -> tuple[bool, str]:
    if not os.path.exists(HELPER):
        return False, "Root helper not installed (run install.sh)"
    if not shutil.which("pkexec"):
        return False, "pkexec not found"
    return True, ""


def gpu_present() -> bool:
    return os.path.exists(DGPU_PM)


def info() -> dict:
    """Clock offset ranges/values and power-limit info. Wakes the dGPU briefly."""
    nv = Nvml()
    try:
        out = {"name": nv.name()}
        try:
            out["power_range"] = nv.power_limit_range_w()
            out["power_default"] = nv.default_power_limit_w()
            out["power_enforced"] = nv.enforced_power_limit_w()
        except NvmlError as e:
            out["power_error"] = str(e)
        for key, which in (("core", NVML_CLOCK_GRAPHICS), ("memory", NVML_CLOCK_MEM)):
            try:
                o = nv.clock_offset(which)
                out[key] = {"current": o.current, "min": o.min, "max": o.max}
            except NvmlError as e:
                out[key] = {"error": str(e)}
        return out
    finally:
        nv.close()


def apply_offsets(core: int, memory: int) -> str:
    """Set clock offsets through the polkit-gated root helper. Returns helper output."""
    ok, why = helper_available()
    if not ok:
        raise RuntimeError(why)
    r = subprocess.run(["pkexec", HELPER, "offsets", str(int(core)), str(int(memory))],
                       capture_output=True, text=True, timeout=60)
    if r.returncode:
        raise RuntimeError(r.stderr.strip() or r.stdout.strip() or "helper failed")
    return r.stdout.strip()
