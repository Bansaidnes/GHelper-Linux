---
title: Command line
description: Every option of the ghelper-linux command, with examples and exit codes.
---

The `ghelper-linux` command starts the app and also controls it. If the app is already running in the tray, options that change something are sent to it. Otherwise, the command does the work itself and exits.

```bash
ghelper-linux --help
```

From a source checkout, use `.venv/bin/python -m ghelper_linux` instead of `ghelper-linux`. See [Development](reference/development.md).

## How commands reach the app

The running app listens on a local socket, `/tmp/ghelper-linux-<user ID>` (`$TMPDIR` instead of `/tmp` when it is set). The command connects to it and sends one short message. If nothing answers within 300 ms, the app is treated as not running.

When the app handles the command, its settings stay current. When it does not, the command runs the operation itself, with a fresh load of the [config file](reference/config.md).

Operations that change the machine can be combined in one call. They always run in this order, whatever the order on the command line: `--import-windows`, `--charge`, `--aura`, `--overlay`, `--speakers` and `--charge-full` first, then `--mode`, `--gpu`, `--refresh` and `--kbd`.

```bash
ghelper-linux --mode turbo --refresh high --overlay on
```

## Starting the app

| Option | What it does |
| --- | --- |
| (none) | Opens the main window. If the app is already running, shows its main window. |
| `--tray` | Starts in the tray without a window. The autostart entry uses this. |
| `--show` | Opens the main window. |

If the desktop has no system tray, the main window opens even with `--tray`.

## Changing settings

| Option | Values | Effect |
| --- | --- | --- |
| `--mode MODE` | `silent`, `balanced`, `turbo`, `next`, `prev`, or a custom mode id such as `custom3` | Switches the performance mode. `next` and `prev` cycle through all modes. |
| `--gpu MODE` | `eco`, `standard`, `optimized`, `ultimate` | Switches the GPU mode. Ultimate needs a MUX model and a reboot. |
| `--charge [N]` | `N` from 40 to 100 | Sets the charge limit. Without `N`, applies the saved limit. |
| `--charge-full` | | Charges to 100% once. While the app is running, it goes back to the charge limit when the battery is full; without the app, asusd puts back its own limit after its one-time charge, or run the command again. Run it again to cancel. |
| `--refresh VALUE` | `toggle`, `auto`, `low`, `high` | Sets the screen refresh rate. |
| `--kbd DIRECTION` | `up`, `down` | Changes the keyboard backlight brightness by one step. |
| `--aura DIRECTION` | `next`, `prev` | Cycles the keyboard lighting mode. |
| `--overlay VALUE` | `on`, `off`, `toggle` | Controls the [hardware overlay](features/overlay-and-tray.md). If the app isn't running, the overlay shows the next time it starts. |
| `--speakers VALUE` | `flat`, `tuned`, `bass`, `off` | 2024+ Zephyrus G14/G16: installs the [speaker fix](features/speakers.md) with that tuning; `off` goes back to the Linux default. |
| `--import-windows FILE` | path to a `config.json` | Adds the custom modes from Windows G-Helper. |

Custom mode ids are `custom3` to `custom19`. They are shown in the error message when you give an unknown mode.

On models limited to 60, 80 and 100, `--charge` rounds the value the same way as the slider. See [Battery](features/battery.md).

`--import-windows` reads the file that Windows G-Helper keeps in `%APPDATA%\GHelper\config.json`. It imports only the custom modes (fan curves, limits, GPU clocks, auto-apply flags). It does not change the three built-in modes, and it never replaces an existing mode with the same name. The command prints `imported modes: ...` or `no new custom modes to import`.

### Examples

```bash
ghelper-linux --mode next
ghelper-linux --mode silent
ghelper-linux --gpu eco
ghelper-linux --charge 80
ghelper-linux --charge
ghelper-linux --charge-full
ghelper-linux --refresh toggle
ghelper-linux --kbd up
ghelper-linux --aura next
ghelper-linux --overlay toggle
ghelper-linux --import-windows ~/Downloads/config.json
```

## Reading the current state

| Option | Effect |
| --- | --- |
| `--status` | Prints the performance mode, GPU mode, charge limit, refresh rate, temperatures, fan speeds and battery, one per line. |
| `--status --json` | The same as one JSON object, for status bars such as Waybar or Polybar, and for scripts. |

`--status` reads the laptop directly, so it works whether or not the app is running, and it changes nothing. Values the laptop doesn't have are left out of the text and are `null` in the JSON. On battery the NVIDIA or AMD GPU's temperature is left out too: reading it would keep the GPU from sleeping.

```bash
ghelper-linux --status
ghelper-linux --status --json | jq -r .mode_name
```

## Opening windows

| Option | Effect |
| --- | --- |
| `--open WINDOW` | Opens a window of the running app. |
| `--tab TAB` | With `--open fans`, selects the tab: `cpu`, `gpu` or `uv`. |

The window names are:

| Name | Window |
| --- | --- |
| `fans` | Fans and Power |
| `extra` | Extra settings, see [Keys and Extra](features/keys-and-extra.md) |
| `slash`, `matrix` | Slash and AniMe Matrix, see [AniMe Matrix and Slash](features/anime-and-slash.md) |
| `updates` | Updates |
| `aura_keys` | Per-key lighting editor |
| `handheld` | ROG Ally controller, see [ROG Ally](features/ally.md) |
| `mouse`, `mouse2` | The first and second connected mouse, see [ASUS mice](features/peripherals.md) |
| `headset` | The connected ASUS headset, see [ASUS headsets](features/peripherals.md#asus-headsets) |
| `overlay` | Overlay settings |
| `speakers` | Speaker tuning and equalizer, see [Speakers](features/speakers.md) |

`--open` needs a running app. Without one, it prints `ghelper-linux is not running (start it, then use --open)` and exits with 1. An unknown window name prints the valid names and exits with 2.

```bash
ghelper-linux --open fans --tab gpu
ghelper-linux --open updates
```

## Actions and keys

| Option | Effect |
| --- | --- |
| `--action NAME` | Runs a hotkey action in the running app. |
| `--key KEY` | Acts as if an ASUS key was pressed. The key's binding is used. `KEY` is `m1` to `m5`, `fn_f4`, `fn_f5`, `fnc`, `fnv`, `fne`, `cc` or `paddle`. |

`--action` takes the id of any action in the key binding list. The ones that make sense without arguments include `mode`, `aura`, `screen`, `gpu`, `mute`, `volume_up`, `volume_down`, `backlight_up`, `backlight_down`, `lock`, `screen_off`, `touchpad` and `micmute`. `screen` toggles the refresh rate. `gpu` toggles between Eco and Standard. Without a running app, it prints `ghelper-linux is not running` and exits with 1. An unknown action prints the valid names and exits with 2. See [Keys and Extra](features/keys-and-extra.md).

`--key m4` is meant for a desktop shortcut or compositor key binding. If the app is not running, `--key` starts it and opens the main window.

```bash
ghelper-linux --action mode
ghelper-linux --key m4
```

## AppImage setup

These run the AppImage's own `install.sh` in your terminal, and `sudo` asks for your password. From a git checkout, run `bash install.sh --system` or `bash install.sh --uninstall` instead; the options then exit with code 2 and say so.

| Option | Effect |
| --- | --- |
| `--install` | Sets up the menu entry, autostart, launcher and shortcuts, then installs the root files. The [quick install](getting-started/install.md#quick-install) script runs this. |
| `--setup-system` | Installs the root helper, polkit policy, udev rules and GPU unit. The same as answering Yes to "Finish setting up" in the app. |
| `--uninstall` | Removes everything the AppImage installed, like `install.sh --uninstall`. Delete the AppImage file yourself afterwards. See [Uninstall](getting-started/uninstall.md). |

```bash
~/Applications/GHelper-Linux-x86_64.AppImage --setup-system
```

## Testing options

| Option | Effect |
| --- | --- |
| `--simulate FIXTURE` | Shows the UI for another laptop model, from `tests/fixtures/sysfs/FIXTURE`, or from a folder path. Nothing is written to the machine. The AppImage has no fixtures: give it the path of a `tests/fixtures/sysfs/...` folder from a checkout. |
| `--shots DIR` | With `--simulate`, saves a PNG of every window to `DIR` and exits. |
| `--diagnostics` | Prints the diagnostics report (as Extra > Copy diagnostics) and exits. |
| `--xgm-report` | Prints the XG Mobile report (as Extra > Copy XG Mobile report) and exits. |
| `--xgm-kde` | KDE with an XG Mobile: keeps KWin on the laptop's own GPU, so it doesn't hold the dock's GPU. Monitors on the dock's own ports then stay dark. Takes effect at the next login; the command prints how to undo it. |
| `--dgpu PROGRAM [ARGS]` | Starts a program on the NVIDIA GPU: through `cardwire launch` when cardwire runs, otherwise with PRIME render offload. |
| `-v`, `--verbose` | Prints informational messages to the terminal. |
| `--version` | Prints the version and exits. |

See [Development](reference/development.md) for the fixture list and [Logs](troubleshooting/logs.md).

```bash
ghelper-linux --simulate amd_ga403
ghelper-linux --simulate ally_rc71l --shots /tmp/shots
```

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | The command worked, or it was sent to the running app. |
| 1 | An operation failed. For `--open` and `--action`: the app is not running. For `--simulate`: at least one window failed to build. |
| 2 | `--mode`, `--action` or `--open` was given an unknown name, the arguments could not be parsed, or `--setup-system` / `--uninstall` was used outside the AppImage. |

When an operation fails and the command ran it directly, it prints `ghelper-linux: <reason>` on standard error. When the running app handles the command, it does not report errors back to the shell. The exit code is 0 as soon as the message is delivered, and a failure shows as a tray notification and a log line in the app.

## Bind commands to keys

Most desktops can run a command from a keyboard shortcut. These are useful targets:

```bash
ghelper-linux --show
ghelper-linux --mode next
ghelper-linux --key m4
ghelper-linux --overlay toggle
```

On KDE and GNOME, the installer registers `Ctrl+Shift+F12` for `--show` and `Ctrl+Shift+F5` for `--mode next`. Elsewhere, bind them yourself.
