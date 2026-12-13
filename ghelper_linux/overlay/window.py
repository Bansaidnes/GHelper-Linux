"""The Overlay settings window (app/OverlayConfig.cs, OverlayConfig.Designer.cs). Designer values are 192 dpi, px() halves them."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QCheckBox, QColorDialog, QGridLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ..ui import theme
from ..ui.theme import ColorButton, RButton, TrackBar, combo, px
from . import config, controller

BLOCK_LABELS = (("overlay_show_fps", "FPS"), ("overlay_show_temp", "Temperatures"), ("overlay_show_fans", "Fan"),
                ("overlay_show_chart", "Chart"), ("overlay_show_power", "Power"), ("overlay_show_usage", "Load"),
                ("overlay_show_ram", "RAM"), ("overlay_show_battery", "Battery"), ("overlay_names", "Labels"),
                ("overlay_show_clocks", "Clocks"), ("overlay_inline", "Inline"))
ANCHORS = (("Top left", 0), ("Top right", 1), ("Bottom left", 2), ("Bottom right", 3))   # overlay_anchor bits


class OverlayConfig(QWidget):
    def __init__(self, ctl):
        super().__init__()
        self.ctl = ctl
        self.oc = controller(ctl)
        self.cfg = ctl.cfg
        self.mode = config.mode(self.cfg)
        self.updating = False
        self.anchor: QWidget | None = None
        self.setWindowTitle("Overlay")
        self.setWindowFlags(Qt.Window | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)
        self.setFixedWidth(px(900))
        root = QVBoxLayout(self)
        root.setContentsMargins(px(10), px(10), px(10), px(10))
        root.setSpacing(0)

        row = QHBoxLayout()                                              # panelToggles
        row.setContentsMargins(px(10), px(10), px(10), px(10))
        self.check_enable = QCheckBox("Overlay")
        self.check_game = QCheckBox("Overlay only in games")
        row.addWidget(self.check_enable)
        row.addStretch(1)
        row.addWidget(self.check_game)
        root.addLayout(row)

        g = QGridLayout()                                                # tableModes: 4 x 64
        g.setSpacing(0)
        self.mode_buttons = {}
        for i, m in enumerate((config.LIGHT, config.DEFAULT, config.FULL, config.COMPLETE)):
            b = RButton(config.MODE_NAMES[m], radius=2, checkable=True, height=px(64),
                        accent=("eco", "standard", "turbo", "custom")[i])
            b.clicked.connect(lambda _=False, m=m: self.set_mode(m))
            self.mode_buttons[m] = b
            g.addWidget(b, 0, i)
            g.setColumnStretch(i, 1)
        root.addLayout(g)

        g = QGridLayout()                                                # tableBlocks: 3 columns x 48 rows
        g.setContentsMargins(0, px(8), 0, px(8))
        g.setVerticalSpacing(0)
        self.checks = {}
        for i, (key, text) in enumerate(BLOCK_LABELS):
            c = QCheckBox(text)
            if key == "overlay_show_battery":
                c.setTristate(True)
                c.setToolTip("Partially checked: only on battery")
            c.setFixedHeight(px(48))
            c.stateChanged.connect(lambda _s, key=key: self.on_block(key))
            self.checks[key] = c
            g.addWidget(c, i // 3, i % 3)
        for col in range(3):
            g.setColumnStretch(col, 1)
        root.addLayout(g)

        g = QGridLayout()                                                # panelSliders
        g.setContentsMargins(px(10), px(8), px(10), 0)
        g.setHorizontalSpacing(px(30))
        self.lab_size, self.lab_alpha = QLabel("100%"), QLabel("50%")
        for lab in (self.lab_size, self.lab_alpha):
            lab.setObjectName("value")
            lab.setAlignment(Qt.AlignRight)
        self.track_scale = TrackBar(config.MIN_SCALE, config.MAX_SCALE, 5, 25)
        self.track_alpha = TrackBar(0, 255, 8, 16)
        for col, (title, val, tr) in enumerate((("Size", self.lab_size, self.track_scale),
                                                ("Transparency", self.lab_alpha, self.track_alpha))):
            h = QHBoxLayout()
            h.addWidget(QLabel(title))
            h.addStretch(1)
            h.addWidget(val)
            g.addLayout(h, 0, col)
            g.addWidget(tr, 1, col)
            g.setColumnStretch(col, 1)
        root.addLayout(g)
        self.track_scale.valueChanged.connect(self.on_scale)
        self.track_alpha.valueChanged.connect(self.on_alpha)

        g = QGridLayout()                                                # tableColors: 63 high
        g.setContentsMargins(0, px(8), 0, 0)
        self.btn_cpu, self.btn_gpu = ColorButton("CPU Color"), ColorButton("GPU Color")
        self.btn_reset = RButton("Reset", radius=2, height=px(63))
        for b in (self.btn_cpu, self.btn_gpu):
            b.setFixedHeight(px(63))
        for i, b in enumerate((self.btn_cpu, self.btn_gpu, self.btn_reset)):
            g.addWidget(b, 0, i)
            g.setColumnStretch(i, 1)
        root.addLayout(g)
        self.btn_cpu.clicked.connect(lambda: self.pick("overlay_color_cpu", config.DEFAULT_CPU))
        self.btn_gpu.clicked.connect(lambda: self.pick("overlay_color_gpu", config.DEFAULT_GPU))
        self.btn_reset.clicked.connect(self.reset)

        row = QHBoxLayout()                                              # position: Wayland has no drag
        row.setContentsMargins(px(10), px(12), px(10), 0)
        row.addWidget(QLabel("Position"))
        self.combo_pos = combo(px(40))
        for name, _a in ANCHORS:
            self.combo_pos.addItem(name)
        self.combo_pos.activated.connect(self.on_position)
        row.addWidget(self.combo_pos, 1)
        self.btn_fps = RButton("FPS setup", radius=2, height=px(40))
        self.btn_fps.setToolTip("Set games up so MangoHud feeds the FPS counter")
        self.btn_fps.clicked.connect(self.fps_setup)
        row.addWidget(self.btn_fps)
        root.addLayout(row)

        hot = QLabel("•  Toggle: tray menu, or ghelper-linux --overlay toggle\n"
                     "•  The overlay sits in one of the four corners (it cannot be dragged on Wayland)\n"
                     "•  FPS comes from MangoHud: see FPS setup for the games you want it in")
        hot.setObjectName("dark")
        hot.setWordWrap(True)
        hot.setContentsMargins(px(10), px(14), 0, px(10))
        root.addWidget(hot)

        self.check_enable.toggled.connect(lambda on: on != self.oc.enabled and self.oc.toggle())
        self.check_game.toggled.connect(lambda on: on != self.oc.game_only and self.oc.toggle_game_only())
        self.visualise()

    # ------------------------------------------------------------------ state
    def visualise(self):
        self.updating = True
        self.check_enable.setChecked(self.oc.enabled)
        self.check_game.setChecked(self.oc.game_only)
        for m, b in self.mode_buttons.items():
            b.setChecked(m == self.mode)
        for key, c in self.checks.items():
            if key == "overlay_show_battery":
                s = config.battery_state(self.cfg, self.mode)
                c.setCheckState(Qt.PartiallyChecked if s < 0 else Qt.Checked if s else Qt.Unchecked)
            else:
                c.setChecked(config.block_shown(self.cfg, key, self.mode))
        self.track_scale.setValue(config.scale_percent(self.cfg))
        self.track_alpha.setValue(config.alpha(self.cfg))
        self.lab_size.setText(f"{self.track_scale.value()}%")
        self.lab_alpha.setText(self.alpha_text())
        self.btn_cpu.set_swatch(config.color(self.cfg, "overlay_color_cpu", config.DEFAULT_CPU))
        self.btn_gpu.set_swatch(config.color(self.cfg, "overlay_color_gpu", config.DEFAULT_GPU))
        self.combo_pos.setCurrentIndex(max(0, int(self.cfg.get("overlay_anchor", 0))) & 3)
        self.updating = False

    def alpha_text(self) -> str:
        return f"{round(self.track_alpha.value() * 100 / 255)}%"

    def changed(self):
        self.ctl.save()
        self.oc.refresh()

    def set_mode(self, m: int):
        self.mode = m
        self.cfg["overlay_mode"] = m
        self.visualise()
        self.changed()

    def on_block(self, key: str):
        if self.updating:
            return
        c = self.checks[key]
        if key == "overlay_show_battery":
            v = -1 if c.checkState() == Qt.PartiallyChecked else int(c.checkState() == Qt.Checked)
        else:
            v = int(c.isChecked())
        self.cfg[config.mode_key(key, self.mode)] = v
        self.changed()

    def on_scale(self, v: int):
        self.lab_size.setText(f"{v}%")
        if not self.updating:
            self.cfg["overlay_scale_percent"] = v
            self.changed()

    def on_alpha(self, v: int):
        self.lab_alpha.setText(self.alpha_text())
        if not self.updating:
            self.cfg["overlay_alpha"] = v
            self.changed()

    def pick(self, key: str, default: str):
        c = QColorDialog.getColor(QColor(*config.color(self.cfg, key, default)), self, "Color")
        if c.isValid():
            self.cfg[key] = f"{c.red():02X}{c.green():02X}{c.blue():02X}"
            self.visualise()
            self.changed()

    def on_position(self, i: int):
        self.cfg["overlay_anchor"] = ANCHORS[i][1]
        self.cfg["overlay_offset_x"] = self.cfg["overlay_offset_y"] = 10
        self.changed()

    def fps_setup(self):
        from .fps_setup import show
        show(self)

    def reset(self):
        config.reset(self.cfg)
        self.visualise()
        self.changed()

    def position(self):
        a = self.anchor
        if a is not None and a.isVisible():
            g = a.frameGeometry()
            self.move(g.left() - self.frameGeometry().width() - 5, g.top())


def register():
    from ..ui.windows import register as reg
    reg("overlay", lambda ctl: OverlayConfig(ctl))


__all__ = ["OverlayConfig", "register", "theme"]
