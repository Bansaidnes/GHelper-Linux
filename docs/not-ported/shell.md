# Not ported: shell (tray, settings window, updates, battery, overlay, CLI, packaging)

## Not ported

- **FPS counter in the overlay** (Helpers/OSDBase.cs, ETW) - needs ETW; MangoHud/FPS is out of scope. Logged only.
- **Overlay drag, Ctrl+Shift+Alt hotkeys and wheel resize** (Helpers/OSDBase.cs) - Wayland gives no global input or client-side positioning; a four-corner position setting in the overlay config stands in.
- **Foreground-game detection for "game only"** (Helpers/OSDBase.cs) - replaced by a heuristic (wine, reaper, gamescope processes), not window focus.
- **CPU package power in the overlay** (Helpers/OSDBase.cs) - RAPL energy counters are root-only; not shown.
- **Overlay exclude list** (Helpers/OSDBase.cs) - depends on foreground-process lookup.
- **Upstream cpu/gpu/uv/services/colors/autoupdate CLI args** (Program.cs) - `--open` and `--tab` cover the windows; services and colors are Windows-only.
- **Auto-download and self-update** (Updates/AutoUpdateControl.cs) - Windows zip plus PowerShell updater; Linux only checks the GitHub release and links to it.
- **Donate button, Armoury/Smart Display handling** (Settings.cs) - Windows-only.
- **SetAsusChargeLimit registry and ASUS service** (Battery/BatteryControl.cs) - Windows registry; asusd or sysfs is used instead.
- **powercfg battery HTML report** (Battery/*.cs) - replaced by an in-app dialog.
- **Windows driver store and driver table in Updates** (Updates.cs) - replaced by a Linux software table (NVIDIA, amdgpu, firmware, kernel, asusctl, supergfxctl).
- **MCU and firmware version comparison** (Updates.cs) - no equivalent source on Linux.
- **Task Scheduler startup** (Helpers/Startup.cs) - replaced by an XDG autostart entry plus a systemd user unit for the charge limit.
- **Per-monitor toast DPI, narrator** (ToastForm.cs) - Windows-only.
- **Ally AMD overlay button** (Settings.cs) - opens the overlay config here instead.
- **Overlay and OSD placement outside KDE** - placement relies on the KWin script; other compositors only get hints.
- **Lighting hook to Peripherals.stream_color / sync_mice_with_aura** - not trivial from the shell layer; not wired.

## Ported but untested on real hardware

- Tray icon rendering, tooltip and menu on a real KDE panel.
- Overlay always-on-top and placement through KWin on Wayland.
- Charge-limit systemd user unit at boot.
- NVML VRAM and clock readings in the overlay.
- Battery health and wear values on real packs.
- GitHub release check against the live API.
- Updates window serial lookup through the helper.
- `X-KDE-DBUS-Restricted-Interfaces=org.kde.KWin.ScreenShot2` in the desktop file (KWin may match the caller's exe against the Exec line).
