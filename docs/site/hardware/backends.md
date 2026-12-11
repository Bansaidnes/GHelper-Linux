---
title: Backends
description: How G-Helper Linux talks to your hardware, which daemons it uses or defers to, and which kernel modules matter.
---

## Backend order

Features are tried against these backends in order. The first one that works is used.

1. **asusd** (from `asusctl`) over the system D-Bus. This is the preferred path. asusd does the privileged writes, so no password is needed.
2. **Kernel sysfs.** The app reads and writes the interfaces that the ASUS kernel drivers export: the asus-armoury firmware attributes, `platform_profile`, the custom fan curve hwmon, `kbd_rgb_mode` and the battery charge threshold. Writes your user cannot make go through the [root helper](reference/helper.md).
3. **hidraw.** Ports of upstream's USB protocols, talking to ASUS HID devices directly. The udev rule from `install.sh` gives your user access.

When asusd is running, the app uses it for modes, fan curves, power limits and the battery. Without asusd, it falls back to sysfs.

## Daemons

| Daemon | How the app uses it |
|---|---|
| `asusd` | Preferred backend for modes, fan curves, power limits, Aura, Slash, AniMe Matrix and the charge limit. |
| `cardwired` ([cardwire](https://github.com/OpenGamingCollective/cardwire)) | Required for Eco, Standard and Optimized, all without a reboot. The app keeps `cardwired` enabled and running, and offers to install it when it is missing. supergfxd is not used. |
| `power-profiles-daemon` or `tuned-ppd` | When one of them runs and asusd does not, the app sets the profile through the daemon so its state and your desktop's power slider stay in agreement. With asusd running, asusd writes the kernel attribute and the daemon follows. |
| HHD (Handheld Daemon) or InputPlumber | On the ROG Ally, the controller belongs to these. If either one runs, the app leaves the controller alone. |
| `nvidia-powerd` | Sets the live Dynamic Boost limit on NVIDIA laptops. The GPU tab of the Fans + Power window shows its state and a **Start nvidia-powerd** button. See [GPU](features/gpu.md). |

## Kernel modules

| Module | Provides |
|---|---|
| `asus-nb-wmi` | Platform attributes, the `Asus WMI hotkeys` input device, Fn lock, camera and touchpad switches, and the older GPU switches. |
| `asus-armoury` | Firmware attributes: power limits (`ppt_*`, `nv_*`), `dgpu_disable`, `gpu_mux_mode`, panel overdrive, `mcu_powersave`, `egpu_enable`, `apu_mem`. |
| `hid-asus` | ASUS keyboards: the ROG or M4 key as an input event, the `fn_lock` attribute and the keyboard backlight LED. |

A feature that depends on one of these is not shown if your kernel does not provide it. Newer kernels have more of these interfaces.

## Feature to backend

| Feature | Backend |
|---|---|
| Silent, Balanced, Turbo and custom modes, auto-switch on AC and battery | asusd `PlatformProfile`, else sysfs `platform_profile`. Follows `power-profiles-daemon` or `tuned-ppd` when they own the profile. |
| Fan curves | asusd `FanCurves`, else the `asus_custom_fan_curve` hwmon. Re-applied after every mode change. |
| CPU, platform and GPU power limits, Dynamic Boost, Thermal Target | asus-armoury attributes, through asusd or sysfs. |
| AMD power limits, CPU temperature limit, Curve Optimizer | `ryzenadj` through the root helper. Re-applied on resume. |
| NVIDIA clock offsets and clock lock | NVML through the root helper. |
| GPU mode (Eco, Standard, Optimized, Ultimate) | cardwire. Ultimate is always the `gpu_mux_mode` attribute. |
| Refresh rate, HDR | Your desktop. See [Linux distributions and desktops](hardware/linux.md). |
| Overdrive, MiniLED, FHD and UHD panel mode | asus-armoury attributes. |
| Gamut, colour temperature, Eyecare | ICC profiles generated from the panel's EDID, loaded through KDE or colord, and Night Light. |
| Keyboard lighting | asusd Aura, else kernel `kbd_rgb_mode` (TUF, Vivobook and similar), else hidraw (report `0x5D`). Hidraw is used only when asusd is not running. |
| Software lighting modes | The app's lighting service. Audio uses `parec` (PipeWire or PulseAudio). |
| AniMe Matrix | asusd Anime, else hidraw report `0x5E`. |
| Slash | asusd Slash. Custom frames use hidraw `0x5D`. |
| ROG Ally controller | hidraw report `0x5A`. MangoHud for the FPS limit. Defers to HHD or InputPlumber. |
| ASUS mice | hidraw, ports of upstream's mouse protocol. |
| ASUS headsets (ROG Delta S) | hidraw, port of upstream's headset protocol. |
| M1 to M5, ROG key, Fn keys | The `Asus WMI hotkeys` input device and the keyboard's own input device. KDE and GNOME global shortcuts for the default bindings. |
| Fn lock, camera, touchpad, touchscreen, mic mute, Screenpad, boot sound, MCU powersave, iGPU memory, XG Mobile | `asus-nb-wmi`, `asus-armoury` and `hid-asus` sysfs files, plus desktop D-Bus calls. |
| Charge limit, one-time full charge | asusd, else `charge_control_end_threshold`. |
| Battery health | Kernel `power_supply` attributes. |
| Hardware overlay | A Qt window in the app. |
| BIOS updates list, driver versions, app update check | ROG support API, local versions, GitHub releases. |
