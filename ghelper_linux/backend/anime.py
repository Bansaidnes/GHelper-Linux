"""AniMe Matrix (GA401 / GA402 / GU604 / G635 / G615 / G835 / G815), ported from G-Helper's
app/AnimeMatrix/AnimeMatrixDevice.cs (frame renderer, panel geometry, text, clock, bars) and
app/AnimeMatrix/AniMatrixControl.cs (picture processing).

`AnimeMatrix` is the display buffer plus the drawing primitives (no I/O); `AnimeTransport` sends it:
asusd's xyz.ljones.Anime `Write` when its signature is the one we know, else the 0x5E hidraw protocol of
the original. Images and text are rasterised with Qt (QImage/QPainter) in place of GDI+.
"""
from __future__ import annotations

import datetime as _dt
import logging
import math
import re
from typing import Callable

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetricsF, QImage, QPainter

from .. import hid
from . import asusd

log = logging.getLogger("ghelper")

PACKET_LEN = 640
# MatrixMode enum (matrix_running)
BANNER, LOGO, PICTURE, CLOCK, AUDIO, TEXT = range(6)
RUNNING_LABELS = ["Binary Banner", "Rog Logo", "Picture", "Clock", "Audio", "Text"]
TEXT_FONTS = ["", "Arial", "Segoe UI", "Consolas", "Impact"]
SCALING = ["Default", "Low", "High", "Bilinear", "Bicubic", "NearestNeighbor", "HighQualityBilinear",
           "HighQualityBicubic"]
NEAREST = 5      # InterpolationMode.NearestNeighbor
PLANAR, DIAGONAL = 0, 1


def idiv(a: int, b: int) -> int:
    """C# integer division (truncates toward zero)."""
    return int(a / b)


def packet(command: bytes | list[int]) -> bytes:
    """AnimeMatrixPacket: report 0x5E, 640 bytes (Packet.AppendData never writes the last byte)."""
    data = bytearray(PACKET_LEN)
    data[0] = 0x5E
    cmd = bytes(command)[:PACKET_LEN - 2]
    data[1:1 + len(cmd)] = cmd
    return bytes(data)


def builtin_byte(running: int, sleeping: int, shutdown: int, startup: int) -> int:
    """BuiltInAnimation.AsByte: bit0 running, bit1 sleeping, bit2 shutdown, bit3 startup."""
    return (running & 1) | ((sleeping & 1) << 1) | ((shutdown & 1) << 2) | ((startup & 1) << 3)


WAKE_UP = packet(b"ASUS Tech.Inc.")


def brightness_cmd(mode: int) -> bytes:
    return packet([0xC0, 0x04, mode])


def display_cmd(on: bool) -> bytes:
    return packet([0xC3, 0x01, 0x00 if on else 0x80])


def builtin_enable_cmd(on: bool) -> bytes:
    return packet([0xC4, 0x01, 0x00 if on else 0x80])


def builtin_anim_cmd(value: int) -> bytes:
    return packet([0xC5, value])


def page_cmd(start: int, chunk: bytes) -> bytes:
    """C0 02 <start+1 u16 LE> <len u16 LE> <leds>."""
    return packet(bytes([0xC0, 0x02]) + (start + 1).to_bytes(2, "little") + len(chunk).to_bytes(2, "little") + chunk)


FLUSH = packet([0xC0, 0x03])


# ------------------------------------------------------------------ .NET date format -> datetime
_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
           "November", "December"]


def dotnet_format(now: _dt.datetime, fmt: str) -> str:
    """DateTime.ToString(custom format) for the specifiers that make sense on a 34-column display."""
    out, i, n = [], 0, len(fmt)
    while i < n:
        c = fmt[i]
        if c in "'\"":
            j = fmt.find(c, i + 1)
            j = n if j < 0 else j
            out.append(fmt[i + 1:j])
            i = j + 1
            continue
        if c == "\\" and i + 1 < n:
            out.append(fmt[i + 1])
            i += 2
            continue
        j = i
        while j < n and fmt[j] == c:
            j += 1
        k = j - i
        i = j
        h12 = now.hour % 12 or 12
        if c == "y":
            out.append(f"{now.year:04d}" if k >= 3 else f"{now.year % 100:02d}" if k == 2 else str(now.year % 100))
        elif c == "M":
            out.append(_MONTHS[now.month - 1] if k >= 4 else _MONTHS[now.month - 1][:3] if k == 3
                       else f"{now.month:02d}" if k == 2 else str(now.month))
        elif c == "d":
            out.append(_DAYS[now.weekday()] if k >= 4 else _DAYS[now.weekday()][:3] if k == 3
                       else f"{now.day:02d}" if k == 2 else str(now.day))
        elif c == "H":
            out.append(f"{now.hour:02d}" if k >= 2 else str(now.hour))
        elif c == "h":
            out.append(f"{h12:02d}" if k >= 2 else str(h12))
        elif c == "m":
            out.append(f"{now.minute:02d}" if k >= 2 else str(now.minute))
        elif c == "s":
            out.append(f"{now.second:02d}" if k >= 2 else str(now.second))
        elif c == "t":
            out.append(("AM" if now.hour < 12 else "PM")[:k])
        elif c == "f":
            out.append(f"{now.microsecond:06d}"[:k])
        elif c == "%":
            pass
        else:
            out.append(c * k)
    return "".join(out)


def valid_format(fmt: str) -> bool:
    """Upstream only saves formats DateTime.ToString accepts; ours accepts anything non-empty without a lone quote."""
    return bool(fmt) and fmt.count("'") % 2 == 0 and fmt.count('"') % 2 == 0


# ------------------------------------------------------------------ fonts
def default_font_family() -> str | None:
    """MatrixFont.FindInstalled: the ASUS AniMe / ROG font if it is installed."""
    from PySide6.QtGui import QGuiApplication
    if not isinstance(QGuiApplication.instance(), QGuiApplication):
        return None                     # the font database aborts without a GUI application
    fams = set(QFontDatabase.families())
    for name in ("AniMe Matrix Font", "ROG Fonts v1.5"):
        if name in fams:
            return name
    return None


Pixel = tuple[int, int, int]    # (x, y, value)


class AnimeMatrix:
    """One panel: geometry per model, LED buffer, frames and the drawing helpers."""

    def __init__(self, product: str, cfg: dict | None = None, battery: Callable[[], int] | None = None):
        self.cfg = cfg if cfg is not None else {}
        self.battery = battery or (lambda: 0)
        self.update_page = 490
        self.led_count = 1450
        self.max_rows, self.max_columns, self.led_start, self.full_rows = 61, 34, 0, 11
        self.kind = "GA402"
        force = str(self.cfg.get("matrix_model", "") or "")
        up = (force or product).upper()

        def is_model(*names):
            return any(n.upper() in up for n in names)
        if is_model("401"):
            self.kind, self.max_columns, self.max_rows = "GA401", 33, 55
            self.led_count, self.update_page, self.full_rows, self.led_start = 1245, 410, 5, 1
        if is_model("GU604"):
            self.kind, self.max_columns, self.max_rows = "GU604", 39, 92
            self.led_count, self.update_page, self.full_rows = 1711, 630, 9
        if is_model("G635", "G615", "G835", "G815"):
            self.kind, self.max_columns, self.max_rows = "STRIX", 34, 68
            self.led_count, self.update_page, self.full_rows = 810, 490, 29
        self.strix_type = "G635L" if is_model("G635", "G615") else "G835L"
        self.buf = bytearray(self.led_count)
        self.frames: list[bytearray] = []
        self.frame_index = 0
        self.display_on = True
        self.text_dx = 5 + (4 if self.kind == "STRIX" else 7 - self.full_rows // 2)
        self.text_dy = self.max_rows - self.full_rows - self.full_rows // 2 - 1
        self.row_start = [self.row_to_linear(y) for y in range(self.max_rows)]
        self.row_first = [self.first_x(y) for y in range(self.max_rows)]
        self.row_width = [self.width(y) for y in range(self.max_rows)]

    # --- geometry
    def width(self, y: int) -> int:
        return {"GA401": 33, "GU604": 39}.get(self.kind) or (1 + y // 2 if self.kind == "STRIX" else 34)

    def first_x(self, y: int) -> int:
        if self.kind == "GA401" and y < 5 and y % 2 == 0:
            return 1
        if self.kind == "GU604" and y < 9 and y % 2 == 0:
            return 1
        return math.ceil(max(0, y - self.full_rows) / 2)

    def pitch(self, y: int) -> int:
        if self.kind == "GA401":
            if y in (0, 2, 4):
                return 33
            if y in (1, 3):
                return 35
            return 36 - y // 2
        if self.kind == "GU604":
            if y < 10:
                return 38 if y % 2 == 0 else 39
        return self.width(y) - self.first_x(y)

    def row_to_linear(self, y: int) -> int:
        return self.led_start + sum(self.pitch(i) for i in range(y))

    # --- primitives
    def set_led_linear(self, address: int, value: int):
        if 0 <= address < self.led_count:
            self.buf[address] = value

    def set_led_planar(self, x: int, y: int, value: int):
        if not 0 <= y < self.max_rows:
            return
        if self.row_first[y] <= x < self.row_width[y]:
            self.set_led_linear(self.row_start[y] - self.row_first[y] + x, value)

    @staticmethod
    def planar(x: int, y: int, dx: int, dy: int) -> tuple[int, int]:
        ddx, ddy = x + dx, y - dy
        pl_x, pl_y = idiv(ddx - ddy, 2), ddx + ddy
        if ddx - ddy == -1:
            pl_x = -1
        return pl_x, pl_y

    def set_led_diagonal(self, x: int, y: int, value: int, dx: int = 0, dy: int = 0):
        px_, py_ = self.planar(x, y, dx, dy)
        self.set_led_planar(px_, py_, value)

    def clear(self):
        self.buf = bytearray(self.led_count)

    def led_snapshot(self) -> list[list[int]]:
        """[x][y] LED values (for the preview)."""
        led = [[0] * self.max_rows for _ in range(self.max_columns)]
        for y in range(self.max_rows):
            address = self.row_start[y] - self.row_first[y]
            for x in range(self.row_first[y], min(self.row_width[y], self.max_columns)):
                if 0 <= address + x < self.led_count:
                    led[x][y] = self.buf[address + x]
        return led

    # --- frames
    def clear_frames(self):
        self.frames.clear()
        self.frame_index = 0

    def add_frame(self):
        self.frames.append(bytearray(self.buf))

    def next_frame(self):
        if not self.frames:
            return
        if self.frame_index >= len(self.frames):
            self.frame_index = 0
        self.buf = bytearray(self.frames[self.frame_index])
        self.frame_index += 1

    # --- packets for the current buffer (Present)
    def present_packets(self) -> list[bytes]:
        pkts, page = [], 0
        while page * self.update_page < self.led_count:
            start = page * self.update_page
            end = min(self.led_count, (page + 1) * self.update_page)
            pkts.append(page_cmd(start, bytes(self.buf[start:end])))
            page += 1
        pkts.append(FLUSH)
        return pkts

    # --- pictures
    def _led_from(self, img: QImage, put: Callable[[int, int, int], None], contrast: int, gamma: int, only_even=False):
        for y in range(img.height()):
            for x in range(img.width()):
                if only_even and x % 2 != y % 2:
                    continue
                c = img.pixelColor(x, y)
                color = min(idiv((c.red() + c.green() + c.blue() + gamma) * contrast, 300), 255)
                if color > 20:
                    put(x, y, color)

    @staticmethod
    def _render(image: QImage, w: int, h: int, rect: QRectF, quality: int) -> QImage:
        bmp = QImage(w, h, QImage.Format_ARGB32)
        bmp.fill(Qt.transparent)
        p = QPainter(bmp)
        p.setRenderHint(QPainter.SmoothPixmapTransform, quality != NEAREST)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.drawImage(rect, image)
        p.end()
        return bmp

    def generate_frame(self, image: QImage, zoom=100, pan_x=0, pan_y=0, quality=0, contrast=100, gamma=0):
        """Planar ("Straight") picture."""
        width = self.max_columns // 2 * 6
        height = self.max_rows
        target_w = self.max_columns * 2
        scale = min(width / image.width(), height / image.height()) * zoom / 100
        sw, sh = image.width() * scale, image.height() * scale
        rect = QRectF(round(target_w - (sw + pan_x) * target_w / width), -pan_y, round(sw * target_w / width), sh)
        bmp = self._render(image, target_w, height, rect, quality)
        self.clear()
        self._led_from(bmp, lambda x, y, v: self.set_led_planar(x // 2, y, v), contrast, gamma, only_even=True)

    def generate_frame_diagonal(self, image: QImage, zoom=100, pan_x=0, pan_y=0, quality=0, contrast=100, gamma=0):
        width = self.max_rows + self.full_rows
        height = self.max_columns + self.full_rows
        if idiv(image.height(), image.width()) > idiv(height, width):
            height = self.max_columns
        scale = min(width / image.width(), height / image.height()) * zoom / 100
        sw, sh = image.width() * scale, image.height() * scale
        bmp = self._render(image, width, height, QRectF((width - sw) / 2, height - sh, sw, sh), quality)
        self.clear()
        dx, dy = -pan_x, height + pan_y
        self._led_from(bmp, lambda x, y, v: self.set_led_diagonal(x, y, v, dx, dy - self.full_rows // 2 - 1),
                       contrast, gamma)

    def generate_picture_frame(self, image: QImage, x: int, y: int):
        c = self.cfg
        fn = self.generate_frame if int(c.get("matrix_rotation", 0)) == PLANAR else self.generate_frame_diagonal
        fn(image, int(c.get("matrix_zoom", 100)), x, y, int(c.get("matrix_quality", 0)),
           int(c.get("matrix_contrast", 100)), int(c.get("matrix_gamma", 0)))

    # --- text
    def text_font(self, name: str, size: float) -> QFont:
        f = QFont()
        fam = default_font_family()
        if not name:
            if fam:
                f.setFamily(fam)
                f.setPixelSize(max(1, round(size)))
                return f
            f.setFamilies(["Consolas", "DejaVu Sans Mono", "monospace"])
            f.setBold(True)
            f.setPixelSize(max(1, round(size)))
            return f
        f.setFamily(name)
        probe = QFont(f)
        probe.setPixelSize(100)
        ascent = QFontMetricsF(probe).ascent() or 100.0
        f.setPixelSize(max(1, round(size * 1.1 * 100 / ascent)))     # normalise ascent to the default font
        return f

    def draw_text_bitmap(self, text: str | None, font_name: str, size: float, bottom: float) -> QImage | None:
        height = self.max_rows - self.full_rows
        if not text:
            return None
        font = self.text_font(font_name, size)
        font.setStyleStrategy(QFont.NoAntialias)            # TextRenderingHint.SingleBitPerPixel
        width = math.ceil(QFontMetricsF(font).horizontalAdvance(text)) + 1
        bmp = QImage(width, height, QImage.Format_RGB32)
        bmp.fill(QColor(0, 0, 0))
        p = QPainter(bmp)
        p.setFont(font)
        p.setPen(QColor(255, 255, 255))
        p.drawText(QRectF(0, height - size * 1.25 - bottom, width + 8, height * 2),
                   int(Qt.AlignLeft | Qt.AlignTop), text)
        p.end()
        return bmp

    @staticmethod
    def text_prefix(line: int) -> str:
        return "matrix_text2" if line == 2 else "matrix_text"

    def _draw_text_line(self, line: int) -> QImage | None:
        c = self.cfg
        pre = self.text_prefix(line)
        size = min(max(int(c.get(pre + "_size", 15)), 8), 30)
        font = TEXT_FONTS[min(max(int(c.get(pre + "_font", 0)), 0), len(TEXT_FONTS) - 1)]
        bottom = 0
        text2 = c.get("matrix_text2", "") or ""
        if line == 1 and text2:
            bottom = int(c.get("matrix_text2_size", 15))
        return self.draw_text_bitmap(c.get(pre, "" if line == 2 else "Hello!"), font, size, bottom)

    @staticmethod
    def grid(img: QImage) -> list[list[int]]:
        return [[(lambda c: (c.red() + c.green() + c.blue()) // 3)(img.pixelColor(x, y)) for y in range(img.height())]
                for x in range(img.width())]

    def text_pixels(self, img: QImage | None) -> tuple[list[Pixel], int]:
        if img is None:
            return [], 0
        g = self.grid(img)
        return ([(x, y, g[x][y]) for y in range(img.height()) for x in range(img.width()) if g[x][y] > 20],
                img.width())

    def _flip(self, *lines: list[Pixel]):
        if not self.cfg.get("matrix_flip"):
            return
        allp = [p for line in lines for p in line]
        if not allp:
            return
        sx = min(p[0] for p in allp) + max(p[0] for p in allp)
        sy = min(p[1] for p in allp) + max(p[1] for p in allp)
        for lit in lines:
            for i, (x, y, v) in enumerate(lit):
                lit[i] = (sx - x, sy - y, v)

    def text_offset(self, line: int) -> tuple[int, int]:
        pre = self.text_prefix(line)
        return int(self.cfg.get(pre + "_x", 0)), int(self.cfg.get(pre + "_y", 0))

    def plot_text(self, lit: list[Pixel], delta_x: int, off_x: int, off_y: int):
        for x, y, v in lit:
            px_, py_ = self.planar(x, y, delta_x, self.text_dy)
            self.set_led_planar(px_ + off_x, py_ + off_y, v)

    def present_text(self, drag_line=0, drag_x=0, drag_y=0):
        """Static text (and the live preview while dragging). Draws into the buffer; caller sends it."""
        x1, y1 = self.text_offset(1)
        x2, y2 = self.text_offset(2)
        if drag_line == 1:
            x1, y1 = drag_x, drag_y
        if drag_line == 2:
            x2, y2 = drag_x, drag_y
        lit1, _ = self.text_pixels(self._draw_text_line(1))
        lit2, _ = self.text_pixels(self._draw_text_line(2))
        self._flip(lit1, lit2)
        self.clear()
        self.plot_text(lit1, self.text_dx, x1, y1)
        self.plot_text(lit2, self.text_dx, x2, y2)

    def set_text(self) -> bool:
        """Running text: build the scroll frames. True if there are frames to animate."""
        index = self.frame_index
        self.clear_frames()
        if not self.cfg.get("matrix_text_running"):
            self.present_text()
            return False
        x1, y1 = self.text_offset(1)
        x2, y2 = self.text_offset(2)
        lit1, w1 = self.text_pixels(self._draw_text_line(1))
        lit2, w2 = self.text_pixels(self._draw_text_line(2))
        if not lit1 and not lit2:
            self.clear()
            return False
        self._flip(lit1, lit2)
        tw = max(w1, w2)
        pad = max(abs(y1) + 2 * abs(x1), abs(y2) + 2 * abs(x2))
        for shift in range(-pad, self.max_rows + tw + self.full_rows // 2 + 6 + pad + 1):
            self.clear()
            self.plot_text(lit1, 5 + self.max_rows - shift, x1, y1)
            self.plot_text(lit2, 5 + self.max_rows - shift, x2, y2)
            self.add_frame()
        if self.cfg.get("matrix_flip"):
            self.frames.reverse()
        self.frame_index = index % len(self.frames)
        return True

    def hit_test_text(self, pl_x: int, pl_y: int) -> int:
        lit1, _ = self.text_pixels(self._draw_text_line(1))
        lit2, _ = self.text_pixels(self._draw_text_line(2))
        self._flip(lit1, lit2)

        def dist(line):
            ox, oy = self.text_offset(line)
            best = None
            for x, y, _v in lit2 if line == 2 else lit1:
                tx, ty = self.planar(x, y, self.text_dx, self.text_dy)
                d = (pl_x - tx - ox) ** 2 + (pl_y - ty - oy) ** 2
                best = d if best is None or d < best else best
            return best if best is not None else 1 << 62
        return 2 if dist(2) < dist(1) else 1

    # --- clock
    def _clock_bitmap(self, text: str, size: float, bottom: float) -> QImage | None:
        if default_font_family():
            return self.draw_text_bitmap(text, "", size, bottom)
        return (self.draw_text_bitmap(text, "", 13, bottom - 2.5) if size > 12
                else self.draw_text_bitmap(text, "", 10, bottom - 2.2))

    def _clock_pixels(self, text: str, size: float, bottom: float) -> list[Pixel]:
        return self.text_pixels(self._clock_bitmap(text, size, bottom))[0]

    def _battery_bitmap(self, size: float, bottom: float) -> QImage | None:
        charge = max(0, int(self.battery()))
        label = self._clock_bitmap(str(charge), size, bottom)
        if label is None:
            return None
        g = self.grid(label)
        min_y, max_y = label.height(), 0
        for y in range(label.height()):
            for x in range(label.width()):
                if g[x][y] > 20:
                    min_y, max_y = min(min_y, y), max(max_y, y)
        if max_y <= min_y:
            return label
        top, h = min_y - 1, max_y - min_y + 2
        w = 2 * h
        bmp = QImage(w + 8 + label.width(), label.height(), QImage.Format_RGB32)
        bmp.fill(QColor(0, 0, 0))
        p = QPainter(bmp)
        p.setPen(QColor(255, 255, 255))
        p.setBrush(Qt.NoBrush)
        p.drawRect(2, top, w, h)
        p.fillRect(w + 3, top + h // 2 - 1, 2, 3, QColor(255, 255, 255))
        fill = idiv((w - 3) * charge, 100)
        if fill > 0:
            p.fillRect(4, top + 2, fill, h - 3, QColor(255, 255, 255))
        p.drawImage(w + 8, 0, label)
        p.end()
        return bmp

    def present_clock(self, off_x: int | None = None, off_y: int | None = None, now: _dt.datetime | None = None):
        c = self.cfg
        off_x = int(c.get("matrix_clock_x", 0)) if off_x is None else off_x
        off_y = int(c.get("matrix_clock_y", 0)) if off_y is None else off_y
        now = now or _dt.datetime.now()
        tfmt = c.get("matrix_time", "HH:mm") or "HH:mm"
        dfmt = c.get("matrix_date", "yy.MM.dd") or "yy.MM.dd"
        if now.second % 2 != 0:
            tfmt = tfmt.replace(":", "  " if default_font_family() else " ")
        time_s, date_s = dotnet_format(now, tfmt), dotnet_format(now, dfmt)
        battery = bool(c.get("matrix_clock_battery"))
        lit: list[Pixel] = []
        if self.kind == "STRIX":
            lit += self.text_pixels(self._battery_bitmap(15, 1))[0] if battery else self._clock_pixels(time_s, 15, 1)
        else:
            lit += self._clock_pixels(time_s, 15, 6)
            lit += self.text_pixels(self._battery_bitmap(11.5, 0))[0] if battery else self._clock_pixels(date_s, 11.5, 0)
        self._flip(lit)
        self.clear()
        self.plot_text(lit, self.text_dx, off_x, off_y)

    # --- audio
    def draw_bar(self, pos: int, h: float):
        (self.draw_bar_diagonal if self.kind == "STRIX" else self.draw_bar_planar)(pos, h)

    def draw_bar_planar(self, pos: int, h: float):
        dx, dy = pos * 2, 20
        for y in range(math.ceil(h - (h % 2))):
            for x in range(2 - (y % 2)):
                self.set_led_planar(x + dx, dy + y, int(h * 255 / 30) & 0xFF)
                self.set_led_planar(x + dx, dy - y, 255)

    def draw_bar_diagonal(self, pos: int, h: float):
        dx, dy = pos * 2, 0
        for y in range(math.ceil(h / 2)):
            for x in range(2):
                self.set_led_diagonal(x + dx, dy - y, int(h * 255 / 30) & 0xFF, 13, 1 - self.full_rows // 2)

    def draw_spectrogram_row(self, slice_: int, bands: list[int]):
        if self.kind == "STRIX":
            for i, b in enumerate(bands):
                for y in range(2):
                    for x in range(2):
                        self.set_led_diagonal((len(bands) - i) * 2 + x, slice_ * 2 + y, b, 10, -(self.full_rows // 2))
            return
        edge = (self.full_rows - 1) // 2
        ln = min(self.max_rows - 1 - edge, 2 * (self.max_columns - 1) + edge) - edge + 1
        count = min(len(bands), ln // 2)
        last = min(self.max_rows - 1 - edge + slice_, 2 * self.max_columns - 1 + edge - slice_)
        for x in range(abs(edge - slice_), last + 1):
            i = min(max((edge + ln - 1 - x) * count // ln, 0), count - 1)
            self.set_led_diagonal(x, -slice_, bands[i], 0, -edge)


# ------------------------------------------------------------------ transport
def find_device() -> hid.Device | None:
    """193B with report 0x5E and a >= 640 byte feature report (WindowsUsbProvider's maxFeatureReportLength)."""
    return hid.find(hid.ASUS_VID, [0x193B], report_id=0x5E, min_feature_len=PACKET_LEN)


class AnimeTransport:
    """Writes to the panel. Frames go to asusd's `Write` when its signature is "(ays)" (data, AnimeType);
    everything else, and frames when that is unavailable, is the 0x5E hidraw protocol."""

    def __init__(self, anime: asusd.Anime, matrix: AnimeMatrix):
        self.anime, self.matrix = anime, matrix
        self.dev = None
        try:
            self.dev = find_device()
        except Exception:  # noqa: BLE001
            log.exception("anime detect")
        self.write_sig = self._write_signature()

    def _write_signature(self) -> str | None:
        if not self.anime.path:
            return None
        try:
            xml = asusd._iface(self.anime.path, "org.freedesktop.DBus.Introspectable").Introspect()
            m = re.search(r'<interface name="xyz\.ljones\.Anime">.*?<method name="Write">(.*?)</method>', xml, re.S)
            if m:
                sig = re.search(r'type="([^"]+)"', m.group(1))
                return sig.group(1) if sig else None
        except Exception:  # noqa: BLE001
            return None
        return None

    @property
    def present(self) -> bool:
        return self.dev is not None or self.write_sig is not None

    def send(self, data: bytes):
        if self.dev is None:
            return
        self.dev.set_feature(data, pad=False)

    def wake_up(self):
        self.send(WAKE_UP)

    def set_brightness(self, mode: int):
        if self.dev:
            self.send(brightness_cmd(mode))
        else:
            self._prop("Brightness", mode)

    def set_display(self, on: bool):
        if self.dev:
            self.send(display_cmd(on))
        else:
            self._prop("EnableDisplay", on)

    def set_builtin(self, on: bool, value: int | None = None):
        if self.dev:
            self.send(builtin_enable_cmd(on))
            if value is not None:
                self.send(builtin_anim_cmd(value))
        else:
            self._prop("BuiltinsEnabled", on)

    def _prop(self, name: str, value):
        try:
            self.anime.set(name, value)
        except asusd.AsusdError as e:
            log.warning("anime %s: %s", name, e)

    def present_buffer(self):
        m = self.matrix
        if not m.display_on:
            return
        if self.write_sig == "(ays)":
            try:
                import dbus
                n = {"GA401": 1254, "STRIX": 810}.get(m.kind, 1881)
                data = bytes(m.buf).ljust(n, b"\0")[:n]
                kind = m.strix_type if m.kind == "STRIX" else m.kind
                self.anime.call("Write", dbus.Struct((dbus.Array([dbus.Byte(b) for b in data], signature="y"),
                                                      dbus.String(kind)), signature="ays"))
                return
            except asusd.AsusdError as e:
                log.warning("anime asusd Write: %s", e)
        if self.dev:
            for pkt in m.present_packets():
                self.send(pkt)
