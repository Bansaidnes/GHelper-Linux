"""Headset settings window, laid out like G-Helper's AsusHeadsetSettings form (app/AsusHeadsetSettings.Designer.cs):
battery, Lighting (effect, brightness, colour, sync with the laptop), Audio (equalizer and its presets, sidetone, AI
noise cancellation, microphone type, voice prompts), ANC and Dirac, Power (auto power off, low battery warning) and
Reset. Each part shows only on the models that have it (the has_* flags of the model).

Every request runs on a worker thread: one lighting change can be dozens of USB requests, and a headset that stops
answering would otherwise freeze the window for seconds. A change made while another one runs is queued (the last one
wins). Failures are shown, and the controls go back to what the headset last accepted."""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QGridLayout, QLabel, QMessageBox, QSlider, QVBoxLayout,
                               QWidget)

from .. import errors
from ..backend.peripherals import AsusHeadset, LightMode
from ..backend.peripherals import peripherals as provider
from ..backend.peripherals.headset import (ANC_LEVELS, ANC_MODES, CUSTOM_PRESETS, EQ_BANDS, EQ_LABELS, MIC_TYPES,
                                           MODE_NAMES, NC_LEVELS, VOICE_PROMPTS)
from ..services.peripherals import bridge
from .aura_widgets import pick_color
from .peripherals import _row, _section
from .peripherals_widgets import Background, commit_on_release
from .theme import ColorButton, RButton, Slider, combo, icon, px

log = logging.getLogger("ghelper")


def _timer_name(minutes: int) -> str:
    return "Never" if minutes == 0 else f"{minutes} min"


class HeadsetWindow(QWidget):
    def __init__(self, ctl, headset: AsusHeadset | None = None):
        super().__init__()
        self.ctl = ctl
        self.headset = headset
        self.loading = True
        self.busy = False
        self.pending = None
        self.setWindowTitle(headset.name if headset else "Headset")
        self.setWindowFlags(Qt.Window | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)
        self.setWindowIcon(icon("icons8-headphones-48.png"))
        outer = QVBoxLayout(self)
        outer.setContentsMargins(px(14), px(14), px(14), px(14))
        outer.setSpacing(0)
        if headset is None:
            lab = QLabel("No ASUS headset connected.")
            lab.setAlignment(Qt.AlignCenter)
            outer.addWidget(lab)
            self.setFixedSize(px(900), px(300))
            return
        self.bg = Background()
        self.bg.done.connect(self._done)
        self.controls: list[QWidget] = []
        self.sliders: list[QSlider] = []
        self._build(outer)
        self.loading = False
        self.visualize()
        bridge().changed.connect(self.on_changed)
        self.setFixedWidth(px(900))
        self.adjustSize()

    # ================================================================== build
    def _combo(self, items, width=378):
        c = combo(px(40))
        c.setFixedWidth(px(width))
        c.addItems(items)
        self.controls.append(c)
        return c

    def _check(self, text, tip=""):
        c = QCheckBox(text)
        if tip:
            c.setToolTip(tip)
        self.controls.append(c)
        return c

    def _slider(self, lo, hi, step, commit):
        sl = Slider(lo, hi, step)
        sl.setFixedWidth(px(284))
        commit_on_release(sl, commit)
        self.controls.append(sl)
        self.sliders.append(sl)
        return sl

    def _value_row(self, outer, left, sl, suffix=""):
        lab = QLabel()
        lab.setFixedWidth(px(80))
        lab.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        sl.valueChanged.connect(lambda v: lab.setText(f"{v}{suffix}"))
        w, lay = _row(56, left, sl, pad=(10, 0, 8, 0))
        lay.addWidget(lab)
        outer.addWidget(w)
        return lab

    def _build(self, outer):
        h = self.headset
        if h.has_battery():
            self.lab_battery = QLabel()
            w, _ = _row(44, self.lab_battery, pad=(10, 0, 8, 0))
            outer.addWidget(w)
        if h.has_rgb:
            self._build_lighting(outer)
        if h.has_equalizer or h.has_sidetone or h.has_noise_reduction or h.has_mic_type or h.has_voice_prompt:
            self._build_audio(outer)
        if h.has_anc or h.has_dirac:
            self._build_anc(outer)
        if h.has_power_settings:
            self._build_power(outer)
        if h.has_reset:
            outer.addSpacing(px(14))
            self.btn_reset = RButton("Reset", radius=2, height=px(50))
            self.btn_reset.setToolTip("Put the headset's own settings back to the factory defaults")
            self.btn_reset.clicked.connect(self.on_reset)
            outer.addWidget(self.btn_reset)
            self.controls.append(self.btn_reset)
        outer.addStretch(1)

    def _build_lighting(self, outer):
        h = self.headset
        self.slider_brightness = None
        right = None
        if h.has_brightness:
            self.slider_brightness = self._slider(0, 100, 1, self.on_brightness)
            self.slider_brightness.setToolTip("Brightness")
            right = self.slider_brightness
        outer.addWidget(_section("icons8-color-32.png", "Lighting", right))
        self.modes = [LightMode.OFF, *h.modes]
        self.combo_mode = self._combo([MODE_NAMES[m] for m in self.modes])
        w, _ = _row(56, QLabel("Lighting Mode"), self.combo_mode, pad=(10, 8, 8, 0))
        outer.addWidget(w)
        self.combo_mode.activated.connect(self.on_mode)
        self.check_sync = self._check("Sync with laptop", "Copy the laptop keyboard's lighting effect and color "
                                                          "to the headset")
        self.btn_color = ColorButton("Color")
        self.btn_color.setFixedWidth(px(180))
        self.controls.append(self.btn_color)
        w, lay = _row(54, self.check_sync, pad=(10, 0, 8, 0))
        lay.addWidget(self.btn_color)
        outer.addWidget(w)
        self.check_sync.toggled.connect(self.on_sync)
        self.btn_color.clicked.connect(self.on_color)

    def _build_audio(self, outer):
        h = self.headset
        outer.addSpacing(px(14))
        outer.addWidget(_section("speaker-32.png", "Audio"))
        if h.has_equalizer:
            self.presets = [name for name, _g in h.eq_presets] + [f"Custom {i}" for i in range(1, CUSTOM_PRESETS + 1)]
            self.check_eq = self._check("Equalizer")
            self.combo_eq = self._combo(self.presets)
            w, _ = _row(56, self.check_eq, self.combo_eq, pad=(10, 8, 8, 0))
            outer.addWidget(w)
            self.check_eq.toggled.connect(self.on_eq)
            self.combo_eq.activated.connect(self.on_preset)
            bands = QWidget()
            grid = QGridLayout(bands)
            grid.setContentsMargins(px(10), px(4), px(10), px(4))
            grid.setHorizontalSpacing(px(8))
            self.bands = []
            for i in range(EQ_BANDS):
                sl = QSlider(Qt.Vertical)
                sl.setRange(0, h.max_eq_gain)
                sl.setFixedHeight(px(160))
                sl.setToolTip(f"{EQ_LABELS[i]} Hz")
                commit_on_release(sl, lambda i=i: self.on_band(i))
                self.controls.append(sl)
                self.sliders.append(sl)
                self.bands.append(sl)
                grid.addWidget(sl, 0, i, Qt.AlignHCenter)
                lab = QLabel(EQ_LABELS[i])
                lab.setAlignment(Qt.AlignCenter)
                grid.addWidget(lab, 1, i)
            outer.addWidget(bands)
        if h.has_sidetone:
            self.check_sidetone = self._check("Sidetone", "Hear your own voice through the headset while you talk")
            self.slider_sidetone = self._slider(0, h.max_sidetone, 1, self.on_sidetone_level)
            self.lab_sidetone = self._value_row(outer, self.check_sidetone, self.slider_sidetone)
            self.check_sidetone.toggled.connect(self.on_sidetone)
        if h.has_noise_reduction:
            self.check_nc = self._check("Noise Reduction", "AI noise cancellation for the headset's microphone")
            self.combo_nc = self._combo(NC_LEVELS)
            self.combo_nc.setVisible(h.has_noise_level)
            w, _ = _row(56, self.check_nc, self.combo_nc, pad=(10, 8, 8, 0))
            outer.addWidget(w)
            self.check_nc.toggled.connect(self.on_nc)
            self.combo_nc.activated.connect(lambda _i: self.on_nc(self.check_nc.isChecked()))
        if h.has_mic_type:
            self.combo_mic = self._combo(MIC_TYPES)
            self.combo_mic.setToolTip("Which microphone is plugged in, so noise cancellation is tuned for it")
            w, _ = _row(56, QLabel("Microphone Type"), self.combo_mic, pad=(10, 8, 8, 0))
            outer.addWidget(w)
            self.combo_mic.activated.connect(self.on_mic)
        if h.has_voice_prompt:
            self.combo_voice = self._combo([label for _v, label in VOICE_PROMPTS])
            w, _ = _row(56, QLabel("Voice Prompt"), self.combo_voice, pad=(10, 8, 8, 0))
            outer.addWidget(w)
            self.combo_voice.activated.connect(self.on_voice)

    def _build_anc(self, outer):
        h = self.headset
        outer.addSpacing(px(14))
        outer.addWidget(_section("speaker-32.png", "Noise Cancelling"))
        if h.has_anc:
            self.combo_anc = self._combo(ANC_MODES)
            self.combo_anc.setToolTip("Active noise cancelling: Ambient lets outside sound through")
            w, _ = _row(56, QLabel("ANC"), self.combo_anc, pad=(10, 8, 8, 0))
            outer.addWidget(w)
            self.combo_anc.activated.connect(self.on_anc)
            self.check_adaptive = self._check("Adaptive", "Let the earbuds pick the ANC level")
            self.combo_anc_level = self._combo(ANC_LEVELS)
            w, _ = _row(56, self.check_adaptive, self.combo_anc_level, pad=(10, 8, 8, 0))
            outer.addWidget(w)
            self.check_adaptive.toggled.connect(lambda _on: self.on_anc_level())
            self.combo_anc_level.activated.connect(lambda _i: self.on_anc_level())
        if h.has_dirac:
            self.check_dirac = self._check("Dirac", "Dirac sound tuning")
            w, _ = _row(56, self.check_dirac, pad=(10, 8, 8, 0))
            outer.addWidget(w)
            self.check_dirac.toggled.connect(self.on_dirac)

    def _build_power(self, outer):
        h = self.headset
        outer.addSpacing(px(14))
        outer.addWidget(_section("icons8-charging-battery-32.png", "Power"))
        self.combo_timer = self._combo([_timer_name(t) for t in h.sleep_timers])
        w, _ = _row(56, QLabel("Auto Power Off"), self.combo_timer, pad=(10, 8, 8, 0))
        outer.addWidget(w)
        self.combo_timer.activated.connect(self.on_timer)
        self.slider_warning = None
        if h.has_low_battery_warning:
            self.slider_warning = self._slider(0, 50, 10, self.on_warning)
            self.lab_warning = self._value_row(outer, QLabel("Low Battery Warning"), self.slider_warning, "%")

    # ================================================================== state
    def visualize(self):
        h = self.headset
        self.loading = True
        for sl in self.sliders:
            sl.loading = True
        try:
            if h.has_battery():
                if h.battery >= 0:
                    self.lab_battery.setText(f"Battery: {h.battery_text()}{'  (Charging)' if h.charging else ''}")
                else:
                    self.lab_battery.setText("Battery: not connected")
            if h.has_rgb:
                if h.mode in self.modes:
                    self.combo_mode.setCurrentIndex(self.modes.index(h.mode))
                self.btn_color.set_swatch(h.color)
                self.btn_color.setVisible(h.mode not in (LightMode.OFF, LightMode.COLOR_CYCLE, LightMode.RAINBOW))
                self.check_sync.setChecked(provider().headset_aura_sync())
                if self.slider_brightness is not None:
                    self.slider_brightness.setValue(h.brightness)
            if h.has_equalizer:
                self.check_eq.setChecked(h.eq_enabled)
                for sl, g in zip(self.bands, h.eq_gains):
                    sl.setValue(g)
                self.combo_eq.setCurrentIndex(self.find_preset())
            if h.has_sidetone:
                self.check_sidetone.setChecked(h.sidetone_enabled)
                self.slider_sidetone.setValue(h.sidetone)
                self.lab_sidetone.setText(str(h.sidetone))
            if h.has_noise_reduction:
                self.check_nc.setChecked(h.nc_enabled)
                self.combo_nc.setCurrentIndex(h.nc_level)
            if h.has_mic_type:
                self.combo_mic.setCurrentIndex(max(0, min(h.mic_type, len(MIC_TYPES) - 1)))
            if h.has_voice_prompt:
                values = [v for v, _l in VOICE_PROMPTS]
                self.combo_voice.setCurrentIndex(values.index(h.voice_prompt) if h.voice_prompt in values else -1)
            if h.has_anc:
                self.combo_anc.setCurrentIndex(h.anc_mode if 0 <= h.anc_mode < len(ANC_MODES) else -1)
                self.check_adaptive.setChecked(h.adaptive_anc)
                self.combo_anc_level.setCurrentIndex(h.anc_level if 0 <= h.anc_level < len(ANC_LEVELS) else -1)
            if h.has_dirac:
                self.check_dirac.setChecked(h.dirac)
            if h.has_power_settings:
                timers = list(h.sleep_timers)
                self.combo_timer.setCurrentIndex(timers.index(h.sleep_timer) if h.sleep_timer in timers else 0)
                if self.slider_warning is not None:
                    self.slider_warning.setValue(min(h.low_battery_warning, 50))
                    self.lab_warning.setText(f"{self.slider_warning.value()}%")
            for c in self.controls:
                c.setEnabled(not self.busy)
            if h.has_noise_reduction:
                self.combo_nc.setEnabled(h.nc_enabled and not self.busy)
            if h.has_anc:
                level_on = h.anc_mode == 1 and not self.busy
                self.check_adaptive.setEnabled(level_on)
                self.combo_anc_level.setEnabled(level_on)
        finally:
            for sl in self.sliders:
                sl.loading = False
            self.loading = False

    def preset_gains(self, index: int) -> list[int]:
        h = self.headset
        n = len(h.eq_presets)
        return list(h.eq_presets[index][1]) if index < n else h.custom_preset(index - n + 1)

    def find_preset(self) -> int:
        gains = list(self.headset.eq_gains)
        chosen = getattr(self, "chosen_preset", -1)     # an unused custom preset is flat, exactly like "Default"
        if 0 <= chosen < len(self.presets) and self.preset_gains(chosen) == gains:
            return chosen
        for i in range(len(self.presets)):
            if self.preset_gains(i) == gains:
                return i
        return -1

    def run(self, fn):
        """Run one headset request on the worker thread. While one runs, the newest next change waits."""
        if self.loading:
            return
        if self.busy:
            self.pending = fn
            return
        self.busy = True
        self.visualize()
        self.bg.run(fn)

    def _done(self, result):
        self.busy = False
        if isinstance(result, Exception):
            log.warning("%s: %s", self.headset.name, result)
            QMessageBox.warning(self, self.headset.name, errors.explain(None, result))
        fn, self.pending = self.pending, None
        if fn is not None and not isinstance(result, Exception):
            self.run(fn)
            return
        self.visualize()

    def on_changed(self):
        """Device list changed (service thread, queued to the Qt thread)."""
        if self.headset not in provider().headset_snapshot():
            self.close()
        elif not self.busy:
            self.visualize()

    # ================================================================== handlers
    def on_mode(self, i):
        if 0 <= i < len(self.modes):
            mode, h = self.modes[i], self.headset
            self.run(lambda: h.set_lighting(mode, h.color))

    def on_brightness(self):
        h, value = self.headset, self.slider_brightness.value()
        if h.mode == LightMode.OFF:
            h.brightness = value
            return
        mode = h.mode if h.mode != LightMode.MUSIC else h.effect
        if h.mode == LightMode.MUSIC:
            h.brightness = value                    # music frames take the brightness as they stream
            return
        self.run(lambda: h.set_lighting(mode, h.color, value))

    def on_color(self):
        h = self.headset
        c = pick_color(self, h.color)
        if c is None:
            return
        mode = h.mode if h.mode not in (LightMode.OFF, LightMode.MUSIC) else h.effect
        if h.mode == LightMode.MUSIC:
            h.color = c                 # music frames take their hue from the colour
            self.visualize()
            return
        self.run(lambda: h.set_lighting(mode, c))

    def on_sync(self, on):
        if self.loading:
            return
        provider().set_headset_aura_sync(on)
        if on:
            from ..backend import aura_proto as P
            cfg = self.ctl.cfg
            color = P.int_color(cfg["aura_color"]) if "aura_color" in cfg else (255, 255, 255)
            self.run(lambda: self.headset.sync_from_keyboard_aura(int(cfg.get("aura_mode", 0)), color))

    def on_eq(self, on):
        if not self.loading:
            self.run(lambda: self.headset.set_equalizer(bool(on)))

    def on_preset(self, i):
        if 0 <= i < len(self.presets):
            self.chosen_preset = i
            gains = self.preset_gains(i)
            self.run(lambda: self.headset.set_eq_gains(gains))

    def on_band(self, band):
        h, gain, index = self.headset, self.bands[band].value(), self.combo_eq.currentIndex()
        n = len(h.eq_presets)

        def apply():
            h.set_eq_band(band, gain)
            if index >= n:                          # editing a custom preset saves it
                h.save_custom_preset(index - n + 1, h.eq_gains)
        self.run(apply)

    def on_sidetone(self, on):
        if not self.loading:
            level = self.slider_sidetone.value()
            self.run(lambda: self.headset.set_sidetone(bool(on), level))

    def on_sidetone_level(self):
        on, level = self.check_sidetone.isChecked(), self.slider_sidetone.value()
        self.run(lambda: self.headset.set_sidetone(on, level))

    def on_nc(self, on):
        if self.loading:
            return
        level = max(0, self.combo_nc.currentIndex())
        self.run(lambda: self.headset.set_noise_reduction(bool(on), level))

    def on_mic(self, i):
        if i >= 0:
            self.run(lambda: self.headset.set_mic_type(i))

    def on_voice(self, i):
        if 0 <= i < len(VOICE_PROMPTS):
            value = VOICE_PROMPTS[i][0]
            self.run(lambda: self.headset.set_voice_prompt(value))

    def on_anc(self, i):
        if i >= 0:
            self.run(lambda: self.headset.set_anc(i))

    def on_anc_level(self):
        if self.loading:
            return
        adaptive, level = self.check_adaptive.isChecked(), max(0, self.combo_anc_level.currentIndex())
        self.run(lambda: self.headset.set_anc_level(adaptive, level))

    def on_dirac(self, on):
        if not self.loading:
            self.run(lambda: self.headset.set_dirac(bool(on)))

    def on_timer(self, i):
        h = self.headset
        if 0 <= i < len(h.sleep_timers):
            timer = h.sleep_timers[i]
            warning = self.slider_warning.value() if self.slider_warning is not None else h.low_battery_warning
            self.run(lambda: h.set_energy(warning, timer))

    def on_warning(self):
        h, warning = self.headset, self.slider_warning.value()
        self.run(lambda: h.set_energy(warning, h.sleep_timer))

    def on_reset(self):
        if QMessageBox.question(self, self.headset.name,
                                "Reset the headset's own settings to the factory defaults?") != QMessageBox.Yes:
            return
        h = self.headset

        def reset():
            h.reset_to_defaults()
            h.synchronize()                         # RefreshHeadsetData
        self.run(reset)


# ---------------------------------------------------------------------------------------------- opening
_open: dict[int, HeadsetWindow] = {}


def open_headset(ctl, headset: AsusHeadset) -> HeadsetWindow:
    """Show (or raise) the settings window of one headset."""
    w = _open.get(id(headset))
    if w is not None:
        try:
            w.show()
            w.raise_()
            return w
        except RuntimeError:
            pass
    w = HeadsetWindow(ctl, headset)
    _open[id(headset)] = w
    w.setAttribute(Qt.WA_DeleteOnClose, True)
    w.destroyed.connect(lambda *_: _open.pop(id(headset), None))
    w.show()
    return w


def close_all():
    for w in list(_open.values()):
        try:
            w.close()
        except RuntimeError:
            pass


def window_for(ctl, index: int = 0) -> HeadsetWindow:
    """Registry factory (--simulate screenshots, IPC "open:headset"): the n-th connected headset."""
    p = provider(ctl)
    p.scan()
    hs = p.headset_snapshot()
    return HeadsetWindow(ctl, hs[index] if index < len(hs) else None)
