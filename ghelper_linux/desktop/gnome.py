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

    def _build_config(self, state, name: str, mode_id: str) -> list:
        """ApplyMonitorsConfig logical-monitor list: the current layout with `name` switched to mode_id."""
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
                cfg.append((conn, mid, {}))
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
        lms = self._build_config(state, info["name"], str(mode[0]))
        props = {}
        layout = state[3].get("layout-mode")
        if layout is not None:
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

    # ---- idle
    def idle_supported(self) -> bool:
        return name_has_owner(IDLE[0])

    def idle_watcher(self, on_idle=None, on_resume=None):
        return PollingIdleWatcher(MutterIdle, on_idle, on_resume, interval=1.0) if self.idle_supported() else None
