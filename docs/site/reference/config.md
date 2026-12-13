---
title: Configuration file
description: Where G-Helper Linux keeps its settings, how the file is organised, and which keys you can edit.
---

G-Helper Linux keeps all its settings in one JSON file. Most keys follow the names of Windows G-Helper where a Windows equivalent exists.

## Location and format

| Item | Value |
| --- | --- |
| Path | `~/.config/ghelper-linux/config.json` |
| Path when `XDG_CONFIG_HOME` is set | `$XDG_CONFIG_HOME/ghelper-linux/config.json` |
| Format | One JSON object, indented by 2 spaces |

The app loads the file when it starts. Missing keys take their defaults. Keys that the app does not know are kept. The app writes the whole file on every change. It writes to a temporary file first and then renames it, so a crash does not leave half a file.

> [!WARNING]
> If the file cannot be read or is not valid JSON, the app ignores it and starts with defaults. The next save replaces it. Keep a copy before you edit it by hand.

### Editing by hand

1. Quit the app from the tray menu. A running app overwrites your edit at its next save.
2. Edit the file.
3. Start the app again.

The command-line tool also reads this file when it runs an operation itself. See [Command line](reference/cli.md).

## Modes

Performance modes are stored under the key `modes`. Each mode has an id and its own settings object.

| Mode id | Meaning |
| --- | --- |
| `silent`, `balanced`, `turbo` | The three built-in modes |
| `custom3` to `custom19` | Custom modes (at most 17) |

```json
{
  "modes": {
    "turbo": {
      "fan_cpu": [30, 40, 50, 60, 70, 80, 90, 100, 5, 15, 30, 45, 60, 75, 90, 100],
      "limits": {"ppt_pl1_spl": 80},
      "auto_apply": true
    },
    "custom3": {
      "base": "balanced",
      "name": "Quiet work"
    }
  }
}
```

### Per-mode keys

| Key | Type | Meaning |
| --- | --- | --- |
| `base` | `silent`, `balanced` or `turbo` | Custom modes only. The firmware mode that runs underneath. |
| `name` | string | Custom modes only. The name shown in the app. |
| `fan_cpu`, `fan_gpu`, `fan_mid`, `fan_xgm` | 16 integers | A fan curve: 8 temperatures in degrees C, then 8 fan speeds in percent. A curve of all zeros is invalid and replaced by a default. |
| `auto_apply` | boolean | Apply the saved fan curves with this mode. |
| `limits` | object | Power limits in watts. Keys are `ppt_pl1_spl`, `ppt_pl2_sppt`, `ppt_pl3_fppt`, `ppt_apu_sppt`, `nv_tgp`, `nv_dynamic_boost`, `nv_temp_target`. Only the ones your firmware has are used. |
| `auto_apply_power` | boolean | Apply the saved power limits with this mode. |
| `gpu_core`, `gpu_memory` | integer | NVIDIA clock offsets in MHz. |
| `gpu_clock_limit` | integer | NVIDIA core clock limit in MHz. 0 means no limit. |
| `auto_apply_gpu` | boolean | Apply the saved GPU clocks with this mode. |
| `cpu_boost` | 0 or 1 | CPU boost for this mode. |
| `epp` | integer | Energy performance preference for the mode (1 performance, 2 balance performance, 3 balance power, 4 power). Applied only with asusd. |
| `cpu_uv`, `igpu_uv` | integer | AMD Curve Optimizer offsets for the CPU and the iGPU. |
| `cpu_temp` | integer | AMD CPU temperature limit in degrees C. |
| `auto_uv` | boolean | Apply the AMD offsets with this mode. |

Only keys that are present are applied. For the meaning of each setting, see [Fans and power](features/fans-and-power.md), [GPU](features/gpu.md) and [AMD tuning](features/amd-tuning.md).

You can bring custom modes from Windows G-Helper with `ghelper-linux --import-windows`.

## Top-level keys

This table lists the keys that matter most. Values are `0` or `1` for switches, as in Windows G-Helper. The app also accepts `true` and `false` where it reads a flag.

### Performance, screen and GPU

| Key | Meaning |
| --- | --- |
| `performance_mode` | The last mode you set. |
| `mode_ac`, `mode_battery` | The mode last used on AC and on battery. Restored when the power source changes (without asusd). |
| `mode_delay` | Milliseconds to wait after the last press of the mode key before the mode is applied. Default `1000`. |
| `gpu_auto` | Optimized GPU mode is on. |
| `gpu_stop_apps` | Close apps that hold the GPU when you switch to Eco, without asking. Default `true`; turn it off in Extra to be asked first. |
| `eco_restart_gpu_monitors` | Restart GPU monitoring services (LACT's `lactd`) that hold the NVIDIA GPU in Eco, and again on leaving Eco so they control it again. Default `true`. |
| `gpu_usbc_eco` | Treat a USB-C charger like battery in Optimized mode. |
| `gpu_mode` | The last GPU mode chosen in the app (`eco` or `standard`). Set again at start on models that need it. |
| `cw_smart` | With cardwire: Standard uses cardwire's Smart mode instead of Hybrid. |
| `game_mode` | Switch the performance mode while a game runs on AC. Default `false`. |
| `game_mode_perf` | The mode used while a game runs. Default `turbo`. |
| `game_apps` | A list of process names (as in `/proc/PID/comm`, at most 15 characters) that count as games, in addition to Steam, Proton and Wine games. |
| `game_mode_prev` | Set by the app while a game runs: the mode to return to. |
| `screen_auto` | Auto refresh rate is on. |
| `min_rate`, `max_rate` | Refresh rates in Hz for the low and high choices. The app picks the nearest rate the panel offers. |
| `overdrive`, `no_overdrive` | The last overdrive setting, and the option that keeps it off. |
| `optimal_brightness` | 0 off, 1 on always, 2 on battery. |
| `hide_visual` | Hide the visual mode section. |
| `fan_rpm` | Show fan speed as RPM instead of percent. |
| `fan_clamp` | "Clamp to grid": keep each fan curve point inside its 10 degree column. |
| `fan_scale` | Percent scale applied to curves when they are written. Default `100`. |
| `fan_max_0`, `fan_max_1`, `fan_max_2` | The CPU, GPU and middle fan's speed at 100%, in hundreds of RPM (`62` = 6200 RPM). Set by Calibrate or Max RPM; only the RPM labels use it. |
| `fan_max_manual` | `1` when the values above were typed in with Max RPM rather than measured. |
| `min_uv`, `max_uv`, `min_igpu_uv`, `max_igpu_uv`, `min_temp`, `max_temp` | Override the AMD slider ranges. |

### Battery

| Key | Meaning |
| --- | --- |
| `charge_limit` | The saved charge limit in percent. |
| `charge_full` | A one-time full charge is running. |
| `charge_watt` | Show the charge in Wh instead of percent. |

See [Battery](features/battery.md).

### Keyboard and keys

| Key | Meaning |
| --- | --- |
| `bindings` | An object that maps a key (`m1` to `m5`, `fn_f4`, `fn_f5`, `fnc`, `fnv`, `fne`, `cc`, `paddle`) to an action id, or to `custom:<text>`. A missing key means the default. |
| `fn_lock` | The Fn-Lock state you last set. |
| `kbd_brightness_ac`, `kbd_brightness_battery` | Keyboard backlight level (0 to 3) for each power source. |
| `kbd_timeout_ac`, `kbd_timeout_battery` | Seconds of inactivity before the backlight turns off. 0 means off. |
| `aura_mode`, `aura_color`, `aura_speed`, `aura_layout`, `aura_keys` | Keyboard lighting state. See [Keyboard lighting](features/keyboard-lighting.md). |
| `backlight_ambient_lux` | Lux threshold of the ambient light backlight. Default `10`. |
| `backlight_ambient` | The keyboard backlight follows the ambient light sensor. |
| `keyboard_awake`, `keyboard_boot`, `keyboard_sleep`, `keyboard_awake_bat` | When the keyboard light is on: awake, at boot and shutdown, asleep, and awake on battery. `0` is off; missing means on. The logo, lightbar and lid lights use the same keys with `_logo`, `_bar` or `_lid` added, for example `keyboard_awake_logo` and `keyboard_awake_logo_bat`. |
| `kbd_awake`, `kbd_battery` | Older versions' per-zone light settings. Moved to the keys above at start. |
| `aura_refresh` | Milliseconds between frames of the app-driven lighting modes. Default `100` on Strix models, `300` on others. |
| `audio_decay` | How fast the music lighting falls back, in percent per frame. Default `70`. |
| `temp_freeze`, `temp_cold`, `temp_warm`, `temp_hot` | Heatmap lighting temperatures in degrees C. Defaults `20`, `40`, `65`, `90`. |
| `color_freeze`, `color_cold`, `color_warm`, `color_hot` | Heatmap lighting colors as `#RRGGBB`, one per temperature above. |
| `color_eco`, `color_standard`, `color_ultimate` | GPU mode lighting colors as `#RRGGBB`. Defaults green, yellow, red. |
| `rear_color` | The Z13 rear light's color. |
| `skip_aura` | Z13: skip the lighting controller's start-up message. |
| `disable_tablet` | Turns off tablet-mode handling. |

See [Keys and Extra](features/keys-and-extra.md).

### Window and tray

| Key | Meaning |
| --- | --- |
| `topmost` | Keep the app window always on top. |
| `bw_icon` | Use the black-and-white tray icon. |
| `icon_mode` | The tray icon follows the performance mode. |
| `osd_style` | `toast` shows the app's own toast. Otherwise the desktop's on-screen display is used. |
| `disable_osd` | Turn off both on-screen displays. |
| `skip_updates` | Turn off the check for new app releases. |
| `update_checked`, `update_latest`, `update_url`, `skip_version`, `update_notified` | Cache of the release check (`update_notified`: the version the tray notification was shown for). You do not need to edit these. |
| `appimage_setup` | The AppImage version that last set up your user files (menu entry, autostart, launcher). Delete it to have the AppImage set them up again at its next start. |
| `asusctl_offered` | The first-start asusctl question was shown. It is asked only on a first start; the Extra window has the same button. |
| `setup_declined` | The version for which you answered No to installing the system files. The app asks again with the next version. Delete it to be asked again now. |

### Overlay

| Key | Meaning |
| --- | --- |
| `overlay` | The overlay is on. |
| `overlay_game_only` | Show it only while a game runs. |
| `overlay_mode` | 0 Default, 1 Light, 2 Full, 3 Complete. |
| `overlay_scale_percent` | Size, 35 to 300. Default 100. |
| `overlay_alpha` | Background opacity, 0 to 255. Default 128. |
| `overlay_color_cpu`, `overlay_color_gpu` | Colors as `RRGGBB`. |
| `overlay_anchor`, `overlay_offset_x`, `overlay_offset_y` | Corner (0 top left, 1 top right, 2 bottom left, 3 bottom right) and distance from the edge. |
| `overlay_screen` | Name of the screen to use. Default is the primary screen. |
| `overlay_show_<block>_<mode>` | Per-mode switch for a block, where `<mode>` is the number from `overlay_mode`. For example `overlay_show_fans_2`. `overlay_names_<mode>`, `overlay_inline_<mode>` and `overlay_show_battery_<mode>` (-1 only on battery, 0 off, 1 always) work the same way. |

See [Overlay and tray](features/overlay-and-tray.md).

### Speakers

| Key | Meaning |
| --- | --- |
| `speakers.mode` | `default` (Linux default, fix off), `flat`, `tuned` or `bass`. |
| `speakers.eq` | Nine equaliser gains in dB, -12 to 12, for 63 Hz to 16 kHz. |
| `speakers.loudness` | The loudness leveller is on. Default true. |
| `hide_speakers` | Hide the Speakers panel. |
| `xmg_light` | The XG Mobile's light is on (upstream's key name). Default on. |
| `xgm_fan` | An XG Mobile was connected when the Fans window last opened. |
| `xgm_special` | Activate the XG Mobile with 0x101 (the RX 6850M XT dock). Not needed normally: the dock is recognised by its USB name, and the key is set once its GPU has been seen. |

See [Speakers](features/speakers.md).

### Displays and peripherals

| Key | Meaning |
| --- | --- |
| `matrix_*` | AniMe Matrix and Slash state, for example `matrix_brightness` (0 to 3), `matrix_running`, `matrix_interval`, `matrix_picture`. See [AniMe Matrix and Slash](features/anime-and-slash.md). |
| `slash_custom`, `slash_dim` | The custom Slash pattern and the dimming level on low battery. |
| `mouse_battery` | Show the battery percentage under each device on the main window, as `1`. Default off, as on Windows: the button still shows a battery gauge. |
| `mouse_aura_sync` | Copy the laptop keyboard lighting to mice. |
| `headset_aura_sync` | Copy the laptop keyboard lighting to the headset. |
| `headset_mode_<Model>`, `headset_color_<Model>` | Lighting effect (0 Off, 1 Static, 2 Breathe, 3 Strobe, 4 Color Cycle, 5 Rainbow) and color of a headset that can't report them (`DeltaS`, `CetraRgb`), as G-Helper last set them. |
| `headset_music_<Model>` | `1` while the headset's lighting follows the system audio. |
| `headset_nc_<Model>` | Write-only noise reduction: Delta S and Clavis `-1` off, `0` Low, `1` Medium, `2` High; Strix Go `0` off, `1` on. |
| `headset_mic_Clavis` | Clavis microphone type: `0` Boom, `1` Inline, `2` External. |
| `headset_eq1_<Model>` … `headset_eq3_<Model>` | The 3 custom equalizer presets, 10 comma-separated band gains. |
| `mouse_rapidfire_left`, `mouse_rapidfire_right`, `mouse_rapidfire_scroll` | Rapid-fire speeds sent with a rapid-fire button binding. Defaults `50`, `0`, `0`. |
| `miniled` | The Mini LED mode last set. |
| `screenpad` | ScreenPad brightness in percent. Default `100`. |
| `backlight_type`, `rear_mode` | Lighting details some keyboards and lightbars report or remember. Set by the app. |
| `eco_outputs_off`, `eco_cw_display_switch` | Monitors on the NVIDIA GPU that Eco turned off, and whether it paused cardwire's external-display switch. Both are put back when you leave Eco. Set by the app. |
| `ally` | An object with the ROG Ally controller settings: `controller_mode`, `controller_disabled`, `vibra`, `vibra_enhanced`, and button bindings as `bind_<button>` and `bind2_<button>`. See [ROG Ally](features/ally.md). |

### Model overrides

Some behavior depends on the model name. These keys force a behavior by hand:

`no_overdrive`, `force_miniled`, `no_rgb`, `no_gpu`, `sleep_reset`, `shutdown_reset`, `shutdown_gpu`, `mode_reapply`, `gpu_mode_force_set`, `standard_force_fix`

Set one to `1` to switch it on. `mode_reapply` is on unless you set it to `0`. `shutdown_gpu`, `gpu_mode_force_set` and `standard_force_fix` are on by default only for the models that need them, and `0` turns those off. Use these only if you know why you need them.

## Reset and backup

To reset everything, quit the app and move the file away:

```bash
mv ~/.config/ghelper-linux/config.json ~/.config/ghelper-linux/config.json.bak
```

The next start creates a fresh file with defaults. To reset only one mode, remove its object from `modes` while the app is closed.

To back up your settings, copy the file. Copy it back to restore them:

```bash
cp ~/.config/ghelper-linux/config.json ~/ghelper-config-backup.json
```

The uninstaller keeps this file. See [Uninstall](getting-started/uninstall.md).
