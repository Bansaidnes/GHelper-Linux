"""Read-only sensors for the header lines: CPU/GPU temperature, fan speed, battery power."""
from __future__ import annotations

import glob
import os
from dataclasses import dataclass

FAN_MAX_RPM = 6800  # GU605 fans top out around here; used for G-Helper style percentages


def _read(path: str, default=None):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return default


def _hwmon(name: str) -> str | None:
    for h in glob.glob("/sys/class/hwmon/hwmon*"):
        if _read(f"{h}/name") == name:
            return h
    return None


@dataclass
class Snapshot:
    cpu_temp: int | None
    gpu_temp: int | None
    cpu_fan_rpm: int | None
    gpu_fan_rpm: int | None
    gpu_power_w: float | None
    battery_w: float | None      # + charging, - discharging
    battery_pct: int | None
    battery_status: str
    on_battery: bool

    @staticmethod
    def pct(rpm: int | None) -> int | None:
        return None if rpm is None else min(100, round(rpm * 100 / FAN_MAX_RPM))


class Sensors:
    def __init__(self):
        self.asus = _hwmon("asus")
        self.core = _hwmon("coretemp")
        self.bat = next(iter(sorted(glob.glob("/sys/class/power_supply/BAT*"))), None)

    def _fan(self, label: str) -> int | None:
        if not self.asus:
            return None
        for lab in glob.glob(f"{self.asus}/fan*_label"):
            if _read(lab) == label:
                v = _read(lab.replace("_label", "_input"))
                return int(v) if v is not None else None
        return None

    def _gpu_active(self) -> bool:
        # Don't wake a sleeping dGPU just to read its temperature (that costs battery).
        st = _read("/sys/bus/pci/devices/0000:01:00.0/power/runtime_status", "active")
        return st == "active"

    def read(self) -> Snapshot:
        cpu = _read(f"{self.core}/temp1_input") if self.core else None
        gpu_t = gpu_p = None
        if self._gpu_active():
            # Open NVML only for this read: holding it open keeps the dGPU awake (battery drain).
            try:
                from .nvml import Nvml
                nv = Nvml()
                try:
                    gpu_t, gpu_p = nv.temperature(), nv.power_w()
                finally:
                    nv.close()
            except Exception:
                pass
        bw = pct = None
        status = "Unknown"
        if self.bat:
            cur, volt = _read(f"{self.bat}/current_now"), _read(f"{self.bat}/voltage_now")
            status = _read(f"{self.bat}/status", "Unknown")
            if cur and volt:
                bw = int(cur) * int(volt) / 1e12
                if status == "Discharging":
                    bw = -bw
            p = _read(f"{self.bat}/capacity")
            pct = int(p) if p else None
        online = any(_read(f"{a}/online") == "1" for a in glob.glob("/sys/class/power_supply/AC*") +
                     glob.glob("/sys/class/power_supply/ACAD*"))
        return Snapshot(int(cpu) // 1000 if cpu else None, gpu_t, self._fan("cpu_fan"), self._fan("gpu_fan"),
                        gpu_p, bw, pct, status, not online)


def usb_c_power() -> bool:
    """True when charging from USB-C (UCSI source online) rather than the barrel charger."""
    import glob
    for d in glob.glob("/sys/class/power_supply/ucsi-source-psy-*"):
        try:
            if open(f"{d}/online").read().strip() == "1":
                return True
        except OSError:
            pass
    return False
