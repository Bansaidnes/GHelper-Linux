"""Input service: the tablet-mode switch (InputDispatcher.TabletMode). On models with a 2-in-1 hinge
(model.has_tablet_mode) the touchpad is switched off in tablet mode and back on in notebook mode.
The hotkeys themselves are read by hotkeys.HotkeyReader (started by the app)."""
from __future__ import annotations

import logging

from PySide6.QtCore import QObject, Signal

from ..backend import input as inp
from ..backend import toggles
from . import Service, register

log = logging.getLogger("ghelper")


class _Bridge(QObject):
    tablet = Signal(int)


class InputService(Service):
    def __init__(self, ctl):
        super().__init__(ctl)
        self.bridge = _Bridge()
        self.bridge.tablet.connect(self.on_tablet)
        self.readers: list[inp.EventReader] = []

    def start(self):
        if not self.ctl.model.has_tablet_mode or self.ctl.cfg.get("disable_tablet"):
            return
        for d in inp.tablet_switch_devices():
            if not d.readable():
                continue
            r = inp.EventReader(d.path, self._event)
            r.start()
            self.readers.append(r)

    def _event(self, typ, code, value):
        if typ == inp.EV_SW and code == inp.SW_TABLET_MODE:
            self.bridge.tablet.emit(int(value))

    def on_tablet(self, tablet: int):
        """TabletMode(): tablet and touchpad on, or notebook and touchpad off -> toggle the touchpad."""
        try:
            pad = toggles.touchpad_enabled()
            if pad is None or (bool(tablet) == pad):
                toggles.touchpad_toggle()
        except toggles.ToggleError as e:
            log.info("tablet mode: %s", e)

    def stop(self):
        for r in self.readers:
            r.stop()


register(InputService)
