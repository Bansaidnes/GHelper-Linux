"""Matrix window (app/Matrix.cs + Matrix.Designer.cs): mode tabs, live panel preview you can drag, and the
Picture / Clock / Audio / Text settings. Designer values are 192 DPI, px() halves them."""
from __future__ import annotations

import logging

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QCheckBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QSpinBox, QVBoxLayout,
                               QWidget)

from ..backend import anime as am
from ..services.matrix import control
from .theme import RButton, TrackBar, combo, px

log = logging.getLogger("ghelper")

EXTRA_QSS = """
QLineEdit { background: #2e2e2e; border: 1px solid #373737; border-radius: 3px; padding: 0 3px; }
QSpinBox { background: #2e2e2e; border: 1px solid #373737; }
"""


class Preview(QWidget):
    """picturePreview: the LED grid, scaled to fit (PictureBoxSizeMode.Zoom)."""

    def __init__(self, mc):
        super().__init__()
        self.mc = mc
        self.press = self.move = self.release = None
        self.setMouseTracking(False)

    def _geom(self):
        m = self.mc.matrix
        cell, row = 12, 4
        bw, bh = m.max_columns * cell + cell, m.max_rows * row + row
        s = min(self.width() / bw, self.height() / bh)
        return m, cell, row, bw * s, bh * s, s

    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0))
        if self.mc.matrix is None:
            return
        p.setRenderHint(QPainter.Antialiasing)
        m, cell, row, w, h, s = self._geom()
        ox, oy = (self.width() - w) / 2, (self.height() - h) / 2
        led = m.led_snapshot()
        dim = QColor(35, 35, 35)
        for y in range(m.max_rows):
            for x in range(m.row_first[y], min(m.row_width[y], m.max_columns)):
                v = led[x][y]
                p.setBrush(QColor(v, v, v) if v > 0 else dim)
                p.setPen(Qt.NoPen)
                p.drawEllipse(QRectF(ox + (x * cell + (y % 2) * cell / 2) * s, oy + y * row * s,
                                     (cell / 2 + 1) * s, (row - 1) * s))

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.press:
            self.press(e.position().x(), e.position().y())

    def mouseMoveEvent(self, e):
        if self.move:
            self.move(e.position().x(), e.position().y())

    def mouseReleaseEvent(self, e):
        if self.release:
            self.release()


def _row(height, *items):
    """A designer panel `height` tall with children at fixed x (designer px): (widget, x, width|None)."""
    w = QWidget()
    w.setFixedHeight(px(height))
    for widget, x, width, y in items:
        widget.setParent(w)
        widget.move(px(x), px(y))
        if width:
            widget.setFixedWidth(px(width))
        widget.show()
    return w


class MatrixWindow(QWidget):
    def __init__(self, ctl):
        super().__init__()
        self.ctl = ctl
        self.cfg = ctl.cfg
        self.mc = control(ctl)
        self.anchor: QWidget | None = None
        self.setWindowTitle("Anime Matrix")
        self.setWindowFlags(Qt.Window | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)
        self.setFixedWidth(px(874))
        self.setStyleSheet(EXTRA_QSS)
        self.dragging = False
        self.drag_line = 0
        self.base = (0, 0)
        self.drag_d = (0, 0)
        self.origin = (0.0, 0.0)
        self.drag_frame = 0
        self.drag_timer = QTimer(self)
        self.drag_timer.setInterval(100)
        self.drag_timer.timeout.connect(self.drag_tick)
        self.text_timer = self._debounce(self.apply_text)
        self.clock_timer = self._debounce(self.apply_clock)

        root = QVBoxLayout(self)
        root.setContentsMargins(px(20), px(20), px(20), 0)
        root.setSpacing(0)

        # ---- tabs (panelTabs: 4 buttons 62 high, Margin 4,2,4,14)
        tabs = QHBoxLayout()
        tabs.setContentsMargins(0, px(2), 0, px(14))
        tabs.setSpacing(px(8))
        self.tab_buttons = {}
        for mode, text in ((am.PICTURE, "Picture"), (am.CLOCK, "Clock"), (am.AUDIO, "Audio"), (am.TEXT, "Text")):
            b = RButton(text, None, checkable=True, radius=5, height=px(62))
            b.clicked.connect(lambda _c=False, m=mode: self.tab_clicked(m))
            self.tab_buttons[mode] = b
            tabs.addWidget(b)
        root.addLayout(tabs)

        # ---- preview (panelPicture: height = width * rows / columns / 3)
        self.preview = Preview(self.mc)
        if self.mc.matrix is not None:
            m = self.mc.matrix
            self.preview.setFixedHeight(int(px(834) * (m.max_rows + 1) / (m.max_columns + 1) / 3))
        else:
            self.preview.setFixedHeight(px(419))
        self.preview.press, self.preview.move, self.preview.release = self.press, self.move, self.release
        root.addWidget(self.preview)

        # ---- picture settings
        self.panel_picture = QWidget()
        pl = QVBoxLayout(self.panel_picture)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(0)
        self.track_zoom, self.label_zoom = self._slider_block(pl, "Zoom", 10, 200, 100, full=True)
        self.combo_scaling = combo(px(40))
        self.combo_scaling.addItems(am.SCALING)
        pl.addWidget(self._combo_row("Scaling Quality", self.combo_scaling))
        self.combo_rotation = combo(px(40))
        self.combo_rotation.addItems(["Straight", "Diagonal"])
        pl.addWidget(self._combo_row("Image Rotation", self.combo_rotation))
        two = QHBoxLayout()
        two.setContentsMargins(0, 0, 0, 0)
        two.setSpacing(0)
        cw, self.track_contrast, self.label_contrast = self._slider_block(None, "Contrast", 10, 200, 100)
        gw, self.track_gamma, self.label_gamma = self._slider_block(None, "Brightness", -100, 100, 0)
        two.addWidget(cw)
        two.addWidget(gw)
        pl.addLayout(two)
        root.addWidget(self.panel_picture)

        # ---- text settings
        self.panel_text = QWidget()
        tl = QVBoxLayout(self.panel_text)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(0)
        self.text1, self.font1, self.size1 = self._text_row(tl)
        self.text2, self.font2, self.size2 = self._text_row(tl)
        self.check_running = QCheckBox("Running Text")
        tl.addWidget(_row(60, (self.check_running, 16, 180, 10)))
        root.addWidget(self.panel_text)

        # ---- clock settings
        self.panel_clock = QWidget()
        cl = QVBoxLayout(self.panel_clock)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        self.text_time, self.text_date = QLineEdit(), QLineEdit()
        for t, label in ((self.text_time, "Time Format"), (self.text_date, "Date Format")):
            t.setMaxLength(30)
            t.setFixedHeight(px(39))
            cl.addWidget(_row(78, (QLabel(label), 16, 190, 20), (t, 279, 322, 17)))
        self.check_battery, self.check_flip = QCheckBox("Battery Level"), QCheckBox("Rotate 180°")
        cl.addWidget(_row(60, (self.check_battery, 16, 180, 10), (self.check_flip, 279, 180, 10)))
        root.addWidget(self.panel_clock)

        # ---- audio settings
        self.panel_audio = QWidget()
        al = QVBoxLayout(self.panel_audio)
        al.setContentsMargins(0, 0, 0, 0)
        self.combo_audio = combo(px(40))
        self.combo_audio.addItems(["Bars", "Spectrogram"])
        al.addWidget(self._combo_row("Visualizer Mode", self.combo_audio))
        root.addWidget(self.panel_audio)

        # ---- buttons (panelButtons, 94 high)
        self.panel_buttons = QWidget()
        self.panel_buttons.setFixedHeight(px(94))
        bl = QHBoxLayout(self.panel_buttons)
        bl.setContentsMargins(px(16), px(19), px(16), px(19))
        bl.setSpacing(px(16))
        self.button_picture = RButton("Picture / Gif", "icons8-software-32-white.png", secondary=True, radius=5,
                                      layout="before", height=px(56))
        self.button_reset = RButton("Reset", "icons8-refresh-32.png", secondary=True, radius=5, layout="before",
                                    height=px(56))
        for b in (self.button_picture, self.button_reset):
            b.setFixedWidth(px(258))
            bl.addWidget(b)
        bl.addStretch(1)
        root.addWidget(self.panel_buttons)

        # ---- power (panelPower, 58 high)
        self.check_auto = QCheckBox("Disable on battery")
        self.check_lid = QCheckBox("Disable on lid close")
        root.addWidget(_row(58, (self.check_auto, 16, 300, 5), (self.check_lid, 332, 300, 5)))
        root.addSpacing(px(20))

        self.load_values()
        self.connect_signals()
        self.visualise_mode()

    # ------------------------------------------------------------ construction helpers
    @staticmethod
    def _debounce(apply):
        t = QTimer()
        t.setInterval(500)
        t.setSingleShot(True)
        t.timeout.connect(apply)
        return t

    def _slider_block(self, layout, title, lo, hi, value, full=False):
        """panelZoom / panelContrast / panelGamma: title label, value label at the right, track bar below."""
        w = QWidget()
        w.setFixedHeight(px(145))
        if not full:
            w.setFixedWidth(px(417))
        track = TrackBar(lo, hi, 10, 20)
        track.setValue(value)
        label = QLabel(title)
        label.setAlignment(Qt.AlignRight | Qt.AlignTop)
        width = 834 if full else 417
        tl = QLabel(title, w)
        tl.move(px(16), px(17))
        label.setParent(w)
        label.setFixedWidth(px(100))
        label.move(px(width - 16) - px(100), px(17))
        track.setParent(w)
        track.setFixedWidth(px(width - 16 - 16 + 1))
        track.move(px(16), px(52))
        track.setPageStep(50)
        if layout is not None:
            layout.addWidget(w)
            return track, label
        return w, track, label

    def _combo_row(self, text, c):
        return _row(78, (QLabel(text), 16, 190, 20), (c, 279, 322, 17))

    def _text_row(self, layout):
        t = QLineEdit()
        t.setMaxLength(100)
        t.setFixedHeight(px(39))
        f = combo(px(40))
        f.addItem("Default")
        f.addItems([n for n in am.TEXT_FONTS if n])
        s = QSpinBox()
        s.setRange(8, 30)
        s.setValue(15)
        s.setFixedHeight(px(39))
        layout.addWidget(_row(78, (t, 16, 398, 17), (f, 430, 242, 17), (s, 688, 110, 17)))
        return t, f, s

    # ------------------------------------------------------------ state
    def load_values(self):
        c = self.cfg
        self.track_zoom.setValue(min(self.track_zoom.maximum(), int(c.get("matrix_zoom", 100))))
        self.track_contrast.setValue(min(self.track_contrast.maximum(), int(c.get("matrix_contrast", 100))))
        self.track_gamma.setValue(min(self.track_gamma.maximum(), int(c.get("matrix_gamma", 0))))
        self.visualise_values()
        self.combo_scaling.setCurrentIndex(min(int(c.get("matrix_quality", 0)), len(am.SCALING) - 1))
        self.combo_rotation.setCurrentIndex(min(int(c.get("matrix_rotation", 0)), 1))
        self.combo_audio.setCurrentIndex(min(int(c.get("matrix_audio_mode", 0)), 1))
        self.text1.setText(str(c.get("matrix_text", "Hello!")))
        self.text2.setText(str(c.get("matrix_text2", "")))
        for combo_, key in ((self.font1, "matrix_text_font"), (self.font2, "matrix_text2_font")):
            combo_.setCurrentIndex(max(0, min(int(c.get(key, 0)), combo_.count() - 1)))
        self.size1.setValue(max(8, min(30, int(c.get("matrix_text_size", 15)))))
        self.size2.setValue(max(8, min(30, int(c.get("matrix_text2_size", 15)))))
        self.check_running.setChecked(bool(c.get("matrix_text_running")))
        self.text_time.setText(str(c.get("matrix_time", "HH:mm")))
        self.text_date.setText(str(c.get("matrix_date", "yy.MM.dd")))
        self.check_battery.setChecked(bool(c.get("matrix_clock_battery")))
        self.text_date.setEnabled(not self.check_battery.isChecked())
        self.check_flip.setChecked(bool(c.get("matrix_flip")))
        self.check_auto.setChecked(bool(c.get("matrix_auto")))
        self.check_lid.setChecked(bool(c.get("matrix_lid")))

    def connect_signals(self):
        self.tracks = (self.track_zoom, self.track_contrast, self.track_gamma)
        for t in self.tracks:
            t.valueChanged.connect(lambda _v: self.visualise_values())
            t.sliderReleased.connect(self.slider_released)
        self.combo_scaling.activated.connect(lambda i: self.set_and_apply("matrix_quality", i))
        self.combo_rotation.activated.connect(lambda i: self.set_and_apply("matrix_rotation", i))
        self.combo_audio.activated.connect(self.audio_mode)
        for t in (self.text1, self.text2):
            t.textChanged.connect(lambda _t: self.text_timer.start())
        for c in (self.font1, self.font2):
            c.activated.connect(lambda _i: self.apply_text())
        for s in (self.size1, self.size2):
            s.valueChanged.connect(lambda _v: self.apply_text())
        self.check_running.toggled.connect(lambda _v: self.apply_text())
        for t in (self.text_time, self.text_date):
            t.textChanged.connect(lambda _t: self.clock_timer.start())
        self.check_battery.toggled.connect(self.clock_battery)
        self.check_flip.toggled.connect(self.flip)
        self.check_auto.toggled.connect(self.auto_off)
        self.check_lid.toggled.connect(self.lid_off)
        self.button_picture.clicked.connect(self.pick_picture)
        self.button_reset.clicked.connect(self.reset)
        self.mc.mode_changed.connect(lambda _m: self.visualise_mode())

    def save(self, **kv):
        self.cfg.update(kv)
        self.ctl.save()

    def visualise_values(self):
        self.label_zoom.setText(f"{self.track_zoom.value()}%")
        self.label_contrast.setText(f"{self.track_contrast.value()}%")
        self.label_gamma.setText(f"{self.track_gamma.value()}%")

    def visualise_mode(self):
        running = self.mc.running
        text, clock, aud = running == am.TEXT, running == am.CLOCK, running == am.AUDIO
        pic = not (text or clock or aud)
        for mode, b in self.tab_buttons.items():
            b.setChecked(running == mode)
        self.panel_picture.setVisible(pic)
        self.panel_text.setVisible(text)
        self.panel_clock.setVisible(clock)
        self.panel_audio.setVisible(aud)
        self.panel_buttons.setVisible(not aud)
        self.button_picture.setVisible(pic)
        self.layout().activate()
        self.adjustSize()
        self.position()
        self.preview.update()

    def position(self):
        a = self.anchor
        if a is not None and a.isVisible():
            g = a.frameGeometry()
            self.move(g.left() - self.frameGeometry().width() - 5, g.top())

    def visualise_picture(self):
        if self.isVisible():
            self.preview.update()

    # ------------------------------------------------------------ actions
    def set_running(self, mode: int):
        self.mc.set_running(mode)
        self.visualise_mode()

    def tab_clicked(self, mode: int):
        if mode == am.PICTURE and not self.cfg.get("matrix_picture"):
            self.pick_picture()
            return
        self.set_running(mode)

    def pick_picture(self):
        path, _ = QFileDialog.getOpenFileName(self, "Picture / Gif", "",
                                              "Image Files (*.bmp *.jpg *.jpeg *.png *.gif)")
        if path:
            self.mc.pick_picture(path)
        self.visualise_mode()

    def apply_picture(self):
        path = self.cfg.get("matrix_picture")
        if not path:
            return
        if self.mc.running != am.PICTURE:
            self.set_running(am.PICTURE)
        else:
            self.mc.set_matrix_picture(str(path))

    def slider_released(self):
        self.save(matrix_zoom=self.track_zoom.value(), matrix_contrast=self.track_contrast.value(),
                  matrix_gamma=self.track_gamma.value())
        self.apply_picture()

    def set_and_apply(self, key, value):
        self.save(**{key: int(value)})
        self.apply_picture()

    def audio_mode(self, i):
        self.save(matrix_audio_mode=i)
        self.set_running(am.AUDIO)

    def apply_text(self):
        self.text_timer.stop()
        self.save(matrix_text=self.text1.text(), matrix_text2=self.text2.text(),
                  matrix_text_font=self.font1.currentIndex(), matrix_text2_font=self.font2.currentIndex(),
                  matrix_text_size=self.size1.value(), matrix_text2_size=self.size2.value(),
                  matrix_text_running=1 if self.check_running.isChecked() else 0)
        if self.mc.running != am.TEXT:
            self.set_running(am.TEXT)
        else:
            self.mc.set_matrix_text()

    def apply_clock(self):
        self.clock_timer.stop()
        for t, key in ((self.text_time, "matrix_time"), (self.text_date, "matrix_date")):
            if am.valid_format(t.text()):
                self.save(**{key: t.text()})
        self.present_clock()

    def present_clock(self):
        if self.mc.matrix is not None and self.mc.running == am.CLOCK:
            self.mc.matrix.present_clock()
            self.mc.present()

    def clock_battery(self, on):
        self.save(matrix_clock_battery=1 if on else 0)
        self.text_date.setEnabled(not on)
        self.present_clock()

    def flip(self, on):
        self.save(matrix_flip=1 if on else 0)
        self.present_clock()

    def auto_off(self, on):
        self.save(matrix_auto=1 if on else 0)
        self.mc.set_battery_auto()

    def lid_off(self, on):
        self.save(matrix_lid=1 if on else 0)
        self.mc.set_lid_mode(True)

    def reset(self):
        running = self.mc.running
        if running == am.TEXT:
            self.save(matrix_text_x=0, matrix_text_y=0, matrix_text2_x=0, matrix_text2_y=0)
            self.size1.blockSignals(True)
            self.size2.blockSignals(True)
            self.size1.setValue(15)
            self.size2.setValue(15)
            self.size1.blockSignals(False)
            self.size2.blockSignals(False)
            self.apply_text()
            return
        if running == am.CLOCK:
            self.save(matrix_clock_x=0, matrix_clock_y=0, matrix_time="HH:mm", matrix_date="yy.MM.dd",
                      matrix_clock_battery=0)
            self.text_time.setText("HH:mm")
            self.text_date.setText("yy.MM.dd")
            self.check_battery.setChecked(False)
            self.present_clock()
            return
        self.save(matrix_gamma=0, matrix_contrast=100, matrix_zoom=100, matrix_x=0, matrix_y=0)
        self.track_zoom.setValue(100)
        self.track_contrast.setValue(100)
        self.track_gamma.setValue(0)
        self.apply_picture()

    # ------------------------------------------------------------ dragging on the preview
    def cell_size(self):
        m = self.mc.matrix
        _m, cell, row, w, h, s = self.preview._geom()
        return w / (m.max_columns + 1), h / (m.max_rows + 1)

    def press(self, x, y):
        m = self.mc.matrix
        running = self.mc.running
        if m is None or running not in (am.PICTURE, am.CLOCK, am.TEXT):
            return
        cw, ch = self.cell_size()
        c = self.cfg
        if running == am.TEXT:
            self.mc.stop_timer()
            self.drag_line = m.hit_test_text(int(x / cw), int(y / ch))
            pre = m.text_prefix(self.drag_line)
            self.base = (int(c.get(pre + "_x", 0)), int(c.get(pre + "_y", 0)) // 2 * 2)
            m.present_text(self.drag_line, *self.base)
        elif running == am.CLOCK:
            self.mc.stop_timer()
            self.base = (int(c.get("matrix_clock_x", 0)), int(c.get("matrix_clock_y", 0)) // 2 * 2)
        else:
            path = c.get("matrix_picture")
            if not path or not self.mc.load_picture(str(path)):
                return
            self.mc.stop_timer()
            m.clear_frames()
            self.base = (int(c.get("matrix_x", 0)), int(c.get("matrix_y", 0)))
            if len(self.mc.picture) > 1 and len(self.mc.picture) < 60:     # freeze long gifs while dragging
                self.drag_timer.setInterval(self.mc.picture_delay)
                self.drag_timer.start()
        self.dragging = True
        self.origin = (x, y)
        self.drag_d = (0, 0)
        self.drag_frame = 0
        self.preview.update()

    def move(self, x, y):
        if not self.dragging:
            return
        running = self.mc.running
        cw, ch = self.cell_size()
        cols, rows = (x - self.origin[0]) / cw, (y - self.origin[1]) / ch
        if running in (am.TEXT, am.CLOCK):          # odd row shifts look jagged on the staggered panel
            dx, dy = round(cols), 2 * round(rows / 2)
        elif int(self.cfg.get("matrix_rotation", 0)) == am.PLANAR:
            dx, dy = round(-cols * 3), round(-rows)
        else:
            dx = round(-cols - rows / 2)
            dy = -dx - round(rows)
        if (dx, dy) == self.drag_d:
            return
        self.drag_d = (dx, dy)
        m = self.mc.matrix
        bx, by = self.base[0] + dx, self.base[1] + dy
        if running == am.TEXT:
            m.present_text(self.drag_line, bx, by)
        elif running == am.CLOCK:
            m.present_clock(bx, by)
        else:
            self.generate_picture(bx, by)
        self.preview.update()

    def generate_picture(self, x, y):
        pic = self.mc.picture
        if pic:
            self.mc.matrix.generate_picture_frame(pic[self.drag_frame % len(pic)], x, y)
            self.preview.update()

    def drag_tick(self):
        if not self.dragging:
            return
        self.drag_frame += 1
        self.generate_picture(self.base[0] + self.drag_d[0], self.base[1] + self.drag_d[1])

    def release(self):
        if not self.dragging:
            return
        self.dragging = False
        self.drag_timer.stop()
        running = self.mc.running
        bx, by = self.base[0] + self.drag_d[0], self.base[1] + self.drag_d[1]
        self.drag_d = (0, 0)
        if running == am.TEXT:
            pre = self.mc.matrix.text_prefix(self.drag_line)
            self.save(**{pre + "_x": bx, pre + "_y": by})
            self.mc.set_matrix_text()
        elif running == am.CLOCK:
            self.save(matrix_clock_x=bx, matrix_clock_y=by)
            self.mc.set_matrix_clock()
        else:
            self.save(matrix_x=bx, matrix_y=by)
            if len(self.mc.picture) > 1:
                self.apply_picture()
            else:
                self.mc.present()

    # ------------------------------------------------------------ lifecycle
    def showEvent(self, e):
        super().showEvent(e)
        self.mc.on_present = self.visualise_picture
        self.visualise_mode()
        if self.mc.matrix is not None:
            if self.mc.is_gated:
                self.mc.set_device()                # gated: render for preview
            elif self.mc.running == am.PICTURE and self.cfg.get("matrix_picture"):
                self.mc.load_picture(str(self.cfg["matrix_picture"]))

    def closeEvent(self, e):
        if self.text_timer.isActive():              # typed just before closing: keep it
            self.apply_text()
        if self.clock_timer.isActive():
            self.apply_clock()
        self.mc.on_present = None
        for t in (self.text_timer, self.clock_timer, self.drag_timer):
            t.stop()
        if self.mc.is_gated:
            self.mc.set_device()                    # re-apply gating
        super().closeEvent(e)


# ---------------------------------------------------------------- opened from the main-window panel
def open_window(section, toggle=False):
    """Create (once) and show the Matrix window to the left of the settings window, as FormPosition does."""
    win = getattr(section, "matrix_window", None)
    if win is None:
        from .windows import create
        win = section.matrix_window = create("matrix", section.ctl)
        win.anchor = section.win
    if win.isVisible():
        if toggle:
            win.close()
        return win
    win.position()
    win.show()
    return win


def toggle_window(section):
    return open_window(section, toggle=True)
