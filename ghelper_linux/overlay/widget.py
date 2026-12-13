"""The overlay window: HardwareOverlay (app/Overlay/HardwareOverlay.cs) as an always-on-top, click-through Qt window.

Always-on-top and absolute placement are the compositor's business on Wayland: the window carries its wanted
position in its title ("G-Helper Overlay @x,y") and kwin/place.js applies it on KDE. Other compositors only get
the Qt window hints (see docs/not-ported/shell.md)."""
from __future__ import annotations

import logging
import os

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QFont, QFontDatabase, QFontMetricsF, QGuiApplication, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from . import config, layout, mangohud
from .layout import Flags
from .sources import Readings, Source, game_running

log = logging.getLogger("ghelper")
TITLE = "G-Helper Overlay"
HISTORY = 60
BOLT = ((0.6, 0.0), (0.15, 0.55), (0.45, 0.55), (0.35, 1.0), (0.85, 0.45), (0.5, 0.45))


def fmt_temp(t) -> str:
    return (f"{round(t)}°".rjust(4)) if t and t > 0 else " -- "


def fmt_pow(p) -> str:
    return f"{p:.1f}W" if p and p > 0 else ""


class Overlay(QWidget):
    def __init__(self, cfg: dict, source: Source | None = None):
        super().__init__()
        self.cfg = cfg
        self.source = source or Source()
        self.setWindowTitle(TITLE)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus
                            | Qt.WindowTransparentForInput | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_X11DoNotAcceptFocus)
        self.r = Readings()
        self.cpu_hist = [0.0] * HISTORY
        self.gpu_hist = [0.0] * HISTORY
        self.head = 0
        self.fps: float | None = None
        self.ticks = 0
        self.flags = Flags()
        self.lay = layout.compute(self.flags, self.scale())
        self.active = False
        self.hidden_for_game = False
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.tick)
        self.refresh_settings()

    # ------------------------------------------------------------ settings
    def scale(self) -> float:
        dpr = self.devicePixelRatioF() or 1.0
        return layout.BASE_SCALE * config.scale_percent(self.cfg) / 100 / dpr

    def refresh_settings(self):
        """RefreshSettings: re-read every overlay key and re-layout."""
        m = config.mode(self.cfg)
        on_bat = bool(self.r.snap and self.r.snap.on_battery)
        self.flags = Flags.from_config(self.cfg, m, on_bat)
        self.source.want_gpu_extra = self.flags.clocks or self.flags.ram or self.flags.names
        sc = self.scale()
        self.lay = layout.compute(self.flags, sc)
        self.setFixedSize(self.lay.width, self.lay.height)
        self.gpu_c = QColor(*config.color(self.cfg, "overlay_color_gpu", config.DEFAULT_GPU))
        self.cpu_c = QColor(*config.color(self.cfg, "overlay_color_cpu", config.DEFAULT_CPU))
        self.bg = QColor(0, 0, 0, config.alpha(self.cfg))
        self.place()
        self.update()

    def screen_rect(self):
        name = self.cfg.get("overlay_screen") or ""
        scr = next((x for x in QGuiApplication.screens() if x.name() == name), None) or QGuiApplication.primaryScreen()
        g = scr.geometry()
        return g.x(), g.y(), g.width(), g.height()

    def place(self):
        anchor = int(self.cfg.get("overlay_anchor", -1))
        x, y = layout.position(anchor, int(self.cfg.get("overlay_offset_x", layout.MARGIN)),
                               int(self.cfg.get("overlay_offset_y", layout.MARGIN)), self.screen_rect(),
                               self.lay.width, self.lay.height)
        self.setWindowTitle(f"{TITLE} @{x},{y}")          # kwin/place.js reads the position from the title
        if not os.environ.get("WAYLAND_DISPLAY") or QGuiApplication.platformName() == "xcb":
            self.move(x, y)

    # ------------------------------------------------------------ start / stop
    def start(self):
        self.active = True
        mangohud.ensure_dir()                                  # MangoHud doesn't create its log folder
        mangohud.cleanup()
        self.source.reset_power()
        self.refresh_settings()
        self.hidden_for_game = config.is_game_only(self.cfg) and not game_running()
        self.tick()
        if not self.hidden_for_game:
            self.show()
        self.timer.start()

    def stop(self):
        self.active = False
        self.timer.stop()
        self.hide()

    # ------------------------------------------------------------ sampling
    def tick(self):
        if config.is_game_only(self.cfg):
            hide = not game_running()
            if hide != self.hidden_for_game:
                self.hidden_for_game = hide
                self.setVisible(not hide)
            if hide:
                return
        self.ticks += 1
        if self.flags.fps:
            self.fps = mangohud.read_fps()
        if self.ticks % 600 == 0:                              # about every 10 minutes
            mangohud.cleanup()
        try:
            self.r = self.source.read(need_extra=True)
        except Exception:  # noqa: BLE001
            log.exception("overlay sensors")
            return
        s = self.r.snap
        gpu_active = bool(s and s.gpu_temp and s.gpu_temp > 0)       # a disabled GPU keeps stale values: zero them
        self.cpu_hist[self.head] = max(0.0, self.r.cpu_power or 0.0)
        self.gpu_hist[self.head] = max(0.0, self.r.gpu_power or 0.0) if gpu_active else 0.0
        self.head = (self.head + 1) % HISTORY
        if not gpu_active:
            self.r.gpu_usage = self.r.gpu_clock = self.r.vram_used_mb = self.r.vram_percent = None
        on_bat = bool(s and s.on_battery)
        flags = Flags.from_config(self.cfg, config.mode(self.cfg), on_bat)
        if flags != self.flags:
            self.refresh_settings()
        self.update()

    # ------------------------------------------------------------ painting
    def text(self, p: QPainter, x, y, s: str, color: QColor, font=None):
        p.setPen(color)
        if font:
            p.setFont(font)
        fm = QFontMetricsF(p.font())
        p.drawText(QPointF(x, y + fm.ascent()), s)

    def text_right(self, p, x, col_w, y, s, color):
        if s:
            self.text(p, x + col_w - QFontMetricsF(p.font()).horizontalAdvance(s), y, s, color)

    def paintEvent(self, _e):
        L, f, r = self.lay, self.flags, self.r
        sc = self.scale()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(self.bg)
        p.drawRoundedRect(QRectF(0, 0, L.width, L.height), L.radius, L.radius)

        mono = QFontDatabase.systemFont(QFontDatabase.FixedFont)
        font = QFont(mono)
        font.setPixelSize(max(6, round(layout.FONT_SIZE * sc)))
        rpm_font = QFont(mono)
        rpm_font.setPixelSize(max(5, round(layout.RPM_FONT_SIZE * sc)))
        bold = QFont(mono)
        bold.setPixelSize(max(6, round(L.inner_h / 1.15)))
        bold.setBold(True)
        p.setFont(font)
        fm = QFontMetricsF(font)
        char_w = fm.horizontalAdvance("X")
        top_y = L.pad_y
        text_y = top_y + round(sc)
        s = r.snap
        r2x, r2y = L.row2_x, L.row2_y

        if f.fps:                                              # from MangoHud's log; "--" without it
            t = str(round(self.fps)) if self.fps is not None else "--"
            self.text(p, L.fps_x + (L.fps_w - QFontMetricsF(bold).horizontalAdvance(t)) / 2, top_y, t,
                      self.gpu_c, bold)
            p.setFont(font)
        if f.names:
            p.save()
            p.setClipRect(QRectF(L.name_x, top_y, L.name_w, L.inner_h))
            self.text(p, L.name_x, text_y, r.gpu_name, self.gpu_c)
            p.setClipRect(QRectF(L.name_x + r2x, top_y + r2y, L.name_w, L.inner_h))
            self.text(p, L.name_x + r2x, text_y + r2y, r.cpu_name, self.cpu_c)
            p.restore()

        gpu_t = s.gpu_temp if s else None
        gpu_fan = s.gpu_fan_rpm if s else None
        self.temp_fan(p, font, rpm_font, char_w, sc, L.left_x, text_y, "GPU:" + fmt_temp(gpu_t) + " " if f.temp else "",
                      str(gpu_fan) if f.fans and gpu_fan else "", self.gpu_c)
        self.temp_fan(p, font, rpm_font, char_w, sc, L.left_x + r2x, text_y + r2y,
                      "CPU:" + fmt_temp(s.cpu_temp if s else None) + " " if f.temp else "",
                      str(s.cpu_fan_rpm) if f.fans and s and s.cpu_fan_rpm else "", self.cpu_c)
        if f.chart:
            self.chart(p, L.chart_x, top_y, L.chart_w, L.inner_h, sc)
        p.setFont(font)
        if f.power:
            self.text_right(p, L.pow_x, L.pow_w, text_y, fmt_pow(r.gpu_power), self.gpu_c)
            self.text_right(p, L.pow_x + r2x, L.pow_w, text_y + r2y, fmt_pow(r.cpu_power), self.cpu_c)
        if f.clocks:
            self.text_right(p, L.clock_x, L.clock_w, text_y, f"{r.gpu_clock}MHz" if r.gpu_clock else "", self.gpu_c)
            self.text_right(p, L.clock_x + r2x, L.clock_w, text_y + r2y, f"{r.cpu_clock}MHz" if r.cpu_clock else "",
                            self.cpu_c)
        if f.usage or f.ram:
            cell_h = max(1, int(sc))
            pitch = cell_h + 1
            cells = max(2, (layout.s(sc, layout.USAGE_BAR_H) + 1) // pitch)
            bar_h = cells * cell_h + cells - 1
            bar_y = (L.line_h - bar_h) // 2 - layout.s(sc, layout.USAGE_BAR_NUDGE)
            if f.usage:
                self.bar(p, L.bar_x, top_y + bar_y, L.bar_w, cell_h, cells, r.gpu_usage or 0, self.gpu_c)
                self.bar(p, L.bar_x + r2x, top_y + r2y + bar_y, L.bar_w, cell_h, cells, r.cpu_usage or 0, self.cpu_c)
                self.text_right(p, L.usage_num_x, L.usage_num_w, text_y,
                                f"{r.gpu_usage}%" if r.gpu_usage is not None else "", self.gpu_c)
                self.text_right(p, L.usage_num_x + r2x, L.usage_num_w, text_y + r2y,
                                f"{r.cpu_usage}%" if r.cpu_usage is not None else "", self.cpu_c)
            if f.ram:
                self.text_right(p, L.mem_num_x, L.mem_num_w, text_y,
                                f"{r.vram_used_mb / 1024:.1f}GB" if r.vram_used_mb is not None else "", self.gpu_c)
                self.text_right(p, L.mem_num_x + r2x, L.mem_num_w, text_y + r2y,
                                f"{r.ram_used_mb / 1024:.1f}GB" if r.ram_used_mb is not None else "", self.cpu_c)
                self.bar(p, L.mem_bar_x, top_y + bar_y, L.bar_w, cell_h, cells, r.vram_percent or 0, self.gpu_c)
                self.bar(p, L.mem_bar_x + r2x, top_y + r2y + bar_y, L.bar_w, cell_h, cells, r.ram_percent or 0,
                         self.cpu_c)
        if f.battery and s and s.battery_pct is not None:
            bat = QColor(235, 235, 235)
            pct = s.battery_pct
            rate = s.battery_w or 0.0
            self.text_right(p, L.bat_x, L.bat_w, text_y, f"{pct}%" if pct > 0 else "--", bat)
            if abs(rate) >= 0.05:
                self.text_right(p, L.bat_x + r2x, L.bat_w, text_y + r2y, ("+" if rate > 0 else "-") + f"{abs(rate):.1f}", bat)
                self.text(p, L.bat_icon_x + r2x + (layout.s(sc, layout.BAT_ICON_W) - fm.horizontalAdvance("W")) / 2,
                          text_y + r2y, "W", bat)
            ih = layout.s(sc, layout.BAT_ICON_H)
            self.battery_icon(p, L.bat_icon_x, top_y + (L.line_h - ih) // 2 - layout.s(sc, layout.USAGE_BAR_NUDGE), ih,
                              sc, pct, rate > 0)
        p.end()

    def temp_fan(self, p, font, rpm_font, char_w, sc, x, y, temp, fan, color):
        self.text(p, x, y, temp, color, font)
        if not fan:
            return
        num_x = x + char_w * len(temp)
        self.text(p, num_x, y, fan, color, font)
        self.text(p, num_x + char_w * len(fan) + 2 * sc, y, "RPM", color, rpm_font)
        p.setFont(font)

    @staticmethod
    def bar(p, x, y, w, cell_h, cells, usage, color: QColor):
        lit = max(0, min(cells, -(-usage * cells // 100)))
        dim = QColor(color.red() // 2, color.green() // 2, color.blue() // 2, 128)
        p.setPen(Qt.NoPen)
        p.setRenderHint(QPainter.Antialiasing, False)
        for i in range(cells):
            p.setBrush(color if i >= cells - lit else dim)
            p.drawRect(x, y + i * (cell_h + 1), w, cell_h)
        p.setRenderHint(QPainter.Antialiasing, True)

    def chart(self, p: QPainter, x, y, w, h, sc):
        """DrawStackedChart: CPU power at the bottom, GPU power stacked on it, last 60 samples."""
        peak = max([10.0] + [c + g for c, g in zip(self.cpu_hist, self.gpu_hist)])
        step = w / (HISTORY - 1)
        base, cpu, gpu = [], [], []
        for i in range(HISTORY):
            idx = (self.head + i) % HISTORY
            px = x + i * step
            ch, gh = self.cpu_hist[idx] / peak * h, self.gpu_hist[idx] / peak * h
            base.append(QPointF(px, y + h))
            cpu.append(QPointF(px, y + h - ch))
            gpu.append(QPointF(px, y + h - ch - gh))
        p.save()
        p.setClipRect(QRectF(x, y, w, h))
        for top, bottom, c in ((cpu, base, self.cpu_c), (gpu, cpu, self.gpu_c)):
            fill = QColor(c.red() // 3, c.green() // 3, c.blue() // 3, 128)
            p.setPen(Qt.NoPen)
            p.setBrush(fill)
            p.drawPolygon(QPolygonF(top + bottom[::-1]))
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(c, 1.5 * sc / 2))
            p.drawPolyline(QPolygonF(top))
        pen = QPen(QColor(200, 200, 200), max(0.75, sc * 0.75 / 2), Qt.DotLine)
        p.setPen(pen)
        p.drawPolyline(QPolygonF(gpu))
        p.restore()
        p.setPen(QPen(QColor(80, 80, 80), max(0.5, sc * 0.5 / 2)))
        p.drawLine(QPointF(x, y + h), QPointF(x + w, y + h))

    @staticmethod
    def battery_icon(p: QPainter, x, y, h, sc, level, charging):
        w = layout.s(sc, layout.BAT_ICON_W)
        nub_w, nub_h = max(2, layout.s(sc, layout.BAT_NUB_W)), max(1, layout.s(sc, layout.BAT_NUB_H))
        b = max(1, int(sc))
        body_y, body_h = y + nub_h, h - nub_h
        on, dim = QColor(235, 235, 235), QColor(78, 78, 78, 128)
        p.setRenderHint(QPainter.Antialiasing, False)
        p.setPen(Qt.NoPen)
        p.setBrush(on)
        for rect in ((x + (w - nub_w) // 2, y, nub_w, nub_h), (x, body_y, w, b), (x, body_y + body_h - b, w, b),
                     (x, body_y, b, body_h), (x + w - b, body_y, b, body_h)):
            p.drawRect(*rect)
        ix, iw, iy, ih = x + b, w - 2 * b, body_y + b, body_h - 2 * b
        fill = round(ih * max(0, min(100, level)) / 100)
        if fill > 0:
            p.drawRect(ix, iy + ih - fill, iw, fill)
        if fill < ih:
            p.setBrush(dim)
            p.drawRect(ix, iy, iw, ih - fill)
        if charging:
            p.setRenderHint(QPainter.Antialiasing, True)
            bw, bh = w * 0.9, body_h * 0.64
            bx, by = x + (w - bw) / 2, body_y + (body_h - bh) / 2
            p.setBrush(QBrush(QColor(25, 25, 25)))
            p.drawPolygon(QPolygonF([QPointF(bx + px * bw, by + py * bh) for px, py in BOLT]))
        p.setRenderHint(QPainter.Antialiasing, True)
