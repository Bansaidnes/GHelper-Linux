"""Mouse settings window, laid out like G-Helper's AsusMouseSettings form (app/AsusMouseSettings.Designer.cs):
battery and profile on top, Performance (DPI profiles, polling rate, angle snapping, ...), Lighting, Energy and
the profile buttons, with the key-bindings column on the left. Designer values are 192 DPI, px() halves them.

Every control is built only if the model has the capability (MouseSpec); what a model lacks is hidden, never
greyed out. Mouse I/O is synchronous like upstream's; a failing request is logged and shown, never raised."""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QMessageBox,
                               QScrollArea, QSpinBox, QVBoxLayout, QWidget)

from ..backend.peripherals import AsusMouse
from ..backend.peripherals import bindings as bd
from ..backend.peripherals import peripherals as provider
from ..backend.peripherals.values import (MODE_NAMES, ZONE_NAMES, Debounce, Direction, DpiSetting, LiftOff, Mode,
                                          PollingRate, PowerOff, Speed, Zone)
from ..services.peripherals import bridge
from .aura_widgets import pick_color
from .peripherals_widgets import Background, DpiButton, ExpSlider, commit_on_release
from .theme import FORE_MAIN, ColorButton, Combo, Picture, RButton, Slider, combo, draw_icon, enable, icon, px, title_row
from .. import errors

log = logging.getLogger("ghelper")

EXTRA_QSS = """
QSpinBox { background: #2e2e2e; border: 1px solid #373737; border-radius: 3px; padding: 0 3px; }
QScrollArea { border: none; }
"""
SPEED_NAMES = ["Slow", "Normal", "Fast"]
DIR_NAMES = ["Clockwise", "Counterclockwise"]
POWER_NAMES = [" 1 Minute", " 2 Minutes", " 3 Minutes", " 5 Minutes", "10 Minutes", "Never"]
POWER_VALUES = [PowerOff.MINUTES1, PowerOff.MINUTES2, PowerOff.MINUTES3, PowerOff.MINUTES5, PowerOff.MINUTES10,
                PowerOff.NEVER]
ZONE_RATES = [PollingRate.HZ1000, PollingRate.HZ2000, PollingRate.HZ4000, PollingRate.HZ8000]


def _row(height, left=None, right=None, pad=(8, 0, 8, 0)):
    """A fixed-height Designer row: label/check on the left, a control of fixed width on the right."""
    w = QWidget()
    w.setFixedHeight(px(height))
    lay = QHBoxLayout(w)
    lay.setContentsMargins(px(pad[0]), px(pad[1]), px(pad[2]), px(pad[3]))
    lay.setSpacing(px(8))
    if left is not None:
        lay.addWidget(left, 1, Qt.AlignVCenter)
    if right is not None:
        lay.addWidget(right, 0, Qt.AlignVCenter)
    return w, lay


def _section(icon_name, text, right=None):
    """Header row (40 Designer px): picture, bold label, optional control on the right."""
    w, lbl = title_row(icon_name, text)
    lbl.hide()
    lay = w.layout()
    lay.setContentsMargins(px(6), 0, 0, 0)
    lay.setSpacing(px(8))
    if right is not None:
        lay.addWidget(right, 0, Qt.AlignVCenter)
    return w


class MouseWindow(QWidget):
    def __init__(self, ctl, mouse: AsusMouse | None = None):
        super().__init__()
        self.ctl = ctl
        self.mouse = mouse
        self.loading = True
        self.zone = Zone.ALL
        self.shift_layer = False
        self.binding_combos: dict[int, QComboBox] = {}
        self.setStyleSheet(EXTRA_QSS)
        self.setWindowTitle(mouse.name if mouse else "Mouse")
        self.setWindowFlags(Qt.Window | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)
        self.setWindowIcon(icon("icons8-maus-48.png"))
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        if mouse is None:
            lab = QLabel("No ASUS mouse connected.")
            lab.setAlignment(Qt.AlignCenter)
            outer.addWidget(lab)
            self.setFixedSize(px(900), px(300))
            return
        self.bg = Background()
        self.bg.done.connect(self._profile_read)
        self._reading = False
        self._build(outer)
        self.loading = False
        self.visualize()
        bridge().changed.connect(self.on_changed)
        self._connected = True
        self.poll = QTimer(self)
        self.poll.timeout.connect(self.poll_profile)
        if mouse.spec.has_profiles:
            self.poll.start(2000)

    # ================================================================== build
    def _build(self, outer):
        m = self.mouse
        s = m.spec
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        outer.addWidget(scroll)
        body = QWidget()
        scroll.setWidget(body)
        hl = QHBoxLayout(body)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(0)
        self.left = QWidget()
        self.left.setFixedWidth(px(500))
        self._build_bindings(self.left)
        hl.addWidget(self.left, 0, Qt.AlignTop)
        right = QWidget()
        right.setFixedWidth(px(900))
        rl = QVBoxLayout(right)
        rl.setContentsMargins(px(14), px(14), px(14), px(14))
        rl.setSpacing(0)
        hl.addWidget(right, 0, Qt.AlignTop)
        hl.addStretch(1)
        self.right_lay = rl
        self._build_top(rl)
        if s.dpi_profiles > 0:
            self._build_performance(rl)
        if s.rgb:
            self._build_lighting(rl)
        if s.auto_off or s.low_batt:
            self._build_energy(rl)
        if s.has_profiles:
            self._build_buttons(rl)
        rl.addStretch(1)
        self.body, self.scroll = body, scroll
        self.toggle_bindings(m.bindings_ready)
        QTimer.singleShot(0, self.fit)

    def fit(self):
        if self.mouse is None:          # "No ASUS mouse connected." has a fixed size
            return
        scr = QApplication.primaryScreen()
        h = self.body.sizeHint().height() + 4
        w = self.body.sizeHint().width() + 4
        if scr:
            h = min(h, int(scr.availableGeometry().height() * 0.92))
        self.resize(w, h)

    def toggle_bindings(self, show: bool):
        show = show and self.mouse.has_bindings()
        self.left.setVisible(show)
        self.fit()

    # ---------------------------------------------------------------- battery + profile
    def _build_top(self, rl):
        m = self.mouse
        row = QWidget()
        row.setFixedHeight(px(76))
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, px(4), 0, px(4))
        lay.setSpacing(px(8))
        self.panel_battery = QWidget()
        bl = QHBoxLayout(self.panel_battery)
        bl.setContentsMargins(px(4), 0, 0, 0)
        bl.setSpacing(px(8))
        self.pic_battery = Picture("icons8-batterie-voll-geladen-48.png", 26)
        self.lab_battery = QLabel("100%")
        f = QFont(self.font())
        f.setPixelSize(13)
        f.setBold(True)
        self.lab_battery.setFont(f)
        self.lab_charging = QLabel("(Charging)")
        self.lab_charging.setFont(f)
        bl.addWidget(self.pic_battery)
        bl.addWidget(self.lab_battery)
        bl.addWidget(self.lab_charging)
        bl.addStretch(1)
        lay.addWidget(self.panel_battery, 1)
        self.panel_battery.setVisible(m.has_battery())
        self.panel_profiles = QWidget()
        pl = QHBoxLayout(self.panel_profiles)
        pl.setContentsMargins(0, 0, 0, 0)
        lab = QLabel("Profile")
        lab.setObjectName("title")
        self.combo_profile = combo(px(40))
        for i in range(m.profile_count()):
            self.combo_profile.addItem(f"Profile {i + 1}")
        self.combo_profile.setFixedWidth(px(302))
        pl.addWidget(lab)
        pl.addStretch(1)
        pl.addWidget(self.combo_profile)
        lay.addWidget(self.panel_profiles, 1)
        self.panel_profiles.setVisible(m.has_profiles())
        self.combo_profile.activated.connect(self.on_profile)
        rl.addWidget(row)

    # ---------------------------------------------------------------- performance
    def _build_performance(self, rl):
        m = self.mouse
        s = m.spec
        rl.addWidget(_section("icons8-gauge-32.png", "Performance"))
        # DPI profile buttons (tableDPI, 4 columns of 25 %)
        row = QWidget()
        hl = QHBoxLayout(row)
        hl.setContentsMargins(px(8), px(4), px(8), px(4))
        hl.setSpacing(0)
        self.dpi_buttons: list[DpiButton] = []
        for i in range(4):
            b = DpiButton()
            b.setCheckable(True)
            b.clicked.connect(lambda _c=False, i=i: self.on_dpi_button(i))
            hl.addWidget(b)
            self.dpi_buttons.append(b)
        rl.addWidget(row)
        # DPI tile: label + colour button
        self.btn_dpi_color = ColorButton("Color")
        self.btn_dpi_color.setFixedSize(px(254), px(44))
        lab = QLabel("DPI")
        w, _ = _row(54, lab, self.btn_dpi_color, pad=(8, 0, 0, 0))
        self.panel_dpi_tile = w
        rl.addWidget(w)
        self.btn_dpi_color.setVisible(m.has_dpi_colors())
        self.btn_dpi_color.clicked.connect(self.on_dpi_color)
        # min / numeric / max
        self.lab_min = QLabel(str(s.min_dpi))
        self.lab_max = QLabel(f"{s.max_dpi}")
        self.lab_max.setAlignment(Qt.AlignRight)
        self.spin_dpi = QSpinBox()
        self.spin_dpi.setRange(s.min_dpi, s.max_dpi)
        self.spin_dpi.setSingleStep(s.dpi_inc)
        self.spin_dpi.setAlignment(Qt.AlignCenter)
        self.spin_dpi.setFixedWidth(px(201))
        self.spin_dpi.setFixedHeight(px(35))
        row = QWidget()
        row.setFixedHeight(px(43))
        hl = QHBoxLayout(row)
        hl.setContentsMargins(px(8), 0, px(8), 0)
        hl.addWidget(self.lab_min, 1)
        hl.addWidget(self.spin_dpi, 0, Qt.AlignCenter)
        hl.addWidget(self.lab_max, 1)
        self.panel_dpi_value = row
        rl.addWidget(row)
        self.slider_dpi = ExpSlider(s.min_dpi, s.max_dpi, s.dpi_inc)
        self.slider_dpi.setFixedHeight(px(40))
        rl.addWidget(self.slider_dpi)
        rl.addSpacing(px(14))
        self.slider_dpi.valueChanged.connect(self.on_dpi_slider)
        self.slider_dpi.sliderReleased.connect(self.commit_dpi)
        self.spin_dpi.editingFinished.connect(self.on_dpi_spin)
        self.dpi_dirty = False
        # the other performance rows
        self.panel_other = QWidget()
        ol = QVBoxLayout(self.panel_other)
        ol.setContentsMargins(0, 0, 0, px(14))
        ol.setSpacing(0)
        rl.addWidget(self.panel_other)
        if m.can_set_polling():
            self.combo_polling = combo(px(40))
            self.combo_polling.setFixedWidth(px(374))
            self.fill_polling()
            w, _ = _row(52, QLabel("Polling Rate"), self.combo_polling)
            ol.addWidget(w)
            self.combo_polling.activated.connect(self.on_polling)
        if s.angle_snap or s.angle_tune:
            self.check_angle = QCheckBox("Angle Snapping / Tuning")
            self.slider_angle = Slider(s.tune_min, s.tune_max, s.tune_step)
            self.slider_angle.setFixedWidth(px(278))
            self.lab_angle = QLabel("0°")
            self.lab_angle.setFixedWidth(px(64))
            self.lab_angle.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            w, lay = _row(58, self.check_angle)
            if s.angle_tune:
                lay.addWidget(self.slider_angle)
                lay.addWidget(self.lab_angle)
            ol.addWidget(w)
            self.check_angle.toggled.connect(self.on_angle_check)
            self.slider_angle.valueChanged.connect(lambda v: self.lab_angle.setText(f"{v}°"))
            commit_on_release(self.slider_angle, self.commit_angle)
        if s.motion_sync:
            self.check_motion = QCheckBox("Motion Sync")
            w, _ = _row(54, self.check_motion)
            ol.addWidget(w)
            self.check_motion.toggled.connect(lambda v: self.io(lambda: self.mouse.set_motion_sync(v)))
        if s.zone_mode:
            self.check_zone = QCheckBox("Zone Mode")
            self.combo_zone_rate = combo(px(40))
            self.combo_zone_rate.setFixedWidth(px(176))
            self.combo_zone_rate.addItems(["1000 Hz", "2000 Hz", "4000 Hz", "8000 Hz"])
            self.spin_zone = QSpinBox()
            self.spin_zone.setRange(400, s.max_dpi)
            self.spin_zone.setSingleStep(s.dpi_inc)
            self.spin_zone.setFixedWidth(px(120))
            self.slider_zone = ExpSlider(400, s.max_dpi, s.dpi_inc)
            self.slider_zone.setFixedHeight(px(40))
            w, lay = _row(54, self.check_zone)
            lay.addWidget(self.combo_zone_rate)
            lay.addWidget(self.spin_zone)
            ol.addWidget(w)
            ol.addWidget(self.slider_zone)
            self.check_zone.toggled.connect(self.on_zone_check)
            self.combo_zone_rate.activated.connect(self.on_zone_rate)
            self.slider_zone.valueChanged.connect(lambda _v: self.spin_zone.setValue(self.slider_zone.dpi()))
            self.slider_zone.sliderReleased.connect(self.commit_zone_dpi)
            self.spin_zone.editingFinished.connect(self.on_zone_spin)
        if s.debounce:
            self.slider_debounce = Slider(int(m.min_debounce), int(m.max_debounce), 1)
            self.slider_debounce.setFixedWidth(px(284))
            self.lab_debounce = QLabel("12ms")
            self.lab_debounce.setFixedWidth(px(80))
            self.lab_debounce.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            w, lay = _row(62, QLabel("Button Response"), self.slider_debounce)
            lay.addWidget(self.lab_debounce)
            ol.addWidget(w)
            self.slider_debounce.valueChanged.connect(
                lambda v: self.lab_debounce.setText(f"{m.debounce_ms(Debounce(v))}ms"))
            commit_on_release(self.slider_debounce, lambda: self.io(
                lambda: self.mouse.set_debounce(Debounce(self.slider_debounce.value()))))
        if s.lift_off:
            self.combo_lift = combo(px(40))
            self.combo_lift.addItems(["Low", "High"])
            self.combo_lift.setFixedWidth(px(374))
            w, _ = _row(56, QLabel("Lift Off Distance"), self.combo_lift)
            ol.addWidget(w)
            self.combo_lift.activated.connect(lambda i: self.io(lambda: self.mouse.set_lift_off(LiftOff(i))))
        if s.accel:
            self.slider_accel, self.lab_accel = self._value_slider(ol, "Acceleration", s.max_accel,
                                                                   lambda v: self.mouse.set_acceleration(v))
        if s.decel:
            self.slider_decel, self.lab_decel = self._value_slider(ol, "Deceleration", s.max_decel,
                                                                   lambda v: self.mouse.set_deceleration(v))

    def _value_slider(self, layout, text, maximum, setter):
        sl = Slider(0, maximum, 1)
        sl.setFixedWidth(px(284))
        lab = QLabel("0")
        lab.setFixedWidth(px(80))
        lab.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        w, lay = _row(62, QLabel(text), sl)
        lay.addWidget(lab)
        layout.addWidget(w)
        sl.valueChanged.connect(lambda v: lab.setText(str(v)))
        commit_on_release(sl, lambda: self.io(lambda: setter(sl.value())))
        return sl, lab

    def fill_polling(self):
        self.combo_polling.blockSignals(True)
        self.combo_polling.clear()
        self.combo_polling.addItems([self.mouse.polling_name(r) for r in self.mouse.supported_polling()])
        self.combo_polling.blockSignals(False)

    # ---------------------------------------------------------------- lighting
    def _build_lighting(self, rl):
        m = self.mouse
        s = m.spec
        self.slider_bright = Slider(0, s.max_brightness, 1)
        self.slider_bright.setFixedWidth(px(378))
        rl.addSpacing(px(14))
        rl.addWidget(_section("icons8-color-32.png", "Lighting", self.slider_bright))
        commit_on_release(self.slider_bright, self.on_brightness)
        content = QWidget()
        cl = QVBoxLayout(content)
        cl.setContentsMargins(0, 0, 0, px(14))
        cl.setSpacing(0)
        rl.addWidget(content)
        # zone buttons
        self.zone_buttons: dict[Zone, RButton] = {}
        zones = list(s.zones)
        if len(zones) > 1:
            row = QWidget()
            row.setFixedHeight(px(80))
            zl = QHBoxLayout(row)
            zl.setContentsMargins(px(8), px(4), px(8), px(4))
            zl.setSpacing(px(8))
            for z in [Zone.ALL, Zone.LOGO, Zone.SCROLLWHEEL, Zone.UNDERGLOW, Zone.DOCK]:
                if z != Zone.ALL and z not in zones:
                    continue
                b = RButton(ZONE_NAMES[z], checkable=True, radius=5, height=px(72))
                b.clicked.connect(lambda _c=False, z=z: self.switch_zone(z))
                zl.addWidget(b)
                self.zone_buttons[z] = b
            cl.addWidget(row)
        self.combo_mode = combo(px(40))
        self.combo_mode.setFixedWidth(px(378))
        w, _ = _row(56, QLabel("Lighting Mode"), self.combo_mode, pad=(10, 8, 8, 0))
        cl.addWidget(w)
        self.combo_mode.activated.connect(self.on_mode)
        self.btn_color = ColorButton("Color")
        self.btn_color.setFixedWidth(px(180))
        self.check_random = QCheckBox("Random")
        self.check_sync = QCheckBox("Sync with laptop")
        self.check_sync.setFixedWidth(px(477))
        w, lay = _row(54, self.check_sync, pad=(10, 0, 8, 0))
        lay.addWidget(self.btn_color)
        lay.addWidget(self.check_random)
        lay.addStretch(1)
        self.row_color = w
        cl.addWidget(w)
        self.btn_color.clicked.connect(self.on_color)
        self.check_random.toggled.connect(self.on_random)
        self.check_sync.toggled.connect(self.on_sync)
        self.combo_speed = combo(px(40))
        self.combo_speed.setFixedWidth(px(376))
        self.combo_speed.addItems(SPEED_NAMES)
        self.row_speed, _ = _row(52, QLabel("Animation Speed"), self.combo_speed, pad=(10, 4, 8, 0))
        cl.addWidget(self.row_speed)
        self.combo_speed.activated.connect(self.on_speed)
        self.combo_dir = combo(px(40))
        self.combo_dir.setFixedWidth(px(376))
        self.combo_dir.addItems(DIR_NAMES)
        self.row_dir, _ = _row(52, QLabel("Animation Direction"), self.combo_dir, pad=(10, 4, 8, 0))
        cl.addWidget(self.row_dir)
        self.combo_dir.activated.connect(self.on_direction)
        self.modes: list[Mode] = []

    def init_modes(self):
        m = self.mouse
        self.modes = [x for x in Mode if m.mode_supported(x) and m.mode_supported_for_zone(x, self.zone)]
        self.combo_mode.blockSignals(True)
        self.combo_mode.clear()
        self.combo_mode.addItems([MODE_NAMES[x] for x in self.modes])
        self.combo_mode.blockSignals(False)

    # ---------------------------------------------------------------- energy
    def _build_energy(self, rl):
        m = self.mouse
        s = m.spec
        rl.addSpacing(px(14))
        rl.addWidget(_section("icons8-charging-battery-32.png", "Energy"))
        if s.auto_off:
            self.combo_off = combo(px(40))
            self.combo_off.setFixedWidth(px(378))
            self.combo_off.addItems(POWER_NAMES)
            w, _ = _row(52, QLabel("Auto Power Off After"), self.combo_off, pad=(10, 8, 8, 0))
            rl.addWidget(w)
            self.combo_off.activated.connect(self.on_power_off)
        if s.low_batt:
            self.slider_low = Slider(0, s.low_batt_max, s.low_batt_step)
            self.slider_low.setFixedWidth(px(324))
            self.lab_low = QLabel("20%")
            self.lab_low.setFixedWidth(px(64))
            self.lab_low.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            w, lay = _row(60, QLabel("Low Battery Warning at"), self.slider_low, pad=(10, 8, 8, 0))
            lay.addWidget(self.lab_low)
            rl.addWidget(w)
            self.slider_low.valueChanged.connect(lambda v: self.lab_low.setText(f"{v}%"))
            commit_on_release(self.slider_low, lambda: self.io(
                lambda: self.mouse.set_energy(self.slider_low.value(), self.mouse.power_off)))

    # ---------------------------------------------------------------- bottom buttons
    def _build_buttons(self, rl):
        rl.addSpacing(px(14))
        row = QWidget()
        row.setFixedHeight(px(66))
        hl = QHBoxLayout(row)
        hl.setContentsMargins(px(4), px(8), px(4), px(8))
        hl.setSpacing(px(8))
        self.btn_export = RButton("Export Profile", radius=2, height=px(50))
        self.btn_import = RButton("Import Profile", radius=2, height=px(50))
        hl.addWidget(self.btn_export)
        hl.addWidget(self.btn_import)
        rl.addWidget(row)
        self.btn_sync = RButton("Synchronize with mouse", radius=2, height=px(50))
        row2 = QWidget()
        row2.setFixedHeight(px(66))
        hl2 = QHBoxLayout(row2)
        hl2.setContentsMargins(px(4), px(8), px(4), px(8))
        hl2.addWidget(self.btn_sync)
        rl.addWidget(row2)
        self.btn_export.clicked.connect(self.on_export)
        self.btn_import.clicked.connect(self.on_import)
        self.btn_sync.clicked.connect(self.resync)

    # ---------------------------------------------------------------- bindings column
    def _build_bindings(self, left):
        m = self.mouse
        ll = QVBoxLayout(left)
        ll.setContentsMargins(px(10), px(10), px(10), px(10))
        ll.setSpacing(0)
        if not m.has_bindings():
            return
        hdr = _section("icons8-keyboard-32.png", "Key Bindings")
        hdr.setFixedHeight(px(48))
        ll.addWidget(hdr)
        ll.addSpacing(px(16))
        pic = QLabel()
        pm = icon("mouse-layout.png").pixmap(px(296) * 2, px(296) * 2)
        pic.setPixmap(pm.scaled(px(480), px(296), Qt.KeepAspectRatio, Qt.SmoothTransformation))
        pic.setAlignment(Qt.AlignCenter)
        pic.setFixedHeight(px(296))
        ll.addWidget(pic)
        self.nav = QWidget()
        nl = QHBoxLayout(self.nav)
        nl.setContentsMargins(0, 0, 0, px(18))
        self.btn_normal = RButton("Normal", checkable=True, radius=2, height=px(58))
        self.btn_shift = RButton("Shift", checkable=True, radius=2, height=px(58))
        self.btn_normal.setChecked(True)
        nl.addWidget(self.btn_normal)
        nl.addWidget(self.btn_shift)
        self.btn_normal.clicked.connect(lambda: self.set_layer(False))
        self.btn_shift.clicked.connect(lambda: self.set_layer(True))
        ll.addWidget(self.nav)
        self.nav.setVisible(m.has_speed_shift())
        ll.addSpacing(px(12))
        for slot, (_src, name) in m.button_slots().items():
            lab = QLabel(name)
            c = Combo()
            c.setFixedHeight(px(40))
            self.fill_binding_combo(c)
            c.activated.connect(lambda _i, slot=slot, c=c: self.on_binding(slot, c))
            row = QWidget()
            row.setFixedHeight(px(52))
            hl = QHBoxLayout(row)
            hl.setContentsMargins(px(14), px(6), px(6), px(6))
            lab.setFixedWidth(px(200))
            hl.addWidget(lab)
            c.setFixedWidth(px(260))
            hl.addWidget(c)
            ll.addWidget(row)
            self.binding_combos[slot] = c
        ll.addSpacing(px(8))
        self.btn_reset = RButton("Reset", radius=2, height=px(50))
        ll.addWidget(self.btn_reset)
        self.btn_reset.clicked.connect(self.on_reset_bindings)
        ll.addStretch(1)

    def fill_binding_combo(self, c: QComboBox):
        c.clear()
        for label, items in self.mouse.binding_groups():
            c.addItem(f"-- {label} --", None)
            it = c.model().item(c.count() - 1)
            it.setEnabled(False)
            for code, name in items:
                c.addItem(name, code)

    # ================================================================== data -> widgets
    def block(self, widgets, fn):
        for w in widgets:
            w.blockSignals(True)
        try:
            fn()
        finally:
            for w in widgets:
                w.blockSignals(False)

    def visualize(self):
        m = self.mouse
        s = m.spec
        self.loading = True
        sliders = self.findChildren(Slider)
        for sl in sliders:
            sl.loading = True               # or commit_on_release writes these values back to the mouse's flash
        try:
            if s.has_profiles and m.profile < self.combo_profile.count():
                self.combo_profile.setCurrentIndex(m.profile)
            if s.rgb:
                if m.is_zoned():
                    self.zone = s.zones[0]
                self.init_modes()
                self.visualize_lighting()
            if s.dpi_profiles > 0:
                self.visualize_dpi()
            if m.can_set_polling():
                self.fill_polling()
                idx = m.polling_index(m.polling)
                if idx >= 0:
                    self.combo_polling.setCurrentIndex(idx)
            if s.angle_snap or s.angle_tune:
                # the angle before the checkbox (upstream f4b1435f): a checkbox handler must never send a stale angle
                if s.angle_tune:
                    self.slider_angle.setValue(m.angle_adjust)
                self.slider_angle.setVisible(s.angle_tune)
                self.lab_angle.setVisible(s.angle_tune)
                self.check_angle.blockSignals(True)
                self.check_angle.setChecked(m.angle_snapping)
                self.check_angle.blockSignals(False)
            if s.auto_off:
                i = POWER_VALUES.index(m.power_off) if m.power_off in POWER_VALUES else len(POWER_VALUES) - 1
                self.combo_off.setCurrentIndex(i)
            if s.low_batt:
                self.slider_low.setValue(m.low_battery_warning)
                self.lab_low.setText(f"{m.low_battery_warning}%")
            if s.lift_off:
                self.combo_lift.setCurrentIndex(int(m.lift_off))
            if s.debounce:
                self.slider_debounce.setValue(int(m.debounce))
                self.lab_debounce.setText(f"{m.debounce_ms(m.debounce)}ms")
            if s.accel:
                self.slider_accel.setValue(m.acceleration)
            if s.decel:
                self.slider_decel.setValue(m.deceleration)
            if s.motion_sync:
                self.update_motion_sync()
            if s.zone_mode:
                self.block([self.check_zone, self.slider_zone, self.spin_zone, self.combo_zone_rate], self._zone_vals)
                self.update_zone_state()
            if m.has_bindings():
                self.visualize_bindings()
            self.visualize_battery()
        finally:
            self.loading = False
            for sl in sliders:
                sl.loading = False

    def _zone_vals(self):
        m = self.mouse
        self.check_zone.setChecked(m.zone_mode)
        self.slider_zone.set_dpi(m.zone_dpi)
        self.spin_zone.setValue(m.zone_dpi)
        if m.zone_polling in ZONE_RATES:
            self.combo_zone_rate.setCurrentIndex(ZONE_RATES.index(m.zone_polling))

    def visualize_battery(self):
        m = self.mouse
        if not m.has_battery():
            return
        self.lab_battery.setText(f"{max(m.battery, 0)}%")
        self.lab_charging.setVisible(m.charging)
        self.pic_battery.set_icon("icons8-ladende-batterie-48.png" if m.charging
                                  else "icons8-batterie-voll-geladen-48.png")

    def visualize_dpi(self):
        m = self.mouse
        s = m.spec
        for i, b in enumerate(self.dpi_buttons):
            if i < m.dpi_count and i < s.dpi_profiles:
                d = m.dpi[i]
                b.setVisible(True)
                b.plus = False
                b.dot = d.color if s.dpi_colors else [(255, 0, 0), (128, 0, 128), (0, 0, 255), (0, 128, 0)][i]
                b.set_accent("#%02x%02x%02x" % tuple(b.dot))
                b.setChecked(m.dpi_profile - 1 == i)
                b.secondary = False
                b.deletable = m.can_change_dpi_count() and m.dpi_count > 2
                b.set_caption(f"DPI {i + 1}\n{d.dpi}")
            elif m.can_change_dpi_count() and i == m.dpi_count and i < 4:
                b.setVisible(True)
                b.plus, b.dot, b.deletable = True, None, False
                b.setChecked(False)
                b.secondary = True
                b.update()
            else:
                b.setVisible(False)
        self.visualize_current_dpi()

    def visualize_current_dpi(self):
        m = self.mouse
        idx = m.dpi_profile - 1
        if not (0 <= idx < len(m.dpi)):
            return
        d = m.dpi[idx]
        self.block([self.slider_dpi, self.spin_dpi], lambda: (self.slider_dpi.set_dpi(d.dpi),
                                                              self.spin_dpi.setValue(d.dpi)))
        self.btn_dpi_color.set_swatch(d.color)

    def visualize_lighting(self):
        m = self.mouse
        zoned = m.is_zoned()
        for z, b in self.zone_buttons.items():
            b.setChecked(z == self.zone)
            b.secondary = zoned if z == Zone.ALL else not zoned
            b.update()
        ls = m.lighting_for(self.zone)
        self.block([self.slider_bright, self.combo_mode, self.combo_speed, self.combo_dir, self.check_random],
                   lambda: self._light_vals(ls))
        self.check_sync.blockSignals(True)
        self.check_sync.setChecked(provider().aura_sync())
        self.check_sync.blockSignals(False)
        self.apply_sync_state()
        mode = ls.mode
        rand = m.supports_random(mode)
        self.check_random.setVisible(rand)
        self.btn_color.setVisible(m.supports_color(mode) and not (rand and ls.random_color))
        self.row_speed.setVisible(m.supports_speed(mode))
        self.row_dir.setVisible(m.supports_direction(mode))
        self.btn_color.set_swatch(ls.color)

    def _light_vals(self, ls):
        self.slider_bright.setValue(ls.brightness)
        if ls.mode in self.modes:
            self.combo_mode.setCurrentIndex(self.modes.index(ls.mode))
        self.check_random.setChecked(ls.random_color)
        self.combo_speed.setCurrentIndex(2 - ((int(ls.speed) - 5) // 2))
        self.combo_dir.setCurrentIndex(int(ls.direction))

    def apply_sync_state(self):
        on = self.check_sync.isChecked()
        for w in (self.combo_mode, self.btn_color, self.check_random, self.combo_speed, self.combo_dir):
            w.setEnabled(not on)

    def update_motion_sync(self):
        m = self.mouse
        at8k = m.polling == PollingRate.HZ8000
        self.check_motion.blockSignals(True)
        enable(self.check_motion, not at8k, "Not available at 8000 Hz polling")
        self.check_motion.setChecked(False if at8k else m.motion_sync)
        self.check_motion.blockSignals(False)

    def update_zone_state(self):
        on = self.mouse.zone_mode
        for w in (self.slider_zone, self.spin_zone, self.combo_zone_rate):
            w.setEnabled(on)
        for w in (self.slider_dpi, self.spin_dpi, self.panel_dpi_tile, *self.dpi_buttons):
            w.setEnabled(not on)
        if hasattr(self, "combo_polling"):
            self.combo_polling.setEnabled(not on)

    def visualize_bindings(self):
        m = self.mouse
        for slot, c in self.binding_combos.items():
            locked = self.shift_layer and m.bindings[slot] == bd.SPEED_SHIFT
            code = m.shift_binding(slot) if self.shift_layer and not locked else m.bindings[slot]
            c.setEnabled(not locked)
            c.blockSignals(True)
            i = c.findData(code)
            if i >= 0:
                c.setCurrentIndex(i)
            c.blockSignals(False)

    # ================================================================== actions
    def io(self, fn):
        """Run a mouse request; never raise into Qt."""
        if self.loading:
            return
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            log.warning("%s: %s", self.mouse.name, e)
            QMessageBox.warning(self, self.mouse.name, errors.explain(None, e))

    def on_changed(self):
        """Device list or battery changed (service thread, queued to the Qt thread)."""
        if self.mouse not in provider().snapshot() or not self.mouse.ready:
            self.close()
            return
        self.visualize_battery()

    def on_profile(self, i):
        if i == self.mouse.profile:
            return
        self.io(lambda: self.mouse.set_profile(i))
        self.resync()

    def resync(self):
        def go():
            self.mouse.synchronize()
        self.io_force(go)
        if not self.mouse.ready:
            self.close()
            return
        self.visualize()
        self.toggle_bindings(self.mouse.bindings_ready)

    def io_force(self, fn):
        was = self.loading
        self.loading = False
        try:
            self.io(fn)
        finally:
            self.loading = was

    def poll_profile(self):
        """Profile / DPI buttons on the mouse: re-read now and then (upstream listens to the input reports)."""
        if self._reading or not self.isVisible() or not self.mouse.ready:
            return
        self._reading = True
        self.bg.run(lambda: (self.mouse.read_profile(), (self.mouse.profile, self.mouse.dpi_profile))[1])

    def _profile_read(self, res):
        self._reading = False
        if isinstance(res, Exception) or self.loading:
            return
        if self.mouse.spec.has_profiles and self.mouse.profile < self.combo_profile.count():
            self.combo_profile.blockSignals(True)
            self.combo_profile.setCurrentIndex(self.mouse.profile)
            self.combo_profile.blockSignals(False)
        if self.mouse.spec.dpi_profiles > 0:
            self.visualize_dpi()

    # ---- DPI
    def on_dpi_button(self, i):
        m = self.mouse
        b = self.dpi_buttons[i]
        if b.over_delete(b._press) and i < m.dpi_count and m.can_change_dpi_count():
            self.io(lambda: m.delete_dpi_profile(i))
        elif i < m.dpi_count:
            self.io(lambda: m.set_dpi_profile(i + 1))
        elif i == m.dpi_count and m.can_change_dpi_count():
            self.io(m.add_dpi_profile)
        self.visualize_dpi()

    def on_dpi_slider(self, _v):
        self.spin_dpi.blockSignals(True)
        self.spin_dpi.setValue(self.slider_dpi.dpi())
        self.spin_dpi.blockSignals(False)
        if not self.slider_dpi.isSliderDown() and not self.loading:
            QTimer.singleShot(350, self.commit_dpi)

    def on_dpi_spin(self):
        self.slider_dpi.blockSignals(True)
        self.slider_dpi.set_dpi(self.spin_dpi.value())
        self.slider_dpi.blockSignals(False)
        self.commit_dpi(self.spin_dpi.value())

    def commit_dpi(self, value=None):
        m = self.mouse
        idx = m.dpi_profile - 1
        if self.loading or not (0 <= idx < len(m.dpi)):
            return
        dpi = value if isinstance(value, int) else self.slider_dpi.dpi()
        if dpi == m.dpi[idx].dpi:
            return
        d = m.dpi[idx].copy()
        d.dpi = dpi
        self.io(lambda: m.set_dpi(d, m.dpi_profile))
        self.visualize_dpi()

    def on_dpi_color(self):
        m = self.mouse
        idx = m.dpi_profile - 1
        if not (0 <= idx < len(m.dpi)):
            return
        c = pick_color(self, m.dpi[idx].color)
        if c:
            d = m.dpi[idx].copy()
            d.color = c
            self.io(lambda: m.set_dpi(d, m.dpi_profile))
            self.visualize_dpi()

    # ---- performance rows
    def on_polling(self, i):
        rates = self.mouse.supported_polling()
        if 0 <= i < len(rates):
            self.io(lambda: self.mouse.set_polling(rates[i]))
            if self.mouse.spec.motion_sync:
                self.update_motion_sync()

    def on_angle_check(self, on):
        self.io(lambda: (self.mouse.set_angle_snapping(on),
                         self.mouse.set_angle_adjust(self.slider_angle.value()) if self.mouse.spec.angle_tune
                         else None))

    def commit_angle(self):
        self.io(lambda: self.mouse.set_angle_adjust(self.slider_angle.value()))

    def on_zone_check(self, on):
        self.io(lambda: self.mouse.set_zone_mode(on))
        self.update_zone_state()

    def on_zone_rate(self, i):
        if 0 <= i < len(ZONE_RATES):
            self.mouse.zone_polling = ZONE_RATES[i]
            self.io(lambda: self.mouse.update_zone_polling(ZONE_RATES[i]))

    def commit_zone_dpi(self):
        self.mouse.zone_dpi = self.slider_zone.dpi()
        self.io(lambda: self.mouse.update_zone_dpi(self.mouse.zone_dpi))

    def on_zone_spin(self):
        self.slider_zone.set_dpi(self.spin_zone.value())
        self.commit_zone_dpi()

    # ---- lighting
    def switch_zone(self, z):
        self.zone = z
        self.init_modes()
        self.visualize_lighting()

    def set_light(self, ls):
        self.io(lambda: self.mouse.set_lighting(ls, self.zone))
        self.visualize_lighting()

    def current_light(self):
        return self.mouse.lighting_for(self.zone).copy()

    def on_brightness(self):
        ls = self.current_light()
        ls.brightness = self.slider_bright.value()
        self.set_light(ls)

    def on_mode(self, i):
        if not (0 <= i < len(self.modes)):
            return
        ls = self.current_light()
        if ls.mode == self.modes[i]:
            return
        ls.mode = self.modes[i]
        self.set_light(ls)

    def on_color(self):
        ls = self.current_light()
        c = pick_color(self, ls.color)
        if c:
            ls.color = c
            self.set_light(ls)

    def on_random(self, on):
        ls = self.current_light()
        ls.random_color = on
        self.set_light(ls)

    def on_speed(self, i):
        ls = self.current_light()
        ls.speed = Speed(0x9 - i * 2)
        self.set_light(ls)

    def on_direction(self, i):
        ls = self.current_light()
        ls.direction = Direction(i)
        self.set_light(ls)

    def on_sync(self, on):
        self.apply_sync_state()
        if self.loading:
            return
        provider().set_aura_sync(on)
        if on:
            cfg = self.ctl.cfg
            from ..backend import aura_proto as P
            color = P.int_color(cfg["aura_color"]) if "aura_color" in cfg else (255, 255, 255)
            self.io(lambda: self.mouse.sync_from_keyboard_aura(int(cfg.get("aura_mode", 0)), color,
                                                               int(cfg.get("aura_speed", 1))))
            self.visualize_lighting()

    # ---- energy
    def on_power_off(self, i):
        if 0 <= i < len(POWER_VALUES):
            self.io(lambda: self.mouse.set_energy(self.mouse.low_battery_warning, POWER_VALUES[i]))

    # ---- bindings
    def set_layer(self, shift: bool):
        self.shift_layer = shift
        self.btn_normal.setChecked(not shift)
        self.btn_shift.setChecked(shift)
        self.visualize_bindings()

    def on_binding(self, slot, c):
        code = c.currentData()
        if code is None:
            return
        if self.shift_layer:
            if code == bd.SPEED_SHIFT:
                self.visualize_bindings()
            else:
                self.io(lambda: self.mouse.set_shift_binding(slot, code))
            return
        self.io(lambda: self.mouse.set_binding(slot, code))

    def on_reset_bindings(self):
        self.io(self.mouse.reset_bindings)
        self.visualize_bindings()

    # ---- profile files
    def on_export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export Profile", f"{self.mouse.name}.gmp1",
                                              "G-Helper Mouse Profile V1 (*.gmp1)")
        if path:
            try:
                with open(path, "wb") as f:
                    f.write(self.mouse.export_profile())
            except OSError as e:
                QMessageBox.warning(self, self.mouse.name, errors.explain(None, e))

    def on_import(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import Profile", "", "G-Helper Mouse Profile V1 (*.gmp1)")
        if not path:
            return
        try:
            with open(path, "rb") as f:
                data = f.read()
        except OSError as e:
            QMessageBox.warning(self, self.mouse.name, errors.explain(None, e))
            return
        ok = False
        try:
            ok = self.mouse.import_profile(data)
        except Exception as e:  # noqa: BLE001
            log.warning("import: %s", e)
        if not ok:
            QMessageBox.warning(self, self.mouse.name,
                                "Import failed. The file isn't a valid mouse profile, or it's damaged.")
            return
        if not self.mouse.is_zoned():
            self.zone = Zone.ALL
        self.visualize()

    def closeEvent(self, e):
        if getattr(self, "_connected", False):
            self._connected = False
            try:
                bridge().changed.disconnect(self.on_changed)
            except (RuntimeError, TypeError):
                pass
        super().closeEvent(e)


_ = (QColor, QFontMetrics, DpiSetting, FORE_MAIN, draw_icon)

# ---------------------------------------------------------------------------------------------- opening
_open: dict[int, MouseWindow] = {}


def open_mouse(ctl, mouse: AsusMouse) -> MouseWindow:
    """Show (or raise) the settings window of one mouse."""
    w = _open.get(id(mouse))
    if w is not None:
        try:
            w.show()
            w.raise_()
            return w
        except RuntimeError:
            pass
    w = MouseWindow(ctl, mouse)
    _open[id(mouse)] = w
    w.setAttribute(Qt.WA_DeleteOnClose, True)
    w.destroyed.connect(lambda *_: _open.pop(id(mouse), None))
    w.show()
    return w


def close_all():
    for w in list(_open.values()):
        try:
            w.close()
        except RuntimeError:
            pass


def window_for(ctl, index: int = 0) -> MouseWindow:
    """Registry factory (--simulate screenshots, IPC "open:mouse"): the n-th connected mouse."""
    p = provider(ctl)
    p.scan()
    mice = p.snapshot()
    return MouseWindow(ctl, mice[index] if index < len(mice) else None)
