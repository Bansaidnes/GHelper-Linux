"""Tray icon and tooltip logic (Settings.VisualiseIcon, RefreshSensors' tray text), without Qt so it can be tested."""
from __future__ import annotations


def effective_gpu_mode(real_gpu: str, mode_base: str, icon_mode: bool) -> str:
    """The icon follows the GPU mode, or (option "Tray icon follows performance mode") the performance mode:
    Silent -> eco, Turbo -> ultimate, anything else -> standard."""
    if not icon_mode:
        return real_gpu if real_gpu in ("eco", "ultimate") else "standard"
    return {"silent": "eco", "turbo": "ultimate"}.get(mode_base, "standard")


def icon_file(gpu: str, bw: bool = False, dark: bool = False) -> str:
    """Resource name of the tray icon. Colour icons per GPU mode; the B/W set only has eco and standard (Ultimate
    shares the standard glyph) and is light on a dark panel, dark on a light one."""
    if not bw:
        return {"eco": "eco.ico", "ultimate": "ultimate.ico"}.get(gpu, "standard.ico")
    shade = "light" if dark else "dark"
    return f"{shade}-{'eco' if gpu == 'eco' else 'standard'}.ico"


def tooltip(mode_name: str, gpu_mode: str | None, snap=None, fan_text=None) -> str:
    """'Balanced - GPU Standard', then CPU/GPU temperature and fan, then battery (RefreshSensors tray text)."""
    xg = bool(getattr(snap, "xg_mobile", False))
    head = mode_name + (" - XG Mobile" if xg else f" - GPU {gpu_mode.capitalize()}" if gpu_mode else "")
    lines = [head]
    if snap is not None:
        fan = fan_text or (lambda rpm: "-" if rpm is None else f"{rpm}RPM")
        cpu = f"CPU: {snap.cpu_temp}°C" if snap.cpu_temp is not None else "CPU"
        lines.append(f"{cpu}  Fan: {fan(snap.cpu_fan_rpm)}")
        if snap.gpu_temp and xg:
            lines.append(f"XG Mobile: {snap.gpu_temp}°C")
        elif snap.gpu_temp:
            label = "iGPU" if getattr(snap, "gpu_is_igpu", False) else "GPU"
            lines.append(f"{label}: {snap.gpu_temp}°C  Fan: {fan(snap.gpu_fan_rpm)}")
        if snap.has_battery and snap.battery_pct is not None:
            w = snap.battery_w
            rate = ""
            if w is not None and w > 0.1:
                rate = f", Charging: {round(w, 1)}W"
            elif w is not None and w < -0.1:
                rate = f", Discharging: {round(-w, 1)}W"
            lines.append(f"Battery: {snap.battery_pct}%{rate}")
    return "\n".join(lines)


def menu_spec(modes, mode_names, current_mode, gpu_modes, current_gpu, bw_icon, icon_mode, overlay, overlay_game_only):
    """Settings.SetContextMenu as data: (id, text, checked, enabled) rows; id 'sep' is a separator, 'head:*' a disabled
    title. GPU rows only for modes the laptop has (Ultimate only with a MUX: see ui/sections/gpu.gpu_modes)."""
    rows = [("head:perf", "Performance Mode", None, False)]
    rows += [(f"mode:{m}", mode_names[m], m == current_mode, True) for m in modes]
    rows.append(("sep", "", None, True))
    if gpu_modes:
        rows.append(("head:gpu", "GPU Mode", None, False))
        rows += [(f"gpu:{g}", g.capitalize(), g == current_gpu, True) for g in ("eco", "standard", "ultimate", "optimized")
                 if g in gpu_modes]
        rows.append(("sep", "", None, True))
    rows += [("bw_icon", "B/W tray icon", bool(bw_icon), True),
             ("icon_mode", "Tray icon follows performance mode", bool(icon_mode), True), ("sep", "", None, True),
             ("overlay", "Overlay", bool(overlay), True),
             ("overlay_game", "Overlay only in games", bool(overlay_game_only), bool(overlay)), ("sep", "", None, True),
             ("open", "Open G-Helper", None, True), ("quit", "Quit", None, True)]
    return rows
