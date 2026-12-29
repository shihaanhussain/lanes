"""Synthetic HID++ 2.0 tests for 1.42 mouse onboard writes, button remapping, macros and per-mode RGB."""
import struct, sys, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, sys.argv[1])
import mouse_prog as mp, store


class FakeHIDMouse:
    dev, pid = 1, 0xC094
    unit = bytes.fromhex("12345678")

    def __init__(self):
        self.ch = self
        self.mode = 2
        self.slot = 1
        self.descriptor = bytes.fromhex("0108010501051000ff0a040000000000")
        # First 48 bytes captured from a real PRO X3 SUPERSTRIKE (format 8): 1000 Hz, 800/1200/1600/2400/3200 DPI
        sec = bytearray(b"\xff" * 255)
        sec[:48] = bytes.fromhex("030300002003200302b004b004024006400602600960090280"
                                 "0c800c020000000000ff00ffffff14080c14080c3c002c01")[:48]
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

    live = [1600, 1600]

    def get_dpi(self):
        return tuple(self.live)

    def set_dpi(self, x, y=None):
        self.live = [x, y or x]
        return True

    def index(self, feat):
        return {0x8100: 10, 0x1B04: 12, 0x0003: 9 if self.unit is not None else None}.get(feat)

    def request(self, dev, idx, op, data=b""):
        if idx == 9 and op == 0:
            return bytes([2]) + self.unit + bytes(11)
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
                if off > 239:  # the real mouse refuses a read that runs past the 255-byte sector
                    return None
                return self.sectors[sec][off:off + 16]
            if op == 6:
                self._write_slot, _, _ = struct.unpack_from(">HHH", data, 0)
                self._write_buf = bytearray()
                return bytes(16)
            if op == 7:
                self._write_buf.extend(data)
                return bytes(16)
            if op == 8:
                self.sectors[self._write_slot] = bytes(self._write_buf[:255])
                self.live = [800, 800]  # the real mouse reloads its stored first stage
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
                if target:  # 0 means keep the current mapping
                    self.remaps[cid] = target
                return bytes(16)
        raise AssertionError((idx, op))


class MouseProgTest(unittest.TestCase):
    def test_two_backups(self):
        m = FakeHIDMouse()
        with patch.object(mp.hid,"_mouse",return_value=m), patch("time.time",return_value=100):
            prof = mp.panel.inspect(m)
            original = m.sectors[1]
            first = mp.write_onboard_slot(1,prof,hz=500)
            mp.write_onboard_slot(1,prof,hz=250)
            self.assertEqual(Path(first["backup"]).read_bytes(),original)

    def test_failed_readback(self):
        m = FakeHIDMouse()
        with patch.object(mp.hid,"_mouse",return_value=m), patch.object(mp,"read_slot_sector",side_effect=[m.sectors[1],RuntimeError("no answer")]):
            with self.assertRaises(RuntimeError):
                mp.write_onboard_slot(1,mp.panel.inspect(m),hz=500)
            self.assertEqual(m.live,[1600,1600])
            self.assertEqual(Path(store.get("onboard_last_backup")["path"]).read_bytes()[:2],b"\x03\x03")

    def setUp(self):
        for k in ("onboard_last_backup", "button_remap_undo", "lanes_macros", "rgb_mode_profiles"):
            store.delete(k)

    def test_onboard_write_and_restore(self):
        m = FakeHIDMouse()
        with patch.object(mp.hid, "_mouse", return_value=m), patch("polling.query", return_value=None):
            prof = mp.panel.inspect(m)
            original = m.sectors[1]
            res = mp.write_onboard_slot(1, prof, dpi_steps=[400, 800, 1600, 3200], active_dpi=2, hz=500)
            self.assertTrue(res["verified"])
            self.assertEqual(m.live, [1600, 1600])  # live DPI kept
            self.assertTrue(Path(res["backup"]).is_file())
            self.assertEqual(m.sectors[1][:4], bytes([2, 2, 2, 0]))  # 500 Hz index twice, default stage 2, shift kept
            self.assertEqual([struct.unpack_from("<HHB", m.sectors[1], 4 + 5 * i) for i in range(5)],
                             [(400, 400, 2), (800, 800, 2), (1600, 1600, 2), (3200, 3200, 2), (3200, 3200, 2)])
            self.assertEqual(m.sectors[1][29:253], original[29:253])  # nothing else changed
            self.assertTrue(mp.verify_profile_crc(m.sectors[1]))
            # Restore original backup
            restored = mp.restore_onboard_backup(prof)
            self.assertTrue(restored["restored"])
            self.assertEqual(m.sectors[1], original)

    def test_onboard_rejects_other_layouts(self):
        m = FakeHIDMouse()
        old = bytearray(m.sectors[1])
        old[:14] = bytes.fromhex("010102002003b0044006600980 0c")  # the older 2-byte-per-stage layout
        old[253:255] = mp.crc16_ccitt(old[:253]).to_bytes(2, "big")
        with self.assertRaises(ValueError):
            mp.patch_onboard_profile(bytes(old), hz=1000)
        m.descriptor = bytes.fromhex("0107010501051000ff0a040000000000")
        with patch.object(mp.hid, "_mouse", return_value=m):
            before = m.sectors[1]
            with self.assertRaises(ValueError):
                mp.write_onboard_slot(1, mp.panel.inspect(m), hz=500)
            self.assertEqual(m.sectors[1], before)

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
            # Add an actual DPI button to the advertised controls before trying it.
            with self.assertRaises(ValueError):
                mp.remap_button(0x0053, 0x00D7)
            m.buttons.append((0x00D7, 0x0041, 0x10))
            m.remaps[0x00D7] = 0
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

    def test_mapping_change_device_guard_and_readback_recovery(self):
        m = FakeHIDMouse()
        with patch.object(mp.hid,"_mouse",return_value=m):
            old = mp.list_remappable_buttons()
            expected = {"device": old["device"], "remap": 83}
            m.dev = 2
            with self.assertRaises(ValueError):
                mp.remap_button(83,86,expected=expected)
            m.dev = 1
            with self.assertRaises(ValueError):
                mp.remap_button(100,83)
            with self.assertRaises(ValueError):
                mp.remap_button(83,80)
            m.buttons[2] = (83,60,0)
            with self.assertRaises(ValueError):
                mp.remap_button(83,86)
            self.assertEqual(m.remaps[83],0)
            m.buttons[2] = (83,60,16)
            original = m.request
            def lose_reply(dev,idx,op,data=b""):
                result = original(dev,idx,op,data)
                return None if op==3 else result
            with patch.object(m,"request",side_effect=lose_reply), self.assertRaises(RuntimeError):
                mp.remap_button(83,86,expected=expected)
            def refused(dev,idx,op,data=b""):
                return None if op==3 else original(dev,idx,op,data)
            with patch.object(m,"request",side_effect=refused), self.assertRaises(RuntimeError):
                mp.remap_button(83,83)
            self.assertTrue(mp.list_remappable_buttons()["buttons"][2]["undo"])
            m.dev = 2
            self.assertFalse(mp.list_remappable_buttons()["undo"])
            with self.assertRaises(ValueError):
                mp.remap_button(83,undo=True)
            m.dev = 1
            with self.assertRaises(ValueError):
                mp.remap_button(83,86,expected=expected)
            self.assertEqual(mp.remap_button(83,undo=True)["remap"],83)

    def test_repaired_receiver_same_model_and_missing_identity(self):
        m = FakeHIDMouse()
        with patch.object(mp.hid, "_mouse", return_value=m):
            original = mp.list_remappable_buttons()["device"]
            mp.remap_button(83, 86, expected=dict(device=original, remap=83))
            # The new mouse reports the same assignment and receiver slot.
            m.unit = bytes.fromhex("12345679")
            replacement = mp.list_remappable_buttons()
            self.assertNotEqual(original, replacement["device"])
            self.assertFalse(replacement["undo"])
            with self.assertRaises(ValueError):
                mp.remap_button(83, 83, expected=dict(device=original, remap=86))
            with self.assertRaises(ValueError):
                mp.remap_button(83, undo=True)
            for unit in (None, bytes(4), bytes([255])*4, b""):
                m.unit = unit
                for undo in (True, False):
                    with self.assertRaises((ValueError, RuntimeError)):
                        mp.remap_button(83, 83, undo=undo)
            self.assertEqual(m.remaps[83], 86)
            m.unit = FakeHIDMouse.unit
            self.assertTrue(mp.list_remappable_buttons()["undo"])
            # Re-pair after the first read but before the write.
            request = m.request
            def change(dev, idx, op, data=b""):
                result = request(dev,idx,op,data)
                if idx == 9:
                    m.unit = bytes.fromhex("12345679")
                return result
            with patch.object(m, "request", side_effect=change), self.assertRaisesRegex(ValueError, "before the write"):
                mp.remap_button(83, undo=True)
            self.assertEqual(m.remaps[83], 86)

    def test_inert_import_and_stop(self):
        import json
        steps = [dict(kind="action",action="show"),dict(kind="delay",ms=50),dict(kind="action",action="media")]
        data = dict(format="lanes-macro-v1",name="Test",steps=steps)
        before = mp.macros()
        self.assertEqual(mp.preview_macro(json.dumps(data))["steps"],steps)
        for bad in ["", " "*16385, '{"name":"a","name":"b"}', "[]" , "["*1200+"]"*1200]:
            with self.assertRaises(ValueError):
                mp.preview_macro(bad)
        for change in [{"steps":steps*6},{"steps":[dict(kind="action",action="copied")]},
                       {"steps":[dict(kind="action",action="mode:Gaming")]},{"steps":[dict(kind="action",action="show",path="x")]},
                       {"steps":[dict(kind="delay",ms=True)]},{"name":"a\nb"},{"cmd":"run"}]:
            with self.assertRaises(ValueError):
                mp.preview_macro(json.dumps(data|change))
        self.assertEqual(mp.macros(),before)
        mp.macros("Test",steps)
        actions = []
        def stop(_):
            with self.assertRaises(RuntimeError):
                mp.run_macro("Test",actions.append,protected_active=False)
            self.assertTrue(mp.cancel_macro())
        with self.assertRaisesRegex(RuntimeError,"stopped"):
            mp.run_macro("Test",actions.append,protected_active=False,sleep_fn=stop)
        self.assertEqual(actions,["show"])
        self.assertFalse(mp.cancel_macro())

    def test_per_mode_rgb(self):
        mp.rgb_profiles("Code", "dev1", "#33aaff")
        calls = []
        with patch.object(mp.device_sessions, "request", side_effect=lambda fn, *a: calls.append(a)):
            mp.apply_mode_rgb(None, "Code")
            mp.apply_mode_rgb("Code", None)
        self.assertEqual(calls, [("dev1", "#33AAFF"), ("dev1", None)])


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
