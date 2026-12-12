# G-Helper Linux - Lightweight control tool for Asus laptops on Linux

A Linux port of [G-Helper](https://github.com/seerge/g-helper): the same small, fast control center for ROG Zephyrus, Flow, TUF, Strix, Scar, ProArt, Vivobook, Zenbook, ROG Ally and many more. Same windows, same layout, rebuilt on Linux backends (asusd, the kernel's own interfaces and USB HID). One AppImage, runs on any x86_64 distribution.

[![Latest release](https://img.shields.io/github/v/release/Bansaidnes/GHelper-Linux?label=release&color=4cc2ff)](https://github.com/Bansaidnes/GHelper-Linux/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/Bansaidnes/GHelper-Linux/total?color=d6249f)](https://github.com/Bansaidnes/GHelper-Linux/releases)
[![AppImage CI](https://img.shields.io/github/actions/workflow/status/Bansaidnes/GHelper-Linux/appimage.yml?label=AppImage)](https://github.com/Bansaidnes/GHelper-Linux/actions/workflows/appimage.yml)
[![License: GPL-3.0](https://img.shields.io/github/license/Bansaidnes/GHelper-Linux?color=8a1fd1)](LICENSE)
[![Docs](https://img.shields.io/badge/docs-bansaidn.es-ff5a7a)](https://bansaidn.es/ghelper-linux/docs/)

<a href="https://github.com/Bansaidnes/GHelper-Linux/releases/latest"><img width="1280" alt="G-Helper Linux - Lightweight control tool for Asus laptops on Linux" src="docs/images/hero.jpg" /></a>

## Install

Run in a terminal as your normal user (not with `sudo`). It downloads the AppImage to `~/Applications`, checks its checksum, adds the app to your menu and autostart, and asks for your password once for the root helper:

```bash
curl -fsSL https://raw.githubusercontent.com/Bansaidnes/GHelper-Linux/main/get.sh | bash
```

**Uninstall:**

```bash
curl -fsSL https://raw.githubusercontent.com/Bansaidnes/GHelper-Linux/main/get.sh | bash -s -- --uninstall
```

Needs an x86_64 distribution with glibc 2.35 or newer: Ubuntu 22.04+, Debian 12+, Fedora 36+, Arch, CachyOS and more. The app updates itself from the **Download Update** label in its footer. Other ways to install are [further down](#other-install-methods).

**⭐ Like the app? Help spread the word.**

- [Documentation](https://bansaidn.es/ghelper-linux/docs/)
- [Install and requirements](https://bansaidn.es/ghelper-linux/docs/getting-started/install)
- [Compatibility](https://bansaidn.es/ghelper-linux/docs/hardware/compatibility)
- [Troubleshooting](https://bansaidn.es/ghelper-linux/docs/troubleshooting/common-issues)
- [What is not ported, and why](docs/NOT-PORTED.md)

## Advantages

1. Seamless GPU switching: Eco, Standard, Optimized and Ultimate
2. All performance modes can be fully customized with power limits and fan curves
3. Lightweight. One AppImage with its own Python and Qt, nothing else to install
4. Simple and clean UI with easy access to all settings, the same as on Windows
5. Fn-Lock and custom hotkeys, on KDE, GNOME and other desktops
6. Works with or without asusctl: falls back to the kernel's own interfaces

<img width="2113" alt="G-Helper Linux: Extra settings, Fans and Power, and the main window" src="docs/images/windows.jpg" />

### :zap: Features

1. Performance modes: Silent - Balanced - Turbo, plus your own custom modes
2. GPU modes: Eco - Standard - Optimized - Ultimate
3. Screen refresh rate control with display overdrive, MiniLED and HDR
4. Custom fan curve editor, power limits and boost settings for every performance mode
5. AniMe Matrix and Slash lighting, including GIFs, clock, battery level and an audio visualizer
6. RGB keyboard backlight modes and colors, per-key on models that have it
7. Hotkey handling: M1-M5, ROG key, Fn+F4/F5/C/V
8. CPU and GPU temperature, fan speeds and battery status
9. Battery charge limit to preserve battery health
10. NVIDIA GPU clock offsets, power and clock limits
11. XG Mobile: on/off with the GPU modes, its own fan curve per mode and its light
12. AMD CPU undervolting (Curve Optimizer) and temperature limits
13. BIOS update list and driver versions
14. Asus mice and other peripherals
15. Visual modes, gamut and color temperature
16. Hardware overlay with temperatures, fans and power
17. ROG Ally: controller mode, bindings, deadzones, vibration and Auto TDP
18. Speaker fix for the 2024+ Zephyrus G14/G16 (volume keys move every speaker, not just the tweeters), with Flat, Tuned and Bass tunings and a 9-band equalizer. Linux-only

### Automation

- Performance mode switching on battery or when plugged in
- Optimized GPU mode: disables the dGPU on battery and enables it when plugged in
- Auto screen refresh rate: 60 Hz on battery, max Hz when plugged in
- Keyboard backlight timeout on battery or when plugged in
- Settings re-applied after sleep and at start-up

### Performance modes

> [!NOTE]
> All modes are **built into the BIOS** together with default fan curves and power limits. They are the **same modes** as in Armoury Crate and in G-Helper on Windows.

On Linux each mode is set through asusd or the kernel's `platform_profile`, together with a matching CPU energy preference. If power-profiles-daemon or tuned-ppd owns the profile, the app follows it instead of fighting it. See [Performance modes](https://bansaidn.es/ghelper-linux/docs/features/performance-modes).

### GPU modes

1. **Eco**: only the low-power integrated GPU is on; it drives the built-in display
2. **Standard** (hybrid): iGPU and dGPU are both on; the iGPU drives the built-in display
3. **Optimized**: Eco on battery, Standard when plugged in
4. **Ultimate**: the dGPU drives the built-in display (MUX models, 2022 and newer)

Eco and Standard go through [cardwire](https://github.com/OpenGamingCollective/cardwire), without a reboot. cardwire is required: the installer and the app install and start it where the distro packages it. supergfxctl is not used: its repository was archived and it is no longer supported. See [GPU](https://bansaidn.es/ghelper-linux/docs/features/gpu).

### :penguin: How it works on Linux

Backends are tried in order: **asusd** (asusctl) over D-Bus, then the **kernel's sysfs** interfaces (asus-armoury firmware attributes, `platform_profile`, the custom fan-curve hwmon, `kbd_rgb_mode`, the battery threshold), then **hidraw** ports of G-Helper's USB protocols. Writes that need root go through a small polkit-gated helper with a path allowlist. A control is shown only when the laptop has the hardware **and** a working Linux backend for it.

<details>
<summary>Every feature and its Linux backend (click to expand)</summary>

| G-Helper feature | Linux backend |
|---|---|
| Silent / Balanced / Turbo, custom modes, auto-switch on AC/battery | asusd `PlatformProfile`, else `platform_profile`; follows power-profiles-daemon / tuned-ppd when they own it |
| Fan curves (CPU, GPU, mid), calibration, per-model fan limits | asusd `FanCurves`, else `asus_custom_fan_curve` hwmon (re-applied after every mode change) |
| PL1/PL2/fPPT, APU sPPT, TGP, Dynamic Boost, Thermal Target | asus-armoury attributes (asusd or sysfs) |
| AMD power limits, CPU temp limit, Curve Optimizer | `ryzenadj` through the root helper, re-applied on resume |
| NVIDIA clock offsets and clock lock | NVML through the root helper |
| Eco / Standard / Optimized / Ultimate | cardwire (required); Ultimate: `gpu_mux_mode` |
| Refresh rate (Auto / low / high), Overdrive, MiniLED, FHD/UHD, HDR | KDE (kscreen-doctor), GNOME (Mutter DisplayConfig), wlroots (wlr-randr), X11 (xrandr); asus-armoury |
| Gamut (Native / sRGB / DCI-P3), colour temperature, Eyecare | ICC profiles generated from the panel's EDID, applied via KDE or colord; Night Light |
| Aura keyboard modes per family, per-key Custom, zones, power states | asusd Aura, else `kbd_rgb_mode` (TUF/Vivobook), else hidraw 0x5D |
| Software lighting: Heatmap, GPU mode, Battery, Audio, Ambient (X11) | lighting service; audio through PipeWire/PulseAudio `parec` |
| AniMe Matrix: pictures/GIFs, clock, audio bars, text, built-ins | asusd Anime, else hidraw 0x5E |
| Slash: all modes, battery/audio/custom patterns, sleep and low-battery options | asusd Slash, hidraw 0x5D for custom frames |
| ROG Ally: controller mode, bindings, deadzones, vibration, FPS limit, Auto TDP | hidraw 0x5A; MangoHud for the FPS limit; defers to HHD / InputPlumber |
| ASUS mice (63 models, OMNI receiver): DPI, polling, lighting, bindings, battery | hidraw ports of upstream's mouse protocol |
| ASUS headsets (Delta II, Delta S, Pelta, Clavis, Cetra RGB, Cetra SpeedNova, Strix Go 2.4): battery, lighting, equalizer, sidetone, noise reduction, ANC, power settings | hidraw port of upstream's headset protocol |
| M1–M5 / ROG key, Fn+F4/F5/C/V/NumpadEnter bindings, custom commands | `Asus WMI hotkeys` input device; KDE / GNOME global shortcuts |
| Fn-lock, camera, touchpad, touchscreen, mic mute, Screenpad, boot sound, MCU powersave, iGPU memory, XG Mobile | asus-nb-wmi / asus-armoury / hid-asus sysfs, desktop D-Bus |
| Charge limit (60/80/100 on models that need it), one-time full charge, battery health | asusd, else `charge_control_end_threshold` |
| Hardware overlay (temps, fans, power) | Qt overlay window |
| BIOS updates list, driver versions, app update check | ROG support API (as upstream), local versions, GitHub releases |

</details>

> [!IMPORTANT]
> **Hardware coverage:** developed and tested on a ROG Zephyrus G16 (GU605CW, Intel + RTX 5080, Slash, KDE Plasma 6). Users have tested the XG Mobile switch on the Flow X16 (GV601RE) and Flow X13 (GV301RA). Every other model family is checked against G-Helper's byte layouts and simulated hardware (`--simulate`), not on real hardware. Reports from other models are very welcome: please [open an issue](https://github.com/Bansaidnes/GHelper-Linux/issues).

### Other install methods

**AppImage by hand:** download `GHelper-Linux-x86_64.AppImage` from the [latest release](https://github.com/Bansaidnes/GHelper-Linux/releases/latest), then:

```bash
chmod +x GHelper-Linux-x86_64.AppImage && ./GHelper-Linux-x86_64.AppImage
```

On first start it adds itself to the app menu and autostart and asks once for your password. Remove it with `./GHelper-Linux-x86_64.AppImage --uninstall`.

**From source** (follows `main`, uses your distribution's Python packages):

```bash
git clone https://github.com/Bansaidnes/GHelper-Linux.git && cd GHelper-Linux
bash install.sh
```

Needs Python 3 with PySide6 and dbus-python (Arch, Fedora, Debian 13 and Ubuntu 26.04 package them; Ubuntu 24.04 and Debian 12 don't, so use the AppImage there). Remove with `bash install.sh --uninstall`.

**Arch, CachyOS, EndeavourOS, Manjaro (package):** not on the AUR yet (its sign-ups are paused), so build the package from the repo:

```bash
git clone https://github.com/Bansaidnes/GHelper-Linux.git && cd GHelper-Linux/packaging/aur && makepkg -si
```

After installing, it prints the remaining steps (GPU modes with cardwire, two services to enable). Update it the same way: `git pull`, then `makepkg -si` again. Remove it with `sudo pacman -R ghelper-linux`.

**Required for GPU modes:** [cardwire](https://github.com/OpenGamingCollective/cardwire) (installed for you where the distro has it). **Recommended:** `asusctl` from [asus-linux.org](https://asus-linux.org). Optional: ryzenadj (AMD), MangoHud (Ally FPS limit).

### Command line

    ghelper-linux [--tray | --show]
    ghelper-linux --mode next|prev|silent|balanced|turbo|<custom>
    ghelper-linux --gpu eco|standard|optimized|ultimate
    ghelper-linux --charge [N]
    ghelper-linux --refresh toggle|auto|low|high
    ghelper-linux --kbd up|down      --aura next|prev      --overlay on|off|toggle
    ghelper-linux --speakers flat|tuned|bass|off       # 2024+ Zephyrus G14/G16 speaker fix
    ghelper-linux --open fans|extra|slash|matrix|updates [--tab cpu|gpu|uv]
    ghelper-linux --import-windows config.json        # custom modes from Windows G-Helper (%APPDATA%\GHelper)
    ghelper-linux --simulate <fixture> [--shots DIR]   # render the UI as another model would see it

Commands go to the running tray app when there is one. Default shortcuts on KDE: Ctrl+Shift+F12 opens the
window, Ctrl+Shift+F5 / Fn+F5 cycles modes, M4 (ROG key) opens the window. Change bindings in Extra.
Full list: [CLI reference](https://bansaidn.es/ghelper-linux/docs/reference/cli).

### Development

```bash
python3 -m pytest -q
ruff check ghelper_linux tests
QT_QPA_PLATFORM=offscreen python3 -m ghelper_linux --simulate amd_ga403 --shots /tmp/shots
```

Fixture models live in `tests/fixtures/sysfs/` (GU605CW, GA403, GA402 AniMe, G634 Strix, G513QY, FA507 TUF, GX650 Duo, RC71L/RC73 Ally). See [Development](https://bansaidn.es/ghelper-linux/docs/reference/development).

## License and credits

GPL-3.0, same as G-Helper. Layout, colors, icons and protocol details come from [seerge/g-helper](https://github.com/seerge/g-helper) (GPL-3.0); if you like this app, consider [supporting the original](https://g-helper.com/support). Icons by [Icons8](https://icons8.com). Tux by Larry Ewing (lewing@isc.tamu.edu), made with The GIMP.

Not affiliated with ASUS or the G-Helper project. ROG, TUF, Zephyrus and the other product names are trademarks of ASUSTeK Computer Inc.
