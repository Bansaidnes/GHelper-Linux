"""One import per service module (each module calls services.register on import)."""
from . import lighting  # noqa: F401
from . import matrix  # noqa: F401 - AniMe Matrix / Slash control
from . import input  # noqa: F401 - tablet-mode switch
from . import ally  # noqa: F401 - ROG Ally controller
from . import peripherals  # noqa: F401 - ASUS mice hotplug and battery
from . import display  # noqa: F401 - Auto refresh, overdrive, visual mode restore
from . import xgm  # noqa: F401 - XG Mobile dock handshake and light
from . import gpu_watch  # noqa: F401 - dGPU kept awake on battery, dGPU fell off the bus
from . import games  # noqa: F401 - performance mode while a game runs
from . import mode_watch  # noqa: F401 - Fn+F5 and other mode changes made outside the app
from . import speakers  # noqa: F401 - re-pin speaker hardware levels on login and resume
