"""Headset settings window, laid out like G-Helper's AsusHeadsetSettings form (app/AsusHeadsetSettings.Designer.cs)
with the parts the ported models have: Lighting (effect, colour, sync with the laptop) and Audio (AI noise
cancellation for the microphone), plus Reset.

Every request runs on a worker thread: one lighting change is about 34 USB requests, and a headset that stops
answering would otherwise freeze the window for seconds. Failures are shown, and the controls go back to what the
headset last accepted."""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QLabel, QMessageBox, QVBoxLayout, QWidget

from .. import errors
from ..backend.peripherals import AsusHeadset, LightMode
from ..backend.peripherals import peripherals as provider
from ..backend.peripherals.headset import MODE_NAMES, NC_LEVELS
from ..services.peripherals import bridge
from .aura_widgets import pick_color
from .peripherals import _row, _section
from .peripherals_widgets import Background
from .theme import ColorButton, RButton, combo, icon, px

log = logging.getLogger("ghelper")


class HeadsetWindow(QWidget):
    def __init__(self, ctl, headset: AsusHeadset | None = None):
        super().__init__()
        self.ctl = ctl
        self.headset = headset
        self.loading = True
        self.busy = False
        self.setWindowTitle(headset.name if headset else "Headset")
        self.setWindowFlags(Qt.Window | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)
        self.setWindowIcon(icon("icons8-headphones-48.png"))
        outer = QVBoxLayout(self)
        outer.setContentsMargins(px(14), px(14), px(14), px(14))
        outer.setSpacing(0)
        if headset is None:
            lab = QLabel("No ASUS headset connected.")
            lab.setAlignment(Qt.AlignCenter)
            outer.addWidget(lab)
            self.setFixedSize(px(900), px(300))
            return
        self.bg = Background()
        self.bg.done.connect(self._done)
        self._build(outer)
        self.loading = False
        self.visualize()
        bridge().changed.connect(self.on_changed)
        self.setFixedWidth(px(900))
        self.adjustSize()

    # ================================================================== build
    def _build(self, outer):
        h = self.headset
        outer.addWidget(_section("icons8-color-32.png", "Lighting"))
        self.modes = [LightMode.OFF, *h.modes]
        self.combo_mode = combo(px(40))
        self.combo_mode.setFixedWidth(px(378))
        self.combo_mode.addItems([MODE_NAMES[m] for m in self.modes])
        w, _ = _row(56, QLabel("Lighting Mode"), self.combo_mode, pad=(10, 8, 8, 0))
        outer.addWidget(w)
        self.combo_mode.activated.connect(self.on_mode)
        self.check_sync = QCheckBox("Sync with laptop")
        self.check_sync.setToolTip("Copy the laptop keyboard's lighting effect and color to the headset")
        self.btn_color = ColorButton("Color")
        self.btn_color.setFixedWidth(px(180))
        w, lay = _row(54, self.check_sync, pad=(10, 0, 8, 0))
        lay.addWidget(self.btn_color)
        outer.addWidget(w)
        self.check_sync.toggled.connect(self.on_sync)
        self.btn_color.clicked.connect(self.on_color)
        self.controls = [self.combo_mode, self.check_sync, self.btn_color]
        if h.has_noise_reduction:
            outer.addSpacing(px(14))
            outer.addWidget(_section("speaker-32.png", "Audio"))
            self.check_nc = QCheckBox("Noise Reduction")
            self.check_nc.setToolTip("AI noise cancellation for the headset's microphone")
            self.combo_nc = combo(px(40))
            self.combo_nc.setFixedWidth(px(378))
            self.combo_nc.addItems(NC_LEVELS)
            self.combo_nc.setVisible(h.has_noise_level)
            w, _ = _row(56, self.check_nc, self.combo_nc, pad=(10, 8, 8, 0))
            outer.addWidget(w)
            self.check_nc.toggled.connect(self.on_nc)
            self.combo_nc.activated.connect(lambda _i: self.on_nc(self.check_nc.isChecked()))
            self.controls += [self.check_nc, self.combo_nc]
        if h.has_reset:
            outer.addSpacing(px(14))
            self.btn_reset = RButton("Reset", radius=2, height=px(50))
            self.btn_reset.setToolTip("Put the headset's own settings back to the factory defaults")
            self.btn_reset.clicked.connect(self.on_reset)
            outer.addWidget(self.btn_reset)
            self.controls.append(self.btn_reset)
        outer.addStretch(1)

    # ================================================================== state
    def visualize(self):
        h = self.headset
        self.loading = True
        try:
            if h.mode in self.modes:
                self.combo_mode.setCurrentIndex(self.modes.index(h.mode))
            self.btn_color.set_swatch(h.color)
            self.btn_color.setVisible(h.mode not in (LightMode.OFF, LightMode.COLOR_CYCLE, LightMode.RAINBOW))
            self.check_sync.setChecked(provider().headset_aura_sync())
            if h.has_noise_reduction:
                self.check_nc.setChecked(h.nc_enabled)
                self.combo_nc.setCurrentIndex(h.nc_level)
                self.combo_nc.setEnabled(h.nc_enabled and not self.busy)
            for c in self.controls:
                if c is not getattr(self, "combo_nc", None):
                    c.setEnabled(not self.busy)
        finally:
            self.loading = False

    def run(self, fn):
        """Run one headset request on the worker thread; the controls wait until it ends."""
        if self.loading or self.busy:
            return
        self.busy = True
        self.visualize()
        self.bg.run(fn)

    def _done(self, result):
        self.busy = False
        if isinstance(result, Exception):
            log.warning("%s: %s", self.headset.name, result)
            QMessageBox.warning(self, self.headset.name, errors.explain(None, result))
        self.visualize()

    def on_changed(self):
        """Device list changed (service thread, queued to the Qt thread)."""
        if self.headset not in provider().headset_snapshot():
            self.close()

    # ================================================================== handlers
    def on_mode(self, i):
        if 0 <= i < len(self.modes):
            mode, h = self.modes[i], self.headset
            self.run(lambda: h.set_lighting(mode, h.color))

    def on_color(self):
        h = self.headset
        c = pick_color(self, h.color)
        if c is None:
            return
        mode = h.mode if h.mode not in (LightMode.OFF, LightMode.MUSIC) else h.effect
        if h.mode == LightMode.MUSIC:
            h.color = c                 # music frames take their hue from the colour
            self.visualize()
            return
        self.run(lambda: h.set_lighting(mode, c))

    def on_sync(self, on):
        if self.loading:
            return
        provider().set_headset_aura_sync(on)
        if on:
            from ..backend import aura_proto as P
            cfg = self.ctl.cfg
            color = P.int_color(cfg["aura_color"]) if "aura_color" in cfg else (255, 255, 255)
            self.run(lambda: self.headset.sync_from_keyboard_aura(int(cfg.get("aura_mode", 0)), color))

    def on_nc(self, on):
        if self.loading:
            return
        level = self.combo_nc.currentIndex()
        self.run(lambda: self.headset.set_noise_reduction(bool(on), level))

    def on_reset(self):
        if QMessageBox.question(self, self.headset.name,
                                "Reset the headset's own settings to the factory defaults?") != QMessageBox.Yes:
            return
        self.run(self.headset.reset_to_defaults)


# ---------------------------------------------------------------------------------------------- opening
_open: dict[int, HeadsetWindow] = {}


def open_headset(ctl, headset: AsusHeadset) -> HeadsetWindow:
    """Show (or raise) the settings window of one headset."""
    w = _open.get(id(headset))
    if w is not None:
        try:
            w.show()
            w.raise_()
            return w
        except RuntimeError:
            pass
    w = HeadsetWindow(ctl, headset)
    _open[id(headset)] = w
    w.setAttribute(Qt.WA_DeleteOnClose, True)
    w.destroyed.connect(lambda *_: _open.pop(id(headset), None))
    w.show()
    return w


def close_all():
    for w in list(_open.values()):
        try:
            w.close()
        except RuntimeError:
            pass


def window_for(ctl, index: int = 0) -> HeadsetWindow:
    """Registry factory (--simulate screenshots, IPC "open:headset"): the n-th connected headset."""
    p = provider(ctl)
    p.scan()
    hs = p.headset_snapshot()
    return HeadsetWindow(ctl, hs[index] if index < len(hs) else None)
