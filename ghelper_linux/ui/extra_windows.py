"""Imports that register additional windows (one line per window module)."""
from .windows import register as _register_matrix

_register_matrix("matrix", lambda ctl: __import__("ghelper_linux.ui.matrix", fromlist=["MatrixWindow"]).MatrixWindow(ctl))

# lighting (Aura per-key editor)
from . import aura_keys  # noqa: F401,E402
