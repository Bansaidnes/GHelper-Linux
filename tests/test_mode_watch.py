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

    def follow_mode(self, m):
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


def test_a_custom_mode_comes_back_on_a_charger_change(monkeypatch):
    """asusd puts the battery's profile (Silent) in place itself; the mode used on battery was a custom one on it."""
    ctl = Ctl(base="silent", mine="turbo")
    ctl.cfg.update(mode_ac="turbo", mode_battery="custom3", modes={"custom3": {"base": "silent", "name": "Travel"}})
    ctl.mode_name = lambda m: ctl.cfg["modes"][m]["name"] if m in ctl.cfg["modes"] else m
    monkeypatch.setattr("ghelper_linux.backend.sensors.on_battery", lambda: True)
    w, shown = watch(monkeypatch, ctl, ["performance", "quiet"])
    w.on_tick()
    assert ctl.set == ["custom3"] and shown == ["Travel mode"]


def test_the_apps_own_short_mode_hops_are_not_a_choice(monkeypatch):
    """The mode reset (GA403U*) and Balanced before sleep (GU605M*) used to be saved as the user's mode."""
    ctl = Ctl(base="balanced", mine="turbo")
    ctl.mode_hops = 1
    w, shown = watch(monkeypatch, ctl, ["performance", "balanced"])
    w.on_tick()
    assert shown == [] and ctl.set == []


def test_a_new_power_source_is_handled_before_the_mode_change(monkeypatch):
    from ghelper_linux import events
    order = []
    ev = SimpleNamespace(on_battery=False, poll=lambda: order.append("charger"))
    monkeypatch.setattr(events, "_events", ev)
    monkeypatch.setattr("ghelper_linux.backend.sensors.on_battery", lambda: True)
    ctl = Ctl(base="silent", mine="turbo")
    ctl.follow_mode = lambda m: order.append(m)
    w, _ = watch(monkeypatch, ctl, ["performance", "quiet"])
    w.on_tick()
    assert order == ["charger", "silent"]


def test_no_change_and_pending_cycle_do_nothing(monkeypatch):
    ctl = Ctl(base="turbo", mine="balanced")
    w, shown = watch(monkeypatch, ctl, ["balanced", "balanced", "performance"])
    w.on_tick()                                        # same profile: nothing read
    ctl._cycle_pending = "turbo"
    w.on_tick()                                        # the app's own delayed cycle is about to apply
    assert shown == [] and ctl.set == []
