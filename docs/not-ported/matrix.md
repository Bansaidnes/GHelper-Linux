# AniMe Matrix and Slash: not ported / untested

## Not ported
- **ROG matrix font download** (`app/AnimeMatrix/MatrixFont.cs`): upstream downloads the ASUS "ROG Font" MSI and unpacks it. We use the font if it is already installed ("AniMe Matrix Font" / "ROG Fonts v1.5"), otherwise a bold monospace fallback, as upstream does when the download fails. Installing the font is left to the user.
- **Windows fonts in the Text tab** (Arial, Segoe UI, Consolas, Impact): the names are kept, but fontconfig substitutes whatever is installed.
- **AniMe built-in sleep / shutdown / startup animation choice** (`matrix_sleep`, `matrix_shutdown`, `matrix_startup`): upstream has no UI for them either; they are read from the config file, defaults as upstream.
- **WASAPI loopback visualiser values** (`AudioVisualizer`): replaced by the shared `parec` capture (`audio.py`). Bar heights are an approximation of upstream's scaling, not byte-identical.
- **Slash `AudioSpectrum` mode** (SlashMode 22): implemented in the service, but upstream does not list it in the combo either, so it is only reachable through `matrix_running` in the config.
- **Slash custom static pattern editor**: upstream has none; the pattern is read from `slash_custom` (hex bytes joined by `-`), as upstream.
- **Hotkey cycling of matrix brightness** (`CycleMatrix`, `Settings.cs`): `MatrixControl.cycle_brightness(delta)` exists; wiring it to a key belongs to the hotkeys code.
- **Windows power-line / lid event sources**: replaced by `events()` (sysfs power supply and `/proc/acpi/button/lid`).

## Behaviour that differs on purpose
- The saved state is only re-applied at start-up if `matrix_brightness` exists in the config. Upstream's default is brightness 0, which would switch a Slash off on first launch. On a Slash the first read seeds brightness and mode from asusd.
- Slash built-in animations, brightness, interval and the boot / sleep / low battery / on-battery / lid flags go through asusd; hidraw is used for custom frames (Static, Battery level, Audio), FX1-3, Dark and the records asusd has no property for (battery indicator, dim on low battery, sleep pattern). Those three controls are hidden when no hidraw node is readable.
- The Matrix window is opened by the Anime Matrix panel itself (placed left of the main window), because the main window only exposes `open_slash`.

## Ported but untested on real hardware
- Everything AniMe Matrix: no AniMe laptop was available. Packets, geometry (row-start totals GA401 1245, GA402 1449, GU604 table runs past its buffer exactly as upstream) and rendering are checked against the upstream source in tests, not on a panel.
- asusd `Anime.Write` path: taken only when introspection shows signature `(ays)` (data, AnimeType), padded to 1254 / 1881 / 810 bytes from asusctl's `data_length()`. The mapping of G-Helper's linear LED buffer onto asusd's panes is assumed identical. Otherwise hidraw 0x5E is used.
- AniMe brightness / display / built-in control through asusd properties (`Brightness`, `EnableDisplay`, `BuiltinsEnabled`) when hidraw is not accessible.
- Slash: FX1-3 and Dark modes, sleep pattern, battery level indicator, dim on low battery, SetMode via hidraw, `Init` before leaving a software mode.
- Slash on a SlashLong model (35 LEDs) and on the 193B/0x5E variant.
- Verified live on the GU605CW: one custom frame (battery pattern at 50 %) was sent over `/dev/hidraw3`; the animation was then restored through asusd (Mode 0x1A, brightness 255, enabled). Whether the LEDs actually showed the frame could not be seen, so the restore needs a visual check. Opening the Slash window also issues record-request packets (D2 02 01 08 <region>) to read the flags, as upstream does.
