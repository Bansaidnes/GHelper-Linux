---
title: ROG Ally
description: Controller mode, button bindings, deadzones, vibration, FPS limit and Auto TDP for the ROG Ally.
---

G-Helper Linux has controls for the ROG Ally handheld: the controller mode, the button bindings, stick and trigger deadzones, vibration, an FPS limit and Auto TDP. They show up on models whose name contains `RC7`, which covers the Ally, the Ally X and the Xbox Ally (RC73).

![Handheld window on a ROG Ally RC71L (simulated)](shots/ally_rc71l-handheld.png)

> [!WARNING]
> No ROG Ally was available during development. The packets are checked against the byte sequences of the original G-Helper in tests, but none of this has run on real hardware. The screenshots come from a simulated model.

## The Ally panel

![Main window on a ROG Ally RC71L (simulated)](shots/ally_rc71l-settings.png)

The **Ally Controller** panel on the main window has these buttons:

| Button | What it does |
| --- | --- |
| Mode (Auto, Gamepad, Mouse, Skip) | Cycles the controller mode in this order: Auto, Gamepad, Mouse, Skip. |
| Keyboard backlight (0, 33%, 67%, 100%) | Steps the keyboard backlight through the Aura backend. Hidden if the brightness cannot be read. |
| Controller | Opens the Handheld window. |
| FPS Limit | Cycles the FPS limit. Hidden if MangoHud is not installed. |
| AutoTDP | Turns Auto TDP on or off. Hidden if no way to set the power limits exists. |

## Controller modes

| Mode | Behavior |
| --- | --- |
| Gamepad | The buttons act as a gamepad. |
| Mouse | The buttons act as desktop keys and mouse (the "desktop" bindings). |
| Auto | Uses Gamepad while the integrated GPU is busy (more than 15% for three samples in a row, read every 300 ms), otherwise Mouse. |
| Skip | The app writes no mode. The controller keeps whatever mode it has. |

The mode is saved. It is re-applied when the app starts and after the laptop resumes from sleep. The mode switch can also be run as the actions `Controller Mode` (Gamepad and Mouse toggle) and `FPS Limit` on a key binding. See [Keys and Extra](features/keys-and-extra.md).

## Handheld window

Open the window with the **Controller** button, or:

```bash
ghelper-linux --open handheld
```

The window shows the Ally's buttons. Click a button to edit its binding. The 18 buttons are LBumper, LTrigger, the four D-pad directions, LStick, View, M2, M1, Menu, RBumper, RTrigger, X, Y, A, B and RStick.

### Bindings

For each button you choose:

- **Primary** and **Secondary** actions, from the list groups Controller, Mouse, System, Modifiers, Navigation, Function Keys, Keyboard and Numpad. The first entry is the default for the current mode. **[ Disabled ]** disables the button.
- **Repeat (ms)** for each of the two: Off, 50, 100, 150, 200, 250, 300, 400 or 500.

Buttons with a saved binding are shown as checked. Bindings are sent to the controller whenever you change them.

Some system actions are Windows shortcuts, such as Task Manager. The controller sends the key codes unchanged, so what they do depends on your desktop.

### Deadzones

Four pairs of sliders set the inner and outer range, from 0 to 100%, for the left stick, right stick, left trigger and right trigger. The minimum can be set from 0 to 50 and the maximum from 50 to 100.

### Vibration and other options

| Control | Effect |
| --- | --- |
| Vibration Strength | 0 to 100%. |
| Disable Controller | Turns the controller off. Re-applied at start. |
| Enhanced Vibration | Xbox Ally only. |
| Reset | Sets the deadzones and vibration strength back to their defaults and turns Enhanced Vibration off. Bindings are not changed. |

## FPS limit

The FPS Limit button writes `fps_limit` into `~/.config/MangoHud/MangoHud.conf` (or `$XDG_CONFIG_HOME/MangoHud/MangoHud.conf`). The rest of the file is kept. The values cycle through 30, 40, 45, 50, 60, 75, 90, 120 and then Off.

The limit only applies to games started with MangoHud. The button is hidden when MangoHud is not installed.

## Auto TDP

Auto TDP raises or lowers the APU power limit while you play. Windows G-Helper uses the measured FPS for this. Linux has no FPS counter, so G-Helper Linux uses the busy percentage of the integrated GPU instead:

- At 95% busy or more, the limit goes up by 1 W at once.
- At 80% busy or less for 8 samples in a row, and while the APU draws less than the limit, it goes down by 1 W.
- The limit stays between 6 W and the maximum of the mode (the mode's total limit, or 25 W for Turbo, 10 W for Silent and 15 W otherwise).

The limits are set through the `asus-armoury` attributes (`ppt_pl1_spl`, `ppt_pl2_sppt`, `ppt_pl3_fppt`), or through ryzenadj when those do not exist. Turning Auto TDP off restores the limits of the current mode. See [Fans and power](features/fans-and-power.md) and [AMD tuning](features/amd-tuning.md).

## HHD and InputPlumber

If Handheld Daemon (HHD) or InputPlumber is running, it owns the controller. G-Helper Linux then writes nothing to the controller. The mode and Controller buttons are hidden, and the panel shows a note. FPS limit and Auto TDP are not affected.

## Not available on Linux

The AMD overlay button, the real FPS counter and Radeon Chill have no Linux version. The Ally's own buttons are not wired to the controller mode, FPS limit or Auto TDP hotkeys yet. See [Not ported](reference/not-ported.md).
