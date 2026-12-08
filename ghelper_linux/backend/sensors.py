"""Read-only sensors for the header lines: CPU/GPU temperature, fan speed, battery/AC state."""
from __future__ import annotations

from dataclasses import dataclass, field

from .. import sysfs
from . import pci

# TODO(model layer): fan limits differ per laptop. Put real values in FAN_MAX_BY_MODEL (keyed by
# DMI product name, e.g. "GU605CW") or pass fan_max_rpm= to Sensors(); 6800 is only a generic default.
FAN_MAX_RPM = 6800
FAN_MAX_BY_MODEL: dict[str, int] = {}

FAN_FALLBACK_LABELS = {1: "cpu_fan", 2: "gpu_fan", 3: "mid_fan"}
HWMON = "/sys/class/hwmon"
PS = "/sys/class/power_supply"
CPU_SENSORS = ("coretemp", "k10temp", "zenpower", "acpitz")  # then x86_pkg_temp thermal zone


def set_fan_max_rpm(rpm: int | None):
    """Override the 100% fan speed used for percentages (None restores the default)."""
    global FAN_MAX_RPM
    FAN_MAX_RPM = int(rpm) if rpm else 6800


def _read(path: str, default=None):
    return sysfs.read(path, default)


def _int(path: str):
    return sysfs.read_int(path)


def _hwmons(name: str) -> list[str]:
    return [h for h in sysfs.glob(f"{HWMON}/hwmon*") if _read(f"{h}/name") == name]


def _hwmon(name: str) -> str | None:
    h = _hwmons(name)
    return h[0] if h else None


def _temp_by_label(h: str, labels: tuple[str, ...]) -> int | None:
    """Millidegrees from the first tempN whose label is in `labels` (in that order)."""
    by_label = {}
    for lab in sysfs.glob(f"{h}/temp*_label"):
        by_label.setdefault(_read(lab), lab.replace("_label", "_input"))
    for want in labels:
        if want in by_label:
            v = _int(by_label[want])
            if v is not None:
                return v
    return None


def cpu_temp_c() -> int | None:
    """CPU package temperature: coretemp > k10temp > zenpower > acpitz > x86_pkg_temp."""
    for name in CPU_SENSORS:
        for h in _hwmons(name):
            if name == "coretemp":
                v = _temp_by_label(h, ("Package id 0",))
            elif name in ("k10temp", "zenpower"):
                v = _temp_by_label(h, ("Tctl", "Tdie"))
            else:
                v = None
            if v is None:
                v = _int(f"{h}/temp1_input")
            if v is not None:
                return v // 1000
    for z in sysfs.glob("/sys/class/thermal/thermal_zone*"):
        if _read(f"{z}/type") == "x86_pkg_temp":
            v = _int(f"{z}/temp")
            if v is not None:
                return v // 1000
    return None


def fans() -> dict[str, int]:
    """All fans on the asus hwmon: {"cpu_fan": rpm, "gpu_fan": rpm, "mid_fan": rpm}."""
    h = _hwmon("asus")
    out: dict[str, int] = {}
    if not h:
        return out
    for inp in sysfs.glob(f"{h}/fan[0-9]*_input"):
        n = inp.rsplit("/fan", 1)[1].split("_")[0]
        label = _read(f"{h}/fan{n}_label") or FAN_FALLBACK_LABELS.get(int(n), f"fan{n}")
        v = _int(inp)
        if v is not None:
            out[label] = v
    return out


# ------------------------------------------------------------------ power supplies
def _supplies() -> list[tuple[str, str]]:
    return [(d, (_read(f"{d}/type") or "").lower()) for d in sysfs.glob(f"{PS}/*")]


def batteries() -> list[str]:
    """Laptop batteries (not HID device batteries such as wireless mice, scope=Device)."""
    return [d for d, t in _supplies()
            if (t == "battery" or d.rsplit("/", 1)[1].startswith("BAT")) and _read(f"{d}/scope") != "Device"]


def ac_online() -> bool:
    """Any Mains supply, or a USB/USB_PD source, reporting online=1."""
    for d, t in _supplies():
        if t in ("mains", "usb", "usb_pd", "usb_c", "usb_pd_drp") and _read(f"{d}/online") == "1":
            return True
    return False


def usb_c_power() -> bool:
    """True when charging from USB-C (UCSI source online) rather than the barrel charger."""
    return any(_read(f"{d}/online") == "1" for d in sysfs.glob(f"{PS}/ucsi-source-psy-*"))


def battery_watts(bat: str, status: str) -> float | None:
    """+ charging / - discharging, from power_now or current_now * voltage_now."""
    pw = _int(f"{bat}/power_now")
    if pw:
        w = pw / 1e6
    else:
        cur, volt = _int(f"{bat}/current_now"), _int(f"{bat}/voltage_now")
        if not cur or not volt:
            return None
        w = cur * volt / 1e12
    w = abs(w)
    return -w if status == "Discharging" else w


# ------------------------------------------------------------------ GPU
@dataclass
class GpuReading:
    temp: int | None = None
    power_w: float | None = None
    usage: int | None = None


def _amdgpu(g: pci.GPU) -> GpuReading:
    h = g.hwmon()
    r = GpuReading()
    if h:
        t = _int(f"{h}/temp1_input")
        r.temp = None if t is None else t // 1000
        pw = _int(f"{h}/power1_average")
        if pw is None:
            pw = _int(f"{h}/power1_input")
        r.power_w = None if pw is None else pw / 1e6
    r.usage = _int(f"{g.path}/gpu_busy_percent")
    return r


def _nvidia(g: pci.GPU) -> GpuReading:
    # Open NVML only for this read: holding it open keeps the dGPU awake (battery drain).
    r = GpuReading()
    try:
        from .nvml import Nvml
        nv = Nvml(bus_id=g.bus_id)
        try:
            r.temp, r.power_w = nv.temperature(), nv.power_w()
            try:
                r.usage = nv.utilization()
            except Exception:
                pass
        finally:
            nv.close()
    except Exception:
        pass
    return r


def gpu_reading() -> GpuReading:
    """dGPU sensors without waking a runtime-suspended dGPU; falls back to an AMD iGPU."""
    g = pci.dgpu()
    if g is not None:
        if not g.active:
            return GpuReading()
        if g.is_nvidia:
            return _nvidia(g)
        if g.is_amd:
            return _amdgpu(g)
        return GpuReading()
    i = pci.igpu()
    if i is not None and i.is_amd:
        return _amdgpu(i)
    return GpuReading()


# ------------------------------------------------------------------ snapshot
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
    on_battery: bool             # False when plugged in or when there is no battery at all
    mid_fan_rpm: int | None = None
    fans: dict = field(default_factory=dict)   # label -> rpm (every fan found)
    gpu_usage: int | None = None
    has_battery: bool = True
    ac_online: bool = False      # any Mains / USB-PD source online
    usb_c: bool = False          # charging over USB-C (ucsi)
    fan_max_rpm: int | None = None

    @staticmethod
    def pct(rpm: int | None, max_rpm: int | None = None) -> int | None:
        top = max_rpm or FAN_MAX_RPM
        return None if rpm is None else min(100, round(rpm * 100 / top))


class Sensors:
    def __init__(self, fan_max_rpm: int | None = None):
        self.fan_max_rpm = fan_max_rpm
        self.asus = _hwmon("asus")
        self.core = _hwmon("coretemp")
        self.bat = next(iter(batteries()), None)

    def read(self) -> Snapshot:
        gpu = gpu_reading()
        bw = pct = None
        status = "Unknown"
        bats = batteries()
        self.bat = bats[0] if bats else None
        if self.bat:
            status = _read(f"{self.bat}/status", "Unknown")
            bw = battery_watts(self.bat, status)
            pct = _int(f"{self.bat}/capacity")
        f = fans()
        online = ac_online()
        return Snapshot(cpu_temp_c(), gpu.temp, f.get("cpu_fan"), f.get("gpu_fan"), gpu.power_w, bw, pct, status,
                        bool(self.bat) and not online, f.get("mid_fan"), f, gpu.usage, bool(self.bat), online,
                        usb_c_power(), self.fan_max_rpm)
