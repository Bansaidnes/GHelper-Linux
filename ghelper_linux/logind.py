"""Before sleep / before shutdown hooks through systemd-logind (upstream ModeControl.SleepReset / ShutdownReset,
GPUModeControl.StandardModeFix).

logind sends PrepareForSleep(true) / PrepareForShutdown(true) and waits for the holders of a "delay" inhibitor
lock (up to InhibitDelayMaxSec, 5 s by default) before it goes on. The hooks run on this module's own thread with
a private system bus and GLib loop (like desktop/portal.py), then the lock is released; after resume it is taken
again. Only started on models that need a hook, so nobody else holds an inhibitor for nothing."""
from __future__ import annotations

import logging
import os
import threading
from collections.abc import Callable

log = logging.getLogger("ghelper")

BUS, PATH, IFACE = "org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager"


class Hooks:
    def __init__(self, before_sleep: Callable[[], None] | None = None,
                 before_shutdown: Callable[[], None] | None = None, after_sleep: Callable[[], None] | None = None):
        self.before_sleep = before_sleep
        self.after_sleep = after_sleep          # called on this module's thread when a sleep with a reset is over
        self.before_shutdown = before_shutdown
        self.reset_done = False         # the sleep reset ran: resume sets the user's mode again
        self._fd: int | None = None
        self._loop = None
        self._mgr = None

    # ---------------------------------------------------------------- lock
    def _what(self) -> str:
        return ":".join(w for w, fn in (("sleep", self.before_sleep), ("shutdown", self.before_shutdown)) if fn)

    def _take(self):
        if self._fd is not None or self._mgr is None:
            return
        try:
            fd = self._mgr.Inhibit(self._what(), "G-Helper Linux", "Firmware reset before sleep/shutdown", "delay")
            self._fd = fd.take()
        except Exception as e:  # noqa: BLE001
            log.info("logind inhibitor: %s", e)

    def _release(self):
        if self._fd is not None:
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None

    # ---------------------------------------------------------------- signals
    def _run(self, fn, what):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            log.warning("before %s: %s", what, e)

    def on_prepare_for_sleep(self, going: bool):
        if going:
            if self.before_sleep:
                self._run(self.before_sleep, "sleep")
            self._release()
        else:
            self._take()
            if self.reset_done and self.after_sleep:
                try:
                    self.after_sleep()
                except Exception as e:  # noqa: BLE001
                    log.warning("after sleep: %s", e)

    def on_prepare_for_shutdown(self, going: bool):
        if going:
            if self.before_shutdown:
                self._run(self.before_shutdown, "shutdown")
            self._release()
        else:
            self._take()                # shutdown cancelled

    # ---------------------------------------------------------------- thread
    def start(self) -> bool:
        if not self._what() or os.environ.get("GHELPER_OFFLINE"):
            return False
        try:
            import dbus  # noqa: F401
            from dbus.mainloop.glib import DBusGMainLoop  # noqa: F401
            from gi.repository import GLib  # noqa: F401
        except Exception as e:  # noqa: BLE001
            log.info("sleep/shutdown hooks need dbus-python with GLib: %s", e)
            return False
        ready = threading.Event()
        threading.Thread(target=self._thread, args=(ready,), daemon=True).start()
        ready.wait(5)
        return self._mgr is not None

    def _thread(self, ready):
        import dbus
        from dbus.mainloop.glib import DBusGMainLoop
        from gi.repository import GLib
        try:
            bus = dbus.SystemBus(mainloop=DBusGMainLoop(set_as_default=False), private=True)
            self._mgr = dbus.Interface(bus.get_object(BUS, PATH), IFACE)
            bus.add_signal_receiver(lambda g: self.on_prepare_for_sleep(bool(g)), "PrepareForSleep", IFACE, BUS, PATH)
            bus.add_signal_receiver(lambda g: self.on_prepare_for_shutdown(bool(g)), "PrepareForShutdown", IFACE,
                                    BUS, PATH)
            self._take()
        except Exception as e:  # noqa: BLE001
            log.info("logind: %s", e)
            self._mgr = None
            ready.set()
            return
        ready.set()
        self._loop = GLib.MainLoop()
        self._loop.run()

    def stop(self):
        self._release()
        if self._loop is not None:
            self._loop.quit()


def model_hooks(ctl) -> Hooks:
    """The hooks this laptop needs (upstream flags in model.py); none on most models."""
    m = ctl.model

    def sleep_reset():
        # GU605MI/MV/CR: the EC comes back from sleep in a broken thermal state unless it went to sleep in
        # Balanced; the user's mode is set again after resume (App.on_resume)
        log.info("sleep reset: Balanced before sleep")
        if not h.reset_done:
            h.reset_done = True
            ctl.mode_hops += 1          # until App._after_resume: not a mode the user picked
        ctl.platform.set_mode("balanced")

    def shutdown():
        if m.is_shutdown_reset:
            log.info("shutdown reset: Balanced before power-off")
            ctl.platform.set_mode("balanced")
        if m.is_standard_mode_fix:
            from .backend import gfx
            gfx.firmware_standard_for_boot()

    h = Hooks(sleep_reset if m.is_sleep_reset else None,
              shutdown if (m.is_shutdown_reset or m.is_standard_mode_fix) else None)
    return h
