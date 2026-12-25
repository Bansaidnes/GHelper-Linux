"""Live readings for the overlay: everything HardwareOverlay shows, read from /proc and /sys (no root).

CPU package power (RAPL energy_uj) is root-only on current kernels, so it is shown only when it can be read.
FPS needs a frame-timing source (ETW on Windows); on Linux it comes from MangoHud's log, see mangohud.py.
"""
from __future__ import annotations

import ctypes
import os
import time
from dataclasses import dataclass

from .. import sysfs
from ..backend import pci
from ..backend.sensors import Sensors, Snapshot
from . import config


@dataclass
class Readings:
    snap: Snapshot | None = None
    cpu_usage: int | None = None
    cpu_clock: int | None = None            # MHz, mean of the cores
    cpu_power: float | None = None
    ram_used_mb: int | None = None
    ram_percent: int | None = None
    gpu_usage: int | None = None
    gpu_clock: int | None = None
    gpu_power: float | None = None
    vram_used_mb: int | None = None
    vram_percent: int | None = None
    cpu_name: str = ""
    gpu_name: str = ""


def parse_stat(text: str) -> tuple[int, int] | None:
    """(busy, total) jiffies from the aggregate 'cpu' line of /proc/stat."""
    for line in text.splitlines():
        if line.startswith("cpu "):
            v = [int(x) for x in line.split()[1:9]]
            idle = v[3] + v[4]
            return sum(v) - idle, sum(v)
    return None


def parse_meminfo(text: str) -> tuple[int, int] | None:
    """(used_mb, percent) = MemTotal - MemAvailable."""
    d = {}
    for line in text.splitlines():
        k, _, rest = line.partition(":")
        if k in ("MemTotal", "MemAvailable"):
            d[k] = int(rest.split()[0])
    if len(d) < 2 or not d["MemTotal"]:
        return None
    used = d["MemTotal"] - d["MemAvailable"]
    return used // 1024, round(used * 100 / d["MemTotal"])


def cpu_name() -> str:
    for line in (sysfs.read("/proc/cpuinfo", "") or "").splitlines():
        if line.startswith("model name"):
            return config.short_cpu_name(line.partition(":")[2].strip())
    return ""


class _MemInfo(ctypes.Structure):
    _fields_ = [("total", ctypes.c_ulonglong), ("free", ctypes.c_ulonglong), ("used", ctypes.c_ulonglong)]


class Source:
    """Samples the machine once per call; keeps the previous /proc/stat and RAPL counters."""

    def __init__(self, sensors: Sensors | None = None):
        self.sensors = sensors or Sensors()
        self._stat: tuple[int, int] | None = None
        self._rapl: tuple[float, int] | None = None
        self.cpu_name = cpu_name()
        self.gpu_name = ""
        self.want_gpu_extra = True

    def reset_power(self):
        self._rapl = None

    def _cpu_usage(self) -> int | None:
        cur = parse_stat(sysfs.read("/proc/stat", "") or "")
        prev, self._stat = self._stat, cur
        if not cur or not prev or cur[1] == prev[1]:
            return None
        return max(0, min(100, round((cur[0] - prev[0]) * 100 / (cur[1] - prev[1]))))

    @staticmethod
    def _cpu_clock() -> int | None:
        vals = [sysfs.read_int(f) for f in sysfs.glob("/sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_cur_freq")]
        vals = [v for v in vals if v]
        return round(sum(vals) / len(vals) / 1000) if vals else None

    def _cpu_power(self) -> float | None:
        e = sysfs.read_int("/sys/class/powercap/intel-rapl:0/energy_uj")     # unreadable without root: None
        if e is None:
            return None
        now, prev, self._rapl = time.monotonic(), self._rapl, (time.monotonic(), e)
        if not prev or now <= prev[0] or e < prev[1]:
            return None
        return round((e - prev[1]) / 1e6 / (now - prev[0]), 1)

    def _gpu_extra(self, r: Readings):
        """Clock and VRAM of the dGPU, without waking a suspended one."""
        g = pci.dgpu()
        if g is None or not g.active or os.environ.get("GHELPER_SYSFS_ROOT"):    # never open NVML for a fixture
            return
        from ..backend import xgm_live
        if g.is_nvidia and not xgm_live.busy:       # not while the XG Mobile switch unplugs the card
            try:
                from ..backend.nvml import Nvml
                nv = Nvml(bus_id=g.bus_id)
                try:
                    if not self.gpu_name:
                        self.gpu_name = config.short_gpu_name(nv.name())
                    r.gpu_clock = nv.clock_mhz()
                    mem = _MemInfo()
                    nv._call("nvmlDeviceGetMemoryInfo", nv._dev, ctypes.byref(mem))
                    r.vram_used_mb = mem.used // (1 << 20)
                    r.vram_percent = round(mem.used * 100 / mem.total) if mem.total else None
                finally:
                    nv.close()
            except Exception:  # noqa: BLE001 - no NVML / driver: the block stays empty
                pass
        elif g.is_amd:
            used, total = sysfs.read_int(f"{g.path}/mem_info_vram_used"), sysfs.read_int(f"{g.path}/mem_info_vram_total")
            if used is not None and total:
                r.vram_used_mb, r.vram_percent = used >> 20, round(used * 100 / total)
            h = g.hwmon()
            f = sysfs.read_int(f"{h}/freq1_input") if h else None
            r.gpu_clock = f // 1_000_000 if f else None

    def read(self, need_extra: bool = True) -> Readings:
        s = self.sensors.read()
        r = Readings(snap=s, cpu_name=self.cpu_name, gpu_name=self.gpu_name)
        r.cpu_usage = self._cpu_usage()
        r.gpu_usage, r.gpu_power = s.gpu_usage, s.gpu_power_w
        if need_extra:
            r.cpu_clock = self._cpu_clock()
            r.cpu_power = self._cpu_power()
            mem = parse_meminfo(sysfs.read("/proc/meminfo", "") or "")
            if mem:
                r.ram_used_mb, r.ram_percent = mem
            if self.want_gpu_extra:
                self._gpu_extra(r)
                r.gpu_name = self.gpu_name
        return r


# ------------------------------------------------------------------ "Overlay only in games"
GAME_COMMS = ("gamescope", "wineserver", "wine64-preloader", "wine-preloader", "reaper", "sober")   # Roblox


def game_running(proc: str | None = None) -> bool:
    """Stand-in for upstream's foreground-process check, which Wayland does not allow: a Steam/Proton game
    (steam's 'reaper' wrapper), Wine or gamescope process of this user is running."""
    root = proc or sysfs.p("/proc")
    me = os.getuid()
    try:
        pids = [x for x in os.listdir(root) if x.isdigit()]
    except OSError:
        return False
    for pid in pids:
        try:
            if os.stat(f"{root}/{pid}").st_uid != me:
                continue
            with open(f"{root}/{pid}/comm", "rb") as f:      # bytes: comm can end in half a UTF-8 character
                if f.read().decode("utf-8", "replace").strip() in GAME_COMMS:
                    return True
        except OSError:
            continue
    return False
