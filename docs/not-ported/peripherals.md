# Peripherals (ASUS mice) gaps

The AsusMouse protocol is ported over hidraw (`ghelper_linux/backend/peripherals/`): every upstream mouse model
class (63 specs, data-driven), wired, wireless and OMNI receiver variants, the DPI/polling/lighting/button/energy
controls, GMP1 profile import/export, hotplug by polling `hid.find_all` every 3 s and a battery refresh every 20 s.
The panel on the main window shows one button per connected device (battery %), and each opens a settings window laid
out like `AsusMouseSettings.Designer.cs`.

**libratbag / ratbagd (Piper) coexistence.** G-Helper's protocol is independent of libratbag. Both can address the
same mouse; if Piper or `ratbagd` is running, changes made there can be overwritten by G-Helper (and the other way
round) because each only writes what the user changes. Stop `ratbagd` if the two fight over a device. Reads and
writes use the hidraw node directly and need access to it (the udev rules in `packaging/` cover the laptop keyboard;
mice need `uaccess` or membership of the group that owns `/dev/hidraw*`).

## Not ported
- **Keyboards and headsets** (`AsusKeyboard.cs`, `AsusHeadset.cs`, all their model classes, Omni keyboard handling) — only the mouse part of the workstream was in scope; keyboards in the receiver's pair list are skipped.
- **StrixArion** (`Mouse/Models/StrixArion.cs`) — uses SCSI vendor commands (sg), not hidraw; no safe way to test it here.
- **StrixEvolve** (`Mouse/Models/StrixEvolve.cs`) — not part of upstream's detection list either.
- **Button combos group** (`Mouse/Bindings` Combos, F13-F24 chords) — needs a synthetic-keyboard output path that Wayland/X11 differ on.
- **Input-report event listener** (`PeripheralEventListener`, profile/DPI button feedback) — replaced by a 2 s profile poll while the mouse window is open.
- **Mouse colour streaming from the lighting engine** (`StreamMouseColor`) — the API exists (`Peripherals.stream_color`, `sync_mice_with_aura`) but the lighting service owns the stream and would have to call it (frozen file).
- **Hotplug by udev events** (HidSharp device-list change) — hidraw has no change event without udev bindings, so it is polling-based.
- **Windows-only battery/power-saving popups and tray icon battery** (`PeripheralsProvider` notifications) — no tray battery surface here; only the panel percentage ("mouse_battery" config, on by default).

## Ported but untested on real hardware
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
