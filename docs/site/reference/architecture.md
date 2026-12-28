---
title: Architecture
description: How the G-Helper Linux code is organised, and how a request flows from the window to the hardware.
---

This page is an overview for people who want to read or change the code. It stays at the level of packages and rules. The source is in the `ghelper_linux/` directory.

## Overview

```text
        user          tray menu    CLI (--mode ...)    ASUS keys / shortcuts
          |               |              |                     |
          v               v              v                     v
   +-------------------------------------------------------------------+
   |  app.py    tray app: one instance, local socket (ipc.py)          |
   |  ui/       main window + sections, secondary windows              |
   |  overlay/  hardware overlay            services/  background jobs |
   +-----------------------------+-------------------------------------+
                                 |
                                 v
   +-------------------------------------------------------------------+
   |  controller.py   modes, fans, power, GPU, battery, refresh rate   |
   |  model.py        what this laptop has (from DMI product name)     |
   |  config.py       config.json        events.py   power/lid/resume  |
   +-----------------------------+-------------------------------------+
                                 |
                                 v
   +-------------------------------------------------------------------+
   |  backend/   one module per hardware area, picks a transport       |
   |  desktop/   what the compositor can do (display, shortcuts, OSD)  |
   +-------+-----------------+-----------------+-----------------------+
           |                 |                 |
           v                 v                 v
     asusd, cardwired     sysfs and        hidraw (hid.py)
     power-profiles-      NVML, ryzenadj
     daemon (D-Bus)       via the helper
```

## Package layout

| Path | Role |
| --- | --- |
| `__main__.py` | The command line. Parses options and sends them to the running app, or runs them directly. See [Command line](reference/cli.md). |
| `ipc.py` | The client for the running app's socket. Standard library only: `__main__.py` tries it before importing anything else, so a shortcut doesn't load Qt. |
| `applog.py` | The log file and the handlers for uncaught errors. |
| `app.py` | The tray app. Creates the controller, the main window, the tray icon, the local socket for commands, the hotkey reader and the services. |
| `controller.py` | The `Controller`: performance modes, fan curves, power limits, GPU clocks and modes, charge limit, refresh rate. It is shared by every window and service. |
| `model.py` | The `Model`: reads the DMI product name and BIOS version, and exposes yes/no questions about the laptop. |
| `config.py` | Loads and saves `config.json`. See [Configuration](reference/config.md). |
| `events.py` | Polled system events: power source, resume from sleep, lid, and a periodic sensor tick. |
| `actions.py`, `hotkeys.py`, `shortcuts.py` | Key actions, key reading and desktop shortcut registration. See [Keys and Extra](features/keys-and-extra.md). |
| `cli_ops.py` | The CLI operations that the tray app and the command share. |
| `osd.py`, `autostart.py`, `tray.py`, `idle.py` | On-screen messages, the autostart entry, tray icon and menu logic, keyboard backlight idle timeout. |
| `sysfs.py` | Reads and writes sysfs. Writes that fail go through the root helper. |
| `hid.py` | The `hidraw` transport for ASUS USB and I2C HID devices. |
| `audio.py` | System audio capture through `parec`, for audio-reactive modes. |
| `simulate.py` | The fixture mode behind `--simulate`. |
| `backend/` | Hardware access, one module per area (see below). |
| `services/` | Features that keep running in the tray app. |
| `ui/`, `ui/sections/` | Qt windows. `ui/sections/` holds the panels of the main window. |
| `desktop/` | The desktop abstraction: KDE, GNOME, Niri, wlroots, X11 and a generic fallback. |
| `overlay/` | The hardware overlay and the toast. |
| `kwin/` | A KWin script for window placement on KDE. |

Outside the package:

| Path | Role |
| --- | --- |
| `helper/` | The root helper and its polkit policy. See [The root helper](reference/helper.md). |
| `idle-helper/` | A small C program for the keyboard backlight timeout on Wayland. |
| `gamma-helper/` | A small C program for color temperature on Niri. |
| `packaging/` | udev rules, systemd units, the desktop file and a PKGBUILD. |
| `install.sh` | Installs the app for your user, and the system files with `sudo`. |
| `tests/` | The test suite and the fixtures. See [Development](reference/development.md). |

## Backends and their priority

The controller picks a backend once at start:

- If asusd answers on D-Bus, it uses asusd for the platform profile, fan curves and power limits.
- Otherwise, if the kernel has `platform_profile`, it talks to the kernel through `backend/platform_sysfs.py`.

Without asusd, a running power-profiles-daemon owns the platform profile, so the controller sets the profile through the daemon. Writes that need root go through the root helper.

Other areas pick their own order:

| Area | Order |
| --- | --- |
| Performance mode | asusd, then kernel `platform_profile` (through power-profiles-daemon when it runs) |
| Fan curves | asusd, then the `asus_custom_fan_curve` hwmon |
| Power limits | `asus-armoury` attributes, or ryzenadj on AMD without them |
| GPU mode | cardwire (required); Ultimate: `gpu_mux_mode` |
| Keyboard lighting | asusd Aura, then kernel `kbd_rgb_mode`, then hidraw |
| Slash | asusd for animations and flags, hidraw for custom frames |
| AniMe Matrix | asusd `Write` when its signature matches, else hidraw |
| Display | the desktop layer (KDE, GNOME, Niri, wlroots, X11) |

See [Backends](hardware/backends.md) for the user view.

`backend/` holds modules such as `asusd.py` (the D-Bus client), `platform_sysfs.py`, `power.py` (modes and limits), `gfx.py` and `nvgpu.py` (GPU), `ryzen.py`, `display.py`, `aura*.py`, `slash.py`, `anime.py`, `ally.py`, `battery.py`, `sensors.py`, `toggles.py` and `peripherals/` (mice).

## Model predicates

`Model` holds the DMI product name, for example `ROG Zephyrus G16 GU605CW_GU605CW`. Every question is a case-insensitive substring match on that name, like upstream G-Helper. For example, `is_slash` is true for GA403, GU605 and GA605 and for the long-bar models.

Predicates look like `model.is_ally` or `model.is_charge_limit_6080`. A few predicates read a config flag so you can force a behavior; see [Configuration](reference/config.md#model-overrides). Per-model limit ranges are in `model.limits`.

Sections, services and the CLI ask the model before they show or do anything. This is why a laptop without a feature never sees its controls.

## The apply sequence for a performance mode

`Controller.set_mode()` remembers the mode and calls `apply_mode()`. The sequence follows the order of Windows G-Helper:

1. Switch the firmware mode (`set_base`). With asusd or the kernel, this writes the platform profile.
2. Apply the operating system side: energy preference and CPU boost.
3. In a worker thread:
    1. Apply NVIDIA clock offsets and the clock limit.
    2. After 100 ms, write the saved fan curves, if the mode has them on. The kernel drops the custom curve whenever the profile changes, so this must come after step 1.
    3. After one second, write the power limits, then GPU limits and AMD tuning.

Each new call cancels the steps of the previous one that have not run yet. A quick run of mode key presses applies only the last mode, after `mode_delay` ms. Models that need it first switch to another mode and back (`is_reset_required`).

## Registries

The code uses small registries so a feature can be added in one place.

| Registry | File | What it lists |
| --- | --- | --- |
| Main window sections | `ui/sections/__init__.py`, the `ORDER` list | Panels from top to bottom: performance, GPU, screen, visual, matrix, slash, ally, keyboard, peripherals, battery, footer. |
| Secondary windows | `ui/windows.py` and `ui/extra_windows.py` | Window names for `--open`: fans, extra, slash, updates, matrix, aura_keys, handheld, mouse, mouse2, overlay. |
| Services | `services/__init__.py` and `services/registry.py` | Background jobs: lighting, matrix, input, ally, peripherals, display. |

A **section** is a class that builds a panel. It has `present()`, which returns `False` to hide it, plus `refresh()` and `sensors()`. The main window builds the sections in order, skips the ones that are not present, and survives a section that raises an error.

A **service** has `start()` and `stop()`. The app starts every service once, after the main window. Services subscribe to `events()` for power, lid, resume and sensor ticks.

A **window** is registered with a name and a factory. `app.open(name)`, the `open:<name>` socket message and the simulation all look windows up in this registry.

## The helper

The root helper is a separate Python program. The app never imports it and never runs code as root itself, with one exception: **Start nvidia-powerd** runs a short shell command through `pkexec` without the helper. It calls it with `pkexec`, passing one command and its arguments. The helper checks every path against an allowlist. See [The root helper](reference/helper.md).

## Desktop layer

`desktop/` has one class per desktop. A base `Desktop` gives safe defaults (an OSD through freedesktop notifications and "unsupported" for the rest). `kde.py`, `gnome.py`, `niri.py`, `wlroots.py` and `x11.py` override what each desktop can do: refresh rate, HDR, colour profiles, visual modes, clamshell mode, shortcuts, idle detection and window placement. Detection reads `XDG_CURRENT_DESKTOP` and the session type. `GHELPER_DESKTOP` overrides it. A failure raises `DisplayError`, which the callers show to the user.

## Threads and the Qt thread

The UI and the timers of the services run on the Qt thread. Hardware errors are logged and shown, and never let an exception escape into the event loop. Work that can block runs elsewhere: the mode apply sequence, mouse detection, and the update checks each use their own thread.
