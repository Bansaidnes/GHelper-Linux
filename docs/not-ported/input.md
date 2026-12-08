# Input / Extra: not ported and untested

## Not ported
- **Shift-modifier reverse cycling** (aura / performance with Shift held, `InputDispatcher.KeyProcess`) — a hotkey read from evdev carries no modifier state.
- **Hotkey hook of Ctrl+Shift+F-keys, Alt+F-key profile/XGM/Ally hotkeys** (`KeyboardHook.cs`, `RegisterKeys`) — Windows RegisterHotKey; on Linux the desktop's shortcut settings or the `--mode/--gpu/--action` CLI replace them. M4 and Ctrl+Shift+F5 stay registered through shortcuts.py.
- **Overlay action, ProArt/TUF/Z13 Fn-row remaps, Fn+Esc/Win/Arrow lock events** (`HandleOptimizationEvent`) — Windows Armoury services or desktop-handled keys; the kernel already maps them.
- **M1/M2/M3 and Fn+C reading** — no mainline driver reports them (M3 mic key and Fn+NumpadEnter reach us only when the user rebinds them; Fn+C has no event code). The rows and actions exist; they run via `ghelper-linux --key <name>` from a desktop shortcut.
- **Ally rows** — "Controller Mode" and "FPS Limit" actions call `services/ally.py`; the Ally's own key codes are not mapped (no verified evdev codes).
- **Camera shutter via AsusHotkey.exe, ACPI camera LED, Fn+F10 touchpad hardware write over USB** (`SetCamera`, `ToggleTouchpad`) — Windows tools; Linux uses the asus-wmi `camera` attribute or the USB `authorized` switch, and the desktop for the touchpad.
- **Status LED, NumberPad, CPU core counts, Keystone sound, ASPM / standby networking / hibernate, NV platform services, ACPI scan/test, Asus services panel** (Extra.cs) — Windows-only, or no kernel interface (see docs/NOT-PORTED.md).
- **Optimal display brightness, ELMB, XG Mobile light** — screen-section / no kernel interface.
- **Ambient-light keyboard backlight** — implemented by the lighting stream (services/lighting.py), not duplicated.
- **Mic-mute LED on Duo / Vivobook, Screenpad toggle key (event 106), tent mode** — no event source on Linux.
- **python-evdev** is not required: `backend/input.py` reads the event nodes with `struct` (evdev is only used, if installed, to send Custom key combos through /dev/uinput; otherwise ydotool/wtype/xdotool).

## Needs the root helper (frozen file, patch for the coordinator)
`helper/ghelper-linux-helper` WRITE_RULES must allow, to make these toggles work without a polkit prompt failing:

    (re.compile(r"/sys/devices/platform/asus-nb-wmi/(fnlock_default|camera)"), None),
    (re.compile(r"/sys/bus/hid/drivers/asus/[0-9A-F:.]+/fn_lock"), None),
    (re.compile(r"/sys/class/backlight/asus_screenpad/(brightness|bl_power)"), None),
    (re.compile(r"/sys/bus/usb/devices/[0-9]+-[0-9.]+/authorized"), "usb_video_class"),   # camera fallback; check bInterfaceClass == 0e

(`boot_sound`, `mini_led_mode`, `egpu_enable` and every asus-armoury attribute are already allowed. The Extra window writes armoury attributes through asusd when it has them.)
Also: install.sh's udev rule should make the ASUS keyboard event node (vendor 0b05) readable like the WMI node, for non-KDE/GNOME desktops that read the ROG key from evdev.

## Ported but untested on real hardware
- Screenpad brightness / toggle, MiniLED toggle and combo, MCU powersave, XG Mobile, iGPU memory (`apu_mem`), Fn-lock (`fnlock_default`, hid-asus `fn_lock`), camera toggle: tested against fixtures only (`duo_gx650`); this GU605CW exposes only `boot_sound`.
- Touchpad / touchscreen toggle (KWin InputDevice D-Bus, GNOME gsettings, xinput), tablet-mode service, mic mute (wpctl), screen off, lock, brightness via logind, Custom key sending.
- The Fn+F4 Aura cycle uses `ctl.aura.modes()` and shows the mode names; keyboard brightness keys save `kbd_brightness_ac/_battery`.

- **ROG/M4 key from the keyboard's own event node on desktops without global shortcuts** (wlroots, plain X11) —
  install.sh does NOT add a udev rule giving the user read access to the ASUS keyboard's event node: that node
  carries every keystroke, so a blanket `uaccess` rule would let any process in the session log keys. On KDE and
  GNOME the key arrives through the desktop's global shortcut instead; elsewhere bind the key in the compositor to
  `ghelper-linux --key m4`. The "Asus WMI hotkeys" node (hotkeys only) is readable through
  packaging/70-ghelper-linux-hotkeys.rules.
