"""GPU discovery from /sys/bus/pci/devices (no hardcoded bus addresses)."""
from __future__ import annotations

import os
from dataclasses import dataclass

from .. import sysfs

NVIDIA, AMD, INTEL = 0x10DE, 0x1002, 0x8086
VENDOR_NAMES = {NVIDIA: "NVIDIA", AMD: "AMD", INTEL: "Intel"}
PCI = "/sys/bus/pci/devices"


@dataclass(frozen=True)
class GPU:
    bdf: str                      # e.g. "0000:01:00.0"
    vendor: int
    boot_vga: bool
    integrated: bool
    runtime_status: str | None    # "active" / "suspended" / None if unknown
    card: str | None = None       # "card0"
    render: str | None = None     # "renderD129"

    @property
    def path(self) -> str:
        return f"{PCI}/{self.bdf}"

    @property
    def vendor_name(self) -> str:
        return VENDOR_NAMES.get(self.vendor, f"0x{self.vendor:04x}")

    @property
    def is_nvidia(self) -> bool:
        return self.vendor == NVIDIA

    @property
    def is_amd(self) -> bool:
        return self.vendor == AMD

    @property
    def active(self) -> bool:
        """Not runtime-suspended (unknown counts as active, like a desktop GPU without runtime PM)."""
        return self.runtime_status in (None, "active", "resuming")

    @property
    def bus_id(self) -> str:
        """NVML style id: 00000000:01:00.0"""
        dom, rest = self.bdf.split(":", 1)
        return f"{dom.zfill(8)}:{rest}"

    @property
    def render_node(self) -> str | None:
        return f"/dev/dri/{self.render}" if self.render else None

    @property
    def card_node(self) -> str | None:
        return f"/dev/dri/{self.card}" if self.card else None

    def hwmon(self) -> str | None:
        """The device's own hwmon directory (amdgpu, nouveau ...), if any."""
        hs = sysfs.glob(f"{self.path}/hwmon/hwmon*")
        return hs[0] if hs else None


def _bus(bdf: str) -> str:
    return bdf.split(":")[1] if bdf.count(":") >= 2 else ""


def _dri(path: str) -> tuple[str | None, str | None]:
    names = sysfs.listdir(f"{path}/drm")
    card = next((n for n in names if n.startswith("card") and n[4:].isdigit()), None)
    render = next((n for n in names if n.startswith("renderD")), None)
    return card, render


def gpus() -> list[GPU]:
    out = []
    for d in sysfs.glob(f"{PCI}/*"):
        cls = sysfs.read_int(f"{d}/class")
        vendor = sysfs.read_int(f"{d}/vendor")
        if cls is None or vendor is None or (cls >> 16) != 0x03:
            continue
        bdf = os.path.basename(d)
        boot = sysfs.read(f"{d}/boot_vga") == "1"
        # Integrated: the boot GPU (unless it is NVIDIA, which can be boot GPU in dGPU-mux mode)
        # or an Intel/AMD GPU on the root bus (bus 00).
        integrated = vendor != NVIDIA and (boot or (vendor in (INTEL, AMD) and _bus(bdf) == "00"))
        card, render = _dri(d)
        out.append(GPU(bdf, vendor, boot, integrated, sysfs.read(f"{d}/power/runtime_status"), card, render))
    return out


def dgpu(vendor: int | None = None) -> GPU | None:
    """The discrete GPU (NVIDIA preferred, then AMD, then Intel Arc), optionally restricted to a vendor."""
    rank = {NVIDIA: 0, AMD: 1, INTEL: 2}
    cands = [g for g in gpus() if not g.integrated and (vendor is None or g.vendor == vendor)]
    cands.sort(key=lambda g: (rank.get(g.vendor, 9), g.bdf))
    return cands[0] if cands else None


def igpu() -> GPU | None:
    c = [g for g in gpus() if g.integrated]
    return c[0] if c else None


def nvidia() -> GPU | None:
    return next((g for g in gpus() if g.is_nvidia), None)
