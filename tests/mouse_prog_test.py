"""Synthetic HID++ 2.0 tests for 1.42 mouse onboard writes, button remapping, macros and per-mode RGB."""
import struct, sys, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, sys.argv[1])
import mouse_prog as mp, store
import mode_devices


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
    def test_change_while_saving_journal_never_starts_flash(self):
        for restoring in (False, True):
            for change in ("unit", "slot", "runtime", "backup"):
                with self.subTest(restoring=restoring, change=change):
                    store.delete("desktop_mouse_restore")
                    m = FakeHIDMouse()
                    with patch.object(mp.hid, "_mouse", return_value=m):
                        profile = mp.panel.inspect(m)
                        mp.write_onboard_slot(1, profile, hz=500)
                        previous = store.get("onboard_last_backup")
                        original = m.sectors[1]
                        edited = mp.patch_onboard_profile(original, hz=125)
                        m._write_slot = None
                        save = store.put

                        def inject(key, value):
                            save(key, value)
                            if key != ("desktop_mouse_restore" if restoring else "onboard_last_backup") or value == previous:
                                return
                            if change == "unit":
                                m.unit = bytes.fromhex("abcdef01")
                            elif change == "slot":
                                m.sectors[1] = edited
                            elif change == "runtime":
                                m.live = [1800, 1900]
                            else:
                                Path((previous if restoring else value)["path"]).write_bytes(edited)

                        with patch.object(store, "put", side_effect=inject), patch.object(m, "set_dpi", wraps=m.set_dpi) as dpi:
                            with self.assertRaisesRegex(ValueError, "No flash started"):
                                if restoring:
                                    mp.restore_onboard_backup(profile)
                                else:
                                    mp.write_onboard_slot(1, profile, hz=250)
                            dpi.assert_not_called()
                        self.assertIsNone(m._write_slot)
                        self.assertEqual(m.sectors[1], edited if change == "slot" else original)
                        self.assertEqual(store.get("onboard_last_backup"), previous)
                        self.assertIsNone(store.get("desktop_mouse_restore"))

    def test_runtime_change_during_final_sector_read_cancels_write_or_restore(self):
        for restoring in (False, True):
            with self.subTest(restoring=restoring):
                m = FakeHIDMouse()
                profile = mp.panel.inspect(m)
                with patch.object(mp.hid, "_mouse", return_value=m):
                    mp.write_onboard_slot(1, profile, hz=500)
                    previous = store.get("onboard_last_backup")
                    original = m.sectors[1]
                    m._write_slot = None
                    read = mp.panel.read_sector

                    def change_at_tail(*args):
                        data = read(*args)
                        if store.get("desktop_mouse_restore"):
                            m.live = [1800, 1900]
                        return data

                    with patch.object(mp.panel, "read_sector", side_effect=change_at_tail), \
                            patch.object(m, "set_dpi", wraps=m.set_dpi) as dpi:
                        with self.assertRaisesRegex(ValueError, "No flash started.*DPI"):
                            if restoring:
                                mp.restore_onboard_backup(profile)
                            else:
                                mp.write_onboard_slot(1, profile, hz=250)
                        dpi.assert_not_called()
                    self.assertEqual(m.live, [1800, 1900])
                    self.assertIsNone(m._write_slot)
                    self.assertEqual(m.sectors[1], original)
                    self.assertEqual(store.get("onboard_last_backup"), previous)
                    self.assertIsNone(store.get("desktop_mouse_restore"))

    def test_repairing_receiver_during_last_desktop_read_cancels_flash(self):
        m = FakeHIDMouse()
        profile = mp.panel.inspect(m)
        live, check = mp.panel.runtime_values, mp._check_slot
        verified = False

        def note_sector(*args):
            nonlocal verified
            check(*args)
            verified = bool(store.get("desktop_mouse_restore"))

        def re_pair(mouse):
            result = live(mouse)
            if verified:
                mouse.unit = bytes.fromhex("abcdef01")
            return result

        with patch.object(mp.hid, "_mouse", return_value=m), \
                patch.object(mp, "_check_slot", side_effect=note_sector), \
                patch.object(mp.panel, "runtime_values", side_effect=re_pair), \
                self.assertRaisesRegex(ValueError, "No flash started.*Mouse"):
            mp.write_onboard_slot(1, profile, hz=500)
        self.assertIsNone(m._write_slot)
        self.assertIsNone(store.get("desktop_mouse_restore"))

    def test_onboard_readback_requires_same_unit_and_consistent_overlap(self):
        for change in ("unit", "overlap"):
            with self.subTest(change=change):
                m = FakeHIDMouse()
                m.mode = 1
                send = m.request
                original = m.sectors[1]

                def after_flash(dev, idx, op, data=b""):
                    reply = send(dev, idx, op, data)
                    if idx == 10 and m._write_slot is not None:
                        if op == 8 and change == "unit":
                            m.unit = bytes.fromhex("abcdef01")
                        if op == 5 and data == struct.pack(">HH", 1, 239) and change == "overlap":
                            return bytes([reply[0] ^ 1]) + reply[1:]
                    return reply

                with patch.object(mp.hid, "_mouse", return_value=m), patch.object(m, "request", side_effect=after_flash):
                    with self.assertRaisesRegex(RuntimeError, "unverified") as error:
                        mp.write_onboard_slot(1, mp.panel.inspect(m), hz=500)
                backup = store.get("onboard_last_backup")
                self.assertIn(backup["path"], str(error.exception))
                self.assertEqual(Path(backup["path"]).read_bytes(), original)

    def test_backup_flush_failure_keeps_original_undo_and_does_not_flash(self):
        m = FakeHIDMouse()
        with patch.object(mp.hid, "_mouse", return_value=m):
            profile = mp.panel.inspect(m)
            mp.write_onboard_slot(1, profile, hz=500)
            previous = store.get("onboard_last_backup")
            m._write_slot = None
            with patch.object(mp.os, "fsync", side_effect=OSError("flush failed")):
                with self.assertRaisesRegex(OSError, "flush failed"):
                    mp.write_onboard_slot(1, profile, hz=250)
            self.assertIsNone(m._write_slot)
            self.assertIsNone(store.get("desktop_mouse_restore"))
            self.assertEqual(store.get("onboard_last_backup"), previous)
            self.assertTrue(mp.restore_onboard_backup(profile)["restored"])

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
            with self.assertRaisesRegex(RuntimeError, "unverified") as error:
                mp.write_onboard_slot(1,mp.panel.inspect(m),hz=500)
            self.assertEqual(m.live,[1600,1600])
            self.assertEqual(Path(store.get("onboard_last_backup")["path"]).read_bytes()[:2],b"\x03\x03")
            self.assertIn(store.get("onboard_last_backup")["path"], str(error.exception))

    def test_final_guard_and_rejected_flash_keep_working_undo(self):
        m = FakeHIDMouse()
        send = m.request
        def reject_start(dev, idx, op, data=b""):
            return None if idx == 10 and op == 6 else send(dev, idx, op, data)
        with patch.object(mp.hid, "_mouse", return_value=m):
            profile = mp.panel.inspect(m)
            original = m.sectors[1]
            with patch.object(m, "request", side_effect=reject_start), self.assertRaises(RuntimeError):
                mp.write_onboard_slot(1, profile, hz=500)
            self.assertIsNone(store.get("onboard_last_backup"))
            mp.write_onboard_slot(1, profile, hz=500)
            previous = store.get("onboard_last_backup")
            active = m.sectors[1]
            with patch.object(mp.mouse_guard, "check", side_effect=[None, mp.mouse_guard.Blocked("blocked")]), \
                    self.assertRaises(mp.mouse_guard.Blocked):
                mp.write_onboard_slot(1, profile, hz=250)
            self.assertEqual(store.get("onboard_last_backup"), previous)
            with patch.object(m, "request", side_effect=reject_start), self.assertRaises(RuntimeError):
                mp.write_onboard_slot(1, profile, hz=250)
            self.assertEqual(m.sectors[1], active)
            self.assertEqual(store.get("onboard_last_backup"), previous)
            mp.restore_onboard_backup(profile)
            self.assertEqual(m.sectors[1], original)

    def test_torn_write_is_unverified_and_restore_refuses_reflash(self):
        m = FakeHIDMouse()
        send = m.request
        def tear(dev, idx, op, data=b""):
            reply = send(dev, idx, op, data)
            if idx == 10 and op == 8:
                m.sectors[1] = bytes(255)
            return reply
        with patch.object(mp.hid, "_mouse", return_value=m):
            profile = mp.panel.inspect(m)
            original = m.sectors[1]
            with patch.object(m, "request", side_effect=tear), self.assertRaisesRegex(RuntimeError, "unverified") as error:
                mp.write_onboard_slot(1, profile, hz=500)
            path = store.get("onboard_last_backup")["path"]
            self.assertIn(path, str(error.exception))
            self.assertEqual(Path(path).read_bytes(), original)
            with patch.object(mp, "_write_slot_sector") as write, self.assertRaisesRegex(ValueError, "checksum") as error:
                mp.restore_onboard_backup(profile)
            self.assertIn(path, str(error.exception))
            write.assert_not_called()

    def test_rejected_flash_preserves_manual_recovery_if_live_values_are_uncertain(self):
        self.check_rejected_flash(lambda profile: mp.write_onboard_slot(1, profile, hz=250))

    def test_rejected_restore_preserves_manual_recovery_if_live_values_are_uncertain(self):
        self.check_rejected_flash(mp.restore_onboard_backup)

    def check_rejected_flash(self, program):
        m = FakeHIDMouse()
        send = m.request
        hz = 1000
        def reject_start(dev, idx, op, data=b""):
            nonlocal hz
            if idx == 10 and op == 6:
                m.live, hz = after
                return None
            return send(dev, idx, op, data)
        with patch.object(mp.hid, "_mouse", return_value=m), \
                patch("polling.query", side_effect=lambda _: dict(current=hz)):
            profile = mp.panel.inspect(m)
            original = m.sectors[1]
            mp.write_onboard_slot(1, profile, hz=500)
            previous = store.get("onboard_last_backup")
            active = m.sectors[1]
            for after in (([800, 800], 1000), ([1600, 1600], 500), ([], 1000)):
                with self.subTest(after=after), patch.object(m, "request", side_effect=reject_start), \
                        patch.object(m, "set_dpi") as write:
                    with self.assertRaisesRegex(RuntimeError, "unconfirmed"):
                        program(profile)
                    self.assertEqual(m.sectors[1], active)
                    self.assertEqual(store.get("onboard_last_backup"), previous)
                    record = store.get("desktop_mouse_restore")
                    self.assertEqual(record["before"], dict(dpi=[1600, 1600], hz=1000))
                    self.assertTrue(record["unconfirmed"])
                    self.assertNotIn("inherited", record)
                    self.assertFalse(mode_devices.waiting.is_set())
                    self.assertEqual((m.live, hz), after)
                    m.live, hz = [1600, 1600], 1000
                    self.assertFalse(mode_devices.retry()["pending"])
                    write.assert_not_called()
            self.assertTrue(mp.restore_onboard_backup(profile)["restored"])
            self.assertEqual(m.sectors[1], original)

    def test_interrupted_before_flash_reselects_previous_backup_without_writing(self):
        m = FakeHIDMouse()
        with patch.object(mp.hid, "_mouse", return_value=m):
            profile = mp.panel.inspect(m)
            original = m.sectors[1]
            mp.write_onboard_slot(1, profile, hz=500)
            previous = store.get("onboard_last_backup")
            with patch.object(mp, "_write_slot_sector", side_effect=SystemExit) as write:
                with self.assertRaises(SystemExit):
                    mp.write_onboard_slot(1, profile, hz=250)
                self.assertTrue(store.get("desktop_mouse_restore")["unconfirmed"])
                mode_devices.retry()  # Read-only verification of unchanged desktop settings.
                with self.assertRaisesRegex(ValueError, "unchanged"):
                    mp.restore_onboard_backup(profile)
                self.assertEqual(write.call_count, 1)
            self.assertEqual(store.get("onboard_last_backup"), previous)
            mp.restore_onboard_backup(profile)
            self.assertEqual(m.sectors[1], original)

    def test_lost_final_reply_keeps_new_backup_and_restore_can_retry(self):
        m = FakeHIDMouse()
        send = m.request
        def lose_reply(dev, idx, op, data=b""):
            result = send(dev, idx, op, data)
            return None if idx == 10 and op == 8 else result
        with patch.object(mp.hid, "_mouse", return_value=m):
            profile = mp.panel.inspect(m)
            mp.write_onboard_slot(1, profile, hz=500)
            active = m.sectors[1]
            with patch.object(m, "request", side_effect=lose_reply):
                with self.assertRaisesRegex(RuntimeError, "unverified"):
                    mp.write_onboard_slot(1, profile, hz=250)
                path = store.get("onboard_last_backup")["path"]
                self.assertEqual(Path(path).read_bytes(), active)
                self.assertNotEqual(m.sectors[1], active)
                with self.assertRaisesRegex(RuntimeError, "unverified") as error:
                    mp.restore_onboard_backup(profile)
                self.assertIn(path, str(error.exception))
                self.assertEqual(m.sectors[1], active)
            with patch.object(mp, "_write_slot_sector") as write:
                self.assertTrue(mp.restore_onboard_backup(profile)["restored"])
                self.assertEqual(store.get("onboard_last_backup")["path"], path)
                write.assert_not_called()

    def setUp(self):
        self.enterContext(patch.object(mp.lanes, "_snapshot", return_value={1: ("Explorer.exe",)}))
        self.enterContext(patch.object(mp.lanes, "ON_MODE", [None]))
        self.enterContext(patch.object(mode_devices, "waiting", mp.threading.Event()))
        for k in ("onboard_last_backup", "desktop_mouse_restore", "button_remap_undo", "lanes_macros", "rgb_mode_profiles"):
            store.delete(k)

    def test_disconnect_after_flash_requires_manual_verification(self):
        m = FakeHIDMouse()
        m.live = [1600, 1800]
        send = m.request
        profile = mp.panel.inspect(m)
        def disconnect(dev, idx, op, data=b""):
            if idx == 10 and op == 6:
                record = store.get("desktop_mouse_restore")
                self.assertTrue(record["unconfirmed"])
                self.assertEqual(record["unit"], profile["unit"])
                self.assertEqual(record["before"], dict(dpi=[1600, 1800], hz=1000))
            if m._write_slot and idx == 9:
                return None  # DeviceInformation is unavailable after the flash.
            return send(dev, idx, op, data)
        with patch.object(mp.hid, "_mouse", return_value=m), patch("polling.query", return_value=dict(current=1000)), \
                patch.object(m, "set_dpi") as write:
            with patch.object(m, "request", side_effect=disconnect), self.assertRaisesRegex(RuntimeError, "unconfirmed"):
                mp.write_onboard_slot(1, profile, hz=500)
            self.assertTrue(mode_devices.rules()["manual"])
            self.assertIn("X 1600 DPI, Y 1800 DPI and 1000 Hz", mode_devices.rules()["note"])
            mode_devices.arm_pending()
            self.assertFalse(mode_devices.waiting.is_set())
            m.live = [1700, 1900]
            with self.assertRaisesRegex(ValueError, "manually"):
                mode_devices.retry()
            self.assertTrue(store.get("desktop_mouse_restore")["unconfirmed"])
            m.live = [1600, 1800]
            m.unit = bytes.fromhex("abcdef01")
            with self.assertRaises(ValueError):
                mode_devices.retry()
            m.unit = FakeHIDMouse.unit
            self.assertFalse(mode_devices.retry()["pending"])
            write.assert_not_called()

    def test_live_read_failure_after_restore_is_not_automatic(self):
        m = FakeHIDMouse()
        profile = mp.panel.inspect(m)
        with patch.object(mp.hid, "_mouse", return_value=m):
            mp.write_onboard_slot(1, profile, hz=500)
            m._write_slot = None
            read_dpi = m.get_dpi
            with patch.object(m, "get_dpi", side_effect=lambda: read_dpi() if m._write_slot is None else None), \
                    self.assertRaisesRegex(RuntimeError, "manually"):
                mp.restore_onboard_backup(profile)
            record = store.get("desktop_mouse_restore")
            self.assertEqual(record["before"]["dpi"], [1600, 1600])
            self.assertTrue(record["unconfirmed"])
            self.assertNotIn("inherited", record)
            self.assertFalse(mode_devices.waiting.is_set())

    def test_confirmed_inherited_values_survive_disconnect_during_dpi_restore(self):
        m = FakeHIDMouse()
        profile = mp.panel.inspect(m)
        with patch.object(mp.hid, "_mouse", return_value=m):
            with patch.object(m, "set_dpi", side_effect=OSError("offline")), self.assertRaises(OSError):
                mp.write_onboard_slot(1, profile, hz=500)
            record = store.get("desktop_mouse_restore")
            self.assertEqual(record["inherited"]["dpi"], [800, 800])
            self.assertEqual(record["unit"], profile["unit"])
            self.assertTrue(mode_devices.waiting.is_set())
            m.unit = bytes.fromhex("abcdef01")
            mode_devices.retry_pending()
            self.assertEqual(m.live, [800, 800])
            m.unit = FakeHIDMouse.unit
            m.live = [800, 1700]  # Manual override of Y after disconnect.
            mode_devices.retry_pending()
            self.assertEqual(m.live, [1600, 1700])
            self.assertIsNone(store.get("desktop_mouse_restore"))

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

    def test_backup_rejects_repaired_mouse_and_changed_slot(self):
        m = FakeHIDMouse()
        with patch.object(mp.hid, "_mouse", return_value=m):
            profile = mp.panel.inspect(m)
            self.assertNotIn(m.unit.hex(), str(profile))
            with self.assertRaises(ValueError):
                mp.write_onboard_slot(True, profile, hz=500)
            mp.write_onboard_slot(1, profile, hz=500)
            previous = store.get("onboard_last_backup")
            with patch.object(mp, "_write_slot_sector") as write:
                with self.assertRaises(ValueError):
                    mp.write_onboard_slot(1, profile, hz=500)
                self.assertEqual(store.get("onboard_last_backup"), previous)
                m.unit = bytes.fromhex("12345679")
                with self.assertRaises(ValueError):
                    mp.write_onboard_slot(1, profile, hz=250)
                with self.assertRaises(ValueError):
                    mp.restore_onboard_backup(mp.panel.inspect(m))
                m.unit = FakeHIDMouse.unit
                m.sectors[1] = mp.patch_onboard_profile(m.sectors[1], hz=250)
                with self.assertRaisesRegex(ValueError, "slot changed") as error:
                    mp.restore_onboard_backup(profile)
                self.assertIn(previous["path"], str(error.exception))
                write.assert_not_called()

    def test_flash_rechecks_slot_and_backup_contents(self):
        m = FakeHIDMouse()
        with patch.object(mp.hid, "_mouse", return_value=m):
            profile = mp.panel.inspect(m)
            other = mp.patch_onboard_profile(m.sectors[1], hz=250)
            with patch.object(mp.panel, "read_sector", return_value=other), self.assertRaises(ValueError):
                mp.write_onboard_slot(1, profile, hz=500)
            self.assertIsNone(m._write_slot)
            self.assertIsNone(store.get("onboard_last_backup"))
            backup = mp.write_onboard_slot(1, profile, hz=500)
            with patch.object(mp.panel, "read_sector", side_effect=ValueError("checksum")), \
                    self.assertRaises(ValueError) as error:
                mp.restore_onboard_backup(profile)
            self.assertIn(backup["backup"], str(error.exception))
            Path(backup["backup"]).write_bytes(other)  # valid CRC but the wrong backup
            with patch.object(mp, "_write_slot_sector") as write, self.assertRaises(ValueError):
                mp.restore_onboard_backup(profile)
            write.assert_not_called()

    def test_restore_requires_backup_hashes_and_available_unit(self):
        m = FakeHIDMouse()
        with patch.object(mp.hid, "_mouse", return_value=m):
            profile = mp.panel.inspect(m)
            mp.write_onboard_slot(1, profile, hz=500)
            backup = store.get("onboard_last_backup")
            with patch.object(mp, "_write_slot_sector") as write:
                for missing in ("unit", "before", "after"):
                    record = dict(backup)
                    del record[missing]
                    store.put("onboard_last_backup", record)
                    with self.assertRaisesRegex(ValueError, "Cannot verify") as error:
                        mp.restore_onboard_backup(profile)
                    self.assertIn(backup["path"], str(error.exception))
                    self.assertEqual(store.get("onboard_last_backup"), record)
                write.assert_not_called()

    def test_verified_slot_backup_without_unit_feature(self):
        m = FakeHIDMouse()
        m.unit = None
        m.mode = 1
        with patch.object(mp.hid, "_mouse", return_value=m):
            profile = mp.panel.inspect(m)
            original = m.sectors[1]
            mp.write_onboard_slot(1, profile, hz=500)
            self.assertNotIn("unit", store.get("onboard_last_backup"))
            self.assertTrue(mp.restore_onboard_backup(profile)["restored"])
            self.assertEqual(m.sectors[1], original)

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
