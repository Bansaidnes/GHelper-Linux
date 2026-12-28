---
title: AMD tuning
description: CPU temperature limit and Curve Optimizer undervolting on AMD Ryzen laptops, with ryzenadj.
---

This page applies to laptops with an AMD CPU only. The **Advanced** tab of the [Fans and Power](features/fans-and-power.md) window and the power limits through `ryzenadj` appear only on AMD.

> [!WARNING]
> Undervolting can make the system unstable, shut it down, or corrupt data. Start with small values, apply them, and test before you go further.

> [!NOTE]
> All AMD tuning is untested on hardware. The development machine has an Intel CPU. The code is checked against test fixtures and argument validation only.

## Requirements

- An AMD CPU.
- `ryzenadj` installed in `/usr/bin` or `/usr/local/bin`. On Arch it is the `ryzenadj` package.
- The G-Helper Linux root helper, installed by `install.sh`. `ryzenadj` runs as root through the helper.

Without `ryzenadj`, the Advanced tab shows a note that explains what to install.

The helper accepts only these `ryzenadj` flags, with integer values: `--stapm-limit`, `--fast-limit`, `--slow-limit`, `--apu-slow-limit`, `--tctl-temp`, `--set-coall`, `--set-cogfx` and `--set-coper`. The app itself uses all of them except `--set-coper`.

## The Advanced tab

Open it from the Fans and Power window, or from the command line:

```bash
ghelper-linux --open fans --tab uv
```

| Control | What it does | Default range |
|---|---|---|
| CPU Temp Limit | Sets the CPU temperature limit (`--tctl-temp`). At the top of the range the slider reads "Default" and no limit is set. | 75 to 96 °C |
| Undervolting: CPU | Curve Optimizer offset for all cores (`--set-coall`). Negative values undervolt. | -40 to 0 |
| Undervolting: iGPU | Curve Optimizer offset for the integrated GPU (`--set-cogfx`). | -30 to 0 |
| Apply | Writes the current slider values once. | |
| Auto Apply | Applies the values whenever the mode is applied. | |

Values are kept for each [performance mode](features/performance-modes.md), so each mode can have its own undervolt.

### Which rows appear

The undervolting rows depend on the CPU name:

- **CPU undervolt** is offered on Ryzen 9, Ryzen AI 9 and Ryzen AI MAX models, and on the 4600H, 4800H and 4900H.
- **iGPU undervolt** is offered on the 6900H only.

The CPU Temp Limit slider is always shown when `ryzenadj` works. A CPU that is not in the lists above has no undervolt rows, and the risk text is hidden.

You can change the ranges with the config keys `min_uv`, `max_uv`, `min_igpu_uv`, `max_igpu_uv`, `min_temp` and `max_temp`. See the [configuration reference](reference/config.md).

### Applying values

1. Move the sliders. As soon as you move one, the values are saved for the mode and **Auto Apply** is switched off and disabled.
2. Click **Apply**. The app runs `ryzenadj` once with every setting that is inside its range. The result, for example `CPU UV -20: OK`, replaces the risk text. If `ryzenadj` fails, the error is shown there instead.
3. Tick **Auto Apply** to keep the values applied for this mode.

Values that are outside the allowed range are skipped. The temperature limit is not written while it is at the default and nothing changed it before.

When you switch to a mode that has Auto Apply off, the app undoes what an earlier mode applied: the undervolt returns to 0 and the temperature limit to the default.

### When values are applied again

Auto Apply values are written again after a mode switch, at start-up, when you plug in or unplug the charger, and after resume from sleep. The app does not use a periodic timer. Windows G-Helper re-applies limits on a timer on some APUs, and that is not ported.

**Factory Defaults** in the Fans and Power window also clears the mode's temperature limit and undervolt values and resets what was applied.

## Power limits through ryzenadj

On an AMD laptop that does not expose the ASUS power limit attributes in firmware, the PL1, PL2 and fPPT sliders still appear, and their values go through `ryzenadj` (`--stapm-limit`, `--slow-limit`, `--fast-limit`). The limits are applied only when all three are inside the model's range. See [Power limits](features/fans-and-power.md#power-limits).

On an AMD laptop that does expose them, `ryzenadj` is used only for limits at or below the firmware's minimum, down to 5 W.

## Intel undervolting is not available

G-Helper Linux has no undervolting for Intel CPUs. Upstream G-Helper only undervolts AMD, and the voltage control on current Intel CPUs is locked, so there is nothing for the app to write. On Intel laptops the Advanced tab is not shown.

The temperature limit for Intel CPUs has no Linux path either. See [Not ported](reference/not-ported.md).

## Not available on Linux

- **Per-core Curve Optimizer.** Upstream sets it from the config file only, with no window. Only the all-core and iGPU offsets are ported.
- **Reading the current limits** from the CPU. The helper refuses `ryzenadj --info`.
- **Periodic re-apply** for Renoir and other mobile APUs.

See [Not ported](reference/not-ported.md).
