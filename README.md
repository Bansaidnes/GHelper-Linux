# G-Helper Linux

A Linux port of [G-Helper](https://github.com/seerge/g-helper) by seerge: the same compact control
center for ASUS ROG, TUF, Zephyrus, Strix, Flow, Zenbook, Vivobook, ProArt and ROG Ally devices, with the
same windows (main, Fans + Power, Extra, Slash, AniMe Matrix, Handheld, Mouse, Updates, overlay, tray)
driven by Linux backends.

**Documentation:** [bansaidn.es/ghelper-linux/docs](https://bansaidn.es/ghelper-linux/docs/)

Controls appear only when the laptop has the hardware **and** a working Linux backend for it; model
quirks follow upstream's `AppConfig` model checks. Everything that is not ported, and why, is in
[docs/NOT-PORTED.md](docs/NOT-PORTED.md).

> **Hardware coverage:** developed and tested on a ROG Zephyrus G16 (GU605CW, Intel + RTX 5080, Slash,
> KDE Plasma 6). Every other model family is checked against upstream's byte layouts and simulated
> sysfs trees (`--simulate`), not on real hardware. Reports from other models are very welcome.

## Features and backends

Backends are tried in order: **asusd** (asusctl) over D-Bus, then the **kernel's sysfs** interfaces
(asus-armoury firmware attributes, `platform_profile`, the custom fan-curve hwmon, `kbd_rgb_mode`, the
battery threshold), then **hidraw** ports of upstream's USB protocols. Writes that need root go through a
small polkit-gated helper with a path allowlist.

| G-Helper feature | Linux backend |
|---|---|
| Silent / Balanced / Turbo, custom modes, auto-switch on AC/battery | asusd `PlatformProfile`, else `platform_profile`; follows power-profiles-daemon / tuned-ppd when they own it |
| Fan curves (CPU, GPU, mid), calibration, per-model fan limits | asusd `FanCurves`, else `asus_custom_fan_curve` hwmon (re-applied after every mode change) |
| PL1/PL2/fPPT, APU sPPT, TGP, Dynamic Boost, Thermal Target | asus-armoury attributes (asusd or sysfs) |
| AMD power limits, CPU temp limit, Curve Optimizer | `ryzenadj` through the root helper, re-applied on resume |
| NVIDIA clock offsets and clock lock | NVML through the root helper |
| Eco / Standard / Optimized / Ultimate | supergfxd, else asus-armoury `dgpu_disable` / `gpu_mux_mode` + PCI remove/rescan |
| Refresh rate (Auto / low / high), Overdrive, MiniLED, FHD/UHD, HDR | KDE (kscreen-doctor), GNOME (Mutter DisplayConfig), wlroots (wlr-randr), X11 (xrandr); asus-armoury |
| Gamut (Native / sRGB / DCI-P3), colour temperature, Eyecare | ICC profiles generated from the panel's EDID, applied via KDE or colord; Night Light |
| Aura keyboard modes per family, per-key Custom, zones, power states | asusd Aura, else `kbd_rgb_mode` (TUF/Vivobook), else hidraw 0x5D |
| Software lighting: Heatmap, GPU mode, Battery, Audio, Ambient (X11) | lighting service; audio through PipeWire/PulseAudio `parec` |
| AniMe Matrix: pictures/GIFs, clock, audio bars, text, built-ins | asusd Anime, else hidraw 0x5E |
| Slash: all modes, battery/audio/custom patterns, sleep and low-battery options | asusd Slash, hidraw 0x5D for custom frames |
| ROG Ally: controller mode, bindings, deadzones, vibration, FPS limit, Auto TDP | hidraw 0x5A; MangoHud for the FPS limit; defers to HHD / InputPlumber |
| ASUS mice (63 models, OMNI receiver): DPI, polling, lighting, bindings, battery | hidraw ports of upstream's mouse protocol |
| M1–M5 / ROG key, Fn+F4/F5/C/V/NumpadEnter bindings, custom commands | `Asus WMI hotkeys` input device; KDE / GNOME global shortcuts |
| Fn-lock, camera, touchpad, touchscreen, mic mute, Screenpad, boot sound, MCU powersave, iGPU memory, XG Mobile | asus-nb-wmi / asus-armoury / hid-asus sysfs, desktop D-Bus |
| Charge limit (60/80/100 on models that need it), one-time full charge, battery health | asusd, else `charge_control_end_threshold` |
| Hardware overlay (temps, fans, power) | Qt overlay window |
| BIOS updates list, driver versions, app update check | ROG support API (as upstream), local versions, GitHub releases |

## Install

**Quick install** (as your normal user; it asks for sudo once):

    curl -fsSL https://raw.githubusercontent.com/Bansaidnes/GHelper-Linux/main/get.sh | bash

**AppImage by hand:** download `GHelper-Linux-x86_64.AppImage` from the
[latest release](https://github.com/Bansaidnes/GHelper-Linux/releases/latest), make it executable and run it.
It brings its own Python and Qt, so it needs nothing installed, and runs on any x86_64 distribution with glibc
2.35+ (Ubuntu 22.04+, Debian 12+, Fedora 36+, Arch...). On the first start it adds itself to the app menu and
autostart, and asks once for your password to install the root helper and udev rules. It updates itself from
the footer's **Download Update** label. See [Install](https://bansaidn.es/ghelper-linux/docs/getting-started/install).

    chmod +x GHelper-Linux-x86_64.AppImage && ./GHelper-Linux-x86_64.AppImage
    ./GHelper-Linux-x86_64.AppImage --uninstall

**From source:**

    bash install.sh              # asks for sudo once: helper, polkit policy, udev rules, units
    bash install.sh --uninstall

Needs Python 3 with PySide6 and dbus-python (Debian 13 and Ubuntu 26.04 package them; Ubuntu 24.04 does not, so
use the AppImage there). Recommended: `asusctl` (asusd) and `supergfxctl` from
[asus-linux.org](https://asus-linux.org). Optional: numpy, python-evdev, ryzenadj (AMD), MangoHud (Ally FPS
limit), gcc + wayland headers for the keyboard-backlight idle helper. `install.sh` prints the package
names for pacman, apt, dnf and zypper. An Arch `PKGBUILD` is in [packaging/aur](packaging/aur).

## CLI

    ghelper-linux [--tray | --show]
    ghelper-linux --mode next|prev|silent|balanced|turbo|<custom>
    ghelper-linux --gpu eco|standard|optimized|ultimate
    ghelper-linux --charge [N]
    ghelper-linux --refresh toggle|auto|low|high
    ghelper-linux --kbd up|down      --aura next|prev      --overlay on|off|toggle
    ghelper-linux --open fans|extra|slash|matrix|updates [--tab cpu|gpu|uv]
    ghelper-linux --import-windows config.json        # custom modes from Windows G-Helper (%APPDATA%\GHelper)
    ghelper-linux --simulate <fixture> [--shots DIR]   # render the UI as another model would see it

Commands go to the running tray app when there is one. Default shortcuts on KDE: Ctrl+Shift+F12 opens the
window, Ctrl+Shift+F5 / Fn+F5 cycles modes, M4 (ROG key) opens the window. Change bindings in Extra.

## Development

    python3 -m pytest -q
    ruff check ghelper_linux tests
    QT_QPA_PLATFORM=offscreen python3 -m ghelper_linux --simulate amd_ga403 --shots /tmp/shots

Fixture models live in `tests/fixtures/sysfs/` (GU605CW, GA403, GA402 AniMe, G634 Strix, G513QY, FA507
TUF, GX650 Duo, RC71L/RC73 Ally).

## License and credits

GPL-3.0, same as G-Helper. Layout, colours, icons and protocol details come from
[seerge/g-helper](https://github.com/seerge/g-helper) (GPL-3.0). Icons by [Icons8](https://icons8.com).
Not affiliated with ASUS or the G-Helper project.
