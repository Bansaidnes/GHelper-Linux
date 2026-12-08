# G-Helper Linux

A Linux port of [G-Helper](https://github.com/seerge/g-helper) by seerge: the same compact control
center for ASUS ROG, TUF, Zenbook, Vivobook, ProArt and ROG Ally devices, with the same windows
(main, Fans + Power, Extra, Slash, Updates, tray) driven by Linux backends.

> **Status:** being generalised from a remake for one laptop (ROG Zephyrus G16 GU605CW, KDE Plasma 6)
> into a port for every model G-Helper supports. Anything that can't be ported is listed, with the
> reason, in [docs/NOT-PORTED.md](docs/NOT-PORTED.md).

| G-Helper feature | Linux backend |
|---|---|
| Silent / Balanced / Turbo, auto-switch on AC/battery | asusd `PlatformProfile` (D-Bus) |
| Fan curves (8 points, CPU + GPU) | asusd `FanCurves` |
| SPL / SPPT, Dynamic Boost, Thermal Target, GPU Power (TGP) | asusd `asus_armoury` attributes |
| GPU clock offsets | NVML via a small polkit-gated root helper |
| Eco / Standard / Optimized / Ultimate | supergfxd |
| 60 Hz / 240 Hz / Auto, Overdrive | kscreen-doctor, asus-armoury `panel_overdrive` |
| Aura keyboard, brightness, Slash bar | asusd Aura / Slash |
| Charge limit, one-shot 100 % | asusd |
| M4 / Fn+F5 / Fn+F4 bindings | reads the `Asus WMI hotkeys` input device (udev `uaccess` rule) |
| Keyboard backlight timeout | `idle-helper/ghelper-idle`: KWin input-idle notification (ext-idle-notify v2) |
| BIOS / driver updates | ROG support API (same as G-Helper), pacman |

Controls are shown only when the laptop has the hardware and a working Linux backend for them.
Power limits need a custom fan curve on many models: asusd only accepts them with "PPT group"
tuning on, which the app switches on (with the current curve points) on the first power-limit change.
GPU power is set through the ASUS TGP + Dynamic Boost attributes; NVIDIA's driver refuses
`nvmlDeviceSetPowerManagementLimit` on laptop GPUs.

## Install

    bash install.sh          # asks for sudo once (helper, polkit policy, udev rule, resume service)
    bash install.sh --uninstall

Needs `pyside6`, `python-dbus`, `asusctl` (asusd), `supergfxctl`, plus `gcc` and `wayland` to build the small idle helper.

## CLI

    ghelper-linux [--tray | --show]
    ghelper-linux --mode next|prev|silent|balanced|turbo
    ghelper-linux --gpu eco|standard|optimized|ultimate
    ghelper-linux --refresh toggle|auto|low|high
    ghelper-linux --kbd up|down
    ghelper-linux --action mode|aura|screen|gpu     # sent to the running app

Shortcuts: Ctrl+Shift+F12 opens the window, Ctrl+Shift+F5 / Fn+F5 cycles performance modes,
M4 (ROG key) opens the window. Change bindings in Extra.

## Tests

    python3 -m pytest -q        # or: python3 -m unittest -v

## License and credits

GPL-3.0, same as G-Helper. Layout, colours and icons come from
[seerge/g-helper](https://github.com/seerge/g-helper) (GPL-3.0). Icons by [Icons8](https://icons8.com).
Not affiliated with ASUS or the G-Helper project.
