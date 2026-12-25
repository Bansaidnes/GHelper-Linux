"""panelScreen: Auto / low Hz / high Hz (+ Overdrive), MiniLED mode, FHD/UHD and HDR in the fourth cell.

Mirrors Settings.VisualiseScreen: refresh rates come from the panel through the desktop layer, Overdrive and the
MiniLED mode are firmware attributes, HDR is the desktop's own (KDE, GNOME). Controls the laptop or desktop does
not have are hidden, never greyed out."""
from __future__ import annotations

import subprocess

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QMessageBox

from ...backend import display
from ..theme import RButton, enable, px, tip, title_row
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
        # fourth column: upstream stacks buttonMiniled, buttonFHD and buttonHDRControl in the same cell (one is
        # visible at a time). On Linux MiniLED and HDR can both exist: a second extra goes on a row of its own.
        self.btn_miniled = RButton("Multi Zone", accent="standard", checkable=True, height=px(72))
        self.btn_fhd = RButton("FHD", accent="gray", height=px(72))
        self.btn_hdr = RButton("HDR", accent="turbo", checkable=True, height=px(72))
        self.extras = []
        for b, fn, text in ((self.btn_miniled, self.toggle_miniled, None),
                            (self.btn_fhd, self.toggle_fhd, lambda: f"Switch to {'UHD' if self.btn_fhd.text() == 'FHD' else 'FHD'} Mode"),
                            (self.btn_hdr, self.toggle_hdr, lambda: "HDR for the laptop screen (desktop color management)")):
            self.extras.append(b)
            b.clicked.connect(lambda _=False, fn=fn: fn())
            if text:
                b.enterEvent = lambda _e, text=text: self.tip.setText(text())
                b.leaveEvent = lambda _e: self.tip.setText("")
        lay.addLayout(g)
        self.table = g
        self.tip = tip()                                           # labelTipScreen
        self.tip.setWordWrap(False)
        self.tip.setFixedHeight(px(36))
        self.tip.setContentsMargins(px(4), 0, 0, 0)
        lay.addWidget(self.tip)
        self.lay.addWidget(w)

    slow = True
    low_hz = 60

    def prefetch(self):
        display.prefetch()

    # ---------------------------------------------------------------- helpers
    def _overdrive(self) -> bool:
        return display.overdrive_available()

    def _od_enabled(self) -> bool:
        return self._overdrive() and not (self.ctl.model.is_no_overdrive or self.ctl.cfg.get("no_overdrive"))

    def _panel(self):
        try:
            return display.internal()
        except display.DisplayError:
            return None

    def _lo_hi(self, d):
        return display.low_high(d["rates"], self.ctl.cfg)

    def _tip(self, which):
        lo = self.low_hz                # as last shown: hovering a button must not start a program
        return {"auto": f"Sets {lo}Hz to save battery, and back when plugged",
                "low": f"{lo}Hz refresh rate to save battery",
                "high": "Max refresh rate for lower latency"}[which]

    def _hdr(self) -> tuple[bool, bool]:
        try:
            return (True, display.hdr()) if display.hdr_supported() else (False, False)
        except display.DisplayError:
            return False, False

    # ---------------------------------------------------------------- VisualiseScreen
    def refresh(self):
        d = self._panel()
        hdr_ok, hdr_on = self._hdr()
        mini = display.miniled_state()
        fhd = display.fhd()
        if not d or not d.get("rates"):
            if not display.PANEL_HD.available() and mini is None and not hdr_ok:
                self.hide()         # no panel info on this desktop and nothing else to offer
                return
            d = None
        self.show()
        enabled = d is not None
        lo = hi = d["current"] if d else 0
        if d:
            lo, hi = self._lo_hi(d)
            self.low_hz = lo
        multi = d is not None and hi > lo
        for b in (self.btn_auto, self.btn_low, self.btn_high):
            b.setEnabled(enabled)
            b.setVisible(multi)
        auto = bool(self.ctl.cfg.get("screen_auto"))
        if d:
            self.btn_auto.setChecked(auto)
            self.btn_low.setChecked(not auto and d["current"] == lo)
            self.btn_high.setChecked(not auto and d["current"] > lo)
        od = False
        if self._od_enabled():
            try:
                od = display.overdrive()
            except display.DisplayError:
                pass
        self.lab_title.setText(f"Screen: {d['current']}Hz" + (" + Overdrive" if od else "") if d
                               else "Screen: Turned off")
        self.btn_low.setText(f"{lo}Hz")
        self.btn_high.setText(f"{hi}Hz" + (" + OD" if self._od_enabled() else ""))
        # fourth cell: MiniLED, FHD/UHD, HDR (upstream hides MiniLED while the HDR control owns the cell)
        if mini is not None:
            value, three = mini
            if hdr_on:
                value = 2 if three else 1                      # HDR shows as Multi Zone Strong
            self.btn_miniled.setText(display.MINILED_NAMES[value] if three else "Multi Zone")
            self.btn_miniled.set_accent("turbo" if three and value == 2 else "standard")
            self.btn_miniled.setChecked(value > 0)
            enable(self.btn_miniled, enabled and not hdr_on, "MiniLED can't be changed while HDR is on" if hdr_on else "")
        if fhd is not None:
            self.btn_fhd.setText("FHD" if fhd else "UHD")
        self.btn_hdr.setChecked(hdr_on)
        shown = [b for b, ok in ((self.btn_miniled, mini is not None), (self.btn_fhd, fhd is not None),
                                 (self.btn_hdr, hdr_ok)) if ok]
        for i, b in enumerate(shown):
            self.table.addWidget(b, 0, 3) if i == 0 else self.table.addWidget(b, 1, i - 1)
            b.show()
        for b in self.extras:
            if b not in shown:
                b.hide()

    # ---------------------------------------------------------------- actions
    def set_screen(self, which):
        """Button60Hz / Button120Hz / ButtonScreenAuto: rate, Auto flag and Overdrive (AutoScreen / SetScreen)."""
        try:
            d = display.internal()
            lo, hi = self._lo_hi(d)
            on_battery = bool(self.win.on_battery)
            self.ctl.cfg["screen_auto"] = which == "auto"
            hz = lo if which == "low" or (which == "auto" and on_battery) else hi
            if d["current"] != hz:
                display.set_rate(hz)
            if self._od_enabled():
                od = False if which == "low" else (not on_battery if which == "auto" else True)
                if display.overdrive() != od:
                    display.set_overdrive(od, self.ctl.armoury)
                self.ctl.cfg["overdrive"] = int(od)
            self.ctl.save()
        except Exception as e:  # noqa: BLE001
            self.win.err("Changing refresh rate", e)
        QTimer.singleShot(800, self.refresh)

    def toggle_miniled(self):
        try:
            self.ctl.cfg["miniled"] = display.MINI_LED.get()
            name = display.miniled_toggle(self.ctl.armoury)
            self.ctl.cfg["miniled"] = next(k for k, v in display.MINILED_NAMES.items() if v == name)
            self.ctl.save()
        except Exception as e:  # noqa: BLE001
            self.win.err("Changing MiniLED mode", e)
        QTimer.singleShot(300, self.refresh)

    def toggle_hdr(self):
        try:
            display.set_hdr(not display.hdr())
        except Exception as e:  # noqa: BLE001
            self.win.err("Changing HDR", e)
        QTimer.singleShot(1200, self.win.refresh)

    def toggle_fhd(self):
        """ToogleFHD: the resolution switch only takes effect after a reboot."""
        try:
            fhd = display.fhd()
            box = QMessageBox(QMessageBox.Question, "Display mode",
                              "Changing the display mode takes effect after a restart. The laptop restarts now: "
                              "save your work first.", parent=self)
            go = box.addButton("Restart now", QMessageBox.AcceptRole)
            box.addButton(QMessageBox.Cancel)
            box.exec()
            if box.clickedButton() is not go:
                return
            display.set_fhd(not fhd, self.ctl.armoury)
            subprocess.Popen(["systemctl", "reboot"])
        except Exception as e:  # noqa: BLE001
            self.win.err("Changing display mode", e)
