---
title: Keys and Extra settings
description: Bind the ASUS keys to actions and change the hardware switches in the Extra window.
---

The **Extra** window has three parts: **Bindings** for the ASUS hotkeys, **Backlight** for the keyboard, and **Other** for a set of hardware switches. Open it from the main window, or from the command line:

```bash
ghelper-linux --open extra
```

![Extra window (simulated GU605CW)](shots/gu605cw-extra.png)

> [!NOTE]
> The window shows only the controls that have a working backend on your laptop. A control that is not shown is not available for your model or kernel. The keyboard backlight part is described in [Keyboard lighting](features/keyboard-lighting.md).

## Key bindings

### Rows

Each row is one key and a list of actions. The rows you see depend on the model.

| Row | Default (first entry of the list) |
| --- | --- |
| M1 | Volume Down |
| M2 | Volume Up |
| M3 | Mute Mic |
| M4/ROG | Open G-Helper window |
| FN+F4 | Toggle Aura |
| FN+C | Toggle Fn-Lock |
| FN+V | Visual Mode |
| FN+NmEnt | Calculator (shown on TUF models) |

For M3 and FN+NmEnt the label only names what the key does on its own. G-Helper Linux does nothing for these keys until you bind an action. On Strix models there is an extra M4 row (default Mode), and the ROG row is named M5/ROG.

Some models relabel or hide rows. For example, Zenbook Duo, Z13 and some FX/FA models show FN+F2, FN+F3 and FN+F4 in place of M1 to M3, and the ROG Ally shows Cmd Center, ROG and Back Paddles. See the [Ally page](features/ally.md).

The first entry in each list is the default for that key. It is shown with the name of the default action. Choosing it removes your binding from the config.

### Actions

| Action | What it does |
| --- | --- |
| Do nothing | No action. |
| Volume Down, Volume Up, Volume Mute | Change the default audio output (5% steps). |
| Backlight Down, Backlight Up | Step the keyboard backlight. The level is stored separately for AC and battery. |
| PrintScreen | Take a screenshot. |
| Play / Pause | Send play or pause to the media player. |
| Toggle Aura | Switch to the next keyboard lighting mode. |
| Mode | Switch to the next performance mode. |
| Toggle Screen | Turn the screen off. |
| Lock Screen | Lock the session. |
| Toggle Miniled | Cycle the MiniLED mode, on screens that have it. |
| Toggle Fn-Lock | Toggle Fn-Lock. |
| Brightness Down, Brightness Up | Change the built-in panel brightness by 10%. |
| Visual Mode | Switch to the next colour mode of the desktop. |
| Toggle Touchpad, Toggle Touchscreen | Enable or disable the device. |
| Mute Mic | Toggle the microphone mute of the default input. |
| Open G-Helper window | Show or hide the main window. |
| Calculator | Launch a calculator. |
| Screenpad Brightness Down, Up | Step the Screenpad brightness by 10%. Shown on Duo models. |
| AniMe Matrix / Slash brightness | Step the lid display's brightness. Shown on models that have one. |
| Toggle Camera | Turn the built-in camera off or on. |
| Controller Mode, FPS Limit | Ally only. See [Ally](features/ally.md). |
| Custom | Run a command or send a key combination (see below). |

### Custom actions

Choose **Custom**, then type in the text box next to the list. The text is treated in this order:

1. One to four key names joined by `+`, such as `ctrl+alt+t`, or hexadecimal Windows virtual-key codes, such as `11 12 54`. These are sent as a key press.
2. Anything else is started as a command.

Sending keys needs one of these: write access to `/dev/uinput` (with python-evdev installed), or `ydotool`, or `wtype`, or `xdotool`. If none is present, the key press fails and the app shows an error.

```text
ctrl+alt+t
notify-send "M3 pressed"
```

The binding is stored in the config as `custom:<text>`. See [Configuration](reference/config.md).

### How keys are read

The app reads the key events itself. It never grabs the device, so the desktop still sees the keys.

| Source | Keys | Access |
| --- | --- | --- |
| The `Asus WMI hotkeys` input device (`asus-nb-wmi`) | ROG key on some models, Fn+F4, Fn+F5, Fn+V, Fn+NumpadEnter, M3 | Read access comes from a udev rule installed by `install.sh`. |
| The ASUS keyboard's own input device | M4 (ROG key) and Fn+F4 on models such as the GU605 | Only where your system already lets your user read it, for example through the `input` group. |
| A desktop global shortcut | M4 (ROG key) on KDE and GNOME | Registered by `install.sh` and the AppImage on KDE (kglobalaccel) and GNOME (gsettings custom keybindings, with a portal fallback). |

On many models, including the GU605, the ROG key does not come from the WMI device. It arrives from the keyboard as `KEY_PROG1`, and on some of them Fn+F4 arrives there as `KEY_PROG3`. On KDE and GNOME the installer sets a desktop shortcut for M4. If a shortcut is set on one of these keys, the app leaves the key to it. If not, the app acts on the key itself, provided your user can read the keyboard device. The installer does not give your user that access, because the device carries every keystroke.

Distribution packages do not set the shortcut. If M4 does nothing after a package install, bind it to `ghelper-linux --key m4` in your desktop's shortcut settings.

If the app cannot read any hotkey device and the desktop has no shortcut support, the **Bindings** section is hidden. [Troubleshooting](troubleshooting/common-issues.md) covers this.

### Keys that no driver reports

No mainline driver reports M1, M2 or Fn+C, so the app cannot see those keys by itself. M3 (`KEY_MICMUTE`) and Fn+NumpadEnter are reported by the WMI device. Fn+F5 defaults to Mode and has no row in Extra. On recent kernels `asus-wmi` switches the power profile on Fn+F5 itself, and the app follows that change with its mode popup (see [Performance modes](features/performance-modes.md)).

For any key the app does not see, bind a desktop shortcut to the command line. `--key` runs whatever action that key is bound to in Extra. It takes `m1` to `m5`, `fn_f4`, `fn_f5`, `fnc` (Fn+C), `fnv` (Fn+V), `fne` (Fn+NumpadEnter), `cc` and `paddle`:

```bash
ghelper-linux --key m4
ghelper-linux --key fnc
ghelper-linux --key fn_f5
```

`--key` runs the action bound to that key in the running app. Without a running app, `--key m4` starts it. `--action NAME` runs one action directly. See [Command line](reference/cli.md).

On KDE and GNOME the installer sets `Ctrl+Shift+F12` to open the app and `Ctrl+Shift+F5` to switch the mode. It does this on the first install only, so a shortcut you change or remove stays that way after an update. On other desktops, bind a key to `ghelper-linux --show` and `ghelper-linux --mode next` yourself.

## Other settings

These switches appear in the **Other** part of the window when your laptop supports them.

| Setting | What it does |
| --- | --- |
| Memory assigned to iGPU | Sets the integrated GPU memory (`apu_mem`). Values are in GB, or Auto. Restart to apply. |
| Stop all apps using GPU when switching to Eco | Closes apps that hold the NVIDIA GPU, without asking. See [GPU](features/gpu.md). |
| Keep GPU disabled on USB-C charger in Optimized mode | Treats a USB-C charger like battery in Optimized mode. |
| Standard: NVIDIA GPU only for apps you allow (Smart) | With cardwire, Standard uses cardwire's Smart mode. **Apps on the NVIDIA GPU** lists the apps cardwire has seen; tick the ones allowed on the NVIDIA GPU. See [GPU](features/gpu.md#smart-mode-cardwire). |
| Boot Sound | Toggles the firmware boot sound. |
| Disable screen overdrive | Sets `panel_overdrive` to 0 and stores the choice. Shown only if the firmware has that attribute. |
| Keep app window always on top | Window placement option (KWin only). |
| Auto Toggle Clamshell Mode | Closing the lid does not sleep while an external monitor is connected. |
| MCU power saving | Lowers power of the keyboard and peripheral controller on battery (`mcu_powersave`). |
| XG Mobile light | Turns the XG Mobile's light on or off; its colour and effect follow the keyboard. Shown only while the dock is connected. The eGPU itself is switched with the XG Mobile button under GPU Mode. |
| Fn-Lock (F-keys first) | Sets Fn-Lock directly. |
| MiniLED | Selects the MiniLED mode. |
| Optimal display brightness | Off, On always, or On battery. |
| While a game runs (on charger), switch to | Switches to the chosen performance mode (Turbo by default) while a game runs on AC, and back to the previous mode when it exits, unless you changed the mode meanwhile. Games are Steam and Proton games, Windows games under Wine, and the process names in `game_apps` in the [config file](reference/config.md). Checked every 5 seconds. |
| Copy diagnostics, Report a bug | Copies a report for a GitHub issue (model, BIOS, kernel, GPU mode, audio, services, recent log; host name, user name and home folder left out), and opens a new issue in the browser. Nothing is sent by the app. |
| Warnings about other tools | TLP, auto-cpufreq or TuneD running, envycontrol's NVIDIA blacklist, or a desktop battery limit that differs from the app's. TLP, auto-cpufreq, TuneD and the desktop limit get a button that turns them off. |

Hardware options are written through asusd when it has the attribute, otherwise to sysfs through the [root helper](reference/helper.md). Fn-Lock uses `fnlock_default` of `asus-nb-wmi`, or the `fn_lock` attribute of `hid-asus`. On some models the value is inverted. The app handles that for you.

Only the boot sound option is verified on the GU605CW. The other hardware switches are tested against fixtures. See [Not ported](reference/not-ported.md) for the keys and tools that Windows has and Linux does not, such as the status LEDs, the mic-mute LED on some models and the Screenpad toggle key.

## Touchpad and touchscreen

The toggles work through the desktop:

| Device | KDE | GNOME | X11 |
| --- | --- | --- | --- |
| Touchpad | KWin input devices | `gsettings` | `xinput` |
| Touchscreen | KWin input devices | not supported | `xinput` |

If the desktop is not in the table, the action reports an error.
