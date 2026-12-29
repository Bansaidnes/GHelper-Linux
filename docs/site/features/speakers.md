---
title: Speakers
description: Speaker fix for the 2024+ Zephyrus G14 and G16, with Flat, Tuned and Bass tunings and a 9-band equaliser.
---

The Speakers panel sits under Visual Mode in the main window, laid out like Slash Lighting and Laptop Keyboard: a tuning box, an **Equalizer** button, and a **Loudness** switch in the title. It is shown on the 2024 and later Zephyrus G14 (GA403) and G16 (GU605, GA605). It is a Linux-only extra: Windows G-Helper has no such panel, because on Windows the Realtek and Cirrus drivers handle this themselves.

![Speakers window](shots/gu605cw-speakers.png)

## What is wrong out of the box

These laptops split the speakers across two chips:

- The **tweeters** hang off the Realtek codec's analog `Master` and `Speaker` controls.
- The **woofers** are driven digitally by two Cirrus CS35L56 (or CS35L41) smart amps, which ignore `Master`.

PipeWire maps the volume slider to `Master`. So on a stock install the volume keys only move the treble: the bar moves, the loudness barely changes, and low volumes sound thin and distorted. Compared with Windows the speakers also sound quiet and dull.

## The fix

Picking **Flat**, **Tuned** or **Bass** in the tuning box installs the fix first (**Linux default** removes it):

| Part | What it does |
|---|---|
| WirePlumber rule | `~/.config/wireplumber/wireplumber.conf.d/51-ghelper-linux-speakers.conf` turns on software volume (`api.alsa.soft-mixer`) for the laptop's sound card, so volume scales every speaker evenly. WirePlumber restarts once, which drops audio for a second. |
| Speaker daemon | `ghelper-linux-speakers.service`, a user unit running `ghelper-linux --speakers-daemon`. It keeps the hardware `Master`, `Speaker` and `Headphone` controls at 0 dB (the card's port switch turns them off otherwise) and points the codec's input at the microphone you picked. It leaves the levels alone while software volume is off. |
| Amp firmware check | Reads this boot's kernel log for the Cirrus amps. If their firmware or calibration failed to load, the panel says so. Installing firmware is up to your distro's `linux-firmware` package and kernel. |

None of this needs root. Everything is a user file or a user unit.

## Tunings

| Tuning | What it does |
|---|---|
| Flat | The fix only. No filter runs unless you set the equaliser or turn on the leveller. |
| Tuned | 75 Hz high-pass, +3 dB at 180 Hz, +4 dB presence at 4.5 kHz. Balanced, closest to Windows. |
| Bass | 75 Hz high-pass, +1.5 dB at 105 Hz, +3.5 dB at 170 Hz, +4 dB at 4.5 kHz. Warmer and fuller. |

The tunings run as a PipeWire filter chain in its own process (`ghelper-linux-speakers-filter.service`, config in `~/.config/ghelper-linux/speakers-filter.conf`). It is a WirePlumber *smart filter*: the speakers stay your default output and the volume keys keep working. On the headphone jack the daemon bypasses the filter, so headphones get the plain signal.

> [!NOTE]
> Tuned and Bass were tuned by ear and measured on a GU605CW. The G14 (GA403) has its own Tuned and Bass, taken from the Dolby tuning Windows uses and tested on a GA403WR. On the AMD G16 (GA605) the fix is the same, but the tunings are untested on hardware: adjust them with the equalizer.

## Equalizer window

**Equalizer** opens a window with:

- The three tunings, as a base.
- A 9-band equaliser (63 Hz to 16 kHz, one octave per band) that shows the whole curve: each slider sits at the tuning's gain for its band (a red mark), plus your own change. Drag to change a band; double-click goes back to the tuning, and **Reset** clears all your changes. Changes apply live, without restarting audio.
- **Loudness leveller** (also the **Loudness** switch in the main window): a compressor and limiter from [LSP plugins](https://lsp-plug.in) that bring quiet material up and stop loud peaks from clipping, for a Windows-like loudness. It needs the LV2 build of LSP plugins (`lsp-plugins-lv2` on Arch). Without it the filter still runs, with the leveller greyed out and a little headroom kept for the equaliser.
- **Remove speaker fix**: removes the rule, both units and the filter config, and restarts WirePlumber. You are back to the Linux default.

## Headset microphone (GU605CW)

On the 2025 Zephyrus G16 GU605CW the microphone of a headset on the 3.5 mm jack is silent on Linux, because nothing switches the sound chip to headset mode. The Equalizer window has a **Microphone** section there, with **Use the microphone of a headset on the 3.5 mm jack**. It is off by default and asks for your password. It is shown only when the sound chip is that exact one (Realtek ALC285, subsystem 1043:1034).

While it is on:

- Plugging in a headset switches to its microphone, and unplugging switches back to the internal one. This happens once per plug, so a microphone you pick yourself stays until you unplug.
- The speaker daemon runs even with **Linux default**, because it does the switching.
- With software volume on, the daemon keeps the microphone gains at +20 dB (internal) and +30 dB (headset), because PipeWire drops them on every switch.

> [!NOTE]
> Headphones without a microphone may also switch the input to the jack, which is then silent. Pick the internal microphone in your sound settings, or turn the option off.

It is tested with one headset on one GU605CW. It adds `/usr/lib/firmware/ghelper-linux-jack-mic.fw` and `/etc/modprobe.d/ghelper-linux-jack-mic.conf`, which set the sound chip at every start. Turning it off removes both; restart to finish. It needs a kernel with `CONFIG_SND_HDA_PATCH_LOADER`, and it won't replace a sound patch file you set up yourself.

## Command line

```bash
ghelper-linux --speakers tuned      # flat, tuned, bass, or off (= Linux default)
```

## Requirements and conflicts

- PipeWire with WirePlumber 0.5 or newer. Older WirePlumber has no smart filters; the panel says so.
- EasyEffects stacks its own effects on top. The panel warns when it is running; turn its speaker preset off or close it.
- `--uninstall` removes the speaker units and files too, and the headset microphone files.
