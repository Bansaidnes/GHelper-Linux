---
title: Root helper and permissions
description: What the root helper may do, how polkit gates it, and which udev rules give your user access to devices.
---

Most hardware settings on Linux need root rights. G-Helper Linux runs as your normal user. For the few things that need root and that asusd does not handle, it calls a small helper program through `pkexec`. The helper checks every request itself and refuses what it does not know.

| Item | Location |
| --- | --- |
| Helper (installer) | `/usr/local/libexec/ghelper-linux-helper` |
| Helper (distribution packages) | `/usr/lib/ghelper-linux/ghelper-linux-helper` |
| Polkit policy | `/usr/share/polkit-1/actions/org.ghelperlinux.helper.policy` |
| Boot and resume unit | `/etc/systemd/system/ghelper-linux-gpu.service` |
| Boot unit for a GPU left in Eco | `/etc/systemd/system/ghelper-linux-dgpu-on.service` |
| udev rules | `/etc/udev/rules.d/70-ghelper-linux-hotkeys.rules` and `70-ghelper-linux-hid.rules` |

The installer puts these files in place and asks for `sudo` once. See [Uninstall](getting-started/uninstall.md) for how they are removed.

## When the helper is used

The app writes a sysfs attribute directly when your user can write it. If it cannot, the app calls the helper. With asusd running, many writes go to asusd over D-Bus and do not touch the helper. See [Backends](hardware/backends.md).

The helper is needed for:

- Hardware attributes when asusd is not running, such as fan curves, power limits, charge limit and GPU mode switches
- NVIDIA clock offsets and clock limits
- CPU boost
- AMD power limits and Curve Optimizer through ryzenadj
- Reading the laptop serial number
- Restoring saved NVIDIA settings at boot and after sleep

If the helper or `pkexec` is missing, the app reports `Root helper not installed (run install.sh)` or `pkexec not found`.

## Polkit gating

The policy defines one action, `org.ghelperlinux.helper`. It is bound to the helper path, so the rule applies only to that program.

| Session | Result |
| --- | --- |
| Active local session (you at the keyboard) | Allowed with no password. |
| Inactive session, or a remote session | Needs an administrator password. |

This is why a normal desktop user sees no password prompt for hardware changes. Anything that runs as your user in your active session can call the helper. The helper limits the damage by accepting only the commands below.

## What the helper accepts

The helper must run as root, and it refuses to run otherwise. It accepts these commands and nothing else:

| Command | What it does |
| --- | --- |
| `offsets CORE MEM` | Sets NVIDIA core and memory clock offsets through NVML. The values must be inside the range that NVML reports. |
| `clocklimit MHZ` | Locks the NVIDIA core clock to a maximum. 0 removes the lock. Other values must be between 300 MHz and the GPU maximum. |
| `boost 0|1` | Turns CPU boost off or on. It uses `intel_pstate/no_turbo` on Intel, or `cpufreq/boost` otherwise. |
| `serial` | Prints the DMI serial number. |
| `restore` | Re-applies the saved NVIDIA offsets and clock limit. Does nothing when no NVIDIA GPU is present. |
| `write PATH VALUE` | Writes one value to one allowlisted sysfs attribute. |
| `ryzenadj FLAGS` | Runs ryzenadj with allowlisted flags. |
| `xgm on|on2|off` | Switches the XG Mobile without a reboot: starts `ghelper-linux-xgm@MODE.service` and prints its result. `on2` is the activation value of the 6850M dock. |
| `xgm-switch on|on2|off` | The switch itself, run by that unit. See [GPU](features/gpu.md#switching-without-a-reboot). |
| `dgpu on` | Sets `dgpu_disable` to 0 and rescans the PCI bus: the GU605/H7606 start-up fix for a dGPU missing in Standard. `dgpu off` is refused: Eco is cardwire's Integrated mode. |
| `dgpu-boot` | Run early at boot by `ghelper-linux-dgpu-on.service`. If the firmware still has the NVIDIA GPU powered off from Eco on Windows, it takes the dead device off the bus, sets `dgpu_disable` to 0 and rescans. It does nothing with the XG Mobile on, or while supergfxd is enabled. |
| `restart-cardwire` | Restarts `cardwired.service`, so it detects the laptop's GPUs again (it offers Eco only when it recognises a laptop at start). |
| `disable-conflict UNIT` | Runs `systemctl disable --now` on a service that fights the app over CPU and power settings. Only `tlp.service`, `auto-cpufreq.service` and `tuned.service` are accepted. |
| `restart-gpu-monitor UNIT` | Runs `systemctl try-restart` on a GPU monitoring service that keeps the NVIDIA GPU powered in Eco. Only `lactd.service` is accepted. |
| `jack-mic on` / `jack-mic off` | The microphone of a headset on the 3.5 mm jack, on the GU605CW's sound chip only (ALC285, 1043:1034). `on` writes two fixed settings to the chip and installs a sound driver patch file that repeats them at every start. Refused when another modprobe file already sets a patch. `off` removes the files. |
| `use-cardwire` | Keeps cardwire as the GPU-mode service: refuses unless `cardwired.service` is installed, then disables and stops `supergfxd.service`, sets `dgpu_disable` to 0 with a PCI rescan if it was 1 (not while the XG Mobile is on), and enables and starts `cardwired.service`. The app runs it at every start when cardwired isn't running. |
| `egpu-power` | While the XG Mobile is on, sets `d3cold_allowed` to 0 on every NVIDIA PCI function. Run by udev. |

The saved NVIDIA settings are kept in `/var/lib/ghelper-linux/gpu.json`. The unit `ghelper-linux-gpu.service` runs `restore` at boot and after suspend or hibernate. It does nothing without an NVIDIA GPU.

### The write allowlist

`write` accepts only paths that match one of these rules. The path must be absolute and normalised. After symlinks are resolved it must still be a file under `/sys`. The value may only contain digits, letters, spaces, dashes and underscores (up to 64 characters), or a number.

| Category | Path |
| --- | --- |
| ASUS firmware attributes | `/sys/class/firmware-attributes/asus-armoury/attributes/*/current_value` |
| Platform profile | `/sys/firmware/acpi/platform_profile` |
| Battery charge limit | `/sys/class/power_supply/BAT*/charge_control_end_threshold` |
| Fan curves | `pwm1` to `pwm3` enable and `auto_point` files of a hwmon device, only if that device is named `asus_custom_fan_curve` |
| ASUS LEDs | `asus::*` LEDs: `brightness`, `kbd_rgb_mode`, `kbd_rgb_state`, `multi_intensity` |
| Audio status LEDs | `platform::micmute` and `platform::mute`: `brightness`, `trigger` |
| asus-nb-wmi | `panel_od`, `boot_sound`, `mini_led_mode`, `fan_boost_mode`, `throttle_thermal_policy`, `egpu_enable`, `dgpu_disable`, `gpu_mux_mode`, `fnlock_default`, `camera` |
| AMD GPU tuning | `pp_od_clk_voltage` and `power_dpm_force_performance_level` of a DRM card, only if the card is AMD |
| Fn-Lock | `fn_lock` of a `hid-asus` keyboard |
| Screenpad | `brightness` and `bl_power` of `asus_screenpad` |
| Internal camera | `authorized` of a USB device. Writing `0` is allowed only for a video-class camera. Writing `1` is allowed only for a camera that the helper switched off earlier. |

Anything else is refused with `refused: path not allowlisted`, and the helper exits with code 3.

### ryzenadj

The helper runs only `/usr/bin/ryzenadj` or `/usr/local/bin/ryzenadj`, with the environment cleared except `PATH=/usr/bin`, and a time limit of 30 seconds. Only these flags are accepted, each with an integer value:

`--stapm-limit`, `--fast-limit`, `--slow-limit`, `--apu-slow-limit`, `--tctl-temp`, `--set-coall`, `--set-cogfx`, `--set-coper`

The `--*-limit` values are in mW and must be from 1000 to 250000. Other flags, such as the info flag `-i`, are refused. See [AMD tuning](features/amd-tuning.md).

## Not done through the helper

Starting `nvidia-powerd` from the **Start nvidia-powerd** button on the Fans and Power window does not use the helper. It runs `systemctl reset-failed` and `systemctl enable --now` on `nvidia-powerd.service` through `pkexec` and a shell. That asks for an administrator password. See [Common issues](troubleshooting/common-issues.md).

## udev rules

Two rules give your user access to input and USB devices. They use the `uaccess` tag, so access goes to the user who is logged in at the seat and ends when they log out.

| File | Effect |
| --- | --- |
| `70-ghelper-linux-hotkeys.rules` | Read access to the `Asus WMI hotkeys` input device, for the ASUS keys. See [Keys and Extra](features/keys-and-extra.md). |
| `70-ghelper-linux-hid.rules` | Access to every `hidraw` device of ASUS (vendor `0b05`), plus I2C-HID ASUS devices. This covers keyboards, AniMe Matrix and Slash, ROG Ally, XG Mobile and mice. |

Two more are for the XG Mobile:

| File | Effect |
| --- | --- |
| `70-ghelper-linux-igpu.rules` | A stable name, `/dev/dri/ghelper-igpu-card`, for the integrated AMD or Intel GPU, used by `install.sh --xgm-kde`. |
| `72-ghelper-linux-egpu.rules` | Runs `egpu-power` when an NVIDIA PCI function or the asus-armoury attributes appear. |

The installer reloads the rules and triggers them for the `input` and `hidraw` subsystems. If a device was already connected and still shows no access, replug it or log out and in.

> [!NOTE]
> The installer deliberately does not give your user read access to the keyboard's own input device. That device carries every key you press. On KDE and GNOME the ROG key arrives through a desktop shortcut instead.

## Security notes

- The helper trusts nothing from the app. It validates every path and value itself.
- There is no command that runs an arbitrary program or an arbitrary shell string.
- `xgm` lets the active user stop the GPU services and unplug the NVIDIA card in software, It takes only the three mode names. `dgpu` takes only `on`.
- The no-password rule for an active session means that any program running as you can change the listed hardware settings.
- The helper honors a fake root directory only when `GHELPER_HELPER_TEST=1` is set. That is for unit tests and is never set in normal use.
- Because the helper is a normal file in `/usr/local/libexec`, it is owned by root. Do not make it writable by other users.
