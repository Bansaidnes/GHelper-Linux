"""Speakers panel (a Linux-only extra, under Visual Mode, laid out like Slash Lighting / Laptop Keyboard): the
2024+ Zephyrus G14/G16 speaker fix and tuning.

The tuning box picks Linux default (fix off) or Flat / Tuned / Bass, each of which installs the fix (software
volume, hardware levels at 0 dB, so volume scales every speaker instead of only the tweeters). Loudness in the title
toggles the leveller; Equalizer opens the band editor. Hidden on other models (backend/speakers.py)."""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Qt, QTimer, Signal

from ...backend import speakers as sp
from ..theme import COLOR_ECO, RButton, combo, enable, px, tip, title_row
from .base import Section, cell, panel, table
from .keyboard import TitleToggle

ACCENTS = {"flat": "gray", "tuned": "standard", "bass": "turbo"}
CHOICES = ("default", *sp.MODES)


class _Worker(QObject):
    """Runs one blocking call off the GUI thread; `done` carries (tag, exception or None) back to it."""
    done = Signal(object, object)

    def start(self, fn, tag=None):
        def run():
            try:
                fn()
                self.done.emit(tag, None)
            except Exception as e:  # noqa: BLE001
                self.done.emit(tag, e)
        threading.Thread(target=run, daemon=True).start()


class SpeakersSection(Section):
    def __init__(self, win):
        super().__init__(win)
        self.spk = sp.bind(self.ctl)
        self.st: sp.Status | None = None
        self.busy = False
        w, lay = panel(px(20), px(20), px(20), 0)                  # same padding as Laptop Keyboard
        hdr, self.lab_right = title_row("speaker-32.png", "Speakers")
        self.lab_title = hdr.label
        self.btn_loud = TitleToggle("Loudness", COLOR_ECO)
        self.btn_loud.setFixedWidth(px(124))
        self.btn_loud.setToolTip("Loudness leveler: louder, steadier volume, like Windows")
        self.btn_loud.clicked.connect(self.toggle_loudness)
        hdr.layout().setSpacing(px(8))
        hdr.layout().addWidget(self.btn_loud, 0, Qt.AlignTop)
        lay.addWidget(hdr)
        g = table(3, spacing=0)
        self.combo = combo(px(48))
        for m in CHOICES:
            self.combo.addItem(sp.MODE_NAMES[m], m)
        self.combo.setToolTip("Flat: the fix only. Tuned: balanced, closest to Windows. Bass: warmer.")
        self.combo.activated.connect(lambda i: self.set_mode(CHOICES[i]))
        self.btn_eq = RButton("Equalizer", "equalizer-32.png", secondary=True, radius=2, layout="before",
                              height=px(48))
        self.btn_eq.clicked.connect(lambda: self.win.open_window("speakers"))
        g.addWidget(cell(self.combo, px(4), px(4), px(4), px(4)), 0, 0, 1, 2)
        g.addWidget(cell(self.btn_eq, px(4), px(4), px(4), px(4)), 0, 2)
        lay.addLayout(g)
        self.tip = tip()                                           # like labelBacklight: one line, 34 px
        self.tip.setFixedHeight(px(34))
        self.tip.setContentsMargins(px(4), 0, px(4), 0)
        lay.addWidget(self.tip)
        self.lay.addWidget(w)
        self.worker = _Worker()
        self.worker.done.connect(self._applied)
        self.fw_asked = False

    def present(self) -> bool:
        return sp.model_supported(self.ctl.model.name) and not self.ctl.cfg.get("hide_speakers")

    # ---------------------------------------------------------------- state
    def _tip(self):
        st = self.st
        lines = []
        if st is not None:
            if st.firmware and st.firmware.status == "missing":
                lines.append(st.firmware.text)
            if not st.applied and not st.pending:
                lines.append("Volume only moves the tweeters. Pick a tuning to fix it.")
            elif st.pending:
                lines.append("Restarting audio to finish the fix...")
            if st.easyeffects:
                lines.append("EasyEffects is running: it stacks on top of this tuning.")
        self.tip.setText(lines[0] if lines else "")              # one line; the rest in the tooltip
        self.tip.setToolTip("\n".join(lines))
        self.tip.setVisible(bool(lines))

    slow = True
    _ahead: sp.Status | None = None

    def prefetch(self):
        if not self.busy:
            self._ahead = self.spk.status(firmware=False)

    def refresh(self):
        st, self._ahead = self._ahead, None
        if self.busy:
            return
        try:
            st = st or self.spk.status(firmware=False)
        except Exception as e:  # noqa: BLE001 - never raise out of refresh
            self.win.err("Reading speakers", e)
            return
        self.st = st
        if not st.supported:
            # a supported model whose desktop can't take the fix: say why instead of hiding the panel
            self.lab_title.setText("Speakers: " + st.reason)
            for wd in (self.combo, self.btn_eq, self.btn_loud):
                wd.setEnabled(False)
            self.tip.setVisible(False)
            return
        if not self.fw_asked:                   # kernel log read can be slow: once, off the GUI thread
            self.fw_asked = True
            self.worker.start(self.spk.firmware, "fw")
        s = sp.settings(self.ctl.cfg)
        mode = s["mode"] if st.applied or st.pending else "default"
        self.combo.setEnabled(True)
        self.btn_eq.setEnabled(True)
        self.combo.blockSignals(True)
        self.combo.setCurrentIndex(CHOICES.index(mode))
        self.combo.blockSignals(False)
        enable(self.btn_loud, bool(st.loudness and mode != "default"),
               "Pick a speaker mode first: the leveler isn't used with the Linux default" if mode == "default" else "")
        self.btn_loud.set_on(st.loudness and s["loudness"] and mode != "default")
        self.lab_title.setText("Speakers" + (" + EQ" if any(s["eq"]) and mode != "default" else ""))
        self.lab_right.setText("Headphones" if st.sink and st.sink.on_headphones else "")
        self._tip()

    # ---------------------------------------------------------------- actions
    def set_mode(self, mode):
        st = self.st
        current = sp.settings(self.ctl.cfg)["mode"] if st and (st.applied or st.pending) else "default"
        if self.busy or mode == current:
            return
        self.busy = True
        self.tip.setText("Applying...")
        self.tip.setVisible(True)
        st = sp.settings(self.ctl.cfg)
        self.worker.start(lambda: sp.apply_mode(self.spk, st, mode), ("mode", mode))

    def toggle_loudness(self):
        if self.busy:
            return
        s = sp.settings(self.ctl.cfg)
        s["loudness"] = not s["loudness"]
        self.ctl.cfg["speakers"] = s
        self.ctl.save()
        self.btn_loud.set_on(s["loudness"])
        if s["mode"] not in sp.MODES:
            return

        def go():
            if not self.spk.update_live(s["mode"], s["eq"], s["loudness"]):
                sp.apply_mode(self.spk, s, s["mode"])           # filter not running (Flat): start it
        self.busy = True
        self.worker.start(go, ("loud", None))

    def _applied(self, tag, e):
        if tag == "fw":
            if not self.busy:
                self.refresh()
            return
        self.busy = False
        if e is not None:
            self.win.err("Changing speakers", e)
        elif tag[0] == "mode":
            sp.store_mode(self.ctl, tag[1])
        eq = self.win.child_windows.get("speakers")
        if eq is not None and eq.isVisible():
            QTimer.singleShot(1500 if tag[0] == "mode" else 0, eq.refresh)
        QTimer.singleShot(1500 if tag[0] == "mode" else 0, self.refresh)  # WirePlumber needs a moment
