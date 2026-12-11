---
title: Compatibility
description: Which ASUS laptops the app targets, how features are detected, and what has actually been tested.
---

## Testing status

> [!WARNING]
> G-Helper Linux was developed and tested on one machine: an ROG Zephyrus G16 (GU605CW) with an Intel CPU, an RTX 5080 Laptop GPU, a Slash bar and KDE Plasma 6.
> Every other model is untested on hardware, apart from the user reports below.

### Reports from users

| Model | What was tested |
|---|---|
| ROG Flow X16 (GV601RE) with the XG Mobile GC31 (RTX 3070) | XG Mobile on and off without a reboot, both directions ([#2](https://github.com/Bansaidnes/GHelper-Linux/pull/2), by jkocon). |
| ROG Flow X13 (GV301RA) with the XG Mobile RX 6850M XT | XG Mobile on without a reboot works (0.5.2). Off works when the dock was on since boot; off after a live switch-on is still being tested (0.5.5, [#1](https://github.com/Bansaidnes/GHelper-Linux/issues/1)). |

Tried another model? Open an [issue](https://github.com/Bansaidnes/GHelper-Linux/issues) with what worked and the output of **Copy diagnostics** (Extra).

For other models the code follows the model checks and byte layouts of upstream G-Helper. It is exercised against simulated sysfs trees. A passing simulation shows that the right controls appear and that the code paths run. It does not show that your laptop's firmware accepts the writes. Treat features on other models as likely to work but unproven.

## Model families

The app targets the same families as upstream G-Helper. Detection is done by substring checks on the model name, copied from upstream's model lists.

| Family | Notes |
|---|---|
| ROG Zephyrus (G14, G16, Duo and others) | G16 GU605CW tested on hardware. Others: untested on hardware. |
| ROG Strix and Scar | Per-zone keyboard lighting and Strix-specific key layouts. Untested on hardware. |
| ROG Flow (including Z13) | Model checks exist for Z13: detachable keyboard, rear light, backlight zones. No simulation fixture. XG Mobile tested by users on the Flow X16 and X13 (above); everything else untested on hardware. |
| TUF Gaming | Kernel `kbd_rgb_mode` keyboard lighting, Fn+number-pad keys, inverted Fn lock. Untested on hardware. |
| Vivobook, Zenbook, ExpertBook, ProArt | Hardware Fn lock, Fn+F12 as the M4 key, kernel keyboard lighting. No simulation fixture. Untested on hardware. |
| ROG Zephyrus Duo | Duo key rows and M4 button rules. Untested on hardware. |
| ROG Ally and ROG Xbox Ally | Controller features over hidraw. Untested on hardware. See [ROG Ally](features/ally.md). |

## How features are detected

A control appears only when both checks pass:

1. **The model says the feature can exist.** The app reads the DMI product name and BIOS version from `/sys/class/dmi/id`. Predicates such as "has a Slash bar", "has an AniMe Matrix", "is a TUF" or "has no dGPU" pick the layout, power-limit ranges and quirks for your model. The family checks live in `ghelper_linux/model.py`.
2. **A backend can reach the hardware.** The app probes for `asusd`, `cardwired`, kernel sysfs files and HID devices. For example the Slash panel needs a Slash device that `asusd` or hidraw can open, and the charge limit needs `asusd` or a `charge_control_end_threshold` file.

Some config keys can override the model checks, for example `no_overdrive`, `no_gpu` or `force_miniled`. See [Config file](reference/config.md).

See [Backends](hardware/backends.md) for what each feature talks to.

## Simulation fixtures

The repository contains fake sysfs trees in `tests/fixtures/sysfs/`. Each one stands in for one model. They are used by the test suite and by `--simulate`.

| Fixture | Model it represents |
|---|---|
| `gu605cw` | ROG Zephyrus G16 GU605CW. The same model as the tested machine, but a simulation. |
| `gu605cw_mice` | The same G16 with ASUS mice and a ROG Delta S headset attached. |
| `amd_ga403` | ROG Zephyrus G14 GA403UV |
| `ga402_anime` | ROG Zephyrus G14 GA402XY, with an AniMe Matrix |
| `strix_g634` | ROG Strix SCAR 16 G634JYR |
| `amd_g513qy` | ROG Strix G513QY |
| `tuf_fa507` | ASUS TUF Gaming A15 FA507NV |
| `duo_gx650` | ROG Zephyrus Duo 16 GX650RX |
| `ally_rc71l` | ROG Ally RC71L |
| `ally_xbox` | ROG Xbox Ally X RC73XA |

All of these except the real GU605CW are untested on hardware.

## Check your model

Read the product name your laptop reports:

```bash
cat /sys/class/dmi/id/product_name
```

If it contains one of the family names above, that family's rules apply.

To see how the app would look for one of the fixture models, without any hardware:

```bash
ghelper-linux --simulate amd_ga403
```

Add `--shots DIR` to save a PNG of every window and exit. Simulation runs offline with a temporary config folder. Writes fail safely, and the root helper is never called.

You can also override the model name with the `GHELPER_MODEL` environment variable. This is for testing: it changes which controls the app offers, but does not change your hardware.

## Report your results

If you try the app on another model, please open an [issue on GitHub](https://github.com/Bansaidnes/GHelper-Linux/issues). Include:

- the output of `cat /sys/class/dmi/id/product_name` and `cat /sys/class/dmi/id/bios_version`
- your distribution, kernel version and desktop
- whether `asusd` and `cardwired` are running
- what works, what does not, and any error shown in the app

For how to collect logs, see [Logs](troubleshooting/logs.md).
