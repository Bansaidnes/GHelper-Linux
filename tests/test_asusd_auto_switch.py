"""asusd applies a per-source profile the moment it's written, on either power source: the app must only
write what changed, and leave the current source's profile written last."""
from ghelper_linux.backend import asusd

NAMES = {asusd.PROFILE_QUIET: "silent", asusd.PROFILE_BALANCED: "balanced", asusd.PROFILE_PERFORMANCE: "turbo"}


def _platform(monkeypatch, state):
    writes = []
    props = {"ChangePlatformProfileOnAc": True, "ChangePlatformProfileOnBattery": True,
             "PlatformProfileOnAc": asusd.MODE_TO_PROFILE[state["ac"]],
             "PlatformProfileOnBattery": asusd.MODE_TO_PROFILE[state["bat"]]}
    monkeypatch.setattr(asusd, "_get", lambda path, iface, prop: props[prop])

    def fake_set(path, iface, prop, value):
        props[prop] = value
        writes.append((prop, NAMES.get(int(value), bool(value)) if prop.startswith("PlatformProfile") else bool(value)))
    monkeypatch.setattr(asusd, "_set", fake_set)
    p = asusd.Platform.__new__(asusd.Platform)
    monkeypatch.setattr(p, "profile_for", lambda mode: asusd.MODE_TO_PROFILE[mode], raising=False)
    return p, writes


def test_on_ac_a_mode_change_never_touches_the_battery_profile(monkeypatch):
    p, writes = _platform(monkeypatch, {"ac": "balanced", "bat": "silent"})
    p.set_auto_switch(True, True, "turbo", "silent", using_battery=False)
    assert writes == [("PlatformProfileOnAc", "turbo")]


def test_nothing_written_when_nothing_changed(monkeypatch):
    p, writes = _platform(monkeypatch, {"ac": "turbo", "bat": "silent"})
    p.set_auto_switch(True, True, "turbo", "silent", using_battery=False)
    assert writes == []


def test_changing_the_other_source_rewrites_the_current_one_last(monkeypatch):
    p, writes = _platform(monkeypatch, {"ac": "turbo", "bat": "silent"})
    p.set_auto_switch(True, True, "balanced", "silent", using_battery=True)
    assert writes == [("PlatformProfileOnAc", "balanced"), ("PlatformProfileOnBattery", "silent")]
