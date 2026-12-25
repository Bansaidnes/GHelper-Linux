"""Quick actions shared by hotkeys, the tray and the CLI (no Qt)."""
from __future__ import annotations

import threading

from . import osd
from .backend import asusd, display
from .backend import sensors


BACKLIGHT_NAMES = ["Off", "Low", "Mid", "Max"]       # Strings.BacklightOff/Low/Mid/Max


def _on_battery() -> bool:
    return sensors.on_battery()


def cycle_aura(ctl, delta: int = 1) -> str:
    """Settings.CycleAuraMode: next/previous mode of the modes the keyboard really has (ctl.aura.modes())."""
    if not ctl.aura.path:
        raise asusd.AsusdError("No Aura keyboard")
    modes = list(ctl.aura.modes())
    if not modes:
        raise asusd.AsusdError("No Aura modes")
    cur = ctl.aura.mode()
    nxt = modes[(modes.index(cur) + delta) % len(modes)] if cur in modes else modes[0]
    ctl.aura.store(aura_mode=nxt)
    ctl.aura.apply()
    return ctl.aura.modes().get(nxt, str(nxt))


def set_backlight(ctl, delta: int) -> int:
    """InputDispatcher.SetBacklight: step the keyboard brightness, remembered for the current power source
    (kbd_brightness_ac / kbd_brightness_battery, the same keys the Extra backlight slider uses)."""
    if not ctl.aura.path:
        raise asusd.AsusdError("No keyboard backlight")
    key = "kbd_brightness_battery" if _on_battery() else "kbd_brightness_ac"
    cur = ctl.cfg.get(key)
    if cur is None:
        cur = ctl.aura.brightness() or 0
    top = max(1, int(ctl.aura.max_brightness()))
    new = max(0, min(top, int(cur) + delta))
    ctl.cfg[key] = new
    ctl.save()
    ctl.set_kbd_brightness(new)
    osd.show(f"Keyboard: {BACKLIGHT_NAMES[min(new, 3)]}", "input-keyboard")
    return new


def screenpad(ctl, delta: int):
    from .backend import screenpad as sp
    v = sp.screenpad_step(ctl.cfg, delta)
    ctl.save()
    osd.show(f"Screen Pad {'Off' if v < 0 else str(v) + '%'}", "video-display")


def fnlock(ctl):
    """ToggleFnLock."""
    from .backend import toggles
    cur = toggles.fnlock_get(ctl.model.is_inverted_fn_lock)     # the keyboard's own state: other tools change it too
    on = not bool(ctl.cfg.get("fn_lock") if cur is None else cur)
    toggles.fnlock_set(on, ctl.model.is_inverted_fn_lock)
    ctl.cfg["fn_lock"] = int(on)
    ctl.save()
    osd.show("FN-Lock On" if on else "FN-Lock Off", "input-keyboard")


def gpu_toggle_target(ctl) -> str:
    """Toggle Eco / Standard. Ultimate goes to Standard: Eco isn't possible while the NVIDIA GPU drives the panel."""
    return "standard" if ctl.gpu_mode() in ("eco", "ultimate") else "eco"


def custom(command: str):
    """CustomKey/RunKeyCommand: one to four key codes (hex Windows virtual-key codes like upstream, or names like
    ctrl+alt+t) are sent as a key press; anything else is launched as a command."""
    from .backend import input as inp
    from .backend import toggles
    combo = inp.parse_combo(command)
    if combo:
        inp.send_keys(combo)
    elif command.strip():
        toggles.launch(command)


def run(ctl, action: str):
    from .backend import toggles
    from .hotkeys import normalize
    action = normalize(action)
    if action.startswith("custom:"):
        custom(action[7:])
        return
    if action == "mode":
        ctl.cycle_mode(notify=osd.show)
    elif action == "aura":
        osd.show(cycle_aura(ctl), "input-keyboard")
    elif action == "screen":
        d = display.internal()
        if d:
            low, high = display.low_high(d["rates"], ctl.cfg)       # honors min_rate / max_rate, like set_refresh
            which = "low" if d["current"] == high else "high"
            ctl.set_refresh(which, _on_battery())
            osd.show(f"{low if which == 'low' else high}Hz", "video-display")
    elif action == "gpu":
        target = gpu_toggle_target(ctl)
        on_bat = _on_battery()

        def switch():               # off the hotkey's thread: the firmware path can take minutes
            from .backend import gpu_switch
            osd.show(gpu_switch.describe(gpu_switch.run(ctl, target, on_bat)), "video-display")
        threading.Thread(target=switch, daemon=True).start()
    elif action in ("kbd_up", "backlight_up"):
        set_backlight(ctl, 1)
    elif action in ("kbd_down", "backlight_down"):
        set_backlight(ctl, -1)
    elif action == "kbd_idle":
        ctl.kbd_idle()
    elif action == "kbd_wake":
        ctl.kbd_wake()
    elif action == "volume_down":
        toggles.volume("down")
    elif action == "volume_up":
        toggles.volume("up")
    elif action == "mute":
        toggles.volume("mute")
    elif action == "play":
        toggles.media_play_pause()
    elif action == "screenshot":
        toggles.screenshot()
    elif action == "lock":
        toggles.lock_screen()
    elif action == "screen_off":
        toggles.screen_off()
    elif action == "miniled":
        from .backend import screenpad as sp
        osd.show(sp.miniled_toggle(ctl.armoury), "video-display")
    elif action == "fnlock":
        fnlock(ctl)
    elif action in ("brightness_up", "brightness_down"):
        osd.show(f"{toggles.screen_brightness_step(10 if action.endswith('up') else -10)}%", "video-display")
    elif action == "visual":
        from . import desktop
        d = desktop.get()
        modes = d.visual_modes()
        if not modes:
            raise toggles.ToggleError("No visual modes on this desktop")
        try:
            cur = modes.index(d.visual_mode())
        except Exception:                       # noqa: BLE001
            cur = -1
        nxt = modes[(cur + 1) % len(modes)]
        d.set_visual_mode(nxt)
        osd.show(nxt, "video-display")
    elif action == "touchpad":
        on = toggles.touchpad_toggle()
        osd.show("Touchpad " + ("On" if on else "Off"), "input-touchpad")
    elif action == "touchscreen":
        on = toggles.touchscreen_toggle()
        osd.show("Touchscreen " + ("On" if on else "Off"), "input-touchscreen")
    elif action == "micmute":
        muted = toggles.mic_toggle()
        osd.show("Muted" if muted else "Unmuted", "microphone-sensitivity-muted" if muted else "audio-input-microphone")
    elif action == "calculator":
        toggles.calculator()
    elif action == "screenpad_up":
        screenpad(ctl, 10)
    elif action == "screenpad_down":
        screenpad(ctl, -10)
    elif action in ("controller", "ally_fps"):
        if not ctl.model.is_ally:
            raise ValueError("Controller actions are for the ROG Ally only")
        from .services import ally
        c = ally.control(ctl)
        if action == "controller":
            c.toggle_mode_hotkey()
            osd.show(c.mode_text(), "input-gaming")
        else:
            c.toggle_fps()
            osd.show(f"FPS Limit {c.fps_text()}", "video-display")
    elif action == "matrix_brightness":
        from .services.matrix import BRIGHTNESS, control
        c = control(ctl)
        if c.matrix is None and c.slash is None:
            osd.show("No AniMe Matrix or Slash on this laptop", "input-keyboard")
            return
        lvl = c.cycle_brightness(1) if c.brightness < 3 else c.cycle_brightness(-3)    # Off, Dim, Medium, Bright, Off...
        osd.show(f"{'Slash' if c.slash is not None else 'AniMe Matrix'}: {BRIGHTNESS[lvl]}", "input-keyboard")
    elif action == "camera":
        on = toggles.camera_toggle()
        osd.show("Camera " + ("On" if on else "Off"), "camera-web")
    else:
        raise ValueError(f"unknown action {action}")


def run_ops(ctl, ops: list) -> list[str]:
    """CLI operations [(kind, value)], run in the tray app when it is running (so its config stays current)."""
    out = []
    for kind, val in ops:
        if kind == "mode":
            if val in ("next", "prev"):
                ctl.cycle_mode(reverse=val == "prev", notify=osd.show)
            else:
                from .backend import power
                if not power.exists(ctl.cfg, val):
                    raise ValueError(f"unknown mode {val!r} (have: {', '.join(ctl.modes())})")
                ctl.set_mode(val, notify=osd.show)
        elif kind == "gpu":
            from .backend import gpu_switch
            res = gpu_switch.run(ctl, val, _on_battery())
            if res.error:
                raise RuntimeError(res.error)
            osd.show(gpu_switch.describe(res), "video-display")
            out.append(f"GPU {val}: {res.skipped or res.action}")
        elif kind == "refresh":
            if val == "toggle":
                run(ctl, "screen")
            else:
                ctl.set_refresh(val, _on_battery())
        elif kind == "kbd":
            run(ctl, f"kbd_{val}")
    return out
