---
title: Keyboard lighting
description: Aura modes, colours, per-key editing, power states, software effects and backlight timeout for the laptop keyboard.
---

The **Laptop Keyboard** panel in the main window sets the Aura lighting mode and colours. The **Backlight** section of the Extra window sets brightness, animation speed, power states and the timeout.

![Main window](shots/gu605cw-settings.png)

![Extra window](shots/gu605cw-extra.png)

Only the GU605CW was available for development, and it was only read, not written to. Lighting writes are checked against upstream's byte sequences and test fixtures. Treat everything on this page except the basic mode and colour controls under asusd as untested on hardware.

## How the app talks to the keyboard

G-Helper Linux picks the first transport that works:

| Order | Transport | Used when |
|---|---|---|
| 1 | asusd Aura (D-Bus) | asusd is running and has an Aura device. |
| 2 | Kernel `kbd_rgb_mode` and `kbd_rgb_state` | TUF, Vivobook, Zenbook and ProArt keyboards that expose these files, and asusd is not providing the device. |
| 3 | hidraw (the Aura 0x5D protocol) | asusd is not running, and a supported ASUS Aura device is found. |

hidraw is skipped while asusd runs, because two writers would fight over the keyboard. See [Backends](hardware/backends.md).

If the keyboard has only a brightness LED and no RGB control, the app can set the brightness only.

## Modes

Choose a mode in the drop-down list. The list contains only the modes your keyboard supports. With asusd, the hardware effects are the ones asusd reports for the device.

| Group | Modes | Notes |
|---|---|---|
| All RGB keyboards | Static, Breathe, Color Cycle, Strobe | |
| Multi-zone and per-key keyboards | Rainbow | |
| Per-key keyboards | Star, Rain, Highlight, Laser, Ripple, Comet, Flash | Under asusd, a keyboard counts as per-key when asusd reports one of these effects. |
| White-only keyboards | Static, Breathe, Strobe | A single white colour. |
| Software effects | Heatmap, GPU Mode, Battery, Audio Spectrum, Audio Pulse, Ambient | See below. Needs a direct colour path. |
| Software effects, multi-zone and per-key | Gradient, Zone Test, Custom | Custom also appears when you force a key layout with `aura_layout`. |

A keyboard whose firmware does not take direct colours does not offer Custom. On the ROG Ally only the hardware modes and Battery are offered.

> [!NOTE]
> Which group your keyboard falls into depends on what asusd reports. On the GU605CW, a single-zone keyboard under asusd, the per-key and multi-zone modes are not offered.

### Cycling modes

Cycle through the modes your keyboard has with the Aura key binding (FN+F4 by default) or from the command line:

```bash
ghelper-linux --aura next
ghelper-linux --aura prev
```

## Colours and speed

- The **Color** button opens a colour picker for colour 1. The swatch shows the current colour.
- Breathe and Gradient use a second colour on keyboards that are not TUF-style. The swatch for colour 2 is next to colour 1. Click it to change colour 2.
- **Animation Speed** (Extra, Backlight) is Slow, Normal or Fast. It is not shown for white-only keyboards.
- On a white-only keyboard the Color button is hidden.

The mode, colours and speed are stored in the app's config. On the first run with asusd, the app imports asusd's current mode, colours and speed, so the keyboard does not change.

## Brightness

Brightness has levels 0 to 3: Off, Low, Medium and High. Set it with the slider in Extra, or step it with the keyboard brightness keys or from the command line:

```bash
ghelper-linux --kbd up
ghelper-linux --kbd down
```

The app remembers one brightness for AC and one for battery. When the power source changes, it applies the remembered value.

If you set the brightness to Off, software modes stop updating until you turn it back on.

## Power states

The check boxes in Extra under Backlight decide when the lighting is on. This section appears when the backend can set power states, for example asusd with power zones.

| Box | Meaning |
|---|---|
| Awake | Lit while the system runs. |
| Boot/Shutdown | Lit during boot and shutdown. This single box sets both. |
| Sleep | Lit while the system sleeps. |
| Battery | Keep the zone lit on battery. Shown only on models with backlight zones (Strix and Z13 families). |

Columns for **Logo**, **Lightbar** and **Lid** appear only when the keyboard reports those zones. The values are stored in the config as `keyboard_awake`, `keyboard_boot`, `keyboard_sleep` and `keyboard_shutdown`, with a suffix for each extra zone. On the first run with asusd the app seeds the boxes from asusd's current state.

On TUF-style keyboards the app writes the same flags to the kernel's `kbd_rgb_state`.

## Per-key colours (Custom)

In Custom mode the **Color** button opens the per-key editor instead of the colour picker. The editor shows the keyboard layout.

![Per-key editor](shots/gu605cw-aura_keys.png)

- **Color** sets the paint colour. The row of 14 swatches next to it picks a colour in one click.
- Click a key to paint it. The change is written to the keyboard after a short delay.
- **Fill All** paints every key with the paint colour.
- Keys that share one legend, such as Space, are merged into one button.

Colours are stored in the config under `aura_keys`. Multi-zone keyboards edit zones instead of single keys.

If you force a layout with the `aura_layout` config key, a layout drop-down appears. Choose "(auto)" to go back to automatic detection. ISO layouts cannot be detected under asusd, so force the layout with `aura_layout` if your key positions are wrong.

> [!NOTE]
> The editor was tested against a per-key test fixture only. The GU605CW has no Custom mode.

## Software effects

Software effects are drawn by the app, so G-Helper Linux must keep running. Each one sends colours to the keyboard at an interval.

| Mode | What it shows | Update interval |
|---|---|---|
| Heatmap | CPU temperature as a colour: blue at 20 °C, green at 40 °C, yellow at 65 °C, red at 90 °C, with blends in between. | 2 s |
| GPU Mode | The GPU mode: Eco green, Standard and Optimized yellow, Ultimate red. | When the GPU mode changes |
| Battery | Battery level: red below 20 %, yellow at 60 %, green at 100 %, with blends in between. | 30 s |
| Audio Spectrum | Audio level as colour. Multi-zone keyboards show eight frequency bands, others a single colour. | About 20 per second |
| Audio Pulse | Brightness of colour 1 follows the audio level. | About 20 per second |
| Ambient | Colours of your screen. X11 only. | `aura_refresh` ms, default 100 on multi-zone and per-key keyboards, 300 on others |
| Gradient | A fixed gradient from colour 2 to colour 1 across the zones. | Applied once |
| Zone Test | A fixed set of eight colours, one per zone. | Applied once |

The Heatmap and GPU Mode colours and temperature thresholds can be changed with config keys (`temp_freeze`, `temp_cold`, `temp_warm`, `temp_hot`, `color_freeze`, `color_cold`, `color_warm`, `color_hot`, `color_eco`, `color_standard`, `color_ultimate`). See the [configuration reference](reference/config.md).

### Audio modes

The audio modes capture the default output's monitor with `parec`, which comes with PipeWire's PulseAudio layer or with PulseAudio. If `parec` is missing, the app logs a warning and the effect stays off. `numpy` is optional. Without it the app uses a coarser calculation.

### Ambient mode

Ambient mode grabs part of the screen several times a second. This works only on X11. On Wayland the mode is hidden, because there is no portable way to capture the screen without a prompt and a PipeWire consumer. The panel shows "Ambient mode may increase resource usage" while the mode is active.

## Backlight timeout and idle

The Extra window has two timeout fields: one for AC and one for battery, in seconds. Zero means Off. When you have not touched the keyboard or mouse for that long, the backlight turns off. It turns on again when you use the input devices.

The timeout needs a way to detect idle time. On KDE and wlroots compositors the app uses a small helper (`ghelper-idle`) that `install.sh` builds. GNOME uses Mutter's idle monitor and X11 uses the XScreenSaver extension. If none of these is available, the timeout fields are hidden.

Other automatic behaviour:

- **Lid.** The backlight turns off when you close the lid and returns to its earlier level when you open it.
- **Ambient light sensor.** If your laptop has an ambient light sensor, an **Ambient light sensor** check box appears in Extra. When it is on, the app sets the backlight from the room light: brighter in the dark, off in a bright room. It never goes above the brightness you set. The light level for "bright" is the `backlight_ambient_lux` key.
- **After sleep.** The lighting mode is applied again after resume.

## Z13 rear light

Laptops with a rear light (the Z13) get a **Rear Light** panel with a mode (Static, Breathe, Color Cycle, Rainbow, Strobe) and a colour. It is untested on hardware.

## Not available on Linux

- Ambient mode on Wayland.
- Windows Dynamic Lighting effects. The few models that depend on them get a reduced mode list that is untested.
- The LED status indicators, because the kernel has no interface for them.
- Sending the app-driven modes (Heatmap, Audio and so on) to ASUS mice and headsets. The keyboard's own modes, color and speed do sync: see [Peripherals](features/peripherals.md).
- The `AsusLampArray` direct-colour path while asusd runs. Under asusd, software modes use raw direct addressing instead.
- Probing the keyboard under asusd. The app takes the family from asusd's reported modes and zones.

See [Not ported](reference/not-ported.md) for the details.
