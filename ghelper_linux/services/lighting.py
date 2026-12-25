"""Lighting service: the parts of G-Helper app/USB/Aura.cs that run in the background.

* Software Aura modes: Heatmap (CPU temperature, every 2 s), Battery (every 30 s), GPU Mode (on GPU mode
  change), Audio Spectrum / Audio Pulse (system audio, 20 updates/s), Ambient (screen colours; X11 only),
  Gradient, Zone Test and Custom (applied once).
* Aura.ApplyPower on charger plug/unplug (per-zone "Battery" boxes), Aura re-apply after resume.
* Lid closed: backlight off, restored on open (Settings.cs lid handling).
* Ambient light sensor keyboard brightness (app/Input/AmbientLight.cs).
* Duo keyboards: mic-mute LED follows the default source's mute state.
"""
from __future__ import annotations

import logging
import time

from PySide6.QtCore import QTimer

from ..backend import aura_proto as P
from ..backend import leds
from ..backend.aura import AsusdBackend, Lighting, lighting
from . import Service, register

log = logging.getLogger("ghelper")


def grab_screen_zones():
    """CustomRGB.ApplyAmbient: grab the lower 2/3 of the primary screen, scale to 4x2.
    Returns the 4x2 pixel colours (row-major) or None when the grab is empty (Wayland)."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication
    scr = QGuiApplication.primaryScreen()
    if scr is None:
        return None
    g = scr.geometry()
    y = g.height() // 3
    h = g.height() - round(g.height() * (0.33 + 0.022))
    pm = scr.grabWindow(0, 0, y, g.width(), h)
    if pm.isNull():
        return None
    img = pm.toImage().scaled(512, 288, Qt.IgnoreAspectRatio, Qt.SmoothTransformation) \
        .scaled(4, 2, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    px = [[img.pixelColor(x, yy) for x in range(4)] for yy in range(2)]
    if all(c.red() == c.green() == c.blue() == 0 for row in px for c in row):
        return None
    return [[(c.red(), c.green(), c.blue()) for c in row] for row in px]


def ambient_colors(pix, strix: bool, brightness: int) -> list[P.Color]:
    """The zone colours ApplyAmbient derives from the 4x2 grab."""
    if strix:
        out: list[P.Color] = [(0, 0, 0)] * P.AURA_ZONES
        out[4] = P.up_saturation(pix[1][1])
        out[5] = P.up_saturation(P.mid_color(pix[1][0], pix[1][1]))
        out[6] = P.up_saturation(P.mid_color(pix[1][2], pix[1][3]))
        out[7] = P.up_saturation(pix[1][3])
        for i in range(4):
            out[i] = P.dim(P.up_saturation(pix[0][i]), brightness)
        return out
    flat = [c for row in pix for c in row]
    dom = tuple(sum(c[k] for c in flat) // len(flat) for k in range(3))     # GetDominantColor (mean)
    return [P.up_saturation(dom, 0.3)] * P.AURA_ZONES


class LightingService(Service):
    def __init__(self, ctl):
        super().__init__(ctl)
        self.lt: Lighting = lighting(ctl)
        self.mode = None
        self.timer = QTimer()
        self.timer.timeout.connect(self.tick)
        self.audio_timer = QTimer()
        self.audio_timer.timeout.connect(self.audio_tick)
        self.als_timer = QTimer()
        self.als_timer.timeout.connect(self.als_tick)
        self.levels = P.AudioLevels(decay=int(ctl.cfg.get("audio_decay", 70)) / 100)
        self.audio = None
        self.gpu_mode = None
        self.ambient_last = None
        self.als_last = self.als_pending = -1
        self.mic_muted = None
        self._bright = (0.0, 1)

    # ---------------------------------------------------------------- lifecycle
    def start(self):
        if self.lt.backend is None:
            return
        self.lt.software = self
        self.lt.migrate_power_cfg()
        self.lt.import_asusd()
        from ..events import events
        ev = events()
        ev.power_changed.connect(self.on_power)
        ev.resumed.connect(self.on_resume)
        ev.lid_changed.connect(self.on_lid)
        ev.tick.connect(self.on_tick)
        try:
            on_bat = bool(ev.on_battery)
            if not isinstance(self.lt.backend, AsusdBackend) or any(k.startswith("keyboard_") for k in self.ctl.cfg):
                self.lt.apply_power(on_bat)
            if not isinstance(self.lt.backend, AsusdBackend) or self.lt.mode() in P.SOFTWARE_MODES:
                self.lt.apply()        # asusd restores its own hardware mode; everything else needs it
        except Exception as e:  # noqa: BLE001
            log.warning("lighting start: %s", e)
        self.als_setup()

    def stop(self):
        self.stop_mode()
        release = getattr(self.lt.backend, "release_lamps", None)
        if release is not None:
            release()                   # the keyboard runs its own lighting again (upstream's Quit)
        self.als_timer.stop()
        if self.lt.software is self:
            self.lt.software = None

    # ---------------------------------------------------------------- software modes
    def stop_mode(self):
        self.timer.stop()
        self.audio_timer.stop()
        if self.audio is not None:
            self.audio.stop()
            self.audio = None

    def mode_changed(self, mode: int):
        """Called by Lighting.apply() before every mode change (Aura.ApplyAura's timer / audio handling)."""
        self.stop_mode()
        self.mode = mode
        if mode not in P.SOFTWARE_MODES:
            return
        try:
            self.lt.apply_software_once(mode)
        except Exception as e:  # noqa: BLE001
            log.warning("aura %s: %s", P.NAMES.get(mode), e)
        if mode == P.HEATMAP:
            self.timer.start(2000)
        elif mode == P.BATTERY:
            self.timer.start(30000)
        elif mode == P.AMBIENT:
            self.ambient_last = None
            self.timer.start(int(self.ctl.cfg.get("aura_refresh", 100 if self.ctl.model.is_strix else 300)))
        elif mode == P.GPUMODE:
            self.gpu_mode = None
        elif mode in (P.AUDIO, P.AUDIOPULSE):
            self.start_audio()

    def backlight_on(self) -> bool:
        """InputDispatcher.backlightActivity / Aura 'backlight': cached for a second."""
        t, b = self._bright
        if time.monotonic() - t > 1.0:
            b = self.lt.brightness_level()
            self._bright = (time.monotonic(), b)
        return b > 0

    def tick(self):
        if not self.backlight_on():
            return
        try:
            if self.mode == P.AMBIENT:
                self.ambient()
            else:
                self.lt.apply_software_once(self.mode, init=False)
        except Exception as e:  # noqa: BLE001
            log.warning("aura %s: %s", P.NAMES.get(self.mode), e)

    def ambient(self):
        pix = grab_screen_zones()
        if pix is None:
            return
        fam = self.lt.family
        cols = ambient_colors(pix, fam.is_strix, self.lt.brightness_level())
        if cols != self.ambient_last:
            init = self.ambient_last is None
            self.ambient_last = cols
            self.lt.backend.direct(cols, fam, init=init)

    def start_audio(self):
        from .. import audio
        ok, why = audio.available()
        if not ok:
            log.warning("aura audio: %s", why)
            return
        self.audio = audio.shared()
        try:
            self.audio.start()
        except RuntimeError as e:
            log.warning("aura audio: %s", e)
            self.audio = None
            return
        self.levels.reset()
        self._audio_init = True
        self.audio_timer.start(50)             # AudioLevels.Update: at most every 50 ms

    def audio_tick(self):
        if self.audio is None or not self.backlight_on():
            return
        from .. import audio
        if not self.levels.update(P.fft_bars(self.audio.spectrum(), audio.RATE)):
            return
        fam = self.lt.family
        c1 = self.lt.color1()
        if self.mode == P.AUDIOPULSE:
            cols = [self.levels.pulse_color(c1)] * P.AURA_ZONES
        elif fam.is_strix:
            cols = self.levels.spectrum_zones(c1)
        else:
            cols = [self.levels.dominant_color(c1)] * P.AURA_ZONES
        try:
            self.lt.backend.direct(cols, fam, init=self._audio_init)
            self._audio_init = False
        except Exception as e:  # noqa: BLE001
            log.warning("aura audio: %s", e)
            self.stop_mode()

    # ---------------------------------------------------------------- events
    def on_tick(self, snap):
        if self.mode == P.GPUMODE:
            from ..backend import gfx
            try:
                gm = gfx.mode()
            except Exception:  # noqa: BLE001
                gm = None
            if gm and gm != self.gpu_mode:
                prev, self.gpu_mode = self.gpu_mode, gm      # first: a failing colour change isn't retried every tick
                if prev is not None:
                    try:
                        self.lt.apply_software_once(P.GPUMODE, init=False)
                    except Exception as e:  # noqa: BLE001 - asusd restarting
                        log.warning("GPU mode colour: %s", e)
        if self.ctl.model.is_duo:
            muted = leds.mic_muted()
            if muted is not None and muted != self.mic_muted:
                self.mic_muted = muted
                leds.set_duo_micmute(muted)

    def on_power(self, on_battery: bool):
        try:
            self.lt.apply_power(on_battery)
        except Exception as e:  # noqa: BLE001
            log.warning("aura power: %s", e)
        if self.als_timer.isActive():
            self.als_last = -1

    def on_resume(self):
        try:
            self.lt.apply()
        except Exception as e:  # noqa: BLE001
            log.warning("aura resume: %s", e)

    def on_lid(self, closed: bool):
        try:
            if closed:
                self.ctl.kbd_off("lid")
            else:
                self.ctl.kbd_on("lid")
        except Exception as e:  # noqa: BLE001
            log.warning("aura lid: %s", e)

    # ---------------------------------------------------------------- ambient light sensor
    def als_setup(self):
        self.als_dev = leds.light_sensor()
        if self.als_dev:
            self.als_timer.start(2000)

    def als_tick(self):
        if not self.ctl.cfg.get("backlight_ambient"):
            self.als_last = self.als_pending = -1
            return
        lux = leds.lux(self.als_dev)
        if lux is None:
            return
        level = leds.ambient_level(lux, int(self.ctl.cfg.get("backlight_ambient_lux", 10)))
        if level == self.als_last:
            self.als_pending = -1
            return
        if level != self.als_pending:       # two equal readings in a row before changing
            self.als_pending = level
            return
        self.als_last, self.als_pending = level, -1
        from ..backend import sensors
        bat = sensors.on_battery()          # not a full sensor read (it opens NVML) for one flag
        user = int(self.ctl.cfg.get("kbd_brightness_battery" if bat else "kbd_brightness_ac", 1))
        try:
            self.ctl.set_kbd_brightness(min(level, user))
        except Exception as e:  # noqa: BLE001
            log.warning("ambient light: %s", e)


register(LightingService)
