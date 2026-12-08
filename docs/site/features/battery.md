---
title: Battery
description: Set a charge limit, charge to 100% once, and read battery health.
---

Keeping a laptop battery below full charge slows its wear. G-Helper Linux sets the charge limit that the ASUS firmware enforces. It also reads the battery's capacity and cycle count from the kernel.

## Charge limit

The **Battery Charge Limit** panel on the main window has a slider and a **100%** button. Move the slider and release it. The new limit is written at once and saved in the config as `charge_limit`.

| Models | Slider stops |
| --- | --- |
| Most models | 40% to 100%, in steps of 5 |
| Models that accept only 60, 80 or 100 | 60, 65, 70, 75, 80, 100 |

On the limited models, a value above 85 becomes 100, a value from 80 to 85 becomes 80, and anything lower is raised to at least 60. This matches the model families GA403, GU605, GA605, GU405, GU606, H760, GA503R, and most TUF models (a few TUF models are excluded). The check is done on the model name, so see [compatibility](hardware/compatibility.md) if your model is not on the list.

The panel also shows the charge or discharge rate in watts. Click that label to switch the charge text between percent and watt-hours.

> [!NOTE]
> The limit is a firmware setting. Once it is set, the firmware stops charging at that level even when the app is closed.

## One-time full charge

The **100%** button charges to full once. While it is on, the limit is 100%. It switches off, and the saved limit comes back, when the battery reaches 100% or when you press the button again.

With asusd, the button calls its one-shot full charge. Without asusd, the app sets the limit to 100 and restores the saved limit itself later. This restore only works while the app is running.

## Where the limit is written

| Backend | What is written |
| --- | --- |
| asusd running | The `ChargeControlEndThreshold` property of asusd. |
| No asusd | `/sys/class/power_supply/BAT*/charge_control_end_threshold`, through the [root helper](reference/helper.md). |

If the battery has no such control, the slider and the button are disabled. See [Backends](hardware/backends.md) for how the app chooses between asusd and sysfs.

## Re-apply at boot

The app applies the saved limit when it starts, and again whenever the power source changes. That covers most setups.

Some models forget the threshold after a reboot when asusd is not in use. For this case the installer adds a systemd user unit, `ghelper-linux-charge.service`, and enables it. At login it runs one command:

```bash
ghelper-linux --charge
```

`--charge` with no number re-applies the saved limit. It asks the running tray app to do it, or if the app is not running, applies it directly through the helper. With a number, it sets and saves a new limit:

```bash
ghelper-linux --charge 80
```

The accepted range for the command is 40 to 100. On models limited to 60, 80 and 100, the value is rounded as described above. To check or change the unit:

```bash
systemctl --user status ghelper-linux-charge.service
systemctl --user disable ghelper-linux-charge.service
```

See [Command line](reference/cli.md) for all options.

## Battery health and report

Hover over the charge label on the main window to see **Battery Health**. It is the full-charge capacity divided by the design capacity, capped at 100%. The kernel provides both values, either as energy (Wh) or as charge (Ah, converted with the design voltage).

Click the charge label to open the **Battery report**. It lists whatever the kernel provides of these:

- Battery name, chemistry and status
- Charge and charge limit
- Design and full-charge capacity in Wh
- Battery health and wear
- Cycle count and voltage

If the kernel gives no design capacity, health is not shown.

## Not available on Linux

Windows G-Helper opens the `powercfg` HTML battery report. Linux has no equivalent, so the app shows the dialog above instead. See [Not ported](reference/not-ported.md).

## Untested on hardware

The charge-limit user unit at boot, and battery health values on real packs, are listed as untested in the not-ported notes. See [Not ported](reference/not-ported.md).
