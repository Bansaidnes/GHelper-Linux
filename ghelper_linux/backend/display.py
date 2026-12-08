"""Built-in screen refresh rate via kscreen-doctor (KDE Wayland). Overdrive is in asusd (panel_overdrive)."""
from __future__ import annotations

import re
import subprocess


class DisplayError(RuntimeError):
    pass


def _doctor(*args) -> str:
    try:
        r = subprocess.run(["kscreen-doctor", *args], capture_output=True, text=True, timeout=10)
    except FileNotFoundError as e:
        raise DisplayError("kscreen-doctor not found (KDE only)") from e
    if r.returncode:
        raise DisplayError(r.stderr.strip() or "kscreen-doctor failed")
    return re.sub(r"\x1b\[[0-9;]*m", "", r.stdout)


def internal() -> dict | None:
    """{'name','width','height','current','rates'} for the laptop panel (eDP)."""
    out = _doctor("-o")
    for block in out.split("Output:")[1:]:
        head = block.split()
        name = head[1] if len(head) > 1 else ""
        if not name.startswith("eDP"):
            continue
        modes = re.findall(r"(\d+):(\d+)x(\d+)@([\d.]+)(\*?)(!?)", block)
        cur = next((m for m in modes if m[4] == "*"), modes[0] if modes else None)
        if not cur:
            return None
        w, h = cur[1], cur[2]
        rates = sorted({round(float(m[3])) for m in modes if m[1] == w and m[2] == h})
        return {"name": name, "width": int(w), "height": int(h), "current": round(float(cur[3])), "rates": rates}
    return None


def available() -> tuple[bool, str]:
    try:
        return (internal() is not None, "No built-in display found")
    except DisplayError as e:
        return False, str(e)


def set_rate(hz: int):
    d = internal()
    if not d:
        raise DisplayError("No built-in display found")
    best = min(d["rates"], key=lambda r: abs(r - hz))
    _doctor(f"output.{d['name']}.mode.{d['width']}x{d['height']}@{best}")


# ---------------------------------------------------------------- Visual Mode (GameVisual counterpart)
# Plasma colour management: "sRGB" source = no gamut mapping (panel's full native gamut, vivid);
# "EDID" = map sRGB content to the panel's real primaries (accurate). Eyecare = accurate + Night Light.
VISUAL_MODES = ["Vivid", "sRGB", "Eyecare"]
EYECARE_K = 4500


def _kwin(group: str, key: str, value: str | None = None) -> str:
    if value is None:
        r = subprocess.run(["kreadconfig6", "--file", "kwinrc", "--group", group, "--key", key],
                           capture_output=True, text=True)
        return r.stdout.strip()
    subprocess.run(["kwriteconfig6", "--file", "kwinrc", "--group", group, "--key", key, value], check=True)
    return value


def _kwin_reconfigure():
    subprocess.run(["qdbus6", "org.kde.KWin", "/KWin", "reconfigure"], capture_output=True)


def visual_mode() -> str:
    out = _doctor("-o")
    src = next((l.split(":", 1)[1].strip() for l in out.splitlines()
                if "Color profile source" in l), "sRGB")
    night = _kwin("NightColor", "Active") == "true" and _kwin("NightColor", "Mode") == "Constant"
    if night:
        return "Eyecare"
    return "sRGB" if src == "EDID" else "Vivid"


def set_visual_mode(name: str):
    if name not in VISUAL_MODES:
        raise DisplayError(f"unknown visual mode {name}")
    d = internal()
    if not d:
        raise DisplayError("No built-in display found")
    _doctor(f"output.{d['name']}.colorProfileSource.{'sRGB' if name == 'Vivid' else 'EDID'}")
    if name == "Eyecare":
        _kwin("NightColor", "Active", "true")
        _kwin("NightColor", "Mode", "Constant")
        _kwin("NightColor", "NightTemperature", str(EYECARE_K))
    elif _kwin("NightColor", "Mode") == "Constant":
        _kwin("NightColor", "Active", "false")
    _kwin_reconfigure()


# ---------------------------------------------------------------- clamshell
def clamshell() -> bool:
    """Lid close does nothing while an external monitor is connected (KDE Power Management)."""
    r = subprocess.run(["kreadconfig6", "--file", "powerdevilrc", "--group", "AC", "--group", "SuspendAndShutdown",
                        "--key", "InhibitLidActionWhenExternalMonitorPresent", "--default", "true"],
                       capture_output=True, text=True)
    return r.stdout.strip() != "false"


def set_clamshell(on: bool):
    for prof in ("AC", "Battery", "LowBattery"):
        subprocess.run(["kwriteconfig6", "--file", "powerdevilrc", "--group", prof, "--group", "SuspendAndShutdown",
                        "--key", "InhibitLidActionWhenExternalMonitorPresent", "true" if on else "false"], check=True)
    subprocess.run(["qdbus6", "org.kde.Solid.PowerManagement", "/org/kde/Solid/PowerManagement",
                    "org.kde.Solid.PowerManagement.reparseConfiguration"], capture_output=True)
