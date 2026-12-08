---
title: AniMe Matrix and Slash
description: Drive the AniMe Matrix panel and the Slash light bar on supported ROG laptops.
---

G-Helper Linux controls the two LED displays that ASUS builds into some ROG lids. The AniMe Matrix is a dot-matrix panel on the lid. The Slash is a short light bar on the lid of newer models. A laptop has one or the other, never both. The matching panel appears on the main window only when the laptop has that device.

> [!NOTE]
> Only the Slash is tested on hardware (a GU605CW). The AniMe Matrix code is ported from G-Helper and checked against its packets in tests, but no AniMe laptop has run it. See [what is not ported](reference/not-ported.md).

![Slash window (simulated GU605CW)](shots/gu605cw-slash.png)

![AniMe Matrix window (simulated GA402)](shots/ga402_anime-matrix.png)

## Which models have which

| Device | Model names that match |
| --- | --- |
| AniMe Matrix | GA401, GA402, GU604V, G635, G615, G835, G815 |
| Slash | GA403, GU605, GA605 |
| Slash (long bar, 35 LEDs) | GA405, GU405, GU606, GX651 |

The Slash short bar has 7 LEDs. See [compatibility](hardware/compatibility.md) for the full model list.

## The main-window panel

Both devices use the same panel on the main window. It has three controls:

- A brightness list: Off, Dim, Medium, Bright.
- A running-mode list. For the AniMe Matrix these are Binary Banner, Rog Logo, Picture, Clock, Audio and Text. For the Slash they are the animation names listed [below](#slash).
- A button that opens the device window: **Picture / Gif** for the AniMe Matrix, **Slash** for the Slash.

Choosing Text on an AniMe Matrix also opens the Matrix window. On a Slash, the panel title shows a small level meter while the Audio mode runs.

You can also open the windows from the command line:

```bash
ghelper-linux --open matrix
ghelper-linux --open slash
```

## AniMe Matrix

### Connection

G-Helper Linux sends frames to the panel in one of two ways:

1. Through asusd, when the `xyz.ljones.Anime` D-Bus interface offers a `Write` method with the signature it expects.
2. Directly over the `hidraw` device (vendor `0b05`, product `193b`, report `0x5E`), which needs the [udev rule](reference/helper.md) that the installer adds.

Brightness, display on/off and the built-in animations use the `hidraw` device when it is available. Otherwise they use the asusd properties `Brightness`, `EnableDisplay` and `BuiltinsEnabled`. If neither path exists, the panel stays hidden.

### Panel sizes

The panel layout depends on the model name. A different layout would show a skewed picture, so check that your model is in this table.

| Model | Columns | Rows | LEDs |
| --- | --- | --- | --- |
| GA401 | 33 | 55 | 1245 |
| GA402 (default) | 34 | 61 | 1450 |
| GU604 | 39 | 92 | 1711 |
| G635, G615, G835, G815 | 34 | 68 | 810 |

If your model is not detected correctly, the config key `matrix_model` overrides the name used to pick the layout. See [Configuration](reference/config.md).

### Running modes

| Mode | What it does |
| --- | --- |
| Binary Banner, Rog Logo | Built-in animations stored in the panel. |
| Picture | Shows a picture or an animated GIF. |
| Clock | Shows the time and date, updated once a second. |
| Audio | Draws a live audio visualiser. |
| Text | Shows one or two lines of text. |

For the built-in modes, the panel also plays a sleep, shutdown and start-up animation. There is no window control for these. They are read from the config keys `matrix_sleep`, `matrix_shutdown` and `matrix_startup` (default `1`, meaning on).

### Matrix window

The window has four tabs: Picture, Clock, Audio and Text. A preview of the panel sits under the tabs. At the bottom are **Reset**, **Picture / Gif**, and two power options.

**Picture**

Pick a BMP, JPG, PNG or GIF file. A GIF plays as an animation using its own frame delay. Settings:

| Setting | Range or choices |
| --- | --- |
| Zoom | 10% to 200% |
| Scaling Quality | Default, Low, High, Bilinear, Bicubic, NearestNeighbor, HighQualityBilinear, HighQualityBicubic |
| Image Rotation | Straight or Diagonal |
| Contrast | 10% to 200% |
| Brightness | -100% to 100% |

Drag on the preview to move the picture. **Reset** returns zoom, contrast, brightness and position to their defaults.

**Clock**

Set a time format and a date format. The defaults are `HH:mm` and `yy.MM.dd`. These follow .NET custom format strings, as in Windows G-Helper. A format that is not valid is not saved. **Battery Level** shows the battery level in place of the date. **Rotate 180°** flips the clock. You can drag the clock on the preview.

**Audio**

Choose **Bars** or **Spectrogram**. The visualiser reads the system audio output through the shared audio capture that the app also uses for Slash audio.

**Text**

Two lines, each with its own font and size (8 to 30). **Running Text** scrolls the text. You can drag the lines on the preview. The font list is Default, Arial, Segoe UI, Consolas and Impact. On Linux, fontconfig substitutes an installed font for these names. The ASUS matrix font is used only if it is already installed. See [what is not ported](reference/not-ported.md).

**Power options**

- **Disable on battery** turns the panel off while the laptop runs on battery.
- **Disable on lid close** turns the panel off while the lid is closed.

## Slash

### Connection

The Slash uses two paths:

- **asusd** (`xyz.ljones.Slash`) handles the built-in animations, brightness, interval and the boot, sleep, low-battery, battery and lid flags.
- **hidraw** handles what asusd has no property for: custom frames for Static, Battery Level and Audio, the FX1 to FX3 and Dark modes, the sleep pattern, the battery level indicator and dim on low battery. It uses report `0x5D` on product `19b6`, or report `0x5E` on product `193b`.

If no readable `hidraw` node exists, the hidraw-only controls are hidden. Check the [udev rules](reference/helper.md) and your group membership if they are missing.

### Modes

The mode list on the main window has these entries, in this order:

- Built-in animations: Bounce, Slash, Loading, Bit Stream, Transmission, Flow, Flux, Phantom, Spectrum, Hazard, Interfacing, Ramp, Game Over, Start, Buzzer, Static.
- FX1, FX2, FX3.
- Software modes: Battery Level, Audio, Dark.

**Battery Level** draws the battery charge as a bar along the Slash and refreshes it every three minutes. If you set a charge limit, the bar is scaled so the limit shows as full. **Audio** moves the bar with the bass and treble of the system audio. **Dark** turns the animation off. **Static** shows a custom pattern if you set one, otherwise the built-in Static animation.

The custom pattern for Static is the config key `slash_custom`. It is a string of hex bytes joined by dashes, one byte per LED (7 bytes, or 35 on a long bar). For example:

```json
"slash_custom": "FF-80-40-20-40-80-FF"
```

There is no pattern editor. See [what is not ported](reference/not-ported.md). A mode called AudioSpectrum exists in the code but is not in the list. You can select it by setting `matrix_running` to `22` in the config.

### Brightness and interval

Brightness has four levels (Off, Dim, Medium, Bright). Off turns the Slash off. The interval slider in the Slash window runs from 0 to 5 seconds. At 0 the interval is off.

### Slash window

| Control | Effect |
| --- | --- |
| Disable on battery | Hides the Slash while on battery. |
| Disable on lid close | Hides the Slash while the lid is closed. |
| Interval | Slider from 0 (off) to 5 seconds, passed to the device with the animation. |
| Startup and shutdown animation | Plays the animation at power on and off. |
| Sleep animation | Plays an animation during sleep. |
| Sleep pattern list | System Default or Animation Pattern (the current mode). Needs hidraw. |
| Low battery alert | Turns the device's low-battery warning on or off. |
| Battery level indicator | Needs hidraw. |
| Dim on low battery | Dims the Slash to 10, 20, 30, 40, 50% or Always. Needs hidraw. |

### When settings are applied

The Slash is re-applied when the app starts (if you have saved a brightness before) and when the laptop resumes from sleep. The AniMe Matrix is re-applied the same way. In addition, it reacts to power-source and lid changes, but only if **Disable on battery** or **Disable on lid close** is set. On the first run, a Slash reads its brightness and mode from asusd. This stops the app from switching off a Slash you already use.

## Not available on Linux

A few Windows G-Helper details differ here, including the matrix font download and the Windows fonts in the Text tab. See [Not ported](reference/not-ported.md).
