"""The G-Helper behaviour, independent of the UI: switching modes and applying each
mode's saved power limits / GPU offsets, Optimized GPU mode and Auto refresh rate
when the charger is plugged or unplugged."""
from __future__ import annotations

import logging
import threading
import time

from . import config, model, sysfs
from .backend import asusd, display, gfx, nvgpu, platform_sysfs, power, power_profiles, ryzen, sensors
from .backend.aura import Lighting
from .idle import IdleWatcher

log = logging.getLogger("ghelper")

# asus-armoury keys shown in Fans + Power, in G-Helper order (see backend/power.py for the full mapping)
CPU_LIMITS = [("ppt_pl1_spl", "SPL"), ("ppt_pl2_sppt", "SPPT"), ("ppt_pl3_fppt", "FPPT")]
GPU_LIMITS = [("nv_dynamic_boost", "Dynamic Boost"), ("nv_temp_target", "Thermal Target"), ("nv_tgp", "GPU Power")]


class Controller:
    def __init__(self):
        self.cfg = config.load()
        gfx.standard_smart = bool(self.cfg.get("cw_smart"))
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
        self.kbd_saved = None       # the backlight level to go back to once nothing keeps it off
        self._kbd_off: set[str] = set()         # what keeps it off now: "idle" (timeout), "lid"
        self._kbd_lock = threading.RLock()
        # mode apply sequencing (ModeControl): worker generation, custom fan/power flags for the label
        self._lock = threading.Lock()
        self._gen = 0
        self.sync = False           # tests: run the apply sequence inline
        self._cycle_timer: threading.Timer | None = None
        self._cycle_pending: str | None = None
        self._applied = (None, None, 0.0)       # mode, on battery, when: the last apply
        self.mode_hops = 0          # >0: a firmware mode is set for a moment only (services/mode_watch ignores it)
        self.delay_scale = 1.0      # tests: 0 skips the 100 ms / 1 s firmware settle delays
        self.on_applied = None      # UI hook, called from the worker thread when a mode finished applying
        self.custom_fans, self.custom_power = False, 0
        self.fans_result = ""
        self.power_result = ""      # why a limit below the firmware's minimum wasn't applied
        self._ryzen_low = False     # ryzenadj holds a limit below the firmware's minimum
        self.ryzen_state = {"cpu_uv": 0, "igpu_uv": 0, "cpu_temp": ryzen.ranges(self.cfg)["cpu_temp"][1]}
        sensors.set_fan_max_rpm(sensors.fan_max(self.model.name, 0, self.cfg) * 100)

    def save(self):
        config.save(self.cfg)

    # ------------------------------------------------------------ modes (app/Mode/Modes.cs, ModeControl.cs)
    def modes(self) -> list[str]:
        """Every mode in cycle order: Silent, Balanced, Turbo, then custom modes."""
        return power.ids(self.cfg)

    def mode_name(self, mode: str | None = None) -> str:
        return power.name(self.cfg, mode if mode is not None else self.mode())

    def mode_base(self, mode: str | None = None) -> str:
        return power.base(self.cfg, mode if mode is not None else self.mode())

    def mode(self) -> str:
        """The current mode id. A custom mode is current while the firmware runs its base mode; if the
        firmware mode was changed elsewhere (asusctl, Fn+F5 handled by asusd, power-profiles-daemon,
        AC/battery switching) the matching built-in mode is reported."""
        b = self.platform.mode()
        cur = self.cfg.get("performance_mode")
        if cur and cur != b and power.exists(self.cfg, cur) and power.base(self.cfg, cur) == b:
            return cur
        return b

    def mode_label(self) -> str:
        """ModeControl.SetModeLabel: name, '+' with a custom fan curve, ' NNW' with custom power."""
        try:
            name = self.mode_name()
        except Exception:  # noqa: BLE001
            return "Mode"
        return f"Mode: {name}" + ("+" if self.custom_fans else "") + \
            (f" {self.custom_power}W" if self.custom_power > 0 else "")

    def profile_owner(self) -> str:
        """Who writes the firmware mode: 'asusd', 'power-profiles-daemon' / 'tuned-ppd', or 'sysfs'."""
        if self.backend == "asusd":
            return "asusd"
        try:
            if power_profiles.owns_platform_profile():
                return power_profiles.daemon() or "power-profiles-daemon"
        except Exception:  # noqa: BLE001
            pass
        return "sysfs"

    def set_base(self, base: str):
        """Switch the firmware mode. Without asusd, a running power-profiles-daemon/tuned-ppd owns
        platform_profile: switch through it so it doesn't put its own profile back."""
        if self.backend != "asusd":
            try:
                if power_profiles.owns_platform_profile():
                    power_profiles.set_mode(base)
                    return
            except power_profiles.PPDError as e:
                log.warning("power-profiles-daemon: %s", e)
        self.platform.set_mode(base)

    def set_mode(self, mode: str, notify=None):
        """SetPerformanceMode: switch the firmware mode now, then fans and power in the background."""
        if not power.exists(self.cfg, mode):
            mode = "balanced"
        try:
            old = self.mode()
        except Exception:  # noqa: BLE001
            old = None
        with self._lock:                # a shortcut's mode still waiting for its delay must not replace this one
            timer, self._cycle_pending, self._cycle_timer = self._cycle_timer, None, None
        if timer is not None:
            timer.cancel()
        self.cfg["performance_mode"] = mode
        self.remember_mode(mode)
        self.apply_mode(mode, old=old, set_profile=True)
        if self.on_applied:        # let an open Fans window show the new mode at once, not after the sequence
            try:
                self.on_applied()
            except Exception:  # noqa: BLE001
                pass
        if notify:
            notify(f"{self.mode_name(mode)} mode")

    def remember_mode(self, mode: str):
        """G-Helper keeps the last mode separately for plugged in and on battery and restores it when
        the power source changes; asusd does the switching, we keep its per-source profile current."""
        try:
            on_battery = sensors.on_battery()
            self.cfg["mode_battery" if on_battery else "mode_ac"] = mode
            self.save()
            if not getattr(self.platform, "native_auto_switch", True):
                return
            base = power.base(self.cfg, mode)
            a = self.platform.auto_switch()
            ac = a["ac_mode"] if on_battery else base
            bat = base if on_battery else a["battery_mode"]
            if (a["on_ac"], a["on_battery"], a["ac_mode"], a["battery_mode"]) != (True, True, ac, bat):
                self.platform.set_auto_switch(True, True, ac, bat, using_battery=on_battery)
        except Exception as e:  # noqa: BLE001 - optional nicety
            log.warning("remember mode: %s", e)

    def keep_ac_profile(self, mode: str):
        """Put `mode` back as asusd's profile for AC. Only on battery: on AC asusd applies it at once. Game mode
        switches to Turbo through set_mode, which also makes Turbo asusd's AC profile; when the charger is pulled
        mid-game the game exit can't restore it, and every replug would bring Turbo back."""
        if not sensors.on_battery():
            return
        if not getattr(self.platform, "native_auto_switch", True):
            return
        try:
            a = self.platform.auto_switch()
            ac = power.base(self.cfg, mode)
            if a["ac_mode"] != ac:
                self.platform.set_auto_switch(a["on_ac"], a["on_battery"], ac, a["battery_mode"], using_battery=True)
        except Exception as e:  # noqa: BLE001 - optional nicety
            log.warning("keep AC profile: %s", e)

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
        """CyclePerformanceMode: pick the next mode and show it now, apply it once the key has been
        left alone for mode_delay ms (default 1000), so a quick run of presses applies only the last."""
        with self._lock:
            nxt = power.next_mode(self.cfg, self._cycle_pending or self.mode(), reverse)
            self._cycle_pending = nxt
            if self._cycle_timer:
                self._cycle_timer.cancel()
            delay = max(0, int(self.cfg.get("mode_delay", 1000))) / 1000
            self._cycle_timer = None if self.sync or not delay else threading.Timer(delay, self._cycle_apply)
        if notify:
            notify(f"{self.mode_name(nxt)} mode")
        if self._cycle_timer:
            self._cycle_timer.start()
        else:
            self._cycle_apply()
        return nxt

    def _cycle_apply(self):
        with self._lock:
            m, self._cycle_pending, self._cycle_timer = self._cycle_pending, None, None
        if m:
            try:
                self.set_mode(m)
            except Exception as e:  # noqa: BLE001 - timer thread: nothing above to catch it
                log.warning("mode %s: %s", m, e)

    def add_mode(self) -> str | None:
        """Fans + Power '+': a custom mode on the current base with the current mode's settings."""
        try:
            cur = self.mode()
        except Exception:  # noqa: BLE001
            cur = self.cfg.get("performance_mode", "balanced")
        self.seed_mode(cur)
        new = power.add(self.cfg, cur)
        self.save()
        if new:
            self.set_mode(new)
        return new

    def remove_mode(self, mode: str):
        if not power.is_custom(mode):
            return
        gone = config.mode_cfg(self.cfg, mode)
        if gone.get("gpu_core") or gone.get("gpu_memory"):
            self.cfg["gpu_reset_offsets"] = 1       # apply_gpu_clocks: still on the GPU, though no mode uses it now
        if gone.get("gpu_clock_limit"):
            self.cfg["gpu_reset_clock_limit"] = 1
        power.remove(self.cfg, mode)
        for k in ("performance_mode", "mode_ac", "mode_battery"):
            if self.cfg.get(k) == mode:
                self.cfg.pop(k)
        self.save()
        self.set_mode("balanced")

    def rename_mode(self, mode: str, name: str):
        power.rename(self.cfg, mode, name)
        self.save()

    def follow_mode(self, mode: str):
        """The firmware mode was switched outside the app (Fn+F5, asusctl, asusd on a charger change): take `mode`
        over without writing the profile again. Each profile write wakes a sleeping NVIDIA GPU for ~20 s."""
        self.cfg["performance_mode"] = mode
        self.remember_mode(mode)
        if self._applied[:2] == (mode, sensors.on_battery()) and time.monotonic() - self._applied[2] < 3:
            return                  # on_power_change() has just applied it for the same change
        self.apply_mode(mode, set_profile=False)

    def apply_mode_settings(self, mode: str):
        """Re-apply this mode's saved fans/limits/clocks without switching the firmware mode
        (start-up, resume from sleep, charger change; G-Helper 'Auto Apply')."""
        self.apply_mode(mode, set_profile=False)

    def apply_mode(self, mode: str, old: str | None = None, set_profile: bool = True):
        if self.calibrating:
            log.info("mode %s skipped: fan calibration running", mode)
            return
        return self._apply_mode(mode, old, set_profile)

    def _apply_mode(self, mode: str, old: str | None = None, set_profile: bool = True):
        """ModeControl.SetPerformanceMode: firmware mode, GPU clocks, then after 100 ms the fan curves
        (a platform_profile write makes asus-wmi drop the custom curve: throttle_thermal_policy_write
        clears every fan's 'enabled'), then after 1 s the power limits and Ryzen settings. Each new
        call cancels the steps of the previous one that haven't run yet."""
        with self._lock:
            self._gen += 1
            gen = self._gen
        if getattr(self, "_raw_tgp_timer", None):
            self._raw_tgp_timer.cancel()          # the previous mode's GPU Power must not land in this one
            self._raw_tgp_timer = None
        self._applied = (mode, sensors.on_battery(), time.monotonic())
        base = power.base(self.cfg, mode)
        mc = config.mode_cfg(self.cfg, mode)
        self.seed_mode(mode)
        # IsResetRequired (G14 2024): limits aren't reset when re-entering the same firmware mode
        reset = bool(self.model.is_reset_required and old is not None and power.base(self.cfg, old) == base
                     and self.custom_power > 0 and not mc.get("auto_apply_power"))
        if set_profile and not reset:
            self.set_base(base)
        self.apply_os_settings(mode)
        if self.sync:
            self._sequence(mode, gen, reset, base, set_profile)
            return None
        t = threading.Thread(target=self._sequence, args=(mode, gen, reset, base, set_profile),
                             name="ghelper-mode", daemon=False)
        t.start()
        return t

    def _alive(self, gen: int) -> bool:
        return gen == self._gen

    def _sleep(self, seconds: float):
        if self.delay_scale > 0:
            time.sleep(seconds * self.delay_scale)

    def _sequence(self, mode: str, gen: int, reset: bool, base: str, set_profile: bool):
        try:
            self.custom_fans, self.custom_power = False, 0
            if reset:
                self.mode_hops += 1
                try:
                    self.platform.set_mode("balanced" if base == "turbo" else "turbo")   # "ModeReset"
                    self._sleep(1.5)
                    if not self._alive(gen):
                        return
                    if set_profile:
                        self.set_base(base)
                finally:
                    self.mode_hops -= 1
            self.apply_gpu_clocks(mode)
            self._sleep(0.1)
            if not self._alive(gen):
                return
            self.auto_fans(mode)
            self._sleep(1.0)
            if not self._alive(gen):
                return
            self.auto_power(mode)
        except Exception as e:  # noqa: BLE001 - never kill the app from the worker
            log.warning("apply mode %s: %s", mode, e)
        finally:
            if self.on_applied and self._alive(gen):
                try:
                    self.on_applied()
                except Exception:  # noqa: BLE001
                    pass

    # ------------------------------------------------------------ OS side of a mode
    def apply_os_settings(self, mode: str):
        """Energy preference (asusd's per-profile EPP; G-Helper's Windows power mode) and CPU boost."""
        mc = config.mode_cfg(self.cfg, mode)
        base = power.base(self.cfg, mode)
        own = self.cfg.get("epp_own", {})
        epp = mc.get("epp") if "epp" in mc else own.get(base)
        if epp is not None and self.backend == "asusd":
            try:
                if "epp" in mc:
                    self._keep_epp(base)
                if self.platform.epp(base) != int(epp):
                    self.platform.set_epp(base, int(epp))
                if "epp" not in mc:
                    own.pop(base, None)
                    self.save()
            except asusd.AsusdError as e:
                log.warning("epp: %s", e)
        if "cpu_boost" in mc:
            try:
                self.set_cpu_boost(bool(mc["cpu_boost"]))
            except Exception as e:  # noqa: BLE001
                log.warning("cpu boost: %s", e)
        elif any(m.get("cpu_boost") == 0 for m in self.cfg.get("modes", {}).values() if isinstance(m, dict)):
            try:                        # another mode turns boost off: that mustn't stay for this one
                self.set_cpu_boost(True)
            except Exception as e:  # noqa: BLE001
                log.warning("cpu boost: %s", e)

    def _keep_epp(self, base: str):
        """asusd stores one Power Mode per built-in mode: remember that mode's own before a custom mode changes it."""
        own = self.cfg.setdefault("epp_own", {})
        if base not in own:
            own[base] = int(self.platform.epp(base))
            self.save()

    def set_mode_epp(self, mode: str, val: int):
        """Power Mode picked in Fans and Power. Raises AsusdError."""
        base = power.base(self.cfg, mode)
        if power.is_custom(mode):
            self._keep_epp(base)
            config.mode_cfg(self.cfg, mode)["epp"] = int(val)
        else:
            self.cfg.get("epp_own", {}).pop(base, None)
        self.save()
        self.platform.set_epp(base, int(val))

    def apply_gpu_clocks(self, mode: str):
        """SetGPUClocks: NVIDIA offsets and core clock limit (skipped in Eco: the dGPU is off the bus)."""
        if not nvgpu.gpu_present():
            return
        mc = config.mode_cfg(self.cfg, mode)
        modes = [m for m in self.cfg.get("modes", {}).values() if isinstance(m, dict)]
        # a mode without offsets resets them, but only once some mode uses them (no helper calls otherwise)
        if self.cfg.get("gpu_reset_offsets") or any(m.get("gpu_core") or m.get("gpu_memory") for m in modes):
            try:
                nvgpu.apply_offsets(int(mc.get("gpu_core", 0)), int(mc.get("gpu_memory", 0)))
                if self.cfg.pop("gpu_reset_offsets", None):
                    self.save()
            except Exception as e:  # helper missing, GPU off in Eco, ...
                log.warning("gpu offsets: %s", e)
        if self.cfg.get("gpu_reset_clock_limit") or any(m.get("gpu_clock_limit") for m in modes):
            try:
                nvgpu.set_clock_limit(int(mc.get("gpu_clock_limit", 0)))
                if self.cfg.pop("gpu_reset_clock_limit", None):
                    self.save()
            except Exception as e:  # noqa: BLE001
                log.warning("gpu clock limit: %s", e)

    # ------------------------------------------------------------ fan curves
    def fan_names(self) -> list[str]:
        """Fans with a custom curve on this laptop: 'cpu', 'gpu', and 'mid' when hwmon/asusd has pwm3."""
        try:
            return [c.fan.lower() for c in self.fans.get(self.mode_base())]
        except Exception:  # noqa: BLE001
            return []

    def backend_curves(self, base: str) -> dict[str, asusd.FanCurve]:
        try:
            return {c.fan.lower(): c for c in self.fans.get(base)}
        except Exception:  # noqa: BLE001
            return {}

    def seed_mode(self, mode: str):
        """First use of a mode: take its fan curves and the 'Apply Fan Curve' state from the backend
        (asusd keeps one curve per firmware mode), like LoadProfile reading the firmware default."""
        mc = config.mode_cfg(self.cfg, mode)
        base = power.base(self.cfg, mode)
        missing = [f for f in ("cpu", "gpu", "mid") if not power.valid_curve(mc.get(f"fan_{f}"))]
        if not missing and "auto_apply" in mc:
            return
        cur = self.backend_curves(base)
        for fan in missing:
            c = cur.get(fan)
            if c is not None and any(c.pwm):
                mc[f"fan_{fan}"] = power.spread_unused(list(c.temps) + list(c.percent))
            elif c is not None or fan in ("cpu", "gpu"):
                mc[f"fan_{fan}"] = power.fix_curve(power.default_curve(base, fan), self.fan_clamp())
        if "auto_apply" not in mc:
            mc["auto_apply"] = any(c.enabled for c in cur.values())
        try:
            self.save()
        except OSError as e:
            log.warning("save: %s", e)

    def fan_clamp(self) -> bool:
        return self.model.is_not_false("fan_clamp") if "fan_clamp" not in self.cfg else bool(self.cfg["fan_clamp"])

    def mode_curve(self, mode: str, fan: str) -> list[int]:
        mc = config.mode_cfg(self.cfg, mode)
        c = mc.get(f"fan_{fan}")
        if not power.valid_curve(c):
            self.seed_mode(mode)
            c = mc.get(f"fan_{fan}")
        return list(c) if power.valid_curve(c) else power.default_curve(power.base(self.cfg, mode), fan)

    def set_mode_curve(self, mode: str, fan: str, curve: list[int]):
        config.mode_cfg(self.cfg, mode)[f"fan_{fan}"] = [int(v) for v in curve]
        self.save()

    def write_curves(self, mode: str, enabled: bool) -> bool:
        """Write the mode's curves to every fan the backend has, then enable them (custom curve on)
        or switch back to the firmware curves. Returns False if the backend refused."""
        base = power.base(self.cfg, mode)
        scale = int(self.cfg.get("fan_scale", 100))
        ok = True
        for fan in self.backend_curves(base):
            if fan == "xgm":
                continue
            c = self.mode_curve(mode, fan)
            pct = [max(0, min(100, p)) * scale // 100 for p in c[8:]]
            try:
                self.fans.set(base, asusd.FanCurve(fan.upper(), c[:8], asusd.FanCurve.pwm_from_percent(pct),
                                                   enabled))
            except Exception as e:  # noqa: BLE001
                log.warning("fan curve %s: %s", fan, e)
                ok = False
        try:
            self.fans.set_enabled(base, enabled)
        except Exception as e:  # noqa: BLE001
            log.warning("fan curves enable: %s", e)
            ok = False
        return ok

    def auto_fans(self, mode: str, force: bool = False):
        """ModeControl.AutoFans."""
        self.custom_fans = False
        mc = config.mode_cfg(self.cfg, mode)
        base = power.base(self.cfg, mode)
        from .backend import xgm
        dock = xgm.connected()
        if mc.get("auto_apply") or force:
            if dock:                        # XGM.SetFan: the dock has its own curve per mode
                xgm.set_fan(self.mode_curve(mode, "xgm"))
            ok = self.write_curves(mode, True)
            self.custom_fans = ok
            self.fans_result = "" if ok else "Model doesn't support custom fan curves"
            # IsPowerRequired (FX507/517/707): the BIOS needs SPL/SPPT set after a custom curve
            if ok and self.model.is_power_required and not mc.get("auto_apply_power"):
                self._sleep(1.0)
                for key in ("ppt_pl1_spl", "ppt_pl2_sppt"):
                    try:
                        self.set_limit(key, 80)
                    except Exception as e:  # noqa: BLE001
                        log.warning("power limit fix %s: %s", key, e)
        else:
            if dock:                        # XGM.Reset: the dock's own curve
                xgm.reset_fan()
            if any(c.enabled for c in self.backend_curves(base).values()):
                # asusd re-applies its stored curve on every mode switch: turn it off for this mode
                self.write_curves(mode, False)

    # ------------------------------------------------------------ power limits
    def armoury_keys(self) -> list[str]:
        try:
            return self.armoury.keys()
        except Exception:  # noqa: BLE001
            return []

    _RYZEN_PPT = {"ppt_pl1_spl": "stapm", "ppt_pl2_sppt": "slow", "ppt_pl3_fppt": "fast", "ppt_apu_sppt": "apu_slow"}

    def limit_range(self, key: str) -> tuple[int, int, int]:
        """(min, max, default) for a canonical limit key: firmware attribute, else model.Limits."""
        if key == "nv_tgp" and self.raw_tgp() == "raw":
            return self.raw_tgp_range()
        attr = power.resolve(key, self.armoury_keys())
        if attr:
            try:
                lim = self.armoury.get(attr)
                if lim.max > 0:
                    lo = lim.min
                    if key in self._RYZEN_PPT and ryzen.available():
                        lo = min(lo, power.model_range(key, self.model.limits)[0])
                    return lo, lim.max, lim.default
            except Exception:  # noqa: BLE001
                pass
        return power.model_range(key, self.model.limits)

    def mode_limits(self, mode: str) -> dict:
        lim = config.mode_cfg(self.cfg, mode).setdefault("limits", {})
        if "ppt_fppt" in lim and "ppt_pl3_fppt" not in lim:   # name used before asus-armoury
            lim["ppt_pl3_fppt"] = lim.pop("ppt_fppt")
        return lim

    def ryzen_power(self) -> bool:
        """AMD CPU without ASUS PPT attributes: SPL/sPPT/fPPT through ryzenadj."""
        return power.resolve("ppt_pl1_spl", self.armoury_keys()) is None and ryzen.available()

    def auto_power(self, mode: str):
        """ModeControl.AutoPower."""
        self.custom_power = 0
        self.power_result = ""
        mc = config.mode_cfg(self.cfg, mode)
        apply_power = bool(mc.get("auto_apply_power"))
        if apply_power and not mc.get("auto_apply") and self.model.is_fan_required:
            self.auto_fans(mode, force=True)
            self._sleep(0.5)
        if apply_power:
            self.set_power(mode)
        self._sleep(0.5)
        self.set_gpu_power(mode)
        self.auto_ryzen(mode)

    def set_power(self, mode: str):
        """ModeControl.SetPower: SPL/PL1 + sPPT/PL2 (+ fPPT, + CPU on all-AMD models), or ryzenadj. Limits below the
        firmware's minimum go through ryzenadj, on top of the attributes."""
        lim = self.mode_limits(mode)
        keys = self.armoury_keys()
        all_amd = power.is_all_amd(keys, self.model)
        total = lim.get("ppt_pl1_spl")
        slow = total if all_amd else lim.get("ppt_pl2_sppt", total)
        fast = lim.get("ppt_pl3_fppt", slow)
        values = {"ppt_pl1_spl": total, "ppt_pl2_sppt": slow, "ppt_pl3_fppt": fast,
                  "ppt_apu_sppt": lim.get("ppt_apu_sppt")}
        if power.resolve("ppt_pl1_spl", keys) is None and total is not None and ryzen.available():
            lo, hi, _ = power.model_range("ppt_pl1_spl", self.model.limits)
            if all(v is not None and lo <= int(v) <= hi for v in (total, slow, fast)):
                try:
                    ryzen.apply(stapm=int(total), fast=int(fast), slow=int(slow))
                    self.custom_power = int(total)
                except Exception as e:  # noqa: BLE001
                    log.warning("ryzenadj power: %s", e)
            return
        below, at_min, ryzen_kw = False, False, {}
        for key in power.CPU_KEYS:
            v = values.get(key)
            attr = power.resolve(key, keys)
            if v is None or not attr:
                continue
            if key == "ppt_pl2_sppt" and lim.get(key) is None and not all_amd:
                continue            # not set by the user for this mode
            if key == "ppt_pl3_fppt" and lim.get(key) is None:
                continue
            val = int(v)
            if key in self._RYZEN_PPT and ryzen.available():
                lo, hi, _ = power.model_range(key, self.model.limits)
                try:
                    fw = self.armoury.get(attr)
                    if fw.max > 0:
                        hi = min(hi, fw.max)            # lower on battery than on the charger
                    below = below or val < fw.min
                    at_min = at_min or val == fw.min
                except Exception:  # noqa: BLE001
                    pass
                ryzen_kw[self._RYZEN_PPT[key]] = max(lo, min(hi, val))
            try:
                self.set_limit(key, val)
                if key == "ppt_pl1_spl" or (all_amd and key == "ppt_apu_sppt"):
                    self.custom_power = val
            except Exception as e:  # noqa: BLE001
                log.warning("limit %s: %s", key, e)
        # Below its minimum the attribute stays at that minimum. Going back up to exactly there changes nothing in the
        # firmware, so set_limit skips the write and the CPU would keep ryzenadj's lower limit: send that case through
        # ryzenadj as well. _ryzen_low alone isn't enough, the lower limit may be from before the app started.
        if ryzen_kw and (below or at_min or self._ryzen_low):
            try:
                ryzen.apply(**ryzen_kw)
                self._ryzen_low = below
                if "stapm" in ryzen_kw:
                    self.custom_power = ryzen_kw["stapm"]
            except Exception as e:  # noqa: BLE001
                log.warning("ryzenadj power: %s", e)
                if below or self._ryzen_low:        # else the firmware's own limits are right already
                    self.power_result = f"Power limit below the firmware's minimum failed (ryzenadj): {e}"

    def set_gpu_power(self, mode: str):
        """ModeControl.SetGPUPower: TGP, Dynamic Boost, Thermal Target (applied whenever saved). Not in Eco: each
        write wakes the GPU, and App.update_tray applies them when Eco ends."""
        if self.gpu_off():
            return
        lim = self.mode_limits(mode)
        keys = self.armoury_keys()
        for key in power.GPU_KEYS:
            if lim.get(key) is None or not power.resolve(key, keys):
                continue
            if key == "nv_tgp" and self.raw_tgp() == "raw":
                continue                       # raw GPU Power is saved under its own key (below)
            try:
                self.set_limit(key, int(lim[key]))
            except Exception as e:  # noqa: BLE001
                log.warning("limit %s: %s", key, e)
        if lim.get("nv_tgp_raw") is not None and self.raw_tgp() == "raw":
            self.set_raw_tgp(int(lim["nv_tgp_raw"]))    # last: after Dynamic Boost and the fan curves

    # ------------------------------------------------------------ GPU Power through the firmware's own setter
    def raw_tgp(self) -> str | None:
        """"raw" where GPU Power goes through the root helper's tgp-raw (the full Windows range), "locked" where
        kernel lockdown (the anti-cheat kernel) hides the interface it needs, "unavailable" where the kernel
        allows it but the helper can't (out-of-date system files, no debugfs), None where it isn't needed.
        Saved raw values live under limits["nv_tgp_raw"], apart from the kernel's 80-110 nv_tgp."""
        if not hasattr(self, "_raw_tgp_state"):
            state = power.raw_tgp_state(self.model)
            self.raw_tgp_error = ""
            if state == "raw" and not sysfs.ROOT:
                try:                           # read-only: the helper answers only if a write would work
                    cur, top = (int(x) for x in nvgpu._helper("tgp-raw-probe").split()[:2])
                    self.raw_tgp_now, self._raw_tgp_top = cur, top
                    self.cfg["raw_tgp_max"] = top
                except Exception as e:  # noqa: BLE001
                    state, self.raw_tgp_error = "unavailable", str(e).strip()
                    log.warning("GPU Power through the firmware: %s", self.raw_tgp_error)
            self._raw_tgp_state = state
        return self._raw_tgp_state

    def raw_tgp_range(self) -> tuple[int, int, int]:
        """(0, max, default) in watts added to the base, max as upstream: GPU maximum - base - Dynamic Boost max."""
        top = getattr(self, "_raw_tgp_top", None) or self.cfg.get("raw_tgp_max")
        if top is None:
            gpu_max = base = boost = None
            if nvgpu.gpu_present():
                try:
                    gpu_max = (nvgpu.info().get("power_range") or (None, None))[1]
                except Exception:  # noqa: BLE001
                    gpu_max = None
            keys = self.armoury_keys()
            try:
                base = self.armoury.get(power.BASE_TGP).value or None
                b = power.resolve("nv_dynamic_boost", keys)
                boost = self.armoury.get(b).max if b else None
            except Exception:  # noqa: BLE001
                pass
            top = power.raw_tgp_max(gpu_max, base, boost)
            if gpu_max:
                self._raw_tgp_top = top          # cache only a real reading (the GPU is off in Eco)
        return 0, top, min(20, top)

    def set_raw_tgp(self, value: int, again: bool = True):
        """Write GPU Power through the helper. Always written, never skipped as unchanged: the firmware itself
        resets it on a profile switch (Silent/Balanced 0, Turbo 20) and a fan-curve write (30)."""
        lo, hi, _ = self.raw_tgp_range()
        v = min(max(int(value), lo), hi)
        if again and getattr(self, "_raw_tgp_timer", None):
            self._raw_tgp_timer.cancel()          # a newer apply replaces the pending re-write
            self._raw_tgp_timer = None
        if self.gpu_off():                         # Eco since: the write would only wake the GPU
            return
        if sensors.on_battery():                   # the firmware's value is the charger's (ACBT); asus-armoury
            log.info("GPU Power: on battery, left to the firmware")   # has no GPU Power on battery either
            return
        if sysfs.ROOT:                           # simulated hardware: never reach pkexec
            log.info("GPU Power (simulated): base + %d W", v)
            return
        try:
            nvgpu._helper("tgp-raw", v)
        except Exception as e:  # noqa: BLE001
            log.warning("GPU Power: %s", e)
            return
        if again and not self.sync:
            # asusd writes its own nv_tgp (80-110, full power) after profile and fan-curve changes: write ours
            # once more after it
            t = threading.Timer(3.0, self.set_raw_tgp, args=(v, False))
            t.daemon = True
            self._raw_tgp_timer = t
            t.start()

    # ------------------------------------------------------------ AMD (ModeControl.SetRyzen / AutoRyzen)
    def auto_ryzen(self, mode: str):
        if not power.is_amd_cpu() or not ryzen.available():
            return
        if config.mode_cfg(self.cfg, mode).get("auto_uv"):
            self.set_ryzen(mode)
        else:
            self.reset_ryzen()

    def set_ryzen(self, mode: str) -> str:
        """Curve Optimizer (CPU, iGPU) and CPU temperature limit for this mode in one ryzenadj call."""
        mc = config.mode_cfg(self.cfg, mode)
        rng = ryzen.ranges(self.cfg)
        kw, text = {}, []
        uv, iuv, temp = int(mc.get("cpu_uv", 0)), int(mc.get("igpu_uv", 0)), mc.get("cpu_temp")
        if ryzen.supports_uv() and rng["cpu_uv"][0] <= uv <= rng["cpu_uv"][1]:
            kw["coall"] = uv
            text.append(f"CPU UV {uv}")
        if ryzen.supports_uv_igpu() and rng["igpu_uv"][0] <= iuv <= rng["igpu_uv"][1]:
            kw["cogfx"] = iuv
            text.append(f"iGPU UV {iuv}")
        lo, hi = rng["cpu_temp"]
        if temp is not None and lo <= int(temp) <= hi and not (int(temp) == hi and self.ryzen_state["cpu_temp"] == hi):
            kw["tctl"] = int(temp)
            text.append(f"CPU Temp {temp}°C")
        if not kw:
            return ""
        try:
            ryzen.apply(**kw)
            self.ryzen_state.update({k: v for k, v in (("cpu_uv", kw.get("coall")), ("igpu_uv", kw.get("cogfx")),
                                                       ("cpu_temp", kw.get("tctl"))) if v is not None})
            return ", ".join(text) + ": OK"
        except Exception as e:  # noqa: BLE001
            log.warning("ryzenadj: %s", e)
            return ", ".join(text) + f": {e}"

    def reset_ryzen(self):
        """ResetRyzen: undo undervolt / temperature limit left by another mode."""
        st, kw = self.ryzen_state, {}
        hi = ryzen.ranges(self.cfg)["cpu_temp"][1]
        if st["cpu_uv"]:
            kw["coall"] = 0
        if st["igpu_uv"]:
            kw["cogfx"] = 0
        if st["cpu_temp"] != hi:
            kw["tctl"] = hi
        if not kw:
            return
        try:
            ryzen.apply(**kw)
            self.ryzen_state.update({"cpu_uv": 0, "igpu_uv": 0, "cpu_temp": hi})
        except Exception as e:  # noqa: BLE001
            log.warning("ryzenadj reset: %s", e)

    # ------------------------------------------------------------ fan calibration (FanSensorControl)
    calibrating = False         # mode changes wait while the fans run at full speed for a calibration

    def start_calibration(self) -> bool:
        """Turbo with every fan at 100 % so the real maximum speed can be measured. Until finish_calibration, other
        mode changes (game mode, charger, hotkeys) are skipped: one of them would replace the full-speed curve and
        the fans would slow down mid-measurement (how a 5300/3500 RPM result came about)."""
        try:
            self.set_base("turbo")
            # The firmware's mode switch sends the embedded controller several commands and the next write is
            # dropped while it is busy (WEBC gives up after 20 ms): wait as _sequence does before the curves.
            self._sleep(0.1)
            full = [20, 30, 40, 50, 60, 70, 80, 90]
            for fan in self.backend_curves("turbo"):
                self.fans.set("turbo", asusd.FanCurve(fan.upper(), full, [255] * 8, True))
            self.fans.set_enabled("turbo", True)
            self.calibrating = True
            return True
        except Exception as e:  # noqa: BLE001
            log.warning("calibration: %s", e)
            self.calibrating = False
            try:                        # half started: the fans would stay at 100 % in Turbo
                self.set_mode(self.cfg.get("performance_mode") or "balanced")
            except Exception as e2:  # noqa: BLE001
                log.warning("calibration undo: %s", e2)
            return False

    FAN_MAX_RANGE = (1000, 10300)       # RPM a user may type as a fan's maximum (FAN_INADEQUATE_MAX is 10400)

    def set_fan_max(self, rpm: dict[int, int | None]):
        """The fans' 100% speeds typed in by hand (fan index -> RPM; None or 0 = automatic: the calibration's value,
        else the model's). Only the RPM scale changes: fan curves are percentages, so the fans spin as before."""
        lo, hi = self.FAN_MAX_RANGE
        for i, v in rpm.items():
            if not v:
                self.cfg.pop(f"fan_max_{i}", None)
            elif lo <= int(v) <= hi:
                self.cfg[f"fan_max_{i}"] = round(int(v) / 100)
            else:
                raise ValueError(f"A fan's maximum must be {lo}-{hi} RPM")
        if any(rpm.values()):
            self.cfg["fan_max_manual"] = 1
        else:
            self.cfg.pop("fan_max_manual", None)
        sensors.set_fan_max_rpm(sensors.fan_max(self.model.name, 0, self.cfg) * 100)
        self.save()

    def finish_calibration(self, measured_rpm: dict[str, int]):
        """Store measured maxima (100 RPM units like upstream), then restore the current mode. A result far below
        the maximum known for this model means the fans never reached full speed (the firmware held them back, or the
        curve didn't apply): it is dropped, with any earlier stored value, so the scale isn't squeezed (issue #3)."""
        self.calibrating = False
        self.cfg.pop("fan_max_manual", None)            # a new measurement replaces values typed in by hand
        for i, fan in enumerate(("cpu", "gpu", "mid")):
            v = round(measured_rpm.get(fan, 0) / 100)
            if not 30 < v < sensors.FAN_INADEQUATE_MAX:
                continue
            known = sensors.known_fan_max(self.model.name, i)
            if known and v < known * sensors.CALIB_MIN_SHARE:
                log.warning("fan calibration: %s fan reached %d00 RPM, too low to be its maximum: not used", fan, v)
                self.cfg.pop(f"fan_max_{i}", None)
                continue
            self.cfg[f"fan_max_{i}"] = v
        sensors.set_fan_max_rpm(sensors.fan_max(self.model.name, 0, self.cfg) * 100)
        self.save()
        try:
            self.set_mode(self.cfg.get("performance_mode") or "balanced")
        except Exception as e:  # noqa: BLE001
            log.warning("calibration restore: %s", e)

    NO_TURBO = "/sys/devices/system/cpu/intel_pstate/no_turbo"     # Intel: 0 = boost on
    CPUFREQ_BOOST = "/sys/devices/system/cpu/cpufreq/boost"         # AMD / acpi-cpufreq: 1 = boost on

    def cpu_boost(self) -> bool | None:
        for path, on in ((self.NO_TURBO, "0"), (self.CPUFREQ_BOOST, "1")):
            v = sysfs.read(path)
            if v is not None:
                return v == on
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
        mode = self.mode_base()
        self.fans.set_enabled(mode, True)  # keeps the profile's current points
        self.platform.set_tuning(True)

    def set_limit(self, key: str, value: int):
        """Write one asus-armoury limit (canonical key or attribute name). Unchanged values are skipped:
        every GPU write makes asusd restart nvidia-powerd, and too many restarts make systemd give up on it."""
        attr = power.resolve(key, self.armoury_keys()) or key
        self.ensure_tuning()
        cur = self.armoury.get(attr)
        value = int(value)
        lo, hi = cur.min, cur.max
        if lo < hi and not lo <= value <= hi:
            # the firmware's range depends on the power source: a Silent limit saved on battery (25 W) is
            # below the charger's minimum, and writing it fails with EINVAL. Use the nearest allowed value.
            log.info("limit %s: %d is outside %d-%d here, using %d", key, value, lo, hi, min(max(value, lo), hi))
            value = min(max(value, lo), hi)
        if cur.value == value:
            return
        self.armoury.set(attr, value)

    # ------------------------------------------------------------ battery
    def set_charge_limit(self, pct: int) -> int:
        """Charge limit with upstream's 60/80/100 snapping on models that only accept those."""
        pct = self.model.snap_charge_limit(int(pct))
        self.platform.set_charge_limit(pct)
        self.cfg["charge_limit"] = pct
        self.save()
        return pct

    # ------------------------------------------------------------ GPU mode
    @staticmethod
    def gpu_off() -> bool:
        """Eco: the NVIDIA GPU is blocked and asleep."""
        try:
            return gfx.mode() == "eco"
        except gfx.GfxError:
            return False                # no GPU modes on this laptop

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
            self.cfg["gpu_mode"] = name         # set again at start on models that need it (is_force_set_gpu_mode)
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

    # The timeout and the closed lid both turn the backlight off, and may overlap: the level is saved once, by the first
    # one, and comes back when neither holds it off. Levels set meanwhile (charger, light sensor) wait until then.
    def kbd_off(self, why: str):
        if not self.aura.path:
            return
        with self._kbd_lock:
            if why in self._kbd_off:
                return
            if not self._kbd_off:
                try:
                    self.kbd_saved = self.aura.brightness()
                    self.aura.set_brightness(0)
                except asusd.AsusdError as e:
                    log.warning("kbd off (%s): %s", why, e)
                    return
            self._kbd_off.add(why)

    def kbd_on(self, why: str):
        with self._kbd_lock:
            if why not in self._kbd_off:
                return
            self._kbd_off.discard(why)
            if self._kbd_off or self.kbd_saved is None:
                return
            level, self.kbd_saved = self.kbd_saved, None
            try:
                self.aura.set_brightness(level)
            except asusd.AsusdError as e:
                log.warning("kbd on (%s): %s", why, e)

    def set_kbd_brightness(self, level: int):
        """The backlight level, now or (timed out, lid closed) as soon as the backlight comes back."""
        with self._kbd_lock:
            if self._kbd_off:
                self.kbd_saved = int(level)
            else:
                self.aura.set_brightness(int(level))

    def kbd_idle(self):
        self.kbd_off("idle")

    def kbd_wake(self):
        self.kbd_on("idle")

    # ------------------------------------------------------------ screen
    def set_refresh(self, which: str, on_battery: bool):
        """which: 'auto' | 'low' | 'high'."""
        self.cfg["screen_auto"] = which == "auto"
        self.save()
        d = display.internal()
        if not d:
            return
        low, high = display.low_high(d["rates"], self.cfg)          # honours min_rate / max_rate
        if which == "auto":
            hz = low if on_battery else high
        else:
            hz = low if which == "low" else high
        if d["current"] != hz:
            display.set_rate(hz)

    def _game_running(self) -> bool:
        from .services import games
        try:
            return bool(games.Scanner().scan(set(self.cfg.get("game_apps") or [])))
        except Exception:  # noqa: BLE001
            return False

    def start_mode(self, on_battery: bool | None) -> str:
        """At start: the mode last used on this power source (else the last mode), like G-Helper's
        AutoPerformance on launch; the firmware or asusd often boot in Balanced. Returns the mode now set."""
        if on_battery is None:                      # before the first sensor poll
            try:
                on_battery = sensors.on_battery()
            except Exception:  # noqa: BLE001
                on_battery = None
        want = None
        if on_battery is not None:
            want = self.cfg.get("mode_battery" if on_battery else "mode_ac")
        want = want or self.cfg.get("performance_mode")
        in_game = bool(self.cfg.get("game_mode_prev")) and self._game_running()
        if in_game:
            want = None             # game mode switched for a game that still runs: it restores when the game ends
        if want and not power.exists(self.cfg, want):
            want = None
        try:
            cur = self.mode()
        except asusd.AsusdError:
            cur = None
        if want and want != cur:
            self.cfg["performance_mode"] = want
            self.apply_mode(want, old=cur, set_profile=True)
            return want
        if cur and not in_game:     # else a switch back to the last session's mode looks like the app's own (mode_watch)
            self.cfg["performance_mode"] = cur
        self.apply_mode_settings(cur or "balanced")
        return cur or "balanced"

    # ------------------------------------------------------------ power source
    def on_power_change(self, on_battery: bool):
        """Charger plugged/unplugged. asusd switches the performance mode itself; without it the
        mode last used on this power source is restored here (G-Helper's per-source mode memory)."""
        want = self.cfg.get("mode_battery" if on_battery else "mode_ac")
        if want and not power.exists(self.cfg, want):
            want = None
        try:
            cur = self.mode()
        except asusd.AsusdError:
            cur = None
        mode_applied = False
        if want and want != cur and (power.is_custom(want) or power.is_custom(cur or "")
                                     or not getattr(self.platform, "native_auto_switch", True)):
            # AutoPerformance: the mode last used on this power source (asusd only switches built-in modes, and a
            # custom mode on the same base looks the same to it)
            try:
                self.cfg["performance_mode"] = want
                self.apply_mode(want, old=cur, set_profile=True)
                mode_applied = True
            except asusd.AsusdError as e:
                log.warning("auto mode: %s", e)
        # Optimized (gpu_auto) is switched by the app on a worker thread: backend/gpu_switch, App.optimized_check
        if self.cfg.get("screen_auto"):
            try:
                self.set_refresh("auto", on_battery)
            except display.DisplayError as e:
                log.warning("auto refresh: %s", e)
        key = "kbd_brightness_battery" if on_battery else "kbd_brightness_ac"
        if self.aura.path and key in self.cfg:
            try:
                self.set_kbd_brightness(int(self.cfg[key]))
            except asusd.AsusdError as e:
                log.warning("kbd brightness: %s", e)
        self.update_idle(on_battery)
        self.apply_led_battery(on_battery)
        if not mode_applied:
            try:
                self.apply_mode_settings(self.mode())
            except asusd.AsusdError as e:
                log.warning("mode settings: %s", e)
