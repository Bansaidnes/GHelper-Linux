---
title: Changelog
description: What changed in each release of G-Helper Linux, newest first.
---

Releases are tagged on [GitHub](https://github.com/Bansaidnes/GHelper-Linux/tags). The full history is in the [commit log](https://github.com/Bansaidnes/GHelper-Linux/commits/main).

## Unreleased

- **GU605CW: the microphone of a headset on the 3.5 mm jack works.** It was silent on Linux, because nothing switched the sound chip to headset mode. Turn it on in **Speakers** > **Equalizer** > **Microphone**; it is off by default and asks for your password. The input then follows the jack. Tested with one headset. See [Speakers](features/speakers.md#headset-microphone-gu605cw).
- Speakers: picking another microphone in your sound settings now switches the sound chip's input too. With the speaker fix on, it could stay on the old microphone.

## 0.6.4 (2026-12-29)

- **A sharp app icon.** The launcher and window icon is now G-Helper's own 256 px logo instead of an enlarged tray icon. By [Codecity001](https://github.com/Codecity001) (pull request #8).
- **The B/W tray icon is readable on dark panels in Niri, Hyprland and Sway.** The app now asks the desktop portal whether the theme is dark when Qt can't tell. Also by Codecity001 (pull request #8).

## 0.6.3 (2026-12-29)

- **Linux starts normally after a shutdown in Eco on Windows.** The laptop's firmware remembers Eco, so the NVIDIA GPU had no power when Linux started. On a GU605CW with CachyOS the boot then stopped with "Failed to load your GPU driver(s)". The app now installs a small boot step that powers the GPU back on first. This needs the system files update the app offers. It was tested in simulation, not yet on a real start in that state.
- **M4 and Fn+F4 work on laptops that send them through the keyboard, without a desktop shortcut.** On the GU605CX and similar models both keys come from the built-in keyboard. On KDE and GNOME the app ignored them there and relied on a shortcut that only `install.sh` and the AppImage set, so after a package install they did nothing. The app now reads them itself when no shortcut is set on the key and your user can read the keyboard device. Found and fixed by [E1Bos](https://github.com/E1Bos) (pull request #6).

The rest is from [Codecity001](https://github.com/Codecity001) (pull request #7), tested by them on a 2025 G14 (GA403WR) with Niri.

- **Niri is supported:** refresh rate, turning the screen off, color temperature and Eyecare.
- **AMD: CPU power limits can go below the firmware's minimum,** down to 5 W, when `ryzenadj` is installed.
- **G14 (GA403): the speaker tunings are now its own,** taken from the Dolby tuning Windows uses. Speaker levels are also set again at login and after sleep, on every supported model.
- **The GPU tab in Fans + Power is hidden in Eco,** as on Windows.
- **In Eco, the temperature of the integrated GPU is labeled iGPU,** and it is found on newer AMD laptops (Strix Point) too.

## 0.6.2 (2026-12-26)

- **Monitors on the NVIDIA GPU's own port work in Standard and Optimized after a start in Eco (KDE).** On laptops whose HDMI port is wired to the NVIDIA GPU, such as the 2024 G14 (GA403), the port stayed dead until you switched to Ultimate or logged in again. If the laptop started in Eco, KDE never learned about the NVIDIA GPU, and nothing told it when Eco ended. The app now does. In Eco the port stays off, as on Windows (issue #5). This needs the system files update the app offers.

The rest comes from reading through all of the code for bugs.

**Modes and power**

- **CPU Boost and Power Mode stay with their mode.** Boost turned off in one mode stayed off in every mode without a setting of its own, and a custom mode's Power Mode replaced the one of the built-in mode it is based on.
- **On models that need a fan curve for power limits (GU605 and others), moving a power slider now sends the curve too.** The window showed it as applied, but it was only written at the next mode switch.
- **Memory Clock Offset above +250 is shown correctly.** The slider showed 250, and touching Core Clock Offset then really applied 250.
- **Power sliders are locked while the fans are calibrated.** A change made then was saved for Turbo.
- **Removing a custom mode with GPU clock changes resets the clocks,** and a failed memory offset no longer leaves the core offset applied.
- **Turning game mode off during a game brings the previous mode back.**
- **A short or cancelled sleep no longer leaves the laptop in Balanced.**

**GPU modes**

- **A monitor turned off for Eco comes back** when the switch to Eco fails, when Eco is ended by another program, and when the first try to turn it on fails.
- **Optimized leaves Ultimate alone** and no longer takes the laptop's own screen for a monitor on the NVIDIA GPU.
- **Eco stops the listed apps on laptops with an AMD GPU too,** and laptops with two AMD GPUs, or AMD and NVIDIA, no longer mix the two up in Ultimate.
- **The GPU temperature shows on laptops whose GPU doesn't report its power.** `--status` leaves the GPU asleep on battery.

**Screen**

- **GNOME: changing the refresh rate and HDR work on Wayland.** Mutter refused the request because of one setting it can't change there.
- **Hyprland: the refresh rate works with the new Lua config** (0.55 and newer), and rotation and 10-bit color are kept.
- **`--refresh toggle` and `--action screen` switch the refresh rate again** instead of turning the screen off, and follow your own minimum and maximum rate.
- **Visual modes on GNOME can be picked a second time.**

**Keyboard, mice, speakers**

- **The keyboard backlight comes back at the right level** when the timeout and a closed lid overlap.
- **Opening the mouse window no longer writes to the mouse.** It sent the low battery warning, button response and similar settings back to the mouse's memory every time.
- **The speaker fix notices headphones on systems that aren't in English,** and the Equalizer window follows a tuning picked in the main window.
- **Fn-Lock shows the keyboard's real state.** Music lighting continues after the sound server restarts. Animated pictures on the AniMe Matrix play at their own speed, and text typed just before closing the window is kept.
- **Sliders react to the arrow keys,** and scrolling a window no longer moves the slider under the pointer.

**Installing and updating**

- **Updates keep your choices:** they turned Run on Startup back on and reset the shortcut keys on KDE and GNOME.
- **Uninstalling removes everything it should,** and the speaker fix keeps running after an update with the one-line installer.
- **`--overlay` from a terminal no longer crashes** when the app isn't running, and "Overlay only in games" sees Roblox (Sober).

## 0.6.1 (2026-12-25)

- **The window opens right away when you press M4 (or a shortcut).** It took close to half a second. Each press started a second copy of the whole app just to tell the running one to open, and the window then waited for the screen and speaker checks before it showed. Now a tiny messenger does the first part, and the window shows at once and fills in those panels a moment later. Measured on a GU605CW: 275 → 23 ms for the first part, 171 → 20 ms for the second. The AppImage no longer has to be mounted for each key press either. Thanks to P1XZL for the report and for pointing to [ShiftRay](https://github.com/sprinterz5/shiftray), which does this well.
- **Fans + Power sliders no longer freeze the window.** Letting go of a power or clock slider blocked it for half a second or more. The change now runs in the background, and a quick run of drags applies only the last value.
- **Fewer NVIDIA GPU wake-ups in Eco:** GPU limits aren't written in Eco anymore (they are applied when you leave it), and a mode changed with Fn+F5, asusctl or the charger isn't written a second time. Each such write can wake the sleeping GPU for about 20 seconds.
- **Less work in the background:** with the window hidden, the app reads the GPU's temperature once a minute instead of every 10 seconds, and not at all on battery. It also asks cardwire for the GPU mode far less often: it used to ask about 75 times a minute, and cardwire logs each request, which came to some 90 MB a day in the system journal.
- **A custom mode comes back after plugging or unplugging the charger.** With asusd, the app took asusd's own switch for a choice of yours and saved the plain mode over the custom one.
- **Sleep no longer resets the mode to Balanced on the GU605MI, GU605MV and GU605CR,** and selecting the same mode again no longer ends in the wrong one on the GA403UI/UU/UV and FA507XV. Both came from the same mix-up.
- **GPU Power of the last mode no longer lands in the next one** when you switch modes within 3 seconds.
- **The overlay's window rule works on KDE Plasma 6.7 and older.** Those versions read the rule list from another place, so the overlay still went under fullscreen games if you had no window rules of your own.
- **Turning Eyecare off gives Night Light its schedule back.** If Night Light used Plasma's default day and night schedule, it stayed warm all day.
- **Custom headset equalizer presets can be created:** picking an unused one jumped back to "Default", and the change wasn't saved.
- **Check for Updates asks once.** It could open two questions on top of each other, and saying yes to both started two updates.
- **The app keeps a log** at `~/.local/state/ghelper-linux/app.log` (1 MB at most), and Copy diagnostics includes the end of it, with full error details.
- **Uninstalling also undoes the Sober FPS setup,** which would otherwise have kept writing logs with nothing to delete them.
- **Two users logged in at once** each get their own running app. A hung asusd or cardwired freezes the window for 5 seconds at most per read, not 25.
- **Copy diagnostics shows the NVIDIA GPU in Eco.** cardwire hides the GPU from everything else in Eco, so the report used to say "no dGPU on the bus". It now includes cardwire's view: the GPU's power state, which programs have it open, and cardwire's own warnings and errors from this boot.

## 0.6.0 (2026-12-13)

- **Mode switches no longer flash Silent for half a second.** asusd applies its "profile on battery" setting the moment it's written, even on the charger, and the app rewrote it on every mode change. For that moment the laptop ran Silent's fan curves and power limits, and the firmware reset GPU Power. The app now only writes the setting that changed.
- **The main window isn't squashed on first launch anymore:** KWin's first resize could arrive after the window had sized itself to its content and shrink it back, and the app then never asked again, so a section overlapped the next until you hid and reopened the window. It now re-fits as soon as its content changes or the window is shrunk.
- **Dropdowns in the main window are as tall as the buttons next to them.**
- **Eyecare works on KDE Plasma 6.8:** KWin now only notices Night Light changes it's notified about, so Eyecare saved its settings but never turned Night Light on.
- **Vivid looks different from Default when color management is on:** with Wide Color Gamut or a color profile on, KWin color-manages everything, so Vivid's native-gamut profile changed nothing. On KDE, Vivid now turns color management off so the panel shows its full saturation, and switching away puts your settings back. If color management was already off, the screen was already showing its native colors, so Vivid and Default still look the same.
- **GPU Power works on the GU605CW (regular kernel):** the slider now has Windows' full range (80–155 W with a 175 W vBIOS). The kernel's own setting only allows values that run the GPU at full power, so the app writes the firmware's setting directly through the root helper, as Windows G-Helper does, and writes it again after every mode or fan-curve change, since the firmware resets it then. On CachyOS's anti-cheat (EAC) kernel, which locks this down, the slider stays greyed out and its red "i" says so. Accept the system-files update when the app asks; until then the slider stays greyed out and says so. Tested under a GPU load on a GU605CW: the GPU drew 91, 111, 132 and 164 W at 80, 100, 120 and 155 W (Dynamic Boost adds about 11 W on top, as on Windows).
- **GPU Power label fixed:** "110W (+30)" was wrong on the GU605CW. The firmware adds the setting to the GPU's 80 W base, as on Windows, so every value Linux allows (80–110) already runs the GPU at its maximum. The label now shows the total, capped as on Windows, and the slider is greyed out where it can't change anything, with a red "i" next to it that explains why. The vBIOS line under it is gone; a short warning still appears if NVIDIA's power service isn't running.

## 0.5.19 (2026-12-12)

- **The overlay's FPS counter works, through MangoHud:** it used to always show `--`. In games started with MangoHud, the overlay shows their average FPS over the last 1.5 seconds, read from MangoHud's log, with MangoHud's own display made invisible. Overlay → FPS setup shows the Steam launch option to paste, and sets Sober up with one button. The launch option points at a config file G-Helper keeps up to date, so it never needs pasting again.
- **Dropdowns no longer change when you scroll past them:** scrolling a window with the mouse wheel over a dropdown changed its value. In Extra that could set "While a game runs, switch to" to Silent without you noticing, so games then ran in Silent. A dropdown now only reacts to the wheel after you click it.
- **Game mode is off unless you turn it on:** it always was by default; the setting is now listed with the defaults so that stays explicit.
- **Power limits outside the firmware's range are adjusted, not dropped:** a Silent limit set on battery (for example 25 W) is below the minimum on the charger (45 W on a GU605CW), and the write failed with "Invalid argument". The nearest allowed value is used instead.
- **The overlay now shows over fullscreen games on KDE:** KWin keeps "always on top" windows below an active fullscreen window, so fullscreen Steam/Proton games and Sober covered the overlay. The app now adds a KWin window rule ("G-Helper Linux: hardware overlay above fullscreen games") that puts the overlay in the layer above fullscreen windows. Your other window rules are left as they are, and uninstalling removes it.

## 0.5.18 (2026-12-12)

- **XG Mobile switch-off stopped at the first try:** switching off stops the apps using the dock's GPU, but the switch checked again before they had fully exited and stopped with "still in use"; a second try worked. The switch now waits a few seconds for them to let go. Reported by KrAzYGEEK32.
- **"Still in use" no longer offers a switch at the next reboot:** when apps still have the dock's GPU open, the app names them and says to close them and switch again.
- **Special thanks to KrAzYGEEK32** for testing the XG Mobile switch on his GV301RA and 6850M dock through many rounds (issue #1): his logs, firmware tables and a hand test made the switch-off without a restart possible.

## 0.5.17 (2026-12-12)

- **XG Mobile switch-off after a switch-on without a reboot, GV301RA (issue #1):** before switching off, the app now sets `dgpu_disable` to 0. The firmware then sends its request to release the dock's GPU to a node Linux answers, so the dock switches off without a restart. KrAzYGEEK32 tested these two writes by hand on his GV301RA: the dock switched off in under 4 seconds. The app checks the firmware's state after the first write and falls back to the restart message if it isn't right. Other models keep the restart message. Needs the system-files update.

## 0.5.16 (2026-12-12)

- **XG Mobile switch-off after a switch-on without a reboot (issue #1):** after a switch-on without a reboot, the firmware's request to release the dock's GPU can't reach Linux (seen on kernel 7.3.8), so switching off can only fail. The app now spots this right after the switch-on and again before switching off: it says to restart with the XG Mobile on, then switch it off, instead of closing apps and waiting on the firmware.
- **Failed firmware writes ran twice:** the app and its root helper wrote settings through buffered files, which send a failed write a second time when closed. A refused XG Mobile switch-off took 40 seconds instead of 20. Settings are now written with one write, and a write the kernel refuses is no longer sent again through the root helper.

## 0.5.15 (2026-12-11)

- **The Fn+F5 popup only showed with the main window open:** while the window is closed the app checks sensors only every 10 seconds, and the mode check ran with them, so the popup came late or not at all. The mode is now checked twice a second on its own.

## 0.5.14 (2026-12-11)

- **Fn+F5 popup and settings:** on recent kernels the kernel switches the power profile on Fn+F5 itself, so the app never saw the key: no "Turbo mode" popup, and the mode's fan curves and power limits weren't applied. The app now follows any profile change made outside it (Fn+F5, asusctl, the desktop's power menu): it shows the popup and applies the mode.

## 0.5.13 (2026-12-11)

- **Check for Updates** button at the bottom of the main window: asks GitHub now and installs a newer release, or says you're up to date.
- Updates are checked about once an hour instead of every 6 hours.
- **More ASUS headsets:** ROG Delta II (and KJP), Pelta, Clavis, Cetra RGB, Cetra SpeedNova and Strix Go 2.4 are ported from Windows G-Helper, with battery, brightness, equalizer and presets, sidetone, microphone type, voice prompts, ANC, Dirac and power settings where the model has them. None has been tried on a real headset yet.

## 0.5.12 (2026-12-11)

### Fixed
- The ROG Delta S wasn't found when its control interface has 64-byte reports without a report number, as on FrenchThylacine's headset. Upstream's packets put `0xCC` where the report number goes, and its source doesn't settle how such an interface takes them. The first command is sent with `0xCC` dropped (as the Delta S Wireless's receiver takes them) and, if nothing answers, with `0xCC` as the first byte; the one that answers is kept. Untested on hardware. Headsets with a numbered `0xCC` report work as before.
- **Copy diagnostics** shows each headset interface's raw report descriptor and the exact bytes sent and received.

### Changed
- The battery percentage under each mouse or headset on the main window is hidden by default, as on Windows. The battery gauge stays; set `mouse_battery` to `1` in the config to show the percentage again.

## 0.5.11 (2026-12-11)

### Fixed
- Eco left the NVIDIA GPU powered when LACT was installed: `lactd` opens every GPU at boot, before cardwire switches to Eco, and keeps waking the NVIDIA GPU while it holds it. As a system service it was never among the apps Eco stops. The app now restarts `lactd` whenever it holds the GPU in Eco: at the switch, and within a minute when the laptop started in Eco. cardwire then keeps it off the GPU. Leaving Eco restarts it again, since LACT doesn't pick the NVIDIA GPU up again by itself. The "still powered" message names it as a system service.
- Eco no longer stops apps that only load NVIDIA's libraries, like Chrome or Discord rendering on the integrated GPU. They hold the shared `/dev/nvidiactl`, which doesn't keep the GPU powered, and the "still powered" message no longer names them. The XG Mobile switch still closes them, since the driver can't let go of a GPU while they're open.
- Docs pictures of the main window were squashed: the screenshot tool took them before the window had grown to fit panels that appear after it opens, so the mode buttons were cut off and the Screen panel was missing. The app itself re-fits within 2 seconds, so only the pictures were affected.

## 0.5.10 (2026-12-11)

### Added
- **ROG Delta S headset**, ported from Windows G-Helper: lighting (Static, Breathe, Strobe, Color Cycle, Rainbow, Music and Off), color, Sync with laptop, AI noise cancellation for the microphone (Low, Medium, High) and Reset. It gets its own button on the main window and `--open headset`. Untested on a real headset so far. Copy diagnostics has a new **ASUS headsets** section with its HID interface and last requests, for the first reports.

## 0.5.9 (2026-12-11)

### Changed
- Fans and Power: Dynamic Boost values below 5 W show as **Off**. ASUS's firmware turns Dynamic Boost off for any value under 5 instead of setting it (seen in the GU605CW's and GV301RA's firmware tables), so "1W" to "4W" were wrong on models whose slider starts at 0.
- Fan calibration waits 100 ms after switching to Turbo before writing the full-speed curves, the same order mode changes already use.

### Thanks
- [@FrenchThylacine](https://github.com/FrenchThylacine) reported and tested issue #3 on a G14 GA403WR: his diagnostics led to the Eco fix in 0.5.6, his test on 0.5.8 confirmed it, and his report showed the Dynamic Boost range this release labels.

## 0.5.8 (2026-12-11)

### Changed
- Error messages now say what to do for the common causes: asusd not running (with the command to start it), permission denied or missing system files (with the setup command). A dismissed password prompt shows as cancelled instead of an error.
- Extra: the Backlight checkboxes, Animation Speed and timeouts line up with the rows under Other, and the speed list is as wide as the other lists.
- US spelling ("color") in the Visual Mode, keyboard color and HDR tooltips, and "the laptop's NVIDIA GPU" in the XG Mobile prompt.

### Docs
- The config reference lists the keyboard light, heatmap and GPU-mode color, Mini LED, ScreenPad, rapid-fire and Ally keys.
- "Not ported" no longer says mice can't follow the keyboard's lighting (they do, with Sync with laptop), and says how to run the Ally's controller and FPS actions from a shortcut.

## 0.5.7 (2026-12-11)

### Fixed
- XG Mobile with the RX 6850M XT dock (issue #1): switching it off failed after it had been switched on without a reboot. The GV301RA's firmware tables show that switching on, the firmware checks for 20 seconds that the dock answers through its PCIe root port, and reports the switch as only partly done when it doesn't. That likely happened because Linux had the port asleep. In the tester's runs, every partly done switch-on was followed by a refused switch-off until a restart. The helper now keeps the dock's root port awake during the switch and while the dock is on, which should stop the partial result. Whether switching off then works is untested on real hardware.
- If a switch-on is still only partly done, the app says right away that switching off needs a restart first (the dock stays on through it). Switching off then neither stops apps nor sits through a firmware call that can only fail.

### Changed
- An AMD dock's switch-off is one firmware write again. 0.5.5's release-and-retry (unbind, remove, link down, write again) failed the same way on real hardware, so it is gone.
- The XG Mobile report lists every PCI hotplug slot, each slot's root port with its power state, and the firmware node Linux bound each device below it to.

## 0.5.6 (2026-12-11)

### Added
- `ghelper-linux --status` (and `--status --json` for Waybar, Polybar and scripts): mode, GPU mode, charge limit, refresh rate, temperatures, fans and battery, whether or not the app is running.
- `ghelper-linux --charge-full`: charge to 100% once, as the button in the Battery section.
- A hotkey action that steps the AniMe Matrix or Slash brightness (Off, Dim, Medium, Bright).
- Diagnostics list every firmware attribute with its range, and the kernel's power profiles.
- AppStream metadata (`io.github.Bansaidnes.GHelper_Linux`), installed by the AUR package and included in the AppImage, so software centres such as Discover and GNOME Software can show the app with its description and screenshots.
- Eco with a monitor on the NVIDIA GPU's own port (an HDMI port wired to it, as on the G14 GA403): the NVIDIA GPU can't power off while it drives a monitor, and cardwire can be set to go back to Hybrid while one is plugged in (issue #3). The app now asks first, turns that monitor off in KDE (as Eco does on Windows) and pauses that cardwire setting while in Eco; both come back when leaving Eco. Other desktops are told to unplug the monitor. Untested on a G14 so far.
- Eco: when the NVIDIA GPU is still powered 20 seconds after switching from the GPU panel or the tray, the app says why (cardwire went back to Hybrid, a monitor on its port, apps still using it, runtime power management off, or the NVIDIA driver's runtime power-down disabled). The power state comes from cardwire, which hides the GPU from everything else in Eco.
- Diagnostics: a "dGPU power" section (runtime power state, the NVIDIA driver's runtime power-down, the state of each of the GPU's outputs).
- `camera` is now a valid action for key bindings and `--action` (the handler existed, but the name was refused).

### Fixed

- GPU switches: a process whose name ends in half a character (Linux cuts names at 15 bytes, which splits Cyrillic or Chinese names, as Proton games often have) crashed the check for apps using the GPU. In the root helper this skipped the clean-up after an XG Mobile or dGPU switch, leaving the GPU's device nodes locked and services stopped until a reboot. Names are now read safely everywhere, and the helper puts everything back whatever goes wrong.
- GPU switches: an app was missed when one of its files closed during the check (browsers do this all the time), and apps that only had the GPU's card node open (nvtop, some games) weren't counted, so the root helper refused a switch the app thought was clear.
- Game mode: with asusd, unplugging the charger mid-game left Turbo as asusd's mode for the charger, so every later replug brought Turbo back.
- The brightness keys could change the ScreenPad instead of the main screen on Duo models.
- Mic mute state (Duo LED, the mute message) was wrong when the system language isn't English.
- A fan calibration that failed to start left the fans at full speed in Turbo.
- The keyboard backlight timeout stopped working after a compositor restart, and the audio lighting modes froze after a PipeWire restart, until the app was restarted.
- Saving the config while another part of the app changed it could fail on Python 3.13 and older (the AppImage included).
- "GPU Mode" lighting retried a failing colour change every few seconds while asusd restarted.
- ROG Ally: a MangoHud `fps_limit_method` line was read as the FPS limit and removed when the limit was changed; Auto TDP now also reads the iGPU's power on kernels that only report `power1_input`.
- The root helper's saved GPU offsets could be lost after a power cut during a save.
- Game mode: a process that exited while the app looked for games stopped that check with an error, so a game starting then was noticed a check later.
- Windows froze while slow changes ran: the XG Mobile switch without the live helper (about 40 seconds), Stop GPU Applications, Copy XG Mobile report, Factory Defaults and CPU Boost in the fan window (each can ask for the password), Advanced > Apply, and Extra's Smart, Clamshell, Fn-Lock, Boot Sound, MiniLED and iGPU memory settings. They now run in the background.
- Extra: a setting that failed stayed ticked (or showed the new choice) although nothing changed. It now goes back, and errors name the setting instead of its internal key. The iGPU memory "restart to take effect" notice only appears when the change worked.
- Extra: moving the keyboard brightness slider did a full sensor read on every step.
- GPU panel: hovering over a mode button erased the status line (a switch's progress, "restart to finish").
- Extra: "Keep app window always on top" and "Auto Toggle Clamshell Mode" only appear where the desktop supports them (KDE), instead of doing nothing elsewhere.
- Dialogs: the display-mode change says the laptop restarts now and offers Restart now / Cancel; the update prompt offers Update now / Later / Skip this version (closing it used to skip the version for good); the tray's GPU dialogs use the same wording as the GPU panel, and the tray says when a switch starts.
- Keyboard and screen readers: buttons show a focus ring when reached with Tab, icon-only buttons have names, Calibrate, Max RPM and the Bindings help can be reached with Tab, and controls that are off for a while (Auto Apply, MiniLED with HDR on, Motion Sync at 8000 Hz, the loudness leveler) say why in their tooltip.
- `--action` and `--open` with a misspelled name now exit with code 2 and list the valid names; before, the running app ignored them silently.
- Docs: the command line, config and "not ported" pages match the app again (`--xgm-kde`, `--xgm-report`, `--open speakers`, Max RPM keys, GNOME HDR, overlay CPU power).
- Wording: tooltips describe what a control does instead of the command behind it; US spelling throughout the UI (color, leveler); a typo in the mouse profile import error.
- Extra: the "While a game runs" checkbox sat out of line with the ones above it and was drawn cut off.

## 0.5.5 (2026-12-10)

### Fixed

- XG Mobile with an AMD dock: switching off after a live switch-on still failed, because KWin, Xwayland and logind had the dock's GPU open and the retry from 0.5.4 stopped there (issue #1). The retry now releases a GPU that only the desktop holds, the way it disappears under the desktop when a dock that was on since boot is switched off; apps using it still stop the switch. Only with amdgpu. Untested on real hardware.
- XG Mobile: the "still in use" message said the desktop uses the NVIDIA GPU, also on an AMD dock.

### Added

- XG Mobile report: whether `--xgm-kde` is installed and which GPUs KWin was told to use (`KWIN_DRM_DEVICES`) in this session.

## 0.5.4 (2026-12-10)

### Added

- Fan window: **Max RPM** sets each fan's 100% speed by hand, for when **Calibrate** can't measure it (issue #3). Automatic goes back to the calibrated value, or the one known for the model. A value typed in is kept as it is; a new calibration replaces it. Only the RPM scale changes: fan curves are percentages, so the fans spin exactly as before.

### Fixed

- XG Mobile with the RX 6850M XT dock on laptops without an NVIDIA GPU: after the dock was switched on without a reboot (which now worked for the first time, on a GV301RA), switching it off failed after about 40 seconds and offered the reboot route. When the firmware refuses the switch-off, the helper now tries again with the dock's GPU released first (no process may have it open; drivers unbound, bus reset, devices removed, link disabled), only below the dock's own root port. If that fails too, the GPU is put back. Untested on real hardware so far: reports are welcome (issue #1).
- XG Mobile: a failed switch said "close the apps using the XG Mobile's GPU" whatever went wrong. It now shows the error the kernel gave (for example `EIO`) and how long the firmware call took, and the XG Mobile report lists every switch of the current boot, not only the last one.
- GPU modes: a switch that `cardwire set` accepted but that didn't happen was shown as done (issue #3). The app now checks that cardwire's mode changed and says so when it didn't.

## 0.5.3 (2026-12-10)

### Fixed

- KDE Plasma (Wayland): message boxes weren't centred. KWin doesn't mark Qt's message boxes as dialogs on Wayland, so the window placement script put one titled "G-Helper Linux" (the system-files question, for example) in the main window's bottom-right corner, and others next to the main window. Message boxes, questions and pickers are now centred, with or without a parent window.
- XG Mobile (AMD dock): the dock's root port wasn't remembered when its link came up before the helper cycled it.

### Performance

- The app started in the tray read the sensors every 2 seconds instead of every 10 until its window was opened and closed once, because only hiding the window slowed the poll. In the tray it now uses about a tenth of the CPU it did (measured on a GU605CW: 1.6% → 0.15% of one core).
- Battery level, charger state and CPU temperature are read directly where they're needed (the Aura battery and heatmap modes, GPU switches, mode memory), instead of through a full sensor read that also queried the NVIDIA GPU each time.
- asusd and cardwire properties are read without D-Bus introspection, saving a round trip and an XML parse on each read.

## 0.5.2 (2026-12-10)

### Fixed

- XG Mobile with the RX 6850M XT dock on laptops without an NVIDIA GPU (Flow X13 GV301RA and others): switching on ended with "finishes only after a reboot", because Linux gives the dock's PCIe link about a second to come up and it needs about 8. If the dock's GPU hasn't appeared after a few seconds, the helper now cycles the link on the dock's root port, as the NVIDIA path already does, waits up to 20 seconds and rescans. It only touches an empty PCI bridge whose link is down, and otherwise keeps the reboot answer. Not yet tested on an AMD dock: reports are welcome. Thanks to jkocon for finding the cause (issue #1).

## 0.5.1 (2026-12-10)

### Fixed

- Speakers (Zephyrus G14/G16): the speaker daemon forced the internal mic on every output change, overriding the mic chosen in sound settings (with the speaker fix's software volume, PipeWire no longer sets the codec's input itself). The daemon now selects the input PipeWire chose.
- Speakers: if the tuning filter itself ("Speakers (G-Helper tuning)") became the default output, the headphones were silent, because the filter is bypassed on the headphone jack. The daemon now sets the default back to the laptop's output.
- Speakers: unplugging headphones could blast the speakers at the headphones' volume for a moment. The speakers stay muted while headphones are in, and are unmuted after an unplug only once the speakers' own volume is back.
- Fan calibration: a mode change while the fans ran at full speed (game mode, the charger, a mode hotkey) replaced the full-speed curve, so the fans slowed down and a far too low maximum was measured. Mode changes now wait until the calibration ends, and the fan window locks its mode list, curves and checkboxes meanwhile. The window says what it is measuring and shows the result in RPM.
- Clicking **Calibrate** moved the keyboard focus to **Apply Fan Curve**, which KDE draws with a focus ring.
- On models that take power limits only with a custom fan curve (GU605 and others), **Apply Power Limits** applied the curve while **Apply Fan Curve** stayed unticked and the title said **BIOS Fan Curves**. The two checkboxes are now linked as in G-Helper: power limits tick the fan curve, and unticking the fan curve unticks the power limits, so the checkbox, the title and the chart colours always agree.
- Game mode: when the app restarted while a game was running, the start-up mode restore (new in 0.5.0) put the laptop back in the saved mode until the game ended. The game's mode now stays until the game exits.
- XG Mobile: when the password prompt timed out, a switch that finished right away could be reported as failed, because file times lag the clock by a few milliseconds.

## 0.5.0 (2026-12-10)

### Changed

- GPU modes now need [cardwire](https://github.com/OpenGamingCollective/cardwire), and the app keeps it running. cardwire needs a Wayland session, systemd and the BPF LSM: where it can't run (X11 sessions, kernels without the BPF LSM), the GPU panel has no Eco or Standard buttons any more. The firmware Eco switch (`dgpu_disable`) is gone: it took the dGPU off the PCI bus, which failed whenever the desktop had the card open. At every start the app turns supergfxd off again, undoes a firmware Eco left behind, and enables and starts `cardwired` if it isn't running (no password in the active session). If cardwire doesn't offer Eco after a boot (it started before the NVIDIA driver was ready and didn't mark the dGPU as discrete), the app restarts it once.
- Without cardwire the GPU panel shows **Install cardwire for GPU modes**: it installs cardwire on CachyOS and on Fedora with Terra, and opens cardwire's install guide elsewhere. `install.sh` installs and enables it too, and the AUR package depends on it.
- The app starts in the mode last used on the current power source (Silent on battery, Turbo on the charger, and so on), instead of whatever the firmware booted in (issue #3).
- Updates are checked from the tray as well (hourly, GitHub asked at most every 6 hours), and a new version shows a desktop notification once (issue #3).

### Fixed

- A fan calibration that never reached full speed squeezed the fan scale (fans at 100% shown far above the top line). Results far below the model's known maximum are dropped, with any earlier stored value, and calibration measures for at least 20 seconds (issue #3).

## 0.4.0 (2026-12-10)

### Added

- Extra > Other warns about tools that fight the app over the same settings: TLP, auto-cpufreq and TuneD (with a button that turns them off), envycontrol's NVIDIA blacklist, and a desktop battery-protection limit that differs from the app's (with a button that turns it off).
- Extra > Other: "Copy diagnostics" copies a bug-report text (model, BIOS, kernel, GPU mode, audio profile, services, recent app and kernel log). Host name, user name and home folder are left out, and nothing is sent anywhere. "Report a bug" opens a new GitHub issue. From a terminal: `ghelper-linux --diagnostics`.
- On battery, a notification names an app that keeps the NVIDIA GPU awake (once per app, checked once a minute without waking the GPU), so you can switch to Eco or close it.
- cardwire's Smart mode: Extra > Other > "Standard: NVIDIA GPU only for apps you allow". In Standard, apps then run on the integrated GPU unless ticked in "Apps on the NVIDIA GPU" (cardwire lists each app the first time it asks for the GPU). Optimized uses it too.
- `ghelper-linux --dgpu PROGRAM [ARGS]` starts a program on the NVIDIA GPU: through cardwire when it runs (so Smart lets it through), otherwise with PRIME render offload.
- Extra > Other: "While a game runs (on charger), switch to" a performance mode (Turbo by default). Steam and Proton games, Windows games under Wine, and process names you list under `game_apps` in config.json count. The previous mode comes back when the game exits, unless you changed it meanwhile.
- If the NVIDIA GPU stops responding ("fallen off the bus" in the kernel log), a notification says a restart brings it back.

### Fixed

- G16 (GU605) and ProArt H7606: the start-up check also leaves the dGPU alone while cardwire has it in Eco (a safeguard).
- XG Mobile: a switch that outlasts the app's wait is now always followed to its end (the app's attempt to stop waiting could itself fail once the switch ran as root).

## 0.3.3 (2026-12-09)

### Changed

- GPU mode switches (panel, tray, GPU hotkey, Optimized) run in the background, so the window no longer freezes while the password prompt and the firmware switch take their time. All of them stop the apps on the dGPU in the same order.
- Optimized also applies at start and after waking from sleep, not only when the charger is plugged or unplugged. It leaves the GPU alone while an XG Mobile or a display on the dGPU's own ports is connected.
- After the dGPU wakes (Eco to Standard), the mode's power limits are applied again: NVIDIA power limits and Dynamic Boost don't survive the power-off.
- Virtual machines using the dGPU are never stopped without asking; Eco lists them and asks first.
- Without asusd, on Linux 7.3 and newer: when the kernel refuses a power limit (it does on about 30 models unless a custom fan curve is on), the fan curves already in the firmware are switched on and the limit written again.
- Linux 7.4: Eco waits a few seconds when the firmware is still busy turning the dGPU off, instead of failing.
- After a one-time full charge, the charge limit is checked again for 10 minutes, since asusd can restore a different limit of its own.
- Per-model fixes from Windows G-Helper that were listed but never used, now applied:
  - G16 (GU605) and ProArt H7606: if the dGPU is missing at start although Standard is set, it is powered on again.
  - Some 2025 Strix/Scar and FA506/FX608 models: if the dGPU is still on at start although Eco is set, it is turned off again.
  - Models that need it ("503" models) get the GPU mode chosen in the app set again at start.
  - GU605MI/MV/CR go to Balanced right before sleep and get your mode back after waking; FX507Z resets before shutdown; FX506HC/FA808U leave Eco before shutdown so they boot properly. These use a short systemd-logind delay lock, only on those models.
  - FA507NUR/FA506NCR/FA507NVR show only Ultimate.
  - FA401K: the keyboard backlight works (the firmware's "save" bit is left out, and any model refusing it gets it again without).
  - Keyboards with per-key LampArray lighting keep their boot/sleep lighting settings after G-Helper takes over the lights.
- After waking from sleep, settings are applied once, 3 seconds after wake (like Windows G-Helper), instead of right away and sometimes twice.
- Choosing Optimized turns cardwire's own battery auto-switch off, so the two don't fight. Leaving Eco returns to cardwire's Smart mode if that was on before.

### Fixed

- The ROG/M4 key crashed instead of starting the app when it wasn't running.
- KDE Plasma at a fractional scale (e.g. 150%): the window placement script could re-place a window endlessly until KWin stopped it ("Maximum call stack size exceeded"), also when another KWin script moved the same window.
- Stopping the apps that use the dGPU (Eco, Stop GPU Applications, XG Mobile) could also stop the desktop's compositor when it held the NVIDIA devices, ending the session.
- Updating a git install now reinstalls the system files when the XG Mobile service or its udev rules changed.
- Settings saved at the same moment from different parts of the app (mode switch, update check, GPU switch) could collide and lose one of the saves.
- Speaker fix: if the sound card doesn't switch from 2.1 to stereo in time, you're told to try again, instead of getting a tuning aimed at an output that no longer exists.
- XG Mobile: when the switch takes longer than the app waits (for example after a slow password entry), the app waits for the switch to finish and reports its real outcome. It no longer offers a second switch at the next reboot on top of one still running.
- KDE Plasma: a hung KWin or power-management service can no longer freeze the app; its settings calls give up after 5 seconds.

### Security

- The root helper no longer accepts writes to PCI `remove` and `rescan`. Nothing in the app used them any more (GPU Eco goes through `dgpu off`/`on`), and removing a GPU whose driver is still bound can hang the kernel.

## 0.3.2 (2026-12-09)

### Fixed

- **Woofers silent, only the tweeters playing.** When the sound card was set to *Analog Surround 2.1* (in the desktop's sound settings, and remembered by WirePlumber), the woofers' amps got an empty bass channel. The speaker fix now keeps the card on *Analog Stereo*, and the tuning filter follows the speaker output when it changes.
- **Eco replaced by "Stop GPU Applications".** cardwire only offers its Integrated mode when it recognises the dGPU as discrete, which sometimes fails after a boot. Eco then uses the firmware switch instead of disappearing.
- "Stop GPU Applications" says what it stopped, or that no app was using the dGPU.

## 0.3.1 (2026-12-09)

### Changed

- KDE Plasma: messages, questions and other dialogs open in the middle of the screen instead of next to the main window. The main window and the other windows keep their places. A dialog you drag away stays where you put it.

## 0.3.0 (2026-12-09)

### Added

- **XG Mobile on and off without a reboot** for NVIDIA docks, by [jkocon](https://github.com/jkocon) ([#2](https://github.com/Bansaidnes/GHelper-Linux/pull/2)): the root helper unplugs the card in software around the firmware call, which used to crash or wedge the NVIDIA driver.
- **GPU modes use cardwire**, switching Eco and Standard instantly. supergfxd (archived upstream) is no longer used.
- Eco stops the apps holding the dGPU without asking by default (the toggle stays in Extra).
- **Copy XG Mobile report** in Extra (and `ghelper-linux --xgm-report`): the firmware switches, PCI GPUs with their drivers, the services involved, the live switch's steps and the related kernel and asusd lines, ready to paste into an issue. Read-only.
- `ghelper-linux --xgm-kde`: the KDE opt-in for the live XG Mobile switch, now also from the AppImage.
- **Switch to cardwire** button in the GPU panel while supergfxd runs: installs cardwire, turns supergfxd off and starts cardwire.

### Fixed

- Eco no longer hangs when a service still holds the dGPU.
- With cardwire, Eco no longer fails while Chrome (or another app that restarts its GPU process) is open: the dGPU is blocked first, then the apps are stopped, and they come back on the iGPU.
- The XG Mobile toggle no longer goes through asusd, which queued the switch until the next reboot ([#1](https://github.com/Bansaidnes/GHelper-Linux/issues/1)): it writes the firmware directly, through the live switch or the root helper.
- asusd 6.5 holds GPU firmware switches back and applies them at shutdown, which could undo a switch made in G-Helper. After every GPU or XG Mobile switch, asusd now gets the same values, which empties that queue.
- An XG Mobile switch that the firmware only finishes at a reboot is reported as such, not as done. When the live switch refuses, the app offers to switch at the next reboot through asusd.
- The Updates window shows the asusctl version again (asusctl 6.5 dropped `--version`).
- The RX 6850M XT XG Mobile switches off again (the live switch only handles NVIDIA docks; AMD docks use the firmware switch both ways).
- Eco and Standard are refused while supergfxd runs, since it switched the dGPU back on whenever it restarted.

## 0.2.10 (2026-12-09)

### Changed

- The RX 6850M XT XG Mobile (GC32) is now recognised from its USB name, so it gets the right activation value on the very first switch, with no config setting.

## 0.2.9 (2026-12-09)

### Fixed

- The XG Mobile with a Radeon RX 6850M XT only switched after a reboot. It now gets the activation value Windows G-Helper uses for it (0x101), learned the first time its GPU is seen, so it can switch live on kernels with asus-armoury. If the firmware still switches only partly, the app tells you to reboot. Thanks to the first XG Mobile tester.

## 0.2.8 (2026-12-09)

### Added

- Fuller XG Mobile support, ported from G-Helper. While the dock is plugged in, an **XG Mobile** button joins the GPU modes (before, only the Ally had it), and turning it off asks first and stops the apps on it. The dock gets its start-up handshake, its own fan curve per performance mode in Fans + Power, and its light (on/off in Extra, colour and effect following the keyboard). Untested on hardware: nobody on the project owns an XG Mobile. See [GPU](features/gpu.md#xg-mobile).

### Changed

- The XG Mobile switch in Extra is replaced by **XG Mobile light**. The eGPU is now switched from the GPU Mode panel, which closes the apps on it first.

## 0.2.7 (2026-12-09)

### Added

- At the very first start, when asusd isn't running, the app asks once, in the middle of the screen, whether to set up asusctl. On Arch-based systems (including CachyOS), Fedora and openSUSE, **Install asusctl** installs it with the package manager and starts asusd. Fedora falls back to the asus-linux COPR. Installing asks for your password, and the app then offers to restart onto asusd. If asusctl is installed but stopped, the button starts asusd. Elsewhere it opens the asus-linux.org guide. See [asusctl](getting-started/first-launch.md#asusctl).
- If you choose **Not now**, the same button stays in the Extra window under **ASUS Linux service (asusctl)** for as long as asusd isn't running.

## 0.2.6 (2026-12-09)

### Changed

- The Speakers panel moved under Visual Mode and now looks like Slash Lighting and Laptop Keyboard: a tuning box (Linux default, Flat, Tuned, Bass), an **Equalizer** button, and a **Loudness** switch in the title.
- The equaliser shows the whole curve. Each slider sits at the tuning's gain for its band, marked in red, plus your own change. Double-click a slider to go back to the tuning.

### Fixed

- Switching tunings quickly (or from the panel and the Equalizer window at once) restarted the speaker services each time. Systemd then stopped them, leaving the tuning and the level fix off until the next login. Tunings now switch live without restarting anything or interrupting audio. Changes run one at a time, and a tripped restart limit is cleared.

## 0.2.5 (2026-12-09)

### Added

- A Speakers panel under Screen for the 2024 and later Zephyrus G14 (GA403) and G16 (GU605, GA605). On these laptops Linux maps the volume to the tweeters only, because the woofers' Cirrus amps ignore the codec's Master control. Volume therefore barely changed, and low volumes sounded thin. Any of the panel's modes fixes this: software volume for the card, plus a user service that keeps the hardware levels at 0 dB, switches the internal mic on and bypasses the tuning on the headphone jack. The panel also reports whether the amps' firmware and calibration loaded. Nothing needs root. See [Speakers](features/speakers.md).
- Three tunings: **Flat** (the fix only), **Tuned** (balanced, closest to Windows) and **Bass** (warmer). They come with an optional loudness leveller (LSP compressor and limiter) for Windows-like loudness. The tunings were measured on a GU605CW; on the G14 and AMD G16 they are untested on hardware.
- An Equalizer window: 9 bands from 63 Hz to 16 kHz on top of the tuning, applied live, a loudness switch and **Remove speaker fix**.
- `--speakers flat|tuned|bass|off` on the command line.

## 0.2.4 (2026-12-09)

### Fixed

- Visual modes, colour temperature and gamut had no effect on KDE when Wide Color Gamut was on, because KWin then ignores ICC profiles. The app now turns Wide Color Gamut off while one of its profiles is active, and back on when you choose Disabled.

## 0.2.3 (2026-12-08)

Install with one command, on any distribution:

```bash
curl -fsSL https://raw.githubusercontent.com/Bansaidnes/GHelper-Linux/main/get.sh | bash
```

The AppImage is tested under X11 on Arch, Debian 12 and 13, Ubuntu 24.04 and Fedora (containers), and under Wayland on CachyOS. Git installs on 0.2.2 can update from the app as before.

### Added

- An AppImage, `GHelper-Linux-x86_64.AppImage`, attached to each release. It brings its own Python, Qt, dbus-python, numpy and python-evdev, so nothing needs to be installed, and it runs on any x86_64 distribution with glibc 2.35 or newer, including Ubuntu 22.04 and 24.04, which don't package PySide6. On its first start it sets up the menu entry, autostart, launcher and shortcuts, and asks once to install the root helper, polkit policy and udev rules. It updates itself: **Download Update** downloads the new AppImage, checks its checksum and replaces the old file. See [Install](getting-started/install.md#appimage).
- A one-line install: `curl -fsSL https://raw.githubusercontent.com/Bansaidnes/GHelper-Linux/main/get.sh | bash`. It downloads the latest AppImage to `~/Applications`, checks its checksum, sets everything up (one `sudo` password) and starts the app. Run it again to update; add `-s -- --uninstall` to remove. See [Quick install](getting-started/install.md#quick-install).
- `--install`, `--setup-system` and `--uninstall` for the AppImage, and `--version`.
- The app checks the system files at start. When the root helper, polkit policy, udev rules or GPU unit are missing or older than its own copies (for example after a `git pull` without `install.sh --system`), it offers to install them, once per version.

### Fixed

- The keyboard backlight idle helper now builds on distributions whose wayland-protocols lacks `ext-idle-notify` (Ubuntu 22.04, Debian 12): the protocol file is now part of the repository.
- `install.sh --uninstall` also stops an AppImage copy of the app.

### Documentation

- Debian and Ubuntu: which releases package PySide6 (Debian 13, Ubuntu 26.04) and which need the AppImage. The test suite passes on Debian 13 and Ubuntu 26.04 with their own packages.

## 0.2.2 (2026-12-08)

To get this release from 0.2.1 or earlier, update once by hand with `git pull && bash install.sh`. Those versions only open the releases page. From 0.2.2 on, the app updates itself.

### Added

- In-app update. Clicking **Download Update** fetches the release with `git`, refreshes the user files, reinstalls the system files through `pkexec` only when the release changed them, and restarts the app. It works for git checkouts installed with `install.sh`; packaged installs are told to use their package manager. See [Updating](getting-started/install.md#updating).
- `install.sh --user` and `install.sh --system` run only one half of the install.

### Fixed

- The main window no longer opens squashed the first time after boot. Its height now follows the panels it shows, so a panel that appears later (the Screen panel once the desktop reports its displays) makes the window taller instead of squeezing the others.

## 0.2.1 (2026-12-08)

### Added

- Import custom performance modes from Windows G-Helper's `config.json` with `--import-windows`. See [Performance modes](features/performance-modes.md).
- A **Start nvidia-powerd** button in the GPU tab of Fans and Power. It asks for your password through polkit and starts the service when it has stopped. See [GPU](features/gpu.md).

### Changed

- The Fans and Power window now follows mode changes made anywhere while it is open (main window, tray, hotkey, command line, asusctl, AC/battery switching).
- The red nvidia-powerd warning in the GPU tab is shorter, now that the button does the work.
- `--key` accepts every key you can bind in Extra (`m1` to `m5`, `fn_f4`, `fn_f5`, `fnc`, `fnv`, `fne`, `cc`, `paddle`), so keys no driver reports can run their action from a desktop shortcut. See [Keys and Extra](features/keys-and-extra.md).

### Fixed

- `install.sh --uninstall` removes every shortcut the app added: all three KDE entries and the GNOME custom keybindings. It used to remove only the KDE `Ctrl+Shift+F12` entry.

### Documentation

- This documentation site.

## 0.2.0 (2026-12-08)

The first release for every model G-Helper supports, not only the GU605CW.

### Added

- **Model layer** with upstream's model checks, per-model power-limit tables and fan limits.
- **Backends without asusd:** kernel sysfs fallback for performance modes, asus-armoury power limits, custom fan curves and the charge limit.
- **Desktop layer** for KDE Plasma, GNOME, wlroots compositors and X11: refresh rate, colour profiles, shortcuts, idle detection, window placement.
- **Custom performance modes:** add, rename, remove, base mode; mid-fan chart, RPM axis, fan calibration, the Advanced (Ryzen) tab and the apply sequence from upstream.
- **AMD tuning:** power limits, CPU temperature limit and Curve Optimizer through ryzenadj, re-applied after resume.
- **Keyboard lighting:** Aura families, per-key Custom mode, TUF/Vivobook keyboards, software modes (Heatmap, GPU mode, Battery, Audio), power states and status LEDs.
- **AniMe Matrix and Slash:** pictures, GIFs, clock, audio bars and text; every Slash mode and pattern.
- **ROG Ally:** controller mode, bindings, deadzones, vibration, MangoHud FPS limit and Auto TDP.
- **ASUS mice** and the OMNI receiver.
- **Key bindings** for M1 to M5, the ROG key and Fn combinations, with custom commands; Fn-lock, camera, touchpad, touchscreen, Screenpad and other toggles.
- **Display:** EDID-based gamut and colour-temperature profiles, MiniLED, Overdrive, FHD/UHD, HDR, optimal brightness.
- **Shell:** tray menu and icons, hardware overlay, Updates window, battery health, toast notifications, full command-line parity.
- `--simulate` renders the interface for other laptop models offline.
- `install.sh` package hints for pacman, apt, dnf and zypper, an Arch `PKGBUILD`, and [docs/NOT-PORTED.md](reference/not-ported.md).

### Changed

- The command line rejects unknown modes instead of passing them on.
- The root helper's allowlist grew to cover Fn-lock, cameras, Screenpad and the mute LEDs.

## 0.1 (2026-12-07, not tagged)

The first version: a G-Helper remake for one laptop, the ROG Zephyrus G16 GU605CW.

- Performance modes, fan curves and power limits through asusd, with PPT tuning enabled before power-limit writes.
- GPU power controls, with the measured behaviour of nvidia-powerd explained in the window.
- Keyboard backlight timeout through a Wayland input-idle helper.
- Window placement like G-Helper through a KWin script; the M4 key opens the app.
- A layout that follows G-Helper's own window designs.
