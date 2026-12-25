"""AniMe Matrix / Slash control: the Linux counterpart of G-Helper's AniMatrixControl.cs.

One MatrixControl per Controller (`control(ctl)`), shared by the main-window section, the Matrix and Slash
windows and the background Service. It owns the timers for the software modes (picture/GIF frames, clock,
running text, Slash battery level, audio visualisers) and re-applies the saved state on resume, lid and
power-source changes. Everything runs on the Qt thread; hardware errors are logged, never raised.

Config keys are G-Helper's: matrix_brightness (0-3), matrix_running, matrix_interval, matrix_auto,
matrix_lid, matrix_picture, matrix_zoom/contrast/gamma/x/y/quality/rotation/speed, matrix_text*, matrix_clock*,
matrix_audio_mode, matrix_sleep/shutdown/startup, slash_custom, slash_dim.
"""
from __future__ import annotations

import logging
import math

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QImage, QImageReader

from .. import audio
from ..backend import anime as am
from ..backend import slash as sl
from ..backend.sensors import battery_pct
from ..events import events
from . import Service, register

log = logging.getLogger("ghelper")
BRIGHTNESS = ["Off", "Dim", "Medium", "Bright"]
_controls: dict[int, "MatrixControl"] = {}


def control(ctl) -> "MatrixControl":
    c = _controls.get(id(ctl))
    if c is None:
        c = _controls[id(ctl)] = MatrixControl(ctl)
    return c


class MatrixControl(QObject):
    mode_changed = Signal(int)          # matrix_running changed by something other than the combo (picture picked)
    audio_level = Signal(float)         # Slash audio: bass level for the panel title (VisualiseAudio)

    def __init__(self, ctl):
        super().__init__()
        self.ctl = ctl
        self.cfg = ctl.cfg
        self.slash: sl.Slash | None = None
        self.matrix: am.AnimeMatrix | None = None
        self.transport: am.AnimeTransport | None = None
        self.on_present = None           # Matrix window preview hook (OnPresent)
        self.lid_closed = False
        self.picture: list[QImage] = []
        self.picture_path = ""
        self.picture_delay = 50
        self._disposed = False
        self._timer: QTimer | None = None
        self._slash_timer: QTimer | None = None
        self._audio_timer: QTimer | None = None
        self._audio_on = False
        self._maxes: list[float] = []
        self._spectro_levels = [0.0] * 20
        self._spectro_slices: list[list[int]] = []
        self._ticks = 0
        self._slash_audio_mode = 0
        self._connected = False
        m = ctl.model
        try:
            if m.is_slash:
                s = sl.Slash(ctl)
                self.slash = s if s.present else None
            elif m.is_anime_matrix:
                mat = am.AnimeMatrix(m.name, self.cfg, self._battery_pct)
                tr = am.AnimeTransport(ctl.anime, mat)
                if tr.present:
                    self.matrix, self.transport = mat, tr
        except Exception:  # noqa: BLE001
            log.exception("matrix init")

    # ------------------------------------------------------------ state
    @property
    def is_slash(self) -> bool:
        return self.slash is not None

    @property
    def valid(self) -> bool:
        return self.slash is not None or self.matrix is not None

    @staticmethod
    def _battery_pct() -> int:
        try:
            return battery_pct() or 0
        except Exception:  # noqa: BLE001
            return 0

    @property
    def is_gated(self) -> bool:
        c = self.cfg
        return (int(c.get("matrix_brightness", 0)) == 0
                or (bool(c.get("matrix_auto")) and bool(events().on_battery))
                or (bool(c.get("matrix_lid")) and self.lid_closed))

    @property
    def running(self) -> int:
        return int(self.cfg.get("matrix_running", 0))

    @property
    def brightness(self) -> int:
        """matrix_brightness; first run on a Slash seeds it from asusd so we never switch the user's Slash off."""
        c = self.cfg
        if "matrix_brightness" not in c and self.slash is not None:
            st = self.slash.read_state()
            if st:
                en, br, code = st
                c["matrix_brightness"] = 0 if not en else min(range(1, 4), key=lambda i: abs(sl.brightness_byte(i) - br))
                code_idx = next((i for i, (_n, _l, cd) in enumerate(sl.MODES) if cd == code), 0)
                c.setdefault("matrix_running", code_idx)
        return int(c.get("matrix_brightness", 0))

    def set_brightness(self, level: int):
        self.cfg["matrix_brightness"] = max(0, min(3, int(level)))
        self.ctl.save()
        self.set_device()

    def cycle_brightness(self, delta: int) -> int:
        lvl = max(0, min(3, self.brightness + delta))
        self.set_brightness(lvl)
        return lvl

    def set_running(self, mode: int):
        self.cfg["matrix_running"] = int(mode)
        self.ctl.save()
        self.set_device()

    # ------------------------------------------------------------ lifecycle
    def start(self):
        """Service start: subscribe to system events; re-apply the saved state if the user ever configured it."""
        if self._connected or not self.valid:
            return
        self._connected = True
        ev = events()
        ev.power_changed.connect(self._on_power)
        ev.lid_changed.connect(self._on_lid)
        ev.resumed.connect(lambda: self.set_device(True))
        self.lid_closed = bool(ev.lid)
        if "matrix_brightness" in self.cfg:
            self.set_device(True)

    def dispose(self):
        self._disposed = True
        self._stop_audio()
        for t in (self._timer, self._slash_timer, self._audio_timer):
            if t:
                t.stop()

    def _on_power(self, _on_battery: bool):
        if self.matrix is not None and self.cfg.get("matrix_auto"):
            self.set_matrix()

    def _on_lid(self, closed: bool):
        self.lid_closed = closed
        if self.matrix is not None and self.cfg.get("matrix_lid"):
            log.info("Matrix LidClosed: %s", closed)
            self.set_device(True)

    def set_battery_auto(self):
        if self.matrix is not None:
            self.set_matrix()

    def set_lid_mode(self, force=False):
        if self.matrix is not None and (self.cfg.get("matrix_lid") or force):
            self.set_device(True)

    def set_device(self, wake=False):
        if self._disposed:
            return
        try:
            if self.matrix is not None:
                self.set_matrix(wake)
            elif self.slash is not None:
                self.set_slash(wake)
        except Exception:  # noqa: BLE001 - a USB hiccup must never take the app down
            log.exception("matrix set_device")

    # ------------------------------------------------------------ timers
    def _qtimer(self, attr: str, slot) -> QTimer:
        t = getattr(self, attr)
        if t is None:
            t = QTimer(self)
            t.timeout.connect(slot)
            setattr(self, attr, t)
        return t

    def _start_timer(self, interval: int):
        t = self._qtimer("_timer", self._tick)
        t.start(max(10, int(interval)))

    def stop_timer(self):
        if self._timer:
            self._timer.stop()

    # ------------------------------------------------------------ Slash
    def set_slash(self, wake=False):
        s = self.slash
        if s is None:
            return
        c = self.cfg
        brightness, running, interval = self.brightness, int(c.get("matrix_running", 0)), int(c.get("matrix_interval", 0))
        self._stop_audio()
        if self._slash_timer:
            self._slash_timer.stop()
        try:
            if wake:
                s.wake_up()
            if brightness == 0:
                s.set_enabled(False)
                return
            s.set_enabled(True)
            name = sl.MODES[running][0] if running < len(sl.MODES) else "AudioSpectrum" if running == sl.AUDIO_SPECTRUM else ""
            if name == "Static":
                custom = sl.parse_custom(str(c.get("slash_custom", "") or ""))
                if custom:
                    log.info("Slash: Static")
                    s.set_custom(custom)
                else:
                    s.set_builtin(running, brightness, interval)
            elif name == "BatteryLevel":
                log.info("Slash: Battery Level")
                self._qtimer("_slash_timer", self._slash_tick).start(180000)
                self._slash_tick()
            elif name in ("Audio", "AudioSpectrum"):
                self._slash_audio_mode = running
                self._start_audio(slash_empty=True)
            elif name == "Dark":
                s.set_dark()
            else:
                s.set_builtin(running, brightness, interval)
        except Exception as e:  # noqa: BLE001
            log.warning("Slash: %s", e)

    def _slash_tick(self):
        s = self.slash
        if s is None or self.running != sl.IDX["BatteryLevel"]:
            if self._slash_timer:
                self._slash_timer.stop()
            return
        limit = float(self.cfg.get("charge_limit", 100) or 100)
        pct = 100 * (self._battery_pct() / limit)
        try:
            s.set_custom(sl.percentage_pattern(self.brightness, pct, s.length))
        except Exception as e:  # noqa: BLE001
            log.warning("Slash battery: %s", e)

    # ------------------------------------------------------------ AniMe
    def present(self):
        m = self.matrix
        if m is None:
            return
        try:
            if self.transport:
                self.transport.present_buffer()
        except Exception as e:  # noqa: BLE001
            log.warning("Matrix present: %s", e)
        if self.on_present:
            try:
                self.on_present()
            except Exception:  # noqa: BLE001
                log.exception("matrix preview")

    def set_matrix(self, wake=False):
        m, tr = self.matrix, self.transport
        if m is None or tr is None:
            return
        brightness, running, gated = self.brightness, self.running, self.is_gated
        self.stop_timer()
        self._stop_audio()
        try:
            if wake:
                tr.wake_up()
            if gated:
                m.clear_frames()
                m.display_on = False
                tr.set_display(False)
                tr.set_display(False)              # some devices are dumb
                log.info("Matrix Off")
                if self.on_present is None:
                    return                         # editor open: keep rendering previews
            else:
                m.display_on = True
                tr.set_display(True)
                tr.set_brightness(brightness)
            if running == am.PICTURE:
                self.set_matrix_picture(str(self.cfg.get("matrix_picture") or ""))
            elif running == am.CLOCK:
                self.set_matrix_clock()
            elif running == am.AUDIO:
                self._start_audio()
            elif running == am.TEXT:
                self.set_matrix_text()
            else:
                self._set_builtin(running)
        except Exception as e:  # noqa: BLE001
            log.warning("Matrix: %s", e)

    def _set_builtin(self, running: int):
        c = self.cfg
        b = am.builtin_byte(running, int(c.get("matrix_sleep", 1)), int(c.get("matrix_shutdown", 1)),
                            int(c.get("matrix_startup", 1)))
        self.matrix.clear_frames()
        self.transport.set_builtin(True, b)
        log.info("Matrix builtin: %d", b)

    def set_matrix_clock(self):
        self._stop_audio()
        try:
            self.matrix.clear_frames()
            self.transport.set_builtin(False)
            self._start_timer(1000)
            self._tick()
            log.info("Matrix Clock")
        except Exception as e:  # noqa: BLE001
            log.warning("Matrix clock: %s", e)

    def set_matrix_text(self):
        m = self.matrix
        if m is None:
            return
        self.stop_timer()
        self._stop_audio()
        try:
            self.transport.set_builtin(False)
            running = m.set_text()
            if running:
                self._start_timer(100)
            self.present()
            log.info("Matrix Text")
        except Exception as e:  # noqa: BLE001
            log.warning("Matrix text: %s", e)

    def _tick(self):
        m = self.matrix
        if m is None:
            return
        try:
            mode = self.running
            if mode in (am.PICTURE, am.TEXT):
                m.next_frame()
                self.present()
            elif mode == am.CLOCK:
                m.present_clock()
                self.present()
        except Exception as e:  # noqa: BLE001
            log.warning("Matrix tick: %s", e)

    # --- pictures
    def load_picture(self, path: str) -> bool:
        """Decode a picture / GIF into self.picture (QImage frames) and its frame delay (ms)."""
        if path == self.picture_path and self.picture:
            return True
        rd = QImageReader(path)
        rd.setAutoTransform(True)
        frames, delay = [], 0
        while True:
            img = rd.read()
            if img.isNull():
                break
            if not frames:              # after the first read: before it Qt always answers 100 ms
                delay = rd.nextImageDelay()
            frames.append(img)
            if not rd.supportsAnimation() or len(frames) > 2000:
                break
        if not frames:
            self.picture, self.picture_path = [], ""
            return False
        self.picture, self.picture_path = frames, path
        self.picture_delay = max(int(self.cfg.get("matrix_speed", 50)), delay if delay > 0 else 0)
        return True

    def set_matrix_picture(self, path: str):
        m = self.matrix
        if m is None or not path:
            return
        self.stop_timer()
        self._stop_audio()
        try:
            self.picture_path = ""      # settings changed: always re-render, but the decode is cheap
            if not self.load_picture(path):
                log.warning("Matrix: cannot load %s", path)
                return
            self.transport.set_builtin(False)
            m.clear_frames()
            x, y = int(self.cfg.get("matrix_x", 0)), int(self.cfg.get("matrix_y", 0))
            if len(self.picture) > 1:
                for img in self.picture:
                    m.generate_picture_frame(img, x, y)
                    m.add_frame()
                log.info("GIF Delay:%d Frames:%d", self.picture_delay, len(self.picture))
                self._start_timer(self.picture_delay)
            else:
                m.generate_picture_frame(self.picture[0], x, y)
                self.present()
        except Exception as e:  # noqa: BLE001
            log.warning("Matrix picture: %s", e)

    def pick_picture(self, path: str):
        """OpenMatrixPicture, after the file dialog."""
        self.cfg["matrix_picture"] = path
        self.cfg["matrix_running"] = am.PICTURE
        self.ctl.save()
        self.set_matrix_picture(path)
        self.mode_changed.emit(am.PICTURE)

    # ------------------------------------------------------------ audio
    def _start_audio(self, slash_empty=False):
        m = self.matrix
        if m is not None:
            self._spectro_slices.clear()
            m.clear_frames()
            self.transport.set_builtin(False)
        elif self.slash is not None:
            if slash_empty:
                self.slash.set_custom(sl.percentage_pattern(0, 0, self.slash.length))
        else:
            return
        try:
            audio.shared().start()
        except Exception as e:  # noqa: BLE001
            log.warning("Audio capture: %s", e)
            return
        self._audio_on = True
        self._qtimer("_audio_timer", self._present_audio).start(33)

    def _stop_audio(self):
        if self._audio_timer:
            self._audio_timer.stop()
        if self._audio_on:
            self._audio_on = False
            try:
                audio.shared().stop()
            except Exception:  # noqa: BLE001
                pass

    def _present_audio(self):
        """AniMatrixControl.PresentAudio. Our capture gives 0..1 dB-scaled bands; squaring them keeps
        room noise below the floor the way the WASAPI magnitudes were."""
        size = 20
        try:
            bands = audio.shared().bands(size)
            bars = [100.0 * b * b for b in bands]
            mx = max([2.0] + bars)
            self._maxes.append(mx)
            if len(self._maxes) > 20:
                self._maxes.pop(0)
            avg = sum(self._maxes) / len(self._maxes)
            m = self.matrix
            if m is not None:
                if int(self.cfg.get("matrix_audio_mode", 0)) == 1:
                    self._spectrogram(bars, avg)
                else:
                    m.clear()
                    if avg > 2:
                        for i in range(size):
                            m.draw_bar(20 - i, bars[i] * 20 / avg)
                    self.present()
            if self.slash is not None:
                if self._slash_audio_mode == sl.IDX["Audio"]:
                    bass, treble = audio.shared().bass_treble()
                    self.audio_level.emit(bass)
                    self.slash.continue_custom(sl.audio_pattern(self.brightness, bass, treble, self.slash.length))
                else:
                    self.slash.continue_custom(sl.spectrum_pattern(audio.shared().bands(14), 1.0))
        except Exception as e:  # noqa: BLE001
            log.warning("Audio frame: %s", e)

    def _spectrogram(self, bars: list[float], avg: float):
        m = self.matrix
        size = 20
        self._ticks += 1
        for i in range(size):
            self._spectro_levels[i] = max(self._spectro_levels[i], bars[i])
        if self._ticks % 8 == 0 and len(self._maxes) >= 20:       # ~ every 250 ms at 33 ms
            sl_ = [int(min(255, math.pow(self._spectro_levels[i] / avg, 2) * 255)) for i in range(size)]
            self._spectro_levels = [0.0] * size
            self._spectro_slices.insert(0, sl_)
            depth = m.max_columns + m.full_rows // 2
            if len(self._spectro_slices) == 1:
                while len(self._spectro_slices) < depth:
                    self._spectro_slices.append(sl_)
            del self._spectro_slices[depth:]
            m.clear()
            for i, row in enumerate(self._spectro_slices):
                m.draw_spectrogram_row(i, row)
            self.present()


class MatrixService(Service):
    def start(self):
        control(self.ctl).start()

    def stop(self):
        control(self.ctl).dispose()


register(MatrixService)
