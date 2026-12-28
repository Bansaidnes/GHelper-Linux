"""Read-only sensors for the header lines: CPU/GPU temperature, fan speed, battery/AC state."""
from __future__ import annotations

from dataclasses import dataclass, field

from .. import sysfs
from . import pci

# Fan speed limits per model, from G-Helper's app/Fan/FanSensorControl.cs (GetDefaultMax / GetDefaultMin),
# in upstream's unit of 100 RPM: (CPU, GPU, Mid). First substring match of the DMI product name wins, in
# upstream's order. Calibrate in Fans + Power measures the real maximum and stores it as cfg["fan_max_<n>"].
FAN_DEFAULT_MIN, FAN_DEFAULT_MAX, FAN_XGM_MAX, FAN_INADEQUATE_MAX = 18, 58, 72, 104
FAN_MAX_BY_MODEL: dict[str, tuple[int, int, int]] = {
    "GA401I": (78, 76, 58), "GA401": (71, 73, 58), "GA402": (55, 56, 58),
    "G513R": (58, 60, 58), "G513Q": (69, 69, 58), "GA503": (64, 64, 58),
    "GU603": (62, 64, 58),
    "FA507R": (63, 57, 58), "FA507X": (63, 68, 58),
    "FX607J": (74, 72, 58),
    "GX650": (62, 62, 58),
    "G732": (61, 60, 58), "G713": (56, 60, 58),
    "Z301": (72, 64, 58),
    "GV601": (78, 59, 85),
    "GA403": (68, 68, 80), "GU605": (62, 62, 92),
}
FAN_MIN_BY_MODEL: dict[str, tuple[int, int, int]] = {
    "GA403": (22, 22, 22), "GU605": (22, 22, 22), "HN7306": (22, 22, 22),
}
FAN_MAX_RPM = 6800      # 100 % for the header percentages; the controller sets it from the model's CPU fan


def _by_model(table: dict, product: str, default: tuple) -> tuple:
    p = (product or "").lower()
    return next((v for k, v in table.items() if k.lower() in p), default)


CALIB_MIN_SHARE = 0.85      # a measured maximum below this share of the model's known one is not a maximum


def known_fan_max(product: str, fan: int) -> int | None:
    """The model table's maximum (100 RPM units), None for models without an entry."""
    v = _by_model(FAN_MAX_BY_MODEL, product, None)
    return v[fan] if v and 0 <= fan < 3 else None


def fan_max(product: str, fan: int, cfg: dict | None = None) -> int:
    """FanSensorControl.GetFanMax in 100 RPM units; fan 0 = CPU, 1 = GPU, 2 = Mid, 3 = XG Mobile."""
    if fan == 3:
        return FAN_XGM_MAX
    v = (cfg or {}).get(f"fan_max_{fan}")
    known = known_fan_max(product, fan)
    manual = bool((cfg or {}).get("fan_max_manual"))   # typed in by the user: kept as it is
    if v is not None and known and not manual and int(v) < known * CALIB_MIN_SHARE:
        v = None                        # a calibration that never reached full speed (issue #3): the known value
    if v is None:
        v = _by_model(FAN_MAX_BY_MODEL, product, (FAN_DEFAULT_MAX,) * 3)[fan]
    v = int(v)
    return FAN_DEFAULT_MAX if v < 0 or v > FAN_INADEQUATE_MAX else v


def fan_min(product: str, fan: int) -> int:
    """FanSensorControl.GetFanMin in 100 RPM units."""
    if fan == 3:
        return FAN_DEFAULT_MIN
    return _by_model(FAN_MIN_BY_MODEL, product, (FAN_DEFAULT_MIN,) * 3)[fan]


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


def on_battery() -> bool:
    """Running on battery, as Snapshot.on_battery, without the GPU read (NVML costs ~25 ms a call)."""
    return bool(batteries()) and not ac_online()


def battery_pct() -> int | None:
    bats = batteries()
    return _int(f"{bats[0]}/capacity") if bats else None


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
    igpu: bool = False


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
    from . import xgm_live
    if xgm_live.busy:               # the XG Mobile switch is unplugging the card
        return r
    try:
        from .nvml import Nvml
        nv = Nvml(bus_id=g.bus_id)
        try:
            # one by one: some laptop GPUs don't report their power, which mustn't hide the temperature
            for name, read in (("temp", nv.temperature), ("power_w", nv.power_w), ("usage", nv.utilization)):
                try:
                    setattr(r, name, read())
                except Exception:  # noqa: BLE001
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
        r = _amdgpu(i)
        r.igpu = True
        return r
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
    xg_mobile: bool = False      # the XG Mobile is the active GPU: gpu_temp is the dock's, gpu_fan_rpm the idle laptop fan
    gpu_is_igpu: bool = False    # True when gpu_temp came from the integrated GPU (e.g. Eco mode or iGPU-only)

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
        self._xg = False

    def xg_mobile(self) -> bool:
        """egpu_enable, but not read while the XG Mobile switch runs: the firmware call blocks every read of it."""
        from . import screenpad, xgm_live
        if not xgm_live.busy:
            try:
                self._xg = screenpad.XG_MOBILE.available() and screenpad.xg_active()
            except Exception:  # noqa: BLE001
                self._xg = False
        return self._xg

    def read(self, gpu: GpuReading | None = None) -> Snapshot:
        """gpu: use this reading instead of asking the GPU."""
        gpu = gpu_reading() if gpu is None else gpu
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
                        usb_c_power(), self.fan_max_rpm, self.xg_mobile(), gpu.igpu)
