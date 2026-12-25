---
title: Logs and bug reports
description: How to see what G-Helper Linux is doing, and what to collect when you report a problem.
---

## Where the log goes

The tray app writes `~/.local/state/ghelper-linux/app.log`: informational messages, warnings and errors, with the full details of errors it didn't expect. At 512 KB it is renamed to `app.log.1` and a new one starts. **Extra → Copy diagnostics** includes the last 80 lines.

It also prints messages to standard error. Each line starts with the logger name, for example `ghelper: Matrix Off`:

| Run mode | What you see |
| --- | --- |
| Default | Warnings and errors only. |
| `-v` or `--verbose` | Also informational messages: which backend was chosen, hotkey status, what each device did. |

To watch the messages live, start the app from a terminal:

```bash
ghelper-linux -v
```

If a tray instance is already running, `ghelper-linux` only asks it to show its window, and the new process exits. Quit the tray app first (tray menu, then **Quit**), or you will not see the messages of the running one.

When you start the app from the menu or from autostart, the messages go wherever your desktop session sends the standard error of started programs. The app itself does not choose.

Some failures also show as a tray notification and as an error dialog in the window you used.

> [!NOTE]
> `-v` only affects the process you start. A command such as `ghelper-linux --mode turbo -v` that is handed to a running tray app does not change the tray app's log level.

## Logs of the services the app talks to

The app depends on system services that log on their own. These are often the real source of an error:

```bash
journalctl -b -u asusd
journalctl -b -u cardwired
journalctl -b -u nvidia-powerd
journalctl -b -u power-profiles-daemon
journalctl -b -u ghelper-linux-gpu.service
journalctl --user -b -u ghelper-linux-charge.service
```

For polkit and the root helper, look at the journal around the time of the failure:

```bash
journalctl -b | grep -i -E "polkit|pkexec|ghelper"
```

Kernel messages show driver problems with the ASUS WMI and `asus-armoury` attributes:

```bash
sudo dmesg | grep -i -E "asus|armoury|nvidia"
```

## Test without changing anything

`--simulate` shows the app for another laptop model, with no hardware access and no writes. It reads a fake sysfs tree from `tests/fixtures/sysfs/`. Use it to check how a section looks on a model you do not own, or to reproduce a layout problem. It needs a git checkout: the AppImage doesn't contain the fake laptops.

```bash
ghelper-linux --simulate amd_ga403
ghelper-linux --simulate ally_rc71l --shots /tmp/shots
```

The simulation uses a throwaway config directory, so your real settings are not touched. See [Development](reference/development.md) for the fixture list.

## What to collect for a bug report

Include this information. It lets someone find the code path that applies to your laptop.

**The laptop**

```bash
cat /sys/class/dmi/id/product_name
cat /sys/class/dmi/id/bios_version
```

The product name decides which sections and options your model gets.

**The software**

```bash
uname -r
asusctl --version
cardwire --version
echo "$XDG_CURRENT_DESKTOP / $XDG_SESSION_TYPE"
```

The app version is at the bottom of the main window. The **Updates** window also lists the kernel, `asusctl`, `cardwire`, `linux-firmware`, the GPU driver and the app version in its Drivers and Software table.

**The backend**

```bash
systemctl is-active asusd cardwired power-profiles-daemon
ls /sys/class/firmware-attributes/asus-armoury/attributes 2>/dev/null
ls /sys/devices/platform/asus-nb-wmi 2>/dev/null
```

These show whether asusd and cardwired run, and which kernel attributes exist. See [Backends](hardware/backends.md).

**The log of a failing run**

Quit the tray app, then:

```bash
ghelper-linux -v 2>&1 | tee ghelper.log
```

Repeat the action that fails, then close the app and attach `ghelper.log`.

**Devices (for Slash, AniMe Matrix, Ally and mice)**

```bash
ls -l /dev/hidraw*
lsusb | grep 0b05
```

**Your config**

The config file can show how a mode was set up. Remove anything private before you share it. Its location and layout are in [Configuration](reference/config.md).

## Open an issue

Report problems at [github.com/Bansaidnes/GHelper-Linux/issues](https://github.com/Bansaidnes/GHelper-Linux/issues).

A good report has:

1. What you did, what you expected and what happened.
2. The information above.
3. Whether it still happens after you delete or move the config file. See [Configuration](reference/config.md#reset-and-backup).

Also check [Common issues](troubleshooting/common-issues.md) and [Not ported](reference/not-ported.md), because a missing feature may be a known limit.
