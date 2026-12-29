---
title: Uninstall
description: Remove G-Helper Linux and its system files, and delete your settings.
---

## Run the uninstaller

If you used the quick install:

```bash
curl -fsSL https://raw.githubusercontent.com/Bansaidnes/GHelper-Linux/main/get.sh | bash -s -- --uninstall
```

For an AppImage you installed by hand, run it with `--uninstall`, then delete the AppImage file:

```bash
~/Applications/GHelper-Linux-x86_64.AppImage --uninstall
rm ~/Applications/GHelper-Linux-x86_64.AppImage
```

For a git install, run the script from the folder you installed from:

```bash
bash install.sh --uninstall
```

Both ask for `sudo` to remove the system files.

### What it removes

| Removed | Path |
|---|---|
| Running app | Stops the running app (git or AppImage). |
| Private libraries | `~/.local/lib/ghelper-linux` (includes the idle helper). |
| Launcher | `~/.local/bin/ghelper-linux` |
| Menu entry | `~/.local/share/applications/ghelper-linux.desktop` |
| Icon | `~/.local/share/icons/hicolor/256x256/apps/ghelper-linux.png` |
| Autostart entry | `~/.config/autostart/ghelper-linux.desktop` |
| Charge limit unit | `~/.config/systemd/user/ghelper-linux-charge.service` (disabled first) |
| Speaker fix | `ghelper-linux-speakers.service`, `ghelper-linux-speakers-filter.service` (disabled first), `~/.config/wireplumber/wireplumber.conf.d/51-ghelper-linux-speakers.conf` and `~/.config/ghelper-linux/speakers-filter.conf`. WirePlumber restarts if the fix was on. |
| FPS logging | The MangoHud setup for Sober, if you turned it on, and `~/.local/state/ghelper-linux/mangohud`. |
| Root helper | `/usr/local/libexec/ghelper-linux-helper` |
| Polkit policy | `/usr/share/polkit-1/actions/org.ghelperlinux.helper.policy` |
| udev rules | `/etc/udev/rules.d/70-ghelper-linux-hotkeys.rules` and `70-ghelper-linux-hid.rules`, `70-ghelper-linux-igpu.rules`, `72-ghelper-linux-egpu.rules` |
| systemd units | `/etc/systemd/system/ghelper-linux-gpu.service` and `ghelper-linux-dgpu-on.service` (disabled first), and `ghelper-linux-xgm@.service` |
| Saved GPU clocks | `/var/lib/ghelper-linux`, the clock offsets and limit that are set again at boot. |
| KDE window rule | The overlay's window rule and the script that places the app's windows. |
| KDE shortcuts | The `Ctrl+Shift+F12` (open), `Ctrl+Shift+F5` (mode) and M4 entries in `kglobalshortcutsrc` (only when `kwriteconfig6` exists). |
| GNOME shortcuts | The custom keybindings the app added (their paths start with `ghelper-linux-`). Your own keybindings stay. |

It then reloads systemd and udev.

### What it keeps

- Your settings in the config folder. See below.
- The app's log, `~/.local/state/ghelper-linux/app.log`.
- MangoHud launch options you pasted into Steam games. Remove them in each game's Properties.
- The checkout folder you ran the script from, or the AppImage file. Delete it yourself if you no longer need it.
- Dependencies such as PySide6, `asusctl` or `cardwire`.

## Delete your settings

Settings live in one file, `config.json`, in the `ghelper-linux` folder of your config directory. That is `~/.config/ghelper-linux/` unless `XDG_CONFIG_HOME` is set, in which case it is `$XDG_CONFIG_HOME/ghelper-linux/`. The file holds your custom modes, fan curves, power limits and other choices. See [Config file](reference/config.md).

To delete it:

```bash
rm -r "${XDG_CONFIG_HOME:-$HOME/.config}/ghelper-linux"
```

## Removing the Arch package

If you installed with `makepkg`, remove it with pacman instead:

```bash
sudo pacman -R ghelper-linux
```

Your config folder is still kept. Delete it as shown above.
