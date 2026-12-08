"""Root spike: can NVML change the power limit / clock offsets on this mobile GPU?
Writes only values equal to the current state (no-op), then reads back. Run: sudo python3 -I tools/spike_nvml.py"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from ghelper_linux.backend.nvml import NVML_CLOCK_GRAPHICS, NVML_CLOCK_MEM, Nvml, NvmlError  # noqa: E402

n = Nvml()
cur = n.enforced_power_limit_w()
print("enforced limit before:", cur, "W; range", n.power_limit_range_w())
try:
    n.set_power_limit_w(cur)
    print("set_power_limit OK ->", n.enforced_power_limit_w(), "W")
except NvmlError as e:
    print("set_power_limit FAILED:", e)
for which, name in ((NVML_CLOCK_GRAPHICS, "core"), (NVML_CLOCK_MEM, "mem")):
    try:
        off = n.clock_offset(which).current
        n.set_clock_offset(which, off)
        print(f"set_clock_offset {name} OK ->", n.clock_offset(which))
    except NvmlError as e:
        print(f"set_clock_offset {name} FAILED:", e)
