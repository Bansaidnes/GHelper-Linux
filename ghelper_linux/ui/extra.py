"""Extra window, laid out like G-Helper's Extra form (app/Extra.Designer.cs): Bindings, Backlight, Other.
Only controls with a working Linux backend on this laptop are shown (never greyed out)."""
from __future__ import annotations

import logging
import webbrowser

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QVBoxLayout, QWidget)

from .. import hotkeys, kwin
from ..backend import display, screenpad, toggles
from .extra_backlight import BacklightPanel
from .theme import (BORDER_MAIN, BUTTON_MAIN, GRAY_TEXT, HeaderBar, Picture, RButton, combo, px)
from .. import errors

log = logging.getLogger("ghelper")
HELP_URL = "https://github.com/seerge/g-helper/wiki/Power-user-settings#custom-hotkey-actions"


class _Help(QLabel):
    """pictureHelp: a clickable help glyph at the right of the Bindings header. Reachable with Tab, opened with
    Space or Enter too."""

    def __init__(self):
        super().__init__("?")
        self.setCursor(Qt.PointingHandCursor)
        self.setAlignment(Qt.AlignCenter)
        self.setFixedSize(px(32), px(32))
        self.setFocusPolicy(Qt.StrongFocus)
        self.setStyleSheet(f"QLabel {{ border: 1px solid {GRAY_TEXT}; border-radius: {px(16)}px; color: {GRAY_TEXT};"
                           " font-weight: bold; } QLabel:focus { border-color: #3aaeef; }")
        self.setToolTip("Custom hotkey actions")
        self.setAccessibleName("Help: custom hotkey actions")

    def mousePressEvent(self, _e):
        webbrowser.open(HELP_URL)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter):
            webbrowser.open(HELP_URL)
        else:
            super().keyPressEvent(e)


class ExtraWindow(QWidget):
    def __init__(self, ctl):
        super().__init__()
        self.ctl = ctl
        self.setWindowTitle("Extra Settings")
        self.setWindowFlags(Qt.Window | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)  # MinimizeBox/MaximizeBox as in the Designer
        self.setFixedWidth(px(1013))
        root = QVBoxLayout(self)
        root.setContentsMargins(px(15), px(15), px(15), px(15))
        root.setSpacing(0)
        self.combos: dict[str, tuple] = {}
        self._origin = None                 # see check(): the control whose change is running
        self._jobs: set = set()             # background changes in flight (kept alive until they finish)

        # ---------------- Bindings
        if hotkeys.available()[0]:
            self.build_bindings(root)

        # ---------------- Backlight (ui/extra_backlight.py)
        self.backlight = BacklightPanel(ctl, self._run)
        root.addWidget(self.backlight)

        # ---------------- Other
        root.addWidget(HeaderBar("icons8-settings-32.png", "Other"))
        self.apu_panel(root)
        lay = QVBoxLayout()                         # panelSettings: Padding(21, 5, 11, 5)
        lay.setContentsMargins(px(21), px(5), px(11), px(5))
        lay.setSpacing(0)
        self.lay = lay

        def check(text, checked, slot, tip=None):
            c = QCheckBox(text)
            c.setFixedHeight(px(42))
            c.setChecked(bool(checked))
            if tip:
                c.setToolTip(tip)

            def toggled(v, c=c, slot=slot):
                self._origin = c            # the box to put back if a background change fails
                try:
                    slot(v)
                finally:
                    self._origin = None
            c.toggled.connect(toggled)
            lay.addWidget(c)
            return c

        # panelSettings controls, top to bottom as Extra.Designer docks them
        check("Stop all apps using GPU when switching to Eco", ctl.cfg.get("gpu_stop_apps", True),
              lambda v: self.set_cfg("gpu_stop_apps", v),
              "Without asking, close your apps that hold the NVIDIA GPU so Eco can switch")
        check("Keep GPU disabled on USB-C charger in Optimized mode", ctl.cfg.get("gpu_usbc_eco"),
              lambda v: self.set_cfg("gpu_usbc_eco", v),
              "Optimized treats a USB-C charger like battery and keeps the GPU off")
        from ..backend import gfx
        if gfx.smart_available():                   # cardwire Smart: the dGPU only for apps the user allows
            check("Standard: NVIDIA GPU only for apps you allow (Smart)", ctl.cfg.get("cw_smart"), self.set_smart,
                  "cardwire's Smart mode: in Standard, apps run on the integrated GPU unless allowed in the list "
                  "below. Start one on the NVIDIA GPU anyway with: ghelper-linux --dgpu PROGRAM")
            apps = RButton("Apps on the NVIDIA GPU", secondary=True, height=px(41))
            apps.setFixedWidth(px(300))
            apps.clicked.connect(self.smart_apps)
            lay.addWidget(apps)
        if screenpad.BOOT_SOUND.available():
            check("Boot Sound", screenpad.BOOT_SOUND.get(), lambda v: self._hw(screenpad.BOOT_SOUND, int(v)))
        if ctl.armoury.has("panel_overdrive"):
            check("Disable screen overdrive", ctl.cfg.get("no_overdrive"), self.set_no_overdrive)
        from .. import desktop
        if desktop.get().placement_supported():     # only working controls (KWin scripting / KDE's lid setting)
            check("Keep app window always on top", ctl.cfg.get("topmost"), self.set_topmost)
        if display.clamshell_supported():
            check("Auto Toggle Clamshell Mode", display.clamshell(),
                  lambda v: self._bg("Clamshell mode", lambda: display.set_clamshell(v)),
                  "Closing the lid doesn't sleep while an external monitor is connected")
        # Linux additions for switches the Windows form reaches through ACPI
        if screenpad.MCU_POWERSAVE.available():
            check("MCU power saving", screenpad.MCU_POWERSAVE.get(), lambda v: self._hw(screenpad.MCU_POWERSAVE, int(v)),
                  "Saves power on battery by letting the keyboard and peripheral controller sleep deeper")
        from ..backend import xgm
        if xgm.connected():                     # panelXGM / checkXGM: only while the dock is plugged in
            check("XG Mobile light", ctl.cfg.get("xmg_light", 1), self.set_xgm_light,
                  "The XG Mobile's light. Its color and effect follow the keyboard's. "
                  "Turn the eGPU itself on or off with the XG Mobile button under GPU Mode")
        if screenpad.XG_MOBILE.available() or xgm.connected():
            rep = RButton("Copy XG Mobile report", secondary=True, height=px(41))
            rep.setFixedWidth(px(300))
            rep.setToolTip("Copies the XG Mobile state, PCI GPUs, services and recent kernel lines, to paste "
                           "into a GitHub issue. Read-only: changes nothing")
            rep.clicked.connect(self.copy_xgm_report)
            lay.addWidget(rep)
        if toggles.fnlock_supported():
            state = toggles.fnlock_get(ctl.model.is_inverted_fn_lock)
            check("Fn-Lock (F-keys first)", ctl.cfg.get("fn_lock") if state is None else state, self.set_fnlock)
        if screenpad.MINI_LED.available():
            self.miniled_combo()
        self.optimal_combo()
        self.game_mode_row()
        self.diagnostics_row(lay)
        root.addLayout(lay)
        self.conflicts = QVBoxLayout()          # filled off the GUI thread (systemctl, UPower)
        self.conflicts.setContentsMargins(px(21), 0, px(11), 0)
        root.addLayout(self.conflicts)
        self.check_conflicts()
        self.asusctl_panel(root)
        root.addStretch(1)

    # ------------------------------------------------------------ asusctl (Linux: install or start asusd)
    def asusctl_panel(self, root):
        """Shown while asusd isn't running (the first-start question was closed, or asusd stopped since)."""
        from ..services import asusctl
        from . import asusctl_prompt
        try:
            if asusctl.running():
                return
        except Exception:  # noqa: BLE001
            return
        act = asusctl.action()
        btn = RButton(asusctl_prompt.BUTTON[act], secondary=True, height=px(41))
        btn.setFixedWidth(px(300))
        btn.setToolTip({"install": "Installs the asusctl package with your package manager (asks for your password)"
                                   ", then starts asusd",
                        "start": "Starts the asusd service (asks for your password)",
                        "guide": asusctl.guide_url()}[act])
        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(0, px(10), 0, 0)
        v.setSpacing(0)
        v.addWidget(HeaderBar(None, "ASUS Linux service (asusctl)", btn))
        text = QLabel(asusctl_prompt.explain(act))
        text.setObjectName("tip")
        text.setWordWrap(True)
        text.setContentsMargins(px(21), px(8), px(11), px(8))
        v.addWidget(text)
        root.addWidget(box)

        def done(ok):
            btn.setEnabled(True)
            if ok:
                box.hide()

        def go():
            btn.setEnabled(asusctl.action() == "guide")
            asusctl_prompt.installer().run(self, on_done=done)
        btn.clicked.connect(go)

    # ------------------------------------------------------------ Bindings (tableBindings, 20/40/40 %)
    def build_bindings(self, root):
        ctl = self.ctl
        reset = RButton("Reset", secondary=True, height=px(41))
        reset.setFixedWidth(px(150))
        reset.clicked.connect(self.reset_bindings)
        right = QWidget()
        rl = QHBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(px(10))
        rl.addWidget(reset)
        rl.addWidget(_Help())
        root.addWidget(HeaderBar("icons8-keyboard-32.png", "Bindings", right))
        g = QGridLayout()                           # tableBindings: Padding(16, 11, 0, 11)
        g.setContentsMargins(px(16), px(11), px(11), px(11) + px(5))
        g.setHorizontalSpacing(0)
        g.setVerticalSpacing(px(6))
        g.setColumnMinimumWidth(0, px(189))
        for r, (key, label) in enumerate(hotkeys.rows(ctl.model)):
            skey = hotkeys.storage_key(key, ctl.model)
            c = combo(px(40))
            c.setFixedWidth(px(358))
            c.setAccessibleName(f"{label.rstrip(':')} Action")
            for aid, text in hotkeys.combo_actions(key, ctl.model):
                c.addItem(text, aid)
            cur = ctl.cfg.get("bindings", {}).get(skey, "")
            base, _, custom = cur.partition(":")
            base = hotkeys.normalize(base)
            idx = c.findData(base if base in dict(hotkeys.combo_actions(key, ctl.model)) else "")
            c.setCurrentIndex(max(0, idx))
            t = QLineEdit(custom)
            t.setPlaceholderText("action")
            t.setFixedHeight(px(39))
            t.setFixedWidth(px(360))
            t.setStyleSheet(f"QLineEdit {{ background: {BUTTON_MAIN}; border: 1px solid {BORDER_MAIN};"
                            " border-radius: 3px; padding: 0 4px; }")
            lab = QLabel(label)
            lab.setContentsMargins(px(5), 0, 0, 0)
            g.addWidget(lab, r, 0)
            g.addWidget(c, r, 1, Qt.AlignLeft)
            g.addWidget(t, r, 2, Qt.AlignLeft)
            self.combos[skey] = (c, t)
            c.currentIndexChanged.connect(lambda _i, skey=skey: self.set_binding(skey))
            t.textChanged.connect(lambda _s, skey=skey: self.set_binding(skey))
        g.setColumnStretch(3, 1)
        root.addLayout(g)

    def set_binding(self, key):
        c, t = self.combos[key]
        hotkeys.set_binding(self.ctl.cfg, key, c.currentData(), t.text())
        self.ctl.save()

    def reset_bindings(self):
        """ButtonResetBindings_Click"""
        for c, t in self.combos.values():
            c.blockSignals(True)
            c.setCurrentIndex(0)
            c.blockSignals(False)
            t.blockSignals(True)
            t.clear()
            t.blockSignals(False)
        hotkeys.reset(self.ctl.cfg)
        self.ctl.save()

    # ------------------------------------------------------------ Other
    def apu_panel(self, root):
        """panelAPU: 'Memory assigned to iGPU' (asus-armoury apu_mem), restart needed."""
        if not screenpad.APU_MEM.available():
            return
        opts = screenpad.APU_MEM.options()
        if not opts:
            return
        row = QHBoxLayout()
        row.setContentsMargins(px(21), px(5), px(11), 0)
        row.setSpacing(px(11))
        row.addWidget(Picture("icons8-video-48.png"), 0, Qt.AlignVCenter)
        lab = QLabel("Memory assigned to iGPU")
        lab.setObjectName("title")
        row.addWidget(lab)
        row.addStretch(1)
        self.apu = combo(px(40))
        self.apu.setFixedWidth(px(309))
        for o, text in zip(opts, screenpad.apu_labels(opts), strict=False):
            self.apu.addItem(text, o)
        self.apu.setCurrentIndex(max(0, self.apu.findData(screenpad.APU_MEM.get())))
        self.apu.currentIndexChanged.connect(self.set_apu)
        row.addWidget(self.apu)
        w = QWidget()
        w.setLayout(row)
        w.setFixedHeight(px(57))
        root.addWidget(w)

    def set_apu(self, _i):
        prev = screenpad.APU_MEM.get()
        self._hw(screenpad.APU_MEM, int(self.apu.currentData()),
                 revert=lambda: self._set_combo(self.apu, prev),
                 done=lambda: QMessageBox.information(
                     self, "Memory assigned to iGPU",
                     "Restart the computer for the new iGPU memory size to take effect."))

    def optimal_combo(self):
        """panelOptimalBrightness: Off / On always / On battery (ScreenControl.SetOptimalBrightness)."""
        from ..backend import display
        cur = display.optimal_brightness()
        if cur is None:
            return
        row = QHBoxLayout()
        row.setContentsMargins(px(5), px(3), 0, px(3))
        row.addWidget(QLabel("Optimal display brightness"))
        row.addStretch(1)
        c = combo(px(40))
        c.setFixedWidth(px(309))
        for i, name in enumerate(("Off", "On always", "On battery")):
            c.addItem(name, i)
        saved = self.ctl.cfg.get("optimal_brightness", cur)
        c.setCurrentIndex(saved if saved in (0, 1, 2) else 0)

        def changed(_i):
            v = int(c.currentData())
            self.ctl.cfg["optimal_brightness"] = v
            self.ctl.save()
            from ..events import events
            self._run("Optimal brightness",
                      lambda: display.set_optimal_brightness(v, bool(events().on_battery), self.ctl.armoury))
        c.currentIndexChanged.connect(changed)
        row.addWidget(c)
        self.lay.addLayout(row)

    def _fill_game_modes(self):
        c = self.combo_game
        c.blockSignals(True)
        c.clear()
        for m in self.ctl.modes():
            c.addItem(self.ctl.mode_name(m), m)
        i = c.findData(self.ctl.cfg.get("game_mode_perf", "turbo"))
        c.setCurrentIndex(i if i >= 0 else max(0, c.findData("turbo")))     # a deleted mode: Turbo, as in games.py
        c.blockSignals(False)

    def showEvent(self, e):
        """The window is kept: modes added and MiniLED switched since it was last open."""
        self._fill_game_modes()
        if self.combo_miniled is not None:
            self._set_combo(self.combo_miniled, screenpad.MINI_LED.get())
        super().showEvent(e)

    combo_miniled = None

    def game_mode_row(self):
        """Linux addition: a performance mode while a game runs on AC (services/games.py)."""
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)                # lined up with the checkboxes above
        box = QCheckBox("While a game runs (on charger), switch to")
        box.setFixedHeight(px(42))
        box.setChecked(bool(self.ctl.cfg.get("game_mode")))
        box.setToolTip("Switches mode while a game runs: Steam and Proton games, Windows games under Wine, and "
                       "the programs listed under game_apps in the config file. The previous mode comes back when "
                       "the game exits")
        row.addWidget(box)
        row.addStretch(1)
        c = combo(px(40))
        c.setFixedWidth(px(309))
        self.combo_game = c
        self._fill_game_modes()
        c.setEnabled(box.isChecked())

        def toggled(v):
            self.ctl.cfg["game_mode"] = bool(v)
            self.ctl.save()
            c.setEnabled(bool(v))

        def changed(_i):
            self.ctl.cfg["game_mode_perf"] = c.currentData()
            self.ctl.save()
        box.toggled.connect(toggled)
        c.currentIndexChanged.connect(changed)
        row.addWidget(c)
        self.lay.addLayout(row)

    def miniled_combo(self):
        opts = screenpad.MINI_LED.options()
        from ..backend.display import MINILED_NAMES as names       # kernel numbering
        row = QHBoxLayout()
        row.setContentsMargins(px(5), px(3), 0, px(3))
        row.addWidget(QLabel("MiniLED"))
        row.addStretch(1)
        c = combo(px(40))
        c.setFixedWidth(px(309))
        for v in opts:
            c.addItem(names.get(v, str(v)), v)
        c.setCurrentIndex(max(0, c.findData(screenpad.MINI_LED.get())))
        self.combo_miniled = c

        def changed(_i):
            back = screenpad.MINI_LED.get()
            self._hw(screenpad.MINI_LED, int(c.currentData()), revert=lambda: self._set_combo(c, back))
        c.currentIndexChanged.connect(changed)
        row.addWidget(c)
        self.lay.addLayout(row)

    def _err(self, what, e):
        log.warning("%s: %s", what, e)
        QMessageBox.warning(self, "Extra", errors.explain(what, e))

    def _run(self, what, fn):
        """Quick changes (asusd, config), on the GUI thread."""
        try:
            fn()
        except Exception as e:
            self._err(what, e)

    def _bg(self, what, fn, revert=None, done=None):
        """A change that can block (the root helper's password prompt, cardwire, kwriteconfig) on a worker thread.
        If it fails, the control is put back (`revert`, or the checkbox that was clicked) and the error shown."""
        from .peripherals_widgets import Background
        box = self._origin
        if revert is None and box is not None:
            revert = lambda: self._set_check(box, not box.isChecked())      # noqa: E731
        job = Background()
        self._jobs.add(job)

        def finished(res):
            self._jobs.discard(job)
            if isinstance(res, Exception):
                if revert:
                    revert()
                self._err(what, res)
            elif done:
                done()
        job.done.connect(finished)
        job.run(fn)

    @staticmethod
    def _set_check(box, on):
        box.blockSignals(True)
        box.setChecked(on)
        box.blockSignals(False)

    @staticmethod
    def _set_combo(c, data):
        c.blockSignals(True)
        c.setCurrentIndex(max(0, c.findData(data)))
        c.blockSignals(False)

    HW_LABELS = {"boot_sound": "Boot Sound", "mcu_powersave": "MCU power saving", "apu_mem": "Memory assigned to iGPU",
                 "mini_led_mode": "MiniLED mode"}

    def _hw(self, attr, v, revert=None, done=None):
        self._bg(self.HW_LABELS.get(attr.key, attr.key.replace("_", " ").capitalize()),
                 lambda: attr.set(v, self.ctl.armoury), revert, done)

    def set_cfg(self, key, v):
        self.ctl.cfg[key] = bool(v)
        self.ctl.save()

    def set_smart(self, v):
        from ..backend import gfx

        def saved():
            self.ctl.cfg["cw_smart"] = bool(v)          # only once cardwire took it
            self.ctl.save()
        self._bg("Smart mode", lambda: gfx.set_standard_smart(bool(v)), done=saved)

    def smart_apps(self):
        from .smart_apps import SmartApps
        SmartApps(self).exec()

    # ------------------------------------------------------------ Linux: diagnostics, conflicting tools
    def diagnostics_row(self, lay):
        row = QHBoxLayout()
        row.setContentsMargins(0, px(5), 0, px(5))
        copy = RButton("Copy diagnostics", secondary=True, height=px(41))
        copy.setFixedWidth(px(300))
        copy.setToolTip("Copies what the app sees on this laptop (model, kernel, GPU, audio, services, recent log) "
                        "for a bug report. Host and user names are left out. Nothing is sent")
        copy.clicked.connect(self.copy_diagnostics)
        bug = RButton("Report a bug", secondary=True, height=px(41))
        bug.setFixedWidth(px(300))
        bug.setToolTip("Opens a new GitHub issue in the browser; paste the diagnostics into it")
        bug.clicked.connect(self.report_bug)
        row.addWidget(copy)
        row.addSpacing(px(10))
        row.addWidget(bug)
        row.addStretch(1)
        lay.addLayout(row)

    def copy_diagnostics(self):
        from PySide6.QtGui import QGuiApplication

        from ..backend import diagnostics
        from .peripherals_widgets import Background
        self._diag = Background()             # journalctl / pactl can take a few seconds

        def done(res):
            if isinstance(res, Exception):
                QMessageBox.warning(self, "Diagnostics", str(res))
                return
            QGuiApplication.clipboard().setText(res)
            QMessageBox.information(self, "Diagnostics", "Copied. Paste it into the GitHub issue.\n\n"
                                    "From a terminal: ghelper-linux --diagnostics")
        self._diag.done.connect(done)
        self._diag.run(lambda: diagnostics.build(dict(self.ctl.cfg)))

    def report_bug(self):
        from ..backend import diagnostics
        webbrowser.open(diagnostics.issue_url())

    def check_conflicts(self):
        from ..backend import conflicts
        from .peripherals_widgets import Background
        self._cbg = Background()
        self._cbg.done.connect(self._show_conflicts)
        limit = self.ctl.cfg.get("charge_limit")
        self._cbg.run(lambda: conflicts.find(limit))

    def _show_conflicts(self, found):
        while self.conflicts.count():                  # rows are layouts of widgets
            row = self.conflicts.takeAt(0).layout()
            while row is not None and row.count():
                w = row.takeAt(0).widget()
                if w:
                    w.deleteLater()
        if isinstance(found, Exception) or not found:
            return
        for c in found:
            row = QHBoxLayout()
            row.setContentsMargins(0, px(4), 0, px(4))
            text = QLabel(f"⚠ {c.text}")
            text.setWordWrap(True)
            text.setStyleSheet("color: #e0a030;")
            row.addWidget(text, 1)
            if c.fix:
                b = RButton(c.fix, secondary=True, height=px(41))      # as tall as the other Extra buttons
                b.setMinimumWidth(px(300))
                b.setToolTip("Asks for your password. Undo it with systemctl enable --now " + c.key
                             if c.key.endswith(".service") else "Asks for your password")
                b.clicked.connect(lambda _=False, c=c: self.fix_conflict(c))
                row.addWidget(b)
            self.conflicts.addLayout(row)

    def fix_conflict(self, c):
        from ..backend import conflicts
        from .peripherals_widgets import Background
        self._fbg = Background()

        def done(res):
            if isinstance(res, Exception):
                self._err(c.fix, res)
            self.check_conflicts()
        self._fbg.done.connect(done)
        limit = self.ctl.cfg.get("charge_limit")
        again = (lambda: self.ctl.set_charge_limit(int(limit))) if limit else None
        self._fbg.run(lambda: conflicts.fix(c, again))

    def copy_xgm_report(self):
        """journalctl and PCI probes take seconds: built on a worker, copied on the GUI thread."""
        from PySide6.QtGui import QGuiApplication

        from ..backend import xgm_report
        from .peripherals_widgets import Background
        self._xbg = Background()

        def done(res):
            if isinstance(res, Exception):
                QMessageBox.warning(self, "XG Mobile report", str(res))
                return
            QGuiApplication.clipboard().setText(res)
            QMessageBox.information(self, "XG Mobile report", "Copied. Paste it into the GitHub issue.\n\n"
                                    "From a terminal: ghelper-linux --xgm-report")
        self._xbg.done.connect(done)
        self._xbg.run(xgm_report.build)

    def set_xgm_light(self, v):
        """CheckXGM_CheckedChanged."""
        from ..backend import xgm
        self.ctl.cfg["xmg_light"] = int(bool(v))
        self.ctl.save()
        self._bg("XG Mobile light", lambda: xgm.set_light(bool(v)))

    def set_fnlock(self, v):
        self._bg("Fn-Lock", lambda: toggles.fnlock_set(bool(v), self.ctl.model.is_inverted_fn_lock),
                 done=lambda: self.set_cfg("fn_lock", v))

    def set_no_overdrive(self, v):
        self.ctl.cfg["no_overdrive"] = bool(v)
        self.ctl.save()
        if v:
            self._bg("Screen overdrive", lambda: self.ctl.armoury.set("panel_overdrive", 0))

    def set_topmost(self, v):
        self.ctl.cfg["topmost"] = bool(v)
        self.ctl.save()
        kwin.load(topmost=bool(v))
