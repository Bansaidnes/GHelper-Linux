---
title: Fans and power
description: Edit fan curves, set CPU and GPU power limits, and choose the energy preference and CPU boost for each mode.
---

The Fans and Power window holds everything that is stored per [performance mode](features/performance-modes.md): fan curves, power limits, energy preference, CPU boost and GPU settings. Open it with the **Fans + Power** button in the main window, or from the command line:

```bash
ghelper-linux --open fans
ghelper-linux --open fans --tab gpu
```

`--tab` takes `cpu`, `gpu` or `uv`.

![Fans and Power window](shots/gu605cw-fans.png)

The left side has tabs: **CPU**, **GPU** and, on AMD CPUs only, **Advanced**. The right side has the mode list on top and one chart per fan below it.

## Following mode changes

The window shows one mode at a time. If the mode changes while the window is open, it reloads the curves, limits and GPU settings for the new mode. This covers changes from the main window, the tray, a hotkey, the command line, `asusctl`, power-profiles-daemon and AC/battery switching. The window checks for external changes once a second, and it pauses the check while you hold a mouse button, rename a mode, or run a calibration.

The mode list at the top right selects a mode. The add, rename and remove buttons next to it are described in [Performance modes](features/performance-modes.md#custom-modes).

## Fan curves

Each chart shows one fan. Temperature is on the horizontal axis (20 to 110 °C) and fan speed on the vertical axis. A curve has eight points.

| Chart | Shown |
|---|---|
| CPU Fan Profile | Always. |
| GPU Fan Profile | Always. |
| Mid Fan Profile | Only when the firmware exposes a mid fan curve. |
| XG Mobile | While an XG Mobile dock is connected. Its curve goes to the dock over USB, not through the kernel. |

Each mode keeps its own XG Mobile curve. With **Apply Fan Curve** off for a mode, the dock gets its own curve back, and **Factory Defaults** does the same. Untested on hardware.

The section title reads **BIOS Fan Curves** while the mode uses the firmware curves, and **Fan Curves** when **Apply Fan Curve** is on for the mode. Some models (the GU605 and others, as in G-Helper) take power limits only together with a custom fan curve: there, ticking **Apply Power Limits** ticks **Apply Fan Curve** too, and unticking **Apply Fan Curve** unticks the power limits.

### Editing a curve

- **Drag a point** to change its temperature and speed. Points next to it follow so that the curve never goes backwards: points to the right are raised to at least the dragged point, and points to the left are lowered to at most the dragged point.
- **Hold Shift while dragging** to move all points up or down together. The dragged point also takes the new temperature. The window shows a hint ("Hold SHIFT to drag all points together") while you hover over a point.
- **Hover over a point** to see its temperature and speed.
- **Click the vertical axis labels** to switch between RPM and percent.
- Speeds cannot go below a minimum that rises above 70 °C: about 1.2 percentage points for each degree over 70.
- **Clamp to Grid** keeps each point inside its own 10 °C column. Point 1 stays between 30 and 39 °C, point 2 between 40 and 49 °C, and so on. The setting is saved and applies to all charts. Turn it off for free placement.

Releasing a point stores the curves of all fans for the current mode. The values are held in whole degrees and whole percent. If **Apply Fan Curve** is on, the curves are written to the firmware at once.

The RPM labels use the minimum and maximum fan speed known for your model. Use [Calibrate](#calibrate) to measure the real maximum.

> [!NOTE]
> The charts are mouse-only. There is no keyboard control of points.

### Apply Fan Curve

The **Apply Fan Curve** checkbox at the bottom right turns the custom curves on for the current mode. When it is off, the firmware's own curves run and the charts are drawn in gray. Changing the checkbox re-applies the mode.

Curves are written to every fan the backend has. If the firmware refuses them, the window shows "Model doesn't support custom fan curves".

On models without the `asus_custom_fan_curve` interface, the charts are read-only, and Factory Defaults, Calibrate, Clamp to Grid and Apply Fan Curve are hidden.

### Factory Defaults

**Factory Defaults** resets the current mode:

- The firmware curve for the mode's base profile is restored, and the saved curves of the mode are discarded.
- Apply Fan Curve and Apply Power Limits are turned off.
- The mode's saved power limits are cleared and each limit that was set is restored to the firmware default.
- The mode's GPU clock offsets and clock limit are set back to zero, and on AMD the CPU temperature limit and undervolt values are reset.

### Calibrate

**Calibrate** measures how fast this laptop's fans really spin at 100 %, so the RPM labels match it. It doesn't change your curves, and it works whether or not **Apply Fan Curve** is on.

1. The app switches to Turbo and sets every fan to 100 % (loud). While it measures, the mode list, the curves, Factory Defaults and Apply Fan Curve are locked, and other mode changes (game mode, plugging in the charger, mode hotkeys) wait: one of them would slow the fans down and spoil the result.
2. The window shows how long it has been measuring and the highest speed seen so far.
3. After at least 20 seconds, once the speeds have stopped rising for 15 seconds (90 seconds at most), the values are stored and your mode, with its fan curve, comes back.

The result is stored in the config (`fan_max_0`, `fan_max_1`, `fan_max_2`). A result well below the maximum known for the model means the fans never got to full speed: it is not used, and the known maximum stays. On a GU605CW, calibration measured 6300 RPM for both fans.

**Max RPM** sets each fan's 100 % speed by hand, for when Calibrate can't measure it. **Automatic** goes back to the calibrated value, or the one known for the model. A value typed in is used as it is, even below the model's known maximum, until the next calibration replaces it. Only the RPM labels change: fan curves are stored as percentages, so the fans spin exactly as before.

## Power limits

The CPU tab lists the limits the firmware exposes. A limit that the firmware does not expose has no slider.

| Slider | Firmware attribute | Notes |
|---|---|---|
| PL1 (CPU sustained) | `ppt_pl1_spl` | Called SPL on AMD. |
| PL2 (CPU long boost) | `ppt_pl2_sppt` | Called sPPT on AMD. |
| fPPT (CPU short boost) | `ppt_pl3_fppt` | Shown on Intel only when the firmware has it. |
| CPU | `ppt_apu_sppt` | Only on all-AMD models, where the first slider is named "Platform (CPU + GPU)". |

The GPU tab has three more limits: `nv_tgp`, `nv_dynamic_boost` and `nv_temp_target`. They are described in [GPU](features/gpu.md#power-settings).

The slider range comes from the firmware attribute when it reports a maximum. Otherwise it comes from a per-model table. Hover over a slider to see its range and default. The default table is 5 to 150 W for the platform limits and 5 to 100 W for the CPU limit. Some models override it:

| Models | Maximum for PL1, PL2 and fPPT |
|---|---|
| Advantage Edition | 250 W |
| Intel HX models | 175 W |
| Models flagged as light CPU | 90 W |
| ROG Ally | 50 W (default 30 W) |
| X13 | 75 W (default 50 W) |

The table lists only some of the overrides. The firmware range takes priority whenever it is available.

The sliders keep each other in order. Moving PL1 above PL2 raises PL2 and fPPT. Moving PL2 or fPPT below PL1 lowers PL1. On all-AMD models the CPU limit is kept at or below the platform limit.

### Apply Power Limits

Releasing a CPU slider saves the values for the current mode, turns **Apply Power Limits** on, and writes them. The checkbox controls whether the mode writes its limits when it is applied: at a mode switch, at start-up, after sleep and on a power source change. Turn it off to leave the firmware's limits alone.

If you have never moved a slider, the sliders show the firmware's current value.

### AMD: limits below the firmware's minimum

With `ryzenadj` installed, the CPU sliders on an AMD laptop go down to 5 W, below what the firmware accepts. Limits under its minimum are applied through `ryzenadj`. If that fails, for example because the kernel is locked down, the window says so and the firmware's minimum applies.

### AMD CPUs without ASUS limit attributes

On an AMD CPU where the firmware has no PPT attributes, the three limits are applied through `ryzenadj`. See [AMD tuning](features/amd-tuning.md). This path is untested on hardware.

### The asusd rule for power limits

asusd only accepts power limit writes while the current profile has a custom fan curve enabled and its "PPT group" setting on. G-Helper Linux handles this for you. Before the first limit write it turns on the profile's custom fan curve, keeping the points that are already set, and turns on the PPT group.

On models that need a custom curve for limits to take effect (the GU605 family included), enabling **Apply Power Limits** also writes the mode's fan curves, even when **Apply Fan Curve** is off.

Without asusd, the kernel takes the limits directly. Since Linux 7.3 it refuses them on some models (about 30, the GU605 family among them) unless a custom fan curve is on. G-Helper Linux then switches on the fan curves already in the firmware and writes the limit again.

Unchanged values are not written again. Each GPU limit write makes asusd restart `nvidia-powerd`, and too many restarts make systemd stop trying.

## Power mode and CPU boost

Both controls are at the top of the CPU tab and are stored per mode.

| Control | What it sets | Requirement |
|---|---|---|
| Power Mode | The CPU energy performance preference of the mode's base profile: Best power efficiency, Balanced power, Balanced performance or Best performance. | asusd. Without it the control is disabled. |
| CPU Boost | Intel Turbo Boost or AMD Core Performance Boost: Disabled or Enabled. | The kernel must expose `intel_pstate/no_turbo` or `cpufreq/boost`. Otherwise the control is hidden. |

Power Mode replaces the Windows power mode overlays. asusd stores one preference per firmware profile. For a custom mode, the value you choose is stored with the mode and written to asusd when the mode is applied.

## Not available on Linux

Fan hysteresis, the per-fan floor series, CPU core enable and disable, and the Intel CPU temperature limit are not available. See [Not ported](reference/not-ported.md).
