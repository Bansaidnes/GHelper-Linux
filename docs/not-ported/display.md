# Display: not ported

Upstream: `app/Display/*` (ScreenControl, VisualControl, ScreenCCD, ColorProfileHelper, ScreenELMB, ScreenNative) and the
`panelScreen` / `panelGamma` panels of `app/Settings.cs`.

## Not ported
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
  channel. On Linux that is `/dev/drm_dp_aux*`, which needs root; the root helper allowlist (`helper/`, frozen for this
  workstream) has no entry for it. Decision: not added. Raw DisplayPort AUX writes from a root helper can put a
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

## Ported but untested on real hardware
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
