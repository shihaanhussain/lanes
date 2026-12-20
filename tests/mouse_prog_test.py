"""Synthetic HID++ 2.0 tests for 1.42 mouse onboard writes, button remapping, macros and per-mode RGB."""
import struct, sys, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, sys.argv[1])
import mouse_prog as mp, store


class FakeHIDMouse:
    dev, pid = 1, 0xC094

    def __init__(self):
        self.ch = self
        self.mode = 2
        self.slot = 1
        self.descriptor = bytes.fromhex("0108010501051000ff0a040000000000")
        # Build a valid 255-byte sector with CRC
        sec = bytearray(255)
        sec[0] = 1  # 1000 Hz
        sec[1] = 1  # active DPI step 1
        for i, dpi in enumerate((800, 1600, 3200, 6400, 8000)):
            struct.pack_into("<H", sec, 4 + 2 * i, dpi)
        sec[253:255] = mp.crc16_ccitt(sec[:253]).to_bytes(2, "big")
        self.sectors = {1: bytes(sec)}
        self._write_buf = bytearray()
        self._write_slot = None
        # 0x1B04 buttons: Left(0x0050), Right(0x0051), Back(0x0053), Forward(0x0056)
        self.buttons = [
            (0x0050, 0x0038, 0x00),
            (0x0051, 0x0039, 0x00),
            (0x0053, 0x003C, 0x10),
            (0x0056, 0x003D, 0x10),
        ]
        self.remaps = {0x0050: 0, 0x0051: 0, 0x0053: 0, 0x0056: 0}

    def name(self):
        return "Synthetic PRO X3"

    def index(self, feat):
        return {0x8100: 10, 0x1B04: 12}.get(feat)

    def request(self, dev, idx, op, data=b""):
        if idx == 10:  # 0x8100 onboard
            if op == 0:
                return self.descriptor
            if op == 2:
                return bytes([self.mode]) + bytes(15)
            if op == 4:
                return self.slot.to_bytes(2, "big") + bytes(14)
            if op == 5:
                sec, off = struct.unpack_from(">HH", data, 0)
                if sec == 0:
                    raw = bytes.fromhex("000101ff000200ff000300ff000400ff000500ff") + bytes(16)
                    return raw[off:off + 16]
                raw = self.sectors[sec] + b"\x00"
                return raw[off:off + 16]
            if op == 6:
                self._write_slot, _, _ = struct.unpack_from(">HHH", data, 0)
                self._write_buf = bytearray()
                return bytes(16)
            if op == 7:
                self._write_buf.extend(data)
                return bytes(16)
            if op == 8:
                self.sectors[self._write_slot] = bytes(self._write_buf[:255])
                return bytes(16)
        if idx == 12:  # 0x1B04 remap
            if op == 0:
                return bytes([len(self.buttons)]) + bytes(15)
            if op == 1:
                cid, tid, flags = self.buttons[data[0]]
                return struct.pack(">HHB", cid, tid, flags) + bytes(11)
            if op == 2:
                cid = int.from_bytes(data[:2], "big")
                return struct.pack(">HBH", cid, 0, self.remaps[cid]) + bytes(11)
            if op == 3:
                cid, _, target = struct.unpack_from(">HBH", data, 0)
                self.remaps[cid] = target
                return bytes(16)
        raise AssertionError((idx, op))


class MouseProgTest(unittest.TestCase):
    def setUp(self):
        for k in ("onboard_last_backup", "button_remap_undo", "lanes_macros", "rgb_mode_profiles"):
            store.delete(k)

    def test_onboard_write_and_restore(self):
        m = FakeHIDMouse()
        with patch.object(mp.hid, "_mouse", return_value=m):
            prof = mp.panel.inspect(m)
            res = mp.write_onboard_slot(1, prof, dpi_steps=[400, 800, 1600, 3200], active_dpi=2, hz=500)
            self.assertTrue(res["verified"])
            self.assertTrue(Path(res["backup"]).is_file())
            self.assertEqual(m.sectors[1][0], 2)  # 500 Hz -> 2 ms
            self.assertEqual(m.sectors[1][1], 2)  # active step 2
            self.assertEqual(struct.unpack_from("<H", m.sectors[1], 4)[0], 400)
            self.assertTrue(mp.verify_profile_crc(m.sectors[1]))
            # Restore original backup
            restored = mp.restore_onboard_backup(prof)
            self.assertTrue(restored["restored"])
            self.assertEqual(m.sectors[1][0], 1)  # back to 1000 Hz
            self.assertEqual(struct.unpack_from("<H", m.sectors[1], 4)[0], 800)

    def test_onboard_rejects_corrupt_crc(self):
        bad = bytes(255)
        with self.assertRaises(ValueError):
            mp.patch_onboard_profile(bad, hz=1000)

    def test_button_remapping_and_primary_protection(self):
        m = FakeHIDMouse()
        with patch.object(mp.hid, "_mouse", return_value=m):
            listing = mp.list_remappable_buttons()
            self.assertTrue(listing["supported"])
            self.assertEqual(len(listing["buttons"]), 4)
            # Primary clicks cannot be remapped
            for cid in (0x0050, 0x0051):
                with self.assertRaises(ValueError):
                    mp.remap_button(cid, 0x0053)
            # Remap Back (0x0053) -> DPI Switch (0x00D7)
            out = mp.remap_button(0x0053, 0x00D7)
            self.assertEqual(out["remap"], 0x00D7)
            self.assertTrue(out["undo"])
            # Undo restores Back -> Back
            back = mp.remap_button(0x0053, undo=True)
            self.assertEqual(back["remap"], 0x0053)
            self.assertFalse(back["undo"])

    def test_macros_and_anticheat_guard(self):
        steps = [{"kind": "action", "action": "show"}, {"kind": "delay", "ms": 50}, {"kind": "action", "action": "media"}]
        saved = mp.macros("Quick Media", steps)
        self.assertIn("Quick Media", saved)
        ran = []
        mp.run_macro("Quick Media", ran.append, protected_active=False, sleep_fn=lambda _: None)
        self.assertEqual(ran, ["show", "media"])
        # Refuses execution during protected / Gaming session
        with self.assertRaisesRegex(RuntimeError, "anti-cheat"):
            mp.run_macro("Quick Media", ran.append, protected_active=True, sleep_fn=lambda _: None)
        # Rejects invalid steps
        with self.assertRaises(ValueError):
            mp.macros("Bad", [{"kind": "delay", "ms": 99999}])

    def test_per_mode_rgb(self):
        mp.rgb_profiles("Code", "dev1", "#33aaff")
        calls = []
        with patch.object(mp.device_sessions, "request", side_effect=lambda fn, *a: calls.append(a)):
            mp.apply_mode_rgb(None, "Code")
            mp.apply_mode_rgb("Code", None)
        self.assertEqual(calls, [("dev1", "#33AAFF"), ("dev1", None)])


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
