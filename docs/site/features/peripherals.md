---
title: ASUS mice and headsets
description: Settings for ASUS ROG and TUF mice (OMNI receiver, DPI, polling, lighting, buttons) and ASUS headsets.
---

G-Helper Linux can configure ASUS gaming mice that are connected to your laptop. It uses the same protocol as Windows G-Helper, over the `hidraw` device of the mouse. It does not depend on libratbag.

![Mouse window (simulated device on a GU605CW fixture)](shots/gu605cw_mice-mouse.png)

> [!WARNING]
> No ASUS mouse was available during development. The code is checked against the byte sequences of Windows G-Helper and a simulated mouse firmware in tests. The screenshot shows the simulated device. Treat every mouse feature as untested on hardware. See [Not ported](reference/not-ported.md).

## Supported mice

The code has 63 mouse models, with wired and wireless variants counted separately. They include:

- ROG Chakram, Chakram X, Chakram Core
- ROG Gladius II (Origin, Core, Wireless) and Gladius III (Aimpoint, Eva 2)
- ROG Keris (Wireless, Aimpoint, EVA Edition) and Keris II (Ace, Origin, Origin KJP)
- ROG Harpe Ace (Aim Lab, Extreme, Mini) and Harpe II Ace
- ROG Strix Impact, Impact II, Impact III, Strix Carry
- ROG Pugio, Pugio II, Spatha X, Balteus, Balteus Qi, and the Bulwark Dock
- TUF Gaming M3, M3 Gen II, M4 Air, M4 (Wireless), M5, Mini Miku Edition
- TX Gaming Mouse and Mini, ASUS Mouse MD200, ProArt Mouse MD301

A mouse that is not in the code is not shown. Keyboards are not supported. For headsets, see [ASUS headsets](#asus-headsets).

### OMNI receiver

The OMNI receiver (USB product `1ace`) can hold several paired devices. G-Helper Linux asks the receiver which devices are paired and takes the first mouse it knows. It skips keyboards. The code knows 12 receiver device IDs. Mice behind a receiver can use polling rates from 125 to 8000 Hz when the receiver has its booster on.

## Access to the device

The installer adds the udev rule `70-ghelper-linux-hid.rules`. It gives the logged-in user access (`uaccess`) to every `hidraw` device of ASUS (vendor `0b05`), and that includes the mice. Reload the rules or replug the mouse after installing. See [The root helper](reference/helper.md).

> [!NOTE]
> If Piper or `ratbagd` is running, it can overwrite changes made by G-Helper, and the other way round. Stop `ratbagd` if the two conflict.

## Main window

A panel appears on the main window when a mouse or headset is connected. It has up to three buttons, one per connected device, each with a battery gauge and the name of the device. As on Windows, the percentage is hidden unless the config key `mouse_battery` is `1`. A charging mouse is marked as charging.

Click a button to open its settings window. Click again while it is open to close it. A mouse that is not ready shows no percentage. Hovering over it asks it for its battery again.

You can also open the window from the command line:

```bash
ghelper-linux --open mouse
ghelper-linux --open mouse2
```

## Detection and battery

A background worker looks for ASUS `hidraw` devices every 3 seconds. It connects new mice and drops the ones that were unplugged. Every 20 seconds it reads the battery again. After the laptop resumes from sleep, it looks again at once. Detection is by polling, because `hidraw` has no change events.

## Mouse window

Which controls appear depends on the model. A control that a model lacks is not shown.

| Section | Controls |
| --- | --- |
| Top | Battery level and charging state, and a **Profile** list (Profile 1 and up). |
| Performance | DPI profile buttons and the DPI value; **Polling Rate**; **Angle Snapping / Tuning**; **Motion Sync**; **Zone Mode**; **Button Response** (debounce); **Lift Off Distance** (Low or High); **Acceleration** and **Deceleration**. |
| Lighting | A brightness slider; one button per lighting zone (Logo, Scrollwheel, Underglow, All, Dock); **Lighting Mode**; **Color**; **Random**; **Animation Speed** (Slow, Normal, Fast); **Animation Direction**; **Sync with laptop**. |
| Energy | **Auto Power Off After** (1, 2, 3, 5 or 10 minutes, or Never); **Low Battery Warning at**. |
| Bottom | **Export Profile**, **Import Profile** and **Synchronize with mouse**. |

Lighting modes are Static, Breathe, Color Cycle, Rainbow, React, Comet, Battery State and Off. Each model offers a subset.

### Key bindings

Mice with programmable buttons show a **Key Bindings** column with one list per button. The groups are Mouse, Multimedia and Keyboard. Some models add Joystick actions or the Speed Shift action. Mice that support Speed Shift show **Normal** and **Shift** layer buttons. **Reset** restores the default bindings.

### Profiles

**Export Profile** saves the settings to a `.gmp1` file ("G-Helper Mouse Profile V1"). **Import Profile** reads one back. The format is the GMP1 format that Windows G-Helper uses.

### Sync with laptop

With **Sync with laptop** on (config key `mouse_aura_sync`), a change of the laptop keyboard's lighting mode, colour or speed is copied to the mouse. Modes the app draws itself (Heatmap, GPU Mode, Battery, Gradient, Audio, Custom and so on) aren't sent: the mouse keeps what it shows.

## Not available on Linux

Several parts of Windows G-Helper are missing for mice: the button combos group, the input-report listener (the window polls the profile every 2 seconds while it is open instead), udev hotplug events and battery popups. See [Not ported](reference/not-ported.md).

## ASUS headsets

G-Helper Linux has the headset settings from Windows G-Helper, for every headset it supports:

| Headset | USB product |
| --- | --- |
| ROG Delta II, Delta II KJP | `1afa`, `1d41` |
| ROG Delta S | `1943` |
| ROG Pelta | `1b84` |
| ROG Clavis | `195b` |
| ROG Cetra RGB | `1965` |
| ROG Cetra SpeedNova | `1ad3` |
| ROG Strix Go 2.4 | `18d6` |

> [!WARNING]
> None of these headsets was available during development. The code is checked against the byte sequences of Windows G-Helper in tests. Treat it as untested on hardware. If something doesn't work, paste **Extra → Copy diagnostics** in an issue: its **ASUS headsets** section shows the headset's HID interface and its last requests and answers.

![Headset window (simulated device on a GU605CW fixture)](shots/gu605cw_mice-headset.png)

The headset gets its own button on the main window, with a headphones icon. Click it to open its window, or run:

```bash
ghelper-linux --open headset
```

The window shows only what the connected model has:

| Section | Controls | Models |
| --- | --- | --- |
| Top | Battery, and whether it's charging (SpeedNova: each earbud and the case). | Delta II, Pelta, SpeedNova, Strix Go |
| Lighting | **Lighting Mode** (Off and the model's effects, Music on Delta S, Clavis and Cetra RGB); **Color**; **Sync with laptop**; a brightness slider in the header on Delta II and Pelta. | all but Strix Go |
| Audio | **Equalizer** with ASUS's presets and 3 custom ones (editing a band of a custom preset saves it); **Sidetone**; **Noise Reduction** (Low, Medium, High where the model has levels); **Microphone Type** (Clavis); **Voice Prompt** (English, Chinese, Prompt sound). | per model |
| Noise Cancelling | **ANC** Off, On or Ambient; **Adaptive** and the level while ANC is on; **Dirac**. | SpeedNova |
| Power | **Auto Power Off**; **Low Battery Warning**. | Delta II, Pelta, Strix Go (no warning) |
| Bottom | **Reset** puts the headset's own settings back to the factory defaults. | all but Strix Go |

- **Write-only settings.** The Delta S, Clavis (noise reduction, microphone type), Cetra RGB and Strix Go (noise reduction) can't report some settings, so the window shows the last ones G-Helper set, kept in the config like on Windows.
- **Music** makes the earcups follow the system audio: the main frequency picks the hue, the loudness the brightness. It needs `parec` (PipeWire or PulseAudio), like the keyboard's audio modes.
- **Sync with laptop** (config key `headset_aura_sync`) copies the laptop keyboard's effect and color to the headset whenever they change. Effects the headset doesn't have become Static.
- The headset's audio itself (volume, the default output) is handled by your desktop, not by G-Helper.
- ASUS ships firmware updates for its peripherals only as Windows tools, so G-Helper Linux can't update the headset's firmware.

