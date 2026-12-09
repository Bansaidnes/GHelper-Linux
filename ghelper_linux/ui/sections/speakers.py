"""Speakers panel (a Linux-only extra, under Screen): the 2024+ Zephyrus G14/G16 speaker fix and tuning.

Flat / Tuned / Bass each install the fix (software volume, hardware levels at 0 dB, so volume scales every speaker
instead of only the tweeters) and pick the tuning; Equalizer opens the band editor. Until one is picked the card
runs the Linux default and the panel says what is wrong. Hidden on other models (backend/speakers.py)."""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, QTimer, Signal

from ...backend import speakers as sp
from ..theme import RButton, px, tip, title_row
from .base import Section, panel, table

ACCENTS = {"flat": "gray", "tuned": "standard", "bass": "turbo"}
TIPS = {"flat": "Fixes volume and tweeters, no tuning",
        "tuned": "Fix plus a balanced tuning with a loudness leveller",
        "bass": "Fix plus a warmer, bassier tuning",
        "eq": "Equalizer, loudness and the speaker amps' status"}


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
        w, lay = panel(px(20), px(11), px(20), 0)
        hdr, self.lab_right = title_row("speaker-32.png", "Speakers")
        self.lab_title = hdr.label
        lay.addWidget(hdr)
        g = table(4)
        g.setContentsMargins(px(4), px(4), px(4), px(4))
        self.buttons = {}
        for i, mode in enumerate(sp.MODES):
            b = RButton(sp.MODE_NAMES[mode], accent=ACCENTS[mode], checkable=True, height=px(72))
            b.clicked.connect(lambda _=False, m=mode: self.set_mode(m))
            b.enterEvent = lambda _e, m=mode: self.tip.setText(TIPS[m])
            b.leaveEvent = lambda _e: self._tip()
            g.addWidget(b, 0, i)
            self.buttons[mode] = b
        self.btn_eq = RButton("Equalizer", accent="gray", height=px(72))
        self.btn_eq.clicked.connect(lambda: self.win.open_window("speakers"))
        self.btn_eq.enterEvent = lambda _e: self.tip.setText(TIPS["eq"])
        self.btn_eq.leaveEvent = lambda _e: self._tip()
        g.addWidget(self.btn_eq, 0, 3)
        lay.addLayout(g)
        self.tip = tip()
        self.tip.setWordWrap(True)
        self.tip.setMinimumHeight(px(36))
        self.tip.setContentsMargins(px(4), 0, 0, px(6))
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
        if st is None:
            self.tip.setText("")
            return
        lines = []
        if st.firmware and st.firmware.status == "missing":
            lines.append(st.firmware.text)
        if not st.applied and not st.pending:
            lines.append("Volume only moves the tweeters on Linux. Pick a mode to fix it.")
        elif st.pending:
            lines.append("Restarting audio to finish the fix...")
        if st.easyeffects:
            lines.append("EasyEffects is running: it stacks on top of this tuning.")
        self.tip.setText("\n".join(lines))

    def refresh(self):
        if self.busy:
            return
        try:
            st = self.spk.status(firmware=False)
        except Exception as e:  # noqa: BLE001 - never raise out of refresh
            self.win.err("Reading speakers", e)
            return
        self.st = st
        if not st.supported:
            # a supported model whose desktop can't take the fix: say why instead of hiding the panel
            self.lab_title.setText("Speakers: " + st.reason)
            for b in (*self.buttons.values(), self.btn_eq):
                b.setEnabled(False)
            self.tip.setText("")
            return
        if not self.fw_asked:                   # kernel log read can be slow: once, off the GUI thread
            self.fw_asked = True
            self.worker.start(self.spk.firmware, "fw")
        mode = sp.settings(self.ctl.cfg)["mode"] if st.applied or st.pending else "default"
        for m, b in self.buttons.items():
            b.setEnabled(True)
            b.setChecked(m == mode)
        self.btn_eq.setEnabled(True)
        eq = any(sp.settings(self.ctl.cfg)["eq"])
        self.lab_title.setText(f"Speakers: {sp.MODE_NAMES[mode]}" + (" + EQ" if eq and mode != "default" else ""))
        self.lab_right.setText("Headphones" if st.sink and st.sink.on_headphones else "")
        self._tip()

    # ---------------------------------------------------------------- actions
    def set_mode(self, mode):
        if self.busy:
            return
        self.busy = True
        for m, b in self.buttons.items():
            b.setChecked(m == mode)
        self.lab_title.setText(f"Speakers: {sp.MODE_NAMES[mode]}")
        self.tip.setText("Applying...")
        st = sp.settings(self.ctl.cfg)
        self.worker.start(lambda: sp.apply_mode(self.spk, st, mode), ("mode", mode))

    def _applied(self, tag, e):
        if tag == "fw":
            if not self.busy:
                self.refresh()
            return
        self.busy = False
        if e is not None:
            self.win.err("Changing speaker mode", e)
        else:
            sp.store_mode(self.ctl, tag[1])
        QTimer.singleShot(1500, self.refresh)        # WirePlumber needs a moment to bring the card back
