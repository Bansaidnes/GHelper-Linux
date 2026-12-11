# Features not ported from Windows G-Helper

Everything in [seerge/g-helper](https://github.com/seerge/g-helper) that G-Helper Linux does **not** do,
and why. The aim is 1:1 parity; an entry lands here only when there is no Linux interface for it
and one can't reasonably be built, or when the feature is a Windows-only concept.

Each entry: **feature** (upstream source) — reason. *Partial* means part of it is ported; the entry says which part is missing.

## Windows-only concepts
- **Windows power plans and power-mode overlays** (`app/Mode/PowerNative.cs`): Linux has no power plans. Each mode maps to the CPU energy-performance preference through asusd instead.
- **PCIe ASPM toggle, standby networking, hibernate-after** (`app/Mode/PowerNative.cs`, `app/Extra.cs`): these are Windows power-plan settings. Linux sets them through kernel parameters and the desktop's power settings.
- **ASUS services start/stop** (`app/Helpers/AsusService.cs`): Armoury Crate and the ASUS services don't exist on Linux.
- **Armoury Crate uninstall tool link** (`app/Settings.cs`): Windows-only.
- **Windows Dynamic Lighting registry and the "Disable Dynamic Lighting" link** (`app/Helpers/DynamicLightingHelper.cs`): Windows-only.
- **Keystone sound scheme** (`app/Helpers/Keystone.cs`): switches a Windows sound scheme.

## No Linux interface
- **Splendid / GameVisual modes** (`app/Display/VisualControl.cs`): *partial*. They run `AsusSplendid.exe`. Only what an ICC profile can express (gamut, colour temperature) is ported.
- **Flicker-free / OLED DC dimming** (`app/Display/ScreenControl.cs`): the kernel exposes no interface for it.
  KDE's `kscreen-doctor output.<name>.dimming.N` looks close but is PowerDevil's idle-dim ratio: PowerDevil's
  Dim Display action sets it and restores it on wake, so a slider there would be undone after every idle dim.
- **Fan hysteresis** (ACPI `0x00110034`, `app/Fans.cs`): no kernel attribute exposes it.
- **CPU core enable/disable** (ACPI `0x001200D2`): mainline `asus-armoury` doesn't expose it.
- **Intel undervolt**: upstream only undervolts AMD, and the voltage MSR is locked on current Intel CPUs.
- **Raw ACPI device scan and DEVS tester** (`app/Extra.cs` debug): these are debug tools that write raw ACPI calls, so there is no safe equivalent.

# By area

Each area also lists what is ported but **untested on real hardware** (development hardware: one ROG Zephyrus G16 GU605CW).

## Performance, fans and power

- **Full Speed mode** (`app/Mode/Modes.cs` InitFullSpeed, `AsusACPI.PerformanceFullSpeed`): VivoBook-only
  firmware thermal policy 3, offered when WMI `VivoBookMode` has bit 0x40000. In mainline `asus-wmi.c` the
  throttle policy stops at 2 (`PLATFORM_PROFILE_MAX 2`), platform_profile offers only quiet, balanced and
  performance, and VivoBookMode is not read. The kernel has no way to request policy 3, so the mode is not offered.
- **XG Mobile 6850M activation value on older kernels** (`GPUModeControl.ToggleXGM`, `xgm_special`): upstream
  enables the Radeon 6850M dock with ACPI 0x101. asus-armoury's `egpu_enable` sends it as value 2 and we use that;
  the older asus-nb-wmi `egpu_enable` only takes 0 or 1, so there the dock gets 1 and the firmware may only switch
  after a reboot. (The XG Mobile fan curve, light and handshake are ported over USB HID: backend/xgm.py.)
- **Fan hysteresis** (`app/Fans.cs`, ACPI `0x00110034`): there is no kernel attribute for it.
- **Fan floor series / SetFanRange fallback** (`app/Fan/FanSensorControl.cs` GetFanFloor, `AsusACPI.SetFanRange`):
  these are WMI calls that the kernel does not expose. Curves are written through `asus_custom_fan_curve` only.
- **Cross Loading, GPU-to-CPU Dynamic Boost, CPU temp limit 0x9E** (`app/Fans.cs`, `AsusACPI.cs`): asus-armoury
  has no attributes for them. The Intel CPU temperature limit has no Linux path. AMD uses ryzenadj `--tctl-temp`.
- **ppt_platform_sppt** (asus-armoury): upstream has no control for it, so it is not shown.
- **Manual mode for G733** (`app/Mode/ModeControl.cs` manual fan mode): there is no kernel interface for it.
- **StatusMode / mode_command hooks** (`app/Mode/ModeControl.cs`): the Windows status LEDs and the
  per-mode shell commands are not ported.
- **Ryzen "Read Limits"** (`app/Ryzen/RyzenControl.cs`): needs `ryzenadj -i`, which the helper refuses.
- **Per-core Curve Optimizer** (`cpu_uv_cores`, `app/Pawn/RyzenSmu.cs` SetCoPer): upstream sets it from config
  only, with no UI. ryzenadj applies one `--set-coper` per run, and Raphael needs CCD-encoded selectors.
  Untestable without hardware, so only the all-core and iGPU offsets are ported.
- **Periodic Ryzen re-apply timer for Renoir/Mobile APUs** (`app/Mode/ModeControl.cs`): limits are re-applied
  on mode change, AC change and resume only.
- **AMD dGPU controls**: upstream has no UI for them. `backend/amdgpu.py` (OD table parse, core offset,
  sclk/mclk caps, power cap) is backend only.
- **Fan chart keyboard navigation** (`app/Fans.cs` arrow keys on the selected point): mouse only.
- **Windows power mode overlays per custom mode** (`app/Mode/PowerNative.cs`): these map to EPP through asusd
  and are hidden when asusd is not running.
- **Main-window fan % raising the stored maximum** (`app/Fan/FanSensorControl.cs`): the per-model max is set
  through `sensors.set_fan_max_rpm`, but the main window doesn't raise it on a higher reading yet.
- **Fan curves on models without `asus_custom_fan_curve`** (`app/Fans.cs` shows the charts anyway): the charts
  are read-only, and Factory Defaults, Clamp, Calibrate and Apply Fan Curve are hidden.

### Ported but untested on real hardware
- ryzenadj limits, temperature, CPU/iGPU Curve Optimizer (fixtures and argument validation only)
- Setting the mode through power-profiles-daemon/tuned-ppd D-Bus (no asusd); read-only probing on GU605CW
- Mid fan (pwm3) curve writes (GA403 fixture)
- Fan calibration (Turbo plus 100 % curves, 15 s)
- Reset-required path (GA403UV-style models): switch to balanced, then the target mode
- amdgpu OD writes
- nv_tgp on models other than the GU605CW: shown as base + offset because asus-armoury reports
  min == nv_base_tgp. On the GU605CW it is measured as watts added to the 80 W base (drawn only while
  nvidia-powerd runs); other models are not measured.

## Keyboard lighting (Aura) and LEDs

Ported: `app/USB/Aura.cs` (mode lists per family, colours 1/2, speed, brightness, power zones, direct colours,
software modes), `app/USB/AsusHid.cs` (0x5D/0x5A transport, probe), `app/USB/AsusLampArray.cs`,
`app/Peripherals/Keyboard/AuraKeyboardLayouts.cs` (laptop layouts), `app/AuraKeys.cs` + `app/UI/KeyGrid.cs`,
the keyboard parts of `app/Settings.cs`, the backlight parts of `app/Extra.cs`, `AsusACPI.TUFKeyboard*`
and `app/Input/AmbientLight.cs`. Backends: asusd Aura D-Bus, then kernel `kbd_rgb_mode`/`kbd_rgb_state`,
then hidraw (only while asusd isn't running).

### Not ported

- **Ambient mode on Wayland** (`Aura.cs` CustomRGB.ApplyAmbient): the mode needs a screen grab several times a
  second. On Wayland the only portable route is the xdg-desktop-portal ScreenCast interface: it asks the user
  to pick a screen (once per session, or once ever on portals that honour `persist_mode=2` restore tokens),
  and it delivers frames as a PipeWire stream, which needs a PipeWire/GStreamer consumer this Python app doesn't
  have. KWin's `org.kde.KWin.ScreenShot2` returns a frame without a prompt but only to applications whose
  desktop file lists it in `X-KDE-DBUS-Restricted-Interfaces`. The desktop file now declares it, but the
  ScreenShot2 capture path isn't written yet, so the mode is offered on X11 sessions only, where `QScreen.grabWindow` works, and hidden elsewhere.
- **Windows Dynamic Lighting effects** (`DynamicLightingHelper.cs`, used for `IsDynamicLightingOnly` models
  S560 / M540 / UX760): Windows-only API. Those models get upstream's reduced mode list and the regular 0x5D
  messages, which is untested on them.
- **LED Status Indicators** (`Extra.cs` checkStatusLed, ACPI `0x000600C2`, `auto_status_led`): no kernel
  interface exposes this ACPI device.
- **Mic-mute / mute LEDs** (`InputDispatcher.MuteLEDInit`, ACPI `MicMuteLed`/`SoundMuteLed`): nothing to port.
  asus-wmi registers `platform::micmute` and `platform::mute` with the `audio-micmute` / `audio-mute` triggers,
  so the kernel follows ALSA's mute state itself. `backend/leds.py` reports them. If a user cleared the trigger,
  the app can't restore it, because the root helper's allowlist only covers `asus::*` LEDs. Duo keyboards
  (HID `5A D0 7C`) are ported: the service follows the default source's mute state through `pactl`.
- **Camera LED** (`AsusACPI.CameraLed`): only read (`leds.camera_led()`), as upstream only reads it for the
  camera toast. The camera toggle itself belongs to the hotkeys stream.
- **Peripheral color streaming** (`PeripheralsProvider.StreamMouseColor`): see the mice section. Mice do follow
  the keyboard's mode, color and speed when "Sync with laptop" is on (`SyncMiceWithKeyboardAura`). (The XG Mobile light, `XGM.LightMode`, is called from Aura.apply like upstream.)
- **Session lock pause** (`Aura.sessionLock`): upstream stops Ambient/Audio updates while Windows is locked.
  Updates continue on Linux, but stop while the backlight is off (idle timeout or lid closed).
- **AsusLampArray while asusd runs**: asusd owns the keyboard's hidraw node and has no LampArray API, so
  LampArray direct colours (and the lamp-based key grid) are used only by the hidraw backend. Under asusd,
  software modes go through `DirectAddressingRaw` (0x5D packets) instead.
- **AuraProbe under asusd**: the probe writes to the keyboard, so it runs only on the hidraw backend. Under
  asusd the family comes from asusd's `SupportedBasicModes`/`SupportedBasicZones`/`SupportedPowerZones`, and
  ISO layout, RGB wheel and the "one-zone red" white flag can't be detected. ISO users can force a layout
  with `aura_layout`.
- **External keyboard layouts** in `AuraKeyboardLayouts.cs` (Azoth, Falchion, Strix Scope, Claymore, TUF K3/K7,
  ...): these belong to the peripherals stream. Only the laptop layouts are ported.

### Ported but untested on real hardware

Only the GU605CW (asusd, single-zone RGB, LampArray with one lamp) was available, and read-only.

- Every write path: asusd `LedModeData`/`Brightness`/`LedPower` through the facade, `DirectAddressingRaw` for
  software modes (asusd writes the rows as output reports, where upstream uses feature reports for 0xBC),
  kernel `kbd_rgb_mode`/`kbd_rgb_state`, every hidraw packet (mode, power 0xBD, direct 0xBC per-key / 4-zone /
  rear strip, brightness 0x5A, Ally, ProArt init, Z13 init, RGB wheel), and the LampArray probe and multi-update.
  The packet bytes are tested against upstream's builders; delivery to the device is not.
- Strix per-key Custom mode, Gradient, Zone Test and the per-key editor: rendered against a G634 fixture only.
- Audio Spectrum / Pulse: `audio.shared()` is rebinned into upstream's eight 750 Hz bands; the brightness curve
  is upstream's. Not checked against the Windows look.
- Z13 rear light (PID 0x18C6) and its Settings panel (never rendered: there is no Z13 fixture), Ally lighting,
  Duo mic-mute LED, ambient light sensor (IIO `in_illuminance_*`).
- Ambient mode's X11 screen grab (`QScreen.grabWindow`): never run, since this machine runs Wayland.
- Software modes under asusd assume the daemon has `DirectAddressingRaw`. Nothing probes for it first; if it's
  missing, the call fails and is logged.
- Lid close/open backlight handling, and re-applying power flags on AC plug/unplug for the per-zone
  "Battery" boxes.

## AniMe Matrix and Slash

### Not ported
- **ROG matrix font download** (`app/AnimeMatrix/MatrixFont.cs`): upstream downloads the ASUS "ROG Font" MSI and unpacks it. We use the font if it is already installed ("AniMe Matrix Font" / "ROG Fonts v1.5"), otherwise a bold monospace fallback, as upstream does when the download fails. Installing the font is left to the user.
- **Windows fonts in the Text tab** (Arial, Segoe UI, Consolas, Impact): the names are kept, but fontconfig substitutes whatever is installed.
- **AniMe built-in sleep / shutdown / startup animation choice** (`matrix_sleep`, `matrix_shutdown`, `matrix_startup`): upstream has no UI for them either; they are read from the config file, defaults as upstream.
- **WASAPI loopback visualiser values** (`AudioVisualizer`): replaced by the shared `parec` capture (`audio.py`). Bar heights are an approximation of upstream's scaling, not byte-identical.
- **Slash `AudioSpectrum` mode** (SlashMode 22): implemented in the service, but upstream does not list it in the combo either, so it is only reachable through `matrix_running` in the config.
- **Slash custom static pattern editor**: upstream has none; the pattern is read from `slash_custom` (hex bytes joined by `-`), as upstream.
- **Hotkey cycling of matrix brightness** (`CycleMatrix`, `Settings.cs`): `MatrixControl.cycle_brightness(delta)` exists; wiring it to a key belongs to the hotkeys code.
- **Windows power-line / lid event sources**: replaced by `events()` (sysfs power supply and `/proc/acpi/button/lid`).

### Behaviour that differs on purpose
- The saved state is only re-applied at start-up if `matrix_brightness` exists in the config. Upstream's default is brightness 0, which would switch a Slash off on first launch. On a Slash the first read seeds brightness and mode from asusd.
- Slash built-in animations, brightness, interval and the boot / sleep / low battery / on-battery / lid flags go through asusd; hidraw is used for custom frames (Static, Battery level, Audio), FX1-3, Dark and the records asusd has no property for (battery indicator, dim on low battery, sleep pattern). Those three controls are hidden when no hidraw node is readable.
- The Matrix window is opened by the Anime Matrix panel itself (placed left of the main window), because the main window only exposes `open_slash`.

### Ported but untested on real hardware
- Everything AniMe Matrix: no AniMe laptop was available. Packets, geometry (row-start totals GA401 1245, GA402 1449, GU604 table runs past its buffer exactly as upstream) and rendering are checked against the upstream source in tests, not on a panel.
- asusd `Anime.Write` path: taken only when introspection shows signature `(ays)` (data, AnimeType), padded to 1254 / 1881 / 810 bytes from asusctl's `data_length()`. The mapping of G-Helper's linear LED buffer onto asusd's panes is assumed identical. Otherwise hidraw 0x5E is used.
- AniMe brightness / display / built-in control through asusd properties (`Brightness`, `EnableDisplay`, `BuiltinsEnabled`) when hidraw is not accessible.
- Slash: FX1-3 and Dark modes, sleep pattern, battery level indicator, dim on low battery, SetMode via hidraw, `Init` before leaving a software mode.
- Slash on a SlashLong model (35 LEDs) and on the 193B/0x5E variant.
- Verified live on the GU605CW: one custom frame (battery pattern at 50 %) was sent over `/dev/hidraw3`; the animation was then restored through asusd (Mode 0x1A, brightness 255, enabled). Whether the LEDs actually showed the frame could not be seen, so the restore needs a visual check. Opening the Slash window also issues record-request packets (D2 02 01 08 <region>) to read the flags, as upstream does.

## Hotkeys, bindings and Extra

### Not ported
- **Shift-modifier reverse cycling** (aura / performance with Shift held, `InputDispatcher.KeyProcess`) — a hotkey read from evdev carries no modifier state. Bind `ghelper-linux --mode prev` or `--aura prev` to a desktop shortcut instead.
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

### Ported but untested on real hardware
- Screenpad brightness / toggle, MiniLED toggle and combo, MCU powersave, XG Mobile, iGPU memory (`apu_mem`), Fn-lock (`fnlock_default`, hid-asus `fn_lock`), camera toggle: tested against fixtures only (`duo_gx650`); this GU605CW exposes only `boot_sound`.
- Touchpad / touchscreen toggle (KWin InputDevice D-Bus, GNOME gsettings, xinput), tablet-mode service, mic mute (wpctl), screen off, lock, brightness via logind, Custom key sending.
- The Fn+F4 Aura cycle uses `ctl.aura.modes()` and shows the mode names; keyboard brightness keys save `kbd_brightness_ac/_battery`.

- **ROG/M4 key from the keyboard's own event node on desktops without global shortcuts** (wlroots, plain X11) —
  install.sh does NOT add a udev rule giving the user read access to the ASUS keyboard's event node: that node
  carries every keystroke, so a blanket `uaccess` rule would let any process in the session log keys. On KDE and
  GNOME the key arrives through the desktop's global shortcut instead; elsewhere bind the key in the compositor to
  `ghelper-linux --key m4`. The "Asus WMI hotkeys" node (hotkeys only) is readable through
  packaging/70-ghelper-linux-hotkeys.rules.

## ROG Ally

Ported: controller mode (Auto / Gamepad / Mouse / Skip cycle), all 18 button bindings with primary and secondary
action (148 binding codes), turbo repeat, stick and trigger deadzones, vibration strength, Disable Controller,
Enhanced Vibration and the second vibration report (Xbox Ally), Reset, stick emit report, keyboard backlight
cycle, FPS limit (MangoHud), Auto TDP, Handheld window, panelAlly. Backend: `backend/ally.py`, service and runtime:
`services/ally.py`, UI: `ui/sections/ally.py`, `ui/handheld.py`. Settings are upstream's AppConfig keys under `ally`
in the config file.

### Not ported
- **AMD overlay button (buttonOverlayAlly, Settings.cs)** — the Windows AMD Adrenalin overlay does not exist on Linux.
- **Real FPS counter for Auto controller mode and Auto TDP (AmdGpuControl.GetFPS)** — ADLX is Windows-only. Auto mode
  switches to Gamepad when the iGPU busy % (amdgpu `gpu_busy_percent`) is above 15 for 3 samples (upstream also
  requires FPS > 0); Auto TDP steers by iGPU busy % and APU power instead of FPS against the limit.
- **FPS limit without MangoHud (AmdGpuControl.SetFPSLimit, Radeon Chill)** — the limit is written to
  `~/.config/MangoHud/MangoHud.conf` (`fps_limit`) and only applies to games started with MangoHud; the button is
  hidden when MangoHud is not installed.
- **Controller-mode / FPS-limit / Auto-TDP hotkeys on the Ally's own buttons (ToggleModeHotkey, BindToggleMode and
  friends)** — the firmware sends those key codes as keyboard events; `AllyControl.toggle_mode_hotkey()` and
  `toggle_fps()` exist but no Linux input listener is wired to the Ally's buttons. Bind
  `ghelper-linux --action controller` or `--action ally_fps` to a desktop shortcut instead.
- **Binding actions that are Windows shortcuts (Task Manager, Win-Tab, AMD Overlay, Project Mode...)** — the codes
  are sent unchanged (the firmware emits the key combination); what they do depends on the desktop.
- **SetBacklightAuto on init (InputDispatcher)** — the Ally keyboard backlight is only cycled, not auto-dimmed.
- **Upstream Handheld bug fixed rather than ported** — Handheld.cs registers the left stick as `ll` but
  AllyControl reads `bind_ls`, so left-stick bindings never took effect; `ls` is used for both.
- **Joystick / trigger response curves, anti-deadzone** — not present in upstream; nothing to port.
- **Overlay-style placement of FPS Limit / AutoTDP** — upstream shows them in the GPU panel (tableAMD); they sit in the
  Ally panel here to keep the GPU section independent.

### Defers to other daemons
When HHD (`hhd`) or InputPlumber (process, or `org.shadowblip.InputPlumber` on the system bus) is running, no HID
report is written and the panel shows a note instead of the controller mode / Controller buttons.

### Ported but untested on real hardware
Everything: no Ally was available. Packet layouts are checked against the byte sequences in AllyControl.cs only.
- The hidraw interface choice (every ASUS device with feature report 0x5A, like AsusHid.FindDevices) and the
  Xbox Ally product ids (fixture uses 0x1B6E, a guess from upstream's PID list; detection is by DMI `RC73`).
- Auto controller mode, Auto TDP limits through asus-armoury (`ppt_pl1_spl`, `ppt_pl2_sppt`, `ppt_pl3_fppt` for
  PPT_APUA3 / APUA0 / APUC1) or ryzenadj, resume re-apply.
- Keyboard backlight through asusd's Aura brightness.

## ASUS mice and peripherals

The AsusMouse protocol is ported over hidraw (`ghelper_linux/backend/peripherals/`): every upstream mouse model
class (63 specs, data-driven), wired, wireless and OMNI receiver variants, the DPI/polling/lighting/button/energy
controls, GMP1 profile import/export, hotplug by polling `hid.find_all` every 3 s and a battery refresh every 20 s.
The panel on the main window shows one button per connected device (battery %), and each opens a settings window laid
out like `AsusMouseSettings.Designer.cs`.

**libratbag / ratbagd (Piper) coexistence.** G-Helper's protocol is independent of libratbag. Both can address the
same mouse; if Piper or `ratbagd` is running, changes made there can be overwritten by G-Helper (and the other way
round) because each only writes what the user changes. Stop `ratbagd` if the two fight over a device. Reads and
writes use the hidraw node directly and need access to it (`packaging/70-ghelper-linux-hid.rules`, installed by
`install.sh`, tags every ASUS `0b05` hidraw device `uaccess`, mice and the OMNI receiver included).

### Not ported
- **Keyboards** (`AsusKeyboard.cs`, its model classes, Omni keyboard handling): keyboards in the receiver's pair list are skipped.
- **Headsets other than the ROG Delta S** (`Models/DeltaII.cs`, `Pelta.cs`, `CetraRgb.cs`, `CetraSpeedNova.cs`,
  `StrixGo24.cs`, and Clavis as a product): the Delta S is ported (`backend/peripherals/headset.py`, lighting,
  music mode, AI noise cancellation, reset, Sync with laptop). The equalizer, sidetone, voice prompt, ANC, Dirac,
  microphone type, battery and power settings exist only on the models that aren't ported.
- **StrixArion** (`Mouse/Models/StrixArion.cs`) — uses SCSI vendor commands (sg), not hidraw; no safe way to test it here.
- **StrixEvolve** (`Mouse/Models/StrixEvolve.cs`) — not part of upstream's detection list either.
- **Button combos group** (`Mouse/Bindings` Combos, F13-F24 chords) — needs a synthetic-keyboard output path that Wayland/X11 differ on.
- **Input-report event listener** (`PeripheralEventListener`, profile/DPI button feedback) — replaced by a 2 s profile poll while the mouse window is open.
- **Mouse color streaming from the lighting engine** (`StreamMouseColor`) — mice take the keyboard's mode, color and speed when it changes (`sync_mice_with_aura`, "Sync with laptop"), but the per-frame colors of the app-driven modes (music, heatmap, ambient) aren't streamed to them: `Peripherals.stream_color` exists, the lighting service doesn't call it yet.
- **Hotplug by udev events** (HidSharp device-list change) — hidraw has no change event without udev bindings, so it is polling-based.
- **Windows-only battery/power-saving popups and tray icon battery** (`PeripheralsProvider` notifications) — no tray battery surface here; only the panel percentage ("mouse_battery" config, on by default).

### Ported but untested on real hardware
No ASUS mouse was available; only the laptop keyboard (0b05:19b6) exists, and it is never written to. All of this
is verified against upstream byte sequences and the fixture's fake firmware only.
- Every mouse model (packet layouts, quirk flags, battery scales, DPI increments).
- The OMNI receiver: pair-list query (`01 A0 00 00`), booster query (`03 7D 20 02`), report 0x03 transport and the extra 125-8000 Hz rates.
- The "pink" lighting offset quirk (9-byte blocks, a faithful port of what looks like an upstream offset bug).
- Balteus Qi and dock lighting, Gladius rainbow speed bytes, Impact lighting.
- Interface and report-id matching on Linux (`mi_NN` mapped to the USB interface number, `colNN` to the report id).
- Request/response over hidraw, including the report-id-0 handling (the kernel strips the leading 0 on write; it is re-added on read).
- Profile import (reads every field at its exported offset; upstream skips the debounce byte and reads acceleration from the wrong place).
- Hot-unplug and wake-from-sleep re-detection.

## Screen and visual modes

Upstream: `app/Display/*` (ScreenControl, VisualControl, ScreenCCD, ColorProfileHelper, ScreenELMB, ScreenNative) and the
`panelScreen` / `panelGamma` panels of `app/Settings.cs`.

### Not ported
- **Splendid / GameVisual presets Racing, Scenery, RTS/RPG, FPS, Cinema, E-Reading** (`VisualControl.cs`) — they are
  tone and saturation curves inside `AsusSplendid.exe`, which only exists on Windows. A display profile cannot desaturate
  (E-Reading) and the curves are not documented. Kept: Default, Vivid (native gamut), Eyecare (Night Light, warm VCGT
  otherwise), Disabled (Vivobook/ProArt list: Default, Vivid, Manual = the temperature combo, Eyecare).
- **"Download Color Profiles" button and the ASUS ICC packs** (`ColorProfileHelper.cs`, dlcdn-rogboxbu1.asus.com) — not
  implemented. The packs are Splendid emulation profiles: loaded as a display profile they would tell colour-managed apps the
  panel *is* sRGB/P3 with nothing doing the conversion, so colours would be wrong. We generate the profiles from the panel's own
  EDID primaries instead, offline. (If the opt-in download is wanted later it must store under `~/.local/share/ghelper-linux/icc`
  and only be used for its measured primaries.)
- **Flicker-free dimming slider on OLED models** (`VisualControl.SetBrightness`, Splendid dimming commands) — no kernel or
  desktop interface; there is nothing for `asus-armoury` to expose (live attribute list on a GU605CW: boot_sound,
  charge_mode, dgpu_disable, gpu_mux_mode, nv_*, panel_overdrive, ppt_*; no dimming attribute).
- **ELMB** (`ScreenELMB.cs`, models G835LXG/G835LWG) — upstream writes DPCD register 0x44C through the Intel/NVIDIA AUX
  channel. On Linux that is `/dev/drm_dp_aux*`, which needs root; the root helper has no entry for it. Decision: not added. Raw DisplayPort AUX writes from a root helper can put a
  panel in a bad state, and nobody here has a G835 to verify the register; revisit with a tester who owns one.
- **HDR Control button** (`ScreenControl.SetHDRControl`, ACPI `ScreenHDRControl`) — no kernel attribute. HDR itself is a
  toggle (below).
- **"Visual Modes are not available when HDR is active" label click-through** (`LabelVisual_Click`, forceVisual) — the
  visual combos simply stay hidden while HDR is on; nothing is applied meanwhile.
- **DisplayP3 as a separate gamut** — same primaries as DCIP3 here (D65 white), so only "Gamut: DCIP3" is listed.
- **Windows-only plumbing**: ScreenCCD/ACM (Advanced Color), `RefreshFlag` registry value, `ScreenNative` (user32
  EnumDisplaySettings), `SetOLEDPowerOptimization` (AMD driver flag), `AsusSplendid` init/dimming registry (`ActiveGVStatus`).
- **HDR toggle on wlroots and X11**, **visual modes / gamut / colour temperature on wlroots** — the compositors have no HDR
  or ICC-profile interface (wlroots), or no HDR at all (X11); the controls are hidden there. Overdrive, MiniLED, FHD/UHD and
  the refresh buttons do work (X11: xrandr; Sway/Hyprland: wlr-randr / hyprctl).
- **Gamut/profile only matters to colour-managed pipelines.** KWin (Plasma 6.4+) applies the profile to the whole desktop;
  GNOME applies the VCGT (colour temperature) and exposes the profile to colour-managed apps, but Mutter does not convert
  untagged sRGB content. *Partial* port on GNOME/X11 for the gamut combo.

### Ported but untested on real hardware
- Gamut, colour temperature and Eyecare on KDE were only exercised read-only (profile generation, `kscreen-doctor` flags
  checked against libkscreen's source); the profile was validated with lcms but never loaded into KWin on this machine, and
  whether this Plasma honours the VCGT tag is read from KWin's source (`IccProfile::vcgt`), not seen on screen.
- colord path (GNOME, X11 with a colour daemon): written against the colord D-Bus XML; colord is not installed on the dev
  machine, so only a mocked bus was tested.
- GNOME HDR (Mutter `color-mode`, GNOME 48+), GNOME Night Light for Eyecare, GNOME per-monitor property carry-over.
- MiniLED button on 2- and 3-state panels (values follow the kernel's `mini_led_mode`: 0 one zone, 1 multi zone, 2 multi zone
  strong; upstream's ACPI numbering differs and is not used), FHD/UHD (`panel_hd_mode`, asks, writes, reboots),
  HDR toggle on KDE (this panel is HDR-incapable) and the optimal-brightness switch (`screen_auto_brightness`; the Extra window
  owns its combo box, the service applies the saved value).
- Auto refresh now also drives Overdrive (on at AC, off on battery) as upstream's `AutoScreen` does.

## Tray, updates, battery, overlay, CLI

### Not ported

- **FPS counter in the overlay** (Helpers/OSDBase.cs, ETW) - needs ETW; MangoHud/FPS is out of scope. Logged only.
- **Overlay drag, Ctrl+Shift+Alt hotkeys and wheel resize** (Helpers/OSDBase.cs) - Wayland gives no global input or client-side positioning; a four-corner position setting in the overlay config stands in.
- **Foreground-game detection for "game only"** (Helpers/OSDBase.cs) - replaced by a heuristic (wine, reaper, gamescope processes), not window focus.
- **CPU package power in the overlay** (Helpers/OSDBase.cs) - *Partial*: RAPL energy counters are root-only on current kernels, so it is shown only where they can be read.
- **Overlay exclude list** (Helpers/OSDBase.cs) - depends on foreground-process lookup.
- **Upstream cpu/gpu/uv/services/colors/autoupdate CLI args** (Program.cs) - `--open` and `--tab` cover the windows; services and colors are Windows-only.
- **Auto-download and self-update** (Updates/AutoUpdateControl.cs) - *partial*. Upstream downloads a zip and swaps the exe with PowerShell. The AppImage does the same: it downloads the release's AppImage, checks it against the release's SHA-256, renames it over itself and restarts. A git checkout installed with install.sh updates itself instead (fast-forward to the release tag, `install.sh --user`, `pkexec install.sh --system` when root files changed, restart). Distribution packages are left to the package manager.
- **Donate button, Armoury/Smart Display handling** (Settings.cs) - Windows-only.
- **SetAsusChargeLimit registry and ASUS service** (Battery/BatteryControl.cs) - Windows registry; asusd or sysfs is used instead.
- **powercfg battery HTML report** (Battery/*.cs) - replaced by an in-app dialog.
- **Windows driver store and driver table in Updates** (Updates.cs) - replaced by a Linux software table (NVIDIA, amdgpu, firmware, kernel, asusctl, cardwire).
- **MCU and firmware version comparison** (Updates.cs) - no equivalent source on Linux.
- **Task Scheduler startup** (Helpers/Startup.cs) - replaced by an XDG autostart entry plus a systemd user unit for the charge limit.
- **Per-monitor toast DPI, narrator** (ToastForm.cs) - Windows-only.
- **Ally AMD overlay button** (Settings.cs) - opens the overlay config here instead.
- **Overlay and OSD placement outside KDE** - placement relies on the KWin script; other compositors only get hints.
- **Lighting hook to Peripherals.stream_color** - the per-frame colors of app-driven lighting modes aren't sent to mice. Mode, color and speed changes are (`sync_mice_with_aura`).

### Ported but untested on real hardware

- Tray icon rendering, tooltip and menu on a real KDE panel.
- Overlay always-on-top and placement through KWin on Wayland.
- Charge-limit systemd user unit at boot.
- NVML VRAM and clock readings in the overlay.
- Battery health and wear values on real packs.
- GitHub release check against the live API.
- Updates window serial lookup through the helper.
- `X-KDE-DBUS-Restricted-Interfaces=org.kde.KWin.ScreenShot2` in the desktop file (KWin may match the caller's exe against the Exec line).

## Desktop integration

What each desktop lacks in the desktop abstraction layer (`ghelper_linux/desktop/`). Override detection with `GHELPER_DESKTOP=kde|gnome|wlroots|x11|generic`.

### GNOME
- **Clamshell mode toggle** (GNOME) — lid handling lives in logind (`HandleLidSwitchExternalPower`), which can't be changed without root and has no per-user GNOME setting.
- **Window placement (bottom-right, sub-windows to the left)** (GNOME) — Mutter has no scripting API for third-party window rules; the GNOME Shell extension route needs a separate extension.
- **Visual modes (Vivid / sRGB / Eyecare)** (GNOME) — Mutter exposes no per-output colour-profile-source switch; Night Light alone can't reproduce the modes.
- **Keyboard shortcuts take effect only after gsettings registration** (GNOME) — they are custom keybindings (`ghelper-linux-*` entries); other custom bindings are left untouched.

### wlroots (Sway, Hyprland, river, labwc, ...)
- **Global shortcuts** (wlroots) — no compositor-independent API; bind keys in the compositor config (for example `ghelper-linux --mode next`). The GlobalShortcuts portal is tried as a fallback.
- **Clamshell mode** (wlroots) — lid handling is logind/compositor config, not changeable from a user app.
- **Window placement** (wlroots) — no shared protocol for placing another client's window.
- **Visual modes and HDR** (wlroots) — no compositor-neutral colour-management control.
- **Keyboard backlight timeout** (wlroots) — works only on compositors implementing `ext-idle-notify-v1` and when `idle-helper` is built.

### X11
- **Global shortcuts** (X11) — no portal on plain X11 window managers; bind keys in the WM or DE.
- **Clamshell mode, window placement, visual modes, HDR** (X11) — no equivalent interface.
- **Refresh rate on a panel with several modes of the same size** (X11) — the rate is set with `xrandr --rate`, so the panel must expose the rate as an xrandr mode.

### KDE Plasma
- **HDR toggle** (KDE) — only on panels `kscreen-doctor` reports as HDR capable (the ROG Zephyrus G16 panel reports "incapable").

### XDG GlobalShortcuts portal (fallback everywhere except KDE)
- **Portal shortcuts outside the running app** (all) — best effort: the portal session lives only while the GUI process runs, so `python -m ghelper_linux.shortcuts` (run once by install.sh) cannot keep them.
- **Portal shortcuts without PyGObject** (all) — dbus-python only delivers signals through a GLib main loop, which needs PyGObject.
- **Portal shortcuts on desktops whose portal backend lacks GlobalShortcuts** (all) — registration silently returns False.

### Generic (unknown desktop)
- **Refresh rate, HDR, visual modes, clamshell, placement, shortcuts** (generic) — nothing to talk to; only OSD toasts via `org.freedesktop.Notifications` work.

## Sensors, GPU discovery and the root helper

- **AMD iGPU detection** relies on `boot_vga` or being on PCI bus 00. Ryzen iGPUs normally sit on a
  non-zero bus, so an AMD iGPU is only recognised as integrated while it is the boot GPU. A hybrid
  laptop in dGPU-mux mode where the NVIDIA GPU is boot VGA could list the AMD iGPU as a "dGPU"
  candidate; `pci.dgpu()` prefers NVIDIA, which hides this, but an AMD-iGPU + AMD-dGPU laptop with the
  dGPU as boot GPU is untested (no hardware).
- **Intel Arc / Intel dGPU** sensors are not read (no hwmon/power parsing); only discovery works.
- **NVIDIA readings need NVML.** Nouveau / no proprietary driver gives no GPU temperature.
- **Dedicated GPU power-limit / clock tuning on AMD** is allowlisted in the helper
  (`pp_od_clk_voltage`, `power_dpm_force_performance_level`) but no backend code uses it yet.
- **Process detection for Eco switching** only checks `/dev/nvidia*` and the dGPU *render* node.
  Compositors and X servers (kwin, Xorg, gnome-shell ...) are excluded from the DRI match so the app
  can never offer to kill the session; they can still hold the card node and block a switch, which
  the root helper's `dgpu off` then reports by name. Other users' processes are invisible without root.
- **`ryzenadj`** is passed through with integer-only allowlisted flags; no range checks per CPU
  generation (RyzenAdj itself rejects unsupported values). Hex values and `--info`-style read flags are
  refused. Per-model limits belong to the model layer.
- **`asus-nb-wmi` attributes**: `dgpu_disable`, `egpu_enable` and `gpu_mux_mode` are writable through the
  helper as requested; Eco and Standard use the helper's `dgpu off|on`, which stops the services holding the card first.
- **Helper `write`** only handles single-attribute writes; the `asus_custom_fan_curve` hwmon is
  matched by *name* of the resolved directory, and the `pwm*_enable` of the plain `asus` hwmon is
  deliberately not writable.
- **`restore`** (boot/resume) re-applies NVIDIA offsets/limit only; CPU boost, fan curves, ryzenadj
  limits are not persisted by the helper.
- **Tests** use plain-directory fake trees (no symlinks), so `/sys/class/*` -> `/sys/devices/*`
  resolution is covered by the helper's realpath logic only on the real system.
