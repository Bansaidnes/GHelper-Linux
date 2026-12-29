---
title: Common issues
description: Symptoms you may see in G-Helper Linux, why they happen and what to do.
---

Find your symptom, then follow the fix. If nothing here helps, collect the details described in [Logs and bug reports](troubleshooting/logs.md) and open an issue.

## A section or setting is missing

G-Helper Linux hides controls that your laptop or system cannot use. It does not show them greyed out. A missing control is not always a bug.

Check these in order:

1. **The model does not have it.** Sections such as AniMe Matrix, Slash, Ally Controller and the GPU panel appear only on models that have the hardware. See [compatibility](hardware/compatibility.md).
2. **The backend is missing.** Without asusd, the app talks to the kernel directly and some features are unavailable. Check whether asusd is running with `systemctl status asusd`. See [Backends](hardware/backends.md) for what each backend provides.
3. **The kernel does not expose it.** Many settings use `asus-armoury` and `asus-nb-wmi` attributes. A kernel that is too old lacks them. The [Extra window](features/keys-and-extra.md) shows a switch only when its attribute exists.
4. **A device node is not readable.** Slash, AniMe Matrix, the Ally controller and mice need `hidraw` access. See [udev rules](reference/helper.md#udev-rules). Controls that need `hidraw` only (the Slash sleep pattern, battery level indicator and dim on low battery) are hidden when no node is readable.
5. **Something is not installed.** The Ally FPS limit button needs MangoHud. The audio modes need `parec`. AMD power limits need `ryzenadj`.

To see what the app finds on your system, run it from a terminal with `-v`. See [Logs](troubleshooting/logs.md).

## The app asks for a password

Hardware changes that asusd does not handle go through the root helper and `pkexec`. In your own active desktop session, polkit allows this without a password. You see a prompt when:

- You run the app over SSH or from a session that polkit does not treat as active. The policy then asks for an administrator password.
- You press **Start nvidia-powerd**. It runs a shell through `pkexec`, so it always asks for a password.

If a prompt appears in a normal desktop session, check that the policy file exists:

```bash
ls /usr/share/polkit-1/actions/org.ghelperlinux.helper.policy
ls /usr/local/libexec/ghelper-linux-helper
```

If either is missing, run the installer again. If the app reports `Root helper not installed (run install.sh)` or `pkexec not found`, install the missing part. See [The root helper](reference/helper.md).

## Power limits do not apply with asusd

asusd accepts power limits only when the current profile has a custom fan curve and the PPT group tuning is on. G-Helper Linux turns both on for you before it writes a limit. It keeps the points of the current fan curve.

If the limits still do not stick:

- Your model may have no custom fan curves. The Fans window then shows read-only curves, and its tooltip says there is no `asus_custom_fan_curve` hwmon.
- Switching the performance mode makes the kernel drop the custom curve. The app writes the fan curve and the limits again after each mode switch. Give it about two seconds.
- Start the app from a terminal and read the warning lines. They name the property that asusd refused.

See [Fans and power](features/fans-and-power.md).

## nvidia-powerd stopped

Symptom: the GPU power sliders have no effect, or the **Start nvidia-powerd** button appears in the Fans and Power window.

Every GPU limit write makes asusd restart `nvidia-powerd`. If it restarts too often, systemd stops trying and marks the unit as failed. The app skips writes that would not change a value, to reduce this.

Click **Start nvidia-powerd**. It asks for your password every time, then clears the failure and starts the service. You can do the same by hand:

```bash
sudo systemctl reset-failed nvidia-powerd.service
sudo systemctl enable --now nvidia-powerd.service
```

See [GPU](features/gpu.md).

## The refresh rate does not change

The app sets the refresh rate through your desktop. Support depends on it:

| Desktop | Tool used |
| --- | --- |
| KDE Plasma | `kscreen-doctor` |
| GNOME | Mutter display configuration |
| wlroots (Sway, Hyprland and others) | `wlr-randr` or `hyprctl` |
| Niri | `niri msg` |
| X11 | `xrandr` |
| Other | not supported |

On an unsupported desktop the app reports `refresh rate control is not supported on <desktop>`. If the tool is missing, it reports `<tool> not found`. Install the tool, or force the detection with an environment variable:

```bash
GHELPER_DESKTOP=wlroots ghelper-linux
```

The values are `kde`, `gnome`, `niri`, `wlroots`, `x11` and `generic`. On X11, the panel must offer the rate as an `xrandr` mode. See [Screen](features/screen.md) and [Not ported](reference/not-ported.md) for what each desktop lacks.

## The tray icon is missing

The app needs a system tray. If the desktop reports none, the app opens its main window at start instead, even with `--tray`. Stock GNOME has no tray unless you add an extension that provides one.

Without a tray you can still:

```bash
ghelper-linux --show
ghelper-linux --mode next
```

Bind these commands to keys in your desktop settings. See [Command line](reference/cli.md) and [Overlay, tray and updates](features/overlay-and-tray.md).

## Shortcuts, window placement or visual modes are missing

Some desktop features exist only on some desktops:

- Global shortcuts: the app registers them on KDE and GNOME. On Niri, wlroots and plain X11, bind keys in your compositor or window manager to `ghelper-linux` commands.
- Window placement (bottom right, sub-windows to the left) works on KDE through a KWin script. Other desktops lack it.
- Visual modes, HDR and clamshell mode have gaps on GNOME, Niri, wlroots, X11 and unknown desktops.

The full list is in [Not ported](reference/not-ported.md).

## power-profiles-daemon fights the performance mode

Without asusd, `power-profiles-daemon` (or `tuned-ppd`) owns the platform profile. It puts its own profile back on start and resume. To avoid that, G-Helper Linux changes the profile through the daemon when it is running. Your desktop's power slider and the app then agree.

If you still see the mode flip back:

- Check whether another tool (`asusctl`, a script, a desktop power widget) also sets the profile.
- With asusd running, asusd writes the kernel attribute and the daemon follows. Do not run a second tool that writes `/sys/firmware/acpi/platform_profile`.

See [Performance modes](features/performance-modes.md).

## The ASUS keys do nothing

1. Open **Extra**. If the **Bindings** section is missing, the app cannot read any hotkey device and the desktop has no shortcut support. Started with `-v`, the app logs the reason, for example `hotkeys off: No read access to the ASUS hotkey devices (run install.sh for the udev rule, then log out and in)`.
2. Check that the rule is installed, then log out and in:

    ```bash
    ls /etc/udev/rules.d/70-ghelper-linux-hotkeys.rules
    ```

3. Check the key. No mainline driver reports M1, M2 or Fn+C, so the app cannot see them by itself. Bind a desktop shortcut to `ghelper-linux --key m1` (or `m2`, `fnc`, and so on) to run the action you chose in Extra. Fn+F5 defaults to Mode and has no row in Extra. See [Keys and Extra](features/keys-and-extra.md).
4. The **M4/ROG** key on many models comes through a desktop shortcut that the app registers on KDE and GNOME. On other desktops, bind it to `ghelper-linux --key m4`.
5. If a key shows an action but nothing happens, quit the app and start it from a terminal with `ghelper-linux -v`, then press the key and read the output.

The rule uses `uaccess`, not group membership. You do not need to add yourself to the `input` group. Access is tied to your login session.

## A Custom key action does not work

The app sends the key press through `/dev/uinput` (with python-evdev installed), or `ydotool`, `wtype` or `xdotool`. If none works, install one of them. A text that is not a key combination is run as a command.

## Battery charge limit is greyed out

If the slider and the **100%** button are disabled, the battery has no charge limit control. The app shows `This battery has no charge limit control` when it cannot find `charge_control_end_threshold` and asusd is not running. Start asusd, or use a kernel that exposes the attribute. See [Battery](features/battery.md).

On models limited to 60, 80 and 100, other values are rounded.

## A monitor on the HDMI port stays dark

On laptops whose HDMI port is wired to the NVIDIA GPU, the port is off in Eco, so switch to Standard. If it stays dark in Standard on KDE after a start in Eco, install the system files the app offers and switch to Eco and back once. On other desktops, log out and in again while in Standard. See [Monitors on the NVIDIA GPU's ports](features/gpu.md#monitors-on-the-nvidia-gpus-ports).

## Linux does not start after using Eco in Windows

The firmware remembers Eco across restarts. If you shut down Windows while G-Helper there is in Eco (or in Optimized on battery), the NVIDIA GPU can still be powered off when Linux starts, and its driver fails to load. CachyOS then stops with a blue screen: "Failed to load your GPU driver(s)".

The boot step `ghelper-linux-dgpu-on.service` powers the GPU back on before the driver is needed. Install the system files the app offers, or run `./install.sh --system`. With the AUR package, run `sudo systemctl enable ghelper-linux-dgpu-on.service`.

If you are stuck at the blue screen now, press a key, enter the root password and run:

```bash
echo 0 > /sys/class/firmware-attributes/asus-armoury/attributes/dgpu_disable/current_value
reboot
```

If that file doesn't exist, use `/sys/devices/platform/asus-nb-wmi/dgpu_disable`. Switching to Standard in G-Helper on Windows works too.

## The GPU mode will not switch

- GPU modes need `cardwired`. The app starts it at every start when it is installed; without it, the GPU panel offers to install it. Check it with `systemctl status cardwired` and `journalctl -u cardwired`.
- Eco needs the apps that hold the NVIDIA GPU to be closed. The Extra window has an option to close them for you.
- Ultimate needs a MUX and a reboot.

See [GPU](features/gpu.md).

## Slash, AniMe Matrix or mouse does not respond

These devices use `hidraw`. See [udev rules](reference/helper.md#udev-rules). Replug the device or log out and in after installing the rules. For the Slash, built-in animations go through asusd, while custom patterns need `hidraw`. See [AniMe Matrix and Slash](features/anime-and-slash.md).

If Piper or `ratbagd` is running, it can overwrite mouse settings. See [ASUS mice](features/peripherals.md).

## The overlay is in the wrong place or not on top

Placement and always-on-top rely on a KWin script on KDE. Other compositors only get window hints, so the overlay may not stay on top. See [Overlay, tray and updates](features/overlay-and-tray.md).

## The Updates window reports an error

`BIOS check failed: ...` means the request to the ASUS support API failed, for example because you are offline. Press the refresh button to try again. The Drivers and Software table does not need the network.

## Still stuck

See [Logs and bug reports](troubleshooting/logs.md).
