---
title: First launch
description: What you see when G-Helper Linux starts, when it asks for a password, and how to start it at login.
---

## Start the app

Start G-Helper Linux from the app menu, or run it from a terminal:

```bash
ghelper-linux
```

Starting it with no options opens the main window and puts an icon in the tray. If it is already running, the new start only tells the running copy to show its window.

If your desktop has no system tray, the main window opens even when you start with `--tray`, so you can still reach the app.

Closing the window does not quit the app. It keeps running in the tray. To quit, use **Quit** in the tray menu. See [Overlay and tray](features/overlay-and-tray.md).

## The main window

![Main window](shots/gu605cw-settings.png)

The main window stacks panels in the same order as Windows G-Helper: performance mode, GPU, screen, visual modes, AniMe Matrix, Slash, ROG Ally, keyboard, peripherals, battery and the footer.

Each panel hides itself when your laptop does not have the hardware or when no Linux backend can control it. That is normal and not an error. For example:

| Panel | Hidden when |
|---|---|
| GPU | The model has no dedicated GPU, according to the model list. |
| Screen | The desktop gives no panel information and there is no Overdrive, MiniLED or HDR control either. |
| Visual | The desktop cannot load a colour profile or set Night Light, there is no built-in panel, or the `hide_visual` config key is set. |
| AniMe Matrix | No AniMe Matrix device was found. |
| Slash | No Slash device was found. |
| ROG Ally | The laptop is not an Ally. |
| Peripherals | No supported ASUS mouse is connected. The panel appears when one shows up. |

Individual buttons inside a panel also hide, for example the Fn-lock button or the keyboard lighting controls. See [Compatibility](hardware/compatibility.md) for how the model is detected and [Backends](hardware/backends.md) for what each feature needs.

The window title shows your model, taken from the BIOS version string.

## When you are asked for a password

Most settings need no password.

- Settings that `asusd` handles go through the daemon, which does the privileged write.
- Settings that need root otherwise go through a small helper, started with `pkexec`. The polkit policy allows it without a password in an active local session. Remote and inactive sessions must authenticate as an administrator.
- The **Start nvidia-powerd** button on the GPU tab of the Fans + Power window asks for your password. It runs `systemctl enable --now nvidia-powerd.service` through `pkexec`, and the button shows "Waiting for password..." until you answer. This is the only place the app starts a system service on your request.

`install.sh` asks for `sudo` once while installing. See [Install](getting-started/install.md).

If a setting fails with "Root helper not installed", run `install.sh`. See [Root helper](reference/helper.md).

## Run on Startup

The **Run on Startup** checkbox is in the battery panel at the bottom of the main window. Checking it writes `~/.config/autostart/ghelper-linux.desktop`, which starts the app in the tray at login. Unchecking it deletes that file. `install.sh` already creates the file, so the box starts checked after an install.

The same checkbox also enables or disables the `ghelper-linux-charge.service` user unit, when it is installed. That unit re-applies your saved charge limit at login. See [Battery](features/battery.md).

## Import custom modes from Windows G-Helper

If you used G-Helper on Windows, you can bring over your custom performance modes. Copy `config.json` from `%APPDATA%\GHelper` on Windows to your Linux machine, then run:

```bash
ghelper-linux --import-windows /path/to/config.json
```

The command prints the names of the modes it added. It also works while the app is running.

What the import does:

- It imports custom modes only (the ones from slot 3 up). Silent, Balanced and Turbo keep the settings you already have here.
- Per mode, it reads the base mode, the name, the CPU, GPU and mid fan curves, the power limits, the GPU core, memory and clock limit, and the auto-apply flags.
- It skips a custom mode when one with the same name already exists.

See [Performance modes](features/performance-modes.md).

## Default shortcuts

`install.sh` registers these global shortcuts on KDE:

| Shortcut | Action | Command |
|---|---|---|
| Ctrl+Shift+F12 | Open the main window | `ghelper-linux --show` |
| Ctrl+Shift+F5 | Switch to the next performance mode | `ghelper-linux --mode next` |
| M4 (ROG key) | Open the main window | `ghelper-linux --key m4` |

The Fn+F5 key also cycles performance modes, through the `Asus WMI hotkeys` input device. This needs the udev rule from `install.sh`.

On GNOME, `install.sh` registers the same three shortcuts as custom keybindings with `gsettings`. On other desktops, `install.sh` can only try the XDG GlobalShortcuts portal, which does not outlive the script, so plan to set the keys up yourself. Bind keys in your desktop or compositor settings to the commands in the table. See [Linux distributions and desktops](hardware/linux.md) and the [command line reference](reference/cli.md).

You can change what M4, Fn+F4 and the other keys do in the Extra window. See [Keys and Extra](features/keys-and-extra.md).
