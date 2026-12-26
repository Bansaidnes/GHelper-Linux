"""GNOME (Mutter on Wayland or X11): DisplayConfig, gsettings custom keybindings, IdleMonitor, Shell OSD."""
from __future__ import annotations

import ast
import logging
import re
import shlex

from ..backend.display import DisplayError
from .base import Desktop, PollingIdleWatcher, dbus_call, name_has_owner, pick_panel, run, session_bus, which

log = logging.getLogger("ghelper")

DC = ("org.gnome.Mutter.DisplayConfig", "/org/gnome/Mutter/DisplayConfig", "org.gnome.Mutter.DisplayConfig")
IDLE = ("org.gnome.Mutter.IdleMonitor", "/org/gnome/Mutter/IdleMonitor/Core", "org.gnome.Mutter.IdleMonitor")
KB_SCHEMA = "org.gnome.settings-daemon.plugins.media-keys"
KB_BASE = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/"
KB_ITEM = KB_SCHEMA + ".custom-keybinding"
KB_PREFIX = "ghelper-linux-"
APPLY_SIG = "uua(iiduba(ssa{sv}))a{sv}"


def gtk_accelerator(key: str) -> str:
    """Qt portable text ('Ctrl+Shift+F12', 'Launch (1)') -> GTK accelerator ('<Control><Shift>F12')."""
    mods = {"ctrl": "<Control>", "control": "<Control>", "shift": "<Shift>", "alt": "<Alt>",
            "meta": "<Super>", "super": "<Super>", "win": "<Super>"}
    parts = [p.strip() for p in key.split("+") if p.strip()]
    if not parts:
        raise DisplayError(f"bad key {key!r}")
    out = "".join(mods.get(p.lower(), "") for p in parts[:-1])
    last = parts[-1]
    m = re.fullmatch(r"launch \((\w)\)", last, re.I)
    if m:
        last = "XF86Launch" + m.group(1).upper()
    return out + last


def gvariant_str(s: str) -> str:
    return "'" + s.replace("\\", "\\\\").replace("'", "\\'") + "'"


def parse_str_list(text: str) -> list[str]:
    """gsettings 'as' output: "['/a/', '/b/']" or "@as []"."""
    t = text.strip()
    if t.startswith("@as"):
        t = t[3:].strip()
    try:
        v = ast.literal_eval(t)
    except (ValueError, SyntaxError) as e:
        raise DisplayError(f"unexpected gsettings output: {text!r}") from e
    return [str(x) for x in v]


class MutterIdle:
    """Idle-time source on its own D-Bus connection (polled from the watcher thread)."""

    def __init__(self):
        self.bus = session_bus(private=True)

    def read(self) -> int:
        return int(dbus_call(self.bus, *IDLE, "GetIdletime", timeout=2))

    def close(self):
        self.bus.close()


class GNOME(Desktop):
    name = "gnome"

    # ---- display
    def _state(self):
        """(serial, monitors, logical_monitors, properties) from GetCurrentState."""
        return tuple(dbus_call(session_bus(), *DC, "GetCurrentState"))

    @staticmethod
    def _current_mode(mon):
        return next((m for m in mon[1] if m[6].get("is-current")), None)

    def _panel_info(self) -> dict | None:
        _serial, monitors, _lms, _props = self._state()
        by_name = {m[0][0]: m for m in monitors}
        name = pick_panel(list(by_name), self.panel())
        if not name:
            return None
        mon = by_name[name]
        cur = self._current_mode(mon)
        if not cur:
            return None
        w, h = int(cur[1]), int(cur[2])
        rates = sorted({round(float(m[3])) for m in mon[1] if int(m[1]) == w and int(m[2]) == h})
        return {"name": name, "width": w, "height": h, "current": round(float(cur[3])), "rates": rates}

    @staticmethod
    def _monitor_props(mon) -> dict:
        """Settings ApplyMonitorsConfig takes per monitor, carried over from the current state so that changing
        the refresh rate does not reset underscanning or the colour mode (HDR)."""
        import dbus
        props = {str(k): v for k, v in mon[2].items()}
        out = {}
        if props.get("is-underscanning") is not None:
            out["underscanning"] = dbus.Boolean(bool(props["is-underscanning"]))
        if props.get("color-mode") is not None:
            out["color-mode"] = dbus.UInt32(int(props["color-mode"]))
        return out

    def _build_config(self, state, name: str, mode_id: str, color_mode: int | None = None) -> list:
        """ApplyMonitorsConfig logical-monitor list: the current layout with `name` switched to mode_id
        (and, optionally, to a colour mode: 0 default, 1 BT.2100 / HDR)."""
        _serial, monitors, lms, _props = state
        by_name = {m[0][0]: m for m in monitors}
        out = []
        for lm in lms:
            x, y, scale, transform, primary, members = lm[0], lm[1], lm[2], lm[3], lm[4], lm[5]
            cfg = []
            for spec in members:
                conn = spec[0]
                if conn == name:
                    mid = mode_id
                else:
                    cur = self._current_mode(by_name[conn]) if conn in by_name else None
                    if not cur:
                        continue
                    mid = cur[0]
                props = self._monitor_props(by_name[conn]) if conn in by_name else {}
                if conn == name and color_mode is not None:
                    import dbus
                    props["color-mode"] = dbus.UInt32(color_mode)
                cfg.append((conn, mid, props))
            if cfg:
                out.append((int(x), int(y), float(scale), int(transform), bool(primary), cfg))
        return out

    def _apply_rate(self, info: dict, hz: int):
        state = self._state()
        mon = next((m for m in state[1] if m[0][0] == info["name"]), None)
        if mon is None:
            raise DisplayError("No built-in display found")
        cands = [m for m in mon[1] if int(m[1]) == info["width"] and int(m[2]) == info["height"]
                 and round(float(m[3])) == hz]
        if not cands:
            raise DisplayError(f"{hz} Hz is not available")
        cur = self._current_mode(mon)
        # several modes can round to the same rate (VRR variants): keep the current one if it qualifies
        mode = cur if (cur is not None and cur in cands) else min(cands, key=lambda m: abs(float(m[3]) - hz))
        self._apply_config(state, info["name"], str(mode[0]))

    def _apply_config(self, state, name: str, mode_id: str, color_mode: int | None = None):
        lms = self._build_config(state, name, mode_id, color_mode)
        props = {}
        layout = state[3].get("layout-mode")
        # Mutter refuses the whole request when it holds a layout mode that it can't change (Wayland sessions)
        if layout is not None and state[3].get("supports-changing-layout-mode"):
            import dbus
            props["layout-mode"] = dbus.UInt32(layout)
        bus = session_bus()
        err = None
        for method in (2, 1):  # 2 = persistent, 1 = temporary (fallback when persisting is refused)
            try:
                dbus_call(bus, *DC, "ApplyMonitorsConfig", int(state[0]), method, lms, props, signature=APPLY_SIG)
                return
            except DisplayError as e:
                err = e
        raise err

    # ---- HDR: Mutter's per-monitor "color-mode" (0 = default, 1 = BT.2100). Needs GNOME 48+.
    def _panel_monitor(self):
        state = self._state()
        by_name = {m[0][0]: m for m in state[1]}
        name = pick_panel(list(by_name), self.panel())
        return state, by_name.get(name)

    def hdr_supported(self) -> bool:
        try:
            _state, mon = self._panel_monitor()
        except DisplayError:
            return False
        modes = mon[2].get("supported-color-modes") if mon is not None else None
        return modes is not None and 1 in [int(m) for m in modes]

    def hdr(self) -> bool:
        try:
            _state, mon = self._panel_monitor()
        except DisplayError:
            return False
        return mon is not None and int(mon[2].get("color-mode", 0)) == 1

    def set_hdr(self, on: bool):
        state, mon = self._panel_monitor()
        if mon is None:
            raise DisplayError("No built-in display found")
        if not self.hdr_supported():
            raise DisplayError("This display does not support HDR")
        cur = self._current_mode(mon)
        if not cur:
            raise DisplayError("No built-in display found")
        self._apply_config(state, mon[0][0], str(cur[0]), 1 if on else 0)

    # ---- colour: colord profiles and GNOME Night Light
    def icc_supported(self) -> bool:
        return self._colord_supported()

    def icc_set(self, path: str | None, restore: dict | None = None):
        self._colord_set(path)

    def night_light_supported(self) -> bool:
        return which("gsettings")

    def set_night_light(self, kelvin: int | None, restore: dict | None = None) -> dict | None:
        """Always-on Night Light at `kelvin` (schedule 00:00-23:59); returns the previous settings."""
        schema = "org.gnome.settings-daemon.plugins.color"
        keys = ("night-light-enabled", "night-light-schedule-automatic", "night-light-schedule-from",
                "night-light-schedule-to", "night-light-temperature")

        def get(k):
            return run(["gsettings", "get", schema, k]).strip()

        def put(k, v):
            run(["gsettings", "set", schema, k, str(v)])
        if kelvin:
            prev = {k: get(k) for k in keys}
            put("night-light-schedule-automatic", "false")
            put("night-light-schedule-from", "0.0")
            put("night-light-schedule-to", "23.99")
            put("night-light-temperature", f"uint32 {int(kelvin)}")
            put("night-light-enabled", "true")
            return prev
        if restore:
            for k in keys:
                if k in restore:
                    put(k, restore[k])      # gsettings prints values in GVariant text, which `set` accepts
        else:
            put("night-light-enabled", "false")
        return None

    # ---- OSD
    def osd(self, text: str, icon_name: str | None = None):
        try:
            import dbus
            icon = icon_name or "preferences-system"
            if not icon.endswith("-symbolic"):
                icon += "-symbolic"
            dbus_call(session_bus(), "org.gnome.Shell", "/org/gnome/Shell", "org.gnome.Shell", "ShowOSD",
                      {"icon": dbus.String(icon), "label": dbus.String(text)}, signature="a{sv}", timeout=2)
        except Exception:
            super().osd(text, icon_name)

    # ---- shortcuts (gsettings custom keybindings; other entries are preserved)
    def shortcuts_supported(self) -> bool:
        return which("gsettings")

    @staticmethod
    def _slug(action: str) -> str:
        return KB_PREFIX + re.sub(r"[^A-Za-z0-9-]", "-", action).strip("-")

    def register_shortcuts(self, mapping: dict) -> bool:
        try:
            current = parse_str_list(run(["gsettings", "get", KB_SCHEMA, "custom-keybindings"]))
            paths = list(current)
            for action, (desc, key, argv) in mapping.items():
                path = f"{KB_BASE}{self._slug(action)}/"
                schema = f"{KB_ITEM}:{path}"
                run(["gsettings", "set", schema, "name", gvariant_str(desc)])
                run(["gsettings", "set", schema, "command", gvariant_str(shlex.join(argv))])
                run(["gsettings", "set", schema, "binding", gvariant_str(gtk_accelerator(key))])
                if path not in paths:
                    paths.append(path)
            if paths != current:
                run(["gsettings", "set", KB_SCHEMA, "custom-keybindings",
                     "[" + ", ".join(gvariant_str(p) for p in paths) + "]"])
            return True
        except DisplayError as e:
            log.info("GNOME shortcuts not registered: %s", e)
            return self.register_portal_shortcuts(mapping)

    def shortcut_on(self, key: str) -> bool:
        want = gvariant_str(gtk_accelerator(key))
        return any(run(["gsettings", "get", f"{KB_ITEM}:{path}", "binding"]).strip() == want
                   for path in parse_str_list(run(["gsettings", "get", KB_SCHEMA, "custom-keybindings"])))

    def unregister_shortcuts(self) -> bool:
        try:
            current = parse_str_list(run(["gsettings", "get", KB_SCHEMA, "custom-keybindings"]))
            ours = [p for p in current if p.startswith(KB_BASE + KB_PREFIX)]
            for path in ours:
                run(["gsettings", "reset-recursively", f"{KB_ITEM}:{path}"], check=False)
            if ours:
                keep = [p for p in current if p not in ours]
                run(["gsettings", "set", KB_SCHEMA, "custom-keybindings",
                     "[" + ", ".join(gvariant_str(p) for p in keep) + "]" if keep else "@as []"])
            return True
        except DisplayError as e:
            log.info("GNOME shortcuts not removed: %s", e)
            return False

    # ---- idle
    def idle_supported(self) -> bool:
        return name_has_owner(IDLE[0])

    def idle_watcher(self, on_idle=None, on_resume=None):
        return PollingIdleWatcher(MutterIdle, on_idle, on_resume, interval=1.0) if self.idle_supported() else None
