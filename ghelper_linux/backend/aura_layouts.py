"""Per-key layout logic from G-Helper app/Peripherals/Keyboard/AuraKeyboardLayouts.cs (laptop part):
model -> layout, ISO conversion, 4-zone assignment, LampArray lamp mapping. Data in aura_layouts_data.py."""
from __future__ import annotations

import locale
import os

from .aura_layouts_data import (CULTURE_LAYOUTS, ISO_LAPTOPS, LAPTOP_LAYOUTS, LED_IDS, REGIONAL_LEGENDS, ROWS,
                                USAGE_NAMES, K)

LAMP_ROW_SPREAD_UM = 10000
LAMP_PITCH_UM = 19000
WIDE_KEYS = {0x28, 0x2A, 0x2B, 0x2C, 0x31, 0x39, 0xE0, 0xE1, 0xE5}
NONE = 1 << 31          # int.MaxValue: a grid cell with no LED


def laptop_names() -> list[str]:
    return sorted({lay for _m, lay in LAPTOP_LAYOUTS} | {"Strix15"})


def layout_for_model(model) -> str:
    return next((lay for m, lay in LAPTOP_LAYOUTS if model.has(m)), "Strix15")


def laptop(model, name: str | None = None, iso: bool = False) -> tuple[list[list[K]], list[int]]:
    """AuraKeyboardLayouts.Laptop: (rows, led ids). A configured name wins and is used as is."""
    if name is not None and name in ROWS:
        return ROWS[name], LED_IDS[name]
    name = layout_for_model(model)
    rows, ids = ROWS[name], LED_IDS[name]
    if not iso or name not in ISO_LAPTOPS:
        return rows, ids
    out = []
    for row in rows:
        r = []
        for d in row:
            if d.name == "\\":
                r.append(d._replace(name="#"))
            elif d.name == "Shift":
                r += [d._replace(width=d.width - 1), K("<")]
            else:
                r.append(d)
        out.append(r)
    ids2 = []
    for i in ids:
        ids2 += [105, 106] if i == 105 else [i]
    return out, ids2


def row_width(row: list[K]) -> float:
    return sum(k.gap + k.width for k in row)


def zones(rows: list[list[K]]) -> list[int]:
    """AuraKeyboardLayouts.Zones: 4 keyboard zones by x position, lightbar cells 4..7."""
    width = max(row_width(r) for r in rows)
    out = []
    for row in rows:
        x = 0.0
        for i, k in enumerate(row):
            x += k.gap
            if k.name == "Lightbar":
                out.append(4 + i * 4 // len(row))
            else:
                out.append(min(3, max(0, int(4 * (x + k.width / 2) / width))))
            x += k.width
    return out


def usage_name(usage: int) -> str:
    if 0x04 <= usage <= 0x1D:
        return chr(ord("A") + usage - 0x04)
    if 0x1E <= usage <= 0x26:
        return chr(ord("1") + usage - 0x1E)
    if usage == 0x27:
        return "0"
    if 0x3A <= usage <= 0x45:
        return f"F{usage - 0x39}"
    if 0x59 <= usage <= 0x61:
        return f"Num {usage - 0x58}"
    return USAGE_NAMES.get(usage, "")


def map_lamps(rows: list[list[K]], lamps: list[tuple[int, int, int, int]]):
    """AuraKeyboardLayouts.MapLamps: place LampArray lamps (x, y, usage, purpose) on a known layout.
    Returns (rows, targets) or None."""
    n = len(lamps)
    def is_key(i): return bool(lamps[i][3] & 0x01)
    def is_logo(i): return not is_key(i) and bool(lamps[i][3] & 0x04)
    by_name: dict[str, list[int]] = {}
    for i in range(n):
        if is_key(i) and usage_name(lamps[i][2]):
            by_name.setdefault(usage_name(lamps[i][2]), []).append(i)
    if "\\" in by_name and "#" not in by_name:
        by_name["#"] = by_name["\\"]
    kbd = sorted((i for i in range(n) if is_key(i)), key=lambda i: lamps[i][0])
    if not kbd:
        return None
    key_rows: list[list[int]] = []
    for i in sorted((i for i in range(n) if is_key(i)), key=lambda i: lamps[i][1]):
        if not key_rows or lamps[i][1] - lamps[key_rows[-1][0]][1] > LAMP_ROW_SPREAD_UM:
            key_rows.append([])
        key_rows[-1].append(i)
    blanks = [sorted((i for i in r if lamps[i][2] == 0), key=lambda i: lamps[i][0]) for r in key_rows]
    key_top = lamps[key_rows[0][0]][1]
    mid = (min(lamp[0] for lamp in lamps) + max(lamp[0] for lamp in lamps)) / 2.0
    bars = [i for i in range(n) if not is_key(i) and not is_logo(i)]
    front = sorted((i for i in bars if lamps[i][1] >= key_top),
                   key=lambda i: (lamps[i][0], lamps[i][1] if lamps[i][0] < mid else -lamps[i][1]))
    rear = sorted((i for i in bars if lamps[i][1] < key_top),
                  key=lambda i: (lamps[i][0], -lamps[i][1] if lamps[i][0] < mid else lamps[i][1]))
    logo = [i for i in range(n) if is_logo(i)]
    width = max(row_width(r) for r in rows)
    out_rows: list[list[K]] = []
    targets: list[int] = []
    if rear:
        out_rows.append([K("", width / len(rear), 0, 0.5) for _ in rear])
    targets += rear
    table = []
    for r in rows:
        if front and all(d.name == "Lightbar" for d in r):
            table.append([r[0]._replace(width=sum(d.width for d in r) / len(front))] * len(front))
        else:
            table.append(list(r))
    first_width = row_width(table[0])
    table[0] = [d._replace(top=d.top + 0.15) for d in table[0]] + \
        [K("Logo", 1, width - first_width - len(logo) if k == 0 else 0, 0.5, 0.15) for k in range(len(logo))]
    logos = list(logo)
    zs = zones(table)
    row = bar = cell = 0
    bar_count = sum(1 for r in table for d in r if d.name == "Lightbar")
    for defs in table:
        queue = None
        if not all(d.name == "Lightbar" for d in defs):
            queue = blanks[row] if row < len(blanks) else None
            row += 1
        for d in defs:
            zone = zs[cell]
            cell += 1
            if d.name == "Lightbar":
                targets.append(front[bar * len(front) // bar_count] if front else NONE)
                bar += 1
            elif d.name == "Logo":
                targets.append(logos.pop(0))
            elif not by_name:
                targets.append(kbd[zone * len(kbd) // 4])
            elif d.name in by_name:
                q = by_name[d.name]
                targets.append(q.pop(0) if len(q) > 1 else q[0])
            else:
                targets.append(queue.pop(0) if queue else NONE)
        out_rows.append(defs)
    return out_rows, targets


def from_lamps(lamps: list[tuple[int, int, int, int]]):
    """AuraKeyboardLayouts.FromLamps: a grid built from lamp positions alone."""
    groups: list[list[int]] = []
    for i in sorted(range(len(lamps)), key=lambda i: lamps[i][1]):
        if not groups or lamps[i][1] - lamps[groups[-1][0]][1] > LAMP_ROW_SPREAD_UM:
            groups.append([])
        groups[-1].append(i)
    groups = [sorted(g, key=lambda i: lamps[i][0]) for g in groups]
    deltas = sorted(d for g in groups for a, b in zip(g, g[1:]) if (d := lamps[b][0] - lamps[a][0]) > 0)
    pitch = deltas[len(deltas) // 2] if deltas else LAMP_PITCH_UM
    min_x = min(lamp[0] for lamp in lamps)
    rows, targets = [], []
    for g in groups:
        row, right = [], 0.0
        for k, idx in enumerate(g):
            lamp = lamps[idx]
            if len(g) < 2:
                width = 1.0
            else:
                other = lamps[g[k + 1 if k + 1 < len(g) else k - 1]][0]
                width = min(1.0, max(0.5, abs(other - lamp[0]) / pitch))
            if lamp[2] in WIDE_KEYS and len(g) > 1:
                prev = lamps[g[k - 1]][0] if k > 0 else 2 * lamp[0] - lamps[g[k + 1]][0]
                nxt = lamps[g[k + 1]][0] if k + 1 < len(g) else 2 * lamp[0] - prev
                width = max(1.0, (nxt - prev) / pitch - 1)
            left = (lamp[0] - min_x) / pitch + 0.5 - width / 2
            gap = 0.0 if left - right < 0.1 else left - right
            row.append(K(usage_name(lamp[2]), width, gap))
            right += gap + width
            targets.append(idx)
        rows.append(row)
    return rows, targets


def short_label(name: str) -> str:
    if name.startswith("Num "):
        return name[4:]
    if name.startswith("Right "):
        return name[6:]
    return name


def culture_layout(lang: str | None = None) -> int:
    """CultureLayout from the locale (de_DE.UTF-8 -> 'de-DE' / 'de')."""
    if lang is None:
        lang = os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or \
            (locale.getlocale()[0] or "")
    tag = lang.split(".")[0].replace("_", "-")
    return CULTURE_LAYOUTS.get(tag, CULTURE_LAYOUTS.get(tag.split("-")[0], -1))


def legend(name: str, multi_layout: int) -> str:
    return REGIONAL_LEGENDS.get(multi_layout, {}).get(name) or short_label(name)
