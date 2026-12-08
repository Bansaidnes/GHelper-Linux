"""One record per mouse model: what the model class overrides in app/Peripherals/Mouse/Models/*.cs.

Defaults are AsusMouse's virtual-method defaults. The few protocol quirks (older firmwares that keep the
polling rate, angle snapping and debounce at other offsets, lighting packet layouts, ...) are named in
`quirks` and `light_read` / `light_write`, and implemented once in mouse.py."""
from __future__ import annotations

from dataclasses import dataclass, field, replace

from .values import Mode, PollingRate, Zone

HZ = PollingRate
R4 = (HZ.HZ125, HZ.HZ250, HZ.HZ500, HZ.HZ1000)
ALL_MODES = frozenset(Mode)


@dataclass(frozen=True)
class MouseSpec:
    name: str
    pid: int
    vid: int = 0x0B05
    iface: int | None = None        # USB interface (upstream "mi_NN"); None: found by report id only
    wireless: bool = False
    report_id: int = 0
    packet_size: int = 65           # USBPacketSize(): report id byte included
    omni: bool = False              # a mouse behind the 0x1ACE receiver (interface 2, report 0x03)
    icon: str = "mouse"             # "mouse" | "dock"
    # --- profiles / DPI
    profiles: int = 1
    has_profiles: bool = True
    dpi_profiles: int = 0
    max_dpi: int = 2000
    min_dpi: int = 100
    dpi_inc: int = 50
    xy_dpi: bool = False
    dpi_colors: bool = False
    change_dpi_count: bool = False
    dpi_switch: bool | None = None  # CanChangeDPIProfile(); None: dpi_profiles > 1
    # --- polling
    polling: tuple = ()
    booster: bool = False           # OMNI "booster": 125..8000 Hz
    # --- battery / energy
    has_battery: bool = True
    auto_off: bool = False
    low_batt: bool = False
    low_batt_step: int = 10
    low_batt_max: int = 50
    battery_scale: int = 1          # some firmwares report 0..4 (25 % steps)
    lowbatt_scale: int = 1
    # --- performance
    angle_snap: bool = False
    angle_tune: bool = False
    tune_step: int = 1
    tune_min: int = -20
    tune_max: int = 20
    lift_off: bool = False
    debounce: bool = False
    accel: bool = False
    decel: bool = False
    max_accel: int = 0
    max_decel: int = 0
    motion_sync: bool = False
    zone_mode: bool = False
    # --- lighting
    rgb: bool = False
    max_brightness: int = 100
    zones: tuple = (Zone.LOGO,)
    modes: frozenset = ALL_MODES
    zone_any_mode: bool = False     # IsLightingModeSupportedForZone() always true
    react_index: int = 0x04
    off_index: int | None = None    # firmware byte for Off when not 0xF0
    light_read: str = "zone"        # zone | multi | pink | balteus | none
    light_extras: bool = False      # multi: direction/random/speed at 21/22/23
    light_write: str = "std"        # std | gladius | pink | impact | balteus | dock
    # --- buttons
    bindings: str = "default"       # key into bindings.GROUPS ("" = no bindings panel)
    slots: str = "std"
    write_only: frozenset = frozenset()
    bindings_read: str = "std"      # std | chakramx | spathax
    speed_shift: bool = False
    quirks: frozenset = field(default_factory=frozenset)

    # ------------------------------------------------------------------ derived
    @property
    def has_rgb(self) -> bool:
        return self.rgb

    def variant(self, **kw) -> MouseSpec:
        return replace(self, **kw)


def q(*names) -> frozenset:
    return frozenset(names)


# quirk names (see mouse.py): poll9, poll_cmd02, angle13, angle_cmd04, debounce11, debounce_cmd03,
# liftoff5, profile_10_11, carry_power, dpi_plus1, dpi_alt_cmds
LEGACY = q("poll9", "poll_cmd02", "angle13", "angle_cmd04", "debounce11", "debounce_cmd03")
