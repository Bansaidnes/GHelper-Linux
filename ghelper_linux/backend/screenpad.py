"""Extra-window hardware options with a Linux sysfs backend: Screenpad brightness (asus_screenpad
backlight, ScreenPad* ACPI devices upstream), MiniLED mode (ScreenControl.ToogleMiniled), and the
asus-armoury / asus-nb-wmi switches shown in Extra (boot sound, MCU powersave, XG Mobile, iGPU memory).

Everything reads sysfs through ghelper_linux.sysfs, so it follows GHELPER_SYSFS_ROOT fixtures."""
from __future__ import annotations

from .. import sysfs

ARMOURY = "/sys/class/firmware-attributes/asus-armoury/attributes"
WMI = "/sys/devices/platform/asus-nb-wmi"
BACKLIGHT = "/sys/class/backlight"


class HwError(RuntimeError):
    pass


# ---------------------------------------------------------------- generic attribute (armoury first, asus-nb-wmi next)
class Attr:
    """One firmware switch. `key` is the asus-armoury attribute name; `wmi` the older asus-nb-wmi file."""

    def __init__(self, key: str, wmi: str | None = None):
        self.key, self.wmi = key, wmi

    def path(self) -> str | None:
        if sysfs.exists(f"{ARMOURY}/{self.key}/current_value"):
            return f"{ARMOURY}/{self.key}/current_value"
        if self.wmi and sysfs.exists(f"{WMI}/{self.wmi}"):
            return f"{WMI}/{self.wmi}"
        return None

    def available(self) -> bool:
        return self.path() is not None

    def get(self) -> int | None:
        p = self.path()
        return sysfs.read_int(p) if p else None

    def options(self) -> list[int]:
        pv = sysfs.read(f"{ARMOURY}/{self.key}/possible_values") or ""
        vals = [int(x) for x in pv.replace(",", ";").split(";") if x.strip().lstrip("-").isdigit()]
        if vals:
            return vals
        lo, hi = (sysfs.read_int(f"{ARMOURY}/{self.key}/{n}") for n in ("min_value", "max_value"))
        return list(range(lo, hi + 1)) if lo is not None and hi is not None and hi - lo <= 64 else []

    def set(self, value: int, armoury=None):
        """Write through asusd's armoury object when it has the attribute (no polkit prompt), else sysfs."""
        if armoury is not None and sysfs.exists(f"{ARMOURY}/{self.key}/current_value"):
            try:
                if armoury.has(self.key):
                    armoury.set(self.key, int(value))
                    return
            except Exception:                           # noqa: BLE001 - fall back to sysfs
                pass
        p = self.path()
        if not p:
            raise HwError(f"{self.key} is not available")
        try:
            sysfs.write(p, int(value))
        except sysfs.SysfsError as e:
            raise HwError(str(e)) from e


BOOT_SOUND = Attr("boot_sound", "boot_sound")
MCU_POWERSAVE = Attr("mcu_powersave")
XG_MOBILE = Attr("egpu_enable", "egpu_enable")
XG_CONNECTED = Attr("egpu_connected", "egpu_connected")


XG_ON, XG_ON_SPECIAL = 1, 2     # asus-armoury egpu_enable enum: 1 = ACPI 0x1, 2 = ACPI 0x101 (6850M dock)
PENDING_REBOOT = f"{ARMOURY}/pending_reboot"


def xg_active() -> bool:
    """The eGPU is switched on (any non-zero activation value)."""
    return bool(XG_MOBILE.get())


def xg_special_gpu() -> bool:
    """HardwareControl: a Radeon 6850M XT on the bus means the 2022 XG Mobile, which upstream activates with
    0x101 ('xgm_special'). The dock's GPU: AMD Navi 22 (73DF) with ASUS's subsystem vendor."""
    for d in sysfs.glob("/sys/bus/pci/devices/*"):
        if (sysfs.read_int(f"{d}/vendor") == 0x1002 and sysfs.read_int(f"{d}/device") == 0x73DF
                and sysfs.read_int(f"{d}/subsystem_vendor") == 0x1043):
            return True
    return False


def xg_enable_value(cfg: dict) -> int:
    """ToggleXGM: 0x101 for the 6850M dock where the kernel can send it (asus-armoury lists 4 values), else 1."""
    if XG_MOBILE.path() != f"{ARMOURY}/{XG_MOBILE.key}/current_value" or XG_ON_SPECIAL not in XG_MOBILE.options():
        return XG_ON
    from . import xgm
    return XG_ON_SPECIAL if cfg.get("xgm_special") or xgm.special_model() else XG_ON


def pending_reboot() -> bool:
    """asus-armoury sets this after a partial eGPU activation (ACPI result 0x02)."""
    return sysfs.read_int(PENDING_REBOOT) == 1


def xg_connected() -> bool:
    """AsusACPI.IsXGConnected (GPUXGConnected): the dock is plugged in. Firmware without the attribute: the
    enable switch alone is taken as 'there is a connector' so the toggle stays reachable."""
    if XG_CONNECTED.available():
        return XG_CONNECTED.get() == 1
    return XG_MOBILE.available()
APU_MEM = Attr("apu_mem")
MINI_LED = Attr("mini_led_mode", "mini_led_mode")


# ---------------------------------------------------------------- MiniLED
# Kernel numbering (asus-armoury ABI): 0 one zone, 1 multi zone, 2 multi zone strong. The logic lives in
# backend/display.py; these wrappers keep older callers working.
def miniled_next(current: int, three_state: bool) -> tuple[int, str]:
    from . import display
    return display.miniled_next(current, three_state)


def miniled_toggle(armoury=None) -> str:
    from . import display
    try:
        return display.miniled_toggle(armoury)
    except display.DisplayError as e:
        raise HwError(str(e)) from e


# ---------------------------------------------------------------- Screenpad
def screenpad_dir() -> str | None:
    for n in sysfs.listdir(BACKLIGHT):
        if "screenpad" in n.lower():
            return f"{BACKLIGHT}/{n}"
    return None


def screenpad_supported() -> bool:
    return screenpad_dir() is not None


def screenpad_max() -> int:
    d = screenpad_dir()
    return max(1, sysfs.read_int(f"{d}/max_brightness", 255)) if d else 255


def screenpad_get() -> int:
    """Brightness in percent (-1 = off), the scale G-Helper stores in config key `screenpad`."""
    d = screenpad_dir()
    if not d:
        raise HwError("No Screenpad")
    if sysfs.read_int(f"{d}/bl_power", 0):
        return -1
    return round(100 * sysfs.read_int(f"{d}/brightness", 0) / screenpad_max())


def screenpad_set(percent: int):
    """percent 0..100, or -1/negative for off (ApplyScreenpadAction)."""
    d = screenpad_dir()
    if not d:
        raise HwError("No Screenpad")
    try:
        if percent < 0:
            sysfs.write(f"{d}/brightness", 0)
            if sysfs.exists(f"{d}/bl_power"):
                sysfs.write(f"{d}/bl_power", 4)
            return
        if sysfs.exists(f"{d}/bl_power"):
            sysfs.write(f"{d}/bl_power", 0)
        sysfs.write(f"{d}/brightness", round(screenpad_max() * min(100, percent) / 100))
    except sysfs.SysfsError as e:
        raise HwError(str(e)) from e


def screenpad_step(cfg: dict, delta: int) -> int:
    """SetScreenpad(delta): +-10 percent, saved in cfg['screenpad']. delta=100 cycles 100 -> 0 -> off (the
    Screenpad key). Returns the new percent (-1 = off)."""
    cur = int(cfg.get("screenpad", 100))
    if delta == 100:
        cur = 100 if cur < 0 else 0 if cur >= 100 else -10
    else:
        cur = max(0, min(100, cur + delta))
    cfg["screenpad"] = cur
    screenpad_set(cur)
    return -1 if cur < 0 else cur


# ---------------------------------------------------------------- iGPU memory (apu_mem)
def apu_labels(options: list[int]) -> list[str]:
    """asus-armoury apu_mem values are in GB (0 = automatic)."""
    return ["Auto" if o == 0 else f"{o}G" for o in options]
