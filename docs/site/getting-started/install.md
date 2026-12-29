---
title: Install
description: Download the AppImage, or install from a git checkout with install.sh. Requirements, package names per distribution, and what gets installed.
---

There are two ways to install G-Helper Linux:

- **The AppImage** (recommended): one file that brings its own Python and Qt. Nothing else to install, and it runs on distributions that don't package PySide6, such as Ubuntu 24.04.
- **From source**: a git checkout plus `install.sh`, using your distribution's Python packages. Use this if you want to follow `main` or change the code.

Either way, GPU modes need [cardwire](https://github.com/OpenGamingCollective/cardwire); the installer and the app install it where the distro has it. `asusctl` from [asus-linux.org](https://asus-linux.org) is recommended for the full feature set; the app also works without it, through the kernel's own interfaces. See [Backends](hardware/backends.md).

## Quick install

Run this in a terminal, as your normal user (not with `sudo`):

```bash
curl -fsSL https://raw.githubusercontent.com/Bansaidnes/GHelper-Linux/main/get.sh | bash
```

It downloads the latest AppImage to `~/Applications`, checks it against the release's SHA-256 checksum, adds the app to your menu and autostart, asks for your password once (through `sudo`) to install the root helper and udev rules, and starts the app. Run it again any time to update to the latest release. To remove everything:

```bash
curl -fsSL https://raw.githubusercontent.com/Bansaidnes/GHelper-Linux/main/get.sh | bash -s -- --uninstall
```

Set `GHELPER_DIR` to put the AppImage somewhere other than `~/Applications`. The script is [get.sh](https://github.com/Bansaidnes/GHelper-Linux/blob/main/get.sh) in the repository: read it first if you prefer.

The script needs curl (or wget), `sha256sum` and FUSE (`fusermount3` or `fusermount`), which desktop installs have.

## AppImage

The same AppImage, installed by hand:

1. Download `GHelper-Linux-x86_64.AppImage` from the [latest release](https://github.com/Bansaidnes/GHelper-Linux/releases/latest).
2. Move it somewhere it can stay, for example `~/Applications`. The menu entry and autostart point at this file, so don't delete it or move it later. If you do move it, start it once from the new place and it updates them.
3. Make it executable and start it:

```bash
mkdir -p ~/Applications
mv ~/Downloads/GHelper-Linux-x86_64.AppImage ~/Applications/
chmod +x ~/Applications/GHelper-Linux-x86_64.AppImage
~/Applications/GHelper-Linux-x86_64.AppImage
```

You can also double-click it in your file manager, after ticking "Allow executing file as program" in its properties.

On the first start the app:

1. Adds itself to your app menu and to autostart, sets up the charge-limit unit and the desktop shortcuts, and installs the keyboard backlight idle helper. These are the same user files that `install.sh` writes (see [What it installs](#what-it-installs)). The launcher `~/.local/bin/ghelper-linux` runs the AppImage. No password is needed.
2. Asks once to **finish setting up**. Fan curves, power limits, the battery charge limit, the ASUS keys and other settings that write to the hardware need the root helper, its polkit policy and the udev rules. Answer Yes and enter your password in the polkit dialog. If you answer No, the app still shows everything, but those settings can't be changed. It asks again with the next version, or you can install them from a terminal with `~/Applications/GHelper-Linux-x86_64.AppImage --setup-system`.

If you installed the udev rules for the first time, log out and in so the new device access applies.

### AppImage requirements

- An x86_64 distribution with glibc 2.35 or newer: Ubuntu 22.04 and newer, Debian 12 and newer, Fedora 36 and newer, and current Arch, openSUSE Tumbleweed and their derivatives.
- FUSE, which desktop installs have. Without it, run the AppImage with `--appimage-extract-and-run`.
- `pkexec` (polkit) and systemd, as for any install.

The AppImage includes PySide6, dbus-python, numpy and python-evdev. It does not include `ryzenadj` (AMD power limits) or MangoHud (Ally FPS limit): install those from your distribution if you need them.

The AppImage has no GLib main loop for Python, so the XDG GlobalShortcuts portal is not used. KDE and GNOME shortcuts work as usual through `kglobalaccel` and `gsettings`.

## Install from source

### Requirements

| | Needed | Notes |
|---|---|---|
| Required | Python 3 | |
| Required | PySide6 (Qt for Python 6) | The `QtWidgets` and `QtNetwork` modules. |
| Required | dbus-python | |
| Recommended | `asusctl` (the `asusd` daemon) | From [asus-linux.org](https://asus-linux.org). |
| Required for GPU modes | `cardwire` (the `cardwired` daemon) | Eco, Standard and Optimized. From [cardwire](https://github.com/OpenGamingCollective/cardwire); installed for you on CachyOS and on Fedora with Terra. |
| Optional | numpy | Faster audio analysis for audio-reactive lighting. |
| Optional | python-evdev | Used for hotkey decoding. |
| Optional | `ryzenadj` | AMD power limits and Curve Optimizer. |
| Optional | MangoHud | FPS limit on the ROG Ally. |
| Optional | `gcc`, `make` and the Wayland client headers | Build the keyboard backlight idle helper. |
| Optional | `pkexec` (polkit) | Needed for settings that write as root. |

Without the optional parts, the features that need them stay hidden or report an error. The app itself still runs.

### Install the dependencies

`install.sh` does not install packages for you. It checks for the Python modules and prints these hints for your package manager if something is missing.

#### Arch and derivatives (pacman)

```bash
sudo pacman -S pyside6 python-dbus
# optional
sudo pacman -S python-numpy python-evdev ryzenadj mangohud
```

#### Debian and Ubuntu (apt)

```bash
sudo apt install python3-pyside6.qtwidgets python3-pyside6.qtnetwork python3-dbus
# optional
sudo apt install python3-numpy python3-evdev mangohud
```

`ryzenadj` has no package in this list. Build it from [github.com/FlyGoat/RyzenAdj](https://github.com/FlyGoat/RyzenAdj).

These packages exist in Debian 13 and Ubuntu 26.04, where the test suite passes with them. Ubuntu 24.04 and older, and Debian 12, don't package PySide6: use the [AppImage](#appimage) there.

#### Fedora (dnf)

```bash
sudo dnf install python3-pyside6 python3-dbus
# optional
sudo dnf install python3-numpy python3-evdev mangohud
```

Get `ryzenadj` from [github.com/FlyGoat/RyzenAdj](https://github.com/FlyGoat/RyzenAdj).

#### openSUSE (zypper)

```bash
sudo zypper install python3-pyside6 python3-dbus-python
# optional
sudo zypper install python3-numpy python3-evdev MangoHud
```

Get `ryzenadj` from [github.com/FlyGoat/RyzenAdj](https://github.com/FlyGoat/RyzenAdj).

#### Other distributions

Install PySide6 and dbus-python with pip, and numpy, evdev, `ryzenadj` and MangoHud if you want them:

```bash
pip install --user PySide6 dbus-python
```

Install `cardwire` (required for GPU modes) and `asusctl` separately. See [Linux distributions and desktops](hardware/linux.md).

### Run install.sh

Clone or download the repository, then run the script from its folder as your normal user:

```bash
git clone https://github.com/Bansaidnes/GHelper-Linux.git
cd GHelper-Linux
bash install.sh
```

The script asks for `sudo` once, for the system files. To remove everything, see [Uninstall](getting-started/uninstall.md).

To update, click the red **Download Update** label in the app when a new release is out (see [Updating](#updating)), or run `git pull` and `bash install.sh` again yourself.

> [!NOTE]
> `install.sh` keeps using the checkout. The launcher it writes points at the folder you ran the script from, so do not move or delete that folder after installing.

#### What it installs

Files in your home directory:

| File | Purpose |
|---|---|
| `~/.local/bin/ghelper-linux` | Launcher. Sets `PYTHONPATH` to the checkout and runs `python3 -m ghelper_linux`. For the AppImage, it runs the AppImage file. |
| `~/.local/share/applications/ghelper-linux.desktop` | The app menu entry. |
| `~/.local/share/icons/hicolor/256x256/apps/ghelper-linux.png` | The app icon, rendered from the bundled icon. |
| `~/.config/autostart/ghelper-linux.desktop` | Starts the app in the tray at login (`ghelper-linux --tray`). |
| `~/.config/systemd/user/ghelper-linux-charge.service` | User unit, enabled by the script. It runs `ghelper-linux --charge` at login to re-apply your saved charge limit. |
| `~/.local/lib/ghelper-linux/ghelper-gamma` | Color temperature helper for Niri. Built and shipped the same way as `ghelper-idle`. |
| `~/.local/lib/ghelper-linux/ghelper-idle` | Keyboard backlight idle helper. Built only if `make`, `gcc` and the Wayland client headers are present. The AppImage brings it prebuilt. |

On KDE (when `kwriteconfig6` exists) the script also registers global shortcuts. See [First launch](getting-started/first-launch.md#default-shortcuts).

Files outside your home directory, installed with `sudo`:

| File | Purpose |
|---|---|
| `/usr/local/libexec/ghelper-linux-helper` | The root helper. It writes to an allowlist of sysfs paths and runs NVIDIA and `ryzenadj` actions. See [Root helper](reference/helper.md). |
| `/usr/share/polkit-1/actions/org.ghelperlinux.helper.policy` | The polkit policy for the helper. |
| `/etc/udev/rules.d/70-ghelper-linux-hotkeys.rules` | Lets you read the `Asus WMI hotkeys` input device. |
| `/etc/udev/rules.d/70-ghelper-linux-hid.rules` | Lets you talk to ASUS HID devices (vendor `0b05`) such as keyboards, AniMe Matrix, Slash, Ally controller and mice. |
| `/etc/systemd/system/ghelper-linux-gpu.service` | Enabled system unit. It restores saved NVIDIA clock offsets and limits at boot and after suspend or hibernate. It does nothing without an NVIDIA GPU. |
| `/etc/systemd/system/ghelper-linux-dgpu-on.service` | Enabled system unit. At boot it powers the NVIDIA GPU back on if Windows was shut down in Eco. Otherwise it does nothing. |

The script then reloads systemd and udev. If you installed the udev rules for the first time, log out and in so the new device access applies.

#### Partial runs

| Command | What it does |
|---|---|
| `bash install.sh --user` | Only the files in your home directory. Needs no root. |
| `bash install.sh --system` | Only the system files. Run it with `sudo`, or as root (the in-app updater runs it through `pkexec`). |

## Updating

When a newer release is on GitHub, the version label at the bottom of the main window turns red and reads **Download Update**. Click it, or answer Yes when the app asks.

**AppImage:** the app downloads the new AppImage from the release, checks its size and SHA-256 checksum against GitHub's release data, replaces the old file with it, and restarts. If the new version brings a newer root helper or udev rules, it asks for your password once to install them. The folder that holds the AppImage must be writable by you.

**Git checkout:** the app:

1. Fetches the release from GitHub with `git` and fast-forwards your checkout to its tag. It never merges, rebases or throws away anything.
2. Runs `install.sh --user` to refresh the launcher, menu entry and idle helper.
3. Runs `install.sh --system` through `pkexec` only if the release changed the root helper, the polkit policy, the udev rules or the GPU unit. You see the polkit password dialog then, and not otherwise.
4. Restarts itself.

A git install refuses to update, and offers the releases page instead, when:

- the checkout has changes that are not committed, or
- the checkout has commits that are not in the release (for example your own branch). Update it with `git` yourself.

If you installed the Arch package, update it with your package manager instead. The app tells you so.

The AppImage and git installs also check the system files at each start. When the helper, polkit policy, udev rules or GPU unit are missing or older than the app's own copies (for example after a manual `git pull` without `install.sh`), the app offers to install them, once per version.

## Arch package

For Arch and derivatives (CachyOS, EndeavourOS, Manjaro), an Arch package is in `packaging/aur` in the repository. It isn't on the AUR yet: the AUR has paused new account sign-ups. Until it is, build it from the repository:

```bash
git clone https://github.com/Bansaidnes/GHelper-Linux.git
cd GHelper-Linux/packaging/aur
makepkg -si
```

The package downloads the source for the version in the `PKGBUILD` (currently 0.6.3), installs the Python package system-wide, and puts the root helper at `/usr/lib/ghelper-linux/ghelper-linux-helper`. pacman then owns the system files, so the app doesn't offer to install them, and it doesn't update itself: its update notice says to use your package manager.

It depends on `python`, `pyside6`, `python-dbus`, `python-gobject`, `polkit` and `wayland`. Optional: `asusctl`, `cardwire` (GPU modes on laptops with an NVIDIA GPU), `pciutils`, `python-numpy`, `python-evdev`, `ryzenadj`, `mangohud`, `nvidia-utils` and `lsp-plugins-lv2`.

Arch packages don't enable services by themselves, so after installing, the package prints what's left:

- On laptops with an NVIDIA GPU, install `cardwire`, then run `sudo /usr/lib/ghelper-linux/ghelper-linux-helper use-cardwire`. This stops supergfxd for good and enables cardwired.
- `sudo systemctl enable ghelper-linux-gpu.service` restores NVIDIA clock offsets at boot and after sleep.
- `sudo systemctl enable ghelper-linux-dgpu-on.service` powers the NVIDIA GPU back on at boot after a shutdown in Eco on Windows.
- `systemctl --user enable ghelper-linux-charge.service` keeps the charge limit after a reboot.
- Log out and back in so the keyboard and HID rules apply.

To update, run `git pull` in the repository, then `makepkg -si` again in `packaging/aur`. Remove it with `sudo pacman -R ghelper-linux`.

## Run from a git checkout

You can run the app without installing anything. Install the required Python packages first, then from the checkout:

```bash
python3 -m ghelper_linux
```

Writes that need root go through the helper. Without `install.sh` (or the package) the helper is missing and those settings report "Root helper not installed". Settings that asusd handles, or that your user can already write, still work. Hotkeys and HID devices also need the udev rules.

You can see how another model would look without any hardware by running a simulated fixture. See [Compatibility](hardware/compatibility.md#check-your-model).
