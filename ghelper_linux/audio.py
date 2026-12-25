"""System audio capture for the audio-reactive modes (Aura Audio Spectrum/Pulse, AniMe and Slash
audio bars), the Linux counterpart of G-Helper's WASAPI loopback capture.

Captures the default output's monitor through `parec` (PipeWire-Pulse or PulseAudio) on a thread and
exposes the latest FFT magnitude spectrum. numpy is optional; without it a coarse pure-Python DFT of
the requested bands is used.

    a = AudioCapture(); a.start()
    bands = a.bands(16)        # 16 values 0..1, low to high frequency
    bass, treble = a.bass_treble()
    a.stop()
"""
from __future__ import annotations

import logging
import math
import shutil
import struct
import subprocess
import threading
import time

log = logging.getLogger("ghelper")
RATE = 22050
CHUNK = 1024                      # samples per analysis window (~46 ms)
REVIVE_S = 5.0                    # how often a capture that ended is started again

try:
    import numpy as np
except ImportError:  # pragma: no cover - numpy is optional
    np = None


def available() -> tuple[bool, str]:
    if shutil.which("parec"):
        return True, ""
    return False, "Audio capture needs parec (pipewire-pulse or pulseaudio-utils)"


class AudioCapture:
    def __init__(self):
        self._proc: subprocess.Popen | None = None
        self._thread: threading.Thread | None = None
        self._samples: list[float] = [0.0] * CHUNK
        self._lock = threading.Lock()
        self._users = 0
        self._started = 0.0

    # ---------------------------------------------------------------- lifecycle (ref-counted)
    def start(self):
        self._users += 1
        if self._proc and self._proc.poll() is None:
            return                      # a parec that exited (PipeWire restart) is started again below
        ok, why = available()
        if not ok:
            raise RuntimeError(why)
        self._spawn()

    def _spawn(self):
        self._started = time.monotonic()
        self._proc = subprocess.Popen(
            ["parec", "--device=@DEFAULT_MONITOR@", "--format=float32le", f"--rate={RATE}", "--channels=1",
             "--latency-msec=30", "--raw", "--client-name=G-Helper Linux"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self._thread = threading.Thread(target=self._reader, daemon=True)
        self._thread.start()

    def stop(self, force: bool = False):
        self._users = 0 if force else max(0, self._users - 1)
        if self._users or not self._proc:
            return
        self._proc.terminate()
        self._proc = None

    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def _revive(self):
        """parec ends when PipeWire restarts: silence instead of the last sound, and a new capture."""
        with self._lock:
            if not self._users or self._proc is None or self._proc.poll() is None:
                return
            self._samples = [0.0] * CHUNK
            if time.monotonic() - self._started < REVIVE_S:
                return
            try:
                self._spawn()
            except OSError as e:
                log.info("audio capture: %s", e)

    def _reader(self):
        proc = self._proc
        size = CHUNK * 4
        while proc and proc.poll() is None:
            data = proc.stdout.read(size)
            if len(data) < size:
                break
            samples = struct.unpack(f"<{CHUNK}f", data)
            with self._lock:
                self._samples = list(samples)

    # ---------------------------------------------------------------- analysis
    def spectrum(self) -> list[float]:
        """Magnitudes of the last window's positive frequencies (CHUNK/2 bins)."""
        self._revive()
        with self._lock:
            s = self._samples
        if np is not None:
            win = np.hanning(len(s))
            return list(np.abs(np.fft.rfft(np.asarray(s) * win))[: len(s) // 2] / (len(s) / 4))
        return _slow_spectrum(s, 64)

    def bands(self, n: int, f_lo: float = 40.0, f_hi: float = 10000.0) -> list[float]:
        """n log-spaced bands between f_lo and f_hi Hz, each 0..1 (dB scaled)."""
        spec = self.spectrum()
        if not spec:
            return [0.0] * n
        bin_hz = RATE / 2 / len(spec)
        edges = [f_lo * (f_hi / f_lo) ** (i / n) for i in range(n + 1)]
        out = []
        for i in range(n):
            a = max(1, int(edges[i] / bin_hz))
            b = max(a + 1, int(edges[i + 1] / bin_hz))
            mag = max(spec[a:b] or [0.0])
            db = 20 * math.log10(mag + 1e-9)
            out.append(min(1.0, max(0.0, (db + 60) / 60)))   # -60 dB .. 0 dB -> 0..1
        return out

    def level(self) -> float:
        """RMS loudness 0..1 (for pulse effects)."""
        self._revive()
        with self._lock:
            s = self._samples
        rms = math.sqrt(sum(x * x for x in s) / len(s)) if s else 0.0
        return min(1.0, max(0.0, (20 * math.log10(rms + 1e-9) + 50) / 50))

    def bass_treble(self) -> tuple[float, float]:
        """G-Helper's Slash audio pattern inputs, as percentages 0..100."""
        b = self.bands(8)
        return 100 * sum(b[:3]) / 3, 100 * sum(b[4:]) / 4


def _slow_spectrum(s: list[float], bins: int) -> list[float]:
    n = len(s)
    out = []
    for k in range(1, bins + 1):
        f = k * (n // 2) // bins
        re = sum(x * math.cos(2 * math.pi * f * i / n) for i, x in enumerate(s))
        im = sum(x * math.sin(2 * math.pi * f * i / n) for i, x in enumerate(s))
        out.append(math.hypot(re, im) / (n / 4))
    return out


_shared: AudioCapture | None = None


def shared() -> AudioCapture:
    """One capture process for every consumer (keyboard, matrix and slash may all listen at once)."""
    global _shared
    if _shared is None:
        _shared = AudioCapture()
    return _shared
