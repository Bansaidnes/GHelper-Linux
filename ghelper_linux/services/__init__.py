"""Background services: features that run while the app sits in the tray (software lighting modes,
AniMe/Slash animations, Ally Auto-TDP, peripherals polling...). Register a factory in a module listed in
services/registry.py; app.py starts every service once, with the Controller, after the main window.

    from ghelper_linux.services import Service, register

    class Heatmap(Service):
        def start(self): ...
        def stop(self): ...
    register(Heatmap)

Services subscribe to ghelper_linux.events.events() for power/resume/lid/tick and must never raise.
"""
from __future__ import annotations

import logging

log = logging.getLogger("ghelper")
_FACTORIES: list = []
_running: list = []


class Service:
    def __init__(self, ctl):
        self.ctl = ctl

    def start(self):
        pass

    def stop(self):
        pass


def register(factory):
    if factory not in _FACTORIES:
        _FACTORIES.append(factory)
    return factory


def start_all(ctl):
    try:
        from . import registry  # noqa: F401 - imports register the services
    except ImportError:
        pass
    for f in _FACTORIES:
        try:
            s = f(ctl)
            s.start()
            _running.append(s)
        except Exception:  # noqa: BLE001
            log.exception("service %s", getattr(f, "__name__", f))


def stop_all():
    while _running:
        s = _running.pop()
        try:
            s.stop()
        except Exception:  # noqa: BLE001
            log.exception("stop %s", type(s).__name__)


def running(cls):
    """The running instance of a service class, if any (windows use this to talk to their service)."""
    return next((s for s in _running if isinstance(s, cls)), None)
