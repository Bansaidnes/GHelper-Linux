# ROG Ally / Xbox Ally (app/Ally/AllyControl.cs, app/Handheld*.cs, Settings panelAlly)

Ported: controller mode (Auto / Gamepad / Mouse / Skip cycle), all 18 button bindings with primary and secondary
action (148 binding codes), turbo repeat, stick and trigger deadzones, vibration strength, Disable Controller,
Enhanced Vibration and the second vibration report (Xbox Ally), Reset, stick emit report, keyboard backlight
cycle, FPS limit (MangoHud), Auto TDP, Handheld window, panelAlly. Backend: `backend/ally.py`, service and runtime:
`services/ally.py`, UI: `ui/sections/ally.py`, `ui/handheld.py`. Settings are upstream's AppConfig keys under `ally`
in the config file.

## Not ported
- **AMD overlay button (buttonOverlayAlly, Settings.cs)** — the Windows AMD Adrenalin overlay does not exist on Linux.
- **Real FPS counter for Auto controller mode and Auto TDP (AmdGpuControl.GetFPS)** — ADLX is Windows-only. Auto mode
  switches to Gamepad when the iGPU busy % (amdgpu `gpu_busy_percent`) is above 15 for 3 samples (upstream also
  requires FPS > 0); Auto TDP steers by iGPU busy % and APU power instead of FPS against the limit.
- **FPS limit without MangoHud (AmdGpuControl.SetFPSLimit, Radeon Chill)** — the limit is written to
  `~/.config/MangoHud/MangoHud.conf` (`fps_limit`) and only applies to games started with MangoHud; the button is
  hidden when MangoHud is not installed.
- **Controller-mode / FPS-limit / Auto-TDP hotkeys on the Ally's own buttons (ToggleModeHotkey, BindToggleMode and
  friends)** — the firmware sends those key codes as keyboard events; `AllyControl.toggle_mode_hotkey()` and
  `toggle_fps()` exist but no Linux input listener is wired to them yet (belongs to the input workstream).
- **Binding actions that are Windows shortcuts (Task Manager, Win-Tab, AMD Overlay, Project Mode...)** — the codes
  are sent unchanged (the firmware emits the key combination); what they do depends on the desktop.
- **SetBacklightAuto on init (InputDispatcher)** — the Ally keyboard backlight is only cycled, not auto-dimmed.
- **Upstream Handheld bug fixed rather than ported** — Handheld.cs registers the left stick as `ll` but
  AllyControl reads `bind_ls`, so left-stick bindings never took effect; `ls` is used for both.
- **Joystick / trigger response curves, anti-deadzone** — not present in upstream; nothing to port.
- **Overlay-style placement of FPS Limit / AutoTDP** — upstream shows them in the GPU panel (tableAMD); they sit in the
  Ally panel here to keep the GPU section independent.

## Defers to other daemons
When HHD (`hhd`) or InputPlumber (process, or `org.shadowblip.InputPlumber` on the system bus) is running, no HID
report is written and the panel shows a note instead of the controller mode / Controller buttons.

## Ported but untested on real hardware
Everything: no Ally was available. Packet layouts are checked against the byte sequences in AllyControl.cs only.
- The hidraw interface choice (every ASUS device with feature report 0x5A, like AsusHid.FindDevices) and the
  Xbox Ally product ids (fixture uses 0x1B6E, a guess from upstream's PID list; detection is by DMI `RC73`).
- Auto controller mode, Auto TDP limits through asus-armoury (`ppt_pl1_spl`, `ppt_pl2_sppt`, `ppt_pl3_fppt` for
  PPT_APUA3 / APUA0 / APUC1) or ryzenadj, resume re-apply.
- Keyboard backlight through asusd's Aura brightness.
