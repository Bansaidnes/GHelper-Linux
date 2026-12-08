# Desktop support gaps

What each desktop lacks in the desktop abstraction layer (`ghelper_linux/desktop/`). Override detection with `GHELPER_DESKTOP=kde|gnome|wlroots|x11|generic`.

## GNOME
- **Clamshell mode toggle** (GNOME) — lid handling lives in logind (`HandleLidSwitchExternalPower`), which can't be changed without root and has no per-user GNOME setting.
- **Window placement (bottom-right, sub-windows to the left)** (GNOME) — Mutter has no scripting API for third-party window rules; the GNOME Shell extension route needs a separate extension.
- **Visual modes (Vivid / sRGB / Eyecare)** (GNOME) — Mutter exposes no per-output colour-profile-source switch; Night Light alone can't reproduce the modes.
- **HDR toggle** (GNOME) — Mutter's colour-mode property is not wired up here yet.
- **Keyboard shortcuts take effect only after gsettings registration** (GNOME) — they are custom keybindings (`ghelper-linux-*` entries); other custom bindings are left untouched.

## wlroots (Sway, Hyprland, river, labwc, ...)
- **Global shortcuts** (wlroots) — no compositor-independent API; bind keys in the compositor config (for example `ghelper-linux --mode next`). The GlobalShortcuts portal is tried as a fallback.
- **Clamshell mode** (wlroots) — lid handling is logind/compositor config, not changeable from a user app.
- **Window placement** (wlroots) — no shared protocol for placing another client's window.
- **Visual modes and HDR** (wlroots) — no compositor-neutral colour-management control.
- **Keyboard backlight timeout** (wlroots) — works only on compositors implementing `ext-idle-notify-v1` and when `idle-helper` is built.

## X11
- **Global shortcuts** (X11) — no portal on plain X11 window managers; bind keys in the WM or DE.
- **Clamshell mode, window placement, visual modes, HDR** (X11) — no equivalent interface.
- **Refresh rate on a panel with several modes of the same size** (X11) — the rate is set with `xrandr --rate`, so the panel must expose the rate as an xrandr mode.

## KDE Plasma
- **HDR toggle** (KDE) — only on panels `kscreen-doctor` reports as HDR capable (the ROG Zephyrus G16 panel reports "incapable").

## XDG GlobalShortcuts portal (fallback everywhere except KDE)
- **Portal shortcuts outside the running app** (all) — best effort: the portal session lives only while the GUI process runs, so `python -m ghelper_linux.shortcuts` (run once by install.sh) cannot keep them.
- **Portal shortcuts without PyGObject** (all) — dbus-python only delivers signals through a GLib main loop, which needs PyGObject.
- **Portal shortcuts on desktops whose portal backend lacks GlobalShortcuts** (all) — registration silently returns False.

## Generic (unknown desktop)
- **Refresh rate, HDR, visual modes, clamshell, placement, shortcuts** (generic) — nothing to talk to; only OSD toasts via `org.freedesktop.Notifications` work.
