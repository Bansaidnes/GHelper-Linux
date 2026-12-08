"""Extra window, laid out like G-Helper's Extra form (app/Extra.Designer.cs): Bindings, Backlight, Other.
Only controls with a working Linux backend on this laptop are shown."""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QGridLayout, QLabel, QMessageBox, QVBoxLayout,
                               QWidget)

from .. import hotkeys, kwin
from ..backend import display
from .extra_backlight import BacklightPanel
from .theme import HeaderBar, combo, px

log = logging.getLogger("ghelper")
BINDINGS = [("m4", "M4/ROG:"), ("fn_f4", "FN+F4:")]


class ExtraWindow(QWidget):
    def __init__(self, ctl):
        super().__init__()
        self.ctl = ctl
        self.setWindowTitle("Extra Settings")
        self.setWindowFlags(Qt.Window | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)  # MinimizeBox/MaximizeBox as in the Designer
        self.setFixedWidth(px(1013))
        root = QVBoxLayout(self)
        root.setContentsMargins(px(15), px(15), px(15), px(15))
        root.setSpacing(0)

        # ---------------- Bindings
        if hotkeys.available()[0]:
            root.addWidget(HeaderBar("icons8-keyboard-32.png", "Bindings"))
            g = QGridLayout()                       # tableBindings: Padding(16, 11, 0, 11)
            g.setContentsMargins(px(16), px(11), px(11), px(11) + px(5))
            g.setHorizontalSpacing(0)
            g.setVerticalSpacing(px(6))
            g.setColumnMinimumWidth(0, px(189))
            bindings = {**hotkeys.DEFAULT_BINDINGS, **ctl.cfg.get("bindings", {})}
            for r, (key, label) in enumerate(BINDINGS):
                c = combo()
                c.setFixedWidth(px(358))
                for k, text in hotkeys.ACTIONS.items():
                    c.addItem(text, k)
                c.setCurrentIndex(max(0, c.findData(bindings.get(key, "none"))))
                c.currentIndexChanged.connect(lambda _i, key=key, c=c: self.set_binding(key, c.currentData()))
                lab = QLabel(label)
                lab.setContentsMargins(px(5), 0, 0, 0)
                g.addWidget(lab, r, 0)
                g.addWidget(c, r, 1)
            g.setColumnStretch(2, 1)
            root.addLayout(g)

        # ---------------- Backlight (ui/extra_backlight.py)
        self.backlight = BacklightPanel(ctl, self._run)
        root.addWidget(self.backlight)

        # ---------------- Other
        root.addWidget(HeaderBar("icons8-settings-32.png", "Other"))
        lay = QVBoxLayout()                         # panelSettings: Padding(21, 5, 11, 5)
        lay.setContentsMargins(px(21), px(5), px(11), px(5))
        lay.setSpacing(0)

        def check(text, checked, slot, tip=None):
            c = QCheckBox(text)
            c.setFixedHeight(px(42))
            c.setChecked(bool(checked))
            if tip:
                c.setToolTip(tip)
            c.toggled.connect(slot)
            lay.addWidget(c)
            return c

        check("Stop all apps using GPU when switching to Eco", ctl.cfg.get("gpu_stop_apps"),
              lambda v: self.set_cfg("gpu_stop_apps", v),
              "Without asking, close your apps that hold the NVIDIA GPU so Eco can switch")
        check("Keep GPU disabled on USB-C charger in Optimized mode", ctl.cfg.get("gpu_usbc_eco"),
              lambda v: self.set_cfg("gpu_usbc_eco", v),
              "Optimized treats a USB-C charger like battery and keeps the GPU off")
        if ctl.armoury.has("boot_sound"):
            check("Boot Sound", ctl.armoury.get("boot_sound").value, lambda v: self._armoury("boot_sound", int(v)))
        if ctl.armoury.has("panel_overdrive"):
            check("Disable screen overdrive", ctl.cfg.get("no_overdrive"), self.set_no_overdrive)
        check("Keep app window always on top", ctl.cfg.get("topmost"), self.set_topmost)
        check("Auto Toggle Clamshell Mode", display.clamshell(),
              lambda v: self._run("Clamshell mode", lambda: display.set_clamshell(v)),
              "Closing the lid doesn't sleep while an external monitor is connected")
        root.addLayout(lay)
        root.addStretch(1)

    def _err(self, what, e):
        log.warning("%s: %s", what, e)
        QMessageBox.warning(self, "Extra", f"{what} failed:\n{e}")

    def _run(self, what, fn):
        try:
            fn()
        except Exception as e:
            self._err(what, e)

    def _armoury(self, key, v):
        self._run(key, lambda: self.ctl.armoury.set(key, v))

    def set_cfg(self, key, v):
        self.ctl.cfg[key] = bool(v)
        self.ctl.save()

    def set_binding(self, key, action):
        self.ctl.cfg.setdefault("bindings", {})[key] = action
        self.ctl.save()





    def set_no_overdrive(self, v):
        self.ctl.cfg["no_overdrive"] = bool(v)
        self.ctl.save()
        if v:
            self._armoury("panel_overdrive", 0)

    def set_topmost(self, v):
        self.ctl.cfg["topmost"] = bool(v)
        self.ctl.save()
        kwin.load(topmost=bool(v))
