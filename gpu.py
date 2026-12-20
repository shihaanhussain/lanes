"""NVIDIA GPU load, VRAM and temperature through nvml.dll (ships with the driver). stats() -> dict or None."""
import ctypes

_h = None


class _Util(ctypes.Structure):
    _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]


class _Mem(ctypes.Structure):
    _fields_ = [("total", ctypes.c_ulonglong), ("free", ctypes.c_ulonglong), ("used", ctypes.c_ulonglong)]


def _init():
    global _h, _dll
    if _h is None:
        _dll = ctypes.CDLL("nvml.dll")  # raises OSError without an NVIDIA driver
        if _dll.nvmlInit_v2() != 0:
            raise OSError("NVML didn't start")
        h = ctypes.c_void_p()
        if _dll.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(h)) != 0:
            raise OSError("no NVIDIA GPU")
        _h = h
    return _dll, _h


def name():
    dll, h = _init()
    buf = ctypes.create_string_buffer(96)
    dll.nvmlDeviceGetName(h, buf, 96)
    return buf.value.decode(errors="replace")


def stats():
    """{"load": %, "vram_used": GB, "vram_total": GB, "temp": °C}, or None if there's no NVIDIA GPU."""
    try:
        dll, h = _init()
    except OSError:
        return None
    u, m, t = _Util(), _Mem(), ctypes.c_uint()
    if dll.nvmlDeviceGetUtilizationRates(h, ctypes.byref(u)) or dll.nvmlDeviceGetMemoryInfo(h, ctypes.byref(m)):
        return None
    dll.nvmlDeviceGetTemperature(h, 0, ctypes.byref(t))  # 0 = the GPU die
    why = ctypes.c_ulonglong(0)
    reasons = []
    if dll.nvmlDeviceGetCurrentClocksThrottleReasons(h, ctypes.byref(why)) == 0:
        bits = why.value
        if bits & (0x20 | 0x40):  # software or hardware thermal slowdown
            reasons.append("heat")
        if bits & 0x80:  # hardware power brake (PSU or power connector)
            reasons.append("power brake")
        if bits & 0x4:  # at the power limit: normal under full load, shown but not an alarm
            reasons.append("power limit")
    return {"load": u.gpu, "vram_used": m.used / 1024 ** 3, "vram_total": m.total / 1024 ** 3, "temp": t.value,
            "throttle": reasons}


def driver():
    """Installed NVIDIA driver version, e.g. '591.44', or None."""
    try:
        dll, _ = _init()
    except OSError:
        return None
    buf = ctypes.create_string_buffer(80)
    return buf.value.decode() if dll.nvmlSystemGetDriverVersion(buf, 80) == 0 else None


if __name__ == "__main__":
    s = stats()
    assert s is None or 0 <= s["load"] <= 100 and 0 < s["vram_total"], s
    print(name() if s else "no NVIDIA GPU", s)
