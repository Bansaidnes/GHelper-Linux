# Lighting (Aura keyboard, backlight, status LEDs): what is not ported

Ported: `app/USB/Aura.cs` (mode lists per family, colours 1/2, speed, brightness, power zones, direct colours,
software modes), `app/USB/AsusHid.cs` (0x5D/0x5A transport, probe), `app/USB/AsusLampArray.cs`,
`app/Peripherals/Keyboard/AuraKeyboardLayouts.cs` (laptop layouts), `app/AuraKeys.cs` + `app/UI/KeyGrid.cs`,
the keyboard parts of `app/Settings.cs`, the backlight parts of `app/Extra.cs`, `AsusACPI.TUFKeyboard*`
and `app/Input/AmbientLight.cs`. Backends: asusd Aura D-Bus, then kernel `kbd_rgb_mode`/`kbd_rgb_state`,
then hidraw (only while asusd isn't running).

## Not ported

- **Ambient mode on Wayland** (`Aura.cs` CustomRGB.ApplyAmbient): the mode needs a screen grab several times a
  second. On Wayland the only portable route is the xdg-desktop-portal ScreenCast interface: it asks the user
  to pick a screen (once per session, or once ever on portals that honour `persist_mode=2` restore tokens),
  and it delivers frames as a PipeWire stream, which needs a PipeWire/GStreamer consumer this Python app doesn't
  have. KWin's `org.kde.KWin.ScreenShot2` returns a frame without a prompt but only to applications whose
  desktop file lists it in `X-KDE-DBUS-Restricted-Interfaces`, which is a packaging change (frozen here). The
  mode is therefore offered on X11 sessions only, where `QScreen.grabWindow` works, and hidden elsewhere.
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
- **Peripheral sync** (`PeripheralsProvider.SyncMiceWithKeyboardAura`, `StreamMouseColor`, ...) and the
  **XG Mobile light** (`XGM.LightMode`, Extra's panelXGM): these belong to the peripherals and XG Mobile
  streams. Aura doesn't call them.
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

## Ported but untested on real hardware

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
