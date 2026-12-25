---
title: Overlay, tray and updates
description: The hardware overlay, the tray icon and menu, autostart, and the Updates window.
---

## Hardware overlay

The overlay is a small always-on-top window that shows live readings, in the style of the G-Helper overlay on Windows. It does not take focus and mouse clicks pass through it.

### What it shows

The overlay reads from `/proc`, `/sys` and the GPU driver. It needs no root rights. The blocks you can show are:

| Block | Content |
| --- | --- |
| FPS | From MangoHud, in games set up for it (see [FPS from MangoHud](#fps-from-mangohud)). Other games show `--`. |
| Temperatures | CPU and GPU temperature. |
| Fan | CPU and GPU fan speed in RPM. |
| Chart | A 60-sample history of CPU and GPU power. |
| Power | CPU and GPU power. CPU package power is shown only if the system lets you read it, which it usually does not (RAPL is root-only). |
| Load | CPU and GPU usage as bars. |
| RAM | System memory and GPU memory (VRAM). |
| Clocks | CPU and GPU clocks. |
| Labels | Short CPU and GPU names. |
| Inline | A compact layout. |
| Battery | Battery state. This box has three states: always, only on battery, never. |

The window refreshes once a second.

### Modes

There are four modes: **Light**, **Default**, **Full** and **Complete**. Each mode keeps its own set of blocks. The defaults:

| Block | Light | Default | Full | Complete |
| --- | --- | --- | --- | --- |
| Fan and Chart | off | on | on | on |
| Load | off | off | on | on |
| RAM and Clocks | off | off | off | on |
| Battery | never | only on battery | only on battery | only on battery |

FPS, Temperatures and Power are on in all four modes. Labels and Inline are off in all four.

### Turning it on

There are four ways:

- The **Overlay** toggle in the title of the keyboard section of the main window. Right-click it to open the overlay settings.
- The **Overlay** entry in the tray menu.
- The **Overlay** checkbox in the overlay settings window.
- The command line:

```bash
ghelper-linux --overlay on
ghelper-linux --overlay off
ghelper-linux --overlay toggle
```

The state is saved as `overlay` in the config, so the overlay returns the next time the app starts.

### Overlay window

![Overlay settings window](shots/gu605cw-overlay.png)

| Control | Effect |
| --- | --- |
| Overlay | Turns the overlay on or off. |
| Overlay only in games | Shows the overlay only while a game is running. |
| Light, Default, Full, Complete | Selects the mode you edit and show. |
| Block checkboxes | Choose which blocks the selected mode shows. |
| Size | 35% to 300%. |
| Transparency | The opacity of the background, 0 to 100%. |
| CPU Color, GPU Color | Colors of the CPU and GPU readings. Defaults are `3CDCFF` and `00FF50`. |
| Reset | Restores the block choices, size, transparency and colors. |
| Position | Top left, Top right, Bottom left or Bottom right. |

"Overlay only in games" cannot look at the focused window on Wayland. It checks for a running `gamescope`, `wineserver`, `wine64-preloader`, `wine-preloader` or Steam `reaper` process of your user instead.

### Placement

### FPS from MangoHud

Only something running inside a game can count its frames, so the FPS counter comes from [MangoHud](https://github.com/flightlessmango/MangoHud). Games run it with G-Helper's MangoHud config (`~/.local/state/ghelper-linux/mangohud/ghelper.conf`), which makes its display invisible and logs each frame's time 20 times a second. The overlay shows the average FPS over the last 1.5 seconds. Logs are deleted 5 minutes after the game closes. Overlay → **FPS setup** shows what to do:

- **Steam games:** paste the launch option it shows into the game's Properties → Launch Options. If the game already has launch options, put them in front of `%command%`.
- **Sober (Roblox):** **Set up Sober** installs the MangoHud Vulkan layer for Flatpak from Flathub and turns it on for Sober only (`flatpak override --user`). **Remove from Sober** turns it off again. Restart Sober afterwards.

Your own MangoHud settings aren't changed: games started this way read only G-Helper's config file, not yours. G-Helper keeps that file up to date, so the launch option never needs pasting again.

The overlay sits in one of four corners, 10 pixels from the edge. It cannot be dragged. On KDE Wayland a KWin script places it and keeps it on top, and a KWin window rule ("G-Helper Linux: hardware overlay above fullscreen games", in System Settings → Window Rules) keeps it above fullscreen games too. On other compositors only the Qt window hints apply, so the overlay may not stay on top or sit in the right place. See [Not ported](reference/not-ported.md).

## Tray icon

When the app runs, it puts an icon in the system tray. The icon follows your GPU mode: Eco, Standard or Ultimate. The tooltip shows the performance mode and GPU mode, then the CPU and GPU temperature and fan speed, then the battery. While the window is hidden, the GPU temperature is read once a minute, and not at all on battery, so the GPU can sleep.

A left click on the icon shows or hides the main window. The right-click menu has these rows:

| Row | What it does |
| --- | --- |
| Performance Mode | A list of your modes. The current one is checked. |
| GPU Mode | Eco, Standard, Ultimate and Optimized, only for the modes your laptop has. |
| B/W tray icon | Uses a black-and-white icon set. |
| Tray icon follows performance mode | Colors the icon by performance mode instead of GPU mode. |
| Overlay | Turns the overlay on or off. |
| Overlay only in games | Enabled only while the overlay is on. |
| Open G-Helper | Opens the main window. |
| Quit | Stops the app. |

If the desktop offers no system tray, the app opens the main window at start instead. GNOME shows no tray icons by default. See [Troubleshooting](troubleshooting/common-issues.md).

## Run on startup

The **Run on Startup** box on the main window adds or removes an XDG autostart file, `~/.config/autostart/ghelper-linux.desktop`. It starts the app in the tray with `ghelper-linux --tray`. The installer creates this file already.

The box also enables or disables the `ghelper-linux-charge.service` user unit, if the installer put it there. See [Battery](features/battery.md).

## Updates window

Open it with the **Updates** button at the bottom of the main window, or:

```bash
ghelper-linux --open updates
```

![Updates window](shots/gu605cw-updates.png)

Nothing is downloaded or installed from this window. It only reads version information and links to the pages.

### BIOS

The BIOS table comes from the ASUS ROG support API, for your model name and BIOS number. The app reads both from the DMI data. Each row shows a title, version and date. A symbol shows the status:

| Status | Meaning |
| --- | --- |
| Updated | The installed BIOS matches the newest version. |
| Update Available | A newer BIOS exists. |
| Can't check local version | The app cannot compare, for example for MCU and firmware entries. |

Click a version to open its download page. The refresh button loads the list again. If the first request returns an empty list, the app retries once. The window title shows your model and BIOS number. The header shows `New updates: N` or `No new updates`.

### Drivers and Software

On Linux this table lists what is installed, not what ASUS offers for Windows. It can contain:

- The Linux kernel
- The NVIDIA driver, or the amdgpu driver
- `linux-firmware` (from pacman, rpm or dpkg)
- `asusctl` and `cardwire`
- G-Helper Linux itself

Only G-Helper Linux is compared with a newer version, using the latest GitHub release. The other rows show the installed version.

### Serial number

The **Serial** field is read from the DMI data, which only root can read on most systems. Click the field to read it through the [root helper](reference/helper.md). In an active desktop session this does not ask for a password.

## App update check

The version label at the bottom of the main window shows `Version: 0.6.1`. When a newer release exists on GitHub (`Bansaidnes/GHelper-Linux`), it changes to `Download Update: old → new` and the app asks once: **Update now**, **Later** (asks again the next time the app starts) or **Skip this version**.

Clicking the red label updates the app in place and restarts it: the AppImage downloads the new AppImage and replaces itself, and a git checkout installed with `install.sh` moves to the release tag. See [Updating](getting-started/install.md#updating) for what it does and when it refuses. A packaged install is updated with your package manager. While no update is waiting, clicking the label opens the releases page.

**Check for Updates**, at the bottom left of the main window, asks GitHub right away. If there is a newer release it updates as above (even one you skipped); otherwise it says you have the latest version, or why it couldn't check.

On its own, the app asks GitHub at most about once an hour: when the main window opens, and hourly from the tray. A newer version shows a desktop notification once. To turn the check off, set `skip_updates` to `1` in the config. See [Configuration](reference/config.md).
