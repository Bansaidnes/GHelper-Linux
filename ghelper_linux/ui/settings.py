"""Main window, laid out like G-Helper's Settings form (app/Settings.Designer.cs). Each panel is a
section in ui/sections/; a section the laptop has no hardware or backend for hides itself."""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QMessageBox, QVBoxLayout, QWidget

from ..backend.sensors import Sensors, Snapshot
from .sections import ORDER
from .theme import px

log = logging.getLogger("ghelper")


class SettingsWindow(QWidget):
    def __init__(self, ctl, open_fans, open_extra, open_slash, open_updates, quit_app, autostart):
        super().__init__()
        self.ctl = ctl
        self.sensors_reader = Sensors()
        self.autostart = autostart
        self.open_fans, self.open_extra, self.open_slash = open_fans, open_extra, open_slash
        self.open_updates, self.quit_app = open_updates, quit_app
        self.on_battery = None
        model = ctl.model.bios_model or ctl.model.short
        self.setWindowTitle(f"G-Helper Linux - {model}" if model else "G-Helper Linux")  # "G-Helper - <model>"
        self.setWindowFlags(Qt.Window | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)
        self.setFixedWidth(px(849))                                # ClientSize 849
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)                        # Padding 11
        root.setSpacing(0)
        self.sections = []
        for cls in ORDER:
            try:
                sec = cls(self)
                if not sec.present():
                    continue
            except Exception:  # noqa: BLE001 - one broken backend must not take the window down
                log.exception("section %s", cls.__name__)
                continue
            root.addWidget(sec)
            self.sections.append(sec)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh_sensors)
        self.timer.start(2000)
        self.refresh()

    # ---------------------------------------------------------------- shared helpers for sections
    def err(self, what, e):
        log.warning("%s: %s", what, e)
        QMessageBox.warning(self, "G-Helper Linux", f"{what} failed:\n{e}")

    def fan_text(self, rpm):
        if rpm is None:
            return "-"
        return f"{rpm}RPM" if self.ctl.cfg.get("fan_rpm") else f"{Snapshot.pct(rpm)}%"

    def toggle_rpm(self):
        self.ctl.cfg["fan_rpm"] = not self.ctl.cfg.get("fan_rpm")
        self.ctl.save()
        self.refresh_sensors()

    # ---------------------------------------------------------------- refresh
    def showEvent(self, e):
        self.refresh()
        self.timer.start(2000)
        super().showEvent(e)

    def hideEvent(self, e):
        self.timer.start(10000)  # keep background checks cheap while hidden
        super().hideEvent(e)

    def refresh(self):
        for sec in self.sections:
            try:
                sec.refresh()
            except Exception:  # noqa: BLE001
                log.exception("refresh %s", type(sec).__name__)
        self.refresh_sensors()

    def refresh_sensors(self):
        s = self.sensors_reader.read()
        if self.on_battery is not None and s.on_battery != self.on_battery:
            self.on_battery = s.on_battery
            self.ctl.on_power_change(s.on_battery)
            self.refresh()
            return
        self.on_battery = s.on_battery
        if not self.isVisible():
            return
        for sec in self.sections:
            try:
                sec.sensors(s)
            except Exception:  # noqa: BLE001
                log.exception("sensors %s", type(sec).__name__)
