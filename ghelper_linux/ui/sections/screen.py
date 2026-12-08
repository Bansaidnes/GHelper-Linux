"""panelScreen: Auto / low Hz / high Hz + Overdrive (refresh rates read from the panel)."""
from __future__ import annotations

from PySide6.QtCore import QTimer

from ...backend import asusd, display
from ..theme import RButton, px, tip, title_row, unavailable
from .base import Section, panel, table


class ScreenSection(Section):
    def __init__(self, win):
        super().__init__(win)
        w, lay = panel(px(20), px(11), px(20), 0)                  # Padding(20, 11, 20, 0)
        hdr, self.lab_mid = title_row("icons8-laptop-32.png", "Screen")
        self.lab_title = hdr.label
        lay.addWidget(hdr)
        g = table(4)
        g.setContentsMargins(px(4), px(4), px(4), px(4))
        self.btn_auto = RButton("Auto", accent="gray", checkable=True, height=px(72))
        self.btn_low = RButton("60Hz", accent="gray", checkable=True, height=px(72))
        self.btn_high = RButton("120Hz + OD", accent="gray", checkable=True, height=px(72))
        for i, (b, which) in enumerate(((self.btn_auto, "auto"), (self.btn_low, "low"), (self.btn_high, "high"))):
            g.addWidget(b, 0, i)
            b.clicked.connect(lambda _=False, which=which: self.set_screen(which))
            b.enterEvent = lambda _e, which=which: self.tip.setText(self._tip(which))
            b.leaveEvent = lambda _e: self.tip.setText("")
        lay.addLayout(g)
        self.tip = tip()                                           # labelTipScreen
        self.tip.setWordWrap(False)
        self.tip.setFixedHeight(px(36))
        self.tip.setContentsMargins(px(4), 0, 0, 0)
        lay.addWidget(self.tip)
        self.lay.addWidget(w)

    def _overdrive(self) -> bool:
        return self.ctl.armoury.has("panel_overdrive")

    def _rates(self):
        try:
            d = display.internal()
        except display.DisplayError:
            return None
        return d if d and d.get("rates") else None

    def _tip(self, which):
        d = self._rates()
        lo = min(d["rates"]) if d else 60
        return {"auto": f"Sets {lo}Hz to save battery, and back when plugged",
                "low": f"{lo}Hz refresh rate to save battery",
                "high": "Max refresh rate for lower latency"}[which]

    def refresh(self):
        try:
            d = display.internal()
        except display.DisplayError as e:
            for b in (self.btn_auto, self.btn_low, self.btn_high):
                unavailable(b, str(e))
            return
        if not d or not d.get("rates"):
            self.hide()                     # no internal panel (desktop, external-only)
            return
        lo, hi = min(d["rates"]), max(d["rates"])
        for b in (self.btn_auto, self.btn_low, self.btn_high):
            b.setEnabled(True)
        self.btn_high.setVisible(hi != lo)
        self.btn_auto.setVisible(hi != lo)
        auto = self.ctl.cfg.get("screen_auto")
        self.btn_auto.setChecked(bool(auto))
        self.btn_low.setChecked(not auto and d["current"] == lo)
        self.btn_high.setChecked(not auto and d["current"] == hi)
        od = False
        if self._overdrive():
            try:
                od = bool(self.ctl.armoury.get("panel_overdrive").value)
            except asusd.AsusdError:
                pass
        self.lab_title.setText(f"Screen: {d['current']}Hz" + (" + Overdrive" if od else ""))
        self.btn_low.setText(f"{lo}Hz")
        show_od = self._overdrive() and not self.ctl.cfg.get("no_overdrive")
        self.btn_high.setText(f"{hi}Hz" + (" + OD" if show_od else ""))

    def set_screen(self, which):
        try:
            self.ctl.set_refresh(which, bool(self.win.on_battery))
            if self._overdrive():
                self.ctl.armoury.set("panel_overdrive",
                                     1 if which in ("high", "auto") and not self.ctl.cfg.get("no_overdrive") else 0)
        except Exception as e:  # noqa: BLE001
            self.win.err("Changing refresh rate", e)
        QTimer.singleShot(800, self.refresh)
