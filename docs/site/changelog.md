---
title: Changelog
description: What changed in each release of G-Helper Linux, newest first.
---

Releases are tagged on [GitHub](https://github.com/Bansaidnes/GHelper-Linux/tags). The full history is in the [commit log](https://github.com/Bansaidnes/GHelper-Linux/commits/main).

## 0.2.2 (2026-12-08)

To get this release from 0.2.1 or earlier, update once by hand with `git pull && bash install.sh`. Those versions only open the releases page. From 0.2.2 on, the app updates itself.

### Added

- In-app update. Clicking **Download Update** fetches the release with `git`, refreshes the user files, reinstalls the system files through `pkexec` only when the release changed them, and restarts the app. It works for git checkouts installed with `install.sh`; packaged installs are told to use their package manager. See [Updating](getting-started/install.md#updating).
- `install.sh --user` and `install.sh --system` run only one half of the install.

### Fixed

- The main window no longer opens squashed the first time after boot. Its height now follows the panels it shows, so a panel that appears later (the Screen panel once the desktop reports its displays) makes the window taller instead of squeezing the others.

## 0.2.1 (2026-12-08)

### Added

- Import custom performance modes from Windows G-Helper's `config.json` with `--import-windows`. See [Performance modes](features/performance-modes.md).
- A **Start nvidia-powerd** button in the GPU tab of Fans and Power. It asks for your password through polkit and starts the service when it has stopped. See [GPU](features/gpu.md).

### Changed

- The Fans and Power window now follows mode changes made anywhere while it is open (main window, tray, hotkey, command line, asusctl, AC/battery switching).
- The red nvidia-powerd warning in the GPU tab is shorter, now that the button does the work.
- `--key` accepts every key you can bind in Extra (`m1` to `m5`, `fn_f4`, `fn_f5`, `fnc`, `fnv`, `fne`, `cc`, `paddle`), so keys no driver reports can run their action from a desktop shortcut. See [Keys and Extra](features/keys-and-extra.md).

### Fixed

- `install.sh --uninstall` removes every shortcut the app added: all three KDE entries and the GNOME custom keybindings. It used to remove only the KDE `Ctrl+Shift+F12` entry.

### Documentation

- This documentation site.

## 0.2.0 (2026-12-08)

The first release for every model G-Helper supports, not only the GU605CW.

### Added

- **Model layer** with upstream's model checks, per-model power-limit tables and fan limits.
- **Backends without asusd:** kernel sysfs fallback for performance modes, asus-armoury power limits, custom fan curves and the charge limit.
- **Desktop layer** for KDE Plasma, GNOME, wlroots compositors and X11: refresh rate, colour profiles, shortcuts, idle detection, window placement.
- **Custom performance modes:** add, rename, remove, base mode; mid-fan chart, RPM axis, fan calibration, the Advanced (Ryzen) tab and the apply sequence from upstream.
- **AMD tuning:** power limits, CPU temperature limit and Curve Optimizer through ryzenadj, re-applied after resume.
- **Keyboard lighting:** Aura families, per-key Custom mode, TUF/Vivobook keyboards, software modes (Heatmap, GPU mode, Battery, Audio), power states and status LEDs.
- **AniMe Matrix and Slash:** pictures, GIFs, clock, audio bars and text; every Slash mode and pattern.
- **ROG Ally:** controller mode, bindings, deadzones, vibration, MangoHud FPS limit and Auto TDP.
- **ASUS mice** and the OMNI receiver.
- **Key bindings** for M1 to M5, the ROG key and Fn combinations, with custom commands; Fn-lock, camera, touchpad, touchscreen, Screenpad and other toggles.
- **Display:** EDID-based gamut and colour-temperature profiles, MiniLED, Overdrive, FHD/UHD, HDR, optimal brightness.
- **Shell:** tray menu and icons, hardware overlay, Updates window, battery health, toast notifications, full command-line parity.
- `--simulate` renders the interface for other laptop models offline.
- `install.sh` package hints for pacman, apt, dnf and zypper, an Arch `PKGBUILD`, and [docs/NOT-PORTED.md](reference/not-ported.md).

### Changed

- The command line rejects unknown modes instead of passing them on.
- The root helper's allowlist grew to cover Fn-lock, cameras, Screenpad and the mute LEDs.

## 0.1 (2026-12-07, not tagged)

The first version: a G-Helper remake for one laptop, the ROG Zephyrus G16 GU605CW.

- Performance modes, fan curves and power limits through asusd, with PPT tuning enabled before power-limit writes.
- GPU power controls, with the measured behaviour of nvidia-powerd explained in the window.
- Keyboard backlight timeout through a Wayland input-idle helper.
- Window placement like G-Helper through a KWin script; the M4 key opens the app.
- A layout that follows G-Helper's own window designs.
