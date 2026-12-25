"""System events every feature can subscribe to, independent of any window:

    from .events import events
    events().power_changed.connect(lambda on_battery: ...)
    events().resumed.connect(...)          # after suspend/hibernate
    events().lid_changed.connect(lambda closed: ...)

Polled (no D-Bus main loop needed): power source from sysfs, resume from the gap between
CLOCK_BOOTTIME (counts suspend) and CLOCK_MONOTONIC (doesn't), lid from /proc/acpi/button/lid.
"""
from __future__ import annotations

import logging
import time

from PySide6.QtCore import QObject, QTimer, Signal

from . import sysfs

log = logging.getLogger("ghelper")


def _sleep_gap() -> float:
    return time.clock_gettime(time.CLOCK_BOOTTIME) - time.clock_gettime(time.CLOCK_MONOTONIC)


def lid_closed() -> bool | None:
    for f in sysfs.glob("/proc/acpi/button/lid/*/state"):
        v = sysfs.read(f, "")
        return "closed" in v
    return None


class Events(QObject):
    power_changed = Signal(bool)    # on_battery
    resumed = Signal()
    lid_changed = Signal(bool)      # closed
    tick = Signal(object)           # sensors Snapshot every poll, for live readouts
    woke = Signal()                 # logind says sleep is over (from any thread); see logind.Hooks

    def __init__(self, interval_ms: int = 2000):
        super().__init__()
        from .backend.sensors import GpuReading, Sensors
        self.sensors = Sensors()
        self.on_battery: bool | None = None
        self.lid: bool | None = lid_closed()
        self._gap = _sleep_gap()
        self._gpu = GpuReading()
        self._gpu_at = -1e9
        self._resumes = 0
        self.woke.connect(self._woke)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(interval_ms)

    HIDDEN_MS = 10000               # from this interval on nobody is looking at the readings
    HIDDEN_GPU_S = 60

    def set_interval(self, ms: int):
        self.timer.start(ms)

    def _gpu_reading(self):
        """With the window hidden only the tray's tooltip shows the GPU temperature. Reading it opens the NVIDIA
        driver, which costs ~25 ms and can keep the GPU from going to sleep: once a minute then, never on battery."""
        from .backend import sensors
        if self.timer.interval() >= self.HIDDEN_MS:
            if sensors.on_battery():
                self._gpu, self._gpu_at = sensors.GpuReading(), -1e9
                return self._gpu
            if time.monotonic() - self._gpu_at < self.HIDDEN_GPU_S:
                return self._gpu
        self._gpu, self._gpu_at = sensors.gpu_reading(), time.monotonic()
        return self._gpu

    def _woke(self):
        """A sleep that was cancelled or took under 2 s leaves no gap for poll() to see, but the reset before it
        (Balanced) has to be undone all the same."""
        n = self._resumes
        self.poll()
        if self._resumes == n:
            self.resumed.emit()

    def poll(self):
        gap = _sleep_gap()
        if gap - self._gap > 2.0:           # the machine was suspended since the last poll
            self._gap = gap
            log.info("resumed from sleep")
            self._resumes += 1
            self.resumed.emit()
        self._gap = gap
        try:
            s = self.sensors.read(self._gpu_reading())
        except Exception:  # noqa: BLE001
            log.exception("sensors")
            return
        if self.on_battery is None:
            self.on_battery = s.on_battery
        elif s.on_battery != self.on_battery:
            self.on_battery = s.on_battery
            self.power_changed.emit(s.on_battery)
        lid = lid_closed()
        if lid is not None and lid != self.lid:
            self.lid = lid
            self.lid_changed.emit(lid)
        self.tick.emit(s)


_events: Events | None = None


def events() -> Events:
    global _events
    if _events is None:
        _events = Events()
    return _events
