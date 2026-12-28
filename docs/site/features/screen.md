---
title: Screen
description: Refresh rate, Overdrive, MiniLED, FHD/UHD, HDR, colour profiles, colour temperature and Eyecare.
---

The Screen panel and the Visual Mode panel in the main window control the built-in display. Which controls you see depends on your laptop and on your desktop. Controls that the laptop or desktop does not support are hidden, not grayed out.

## What works on which desktop

| Desktop | Refresh rate | HDR | Colour profiles and Eyecare |
|---|---|---|---|
| KDE Plasma | `kscreen-doctor` | On panels that report HDR support | ICC profile through `kscreen-doctor` (Plasma 6.4 or later), Night Light for Eyecare |
| GNOME | Mutter | On panels with an HDR colour mode (GNOME 48 or later) | `colord` profiles, GNOME Night Light for Eyecare |
| Sway, Hyprland and other wlroots | `wlr-randr` or `hyprctl` | No | No |
| Niri | `niri msg` | No | Color temperature and Eyecare through a small helper (`ghelper-gamma`), no color profiles |
| X11 | `xrandr` | No | `colord`, if a colour session agent runs |

Overdrive, MiniLED and FHD/UHD are firmware switches. They work on every desktop. See [Backends](hardware/backends.md) for how the firmware attributes are reached.

## Refresh rate

The panel offers three buttons: **Auto**, a low rate and a high rate. The buttons show the rates your panel offers. They are shown only when the panel has more than one rate at its current resolution.

| Button | Effect |
|---|---|
| Low rate | Sets the lowest rate. Turns Overdrive off. |
| High rate | Sets the highest rate. Turns Overdrive on, with "+ OD" on the label. |
| Auto | Uses the low rate on battery and the high rate on AC. Overdrive follows the same rule. |

Auto is a stored setting. While it is on, the app switches the rate and Overdrive when you plug in or unplug the charger. It also re-applies after sleep and at start-up. The title of the panel shows the current rate, for example `Screen: 120Hz + Overdrive`.

To use rates other than the panel's lowest and highest, set `min_rate` and `max_rate` in the config. Each is snapped to the nearest rate the panel offers. See the [configuration reference](reference/config.md).

From the command line:

```bash
ghelper-linux --refresh auto
ghelper-linux --refresh low
ghelper-linux --refresh high
ghelper-linux --refresh toggle
```

On X11 the rate is set with `xrandr --rate`, so the panel must expose the rate as an xrandr mode.

## Overdrive

Overdrive is the panel's `panel_overdrive` firmware attribute. The refresh buttons control it as described above. If you want the app to leave it off, turn on **Disable screen overdrive** in Extra. That setting switches Overdrive off and keeps it off. Some models are marked as having no overdrive and never use it.

## MiniLED

On laptops with a MiniLED panel, the fourth cell of the Screen panel has a MiniLED button. The button shows the current mode. The kernel numbering is:

| Value | Name |
|---|---|
| 0 | One Zone |
| 1 | Multi Zone |
| 2 | Multi Zone Strong |

Panels with two states switch between One Zone and Multi Zone, and the button reads "Multi Zone". Panels with three states cycle Multi Zone Strong, One Zone, Multi Zone, and back. When HDR is on, the button shows the strong mode and is disabled. Extra has a MiniLED drop-down with the same values. On some models the app re-applies the saved MiniLED mode after boot, unless HDR is on.

> [!NOTE]
> MiniLED control is untested on hardware.

## FHD and UHD

Laptops with a resolution switch show an **FHD** or **UHD** button. It reads the `panel_hd_mode` firmware attribute. Pressing it asks for a reboot, writes the new value, and starts `systemctl reboot`. Declining the question changes nothing. FHD/UHD is untested on hardware.

## HDR

The **HDR** button turns HDR on for the laptop panel through the desktop. It is shown only when the desktop reports that the panel supports HDR. The GU605CW panel reports that it does not support HDR on KDE, so the button is hidden there.

While HDR is on, the visual mode controls are hidden and the message "Visual Modes are not available when HDR is active" is shown. Changes to the visual mode are skipped until HDR is off. The HDR toggle on KDE and GNOME is untested on hardware.

## Visual modes, gamut and colour temperature

The Visual Mode panel has three drop-down lists. On Windows, G-Helper drives ASUS Splendid. On Linux the app generates ICC profiles from the panel's own colour primaries in its EDID and loads them through the desktop. Nothing is downloaded.

| List | Choices |
|---|---|
| Visual mode | Default, Vivid, Eyecare, Disabled. |
| Colour temperature | Warmest, Warmer, Warm, Neutral, Cold, Colder, Coldest. |
| Gamut | Native, sRGB, DCIP3. Only the gamuts the panel can show are listed. |

What the modes do:

- **Default** applies your gamut and colour temperature.
- **Vivid** uses the panel's full native gamut. The gamut list is disabled. On KDE Plasma it turns color management off (Wide Color Gamut and the color profile), and switching to another mode puts your settings back. If color management was already off, Vivid looks the same as Default.
- **Eyecare** sets a warm white of 4500 K, through the desktop's Night Light where it has one. The colour temperature list is disabled.
- **Disabled** removes the profile and any colour change. Both other lists are disabled.

On Vivobook, Zenbook and ProArt models the visual mode list is Default, Vivid, Manual and Eyecare. Manual uses the colour temperature list.

### Colour temperature

Colour temperature is applied as a white point in the display profile. The steps map to these approximate values:

| Step | Kelvin |
|---|---|
| Warmest | 3500 |
| Warmer | 4300 |
| Warm | 5200 |
| Neutral | 6500 |
| Cold | 7800 |
| Colder | 8800 |
| Coldest | 9800 |

Neutral applies no change.

### Gamut

Native is always listed. sRGB is listed only when the panel is clearly wider than sRGB, and DCIP3 only when it also covers most of DCI-P3. If the panel has no usable colour data in its EDID, or the desktop cannot load a profile, only Native is offered and the list is hidden.

A gamut profile only changes colours for colour-managed applications and, on KDE, for the whole desktop. KWin on Plasma 6.4 or later applies the profile to the desktop.

KWin ignores an ICC profile while **Wide Color Gamut** is on for the display: it uses the panel's EDID colours instead. So on KDE the app turns Wide Color Gamut off while one of its profiles is active, and turns it back on when you choose Disabled (or go back to the defaults), if it was on before. The profile describes the panel's real gamut, so colours stay accurate with Wide Color Gamut off. GNOME applies the colour temperature and exposes the profile to colour-managed applications, but does not convert untagged sRGB content.

### Eyecare and Night Light

Where the desktop has a Night Light, Eyecare uses it as an always-on filter at 4500 K. This works on KDE and GNOME. The app remembers your earlier Night Light settings and puts them back when you leave Eyecare. Where there is no Night Light, Eyecare uses a warm colour profile instead. On Niri both color temperature and Eyecare go through `ghelper-gamma`, and stop when the app quits.

### Where profiles are stored

Generated profiles are written to `~/.local/share/ghelper-linux/icc` (or under `XDG_DATA_HOME`). The app keeps the four most recent ones. Choices are stored in the config, and are re-applied at start-up and after sleep. If everything is at its default, nothing is applied.

You can step through the visual modes with the Visual Mode key binding (Fn+V on models that have it). Bindings are set in Extra.

The panel is hidden when the config key `hide_visual` is set, or when the desktop cannot load a profile or use a Night Light.

> [!NOTE]
> On KDE the profiles load into KWin 6.8 on the development machine (GU605CW). The colord path for GNOME and X11 was tested against a mocked bus only, so treat colour on GNOME and X11 as untested on hardware.

## Optimal display brightness

Extra has an **Optimal display brightness** drop-down for laptops that have the `screen_auto_brightness` firmware attribute. Choices are Off, On always and On battery. With On battery, the app turns the switch on when you unplug the charger and off when you plug it in. The saved value is re-applied at start-up and after sleep. This feature is untested on hardware.

## Not available on Linux

These parts of the Windows screen features have no Linux interface:

- ASUS Splendid presets Racing, Scenery, RTS/RPG, FPS, Cinema and E-Reading.
- Downloading the ASUS colour profile packs.
- The flicker-free dimming slider on OLED models.
- ELMB on G835 models.
- The HDR control button of the firmware.
- HDR on Niri, wlroots compositors and X11.

See [Not ported](reference/not-ported.md) for the reasons.
