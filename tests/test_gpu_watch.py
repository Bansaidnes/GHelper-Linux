"""dGPU kept awake on battery, and the dGPU falling off the bus."""
from types import SimpleNamespace as NS

import pytest

from ghelper_linux.backend import gfx
from ghelper_linux.desktop import base
from ghelper_linux.services import gpu_watch as gw


@pytest.fixture
def alerts(monkeypatch):
    out = []
    monkeypatch.setattr(base, "alert", lambda title, text, icon="": out.append((title, text)))
    return out


def test_awake_apps_only_when_powered_and_not_eco(monkeypatch):
    monkeypatch.setattr(gfx, "gpu_processes", lambda: [(1, "chrome"), (2, "chrome"), (3, "qemu-system-x86")])
    monkeypatch.setattr(gw, "dgpu_awake", lambda: True)
    assert gw.awake_apps("standard") == ["chrome", "qemu-system-x86"]
    assert gw.awake_apps("eco") == []
    monkeypatch.setattr(gw, "dgpu_awake", lambda: False)      # asleep (D3cold) although held: nothing to say
    assert gw.awake_apps("standard") == []


def test_each_app_is_named_once_per_session(monkeypatch, alerts):
    apps = [["chrome"], ["chrome"], ["chrome", "steam"]]
    monkeypatch.setattr(gw, "awake_apps", lambda mode: apps.pop(0))
    n = gw.AwakeNotice(None)
    for _ in range(3):
        n.check("standard")
    assert [t for _title, t in alerts] == [
        "chrome keeps the NVIDIA GPU awake. Eco mode, or closing it, saves battery.",
        "steam keeps the NVIDIA GPU awake. Eco mode, or closing it, saves battery."]


def test_first_look_a_minute_after_unplugging_then_once_a_minute(monkeypatch):
    """Not in the same poll as the unplug: Optimized may be stopping those apps for Eco right then."""
    n = gw.AwakeNotice(None)
    started = []
    monkeypatch.setattr(gfx, "mode", lambda: "standard")
    monkeypatch.setattr(gw.threading, "Thread", lambda target, args, daemon: NS(start=lambda: started.append(args)))
    t = [1000.0]
    monkeypatch.setattr(gw.time, "monotonic", lambda: t[0])
    n.on_tick(NS(on_battery=False))
    t[0] += 120
    n.on_tick(NS(on_battery=True))                  # unplugged now
    t[0] += 30
    n.on_tick(NS(on_battery=True))
    assert started == []
    t[0] += 31
    n.on_tick(NS(on_battery=True))
    t[0] += 30
    n.on_tick(NS(on_battery=True))
    t[0] += 31
    n.on_tick(NS(on_battery=True))
    assert started == [("standard",), ("standard",)]


@pytest.mark.parametrize("line", [
    "NVRM: Xid (PCI:0000:01:00): 79, pid=1234, name=chrome, GPU has fallen off the bus.",
    "NVRM: GPU 0000:01:00.0: GPU has fallen off the bus.",
])
def test_fallen_off_the_bus_told_once(line, alerts):
    w = gw.FallenWatch(None)
    w.on_line("NVRM: Xid (PCI:0000:01:00): 13, Graphics Exception")      # other Xids: nothing
    w.on_line(line)
    w.on_line(line)
    assert len(alerts) == 1 and "restart" in alerts[0][1]
