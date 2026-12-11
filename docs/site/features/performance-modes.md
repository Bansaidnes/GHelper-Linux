---
title: Performance modes
description: Silent, Balanced and Turbo, custom modes, what a mode switch does, and how modes follow the power source.
---

A performance mode is a bundle of settings: the firmware profile, fan curves, power limits, GPU clocks, CPU boost and energy preference. G-Helper Linux has three built-in modes and lets you add your own.

## Built-in modes

| Mode | Firmware profile | Platform profile name |
|---|---|---|
| Silent | Quiet | `quiet` (or `low-power` on some models) |
| Balanced | Balanced | `balanced` |
| Turbo | Performance | `performance` |

The three buttons at the top of the main window switch modes. A fourth button opens [Fans and Power](features/fans-and-power.md).

![Main window](shots/gu605cw-settings.png)

The title row shows `Mode: <name>`. A `+` after the name means a custom fan curve is active. A number such as `75W` means a custom power limit is active.

## Custom modes

Custom modes are created in the Fans and Power window, next to the mode list:

| Button | Action |
|---|---|
| Add (`+`) | Creates a mode on the current mode's base, copying the current mode's settings, and switches to it. |
| Rename | Makes the mode name editable. Press Enter, or click the button again, to keep the name. |
| Remove | Deletes the mode and switches to Balanced. |

Rename and Remove are shown only while a custom mode is selected. You cannot rename or remove the built-in modes.

Each custom mode has these properties:

- **A base mode.** It is the base of the mode you were in when you added it (Silent, Balanced or Turbo). The base decides which firmware profile is set. You cannot change the base afterwards.
- **A name.** New modes are called `Custom 1`, `Custom 2` and so on, using the first free slot.
- **An id.** Ids are `custom3` to `custom19`, so you can have up to 17 custom modes. You use the id on the command line.

A mode stores its own fan curves, power limits, GPU clock settings, CPU boost, energy preference, and the AMD tuning values. The settings copied into a new mode are the "Apply" flags, power limits, fan curves, GPU clock offsets and limit, CPU boost and energy preference. AMD tuning values are not copied.

> [!NOTE]
> While a custom mode is active, the firmware runs its base mode. If something else changes the firmware profile (`asusctl`, power-profiles-daemon, an AC/battery switch), G-Helper Linux reports the matching built-in mode instead.

## What a mode switch does

Switching a mode runs these steps in order:

1. **Firmware profile.** The base mode's profile is set at once.
2. **OS settings.** The mode's CPU boost and energy preference (EPP) are applied. EPP is set only when asusd is running.
3. **GPU clocks.** NVIDIA clock offsets and the core clock limit of the mode are applied. This is skipped when there is no NVIDIA GPU on the PCI bus, for example in Eco mode.
4. **Fan curves, after 100 ms.** If the mode has **Apply Fan Curve** on, its curves are written and enabled. If not, a custom curve left over from another mode is switched off.
5. **Power limits, after 1 s.** If the mode has **Apply Power Limits** on, the limits are written. GPU power settings that you saved are then applied, and on AMD the Ryzen settings follow.

The delays exist because the kernel drops the custom fan curve when the platform profile changes, and the firmware needs a moment to settle. Each new switch cancels the steps of the previous one that have not run yet.

A few models need extra handling. These rules are built in, not settings:

- On models where re-entering the same firmware mode would not reset the limits (GA403UI, GA403UU, GA403UV, FA507XV), the app first switches to another mode and back.
- On models that need a custom fan curve before limits take effect (the GU605 family included), turning on **Apply Power Limits** also enables the fan curve.

The same sequence, without the firmware profile step, runs at start-up, after resume from sleep and when you plug in or unplug the charger.

## Who owns the firmware profile

Only one program should write the platform profile. G-Helper Linux picks the writer at start-up:

| Owner | When | How the mode is set |
|---|---|---|
| asusd | asusd is running | Through asusd's D-Bus interface. power-profiles-daemon follows the change. |
| power-profiles-daemon or tuned-ppd | No asusd, and the daemon is running and owns the platform profile | Through the daemon's D-Bus API (Silent is `power-saver`, Balanced is `balanced`, Turbo is `performance`). |
| sysfs | None of the above | By writing `/sys/firmware/acpi/platform_profile` through the root helper. |

When power-profiles-daemon or tuned-ppd is involved, the mode buttons carry a tooltip that names the owner. Without asusd, the energy preference control is disabled, because per-profile EPP needs asusd. See [Backends](hardware/backends.md) for more.

> [!NOTE]
> Setting the mode through power-profiles-daemon or tuned-ppd is untested on hardware. On the GU605CW it was only probed read-only.

## Mode per power source

G-Helper Linux remembers the last mode you used on AC and the last mode you used on battery. When the power source changes, it restores the remembered mode. The app also starts in the mode last used on the current power source, instead of the one the firmware booted in.

- With asusd, the app keeps asusd's per-source profile (AC and battery) up to date. asusd switches built-in modes itself.
- Custom modes are not known to asusd, so the app applies the remembered custom mode itself.
- Without asusd, the app applies the remembered mode itself.

## Cycling modes

Cycling goes through Silent, Balanced, Turbo and then every custom mode, and wraps around.

```bash
ghelper-linux --mode next
ghelper-linux --mode prev
ghelper-linux --mode turbo
ghelper-linux --mode custom3
```

`--mode` takes `next`, `prev`, `silent`, `balanced`, `turbo` or a custom mode id. An unknown mode prints the valid ones and exits with code 2. The command runs inside the tray app when it is running, otherwise directly. See the [command line reference](reference/cli.md).

Other ways to cycle:

- **Fn+F5.** The default action of this key is Mode, if the app can read the ASUS hotkey device. The binding can be changed in Extra. On recent kernels `asus-wmi` handles Fn+F5 itself: it switches the power profile (Silent, Balanced, Turbo) and the app never sees the key. The app then follows the change, see the next point.
- **Changes made outside the app.** When the power profile changes without the app (Fn+F5 handled by the kernel, `asusctl`, asusd's AC and battery profiles, the desktop's power profile menu), the app switches to that mode too: it shows the "Turbo mode" popup and applies the mode's fan curves, power limits and clocks again. It checks twice a second, also while the main window is closed.
- **Ctrl+Shift+F5.** On KDE and GNOME the app registers this global shortcut for `--mode next`.

When you cycle with a key, the on-screen display changes at once, but the mode is applied only after the key has been left alone for the mode delay (the `mode_delay` key in `config.json`, 1000 ms by default). A quick run of presses applies only the last mode.

## Energy preference and CPU boost

Both are set per mode in the CPU tab of [Fans and Power](features/fans-and-power.md#power-mode-and-cpu-boost).

- **Power Mode** is the CPU energy performance preference (EPP). It needs asusd. It replaces the Windows power mode overlays.
- **CPU Boost** turns Intel Turbo Boost or AMD Core Performance Boost on or off. It is shown only when the kernel exposes the switch (`intel_pstate/no_turbo` or `cpufreq/boost`). Changing it needs the root helper.

## Importing modes from Windows G-Helper

If you used G-Helper on Windows, you can copy its custom modes. Copy `config.json` from `%APPDATA%\GHelper` to the Linux machine and run:

```bash
ghelper-linux --import-windows /path/to/config.json
```

The command prints the names of the modes it added. It runs inside the tray app when one is running.

What is imported, for each custom mode (Windows modes 3 to 19):

- The name and the base mode.
- The CPU, GPU and mid fan curves, when the curve is valid.
- Power limits that are greater than zero: total, slow, fast, CPU, GPU power, Dynamic Boost and GPU temperature.
- The GPU core offset, memory offset and clock limit.
- The Apply Fan Curve and Apply Power Limits flags.

What is not imported:

- The three built-in modes. They keep their current settings.
- CPU boost, power mode and AMD tuning values (undervolt, temperature limit).
- Any custom mode whose name matches a mode you already have. Existing modes are never replaced.
- Modes beyond the free slots, when all 17 custom slots are used.

Check the imported fan curves and limits in [Fans and Power](features/fans-and-power.md) before you rely on them.

## Not available on Linux

Windows power plans, the status LED mode and the per-mode shell commands are not ported. Full Speed mode on VivoBook models is not offered, because the kernel has no way to request it. See [Not ported](reference/not-ported.md).
