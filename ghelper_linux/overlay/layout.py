"""Overlay geometry: HardwareOverlay.PerformPaint's column maths as a pure function (base units are 96 dpi)."""
from __future__ import annotations

from dataclasses import dataclass

from . import config

BASE_SCALE = 2.0              # fixed, like upstream: the size the overlay has at 200 % display scaling
FONT_SIZE, RPM_FONT_SIZE, LINE_H, LINE_GAP = 13.0, 8.5, 18, 1
PAD_X, PAD_Y, CORNER = 8, 4, 3
FPS_COL, LEFT_COL, LIGHT_LEFT_COL, CHART_COL = 52, 128, 64, 120
POW_GAP, POW_COL, COL_GAP = 4, 46, 8
USAGE_BAR_GAP, BAR_W, USAGE_NUM_GAP, USAGE_NUM_COL = 11, 5, 4, 30
NAME_COL, MEM_BAR_GAP, MEM_NUM_COL, CLOCK_COL = 90, 8, 54, 54
BAT_COL_GAP, BAT_COL, BAT_ICON_GAP, BAT_ICON_W, BAT_ICON_H, BAT_NUB_W, BAT_NUB_H = 8, 38, 2, 8, 15, 4, 2
USAGE_BAR_H, USAGE_BAR_NUDGE = 15, 1
MARGIN = 10                   # MarginFromEdge


def s(sc: float, v: float) -> int:
    return int(v * sc)


@dataclass
class Flags:
    fps: bool = True
    temp: bool = True
    fans: bool = True
    chart: bool = True
    power: bool = True
    usage: bool = False
    clocks: bool = False
    ram: bool = False
    names: bool = False
    inline: bool = False
    battery: bool = False       # battery block is shown (already combined with "on battery")

    @classmethod
    def from_config(cls, cfg: dict, mode: int, on_battery: bool) -> "Flags":
        b = config.battery_state(cfg, mode)
        return cls(*(config.block_shown(cfg, k, mode) for k in config.BLOCKS), battery=b == 1 or (b == -1 and on_battery))


@dataclass
class Layout:
    width: int
    height: int
    pad_x: int
    pad_y: int
    line_h: int
    row2_x: int
    row2_y: int
    inner_h: int
    fps_x: int
    fps_w: int
    chart_x: int
    chart_w: int
    name_x: int
    name_w: int
    left_x: int
    pow_x: int
    pow_w: int
    usage_num_x: int
    usage_num_w: int
    bar_x: int
    bar_w: int
    clock_x: int
    clock_w: int
    mem_num_x: int
    mem_num_w: int
    mem_bar_x: int
    bat_x: int
    bat_w: int
    bat_icon_x: int
    radius: int


def compute(f: Flags, sc: float) -> Layout:
    pad_x, pad_y, line_h, line_gap = s(sc, PAD_X), s(sc, PAD_Y), s(sc, LINE_H), s(sc, LINE_GAP)
    fps_w, chart_w, pow_w = s(sc, FPS_COL), s(sc, CHART_COL), s(sc, POW_COL)
    col_gap, pow_gap = s(sc, COL_GAP), s(sc, POW_GAP)
    inner_h = line_h if f.inline else line_h * 2 + line_gap
    name_w = s(sc, NAME_COL) if f.names else 0
    usage_num_w, bar_w, mem_num_w = s(sc, USAGE_NUM_COL), s(sc, BAR_W), s(sc, MEM_NUM_COL)
    clock_w, bat_w = s(sc, CLOCK_COL), s(sc, BAT_COL)

    cur = pad_x
    fps_x = cur
    if f.fps:
        cur += fps_w + col_gap
    chart_x = cur
    if f.chart and f.inline:
        cur += chart_w + col_gap
    name_x = cur
    if f.names:
        cur += name_w + col_gap
    left_x = cur
    cur += s(sc, LEFT_COL if f.temp and f.fans else LIGHT_LEFT_COL if f.temp or f.fans else 0)
    if f.chart and not f.inline:
        chart_x = cur
        cur += chart_w
    pow_x = cur
    if f.power:
        pow_x = cur + pow_gap
        cur = pow_x + pow_w
    usage_num_x = bar_x = cur
    if f.usage:
        usage_num_x = cur + s(sc, USAGE_BAR_GAP)
        bar_x = usage_num_x + usage_num_w + s(sc, USAGE_NUM_GAP)
        cur = bar_x + bar_w
    clock_x = cur
    if f.clocks:
        clock_x = cur + col_gap
        cur = clock_x + clock_w
    mem_num_x = mem_bar_x = cur
    if f.ram:
        mem_num_x = cur + s(sc, MEM_BAR_GAP)
        mem_bar_x = mem_num_x + mem_num_w + s(sc, USAGE_NUM_GAP)
        cur = mem_bar_x + bar_w
    bat_x = bat_icon_x = cur
    if f.battery:
        bat_x = cur + s(sc, BAT_COL_GAP)
        bat_icon_x = bat_x + bat_w + s(sc, BAT_ICON_GAP)
        cur = bat_icon_x + s(sc, BAT_ICON_W)
    row2_x = cur - name_x + col_gap if f.inline else 0
    row2_y = 0 if f.inline else line_h + line_gap
    return Layout(width=cur + row2_x + pad_x, height=pad_y * 2 + inner_h, pad_x=pad_x, pad_y=pad_y, line_h=line_h,
                  row2_x=row2_x, row2_y=row2_y, inner_h=inner_h, fps_x=fps_x, fps_w=fps_w, chart_x=chart_x,
                  chart_w=chart_w, name_x=name_x, name_w=name_w, left_x=left_x, pow_x=pow_x, pow_w=pow_w,
                  usage_num_x=usage_num_x, usage_num_w=usage_num_w, bar_x=bar_x, bar_w=bar_w, clock_x=clock_x,
                  clock_w=clock_w, mem_num_x=mem_num_x, mem_num_w=mem_num_w, mem_bar_x=mem_bar_x, bat_x=bat_x,
                  bat_w=bat_w, bat_icon_x=bat_icon_x, radius=s(sc, CORNER))


def position(anchor: int, off_x: int, off_y: int, screen: tuple[int, int, int, int], w: int, h: int) -> tuple[int, int]:
    """RestorePosition: anchor bit 0 = right edge, bit 1 = bottom edge, offsets from that edge; clamped 5 px inside.
    anchor < 0 (never moved) = top left with the default margin. screen = (x, y, width, height)."""
    sx, sy, sw, sh = screen
    if anchor < 0:
        anchor, off_x, off_y = 0, MARGIN, MARGIN
    x = sx + sw - w - off_x if anchor & 1 else sx + off_x
    y = sy + sh - h - off_y if anchor & 2 else sy + off_y
    m = 5
    return max(sx + m, min(x, sx + sw - w - m)), max(sy + m, min(y, sy + sh - h - m))
