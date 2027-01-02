"""Mouse DPI over HID++ on a stand-in mouse: feature lookup, reading and setting DPI on 0x2202 and 0x2201 mice,
limits, and a mouse that doesn't answer. Nothing real is opened.
Usage: py mousedpi_test.py <lanes dir>"""
import struct, sys
from pathlib import Path

sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import mousedpi as M

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))


class FakeChannel:
    """Answers HID++ 2.0 requests like a mouse with the given features. dpi is (x, y)."""

    def __init__(self, features, dpi=(1600, 1600)):
        self.features, self.dpi, self.sent, self.closed = features, list(dpi), [], False

    def close(self):
        self.closed = True

    def request(self, dev, feat_index, fn, params=b"", timeout=1.0):
        self.sent.append((dev, feat_index, fn, bytes(params)))
        if dev != 1:
            return None
        if feat_index == 0 and fn == 1:
            return bytes(16)  # ping
        if feat_index == 0 and fn == 0:
            fid = struct.unpack(">H", params[:2])[0]
            return bytes([self.features.get(fid, 0)]) + bytes(15)
        fid = {v: k for k, v in self.features.items()}.get(feat_index)
        if fid == M.F_XDPI and fn == 5:
            return struct.pack(">BHHHHB", 0, self.dpi[0], 800, self.dpi[1], 800, 7).ljust(16, b"\0")
        if fid == M.F_XDPI and fn == 6:
            _, x, y, lod = struct.unpack(">BHHB", params[:6])
            self.dpi = [x, y]
            self.lod = lod
            return bytes(16)
        if fid == M.F_DPI and fn == 2:
            return struct.pack(">BHH", 0, self.dpi[0], 800).ljust(16, b"\0")
        if fid == M.F_DPI and fn == 3:
            self.dpi = [struct.unpack(">H", params[1:3])[0]] * 2
            return bytes(16)
        return None


# 0x2202, like the PRO X3 SUPERSTRIKE
ch = FakeChannel({M.F_XDPI: 29})
m = M.Mouse(ch, 0xC54F, 1)
check("extended DPI feature found by the root feature", m.index(M.F_XDPI) == 29)
check("DPI read (x, y)", m.get_dpi() == (1600, 1600), m.get_dpi())
check("DPI set", m.set_dpi(800) and ch.dpi == [800, 800], ch.dpi)
check("the lift-off distance is kept when setting DPI", ch.lod == 7, getattr(ch, "lod", None))
check("separate X and Y", m.set_dpi(1200, 900) and ch.dpi == [1200, 900], ch.dpi)

# 0x2201, older mice
ch = FakeChannel({M.F_DPI: 12})
m = M.Mouse(ch, 0xC539, 1)
check("plain DPI feature used when there is no extended one", m.get_dpi() == (1600, 1600), m.get_dpi())
check("plain DPI set", m.set_dpi(3200) and ch.dpi == [3200, 3200], ch.dpi)

# limits
try:
    m.set_dpi(10)
    check("DPI below the limit refused", False)
except ValueError:
    check("DPI below the limit refused", True)

# no DPI feature
ch = FakeChannel({})
m = M.Mouse(ch, 0xC54F, 1)
check("a device without DPI says so", m.get_dpi() is None and m.set_dpi(800) is False)

# discovery and the module-level calls Lanes uses
ch = FakeChannel({M.F_XDPI: 29, M.F_NAME: 0})
M._long_channels = lambda: iter([(ch, 0xC54F)])
M._FOUND[:] = [0.0, None]
ms = M.mice()
check("the mouse is found behind the receiver, empty slots skipped", len(ms) == 1 and ms[0].dev == 1)
M._FOUND[:] = [0.0, None]
s = M.status()
check("status reports the mouse and its DPI", s["found"] and s["dpi"] == 1600, s)
check("set_dpi: None when it worked", M.set_dpi(2400) is None and ch.dpi == [2400, 2400], ch.dpi)
check("set_dpi: a word that isn't a number is refused", "whole number" in M.set_dpi("fast"))
check("set_dpi: out of range is refused", "50 to 64000" in M.set_dpi(100000))

M._long_channels = lambda: iter([])
M._FOUND[:] = [0.0, None]
check("no mouse: status says not found", M.status() == {"found": False, "name": None, "dpi": None})
check("no mouse: set_dpi explains", "didn't answer" in M.set_dpi(800))

from unittest.mock import Mock, patch
for reply, observed, ok in [(True, (800, 900), False), (False, (800, 800), True), (False, None, False)]:
    mouse, replacement = Mock(), Mock()
    mouse.set_dpi.return_value = reply
    mouse.get_dpi.return_value = observed
    with patch.object(M, "_mouse", side_effect=[mouse, replacement]):
        check(f"both axes verified after acknowledgement {reply}, readback {observed}",
              (M.set_dpi(800) is None) == ok and not replacement.set_dpi.called)
for invalid in (800.5, True):
    check("fractional and boolean DPI rejected", "whole number" in M.set_dpi(invalid))
with patch.object(M, "_hid"), patch.object(M, "_setup") as setup:
    setup.SetupDiEnumDeviceInterfaces.side_effect = [True, False]
    setup.SetupDiGetDeviceInterfaceDetailW.return_value = False
    try:
        check("device disconnected before size query", M._hid_paths() == [])
    except struct.error:
        check("device disconnected before size query", False)

ch = FakeChannel({M.F_XDPI: 29})
m = M.Mouse(ch, 1, 1)
m.index(M.F_XDPI)
with patch.object(ch, "request", side_effect=[None, bytes(16)]) as send:
    check("unreadable lift-off distance prevents writes", not m.set_dpi(800) and send.call_count == 1)

first, shared = Mock(), Mock()
with patch.object(M,"mice",return_value=[M.Mouse(first,1,1),M.Mouse(shared,2,1),M.Mouse(shared,2,2)]):
    M._mouse(fresh=True)
    check("shared receiver closed once", shared.close.call_count == 1)

print(f"{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
