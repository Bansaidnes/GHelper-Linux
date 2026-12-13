"""Hardware overlay (G-Helper's HardwareOverlay + OverlayConfig). `controller(ctl)` is the one instance the tray, the
Settings window and the CLI share."""
from __future__ import annotations

import logging

from . import config

log = logging.getLogger("ghelper")


class OverlayController:
    def __init__(self, ctl):
        self.ctl = ctl
        self.widget = None

    @property
    def enabled(self) -> bool:
        return config.is_overlay(self.ctl.cfg)

    @property
    def game_only(self) -> bool:
        return config.is_game_only(self.ctl.cfg)

    def _widget(self):
        if self.widget is None:
            from .widget import Overlay
            self.widget = Overlay(self.ctl.cfg)
        return self.widget

    def start(self):
        try:
            self._widget().start()
        except Exception:  # noqa: BLE001
            log.exception("overlay")

    def stop(self):
        if self.widget is not None:
            self.widget.stop()

    def apply(self):
        """Start or stop the window to match the 'overlay' flag (app start)."""
        from . import mangohud
        mangohud.refresh()
        self._cleanup_timer()
        if self.enabled:
            self.start()
        else:
            self.stop()

    def _cleanup_timer(self):
        """MangoHud logs keep growing while games run with the launch option, overlay on or off: clean them every
        10 minutes, from the tray process rather than the overlay window."""
        if getattr(self, "_mh_timer", None) is not None:
            return
        from PySide6.QtCore import QCoreApplication, QTimer
        if QCoreApplication.instance() is None:
            return
        from . import mangohud
        self._mh_timer = QTimer()
        self._mh_timer.setInterval(600_000)
        self._mh_timer.timeout.connect(lambda: mangohud.log_dir().is_dir() and mangohud.cleanup())
        self._mh_timer.start()

    def toggle(self) -> bool:
        """ToggleOverlay."""
        on = not self.enabled
        self.ctl.cfg["overlay"] = int(on)
        self.ctl.save()
        log.info("Overlay %s%s", "On" if on else "Off", " (game only)" if self.game_only else "")
        self.apply()
        return on

    def toggle_game_only(self):
        self.ctl.cfg["overlay_game_only"] = 0 if self.game_only else 1
        self.ctl.save()
        if self.enabled:
            self.stop()
            self.start()

    def refresh(self):
        """RefreshSettings (after the config window changed a key)."""
        if self.widget is not None and self.enabled:
            self.widget.refresh_settings()


_controller: OverlayController | None = None


def controller(ctl) -> OverlayController:
    global _controller
    if _controller is None or _controller.ctl is not ctl:
        _controller = OverlayController(ctl)
    return _controller
