"""Request/response channel to one mouse (the WindowsUsbProvider of app/AnimeMatrix/Communication).

Windows' HidSharp sends output reports and reads input reports on one open stream. hidraw queues input
reports per open file descriptor, so the descriptor stays open between a request and its reply (hid.Device.read
opens one per call, which would miss the answer). For report id 0 ("no numbered reports") the kernel strips
the id on write and does not add one on read; this class puts the leading 0 back on read so packets look
like upstream's (`packet[0] = reportId`).

Under a fixture root nothing touches /dev: writes go to hid.FAKE_LOG and answers come from `responder`
(see fake.py)."""
from __future__ import annotations

import errno
import os
import select
import time

from ... import hid

# fake firmware hook: callable(device, packet) -> bytes | None; set by fake.py or by tests
RESPONDER = None


class ChannelTimeout(TimeoutError):
    pass


class Channel:
    def __init__(self, dev: hid.Device, report_id: int, size: int, timeout: float = 0.3):
        self.dev = dev
        self.rid = report_id
        self.size = size
        self.timeout = timeout
        self.fd: int | None = None
        self._queue: list[bytes] = []
        self.responder = None          # per-channel override of the module-level RESPONDER

    # ---------------------------------------------------------------- lifecycle
    def open(self):
        if self.dev.fake or self.fd is not None:
            return
        try:
            self.fd = os.open(self.dev.node, os.O_RDWR | os.O_NONBLOCK)
        except OSError as e:
            if e.errno in (errno.EACCES, errno.EPERM):
                raise hid.HidError(f"No permission for {self.dev.node}: install the udev rule (install.sh)") from e
            raise hid.HidError(f"{self.dev.node}: {e.strerror}") from e

    def close(self):
        if self.fd is not None:
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.fd = None

    # ---------------------------------------------------------------- io
    def write(self, data: bytes):
        data = bytes(data)[:self.size].ljust(self.size, b"\0")
        if self.dev.fake:
            hid.FAKE_LOG.append((self.dev.node, "output", data))
            fn = self.responder or RESPONDER
            resp = fn(self.dev, data) if fn else None
            if resp is not None:
                self._queue.append(bytes(resp)[:self.size].ljust(self.size, b"\0"))
            return
        self.open()
        try:
            os.write(self.fd, data)
        except BlockingIOError as e:
            raise ChannelTimeout("write would block") from e
        except OSError as e:
            self.close()
            raise hid.HidError(f"{self.dev.node} write: {e.strerror}") from e

    def read(self, timeout: float | None = None) -> bytes:
        """One input report of `size` bytes (report id first); ChannelTimeout when none arrives."""
        if self.dev.fake:
            if self._queue:
                return self._queue.pop(0)
            raise ChannelTimeout("no fake response")
        self.open()
        deadline = time.monotonic() + (self.timeout if timeout is None else timeout)
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                raise ChannelTimeout("read timeout")
            ready, _, _ = select.select([self.fd], [], [], left)
            if not ready:
                continue
            try:
                data = os.read(self.fd, 256)
            except BlockingIOError:
                continue
            except OSError as e:
                self.close()
                raise hid.HidError(f"{self.dev.node} read: {e.strerror}") from e
            if not data:
                continue
            if self.rid == 0:
                data = b"\0" + data
            return data[:self.size].ljust(self.size, b"\0")

    def drain(self):
        """Throw away stale input reports (Device.Drain)."""
        if self.dev.fake:
            self._queue.clear()
            return
        try:
            self.open()
            while True:
                ready, _, _ = select.select([self.fd], [], [], 0.001)
                if not ready:
                    return
                os.read(self.fd, 256)
        except (OSError, hid.HidError):
            return
