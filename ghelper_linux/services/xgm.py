"""XG Mobile service: the dock handshake and light at start-up and after resume (Program.SetAutoModes ->
XGM.Init), and the shutdown notice when the app quits (Program.OnExit -> XGM.NotifyShutdown).

HID I/O runs on a short worker thread so a slow or absent dock never blocks the tray."""
from __future__ import annotations

import logging
import threading

from ..backend import xgm
from ..events import events
from . import Service, register

log = logging.getLogger("ghelper")


class XgmService(Service):
    def start(self):
        events().resumed.connect(self.init)
        self.init()

    def stop(self):
        try:
            events().resumed.disconnect(self.init)
        except (RuntimeError, TypeError):
            pass
        try:
            xgm.notify_shutdown()
        except Exception:  # noqa: BLE001
            log.exception("XG Mobile shutdown notice")

    def init(self):
        light = bool(self.ctl.cfg.get("xmg_light", 1))   # upstream's key, spelt "xmg"; on unless turned off
        threading.Thread(target=self._init, args=(light,), name="xgm-init", daemon=True).start()

    @staticmethod
    def _init(light: bool):
        try:
            if xgm.connected():
                xgm.init(light)
        except Exception:  # noqa: BLE001
            log.exception("XG Mobile init")


register(XgmService)
