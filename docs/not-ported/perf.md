# Performance modes, fans and power limits: not ported

- **Full Speed mode** (`app/Mode/Modes.cs` InitFullSpeed, `AsusACPI.PerformanceFullSpeed`): VivoBook-only
  firmware thermal policy 3, offered when WMI `VivoBookMode` has bit 0x40000. In mainline `asus-wmi.c` the
  throttle policy stops at 2 (`PLATFORM_PROFILE_MAX 2`), platform_profile offers only quiet, balanced and
  performance, and VivoBookMode is not read. The kernel has no way to request policy 3, so the mode is not offered.
- **XG Mobile fan curve** (`app/Fans.cs`, `AsusFan.XGM`): the chart exists as a hidden stub. The kernel has
  no XGM fan-curve attribute (the XGM is driven over its own USB HID).
- **Fan hysteresis** (`app/Fans.cs`, ACPI `0x00110034`): there is no kernel attribute for it.
- **Fan floor series / SetFanRange fallback** (`app/Fan/FanSensorControl.cs` GetFanFloor, `AsusACPI.SetFanRange`):
  these are WMI calls that the kernel does not expose. Curves are written through `asus_custom_fan_curve` only.
- **Cross Loading, GPU-to-CPU Dynamic Boost, CPU temp limit 0x9E** (`app/Fans.cs`, `AsusACPI.cs`): asus-armoury
  has no attributes for them. The Intel CPU temperature limit has no Linux path. AMD uses ryzenadj `--tctl-temp`.
- **ppt_platform_sppt** (asus-armoury): upstream has no control for it, so it is not shown.
- **Manual mode for G733** (`app/Mode/ModeControl.cs` manual fan mode): there is no kernel interface for it.
- **StatusMode / mode_command hooks** (`app/Mode/ModeControl.cs`): the Windows status LEDs and the
  per-mode shell commands are not ported.
- **Ryzen "Read Limits"** (`app/Ryzen/RyzenControl.cs`): needs `ryzenadj -i`, which the helper refuses.
- **Per-core Curve Optimizer** (`cpu_uv_cores`, `app/Pawn/RyzenSmu.cs` SetCoPer): upstream sets it from config
  only, with no UI. ryzenadj applies one `--set-coper` per run, and Raphael needs CCD-encoded selectors.
  Untestable without hardware, so only the all-core and iGPU offsets are ported.
- **Periodic Ryzen re-apply timer for Renoir/Mobile APUs** (`app/Mode/ModeControl.cs`): limits are re-applied
  on mode change, AC change and resume only.
- **AMD dGPU controls**: upstream has no UI for them. `backend/amdgpu.py` (OD table parse, core offset,
  sclk/mclk caps, power cap) is backend only.
- **Fan chart keyboard navigation** (`app/Fans.cs` arrow keys on the selected point): mouse only.
- **Windows power mode overlays per custom mode** (`app/Mode/PowerNative.cs`): these map to EPP through asusd
  and are hidden when asusd is not running.
- **Main-window fan % raising the stored maximum** (`app/Fan/FanSensorControl.cs`): the per-model max is set
  through `sensors.set_fan_max_rpm`, but the auto-raise on a higher reading would need frozen `ui/settings.py`.
- **Fan curves on models without `asus_custom_fan_curve`** (`app/Fans.cs` shows the charts anyway): the charts
  are read-only, and Factory Defaults, Clamp, Calibrate and Apply Fan Curve are hidden.
- **Tray menu / CLI custom modes**: frozen `app.py` lists only Silent/Balanced/Turbo, and `--mode` accepts
  only those values. Custom modes are reachable from the Fans + Power window and the mode-cycle key.

## Ported but untested on real hardware
- ryzenadj limits, temperature, CPU/iGPU Curve Optimizer (fixtures and argument validation only)
- Setting the mode through power-profiles-daemon/tuned-ppd D-Bus (no asusd); read-only probing on GU605CW
- Mid fan (pwm3) curve writes (GA403 fixture)
- Fan calibration (Turbo plus 100 % curves, 15 s)
- Reset-required path (GA403UV-style models): switch to balanced, then the target mode
- amdgpu OD writes
- nv_tgp: shown as base + offset because asus-armoury reports min == nv_base_tgp. Whether firmware takes
  the value as absolute or additive is not verified on hardware.
