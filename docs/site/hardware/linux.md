---
title: Linux distributions and desktops
description: Package names per distribution, and what each desktop environment supports.
---

## Distributions

G-Helper Linux is plain Python and does not depend on one distribution. The [AppImage](getting-started/install.md#appimage) brings its own Python and Qt and runs on any x86_64 distribution with glibc 2.35 or newer (Ubuntu 22.04+, Debian 12+, Fedora 36+, Arch, openSUSE Tumbleweed). For an install from source, what differs is the package names and how you get `asusctl` and `cardwire`.

### Debian and Ubuntu

- **Ubuntu 22.04 and 24.04, Debian 12:** these don't package PySide6. Use the AppImage.
- **Debian 13 and Ubuntu 26.04:** the packages below exist, and the test suite passes with them. The AppImage works too.
- `asusctl` and `cardwire` are not in the Debian or Ubuntu archives. cardwire publishes a `.deb` on its [releases page](https://github.com/OpenGamingCollective/cardwire/releases); asusctl can be built from source (see [asus-linux.org](https://asus-linux.org)). Without asusctl the app uses the kernel's interfaces directly (performance modes, fan curves, power limits, charge limit, keyboard lighting, GPU MUX on kernels with asus-armoury). Without cardwire there are no GPU modes. See [Backends](hardware/backends.md).
- Debian and Ubuntu have not been tried on ASUS hardware yet: only the Arch-based CachyOS install on a GU605CW has. Reports are welcome on [GitHub](https://github.com/Bansaidnes/GHelper-Linux/issues).

### Package names

| Distribution | Required packages | Optional packages |
|---|---|---|
| Arch and derivatives (`pacman`) | `pyside6 python-dbus` | `python-numpy python-evdev ryzenadj mangohud` |
| Debian and Ubuntu (`apt`) | `python3-pyside6.qtwidgets python3-pyside6.qtnetwork python3-dbus` | `python3-numpy python3-evdev mangohud` |
| Fedora (`dnf`) | `python3-pyside6 python3-dbus` | `python3-numpy python3-evdev mangohud` |
| openSUSE (`zypper`) | `python3-pyside6 python3-dbus-python` | `python3-numpy python3-evdev MangoHud` |
| Other | `pip install --user PySide6 dbus-python` | numpy, evdev, `ryzenadj`, MangoHud |

On apt, dnf and zypper, build `ryzenadj` from [github.com/FlyGoat/RyzenAdj](https://github.com/FlyGoat/RyzenAdj) if you need AMD power limits.

GPU modes need [cardwire](https://github.com/OpenGamingCollective/cardwire) (it needs a Wayland session, systemd and the BPF LSM, which most current distro kernels enable). For the full feature set you also want `asusctl` (which provides `asusd`) from [asus-linux.org](https://asus-linux.org). The install steps are in [Install](getting-started/install.md).

The app uses `pkexec` (polkit), systemd (for the GPU and charge units) and udev. Distributions that lack any of these can still run the app, but the matching features fail.

## Desktops

The app picks a desktop backend from `XDG_CURRENT_DESKTOP`, `XDG_SESSION_TYPE` and `WAYLAND_DISPLAY`, and from which tools are installed. You can force one with the `GHELPER_DESKTOP` environment variable (`kde`, `gnome`, `niri`, `wlroots`, `x11` or `generic`).

| | KDE Plasma | GNOME | wlroots (Sway, Hyprland, ...) | X11 |
|---|---|---|---|---|
| Refresh rate | `kscreen-doctor` | Mutter DisplayConfig | `wlr-randr`, or `hyprctl` on Hyprland | `xrandr` |
| HDR | Yes | Yes, when the panel reports it | No | No |
| Colour profile (gamut) | `kscreen-doctor` ICC profile (needs Plasma 6.4 or newer) | colord | No | colord |
| Night Light (colour temperature) | Plasma Night Light, through `kwriteconfig6` | `gsettings` | No | No |
| Global shortcuts | `kglobalaccel` | `gsettings` custom keybindings | Bind keys yourself | Bind keys yourself |
| Window placement | KWin script | No | No | No |
| On-screen messages | Plasma OSD (`qdbus6`) | GNOME Shell OSD | Notifications | Notifications |
| Keyboard backlight idle timeout | Wayland idle helper | Mutter idle monitor | Wayland idle helper | XScreenSaver (`libXss`) |
| Clamshell toggle | Yes | No | No | No |

The Wayland idle helper is built by `install.sh` when `make`, `gcc` and the Wayland client headers are present. The AppImage brings it prebuilt.

When a desktop cannot do something, the matching control hides or reports an error. Nothing else is affected. Any other desktop falls back to the generic backend, which only shows messages as desktop notifications.

### KDE Plasma

KDE has the most complete support, on both Wayland and X11. It is the desktop the app was tested on.

- **Screen:** `kscreen-doctor` sets the refresh rate and HDR.
- **Colour:** gamut profiles need a `kscreen-doctor` that supports `iccprofile` (Plasma 6.4 or newer). Colour temperature and Eyecare use Plasma Night Light in constant mode, which needs `kreadconfig6` and `kwriteconfig6`.
- **Shortcuts:** `install.sh` registers Ctrl+Shift+F12, Ctrl+Shift+F5 and M4 with `kglobalaccel`. The desktop file's actions run the commands. See [First launch](getting-started/first-launch.md#default-shortcuts).
- **Window placement:** a small KWin script (`ghelper_linux/kwin/place.js`) moves the app's windows the way Windows G-Helper does. The main window goes to the bottom-right of the work area, and sub-windows open to its left. Wayland apps cannot place their own windows, so this is only done through KWin. The **Keep app window always on top** option in Extra works through the same script.
- **Clamshell:** the toggle in Extra changes the Power Management setting that ignores the lid while an external monitor is connected.
- **Ambient lighting:** screen capture uses KWin's ScreenShot2 interface. The app's desktop file asks KDE for access to it.

### GNOME

- **Screen:** Mutter's DisplayConfig sets the refresh rate. HDR works when the panel reports support for it.
- **Colour:** gamut profiles go through colord. Colour temperature uses GNOME Night Light, set through `gsettings`.
- **Shortcuts:** `install.sh` writes custom keybindings with `gsettings` and keeps your existing ones. If that fails, the app tries the XDG GlobalShortcuts portal.
- **Tray:** the app uses Qt's system tray icon. If your session has no tray, the main window opens instead. I could not verify from the code whether a tray extension is needed on GNOME, so check your session if no icon appears.
- **Window placement:** not available. GNOME places windows itself.

### wlroots compositors

Sway, Hyprland, river, labwc, Wayfire and similar compositors are detected by name or by their environment variables.

- **Screen:** `wlr-randr` sets the refresh rate. On Hyprland the app uses `hyprctl` instead.
- **No HDR, colour profile or Night Light control.** Gamut, colour temperature and Eyecare are not available.
- **Shortcuts:** the app does not register keys for you. Bind keys in your compositor config to the commands in the [command line reference](reference/cli.md), for example `ghelper-linux --show` and `ghelper-linux --mode next`.
- **Window placement:** not available. Your compositor places windows.

### Niri

- **Screen:** `niri msg` sets the refresh rate and turns the screen off.
- **Color:** color temperature and Eyecare work through `ghelper-gamma`, a small helper that `install.sh` builds when `make`, `gcc` and the Wayland client headers are present. The AppImage brings it prebuilt. Only one program can control the screen's gamma at a time, so close tools like `wlsunset` or `gammastep` first. There are no color profiles and no HDR.
- **Shortcuts:** bind keys in your Niri config to the commands in the [command line reference](reference/cli.md).
- **Window placement:** not available. Niri places windows.

### X11

- **Screen:** `xrandr` sets the refresh rate.
- **Colour:** gamut profiles go through colord and need a colour session agent such as gnome-settings-daemon, colord-kde or xiccd.
- **Keyboard backlight timeout:** uses XScreenSaver through `libXss`.
- **Ambient lighting:** the software Ambient lighting mode is listed for X11. See [Keyboard lighting](features/keyboard-lighting.md).
- **Shortcuts and window placement:** not handled. Bind keys in your window manager.

## Wayland and X11

KDE works on both. Window placement exists only through the KWin script, so it only applies to KDE.

On Wayland the app cannot position its own windows, which is why other Wayland desktops open windows wherever the compositor puts them. The global shortcut portal is a best-effort fallback and lives only while the app runs. It needs PyGObject and a desktop whose portal implements GlobalShortcuts.
