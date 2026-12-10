"""NVML wrapper: no leaked nvmlInit."""


def test_nvml_init_is_released_when_the_gpu_is_gone(monkeypatch):
    """A failed handle lookup (the GPU vanished mid-switch) must not leak nvmlInit: it keeps /dev/nvidiactl open."""
    import ctypes

    from ghelper_linux.backend import nvml

    calls = []

    class Lib:
        def __getattr__(self, name):
            def fn(*_a):
                calls.append(name)
                return 999 if name == "nvmlDeviceGetHandleByPciBusId_v2" else 0
            return fn
    monkeypatch.setattr(ctypes, "CDLL", lambda _n: Lib())
    try:
        nvml.Nvml(bus_id="00000000:01:00.0")
    except nvml.NvmlError:
        pass
    assert calls == ["nvmlInit_v2", "nvmlDeviceGetHandleByPciBusId_v2", "nvmlShutdown"]

