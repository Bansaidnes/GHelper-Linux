"""Battery health and the one-time full charge (app/Battery/BatteryControl.cs, HardwareControl.RefreshBatteryHealth).

Health is full-charge capacity over design capacity, from the kernel's power_supply attributes (energy_* in uWh, or
charge_* in uAh scaled by the design voltage). Windows' `powercfg /batteryreport` has no Linux twin; `report()` lists
the same numbers (capacities, cycle count, wear) for the "battery report" dialog."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass

from .. import sysfs
from . import sensors

log = logging.getLogger("ghelper")


@dataclass
class BatteryInfo:
    path: str
    design_wh: float | None = None
    full_wh: float | None = None
    now_wh: float | None = None
    cycles: int | None = None
    status: str = ""
    manufacturer: str = ""
    model: str = ""
    technology: str = ""
    voltage_v: float | None = None
    percent: int | None = None

    @property
    def health(self) -> float | None:
        """Battery Health in percent (None when the kernel gives no design capacity)."""
        if self.design_wh and self.full_wh:
            return min(100.0, self.full_wh * 100 / self.design_wh)
        return None


def read(path: str | None = None) -> BatteryInfo | None:
    if path is None:
        bats = sensors.batteries()
        if not bats:
            return None
        path = bats[0]
    volt = sysfs.read_int(f"{path}/voltage_min_design") or sysfs.read_int(f"{path}/voltage_now")

    def wh(energy_attr: str, charge_attr: str) -> float | None:
        e = sysfs.read_int(f"{path}/{energy_attr}")
        if e:
            return e / 1e6
        c = sysfs.read_int(f"{path}/{charge_attr}")
        return c * volt / 1e12 if c and volt else None

    return BatteryInfo(
        path=path, design_wh=wh("energy_full_design", "charge_full_design"), full_wh=wh("energy_full", "charge_full"),
        now_wh=wh("energy_now", "charge_now"), cycles=sysfs.read_int(f"{path}/cycle_count"),
        status=sysfs.read(f"{path}/status", "") or "", manufacturer=sysfs.read(f"{path}/manufacturer", "") or "",
        model=sysfs.read(f"{path}/model_name", "") or "", technology=sysfs.read(f"{path}/technology", "") or "",
        voltage_v=volt / 1e6 if volt else None, percent=sysfs.read_int(f"{path}/capacity"))


def health_text(info: BatteryInfo | None) -> str:
    """'Battery Health: 93.4%' (shown while hovering the charge label)."""
    h = info.health if info else None
    return f"Battery Health: {round(h, 1)}%" if h is not None else ""


def charge_text(info: BatteryInfo | None, watt_hours: bool, pct: int | None) -> str:
    """The charge label: 'Charge: 41%' or, with the Wh toggle (HardwareControl.chargeWatt), 'Charge: 38.2Wh'."""
    if watt_hours and info and info.now_wh is not None:
        return f"Charge: {round(info.now_wh, 1)}Wh"
    return f"Charge: {pct}%" if pct is not None else ""


def report(info: BatteryInfo | None, limit: int | None = None) -> str:
    """The battery report (BatteryControl.BatteryReport opened powercfg's HTML report)."""
    if info is None:
        return "No battery found."
    rows = [("Battery", " ".join(x for x in (info.manufacturer, info.model) if x) or info.path.rsplit("/", 1)[-1]),
            ("Chemistry", info.technology or None),
            ("Status", info.status or None),
            ("Charge", f"{info.percent}%" if info.percent is not None else None),
            ("Charge limit", f"{limit}%" if limit else None),
            ("Design capacity", f"{info.design_wh:.1f} Wh" if info.design_wh else None),
            ("Full charge capacity", f"{info.full_wh:.1f} Wh" if info.full_wh else None),
            ("Battery health", f"{info.health:.1f}%" if info.health is not None else None),
            ("Wear", f"{100 - info.health:.1f}%" if info.health is not None else None),
            ("Cycle count", str(info.cycles) if info.cycles else None),
            ("Voltage", f"{info.voltage_v:.2f} V" if info.voltage_v else None)]
    return "\n".join(f"{k}: {v}" for k, v in rows if v)


class FullCharge:
    """BatteryControl.chargeFull: 'charge to 100% once'. While on, the limit is 100; it goes back to the saved limit
    when the battery is full or the button is pressed again. (asusd also restores its own limit after a one-shot.)"""

    VERIFY_S = 600

    def __init__(self, ctl):
        self.ctl = ctl
        self._verify_until = 0.0

    @property
    def on(self) -> bool:
        return bool(self.ctl.cfg.get("charge_full"))

    def _set(self, on: bool):
        self.ctl.cfg["charge_full"] = int(on)
        self.ctl.save()

    def saved_limit(self) -> int | None:
        v = self.ctl.cfg.get("charge_limit")
        return self.ctl.model.snap_charge_limit(int(v)) if v and 40 <= int(v) <= 100 else None

    def toggle(self):
        if self.on:
            self.restore()
        else:
            if self.saved_limit() is None:          # set outside the app: remember it, or there's nothing to go back to
                try:
                    now = self.ctl.platform.charge_limit()
                    if now and 40 <= int(now) < 100:
                        self.ctl.cfg["charge_limit"] = int(now)
                except Exception as e:  # noqa: BLE001
                    log.info("charge limit before the full charge: %s", e)
            self.ctl.platform.full_charge_once()
            self._set(True)

    def restore(self):
        """SetBatteryChargeLimit(): back to the saved limit."""
        self._set(False)
        lim = self.saved_limit()
        if lim is not None:
            self.ctl.platform.set_charge_limit(lim)
            self._verify_until = time.monotonic() + self.VERIFY_S

    def tick(self, percent: int | None):
        """HardwareControl: capacity above 99 ends the full charge. asusd restores a limit of its own after its
        one-shot, which can be a reset value (asusctl #437/#439): ours is checked again for a while after."""
        if self.on and percent is not None and percent > 99:
            log.info("Battery fully charged")
            try:
                self.restore()
            except Exception as e:  # noqa: BLE001
                log.warning("charge limit restore: %s", e)
        elif self._verify_until and time.monotonic() < self._verify_until:
            lim = self.saved_limit()
            try:
                if lim is not None and self.ctl.platform.charge_limit() != lim:
                    log.info("charge limit changed after the full charge: back to %s%%", lim)
                    self.ctl.platform.set_charge_limit(lim)
            except Exception as e:  # noqa: BLE001
                log.info("charge limit check: %s", e)
        elif self._verify_until:
            self._verify_until = 0.0

    def auto(self, init: bool = False):
        """BatteryControl.AutoBattery: at start and when the power source changes apply the saved limit (or the
        full charge again, when it was running)."""
        if self.on and not init:
            self.ctl.platform.full_charge_once()
        else:
            if self.on:
                self._set(False)
            lim = self.saved_limit()
            if lim is not None:
                self.ctl.platform.set_charge_limit(lim)
