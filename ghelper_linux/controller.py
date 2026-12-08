"""The G-Helper behaviour, independent of the UI: switching modes and applying each
mode's saved power limits / GPU offsets, Optimized GPU mode and Auto refresh rate
when the charger is plugged or unplugged."""
from __future__ import annotations

import logging

from . import config, model
from .backend import asusd, display, gfx, nvgpu, platform_sysfs, sensors
from .backend.aura import Lighting
from .idle import IdleWatcher

log = logging.getLogger("ghelper")

# asus-armoury keys shown in Fans + Power, in G-Helper order
CPU_LIMITS = [("ppt_pl1_spl", "SPL"), ("ppt_pl2_sppt", "SPPT"), ("ppt_fppt", "FPPT")]
GPU_LIMITS = [("nv_dynamic_boost", "Dynamic Boost"), ("nv_temp_target", "Thermal Target"), ("nv_tgp", "GPU Power")]


class Controller:
    def __init__(self):
        self.cfg = config.load()
        self.model = model.current(self.cfg)
        self.backend = "asusd" if asusd.available()[0] or not platform_sysfs.available() else "sysfs"
        if self.backend == "asusd":
            self.platform, self.fans, self.armoury = asusd.Platform(), asusd.FanCurves(), asusd.Armoury()
        else:   # no asusd: talk to the kernel directly (root helper for writes)
            self.platform = platform_sysfs.SysfsPlatform()
            self.fans = platform_sysfs.SysfsFanCurves()
            self.armoury = platform_sysfs.SysfsArmoury()
        self.aura = Lighting(self)   # asusd Aura, kernel kbd_rgb_mode or hidraw (backend/aura.py)
        self.slash = asusd.Slash()
        self.anime = asusd.Anime()
        self.backlight = asusd.Backlight()
        self.idle = IdleWatcher(on_idle=self.kbd_idle, on_resume=self.kbd_wake)
        self.kbd_saved = None  # brightness before the idle timeout turned it off

    def save(self):
        config.save(self.cfg)

    # ------------------------------------------------------------ modes
    def mode(self) -> str:
        return self.platform.mode()

    def set_mode(self, mode: str, notify=None):
        self.platform.set_mode(mode)
        self.remember_mode(mode)
        self.apply_mode_settings(mode)
        if notify:
            notify(f"{mode.capitalize()} mode")

    def remember_mode(self, mode: str):
        """G-Helper keeps the last mode separately for plugged in and on battery and restores it when
        the power source changes; asusd does the switching, we keep its per-source profile current."""
        try:
            from .backend.sensors import Sensors
            on_battery = Sensors().read().on_battery
            self.cfg["mode_battery" if on_battery else "mode_ac"] = mode
            self.save()
            if not getattr(self.platform, "native_auto_switch", True):
                return
            a = self.platform.auto_switch()
            ac = a["ac_mode"] if on_battery else mode
            bat = mode if on_battery else a["battery_mode"]
            if (a["on_ac"], a["on_battery"], a["ac_mode"], a["battery_mode"]) != (True, True, ac, bat):
                self.platform.set_auto_switch(True, True, ac, bat)
        except Exception as e:  # noqa: BLE001 - optional nicety
            log.warning("remember mode: %s", e)

    def apply_led_battery(self, on_battery: bool):
        """Extra > Backlight > Battery: keep a zone lit 'awake' on battery or not (asusd has no
        battery state, so the awake flag is switched when the power source changes)."""
        if not self.aura.path:
            return
        awake_cfg, bat_cfg = self.cfg.get("kbd_awake", {}), self.cfg.get("kbd_battery", {})
        if not bat_cfg:
            return
        try:
            for zone, st in self.aura.power_states().items():
                awake = awake_cfg.get(str(zone), st[1]) and (bat_cfg.get(str(zone), True) or not on_battery)
                if st[1] != awake:
                    self.aura.set_power_states(zone, [st[0], awake, st[2], st[3]])
        except asusd.AsusdError as e:
            log.warning("led battery: %s", e)

    def cycle_mode(self, reverse=False, notify=None) -> str:
        nxt = self.platform.next_mode(self.mode(), reverse)
        self.set_mode(nxt, notify)
        return nxt

    def apply_mode_settings(self, mode: str):
        """Re-apply this mode's saved limits/offsets (G-Helper 'Apply Power Limits' / 'Auto Apply')."""
        mc = config.mode_cfg(self.cfg, mode)
        if mc.get("auto_apply_power"):
            keys = self.armoury.keys()
            for key, val in mc.get("limits", {}).items():
                if key in keys:
                    try:
                        self.set_limit(key, int(val))
                    except asusd.AsusdError as e:
                        log.warning("limit %s: %s", key, e)
        if "cpu_boost" in mc:
            try:
                self.set_cpu_boost(bool(mc["cpu_boost"]))
            except Exception as e:
                log.warning("cpu boost: %s", e)
        # G-Helper always applies a mode's GPU clocks when switching to it
        if mc.get("gpu_core") or mc.get("gpu_memory"):
            try:
                nvgpu.apply_offsets(mc.get("gpu_core", 0), mc.get("gpu_memory", 0))
            except Exception as e:  # helper missing, GPU off in Eco, ...
                log.warning("gpu offsets: %s", e)
        if nvgpu.gpu_present() and \
                any(m.get("gpu_clock_limit") for m in self.cfg.get("modes", {}).values()):
            try:
                nvgpu.set_clock_limit(int(mc.get("gpu_clock_limit", 0)))
            except Exception as e:
                log.warning("gpu clock limit: %s", e)

    NO_TURBO = "/sys/devices/system/cpu/intel_pstate/no_turbo"     # Intel: 0 = boost on
    CPUFREQ_BOOST = "/sys/devices/system/cpu/cpufreq/boost"         # AMD / acpi-cpufreq: 1 = boost on

    def cpu_boost(self) -> bool | None:
        for path, on in ((self.NO_TURBO, "0"), (self.CPUFREQ_BOOST, "1")):
            try:
                with open(path) as f:
                    return f.read().strip() == on
            except OSError:
                continue
        return None

    def set_cpu_boost(self, on: bool):
        if self.cpu_boost() is None or self.cpu_boost() == on:
            return
        nvgpu._helper("boost", 1 if on else 0)

    def ensure_tuning(self):
        """asusd refuses power limits unless the current profile has a custom fan curve and
        'PPT group' tuning on (G-Helper likewise ties power limits to the custom curve)."""
        if self.platform.tuning():
            return
        mode = self.mode()
        self.fans.set_enabled(mode, True)  # keeps the profile's current points
        self.platform.set_tuning(True)

    def set_limit(self, key: str, value: int):
        """Write one asus-armoury limit. Unchanged values are skipped: every GPU write makes
        asusd restart nvidia-powerd, and too many restarts make systemd give up on it."""
        self.ensure_tuning()
        if self.armoury.get(key).value == int(value):
            return
        self.armoury.set(key, int(value))

    # ------------------------------------------------------------ battery
    def set_charge_limit(self, pct: int) -> int:
        """Charge limit with upstream's 60/80/100 snapping on models that only accept those."""
        pct = self.model.snap_charge_limit(int(pct))
        self.platform.set_charge_limit(pct)
        self.cfg["charge_limit"] = pct
        self.save()
        return pct

    # ------------------------------------------------------------ GPU mode
    def gpu_mode(self) -> str:
        return "optimized" if self.cfg.get("gpu_auto") else gfx.mode()

    def set_gpu_mode(self, name: str, on_battery: bool) -> str:
        """Returns required user action: nothing / logout / reboot."""
        if name == "optimized":
            self.cfg["gpu_auto"] = True
            self.save()
            target = self.optimized_target(on_battery)
        else:
            self.cfg["gpu_auto"] = False
            self.save()
            target = name
        if gfx.mode() == target:
            return "nothing"
        return gfx.set_mode(target)

    def optimized_target(self, on_battery: bool) -> str:
        """Optimized: Eco on battery (and on a USB-C charger if that option is on), else Standard."""
        if on_battery or (self.cfg.get("gpu_usbc_eco") and sensors.usb_c_power()):
            return "eco"
        return "standard"

    # ------------------------------------------------------------ keyboard timeout
    def update_idle(self, on_battery: bool):
        self.idle.set_timeout(int(self.cfg.get("kbd_timeout_battery" if on_battery else "kbd_timeout_ac", 0)))

    def kbd_idle(self):
        if self.aura.path and self.kbd_saved is None:
            try:
                self.kbd_saved = self.aura.brightness()
                self.aura.set_brightness(0)
            except asusd.AsusdError as e:
                log.warning("kbd idle: %s", e)

    def kbd_wake(self):
        if self.aura.path and self.kbd_saved is not None:
            try:
                self.aura.set_brightness(self.kbd_saved)
            except asusd.AsusdError as e:
                log.warning("kbd wake: %s", e)
            self.kbd_saved = None

    # ------------------------------------------------------------ screen
    def set_refresh(self, which: str, on_battery: bool):
        """which: 'auto' | 'low' | 'high'."""
        self.cfg["screen_auto"] = which == "auto"
        self.save()
        d = display.internal()
        if not d:
            return
        if which == "auto":
            hz = min(d["rates"]) if on_battery else max(d["rates"])
        else:
            hz = min(d["rates"]) if which == "low" else max(d["rates"])
        if d["current"] != hz:
            display.set_rate(hz)

    # ------------------------------------------------------------ power source
    def on_power_change(self, on_battery: bool):
        """Charger plugged/unplugged. asusd switches the performance mode itself; without it the
        mode last used on this power source is restored here (G-Helper's per-source mode memory)."""
        if not getattr(self.platform, "native_auto_switch", True):
            want = self.cfg.get("mode_battery" if on_battery else "mode_ac")
            try:
                if want and want != self.mode():
                    self.platform.set_mode(want)
            except asusd.AsusdError as e:
                log.warning("auto mode: %s", e)
        if self.cfg.get("gpu_auto"):
            try:
                target = self.optimized_target(on_battery)
                if gfx.mode() != target and gfx.pending_action() == "nothing":
                    gfx.set_mode(target)
            except Exception as e:  # noqa: BLE001 - supergfxd missing or refusing
                log.warning("optimized gpu: %s", e)
        if self.cfg.get("screen_auto"):
            try:
                self.set_refresh("auto", on_battery)
            except display.DisplayError as e:
                log.warning("auto refresh: %s", e)
        key = "kbd_brightness_battery" if on_battery else "kbd_brightness_ac"
        if self.aura.path and key in self.cfg:
            try:
                self.aura.set_brightness(int(self.cfg[key]))
            except asusd.AsusdError as e:
                log.warning("kbd brightness: %s", e)
        self.update_idle(on_battery)
        self.apply_led_battery(on_battery)
        try:
            self.apply_mode_settings(self.mode())
        except asusd.AsusdError as e:
            log.warning("mode settings: %s", e)
