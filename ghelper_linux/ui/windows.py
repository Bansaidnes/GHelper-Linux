"""Registry of secondary windows, so workstreams add windows without editing app.py.

    from .windows import register
    register("matrix", lambda ctl: MatrixWindow(ctl))

app.open(name) / the IPC message "open:<name>" / simulate.make() all look windows up here.
"""
from __future__ import annotations

from typing import Callable

_FACTORIES: dict[str, Callable] = {}


def register(name: str, factory: Callable):
    _FACTORIES[name] = factory


def names() -> list[str]:
    _load_builtin()
    return list(_FACTORIES)


def create(name: str, ctl):
    _load_builtin()
    if name not in _FACTORIES:
        raise KeyError(name)
    return _FACTORIES[name](ctl)


_loaded = False


def _load_builtin():
    global _loaded
    if _loaded:
        return
    _loaded = True

    def fans(ctl):
        from .fans import FansWindow
        return FansWindow(ctl)

    def extra(ctl):
        from .extra import ExtraWindow
        return ExtraWindow(ctl)

    def slash(ctl):
        from .slash import SlashWindow
        return SlashWindow(ctl)

    def updates(ctl):
        from .updates import UpdatesWindow
        return UpdatesWindow(ctl)

    for n, f in (("fans", fans), ("extra", extra), ("slash", slash), ("updates", updates)):
        _FACTORIES.setdefault(n, f)
    # windows added by later workstreams register themselves in ui/extra_windows.py
    try:
        from . import extra_windows  # noqa: F401
    except ImportError:
        pass
