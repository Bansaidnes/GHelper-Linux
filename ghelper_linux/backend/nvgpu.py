"""GPU tuning that goes beyond asusd: NVML clock offsets (root, via the helper) and
the vBIOS power-limit info. Setting the NVML power limit is refused by NVIDIA's
driver on laptop GPUs, so that control is reported unavailable with the reason."""
from __future__ import annotations

import os
import shutil
import subprocess

from .. import sysfs
from . import pci
from .nvml import NVML_CLOCK_GRAPHICS, NVML_CLOCK_MEM, Nvml, NvmlError

HELPER = sysfs.HELPER  # single definition lives in sysfs.py


def helper_available() -> tuple[bool, str]:
    if not os.path.exists(HELPER):
        return False, "Root helper not installed (run install.sh)"
    if not shutil.which("pkexec"):
        return False, "pkexec not found"
    return True, ""


def gpu_present() -> bool:
    """An NVIDIA GPU is on the PCI bus (it disappears in Eco mode)."""
    return pci.nvidia() is not None


def _open() -> Nvml:
    """NVML on the NVIDIA GPU found on the PCI bus (by bus id, so a second GPU or an eGPU isn't picked)."""
    g = pci.nvidia()
    return Nvml(bus_id=g.bus_id) if g is not None else Nvml()


def info() -> dict:
    """Clock offset ranges/values and power-limit info. Wakes the dGPU briefly."""
    nv = _open()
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


def _helper(*args) -> str:
    ok, why = helper_available()
    if not ok:
        raise RuntimeError(why)
    r = subprocess.run(["pkexec", HELPER, *map(str, args)], capture_output=True, text=True, timeout=60)
    if r.returncode:
        raise RuntimeError(r.stderr.strip() or r.stdout.strip() or "helper failed")
    return r.stdout.strip()


def max_core_clock() -> int:
    nv = _open()
    try:
        return nv.max_clock_mhz()
    finally:
        nv.close()


def set_clock_limit(mhz: int) -> str:
    """Cap the core clock (0 = no cap), like G-Helper's Core Clock Limit / nvidia-smi -lgc."""
    return _helper("clocklimit", int(mhz))


def apply_offsets(core: int, memory: int) -> str:
    """Set clock offsets through the polkit-gated root helper. Returns helper output."""
    return _helper("offsets", int(core), int(memory))


# ------------------------------------------------------------------ nvidia-powerd (Dynamic Boost daemon)
def _systemctl(*args) -> int:
    try:
        return subprocess.run(["systemctl", *args], capture_output=True, timeout=5).returncode
    except (OSError, subprocess.SubprocessError):
        return -1


def powerd_installed() -> bool:
    """The unit exists (nvidia-utils ships it); `systemctl cat` fails for unknown units."""
    return _systemctl("cat", "nvidia-powerd.service") == 0


def powerd_running() -> bool:
    return _systemctl("is-active", "--quiet", "nvidia-powerd.service") == 0


def powerd_start_cmd() -> list[str]:
    """Arguments for pkexec: clear systemd's start limit and (re)enable + start the daemon, in one password prompt."""
    return ["/bin/sh", "-c", "systemctl reset-failed nvidia-powerd.service; "
            "systemctl enable --now nvidia-powerd.service"]
