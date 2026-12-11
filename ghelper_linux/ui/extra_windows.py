"""Imports that register additional windows (one line per window module)."""
from .windows import register as _register_matrix

_register_matrix("matrix", lambda ctl: __import__("ghelper_linux.ui.matrix", fromlist=["MatrixWindow"]).MatrixWindow(ctl))

# lighting (Aura per-key editor)
from . import aura_keys  # noqa: F401,E402

# --- ally: Handheld (controller bindings) window
from .windows import register as _register_handheld  # noqa: E402

_register_handheld("handheld", lambda ctl: __import__("ghelper_linux.ui.handheld", fromlist=["HandheldWindow"]).HandheldWindow(ctl))
# --- end ally

# peripherals (ASUS mouse and headset settings)
from . import peripherals as _peripherals_ui  # noqa: F401,E402
from .windows import register as _register_peripherals  # noqa: E402

_register_peripherals("mouse", lambda ctl: _peripherals_ui.window_for(ctl, 0))
_register_peripherals("mouse2", lambda ctl: _peripherals_ui.window_for(ctl, 1))
_register_peripherals("headset", lambda ctl: __import__("ghelper_linux.ui.headset",
                                                         fromlist=["window_for"]).window_for(ctl, 0))

# shell (hardware overlay settings)
from ..overlay.window import register as _register_overlay  # noqa: E402

_register_overlay()

# speakers (Speakers > Equalizer, 2024+ Zephyrus G14/G16)
from .windows import register as _register_speakers  # noqa: E402

_register_speakers("speakers", lambda ctl: __import__("ghelper_linux.ui.speakers", fromlist=["SpeakersWindow"]).SpeakersWindow(ctl))
