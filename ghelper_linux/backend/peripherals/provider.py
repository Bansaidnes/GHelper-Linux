"""Detection and bookkeeping of connected peripherals (app/Peripherals/PeripheralsProvider.cs: mice and
headsets).

`scan()` is the DetectAllAsusMice / DetectAllAsusHeadsets of upstream: look at every ASUS hidraw node, connect
the models it knows, drop the ones that went away. Hotplug is polling-based (services/peripherals.py calls scan() every few
seconds): upstream reacts to HidSharp's device-list event, hidraw has no equivalent without udev bindings.
Battery is re-read at most every 20 s (RefreshBatteryForAllDevices)."""
from __future__ import annotations

import logging
import re
import threading
import time

from ... import hid, sysfs
from . import channel, fake
from .channel import Channel, ChannelTimeout
from .headset import HEADSETS, AsusHeadset
from .headset import matches as headset_matches
from .models import (DETECT, HARPE2_EXTREME, HARPE2_PID, HARPE2_WIRELESS, MODELS, OMNI_BOOSTER_QUERY,
                     OMNI_MODELS, OMNI_PAIR_QUERY, OMNI_PID)
from .mouse import AsusMouse
from .spec import MouseSpec

log = logging.getLogger("ghelper")

BATTERY_INTERVAL = 20.0       # seconds


def iface_of(dev: hid.Device) -> int | None:
    """USB interface number of a hidraw node (upstream's "mi_NN" path filter)."""
    if dev.interface:
        try:
            return int(dev.interface.split(".")[-1])
        except ValueError:
            pass
    ev = sysfs.read(f"{dev.sys}/device/uevent", "") or ""
    m = re.search(r"HID_PHYS=.*/input(\d+)", ev)
    return int(m.group(1)) if m else None


def matches(spec: MouseSpec, dev: hid.Device) -> bool:
    if dev.vid != spec.vid or dev.pid != spec.pid:
        return False
    if spec.iface is not None:
        i = iface_of(dev)
        if i is not None and i != spec.iface:
            return False
    if spec.report_id and not dev.has_report(spec.report_id):
        return False
    return True


class Peripherals:
    """Connected devices: mice and headsets. Keyboards are not ported (docs/NOT-PORTED.md)."""

    def __init__(self, cfg: dict | None = None, save=None):
        self.cfg = cfg if cfg is not None else {}
        self._save = save or (lambda: None)
        self.mice: list[AsusMouse] = []
        self.headsets: list[AsusHeadset] = []
        self.lock = threading.RLock()
        self.scan_lock = threading.Lock()
        self.listeners: list = []           # callable(): the set of devices or a battery value changed
        self.last_battery = 0.0
        self.last_error = ""

    # ---------------------------------------------------------------- queries
    def snapshot(self) -> list[AsusMouse]:
        with self.lock:
            return list(self.mice)

    def headset_snapshot(self) -> list[AsusHeadset]:
        with self.lock:
            return list(self.headsets)

    def devices(self) -> list:
        """Every connected device, mice first (the order of the main window's buttons)."""
        with self.lock:
            return [*self.mice, *self.headsets]

    def any_connected(self) -> bool:
        with self.lock:
            return bool(self.mice or self.headsets)

    def is_connected(self, key) -> bool:
        with self.lock:
            return any(m.key == key for m in (*self.mice, *self.headsets))

    def aura_sync(self) -> bool:
        return bool(int(self.cfg.get("mouse_aura_sync", 0)))

    def set_aura_sync(self, on: bool):
        self.cfg["mouse_aura_sync"] = 1 if on else 0
        self._save()

    def headset_aura_sync(self) -> bool:
        return bool(int(self.cfg.get("headset_aura_sync", 0)))

    def set_headset_aura_sync(self, on: bool):
        self.cfg["headset_aura_sync"] = 1 if on else 0
        self._save()

    def subscribe(self, fn):
        if fn not in self.listeners:
            self.listeners.append(fn)

    def unsubscribe(self, fn):
        if fn in self.listeners:
            self.listeners.remove(fn)

    def _notify(self, *_):
        for fn in list(self.listeners):
            try:
                fn()
            except Exception:  # noqa: BLE001
                log.exception("peripherals listener")

    # ---------------------------------------------------------------- scan
    def scan(self) -> bool:
        """Detect new devices, forget vanished ones. True when the device set changed."""
        with self.scan_lock:
            return self._scan()

    def _scan(self) -> bool:
        if sysfs.ROOT:
            fake.install()
        try:
            devs = hid.find_all(hid.ASUS_VID)
        except Exception as e:  # noqa: BLE001
            self.last_error = str(e)
            return False
        present = {d.node for d in devs}
        changed = False
        with self.lock:
            gone = [m for m in self.mice if m.path not in present]
            gone_hs = [h for h in self.headsets if h.path not in present]
        for m in gone:
            self._drop(m)
            changed = True
        for h in gone_hs:
            self._drop_headset(h)
            changed = True
        known = {m.path for m in self.devices()}
        found: list[tuple[MouseSpec, hid.Device, bool]] = []
        for d in devs:
            if d.node in known:
                continue
            if d.pid in HEADSETS:
                cls = HEADSETS[d.pid]
                if headset_matches(cls, d) and not any(type(h) is cls for h in self.headset_snapshot()):
                    if self._connect_headset(cls, d):
                        changed = True
                continue
            if d.pid == OMNI_PID:
                r = self._detect_omni(d)
                if r:
                    found.append(r)
                continue
            if d.pid == HARPE2_PID:
                if d.has_report(0x03) or not d.reports.input:
                    ext = "EXTREME" in d.name.upper()
                    found.append((HARPE2_EXTREME if ext else HARPE2_WIRELESS, d, False))
                continue
            for key in DETECT:
                spec = MODELS[key]
                if matches(spec, d):
                    found.append((spec, d, False))
                    break
        for spec, d, booster in found:
            if self._connect(spec, d, booster):
                changed = True
        return changed

    def _detect_omni(self, dev: hid.Device):
        """The 0x1ACE receiver: ask which devices it has paired (report 0x01) and take the first mouse."""
        if not (dev.has_report(0x01) and dev.has_report(0x03)) and not dev.fake:
            return None
        i = iface_of(dev)
        if i is not None and i != 2:
            return None
        ch = Channel(dev, 0x01, 64, timeout=2.0)
        try:
            ch.write(OMNI_PAIR_QUERY)
            r = ch.read()
        except (ChannelTimeout, hid.HidError):
            return None
        finally:
            ch.close()
        log.info("Omni paired devices: %s", AsusMouse.hexs(r[5:17]))
        spec = None
        for off in range(5, len(r) - 3, 4):
            pid = r[off] | (r[off + 1] << 8)
            if pid == 0:
                break
            spec = OMNI_MODELS.get(pid)
            if spec:
                log.info("Omni slot @%d: %04X -> %s", off, pid, spec.name)
                break
            log.info("Omni slot @%d: %04X (keyboard or unknown, skipped)", off, pid)
        if spec is None:
            return None
        ch = Channel(dev, 0x03, 64, timeout=2.0)
        booster = False
        try:
            ch.write(OMNI_BOOSTER_QUERY)
            booster = ch.read()[5] == 0x01
        except (ChannelTimeout, hid.HidError):
            pass
        finally:
            ch.close()
        return spec, dev, booster

    def _connect(self, spec: MouseSpec, dev: hid.Device, booster: bool) -> bool:
        m = AsusMouse(spec, dev, self.cfg, self._save)
        m.booster = booster
        try:
            for attempt in range(3):               # the mouse needs a moment to register its sub-devices
                m.synchronize()
                if m.ready:
                    break
                time.sleep(0.25 if not dev.fake else 0)
                log.info("%s: synchronising, try %d", m.name, attempt + 1)
        except Exception as e:  # noqa: BLE001
            log.warning("%s: failed to connect: %s", m.name, e)
            m.close()
            return False
        m.on_disconnect = self._drop
        m.on_change = self._notify
        with self.lock:
            self.mice.append(m)
        log.info("%s added: %d device(s) connected", m.name, len(self.mice))
        self._notify()
        return True

    def _connect_headset(self, cls: type[AsusHeadset], dev: hid.Device) -> bool:
        """ConnectHeadset: a headset whose control interface can't be opened is listed as not ready."""
        h = cls(dev, self.cfg, self._save)
        try:
            h.synchronize()
        except hid.HidError as e:
            log.warning("%s: %s", h.name, e)
        except Exception as e:  # noqa: BLE001
            log.warning("%s: failed to connect: %s", h.name, e)
            h.close()
            return False
        h.on_change = self._notify
        with self.lock:
            self.headsets.append(h)
        log.info("%s added on %s (ready: %s)", h.name, dev.node, h.ready)
        self._notify()
        return True

    def _drop_headset(self, h: AsusHeadset):
        with self.lock:
            if h not in self.headsets:
                return
            self.headsets.remove(h)
        h.close()
        log.info("%s removed", h.name)
        self._notify()

    def _drop(self, m: AsusMouse):
        with self.lock:
            if m not in self.mice:
                return
            self.mice.remove(m)
        m.close()
        log.info("%s removed", m.name)
        self._notify()

    # ---------------------------------------------------------------- battery
    def refresh_battery(self, force: bool = False):
        """RefreshBatteryForAllDevices: devices not ready are synchronised again, the others read their battery."""
        now = time.monotonic()
        if not force and now - self.last_battery < BATTERY_INTERVAL:
            return
        self.last_battery = now
        for m in self.snapshot():
            try:
                if not m.ready:
                    m.synchronize()
                else:
                    m.read_battery()
            except Exception as e:  # noqa: BLE001
                log.info("%s: battery refresh failed: %s", m.name, e)
        for h in self.headset_snapshot():
            try:
                if not h.ready:
                    h.synchronize()           # a wireless headset that was off, or a node that didn't open
                elif h.has_battery():
                    h.read_battery()
                else:
                    continue
                self._notify()
            except Exception as e:  # noqa: BLE001
                log.debug("%s: battery refresh failed: %s", h.name, e)

    # ---------------------------------------------------------------- Aura
    def sync_mice_with_aura(self, mode: int, color, speed: int):
        """SyncMiceWithKeyboardAura: copy the laptop keyboard's Aura mode to every mouse (when enabled)."""
        if not self.aura_sync():
            return
        for m in self.snapshot():
            try:
                m.sync_from_keyboard_aura(mode, color, speed)
            except Exception as e:  # noqa: BLE001
                log.info("%s: Aura sync failed: %s", m.name, e)

    def sync_headsets_with_aura(self, mode: int, color):
        """SyncHeadsetsWithAura: copy the laptop keyboard's Aura effect and colour to every headset."""
        if not self.headset_aura_sync():
            return
        for h in self.headset_snapshot():
            try:
                h.sync_from_keyboard_aura(mode, color)
            except Exception as e:  # noqa: BLE001
                log.info("%s: Aura sync failed: %s", h.name, e)

    def stream_color(self, color):
        """StreamMouseColor: per-frame colour from the software lighting modes (when enabled)."""
        if not self.aura_sync():
            return
        for m in self.snapshot():
            m.write_color_direct(color)

    def close(self):
        for m in self.snapshot():
            m.close()
        for h in self.headset_snapshot():
            h.close()


_instance: Peripherals | None = None


def peripherals(ctl=None) -> Peripherals:
    """The shared instance, bound to the controller's config on first use."""
    global _instance
    if _instance is None:
        cfg = getattr(ctl, "cfg", None)
        save = getattr(ctl, "save", None)
        _instance = Peripherals(cfg, save)
    return _instance


def reset():
    global _instance
    if _instance:
        _instance.close()
    _instance = None
    channel.RESPONDER = None
