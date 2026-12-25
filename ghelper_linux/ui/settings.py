"""Main window, laid out like G-Helper's Settings form (app/Settings.Designer.cs). Each panel is a
section in ui/sections/; a section the laptop has no hardware or backend for hides itself."""
from __future__ import annotations

import logging
import sys
import time

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtWidgets import QMessageBox, QVBoxLayout, QWidget

from ..backend.sensors import Snapshot
from ..events import events
from .peripherals_widgets import Background
from .sections import ORDER
from .theme import px
from .. import errors

log = logging.getLogger("ghelper")


class SettingsWindow(QWidget):
    """The Settings form. It also owns the secondary windows (G-Helper's fansForm, extraForm, updatesForm,
    matrixForm, slashForm, handheldForm, overlayForm, mouseSettings): one instance each, created on first use
    from the ui/windows registry, placed to the left of this window, closed together with it (HideAll).

    The open_* callbacks are kept for the existing sections; by default they open (toggle) the window of that
    name here. `open_window(name)` is the generic form for sections that open any registered window."""

    def __init__(self, ctl, open_fans=None, open_extra=None, open_slash=None, open_updates=None, quit_app=None,
                 autostart=None, window_icon=None):
        super().__init__()
        self.ctl = ctl
        self.autostart = autostart
        self.child_windows: dict = {}
        self.window_icon = window_icon
        self.last_lost_focus = 0.0
        self.open_fans = open_fans or (lambda: self.toggle_window("fans"))
        self.open_extra = open_extra or (lambda: self.toggle_window("extra"))
        self.open_slash = open_slash or (lambda: self.toggle_window("slash"))
        self.open_updates = open_updates or (lambda: self.toggle_window("updates"))
        self.quit_app = quit_app or (lambda: None)
        self.on_battery = None
        self._slow = Background()               # refresh_soon()
        self._slow.done.connect(self._refresh_slow)
        self._slow_state = ""                   # "", "running", "again"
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

        self.ev = events()
        self.ev.set_interval(10000)     # starts hidden (tray): showEvent speeds it up, hideEvent never comes
        self.on_battery = self.ev.on_battery
        self.ev.tick.connect(self.on_tick)
        self.ev.power_changed.connect(lambda b: setattr(self, "on_battery", b))
        self.refresh()

    # ---------------------------------------------------------------- secondary windows
    def window(self, name: str):
        """The (single) window `name` from the registry, created on first use; None if it can't be built."""
        w = self.child_windows.get(name)
        if w is None:
            from . import windows
            try:
                w = windows.create(name, self.ctl)
            except Exception:  # noqa: BLE001 - a broken window must not take the app down
                log.exception("window %s", name)
                return None
            if self.window_icon is not None:
                w.setWindowIcon(self.window_icon)
            if hasattr(w, "anchor"):
                w.anchor = self
            self.child_windows[name] = w
        return w

    def open_window(self, name: str, toggle: bool = False):
        """Show window `name` beside this one (toggle=True closes it when it is already open, like the
        buttons in G-Helper). Returns the window."""
        w = self.window(name)
        if w is None:
            return None
        if w.isVisible():
            if toggle:
                w.close()
            else:
                w.raise_()
                w.activateWindow()
            return w
        self.place_beside(w)
        w.show()
        w.raise_()
        w.activateWindow()
        return w

    def toggle_window(self, name: str):
        return self.open_window(name, toggle=True)

    def open_matrix(self):
        return self.toggle_window("matrix")

    def open_handheld(self):
        return self.toggle_window("handheld")

    def open_mouse(self, index: int = 0):
        return self.toggle_window("mouse" if index == 0 else f"mouse{index + 1}")

    def toggle_overlay(self):
        """Overlay on/off (the app replaces this with a version that also refreshes the tray menu)."""
        from ..overlay import controller
        return controller(self.ctl).toggle()

    def open_overlay_config(self):
        return self.toggle_window("overlay")

    def place_beside(self, w):
        """FormPosition: 5 px to the left of this window, top aligned. (On Wayland only a window manager
        script can place windows: kwin/place.js does it on KDE.)"""
        if hasattr(w, "position"):
            w.position()
        elif self.isVisible():
            g = self.frameGeometry()
            w.move(g.left() - w.frameGeometry().width() - 5, g.top())

    def open_children(self) -> list:
        """The secondary windows on screen, with the ones the mouse, headset and key color buttons open."""
        ws = list(self.child_windows.values())
        for mod in ("peripherals", "headset"):
            m = sys.modules.get(f"{__package__}.{mod}")
            ws += list(m._open.values()) if m else []
        ws += [getattr(s, "keys_window", None) for s in self.sections]
        out = []
        for w in ws:
            try:
                if w is not None and w not in out and w.isVisible():
                    out.append(w)
            except RuntimeError:            # already deleted
                pass
        return out

    def close_children(self):
        """HideAll: the secondary windows close with the main window."""
        for w in self.open_children():
            w.close()

    def has_any_focus(self, tray_click: bool = False) -> bool:
        """HasAnyFocus: this window or one of its windows is active (or was a moment ago, for a tray click
        that already took the focus away)."""
        if self.isActiveWindow() or any(w.isActiveWindow() for w in self.open_children()):
            return True
        return tray_click and time.monotonic() - self.last_lost_focus < 0.3

    def changeEvent(self, e):
        from PySide6.QtCore import QEvent
        if e.type() == QEvent.ActivationChange and not self.isActiveWindow():
            self.last_lost_focus = time.monotonic()
        super().changeEvent(e)

    # ---------------------------------------------------------------- shared helpers for sections
    def err(self, what, e):
        log.warning("%s: %s", what, e)
        QMessageBox.warning(self, "G-Helper Linux", errors.explain(what, e))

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
        self.ev.set_interval(2000)
        self.refresh_soon()                     # the slow panels follow: the window must not wait for them
        super().showEvent(e)
        self._refits = 0
        QTimer.singleShot(0, self.fit)          # sizes are only final once the shown window has been polished

    def resizeEvent(self, e):
        # The compositor's first configure can arrive after the fit and shrink the window back. Fit again a few
        # times per show (never more, so a screen too short for the window can't start a resize loop).
        super().resizeEvent(e)
        if self.isVisible() and e.size().height() < self.sizeHint().height() and getattr(self, "_refits", 5) < 5:
            self._refits += 1
            QTimer.singleShot(50, self.fit)

    def event(self, e):
        # a section appeared, grew or changed its text: fit at once instead of waiting for the 2 s sensor tick
        if e.type() == QEvent.LayoutRequest and not getattr(self, "_fit_queued", False):
            self._fit_queued = True
            QTimer.singleShot(0, self._queued_fit)
        return super().event(e)

    def _queued_fit(self):
        self._fit_queued = False
        if self.isVisible():
            self.fit()

    def hideEvent(self, e):
        self.ev.set_interval(10000)  # keep background checks cheap while hidden
        self.close_children()
        super().hideEvent(e)

    def refresh(self):
        self._refresh(self.sections)
        self.refresh_sensors()
        self.fit()

    @staticmethod
    def _refresh(sections):
        for sec in sections:
            try:
                sec.refresh()
            except Exception:  # noqa: BLE001
                log.exception("refresh %s", type(sec).__name__)

    def refresh_soon(self):
        """refresh() without the wait: panels that start programs to read their state (screen, visual mode,
        speakers) keep what they showed last until a worker has read it."""
        self._refresh([s for s in self.sections if not s.slow])
        self.refresh_sensors()
        self.fit()
        if self._slow_state:
            self._slow_state = "again"          # changed while a read was running: read once more after it
            return
        self._slow_state = "running"
        self._slow.run(self._prefetch)

    def _prefetch(self):
        for sec in self.sections:
            if sec.slow:
                try:
                    sec.prefetch()
                except Exception as e:  # noqa: BLE001 - refresh() reports it
                    log.debug("prefetch %s: %s", type(sec).__name__, e)

    def _refresh_slow(self, _res):
        again, self._slow_state = self._slow_state == "again", ""
        self._refresh([s for s in self.sections if s.slow])
        self.fit()
        if again:
            self.refresh_soon()

    def fit(self):
        """Height follows the sections (G-Helper's AutoSize form). The fixed width stops Qt from enforcing the
        layout's minimum height, so a section that appears after the window was sized (the Screen panel once
        the desktop reports its displays, a GPU panel once cardwired is up) would otherwise squash the rest."""
        h = self.sizeHint().height()
        if h > 0 and h != self.height():
            self.setFixedHeight(h)
            # The compositor's first configure can put the old height back after the fixed height changed; the
            # fixed height then already equals h, setFixedHeight does nothing, and the window stays squashed until
            # it's hidden and shown again. Ask for the size explicitly.
            self.resize(self.width(), h)

    def refresh_sensors(self):
        self.ev.poll()

    def on_tick(self, s):
        if self.on_battery is None:
            self.on_battery = s.on_battery
        if not self.isVisible():
            return
        for sec in self.sections:
            try:
                sec.sensors(s)
            except Exception:  # noqa: BLE001
                log.exception("sensors %s", type(sec).__name__)
        self.fit()
