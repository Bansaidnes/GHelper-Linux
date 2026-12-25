"""Peripherals service: hotplug detection and battery refresh for ASUS mice and headsets (PeripheralsProvider.cs).

A worker thread scans the hidraw nodes every few seconds (G-Helper reacts to HidSharp's device-list change
event; hidraw offers none without udev bindings), connects new mice, drops vanished ones and re-reads the
battery every 20 s. Detection and mouse I/O block for up to a few hundred milliseconds per request, so they
never run on the Qt thread; `bridge().changed` tells the UI (queued onto the Qt thread) to redraw.

When "Sync with laptop" is on, a change of the laptop keyboard's Aura mode, colour or speed in the config
(aura_mode / aura_color / aura_speed) is copied to the mice, as PeripheralsProvider.SyncMiceWithKeyboardAura, and
to the headsets when their own "Sync with laptop" is on (SyncHeadsetsWithAura)."""
from __future__ import annotations

import logging
import threading

from PySide6.QtCore import QObject, Signal

from ..backend import aura_proto as P
from ..backend.peripherals import peripherals
from ..events import events
from . import Service, register

log = logging.getLogger("ghelper")
SCAN_INTERVAL = 3.0


class Bridge(QObject):
    changed = Signal()          # device list or a battery value changed (emitted from the worker thread)


_bridge: Bridge | None = None


def bridge() -> Bridge:
    global _bridge
    if _bridge is None:
        _bridge = Bridge()
    return _bridge


class PeripheralsService(Service):
    def __init__(self, ctl):
        super().__init__(ctl)
        self.p = peripherals(ctl)
        self.stop_event = threading.Event()
        self.wake = threading.Event()
        self.thread: threading.Thread | None = None
        self._aura_seen = None

    def start(self):
        self.p.subscribe(bridge().changed.emit)
        events().resumed.connect(self.rescan)
        self.thread = threading.Thread(target=self.loop, name="peripherals", daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        self.wake.set()
        self.p.unsubscribe(bridge().changed.emit)
        if self.thread:
            self.thread.join(timeout=2)
        self.p.close()

    def rescan(self):
        """After resume the receivers re-enumerate: look again now and force a battery read."""
        self.p.last_battery = 0.0
        self.wake.set()

    def loop(self):
        while not self.stop_event.is_set():
            try:
                self.p.scan()
                self.p.refresh_battery()
                self.sync_aura()
            except Exception:  # noqa: BLE001 - never kill the worker
                log.exception("peripherals scan")
            self.wake.wait(SCAN_INTERVAL)
            self.wake.clear()

    def sync_aura(self):
        cfg = self.ctl.cfg
        state = (cfg.get("aura_mode"), cfg.get("aura_color"), cfg.get("aura_speed"))
        if state == self._aura_seen:
            return
        first = self._aura_seen is None
        self._aura_seen = state
        if first or not self.p.any_connected():
            return
        mode = int(cfg.get("aura_mode", P.STATIC))
        if mode in P.SOFTWARE_MODES:
            return                      # drawn by the app frame by frame: the devices keep what they show
        color = P.int_color(cfg["aura_color"]) if "aura_color" in cfg else (255, 255, 255)
        if self.p.aura_sync() and self.p.snapshot():
            self.p.sync_mice_with_aura(mode, color, int(cfg.get("aura_speed", P.NORMAL)))
        if self.p.headset_aura_sync() and self.p.headset_snapshot():
            self.p.sync_headsets_with_aura(mode, color)


register(PeripheralsService)
