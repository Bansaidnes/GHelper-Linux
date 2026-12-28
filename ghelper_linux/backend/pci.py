"""GPU discovery from /sys/bus/pci/devices (no hardcoded bus addresses)."""
from __future__ import annotations

import os
from dataclasses import dataclass, replace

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
        # Integrated: the boot GPU (unless it is NVIDIA, which can be boot GPU in dGPU-mux mode),
        # an Intel/AMD GPU on the root bus (bus 00), or an AMD APU exposing sysfs `uma`.
        integrated = vendor != NVIDIA and (
            boot or (vendor in (INTEL, AMD) and _bus(bdf) == "00")
            or (vendor == AMD and sysfs.exists(f"{d}/uma"))
        )
        card, render = _dri(d)
        out.append(GPU(bdf, vendor, boot, integrated, sysfs.read(f"{d}/power/runtime_status"), card, render))
    return _fix_ultimate(out)


MUX = ("/sys/class/firmware-attributes/asus-armoury/attributes/gpu_mux_mode/current_value",
       "/sys/devices/platform/asus-nb-wmi/gpu_mux_mode")


def _fix_ultimate(out: list[GPU]) -> list[GPU]:
    """In Ultimate the discrete GPU is the boot GPU. Next to an AMD iGPU (not on bus 00, so only boot_vga tells it
    apart) that reads the wrong way round."""
    amd = [g for g in out if g.vendor == AMD and _bus(g.bdf) != "00"]
    if len(amd) == 1 and not amd[0].boot_vga and any(g.vendor == NVIDIA and g.boot_vga for g in out) \
            and not any(g.integrated for g in out):
        return [replace(g, integrated=True) if g is amd[0] else g for g in out]
    if len(amd) == 2 and len(out) == 2 and amd[0].boot_vga != amd[1].boot_vga:
        mux = next((v for v in (sysfs.read_int(p) for p in MUX) if v is not None), None)
        boot, other = sorted(amd, key=lambda g: not g.boot_vga)
        vram = [sysfs.read_int(f"{g.path}/mem_info_vram_total") or 0 for g in (boot, other)]
        if mux == 0 and vram[0] > vram[1] > 0:      # both must agree: the boot GPU has the bigger memory too
            return [replace(g, integrated=not g.boot_vga) for g in out]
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
