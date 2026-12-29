"""Speakers > Equalizer window (a Linux-only extra, styled like the Slash / Extra windows).

Base tuning (Flat / Tuned / Bass), a 9-band equaliser on top of it, the loudness leveller, the amps' firmware state
and the way back to the Linux default. Slider and leveller changes apply live (pw-cli set-param on the running
filter, no audio restart); the base tuning restarts only the filter."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QCheckBox, QGridLayout, QHBoxLayout, QLabel, QMessageBox, QSlider, QVBoxLayout,
                               QWidget)

from ..backend import speakers as sp
from .sections.speakers import ACCENTS, _Worker
from .theme import BUTTON_MAIN, CHART_GRID, COLOR_STANDARD, COLOR_TURBO, HeaderBar, RButton, px, tip
from .. import errors


class VSlider(QSlider):
    """G-Helper's Slider look, vertical, filled from the 0 dB centre line."""

    def __init__(self, lo, hi):
        super().__init__(Qt.Vertical)
        self.setRange(lo, hi)
        self.setFixedWidth(px(44))
        self.setMinimumHeight(px(260))
        self.baseline = 0.0               # the tuning's gain at this band: a tick, and where double-click goes
        self.setAttribute(Qt.WA_Hover)
        self.setMouseTracking(True)

    def _geom(self):
        w = self.width()
        rad = 0.2 * w
        bar_w = 0.07 * w
        return rad, QRectF((w - bar_w) / 2, rad, bar_w, self.height() - 2 * rad)

    def _y(self, v):
        _rad, bar = self._geom()
        span = max(1, self.maximum() - self.minimum())
        return bar.bottom() - bar.height() * (v - self.minimum()) / span

    def _value_at(self, y):
        _rad, bar = self._geom()
        t = min(1.0, max(0.0, (bar.bottom() - y) / bar.height()))
        return int(round(self.minimum() + t * (self.maximum() - self.minimum())))

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rad, bar = self._geom()
        p.fillRect(bar, QColor(CHART_GRID))
        y, y0 = self._y(self.value()), self._y(0)
        acc = QColor(COLOR_STANDARD if self.isEnabled() else "#5a5a5a")
        p.fillRect(QRectF(bar.left(), min(y, y0), bar.width(), abs(y0 - y)), acc)
        p.fillRect(QRectF(bar.left() - 4, y0 - 0.5, bar.width() + 8, 1), QColor("#8c8c8c"))
        if self.baseline:
            yb = self._y(self.baseline)
            p.fillRect(QRectF(bar.left() - 7, yb - 1, bar.width() + 14, 2), QColor(COLOR_TURBO))
        cx = self.width() / 2
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(BUTTON_MAIN))
        p.drawEllipse(QPointF(cx, y), rad, rad)
        inner = 10 / 22 if self.isSliderDown() else (16 / 22 if self.underMouse() else 12 / 22)
        p.setBrush(acc)
        p.drawEllipse(QPointF(cx, y), rad * inner, rad * inner)

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        self.setSliderDown(True)
        self.setValue(self._value_at(e.position().y()))
        self.update()

    def mouseMoveEvent(self, e):
        if self.isSliderDown():
            self.setValue(self._value_at(e.position().y()))
        self.update()

    def mouseReleaseEvent(self, e):
        if self.isSliderDown():
            self.setValue(self._value_at(e.position().y()))
            self.setSliderDown(False)
        self.update()

    def mouseDoubleClickEvent(self, _e):
        self.setValue(int(round(self.baseline)))


def _hz(f: int) -> str:
    return f"{f // 1000}k" if f >= 1000 else str(f)


class SpeakersWindow(QWidget):
    def __init__(self, ctl, spk: sp.Speakers | None = None):
        super().__init__()
        self.ctl = ctl
        self.spk = spk or sp.bind(ctl)
        self.setWindowTitle("Speakers")
        self.setWindowFlags(Qt.Window | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)
        self.setFixedWidth(px(800))
        root = QVBoxLayout(self)
        root.setContentsMargins(px(15), px(15), px(15), px(15))
        root.setSpacing(0)

        # base tuning
        root.addWidget(HeaderBar("speaker-32.png", "Tuning"))
        row = QHBoxLayout()
        row.setContentsMargins(px(21), px(10), px(11), px(10))
        row.setSpacing(px(8))
        self.base = {}
        for m in sp.MODES:
            b = RButton(sp.MODE_NAMES[m], accent=ACCENTS[m], checkable=True, height=px(60))
            b.clicked.connect(lambda _=False, m=m: self.set_base(m))
            row.addWidget(b)
            self.base[m] = b
        root.addLayout(row)

        # equaliser
        self.btn_reset = RButton("Reset", accent="gray", height=px(40))
        self.btn_reset.setFixedWidth(px(140))
        self.btn_reset.clicked.connect(self.reset_eq)
        root.addWidget(HeaderBar(None, "Equalizer", self.btn_reset))
        grid = QGridLayout()
        grid.setContentsMargins(px(21), px(10), px(11), px(4))
        grid.setHorizontalSpacing(px(4))
        self.sliders, self.values = [], []
        for i, f in enumerate(sp.EQ_BANDS):
            v = QLabel("0")
            v.setAlignment(Qt.AlignCenter)
            v.setObjectName("sensor")
            s = VSlider(-sp.EQ_RANGE, sp.EQ_RANGE)
            s.setToolTip(f"{_hz(f)}Hz. Red tick: the tuning. Double-click goes back to it.")
            s.valueChanged.connect(lambda val, i=i: self._moved(i, val))
            lab = QLabel(_hz(f))
            lab.setAlignment(Qt.AlignCenter)
            grid.addWidget(v, 0, i, Qt.AlignHCenter)
            grid.addWidget(s, 1, i, Qt.AlignHCenter)
            grid.addWidget(lab, 2, i, Qt.AlignHCenter)
            self.sliders.append(s)
            self.values.append(v)
        root.addLayout(grid)
        hint = tip("Red marks: the tuning. Drag to change a band; double-click goes back to the tuning.")
        hint.setContentsMargins(px(21), 0, px(11), 0)
        root.addWidget(hint)

        # loudness
        root.addSpacing(px(10))
        root.addWidget(HeaderBar(None, "Loudness"))
        lay = QVBoxLayout()
        lay.setContentsMargins(px(21), px(5), px(11), px(5))
        self.check_loud = QCheckBox("Loudness leveler (louder, steadier volume, like Windows)")
        self.check_loud.setFixedHeight(px(42))
        self.check_loud.toggled.connect(self._loud)
        lay.addWidget(self.check_loud)
        root.addLayout(lay)

        # headset mic on the 3.5 mm jack: only on the laptops it is known to work on
        self.mic_box = QWidget()
        lay = QVBoxLayout(self.mic_box)
        lay.setContentsMargins(0, px(10), 0, 0)
        lay.setSpacing(0)
        lay.addWidget(HeaderBar(None, "Microphone"))
        self.check_mic = QCheckBox("Use the microphone of a headset on the 3.5 mm jack")
        self.check_mic.setFixedHeight(px(42))
        self.check_mic.toggled.connect(self._jack_mic)
        row = QHBoxLayout()
        row.setContentsMargins(px(21), px(5), px(11), 0)
        row.addWidget(self.check_mic)
        lay.addLayout(row)
        hint = tip("Plugging in a headset switches to its microphone, unplugging switches back. With headphones that "
                   "have no microphone, pick the internal one in your sound settings.")
        hint.setWordWrap(True)
        hint.setContentsMargins(px(21), 0, px(11), px(5))
        lay.addWidget(hint)
        root.addWidget(self.mic_box)

        # status
        root.addSpacing(px(10))
        self.btn_remove = RButton("Remove speaker fix", accent="gray", height=px(40))
        self.btn_remove.setFixedWidth(px(300))
        self.btn_remove.clicked.connect(self.remove)
        root.addWidget(HeaderBar(None, "Status", self.btn_remove))
        self.status = tip()
        self.status.setWordWrap(True)
        self.status.setContentsMargins(px(21), px(8), px(11), px(8))
        root.addWidget(self.status)
        root.addStretch(1)

        self.timer = QTimer(self)                 # coalesce slider drags into one live update
        self.timer.setSingleShot(True)
        self.timer.setInterval(120)
        self.timer.timeout.connect(self._push)
        self.worker = _Worker()
        self.worker.done.connect(self._done)
        self.refresh()
        self.worker.start(self.spk.firmware, "fw")    # kernel log read, off the GUI thread

    def showEvent(self, e):
        self.refresh()                      # the tuning may have changed in the main window since
        super().showEvent(e)

    # ---------------------------------------------------------------- state
    def _settings(self) -> dict:
        return sp.settings(self.ctl.cfg)

    def refresh(self):
        s = self._settings()
        try:
            st = self.spk.status(firmware=False)
        except Exception:  # noqa: BLE001
            st = None
        applied = bool(st and (st.applied or st.pending))
        for m, b in self.base.items():
            b.setChecked(applied and s["mode"] == m)
            b.setEnabled(bool(st and st.supported))
        self._show(s["mode"] if applied else "default", s["eq"])
        self.check_loud.blockSignals(True)
        self.check_loud.setChecked(bool(s["loudness"]) and bool(st and st.loudness))
        self.check_loud.setEnabled(bool(st and st.loudness))
        self.check_loud.blockSignals(False)
        self.btn_remove.setEnabled(applied)
        jack_mic = st.jack_mic if st else None
        self.mic_box.setVisible(jack_mic is not None)
        self.check_mic.blockSignals(True)
        self.check_mic.setChecked(bool(jack_mic))
        self.check_mic.blockSignals(False)
        lines = []
        if st is None or not st.supported:
            lines.append("Speaker fix unavailable" + (f": {st.reason}" if st else ""))
        else:
            lines.append("Speaker fix: " + ("on (software volume, hardware levels at 0 dB)" if st.applied else
                                            "finishing..." if st.pending else
                                            "off. Linux maps volume to the tweeters only; pick a tuning to fix it"))
            if st.sink:
                lines.append("Output: " + ("headphones (tuning bypassed)" if st.sink.on_headphones else "speakers"))
            if st.firmware:
                lines.append(st.firmware.text)
            lines += st.notes
        self.status.setText("\n".join(lines))

    # ---------------------------------------------------------------- actions
    def _store(self, **kw):
        s = self._settings()
        s.update(kw)
        self.ctl.cfg["speakers"] = s
        self.ctl.save()
        return s

    def _show(self, mode, eq):
        """Sliders show the whole curve: the tuning at each band plus your own change on top of it."""
        self.shown = mode
        base = sp.preset_bands(mode, self.spk.model_name) if mode in sp.MODES else [0.0] * len(sp.EQ_BANDS)
        for i, sl in enumerate(self.sliders):
            sl.baseline = base[i]
            sl.blockSignals(True)
            sl.setValue(int(round(base[i] + eq[i])))
            sl.blockSignals(False)
            sl.update()
            self._label(i, base[i] + eq[i])

    def _label(self, i, total):
        v = int(round(total))
        self.values[i].setText(f"{v:+d}" if v else "0")

    def _moved(self, i, val):
        s = self._settings()
        base = self.sliders[i].baseline
        # store only your change on top of the tuning; landing on the tuning's own spot clears it exactly
        s["eq"][i] = 0.0 if val == int(round(base)) else round(val - base, 1)
        self._label(i, base + s["eq"][i])
        self._store(eq=s["eq"])
        self.timer.start()

    def _loud(self, on):
        self._store(loudness=bool(on))
        self.timer.start()

    def _jack_mic(self, on):
        self.check_mic.setEnabled(False)            # until the password dialog and the helper are done
        self.worker.start(lambda: self.spk.set_jack_mic(on), "mic")

    def _push(self):
        """Live update; when the filter isn't running (Flat with a flat EQ, or the fix is off) apply the mode."""
        s = self._settings()
        if s["mode"] not in sp.MODES:          # fix is off: keep the settings for when a tuning is picked
            return
        try:
            if self.spk.update_live(s["mode"], s["eq"], s["loudness"]):
                return
        except Exception:  # noqa: BLE001 - fall through to a full apply
            pass
        self.set_base(s["mode"], force=True)

    def set_base(self, mode, force=False):
        if not force and mode == getattr(self, "shown", None) and self.btn_remove.isEnabled():
            self.base[mode].setChecked(True)            # already on: a second click is not a change
            return
        for m, b in self.base.items():
            b.setChecked(m == mode)
        self._show(mode, self._settings()["eq"])
        self.status.setText("Applying...")
        st = self._settings()
        self.worker.start(lambda: sp.apply_mode(self.spk, st, mode), mode)

    def reset_eq(self):
        self._store(eq=[0.0] * len(sp.EQ_BANDS))
        self.refresh()
        self.timer.start()

    def remove(self):
        ans = QMessageBox.question(self, "Remove speaker fix?",
                                   "Go back to the Linux default? Volume will only move the tweeters again, and "
                                   "the audio restarts for a moment.")
        if ans != QMessageBox.StandardButton.Yes:
            return
        self.status.setText("Removing...")
        st = self._settings()
        self.worker.start(lambda: sp.apply_mode(self.spk, st, "off"), "off")

    def _done(self, mode, e):
        if mode == "fw":
            self.refresh()
            return
        if mode == "mic":
            self.check_mic.setEnabled(True)
            if e is not None and not errors.cancelled(e):
                old = str(e).startswith("Root helper for")      # its usage text: it doesn't know this command yet
                QMessageBox.warning(self, "Headset microphone", errors.outdated() if old else
                                    errors.explain("Changing the headset microphone", e))
            self.refresh()
            return
        if e is not None:
            QMessageBox.warning(self, "Speakers", errors.explain(None, e))
        else:
            sp.store_mode(self.ctl, mode)
        QTimer.singleShot(1500, self.refresh)
