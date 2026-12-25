"""Lenovo Legion per-key RGB ("Spectrum") keyboard brightness over its HID feature report. No admin needed.

Protocol as in LenovoLegionToolkit (SpectrumKeyboardBacklightController.cs, Native.cs): a 960-byte feature report,
id 7, header 07 <op> C0 03. Op 0xCD reads the brightness (answer byte 4), op 0xCE sets it (0..9).
Only brightness is touched: effects, profiles and per-key colours stay as the firmware has them.
"""
import ctypes, threading, time
from ctypes import wintypes as W
import mousedpi as hid, store

VENDOR, PID_MASK, PID_MATCH, REPORT = 0x048D, 0xFF00, 0xC900, 960
OP_GET, OP_SET = 0xCD, 0xCE
MAX_LEVEL = 9
_LOCK = threading.Lock()
_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_hidd = ctypes.WinDLL("hid")
_hidd.HidD_SetFeature.argtypes = _hidd.HidD_GetFeature.argtypes = [W.HANDLE, ctypes.c_void_p, W.ULONG]
_k32.CreateFileW.restype = W.HANDLE
_k32.CreateFileW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, ctypes.c_void_p, W.DWORD, W.DWORD, W.HANDLE]
_k32.CloseHandle.argtypes = [W.HANDLE]


def _open():
    """Handle of the keyboard's 960-byte feature collection, or None when this PC has no such keyboard."""
    for path in hid._hid_paths():
        if f"vid_{VENDOR:04x}" not in path.lower():
            continue
        h = _k32.CreateFileW(path, 0xC0000000, 3, None, 3, 0, None)
        if h in (None, hid.INVALID):
            continue
        attrs, caps, pre = hid.HIDD_ATTRIBUTES(Size=ctypes.sizeof(hid.HIDD_ATTRIBUTES)), hid.HIDP_CAPS(), ctypes.c_void_p()
        ok = hid._hid.HidD_GetAttributes(h, ctypes.byref(attrs)) and hid._hid.HidD_GetPreparsedData(h, ctypes.byref(pre))
        if ok:
            hid._hid.HidP_GetCaps(pre, ctypes.byref(caps))
            hid._hid.HidD_FreePreparsedData(pre)
        if ok and attrs.VendorID == VENDOR and attrs.ProductID & PID_MASK == PID_MATCH and caps.FeatureReportByteLength == REPORT:
            return h
        _k32.CloseHandle(h)
    return None


def _report(op, value=None):
    buf = ctypes.create_string_buffer(REPORT)
    buf[0:4] = bytes([7, op, 0xC0, 3])
    if value is not None:
        buf[4] = value
    return buf


def _transfer(op, value=None):
    """Send one request; for a read, return the answer's brightness byte."""
    h = _open()
    if h is None:
        raise OSError("No Lenovo per-key RGB keyboard found.")
    try:
        req = _report(op, value)
        if not _hidd.HidD_SetFeature(h, req, REPORT):
            raise OSError("The keyboard did not accept the request.")
        if value is not None:
            return None
        ans = _report(op)
        if not _hidd.HidD_GetFeature(h, ans, REPORT) or ans.raw[1] != op:
            raise OSError("The keyboard did not answer.")
        return ans.raw[4]
    finally:
        _k32.CloseHandle(h)


def brightness(level=None, undo=False):
    """Read, set (0..9) or undo the keyboard brightness. Every change is confirmed by reading it back."""
    with _LOCK:
        try:
            before = _transfer(OP_GET)
        except OSError:
            return dict(supported=False, level=None, max_level=0, undo=False)
        if not 0 <= before <= MAX_LEVEL:
            return dict(supported=False, level=None, max_level=0, undo=False)
        saved = store.get("spectrum_undo")
        if not undo and (level is None or type(level) is int and level == before):
            return dict(supported=True, level=before, max_level=MAX_LEVEL,
                        undo=bool(saved and saved.get("after") == before))
        if undo:
            if not saved or saved.get("after") != before:
                raise ValueError("Keyboard brightness changed outside Lanes. Refresh first.")
            level = saved["before"]
        if type(level) is not int or not 0 <= level <= MAX_LEVEL:
            raise ValueError(f"Choose a keyboard brightness from 0 to {MAX_LEVEL}.")
        if level != before:
            _transfer(OP_SET, level)
            for _ in range(10):
                time.sleep(0.05)
                after = _transfer(OP_GET)
                if after == level:
                    break
            else:
                raise RuntimeError("The keyboard did not confirm the brightness.")
        if undo:
            store.delete("spectrum_undo")
        else:
            store.put("spectrum_undo", dict(before=before, after=level))
        return dict(supported=True, level=level, max_level=MAX_LEVEL, undo=not undo)
