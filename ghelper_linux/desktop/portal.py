"""Best-effort XDG GlobalShortcuts portal (org.freedesktop.portal.GlobalShortcuts).

Limits (documented in docs/not-ported/desktop.md): needs PyGObject for a GLib main loop thread (dbus-python
only delivers signals through a loop); the session lives only while this process runs, so it only helps inside
the long-running GUI, not for `python -m ghelper_linux.shortcuts`; the portal needs an app id (installed
.desktop file) and a desktop whose portal backend implements GlobalShortcuts (KDE, GNOME 48+, Hyprland)."""
from __future__ import annotations

import logging
import re
import subprocess
import threading

log = logging.getLogger("ghelper")

BUS, PATH = "org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop"
IFACE, REQUEST = "org.freedesktop.portal.GlobalShortcuts", "org.freedesktop.portal.Request"


def portal_trigger(key: str) -> str:
    """'Ctrl+Shift+F12' -> 'CTRL+SHIFT+F12'; 'Launch (1)' -> 'XF86Launch1' (shortcuts-spec trigger syntax)."""
    mods = {"ctrl": "CTRL", "control": "CTRL", "shift": "SHIFT", "alt": "ALT", "meta": "LOGO", "super": "LOGO"}
    parts = [p.strip() for p in key.split("+") if p.strip()]
    last = parts[-1]
    m = re.fullmatch(r"launch \((\w)\)", last, re.I)
    if m:
        last = "XF86Launch" + m.group(1).upper()
    return "+".join([mods.get(p.lower(), p.upper()) for p in parts[:-1]] + [last])


class PortalShortcuts:
    def __init__(self, mapping: dict, timeout: float = 8.0):
        self.mapping, self.timeout = mapping, timeout
        self.ok = False
        self._ready = threading.Event()
        self._loop = None

    def start(self) -> bool:
        try:
            import dbus  # noqa: F401
            from dbus.mainloop.glib import DBusGMainLoop  # noqa: F401
            from gi.repository import GLib  # noqa: F401
        except Exception as e:
            log.info("GlobalShortcuts portal needs dbus glib mainloop + PyGObject: %s", e)
            return False
        threading.Thread(target=self._run, daemon=True).start()
        self._ready.wait(self.timeout)
        if not self.ok:
            self.stop()
        return self.ok

    def stop(self):
        if self._loop is not None:
            self._loop.quit()

    def _fail(self, why):
        log.info("GlobalShortcuts portal: %s", why)
        self.ok = False
        self._ready.set()
        self.stop()

    def _run(self):
        import dbus
        from dbus.mainloop.glib import DBusGMainLoop
        from gi.repository import GLib
        try:
            bus = dbus.SessionBus(mainloop=DBusGMainLoop(set_as_default=False), private=True)
            obj = bus.get_object(BUS, PATH)
            dbus.Interface(obj, "org.freedesktop.DBus.Properties").Get(IFACE, "version")
            gs = dbus.Interface(obj, IFACE)
        except Exception as e:
            self._fail(f"not available: {e}")
            return
        self._loop = GLib.MainLoop()
        sender = bus.get_unique_name()[1:].replace(".", "_")
        n = [0]

        def request(call, on_ok):
            n[0] += 1
            token = f"ghelper{n[0]}"
            path = f"/org/freedesktop/portal/desktop/request/{sender}/{token}"

            def response(code, results):
                if int(code) != 0:
                    self._fail(f"request refused ({int(code)})")
                else:
                    on_ok(results)
            bus.add_signal_receiver(response, "Response", REQUEST, BUS, path)
            try:
                call(token)
            except Exception as e:
                self._fail(str(e))

        def bound(_results):
            self.ok = True
            self._ready.set()

        def created(results):
            session = str(results["session_handle"])
            bus.add_signal_receiver(self._activated, "Activated", IFACE, BUS, PATH)
            shortcuts = dbus.Array([(aid, {"description": dbus.String(desc),
                                           "preferred_trigger": dbus.String(portal_trigger(key))})
                                    for aid, (desc, key, _argv) in self.mapping.items()],
                                   signature="(sa{sv})")
            request(lambda tok: gs.BindShortcuts(dbus.ObjectPath(session), shortcuts, "",
                                                 {"handle_token": tok}), bound)

        request(lambda tok: gs.CreateSession({"handle_token": tok, "session_handle_token": "ghelper"}), created)
        self._loop.run()

    def _activated(self, _session, shortcut_id, _timestamp, _options):
        entry = self.mapping.get(str(shortcut_id))
        if entry:
            try:
                subprocess.Popen(list(entry[2]), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 start_new_session=True)
            except OSError as e:
                log.info("shortcut command failed: %s", e)
