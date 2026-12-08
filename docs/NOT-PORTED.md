# Features not ported from Windows G-Helper

Everything in [seerge/g-helper](https://github.com/seerge/g-helper) that G-Helper Linux does **not** do,
and why. The aim is 1:1 parity; an entry lands here only when there is no Linux interface for it
and one can't reasonably be built, or when the feature is a Windows-only concept.

Each entry: **feature** (upstream source) — reason. *Partial* means part of it is ported; the entry says which part is missing.

## Windows-only concepts
- **Windows power plans and power-mode overlays** (`app/Mode/PowerNative.cs`): Linux has no power plans. Each mode maps to the CPU energy-performance preference through asusd instead.
- **PCIe ASPM toggle, standby networking, hibernate-after** (`app/Mode/PowerNative.cs`, `app/Extra.cs`): these are Windows power-plan settings. Linux sets them through kernel parameters and the desktop's power settings.
- **ASUS services start/stop** (`app/Helpers/AsusService.cs`): Armoury Crate and the ASUS services don't exist on Linux.
- **Armoury Crate uninstall tool link** (`app/Settings.cs`): Windows-only.
- **Windows Dynamic Lighting registry and the "Disable Dynamic Lighting" link** (`app/Helpers/DynamicLightingHelper.cs`): Windows-only.
- **Keystone sound scheme** (`app/Helpers/Keystone.cs`): switches a Windows sound scheme.

## No Linux interface
- **Splendid / GameVisual modes** (`app/Display/VisualControl.cs`): *partial*. They run `AsusSplendid.exe`. Only what an ICC profile can express (gamut, colour temperature) is ported.
- **Flicker-free / OLED DC dimming** (`app/Display/ScreenControl.cs`): the kernel exposes no interface for it.
- **Fan hysteresis** (ACPI `0x00110034`, `app/Fans.cs`): no kernel attribute exposes it.
- **CPU core enable/disable** (ACPI `0x001200D2`): mainline `asus-armoury` doesn't expose it.
- **Intel undervolt**: upstream only undervolts AMD, and the voltage MSR is locked on current Intel CPUs.
- **Raw ACPI device scan and DEVS tester** (`app/Extra.cs` debug): these are debug tools that write raw ACPI calls, so there is no safe equivalent.

*(Workstream entries are added below as the port progresses.)*
