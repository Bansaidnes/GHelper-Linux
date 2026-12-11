"""Status LEDs and the ambient light sensor, the Linux side of G-Helper's MicMuteLed / SoundMuteLed /
CameraLed / StatusLed ACPI calls (app/Input/InputDispatcher.cs) and app/Input/AmbientLight.cs.

asus-wmi registers these LED class devices when the firmware has them:
  platform::micmute (trigger audio-micmute), platform::mute (audio-mute), asus::camera, asus::lightbar,
  asus::kbd_backlight, asus::touchpad, asus::wlan.
The audio triggers make the kernel follow ALSA mute state by itself, which is what upstream does by hand
on Vivobook/Zenbook. Duo keyboards take the mic-mute LED as a 0x5A HID report instead.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass

from .. import hid, sysfs

LEDS = "/sys/class/leds"
KNOWN = {"platform::micmute": "Mic mute", "platform::mute": "Mute", "asus::camera": "Camera",
         "asus::lightbar": "Lightbar", "asus::kbd_backlight": "Keyboard", "asus::touchpad": "Touchpad",
         "asus::wlan": "Wi-Fi"}
AUDIO_TRIGGERS = {"platform::micmute": "audio-micmute", "platform::mute": "audio-mute"}


@dataclass
class Led:
    name: str
    label: str
    brightness: int
    max_brightness: int
    trigger: str           # active trigger ("none" if manual)

    @property
    def on(self) -> bool:
        return self.brightness > 0

    @property
    def follows_audio(self) -> bool:
        return AUDIO_TRIGGERS.get(self.name) == self.trigger


def _active_trigger(raw: str | None) -> str:
    """'none [audio-micmute] disk' -> 'audio-micmute'."""
    for t in (raw or "").split():
        if t.startswith("[") and t.endswith("]"):
            return t[1:-1]
    return "none"


def read(name: str) -> Led | None:
    base = f"{LEDS}/{name}"
    if not sysfs.exists(base + "/brightness"):
        return None
    return Led(name, KNOWN.get(name, name), sysfs.read_int(base + "/brightness", 0) or 0,
               sysfs.read_int(base + "/max_brightness", 1) or 1, _active_trigger(sysfs.read(base + "/trigger")))


def status_leds() -> list[Led]:
    """The ASUS status LEDs present on this machine (keyboard backlight excluded: Aura handles it)."""
    out = []
    for name in KNOWN:
        if name == "asus::kbd_backlight":
            continue
        led = read(name)
        if led:
            out.append(led)
    return out


def set_led(name: str, on: bool):
    """Switch an asus::* LED (lightbar, camera). The root helper's allowlist only covers asus::* LEDs."""
    if not name.startswith("asus::"):
        raise sysfs.SysfsError(f"{name}: not an asus:: LED")
    led = read(name)
    if led is None:
        raise sysfs.SysfsError(f"{name}: not present")
    sysfs.write(f"{LEDS}/{name}/brightness", led.max_brightness if on else 0)


def lightbar() -> Led | None:
    return read("asus::lightbar")


def set_lightbar(on: bool):
    set_led("asus::lightbar", on)


def camera_led() -> Led | None:
    """AsusACPI.CameraLed (read for the camera toast; the camera toggle itself is a hotkey action)."""
    return read("asus::camera")


# ------------------------------------------------------------------ Duo mic-mute LED (InputDispatcher.MicMuteLED)
def duo_micmute_report(muted: bool) -> bytes:
    return bytes([0x5A, 0xD0, 0x7C, 0x01 if muted else 0x00])


def set_duo_micmute(muted: bool) -> int:
    """Send the mic-mute LED report to every ASUS 0x5A input device. Returns how many got it."""
    n = 0
    for d in hid.find_all(hid.ASUS_VID, None, report_id=0x5A):
        try:
            d.set_feature(duo_micmute_report(muted))
            n += 1
        except hid.HidError:
            pass
    return n


def mic_muted() -> bool | None:
    """Default source mute state through pactl (PipeWire-Pulse / PulseAudio); None if unknown."""
    if not shutil.which("pactl"):
        return None
    try:
        r = subprocess.run(["pactl", "get-source-mute", "@DEFAULT_SOURCE@"], capture_output=True, text=True,
                           timeout=2, env={**os.environ, "LC_ALL": "C"})     # "Mute: ja" in German
    except (OSError, subprocess.SubprocessError):
        return None
    out = r.stdout.strip().lower()
    return None if r.returncode or ":" not in out else out.endswith("yes")


# ------------------------------------------------------------------ ambient light sensor (AmbientLight.cs)
def light_sensor() -> str | None:
    """First IIO device with an illuminance channel (hid-sensor-als, acpi-als, ...)."""
    for d in sysfs.glob("/sys/bus/iio/devices/iio:device*"):
        if sysfs.exists(d + "/in_illuminance_input") or sysfs.exists(d + "/in_illuminance_raw"):
            return d
    return None


def lux(dev: str | None = None) -> float | None:
    dev = dev or light_sensor()
    if not dev:
        return None
    v = sysfs.read(dev + "/in_illuminance_input")
    try:
        if v is not None:
            return float(v)
        raw = float(sysfs.read(dev + "/in_illuminance_raw", "nan"))
        scale = float(sysfs.read(dev + "/in_illuminance_scale", "1") or 1)
        offset = float(sysfs.read(dev + "/in_illuminance_offset", "0") or 0)
        val = (raw + offset) * scale
        return None if val != val else val
    except ValueError:
        return None


def ambient_level(lux_value: float, threshold: int = 10) -> int:
    """AmbientLight.Timer_Elapsed: backlight level 0..3 for a lux reading (backlight_ambient_lux threshold)."""
    threshold = max(1, min(400, int(threshold)))
    if lux_value < threshold * 15 / 400:
        return 3
    if lux_value < threshold / 4:
        return 2
    if lux_value < threshold:
        return 1
    return 0
