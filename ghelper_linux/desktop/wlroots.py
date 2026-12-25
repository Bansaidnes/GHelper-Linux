"""wlroots compositors (Sway, Hyprland, river, labwc, ...): wlr-randr / hyprctl."""
from __future__ import annotations

import json
import os
import re

from ..backend.display import DisplayError
from .base import Desktop, pick_panel, run, which


def parse_wlr_randr(text: str, hint: str | None = None) -> dict | None:
    """Panel info from `wlr-randr --json`."""
    try:
        outs = json.loads(text)
    except ValueError as e:
        raise DisplayError(f"wlr-randr: bad JSON: {e}") from e
    by_name = {o.get("name", ""): o for o in outs if isinstance(o, dict)}
    name = pick_panel(list(by_name), hint)
    if not name:
        return None
    o = by_name[name]
    modes = o.get("modes", [])
    cur = next((m for m in modes if m.get("current")), None)
    if not cur:
        return None
    w, h = cur["width"], cur["height"]
    rates = sorted({round(float(m["refresh"])) for m in modes if m["width"] == w and m["height"] == h})
    return {"name": name, "width": int(w), "height": int(h), "current": round(float(cur["refresh"])), "rates": rates,
            "modes": [(m["width"], m["height"], float(m["refresh"])) for m in modes]}


def parse_hyprctl(text: str, hint: str | None = None) -> dict | None:
    """Panel info from `hyprctl -j monitors` (availableModes like '2560x1600@240.00Hz')."""
    try:
        mons = json.loads(text)
    except ValueError as e:
        raise DisplayError(f"hyprctl: bad JSON: {e}") from e
    by_name = {m.get("name", ""): m for m in mons if isinstance(m, dict)}
    name = pick_panel(list(by_name), hint)
    if not name:
        return None
    m = by_name[name]
    w, h = int(m["width"]), int(m["height"])
    modes = []
    for s in m.get("availableModes", []):
        mm = re.fullmatch(r"(\d+)x(\d+)@([\d.]+)Hz", s)
        if mm:
            modes.append((int(mm.group(1)), int(mm.group(2)), float(mm.group(3))))
    rates = sorted({round(r) for mw, mh, r in modes if (mw, mh) == (w, h)}) or [round(float(m["refreshRate"]))]
    return {"name": name, "width": w, "height": h, "current": round(float(m["refreshRate"])), "rates": rates,
            "modes": modes, "x": m.get("x", 0), "y": m.get("y", 0), "scale": m.get("scale", 1),
            "transform": int(m.get("transform") or 0), "ten_bit": "2101010" in str(m.get("currentFormat", ""))}


class Wlroots(Desktop):
    name = "wlroots"

    def _hyprland(self) -> bool:
        return bool(os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")) and which("hyprctl")

    def _panel_info(self) -> dict | None:
        if self._hyprland():
            return parse_hyprctl(run(["hyprctl", "-j", "monitors"]), self.panel())
        return parse_wlr_randr(run(["wlr-randr", "--json"]), self.panel())

    @staticmethod
    def _hypr_monitor(info: dict, mode: str):
        """A monitor rule replaces the one in the config, so it carries the position, scale, rotation and 10-bit
        color along. Hyprland with a Lua config takes it through `eval`, with a classic config through `keyword`;
        each refuses the other's."""
        pos, scale = f"{info.get('x', 0)}x{info.get('y', 0)}", info.get("scale", 1)
        turn, ten = info.get("transform", 0), info.get("ten_bit")
        lua = (f'hl.monitor({{ output = "{info["name"]}", mode = "{mode}", position = "{pos}", scale = {scale}, '
               f'transform = {turn}{", bitdepth = 10" if ten else ""} }})')
        rule = f"{info['name']},{mode},{pos},{scale}" + (f",transform,{turn}" if turn else "") + \
               (",bitdepth,10" if ten else "")
        why = ""
        for argv in (["hyprctl", "eval", lua], ["hyprctl", "keyword", "monitor", rule]):
            try:
                out = run(argv).strip()
            except DisplayError as e:
                out = str(e)
            if not out or out.startswith("ok"):
                return
            why = out
        raise DisplayError(why)

    def _apply_rate(self, info: dict, hz: int):
        w, h = info["width"], info["height"]
        exact = [r for mw, mh, r in info.get("modes", []) if (mw, mh) == (w, h) and round(r) == hz]
        rate = min(exact, key=lambda r: abs(r - hz)) if exact else hz
        if self._hyprland():
            self._hypr_monitor(info, f"{w}x{h}@{rate:.2f}")
        else:
            run(["wlr-randr", "--output", info["name"], "--mode", f"{w}x{h}@{rate:.3f}Hz"])
