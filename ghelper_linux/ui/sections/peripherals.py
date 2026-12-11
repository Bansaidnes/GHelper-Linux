"""panelPeripherals (app/Settings.Designer.cs): one button per connected ASUS device, with a battery gauge (and the
percentage, with mouse_battery); a click opens the device's settings window. Hidden while nothing is connected (Visible = false)."""
from __future__ import annotations

import logging

from PySide6.QtWidgets import QGridLayout, QWidget

from ...backend.peripherals import AsusHeadset
from ...backend.peripherals import peripherals as provider
from ...services.peripherals import bridge
from ..peripherals_widgets import Background, PeripheralButton
from ..theme import px
from .base import Section

log = logging.getLogger("ghelper")
SLOTS = 3


class PeripheralsSection(Section):
    def __init__(self, win):
        super().__init__(win)
        self.p = provider(win.ctl)
        w = QWidget()                                   # Padding(20, 5, 20, 10); the table has Margin(8, 4, 8, 4)
        g = QGridLayout(w)
        g.setContentsMargins(px(20) + px(8), px(5) + px(4), px(20) + px(8), px(10) + px(4))
        g.setHorizontalSpacing(0)
        g.setVerticalSpacing(0)
        self.buttons = []
        for i in range(SLOTS):
            b = PeripheralButton()
            b.clicked.connect(lambda _c=False, i=i: self.on_click(i))
            b.on_hover = lambda i=i: self.on_hover(i)
            g.addWidget(b, 0, i)
            g.setColumnStretch(i, 1)
            b.setContentsMargins(px(4), px(4), px(4), px(4))
            b.hide()
            self.buttons.append(b)
        self.lay.addWidget(w)
        self.bg = Background()
        self.bg.done.connect(lambda _r: self.refresh())
        bridge().changed.connect(self.refresh)
        self.refresh()
        self.bg.run(self.p.scan)               # first look right away; the service keeps polling afterwards

    def present(self) -> bool:
        return True            # the window builds its sections once; this one shows itself when a device appears

    def visible_devices(self):
        devs = self.p.devices()
        return sorted(devs, key=lambda m: not m.ready) if len(devs) > SLOTS else devs

    def refresh(self):
        try:
            devs = self.visible_devices()
            self.setVisible(bool(devs))
            show_pct = int(self.win.ctl.cfg.get("mouse_battery", 0)) != 0     # AppConfig.Is: off unless set
            for i, b in enumerate(self.buttons):
                if i >= len(devs):
                    b.hide()
                    continue
                m = devs[i]
                ready, bat = m.ready, m.has_battery()
                b.caption = m.name + (f"\n{m.battery}%" if show_pct and ready and bat else "")
                if isinstance(m, AsusHeadset):
                    b.icon_file = "icons8-headphones-48.png"
                else:
                    b.icon_file = "dock-48.png" if m.spec.icon == "dock" else "icons8-maus-48.png"
                b.not_ready = not ready
                b.charging = ready and bat and m.charging
                b.level = min(5, (m.battery + 10) // 20) if ready and bat else -1
                b.update()
                b.show()
        except Exception:  # noqa: BLE001
            log.exception("peripherals panel")

    def on_hover(self, i):
        devs = self.visible_devices()
        if i < len(devs) and not devs[i].ready:
            m = devs[i]
            self.bg.run(m.read_battery)          # a mouse marked "not ready" is probed again on hover

    def on_click(self, i):
        devs = self.visible_devices()
        if i >= len(devs):
            return
        from .. import headset as hs_ui
        from .. import peripherals as mouse_ui
        m = devs[i]
        if not m.ready:
            return
        if mouse_ui._open or hs_ui._open:   # a click while a device window is open closes it, as upstream
            mouse_ui.close_all()
            hs_ui.close_all()
            return
        if isinstance(m, AsusHeadset):
            hs_ui.open_headset(self.win.ctl, m)
        else:
            mouse_ui.open_mouse(self.win.ctl, m)
