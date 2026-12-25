"""Laptop keyboard lighting (G-Helper app/USB/Aura.cs) over the best Linux transport available:

1. asusd Aura D-Bus (the existing asusd.Aura, wrapped): modes, brightness, LedPower zones, DirectAddressingRaw.
2. Kernel asus-wmi `kbd_rgb_mode` / `kbd_rgb_state` (TUF, Vivobook, Zenbook, ProArt: upstream's ACPI path).
3. hidraw 0x5D Aura protocol (only when asusd isn't running: two writers would fight over the keyboard),
   with HID LampArray for direct colours on the models upstream drives that way.

`Lighting` is a drop-in for asusd.Aura (path / state / set / brightness / power_states ...; errors are
AsusdError) so the controller, actions and idle timeout keep working on every backend, plus the G-Helper
level API the keyboard section, Extra window and lighting service use (family, modes, apply, direct ...).
Mode, colours and speed live in the app config with upstream's key names (aura_mode, aura_color,
aura_color2, aura_speed, keyboard_awake*, rear_mode, rear_color, aura_keys, aura_layout).
"""
from __future__ import annotations

import logging
import os
import time

from .. import hid, sysfs
from . import asusd
from . import aura_lamparray as LA
from . import aura_layouts as L
from . import aura_proto as P
from .asusd import AsusdError, AuraState

log = logging.getLogger("ghelper")
KBD_LED = "/sys/class/leds/asus::kbd_backlight"
PER_KEY_HW_MODES = {P.STAR, P.RAIN, P.HIGHLIGHT, P.LASER, P.RIPPLE, P.COMET, P.FLASH}

# asusd PowerZones (rog-aura lib.rs)
Z_LOGO, Z_KEYBOARD, Z_LIGHTBAR, Z_LID, Z_REARGLOW, Z_KBD_AND_BAR, Z_ALLY = 0, 1, 2, 3, 4, 5, 6
# asusd AuraDeviceType
DT_2021, DT_PRE2021, DT_TUF, DT_ALLY = 0, 1, 2, 4

SPEED_FROM_ASUSD = {"Low": P.SLOW, "Med": P.NORMAL, "High": P.FAST}


def ambient_capture_available() -> bool:
    """Ambient mode grabs the screen; only X11 allows that without a portal prompt
    (see docs/not-ported/lighting.md)."""
    import os
    return os.environ.get("XDG_SESSION_TYPE", "") == "x11" or (
        bool(os.environ.get("DISPLAY")) and not os.environ.get("WAYLAND_DISPLAY")
        and os.environ.get("QT_QPA_PLATFORM", "") != "offscreen")


def _cfg_color(cfg: dict, key: str, default: P.Color) -> P.Color:
    return P.int_color(cfg[key], default) if key in cfg else default


# ===================================================================== transports
class _Backend:
    name = ""
    path: str | None = None

    def family(self, base: P.Family) -> P.Family:
        return base

    def hw_modes(self) -> set[int] | None:
        """Hardware modes the backend reports (None = all of upstream's list)."""
        return None

    def apply_mode(self, mode, c1, c2, speed, fam: P.Family):
        raise NotImplementedError

    def static(self, color, fam: P.Family, order_apply_first=True):
        """One static colour (Battery / GPU Mode / single-zone direct)."""
        self.apply_mode(P.STATIC, color, color, P.NORMAL, fam)

    def direct(self, colors, fam: P.Family, init=False, keys=False) -> bool:
        """8 zone colours (or per-LED with keys=True). False if the transport can't."""
        return False

    def brightness(self) -> int | None:
        return None

    def max_brightness(self) -> int:
        return 3

    def set_brightness(self, level: int):
        raise AsusdError("no keyboard brightness control")

    def power_zones(self) -> list[int]:
        return []

    def apply_power(self, flags: P.AuraPower, fam: P.Family):
        pass

    def power_states(self) -> dict[int, list[bool]]:
        return {}

    def set_power_states(self, zone: int, states: list[bool]):
        raise AsusdError("power states need asusd")

    def rear(self, mode, color, speed):
        pass


class AsusdBackend(_Backend):
    """asusd Aura object (the frozen asusd.Aura), plus DirectAddressingRaw for software colours."""
    name = "asusd"

    def __init__(self, aura: asusd.Aura):
        self.aura = aura
        self.path = aura.path

    def _props(self) -> dict:
        return asusd.objects().get(self.path or "", {}).get(asusd.Aura.IF, {})

    def device_type(self) -> int:
        try:
            return int(self._props().get("DeviceType", DT_2021))
        except (TypeError, ValueError):
            return DT_2021

    def hw_modes(self):
        try:
            return set(self.aura.supported_modes())
        except AsusdError:
            return set()

    def family(self, base: P.Family) -> P.Family:
        f = base
        zones = [int(z) for z in self._props().get("SupportedBasicZones", [])]
        modes = self.hw_modes() or set()
        if modes & PER_KEY_HW_MODES:
            f.backlight_type = P.BL_PERKEY
        elif any(1 <= z <= 4 for z in zones):
            f.backlight_type = P.BL_MULTIZONE
        else:
            f.backlight_type = P.BL_SINGLE
        pz = set(self.power_zones())
        f.has_logo = Z_LOGO in pz
        f.has_lightbar = bool(pz & {Z_LIGHTBAR, Z_KBD_AND_BAR})
        f.has_rearglow = bool(pz & {Z_LID, Z_REARGLOW})
        f.has_rear_strip = Z_REARGLOW in pz
        dt = self.device_type()
        if dt == DT_TUF:
            f.is_acpi = True
        if dt == DT_ALLY:
            f.is_ally = True
        return f

    def apply_mode(self, mode, c1, c2, speed, fam):
        self.aura.set(mode, c1, c2, P.ASUSD_SPEED.get(speed, "Med"), "Right")

    def _raw(self, rows: list[bytes]):
        import dbus
        data = dbus.Array([dbus.Array([dbus.Byte(b) for b in r], signature="y") for r in rows], signature="ay")
        asusd._call(self.path, asusd.Aura.IF, "DirectAddressingRaw", data)

    def static(self, color, fam, order_apply_first=True):
        self.direct([color] * P.AURA_ZONES, fam)

    def direct(self, colors, fam, init=False, keys=False):
        """asusd writes non-0xBC packets plus LED_SET without saving its config, and 0xBC rows after its own
        per-key init; TUF keyboards take the colour from bytes 9-11 of a 0xBC row."""
        if self.brightness() == 0:      # asusd would switch the backlight on (to Med) for a direct write
            return True
        if fam.is_strix and not fam.no_direct_rgb:
            pk = P.direct_packets(fam, colors, init=init, keys=keys)
            self._raw(pk)
        elif self.device_type() == DT_TUF:
            self._raw(P.direct_single(tuple(colors[0]))[-1:])
        else:
            c = tuple(colors[0])
            self._raw([P.aura_message(P.STATIC, c, c, 0xEB, fam.is_white)])
        return True

    def brightness(self):
        try:
            return self.aura.brightness()
        except AsusdError:
            return None

    def max_brightness(self):
        return self.aura.max_brightness()

    def set_brightness(self, level):
        self.aura.set_brightness(level)

    def power_zones(self):
        return self.aura.supported_power_zones()

    def power_states(self):
        return self.aura.power_states()

    def set_power_states(self, zone, states):
        self.aura.set_power_states(zone, states)

    def apply_power(self, f: P.AuraPower, fam):
        want = {Z_KEYBOARD: [f.boot_keyb, f.awake_keyb, f.sleep_keyb, f.shutdown_keyb],
                Z_KBD_AND_BAR: [f.boot_keyb, f.awake_keyb, f.sleep_keyb, f.shutdown_keyb],
                Z_LOGO: [f.boot_logo, f.awake_logo, f.sleep_logo, f.shutdown_logo],
                Z_LIGHTBAR: [f.boot_bar, f.awake_bar, f.sleep_bar, f.shutdown_bar],
                Z_LID: [f.boot_lid, f.awake_lid, f.sleep_lid, f.shutdown_lid],
                Z_REARGLOW: [f.boot_rear, f.awake_rear, f.sleep_rear, f.shutdown_rear],
                Z_ALLY: [f.boot_keyb, f.awake_keyb, f.sleep_keyb, f.shutdown_keyb]}
        try:
            cur = self.power_states()
        except AsusdError:
            cur = {}
        for zone in self.power_zones():
            if zone in want and cur.get(zone) != want[zone]:
                self.set_power_states(zone, want[zone])
                cur = self.power_states()


class SysfsBackend(_Backend):
    """asus-wmi keyboard LED: brightness always, kbd_rgb_mode/state on TUF-style RGB keyboards."""
    name = "sysfs"

    def __init__(self, model=None):
        self.path = KBD_LED
        self.model = model

    @staticmethod
    def present() -> bool:
        return sysfs.exists(KBD_LED + "/brightness")

    def rgb(self) -> bool:
        return sysfs.exists(KBD_LED + "/kbd_rgb_mode")

    def _w(self, attr, value):
        try:
            sysfs.write(f"{KBD_LED}/{attr}", value)
        except sysfs.SysfsError as e:
            raise AsusdError(f"{attr}: {e}") from e

    def family(self, base):
        f = base
        if self.rgb():
            f.is_acpi = True
        elif not f.is_acpi:
            f.is_white = True           # brightness-only LED: nothing else to drive
        f.backlight_type = P.BL_SINGLE
        return f

    def hw_modes(self):
        return {P.STATIC, P.BREATHE, P.COLOR_CYCLE, P.STROBE} if self.rgb() else {P.STATIC}

    def apply_mode(self, mode, c1, c2, speed, fam):
        if self.rgb():
            self._w("kbd_rgb_mode", P.tuf_rgb_mode(mode, c1, P.speed_byte(speed)))

    def static(self, color, fam, order_apply_first=True):
        if self.rgb():
            self._w("kbd_rgb_mode", P.tuf_rgb_mode(P.STATIC, color, 0xEB))

    def direct(self, colors, fam, init=False, keys=False):
        if not self.rgb():
            return False
        self._w("kbd_rgb_mode", P.tuf_rgb_mode(P.STATIC, tuple(colors[0]), 0xEB, save=False))   # TUFKeyboardRGB(0,..)
        return True

    def brightness(self):
        return sysfs.read_int(KBD_LED + "/brightness")

    def max_brightness(self):
        return sysfs.read_int(KBD_LED + "/max_brightness", 3) or 3

    def set_brightness(self, level):
        self._w("brightness", max(0, min(self.max_brightness(), int(level))))

    def power_zones(self):
        return [Z_KEYBOARD] if sysfs.exists(KBD_LED + "/kbd_rgb_state") else []

    def apply_power(self, f, fam):
        if not sysfs.exists(KBD_LED + "/kbd_rgb_state"):
            return
        # FA401K (upstream TUFKeyboardPower, v0.295): the backlight stays off when the "save" bit is set; any
        # model whose firmware refuses the write with it gets it again without
        save = not (self.model is not None and self.model.is_no_backlight_save)
        args = (f.awake_keyb, f.boot_keyb, f.sleep_keyb, f.shutdown_keyb)
        try:
            self._w("kbd_rgb_state", P.tuf_rgb_state(*args, save=save))
        except AsusdError:
            if not save:
                raise
            self._w("kbd_rgb_state", P.tuf_rgb_state(*args, save=False))


class HidBackend(_Backend):
    """0x5D Aura over hidraw (AsusHid.cs). Only used when asusd isn't running."""
    name = "hidraw"

    def __init__(self, model, cfg, devices: list[hid.Device]):
        self.model, self.cfg = model, cfg
        self.devices = devices
        self.path = devices[0].node
        self.sysfs = SysfsBackend(model) if SysfsBackend.present() else None
        self.lamps: LA.LampArray | None = None
        self._lamps_probed = False
        self._init_direct = True
        self._power = None              # last apply_power(f, fam): LampArray control resets the power flags
        self._looked = 0.0

    @staticmethod
    def find(pids=None) -> list[hid.Device]:
        return hid.find_all(hid.ASUS_VID, pids or P.ALL_PIDS, report_id=P.AURA_ID)

    def aura_device(self) -> hid.Device:
        """AsusHid.FindHidStream: Z13 prefers 0x1a30, Duo 0x1cd7/0x1cd8, else the first device."""
        main = [d for d in self.devices if d.pid in P.MAIN_AURA_PIDS] or self.devices
        if self.model.is_z13:
            main = [d for d in main if d.pid == 0x1A30] or main
        if self.model.is_duo:
            main = [d for d in main if d.pid in (0x1CD7, 0x1CD8)] or main
        return main[0]

    def _refresh(self):
        """Look the devices up again when one is gone or the keyboard isn't there (a detachable keyboard put on after
        the start, a new hidraw number after a USB reset); upstream lists them on every write."""
        if any(d.fake for d in self.devices) or time.monotonic() - self._looked < 5:
            return
        if any(d.pid in P.MAIN_AURA_PIDS for d in self.devices) and all(os.path.exists(d.node) for d in self.devices):
            return
        self._looked = time.monotonic()
        new = self.find()
        if new and [(d.node, d.pid) for d in new] != [(d.node, d.pid) for d in self.devices]:
            log.info("aura devices: %s", ", ".join(d.node for d in new))
            self.devices, self.path = new, new[0].node
            self.lamps, self._lamps_probed, self._init_direct = None, False, True

    def write(self, msgs: list[bytes], pids=None):
        """AsusHid.Write: output reports to every matching device."""
        self._refresh()
        for d in self.devices:
            if pids is not None and d.pid not in pids:
                continue
            for m in msgs:
                try:
                    d.write(m)
                except hid.HidError as e:
                    log.warning("aura write %s: %s", d.node, e)

    def feature(self, data: bytes):
        try:
            self.aura_device().set_feature(data)
        except hid.HidError as e:
            raise AsusdError(str(e)) from e

    def write_input(self, data: bytes):
        for d in hid.find_all(hid.ASUS_VID, P.ALL_PIDS, report_id=P.INPUT_ID):
            try:
                d.set_feature(data)
            except hid.HidError as e:
                log.warning("aura input %s: %s", d.node, e)

    def probe(self) -> bytes | None:
        """AsusHid.AuraProbe(query=true). Under fixtures the response comes from the hidraw node's
        device/aura_probe file (hex), since fake devices answer feature reads with zeros."""
        d = self.aura_device()
        if d.fake:
            raw = sysfs.read(f"{d.sys}/device/aura_probe")
            return bytes.fromhex(raw) if raw else None
        try:
            for m in P.PROBE_PRIMERS + [P.PROBE_QUERY]:
                d.write(m)
            return d.get_feature(P.AURA_ID)
        except hid.HidError as e:
            log.warning("aura probe: %s", e)
            return None

    def family(self, base):
        f = base
        if f.is_acpi:
            return f
        resp = self.probe()
        f = P.apply_probe(f, resp, self.model.is_strix, self.model.is_z13)
        if f.backlight_type == P.BL_UNKNOWN and "backlight_type" in self.cfg:     # last probe result
            r = bytearray(18)
            r[:4] = P.PROBE_QUERY[:4]
            r[9] = int(self.cfg["backlight_type"])
            f = P.apply_probe(f, bytes(r), self.model.is_strix, self.model.is_z13)
        elif f.backlight_type != P.BL_UNKNOWN and resp:
            self.cfg["backlight_type"] = resp[9]
        f.lamp_array = self.lamp_array() is not None
        return f

    def lamp_array(self) -> LA.LampArray | None:
        if not self._lamps_probed:
            self._lamps_probed = True
            if self.model.is_lamp_array:
                la = LA.LampArray.find()
                if la and la.probe():
                    self.lamps = la
        return self.lamps

    def init(self, fam: P.Family):
        """Aura.Init: Z13 dynamic-lighting init, ProArt input init."""
        if self.model.is_z13 and not self.cfg.get("skip_aura"):
            self.write([P.MESSAGE_Z13_INIT])
        if self.model.is_proart:
            for m in P.PROART_INIT:
                self.write_input(m)
        if fam.has_wheel:
            self.write([P.MESSAGE_WHEEL])

    def release_lamps(self):
        if self.lamps and self.lamps.controlled:
            try:
                self.lamps.release(self.aura_device())
            except hid.HidError as e:
                log.warning("lamparray release: %s", e)

    def apply_mode(self, mode, c1, c2, speed, fam):
        self.release_lamps()
        self.write(P.apply_aura_messages(mode, c1, c2, P.speed_byte(speed), fam.is_white), P.MAIN_AURA_PIDS)
        if fam.is_acpi and self.sysfs and self.sysfs.rgb():
            self.sysfs.apply_mode(mode, c1, c2, speed, fam)

    def static(self, color, fam, order_apply_first=True):
        self.release_lamps()
        self.write(P.static_messages(color, fam.is_white))
        if fam.is_acpi and self.sysfs and self.sysfs.rgb():
            self.sysfs.static(color, fam)

    def _lamp_direct(self, colors, keys=False, init=False) -> bool:
        la = self.lamp_array()
        if not la:
            return False
        try:
            if init or not la.controlled:       # init: a mode was just applied, or the laptop resumed
                la.take_control(self.aura_device())
                if self._power is not None:     # upstream ba4f14cc: taking control drops boot/sleep flags
                    self.apply_power(*self._power)
            la.set_lamps(colors if keys else LA.zone_colors(la.lamps, colors))
        except hid.HidError as e:
            la.controlled = False
            raise AsusdError(str(e)) from e
        return True

    def direct(self, colors, fam, init=False, keys=False):
        self._refresh()
        if self._lamp_direct(colors, keys, init):
            return True
        if fam.is_acpi and self.sysfs and self.sysfs.rgb():
            return self.sysfs.direct(colors, fam)
        c = tuple(colors[0])
        if not keys and fam.no_direct_rgb:
            for m in P.direct_no_rgb(c):
                self.feature(m)
            return True
        init = init or self._init_direct
        self._init_direct = False
        if fam.is_strix:
            pk = P.direct_packets(fam, colors, init=init, keys=keys, g835=self.model.has("G835"))
            for i, m in enumerate(pk):
                self.feature(m)
                time.sleep(0.05 if init and i == 0 else 0.001)
            return True
        for i, m in enumerate(P.direct_single(c, init)):
            self.feature(m)
            if init and i == 0:
                time.sleep(0.05)
        return True

    def brightness(self):
        if self.sysfs:
            return self.sysfs.brightness()
        b = self.cfg.get("kbd_brightness_ac")
        return int(b) if b is not None else None

    def max_brightness(self):
        return self.sysfs.max_brightness() if self.sysfs else 3

    def set_brightness(self, level):
        """Aura.DirectBrightness: 0x5A input report (Ally: 0x5D feature); kernel LED when it exists."""
        if level == 0:
            self._init_direct = True
        if self.model.is_ally:
            self.feature(P.brightness_ally(level))
        else:
            self.write_input(P.brightness_input(level))
        if self.sysfs:
            self.sysfs.set_brightness(level)

    def power_zones(self):
        return [Z_KEYBOARD]

    def apply_power(self, f, fam):
        self._power = (f, fam)
        if self.model.is_ally:
            self.write_input(P.ally_power_message(f))
            return
        self.write([P.power_message(f)])
        if fam.is_acpi and self.sysfs:
            self.sysfs.apply_power(f, fam)

    def rear(self, mode, color, speed):
        self.write(P.apply_aura_messages(mode, color, color, P.speed_byte(speed)), P.REAR_LIGHT_PIDS)


# ===================================================================== facade
class Lighting:
    """Drop-in for asusd.Aura + the G-Helper Aura API. `ctl` needs .cfg, .model and .save()."""

    def __init__(self, ctl, backend: _Backend | None | object = ...):
        self.ctl = ctl
        self.backend = self._pick() if backend is ... else backend
        self._family: P.Family | None = None
        self.software = None          # set by services/lighting.py: runs the timed software modes

    # ---------------------------------------------------------------- selection
    def _pick(self) -> _Backend | None:
        a = asusd.Aura()
        if a.path:
            return AsusdBackend(a)
        model = self.ctl.model
        if model.no_aura and not SysfsBackend.present():
            return None
        if (model.is_tuf or model.is_vivo_zen_pro) and SysfsBackend.present():
            return SysfsBackend(model)
        if not asusd.available()[0]:
            devs = HidBackend.find()
            if devs:
                return HidBackend(model, self.ctl.cfg, devs)
        if SysfsBackend.present():
            return SysfsBackend(model)
        return None

    @property
    def path(self) -> str | None:
        return self.backend.path if self.backend else None

    @property
    def kind(self) -> str:
        return self.backend.name if self.backend else ""

    def available(self) -> tuple[bool, str]:
        return (self.backend is not None, "" if self.backend else "No Aura keyboard found")

    @property
    def cfg(self) -> dict:
        return self.ctl.cfg

    @property
    def family(self) -> P.Family:
        if self._family is None:
            base = P.family_from_model(self.ctl.model, self.cfg)
            try:
                self._family = self.backend.family(base) if self.backend else base
            except Exception as e:  # noqa: BLE001 - a probe must never break the UI
                log.warning("aura family: %s", e)
                self._family = base
            if isinstance(self.backend, HidBackend):
                try:
                    self.backend.init(self._family)
                except Exception as e:  # noqa: BLE001
                    log.warning("aura init: %s", e)
        return self._family

    def modes(self) -> dict[int, str]:
        """GetModes, minus hardware effects the backend says it can't do."""
        m = P.get_modes(self.family)
        hw = self.backend.hw_modes() if self.backend else set()
        if hw:
            m = {k: v for k, v in m.items() if k in P.SOFTWARE_MODES or k in hw}
        if not self.software_capable():
            m = {k: v for k, v in m.items() if k in P.HARDWARE_MODES}
        if not ambient_capture_available():
            m.pop(P.AMBIENT, None)
        return m

    def software_capable(self) -> bool:
        """Software modes need a direct-colour path (asusd DirectAddressingRaw, kbd_rgb_mode, hidraw)."""
        b = self.backend
        if b is None or self.family.is_white:
            return False
        if isinstance(b, SysfsBackend):
            return b.rgb()
        return True

    def rear_light(self) -> bool:
        return self.ctl.model.has_rear_light and self.backend is not None

    # ---------------------------------------------------------------- settings (upstream config keys)
    def mode(self) -> int:
        m = int(self.cfg.get("aura_mode", P.STATIC))
        return m if m in self.modes() else P.STATIC

    def color1(self) -> P.Color:
        return _cfg_color(self.cfg, "aura_color", (255, 255, 255))

    def color2(self) -> P.Color:
        return _cfg_color(self.cfg, "aura_color2", (0, 0, 0))

    def speed(self) -> int:
        s = int(self.cfg.get("aura_speed", P.NORMAL))
        return s if s in P.SPEEDS else P.NORMAL

    def store(self, **kw):
        for k, v in kw.items():
            if k in ("aura_color", "aura_color2", "rear_color"):
                v = P.to_argb(tuple(v))
            self.cfg[k] = v
        self.ctl.save()

    def import_asusd(self):
        """First run on asusd: take mode/colours/speed and the per-zone power states from asusd, so the app
        doesn't reset the keyboard (and the Extra boxes show what asusd has)."""
        if not isinstance(self.backend, AsusdBackend):
            return
        self.import_power_states()
        if "aura_mode" in self.cfg:
            return
        try:
            st = self.backend.aura.state()
        except AsusdError:
            return
        self.cfg.update(aura_mode=st.mode, aura_color=P.to_argb(st.colour1), aura_color2=P.to_argb(st.colour2),
                        aura_speed=SPEED_FROM_ASUSD.get(st.speed, P.NORMAL))

    POWER_SUFFIX = {Z_KEYBOARD: "", Z_KBD_AND_BAR: "", Z_ALLY: "", Z_LOGO: "_logo", Z_LIGHTBAR: "_bar",
                    Z_LID: "_lid", Z_REARGLOW: "_lid"}

    def import_power_states(self):
        """Seed missing keyboard_{awake,boot,sleep,shutdown}<zone> keys from asusd's LedPower."""
        try:
            states = self.backend.power_states()
        except AsusdError:
            return
        for zone, (boot, awake, sleep, shutdown) in states.items():
            sfx = self.POWER_SUFFIX.get(zone)
            if sfx is None:
                continue
            for name, val in (("awake", awake), ("boot", boot), ("sleep", sleep), ("shutdown", shutdown)):
                self.cfg.setdefault(f"keyboard_{name}{sfx}", int(bool(val)))

    # ---------------------------------------------------------------- apply
    def apply(self):
        """Aura.ApplyAura from the config."""
        if not self.backend:
            return
        mode, c1, c2, speed = self.mode(), self.color1(), self.color2(), self.speed()
        fam = self.family
        if self.ctl.model.is_ally:
            b = self.brightness_level()
            c1, c2 = P.dim(c1, b), P.dim(c2, b)
        sw = self.software
        if sw is not None:
            sw.mode_changed(mode)
        if mode in P.SOFTWARE_MODES:
            if sw is None:
                self.apply_software_once(mode)
            return
        self.backend.apply_mode(mode, c1, c2, speed, fam)
        self.apply_rear()
        from . import xgm                       # ApplyAura: XGM.LightMode, the dock follows the keyboard
        if xgm.connected():
            xgm.set_light_mode(mode, c1, c2, speed)

    def apply_software_once(self, mode: int, init: bool = True):
        """The one-shot part of the software modes (the service repeats the timed ones with init=False)."""
        fam = self.family
        if mode == P.GPUMODE:
            from . import gfx
            try:
                gm = gfx.mode()
            except Exception:  # noqa: BLE001
                gm = "standard"
            self.backend.static(P.gpu_mode_color(gm, self.cfg), fam)
        elif mode == P.BATTERY:
            from .sensors import battery_pct
            pct = battery_pct() or 100
            c = P.battery_color(pct)
            if self.ctl.model.is_ally:
                c = P.dim(c, self.brightness_level())
            self.backend.static(c, fam)
        elif mode == P.HEATMAP:
            from .sensors import cpu_temp_c
            t = cpu_temp_c() or 0
            self.direct_one(P.heatmap_color(t, P.HeatmapConfig.from_cfg(self.cfg)), init=init)
        elif mode == P.GRADIENT:
            if not fam.is_strix:
                self.direct_one(self.color1(), init=True)
            else:
                cols = P.gradient_colors(self.color1(), self.color2(), fam.lamp_array)
                self.backend.direct(cols, fam, init=True)
                self.backend.direct(cols, fam)
        elif mode == P.ZONETEST:
            self.backend.direct(P.ZONE_TEST, fam, init=True)
            if isinstance(self.backend, HidBackend) and not fam.lamp_array:
                self.backend.feature(P.direct_lightbar(fam, P.ZONE_TEST))
        elif mode == P.CUSTOM:
            self.apply_keys(self.key_colors(), init=True)
        # AUDIO / AUDIOPULSE / AMBIENT only run inside the lighting service

    def direct_one(self, color: P.Color, init=False):
        """Aura.ApplyDirect(Color): one colour, 8 zones on Strix keyboards."""
        if self.brightness_level() == 0 or not self.backend:
            return
        self.backend.direct([tuple(color)] * P.AURA_ZONES, self.family, init=init)

    def direct(self, colors: list[P.Color], init=False):
        if self.brightness_level() == 0 or not self.backend:
            return
        self.backend.direct(colors, self.family, init=init)

    def apply_rear(self):
        """Aura.ApplyRearLight (Z13 back panel, PID 0x18c6)."""
        if not self.rear_light():
            return
        mode = int(self.cfg.get("rear_mode", P.STATIC))
        mode = mode if mode in P.REAR_MODES else P.STATIC
        self.backend.rear(mode, _cfg_color(self.cfg, "rear_color", (255, 255, 255)), self.speed())

    # ---------------------------------------------------------------- per-key (Custom)
    def key_layout(self):
        """Aura.KeyLayout: (rows, targets) for the AuraKeys window."""
        fam = self.family
        rows, ids = L.laptop(self.ctl.model, fam.key_layout, fam.is_iso)
        if not fam.has_lightbar:
            rows = [r for r in rows if not any(k.name == "Lightbar" for k in r)]
            keep = sum(len(r) for r in rows)
            ids = ids[:keep] if keep <= len(ids) else ids
        la = self.backend.lamps if isinstance(self.backend, HidBackend) else None
        if la and fam.key_layout is None and la.lamps:
            lamps = la.lamp_tuples()
            if not fam.has_logo:
                lamps = [(x, y, u, p & ~0x04) for x, y, u, p in lamps]
            return L.map_lamps(rows, lamps) or L.from_lamps(lamps)
        return rows, (L.zones(rows) if fam.multi_zone else list(ids))

    def key_targets(self) -> int:
        fam = self.family
        la = self.backend.lamps if isinstance(self.backend, HidBackend) else None
        if la and fam.key_layout is None:
            return len(la.lamps)
        return P.AURA_ZONES if fam.multi_zone else P.LED_COUNT

    def key_colors(self) -> list[P.Color]:
        """AppConfig.GetColors('aura_keys', n, Color1)."""
        n = self.key_targets()
        stored = self.cfg.get("aura_keys") or []
        c1 = self.color1()
        return [P.int_color(stored[i], c1) if i < len(stored) else c1 for i in range(n)]

    def store_key_colors(self, colors: list[P.Color]):
        self.cfg["aura_keys"] = [P.to_argb(tuple(c)) for c in colors]
        self.ctl.save()

    def apply_keys(self, colors: list[P.Color], init=False):
        if not self.backend or self.brightness_level() == 0:
            return
        fam = self.family
        if fam.multi_zone:
            self.backend.direct(colors, fam, init=init)
        else:
            self.backend.direct(colors, fam, init=init, keys=True)

    # ---------------------------------------------------------------- brightness
    def brightness_level(self) -> int:
        try:
            b = self.backend.brightness() if self.backend else None
        except AsusdError:
            b = None
        if b is None:
            from .sensors import on_battery
            try:
                bat = on_battery()
            except Exception:  # noqa: BLE001
                bat = False
            b = int(self.cfg.get("kbd_brightness_battery" if bat else "kbd_brightness_ac", 1))
        return max(0, min(3, int(b)))

    # ---------------------------------------------------------------- power (ApplyPower)
    def backlight_zones(self) -> bool:
        return self.ctl.model.is_backlight_zones

    def apply_power(self, on_battery: bool):
        if not self.backend:
            return
        f = P.power_flags(self.cfg, self.backlight_zones(), on_battery, self.ctl.model.is_z13)
        self.backend.apply_power(f, self.family)

    def migrate_power_cfg(self):
        """Older G-Helper Linux builds stored kbd_awake / kbd_battery per asusd zone: move to upstream keys."""
        names = {Z_KEYBOARD: "", Z_LOGO: "_logo", Z_LIGHTBAR: "_bar", Z_LID: "_lid"}
        old_awake, old_bat = self.cfg.pop("kbd_awake", None), self.cfg.pop("kbd_battery", None)
        for z, suffix in names.items():
            if old_awake and str(z) in old_awake:
                self.cfg.setdefault(f"keyboard_awake{suffix}", int(bool(old_awake[str(z)])))
            if old_bat and str(z) in old_bat:
                self.cfg.setdefault(f"keyboard_awake{suffix}_bat", int(bool(old_bat[str(z)])))

    # ---------------------------------------------------------------- asusd.Aura drop-in
    def supported_modes(self) -> list[int]:
        return list(self.modes())

    def state(self) -> AuraState:
        return AuraState(self.mode(), self.color1(), self.color2(), P.ASUSD_SPEED[self.speed()], "Right",
                         self.brightness_level())

    def set(self, mode: int, colour1, colour2=(0, 0, 0), speed: str = "Med", direction: str = "Right"):
        self.store(aura_mode=int(mode), aura_color=tuple(colour1), aura_color2=tuple(colour2),
                   aura_speed=SPEED_FROM_ASUSD.get(speed, P.NORMAL))
        self.apply()

    def brightness(self) -> int:
        if not self.backend:
            raise AsusdError("No Aura keyboard")
        return self.brightness_level()

    def max_brightness(self) -> int:
        try:
            return self.backend.max_brightness() if self.backend else 3
        except AsusdError:
            return 3

    def set_brightness(self, level: int):
        """Aura.ApplyBrightness."""
        if not self.backend:
            raise AsusdError("No Aura keyboard")
        level = max(0, min(self.max_brightness(), int(level)))
        self.backend.set_brightness(level)
        if level > 0 and self.mode() in (P.GRADIENT, P.CUSTOM):
            self.apply()
        if self.ctl.model.is_ally:
            self.apply()

    def supported_power_zones(self) -> list[int]:
        try:
            return self.backend.power_zones() if self.backend else []
        except AsusdError:
            return []

    def power_states(self) -> dict[int, list[bool]]:
        return self.backend.power_states() if self.backend else {}

    def set_power_states(self, zone: int, states: list[bool]):
        if not self.backend:
            raise AsusdError("No Aura keyboard")
        self.backend.set_power_states(zone, states)


def lighting(ctl) -> Lighting:
    """The controller's Lighting (ctl.aura when it is one, else one cached on the controller)."""
    a = getattr(ctl, "aura", None)
    if isinstance(a, Lighting):
        return a
    lt = getattr(ctl, "_lighting", None)
    if lt is None:
        lt = Lighting(ctl)
        ctl._lighting = lt
    return lt
