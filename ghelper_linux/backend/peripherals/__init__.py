"""ASUS peripherals (mice and headsets) over hidraw: the port of app/Peripherals/. See docs/NOT-PORTED.md."""
from .headset import HEADSETS, AsusHeadset, DeltaS, LightMode
from .models import DETECT, MODELS, OMNI_MODELS
from .mouse import AsusMouse
from .provider import Peripherals, peripherals, reset
from .spec import MouseSpec

__all__ = ["AsusHeadset", "DeltaS", "HEADSETS", "LightMode", "AsusMouse", "MouseSpec", "MODELS", "OMNI_MODELS", "DETECT", "Peripherals", "peripherals", "reset"]
