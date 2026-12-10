"""Minimal ctypes binding to NVIDIA's NVML (libnvidia-ml.so.1).

Only what G-Helper's GPU section needs: sensors (temp, power, clocks, usage),
the power-limit range/value, and clock offsets. Reads work as a normal user;
writes (set power limit, set clock offsets) need root and go through the helper.
"""
from __future__ import annotations

import ctypes
from dataclasses import dataclass

NVML_SUCCESS = 0
NVML_TEMPERATURE_GPU = 0
NVML_CLOCK_GRAPHICS = 0
NVML_CLOCK_MEM = 2
NVML_PSTATE_0 = 0

_ERRORS = {
    1: "NVML not initialized", 2: "invalid argument", 3: "not supported by this GPU/driver",
    4: "no permission (needs root)", 6: "not found", 9: "driver not loaded",
    12: "function not found in this driver", 13: "GPU is lost", 999: "unknown NVML error",
}


class NvmlError(RuntimeError):
    def __init__(self, code: int, func: str):
        self.code = code
        super().__init__(f"{func}: {_ERRORS.get(code, f'error {code}')}")


class _Utilization(ctypes.Structure):
    _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]


class _ClockOffset(ctypes.Structure):
    # nvmlClockOffset_v1
    _fields_ = [
        ("version", ctypes.c_uint),
        ("type", ctypes.c_uint),
        ("pstate", ctypes.c_uint),
        ("clockOffsetMHz", ctypes.c_int),
        ("minClockOffsetMHz", ctypes.c_int),
        ("maxClockOffsetMHz", ctypes.c_int),
    ]


_CLOCK_OFFSET_V1 = ctypes.sizeof(_ClockOffset) | (1 << 24)


@dataclass
class OffsetInfo:
    current: int
    min: int
    max: int


class Nvml:
    """One NVIDIA GPU. Selected by PCI bus id (``bus_id`` or discovered from sysfs); falls back to
    NVML index 0 only when sysfs shows no NVIDIA GPU. Raises NvmlError if NVML/GPU is unavailable."""

    def __init__(self, index: int = 0, bus_id: str | None = None):
        try:
            self._lib = ctypes.CDLL("libnvidia-ml.so.1")
        except OSError as e:  # no driver installed
            raise NvmlError(9, "load libnvidia-ml") from e
        self._call("nvmlInit_v2")
        self._dev = ctypes.c_void_p()
        try:
            if bus_id is None and index == 0:
                from . import pci
                g = pci.nvidia()
                bus_id = g.bus_id if g else None
            if bus_id is not None:
                self._call("nvmlDeviceGetHandleByPciBusId_v2", ctypes.c_char_p(bus_id.encode()),
                           ctypes.byref(self._dev))
            else:
                self._call("nvmlDeviceGetHandleByIndex_v2", ctypes.c_uint(index), ctypes.byref(self._dev))
        except BaseException:
            # nvmlInit is reference counted: without this shutdown the init leaks and keeps /dev/nvidiactl and
            # /dev/nvidia-caps open for the life of the app, which blocks unplugging the card (XG Mobile switch)
            self.close()
            raise

    def _call(self, func: str, *args):
        fn = getattr(self._lib, func, None)
        if fn is None:
            raise NvmlError(12, func)
        rc = fn(*args)
        if rc != NVML_SUCCESS:
            raise NvmlError(rc, func)

    def close(self):
        try:
            self._call("nvmlShutdown")
        except NvmlError:
            pass

    # ---- sensors -------------------------------------------------------
    def name(self) -> str:
        buf = ctypes.create_string_buffer(96)
        self._call("nvmlDeviceGetName", self._dev, buf, ctypes.c_uint(96))
        return buf.value.decode()

    def temperature(self) -> int:
        v = ctypes.c_uint()
        self._call("nvmlDeviceGetTemperature", self._dev, NVML_TEMPERATURE_GPU, ctypes.byref(v))
        return v.value

    def power_w(self) -> float:
        v = ctypes.c_uint()
        self._call("nvmlDeviceGetPowerUsage", self._dev, ctypes.byref(v))
        return v.value / 1000

    def utilization(self) -> int:
        u = _Utilization()
        self._call("nvmlDeviceGetUtilizationRates", self._dev, ctypes.byref(u))
        return u.gpu

    def clock_mhz(self, which: int = NVML_CLOCK_GRAPHICS) -> int:
        v = ctypes.c_uint()
        self._call("nvmlDeviceGetClockInfo", self._dev, ctypes.c_uint(which), ctypes.byref(v))
        return v.value

    def max_clock_mhz(self, which: int = NVML_CLOCK_GRAPHICS) -> int:
        v = ctypes.c_uint()
        self._call("nvmlDeviceGetMaxClockInfo", self._dev, ctypes.c_uint(which), ctypes.byref(v))
        return v.value

    # ---- power limit ---------------------------------------------------
    def power_limit_range_w(self) -> tuple[int, int]:
        lo, hi = ctypes.c_uint(), ctypes.c_uint()
        self._call("nvmlDeviceGetPowerManagementLimitConstraints", self._dev, ctypes.byref(lo), ctypes.byref(hi))
        return lo.value // 1000, hi.value // 1000

    def power_limit_w(self) -> int:
        v = ctypes.c_uint()
        self._call("nvmlDeviceGetPowerManagementLimit", self._dev, ctypes.byref(v))
        return round(v.value / 1000)

    def default_power_limit_w(self) -> int:
        v = ctypes.c_uint()
        self._call("nvmlDeviceGetPowerManagementDefaultLimit", self._dev, ctypes.byref(v))
        return round(v.value / 1000)

    def enforced_power_limit_w(self) -> int:
        v = ctypes.c_uint()
        self._call("nvmlDeviceGetEnforcedPowerLimit", self._dev, ctypes.byref(v))
        return round(v.value / 1000)

    def set_power_limit_w(self, watts: int):  # root
        self._call("nvmlDeviceSetPowerManagementLimit", self._dev, ctypes.c_uint(int(watts) * 1000))

    # ---- clock offsets -------------------------------------------------
    def clock_offset(self, which: int) -> OffsetInfo:
        o = _ClockOffset(version=_CLOCK_OFFSET_V1, type=which, pstate=NVML_PSTATE_0)
        self._call("nvmlDeviceGetClockOffsets", self._dev, ctypes.byref(o))
        return OffsetInfo(o.clockOffsetMHz, o.minClockOffsetMHz, o.maxClockOffsetMHz)

    def set_clock_offset(self, which: int, mhz: int):  # root
        o = _ClockOffset(version=_CLOCK_OFFSET_V1, type=which, pstate=NVML_PSTATE_0, clockOffsetMHz=int(mhz))
        self._call("nvmlDeviceSetClockOffsets", self._dev, ctypes.byref(o))
