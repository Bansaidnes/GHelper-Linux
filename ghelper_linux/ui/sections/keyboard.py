"""panelKeyboard + panelRearLight (G-Helper app/Settings.cs InitAura / InitRearLight / VisualiseAura):
Aura mode, colour 1/2 (per-key editor in Custom mode), the Extra window, and the Z13 rear light."""
from __future__ import annotations

from ...backend import aura_proto as P
from ...backend.aura import lighting
from ..aura_widgets import DualColorButton, pick_color
from ..theme import RButton, combo, px, tip, title_row
from .base import Section, cell, panel, table


class KeyboardSection(Section):
    def __init__(self, win):
        super().__init__(win)
        self.lt = lighting(self.ctl)
        self.keys_window = None
        w, lay = panel(px(20), px(20), px(20), 0)                  # Padding(20, 20, 20, 0)
        hdr, _ = title_row("icons8-keyboard-32.png", "Laptop Keyboard")
        lay.addWidget(hdr)
        g = table(3, spacing=0)
        self.combo = combo()
        self.btn_color = DualColorButton("Color")
        self.btn_color.clicked.connect(self.pick_color)
        self.btn_color.swatch2_clicked.connect(self.pick_color2)
        self.btn_extra = RButton("Extra", "icons8-settings-32.png", secondary=True, radius=2, layout="before",
                                 height=px(48))
        self.btn_extra.clicked.connect(win.open_extra)
        g.addWidget(cell(self.combo, px(7), px(7), px(7), px(4)), 0, 0)
        g.addWidget(cell(self.btn_color, px(4), px(4), px(4), px(4)), 0, 1)
        g.addWidget(cell(self.btn_extra, px(4), px(4), px(4), px(4)), 0, 2)
        lay.addLayout(g)
        self.lab_backlight = tip()                                 # labelBacklight 34
        self.lab_backlight.setFixedHeight(px(34))
        self.lab_backlight.setContentsMargins(px(4), 0, px(4), 0)
        lay.addWidget(self.lab_backlight)
        self.lay.addWidget(w)

        has_aura = self.lt.backend is not None and not self.ctl.model.no_aura    # AppConfig.NoAura()
        modes = {}
        if has_aura:
            try:
                self.lt.migrate_power_cfg()
                self.lt.import_asusd()
                modes = self.lt.modes()
            except Exception as e:  # noqa: BLE001 - never break the main window
                self.win.err("Reading keyboard lighting", e)
                has_aura = False
        for m, name in modes.items():
            self.combo.addItem(name, m)
        self.combo.setVisible(has_aura and bool(modes))
        self.btn_color.setVisible(has_aura and not self.lt.family.is_white)
        self.combo.currentIndexChanged.connect(self.set_mode)

        # panelRearLight (Z13): title, mode combo, colour
        self.rear = None
        if has_aura and self.lt.rear_light():
            rw, rlay = panel(px(20), px(20), px(20), 0)
            rhdr, _ = title_row("icons8-keyboard-32.png", "Rear Light")
            rlay.addWidget(rhdr)
            rg = table(3, spacing=0)
            self.combo_rear = combo()
            for m, name in P.REAR_MODES.items():
                self.combo_rear.addItem(name, m)
            self.btn_rear = DualColorButton("Color")
            self.btn_rear.clicked.connect(self.pick_rear)
            rg.addWidget(cell(self.combo_rear, px(7), px(7), px(7), px(4)), 0, 0)
            rg.addWidget(cell(self.btn_rear, px(4), px(4), px(4), px(4)), 0, 1)
            rlay.addLayout(rg)
            self.lay.addWidget(rw)
            self.rear = rw
            self.combo_rear.currentIndexChanged.connect(self.set_rear_mode)

    # ------------------------------------------------------------------ visualise
    def refresh(self):
        if not self.combo.isVisible():
            return
        mode = self.lt.mode()
        self.combo.blockSignals(True)
        self.combo.setCurrentIndex(max(0, self.combo.findData(mode)))
        self.combo.blockSignals(False)
        self.visualise()
        if self.rear is not None:
            self.combo_rear.blockSignals(True)
            self.combo_rear.setCurrentIndex(max(0, self.combo_rear.findData(int(self.ctl.cfg.get("rear_mode", 0)))))
            self.combo_rear.blockSignals(False)

    def visualise(self):
        """VisualiseAura: swatches and the hint under the panel."""
        mode = self.lt.mode()
        fam = self.lt.family
        self.btn_color.set_swatch(self.lt.color1(), self.lt.color2() if P.has_second_color(fam, mode) else None)
        if self.rear is not None:
            self.btn_rear.set_swatch(P.int_color(self.ctl.cfg.get("rear_color", -1)), None)
        self.lab_backlight.setText("Ambient mode may increase resource usage" if mode == P.AMBIENT else "")

    def _apply(self, what):
        try:
            self.lt.apply()
        except Exception as e:  # noqa: BLE001 - asusd/hid/sysfs errors land in a dialog
            self.win.err(what, e)
        self.visualise()

    # ------------------------------------------------------------------ actions
    def set_mode(self, _i):
        self.lt.store(aura_mode=int(self.combo.currentData()))
        self._apply("Changing keyboard mode")

    def pick_color(self):
        if self.lt.mode() == P.CUSTOM:              # ButtonKeyboardColor_Click: Custom opens the key editor
            return self.toggle_keys()
        rgb = pick_color(self, self.lt.color1(), "Keyboard colour")
        if rgb:
            self.lt.store(aura_color=rgb)
            self._apply("Changing keyboard colour")

    def pick_color2(self):
        rgb = pick_color(self, self.lt.color2(), "Keyboard colour 2")
        if rgb:
            self.lt.store(aura_color2=rgb)
            self._apply("Changing keyboard colour")

    def toggle_keys(self):
        """Settings.ToggleAuraKeys."""
        if self.keys_window is not None and self.keys_window.isVisible():
            self.keys_window.close()
            self.keys_window = None
            return
        from ..aura_keys import AuraKeysWindow
        self.keys_window = AuraKeysWindow(self.ctl, anchor=self.window())
        self.keys_window.show()

    def set_rear_mode(self, _i):
        self.ctl.cfg["rear_mode"] = int(self.combo_rear.currentData())
        self.ctl.save()
        try:
            self.lt.apply_rear()
        except Exception as e:  # noqa: BLE001
            self.win.err("Rear light", e)

    def pick_rear(self):
        rgb = pick_color(self, P.int_color(self.ctl.cfg.get("rear_color", -1)), "Rear light colour")
        if rgb:
            self.lt.store(rear_color=rgb)
            try:
                self.lt.apply_rear()
            except Exception as e:  # noqa: BLE001
                self.win.err("Rear light", e)
            self.visualise()
