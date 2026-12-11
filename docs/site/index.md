---
title: What is G-Helper Linux
description: A Linux port of G-Helper, the compact control center for ASUS ROG, TUF, Zephyrus, Strix, Flow, Zenbook, Vivobook, ProArt and ROG Ally laptops.
---

G-Helper Linux is a port of [G-Helper](https://github.com/seerge/g-helper) by seerge. It gives you the same small control center on Linux: performance modes, fan curves, power limits, GPU mode, screen settings, keyboard lighting and more, in one window and a tray icon.

The layout, colours and icons follow the Windows original. The controls talk to Linux interfaces instead of Windows ones: the `asusd` daemon, kernel sysfs files and USB HID devices. See [Backends](hardware/backends.md) for how that works.

![G-Helper Linux main window](shots/gu605cw-settings.png)

> [!NOTE]
> A control shows up only when your laptop has the hardware and a working Linux backend for it. A section that has nothing to control hides itself. See [First launch](getting-started/first-launch.md).

> [!WARNING]
> Only the ROG Zephyrus G16 (GU605CW) has been fully tested on real hardware. Users have tested the XG Mobile switch on the Flow X16 and X13. Every other model family is checked against simulated sysfs trees and is untested on hardware. See [Compatibility](hardware/compatibility.md).

## Features

| Feature | What it does |
|---|---|
| [Performance modes](features/performance-modes.md) | Silent, Balanced, Turbo and custom modes, with automatic switching on AC and battery. |
| [Fans and power](features/fans-and-power.md) | Fan curves, fan calibration and power limits (PL1, PL2, fPPT, TGP, Dynamic Boost, Thermal Target). |
| [GPU](features/gpu.md) | Eco, Standard, Optimized and Ultimate GPU modes through cardwire, apps allowed on the NVIDIA GPU, XG Mobile on and off without a reboot, NVIDIA clock offsets. |
| [AMD tuning](features/amd-tuning.md) | AMD power limits, CPU temperature limit and Curve Optimizer through `ryzenadj`. |
| [Screen](features/screen.md) | Refresh rate, Overdrive, MiniLED, HDR, colour gamut and colour temperature. |
| [Speakers](features/speakers.md) | The woofer fix for the 2024 and later Zephyrus G14 and G16, tunings, an equaliser and loudness. |
| [Keyboard lighting](features/keyboard-lighting.md) | Aura modes, per-key colours, zones and software lighting. |
| [AniMe Matrix and Slash](features/anime-and-slash.md) | Lighting for the AniMe Matrix and Slash bar. |
| [Battery](features/battery.md) | Charge limit, one-time full charge and battery health. |
| [Keys and Extra](features/keys-and-extra.md) | M1 to M5 and Fn key bindings, hardware toggles, a game mode, conflict warnings and a diagnostics report. |
| [ROG Ally](features/ally.md) | Controller mode, bindings, deadzones, vibration and FPS limit. |
| [Peripherals](features/peripherals.md) | ASUS mice (DPI, polling rate, lighting, bindings, battery) and the ROG Delta S headset (lighting, noise cancellation). |
| [Overlay and tray](features/overlay-and-tray.md) | A hardware overlay and the tray icon with its menu. |

## Where to go next

- [Install](getting-started/install.md) the app and its dependencies.
- Read [First launch](getting-started/first-launch.md) to see what to expect on the first start.
- Check [Compatibility](hardware/compatibility.md) for your model.
- Read about [Linux distributions and desktops](hardware/linux.md).
- Look at the [window gallery](gallery.md).
- Something not working? See [Common issues](troubleshooting/common-issues.md).
- Use the [command line](reference/cli.md) to bind keys on your desktop.

## Project links

- Source code: [github.com/Bansaidnes/GHelper-Linux](https://github.com/Bansaidnes/GHelper-Linux)
- Bug reports and model reports: [GitHub issues](https://github.com/Bansaidnes/GHelper-Linux/issues)
- Upstream project: [seerge/g-helper](https://github.com/seerge/g-helper). Layout, colours, icons and protocol details come from it.
- License: GPL-3.0, the same as G-Helper.
- G-Helper Linux is not affiliated with ASUS or with the G-Helper project.
