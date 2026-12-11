"""Fn+F5 on recent kernels: asus-wmi cycles platform_profile itself, so the app follows the change (services/mode_watch)."""
from types import SimpleNamespace

from ghelper_linux.services import mode_watch


class Ctl:
    def __init__(self, base, mine):
        self.cfg = {"performance_mode": mine}
        self.platform = SimpleNamespace(mode=lambda: base)
        self._cycle_pending = None
        self.calibrating = False
        self.set = []

    def mode_name(self, m):
        return {"silent": "Silent", "balanced": "Balanced", "turbo": "Turbo"}[m]

    def set_mode(self, m):
        self.set.append(m)
        self.cfg["performance_mode"] = m


def watch(monkeypatch, ctl, profiles):
    seq = iter(profiles)
    monkeypatch.setattr(mode_watch, "read_profile", lambda: next(seq))
    shown = []
    monkeypatch.setattr("ghelper_linux.osd.show", lambda text, icon="speedometer": shown.append(text))
    monkeypatch.setattr(mode_watch.threading, "Thread", lambda target, daemon: SimpleNamespace(start=target))
    return mode_watch.ModeWatch(ctl), shown


def test_fn_f5_in_the_kernel_shows_the_popup_and_applies_the_mode(monkeypatch):
    ctl = Ctl(base="turbo", mine="balanced")
    w, shown = watch(monkeypatch, ctl, ["balanced", "performance"])
    w.on_tick()
    assert shown == ["Turbo mode"] and ctl.set == ["turbo"]


def test_the_apps_own_switch_is_not_reported_again(monkeypatch):
    ctl = Ctl(base="turbo", mine="turbo")
    w, shown = watch(monkeypatch, ctl, ["balanced", "performance"])
    w.on_tick()
    assert shown == [] and ctl.set == []


def test_a_custom_mode_on_the_same_base_stays(monkeypatch):
    ctl = Ctl(base="turbo", mine="custom1")
    ctl.cfg["custom_modes"] = None
    monkeypatch.setattr("ghelper_linux.backend.power.exists", lambda cfg, m: True)
    monkeypatch.setattr("ghelper_linux.backend.power.base", lambda cfg, m: "turbo")
    w, shown = watch(monkeypatch, ctl, ["balanced", "performance"])
    w.on_tick()
    assert shown == [] and ctl.set == []


def test_no_change_and_pending_cycle_do_nothing(monkeypatch):
    ctl = Ctl(base="turbo", mine="balanced")
    w, shown = watch(monkeypatch, ctl, ["balanced", "balanced", "performance"])
    w.on_tick()                                        # same profile: nothing read
    ctl._cycle_pending = "turbo"
    w.on_tick()                                        # the app's own delayed cycle is about to apply
    assert shown == [] and ctl.set == []
