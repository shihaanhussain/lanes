"""Synthetic write boundaries only. No real mouse, lighting, registry or process queries."""
import asyncio
import sys
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

sys.path.insert(0, sys.argv[1])
import device_sessions as devices
import input_panel as panel
import lanes, mode_devices, mouse_guard, mouse_prog, mousedpi, polling, quick, store
from hardware_test import FakeMouse
from mouse_prog_test import FakeHIDMouse


class GuardTest(unittest.TestCase):
    def setUp(self):
        for key in ("desktop_mouse_restore", "slot_restore", "onboard_previous", "rate_undo",
                    "onboard_last_backup", "button_remap_undo", "rgb_mode_profiles"):
            store.delete(key)
        self.events = self.enterContext(patch.object(mode_devices, "waiting", threading.Event(), create=True))
        self.snapshot = self.enterContext(patch.object(lanes, "_snapshot", return_value={1: ("FACEIT.exe",)}))
        self.enterContext(patch.object(lanes, "ON_MODE", [None]))
        self.enterContext(patch.object(devices, "_lights", {}))
        self.enterContext(patch.object(devices, "_pending_lights", set()))

    def permit(self):
        self.snapshot.return_value = {1: ("Explorer.exe",)}

    def test_block_before_switch_preserves_manual_dpi(self):
        m = Mock()
        m.get_dpi.return_value = [1600,1600]
        desktop = dict(device=[1, 2, "Test"], mode=2, enabled=[1])
        before = dict(dpi=[1600,1600], hz=1000)
        manual = dict(dpi=[1800,1800], hz=1000)
        with patch.object(panel, "runtime_values", side_effect=[before,manual,manual]), patch.object(panel,"packet") as packet:
            with patch.object(mouse_guard, "check", side_effect=[None,mouse_guard.Blocked()]):
                with self.assertRaises(mouse_guard.Blocked):
                    panel.select_profile(m,desktop,1,1)
            self.permit()
            panel.restore_desktop(m,desktop)
            packet.assert_not_called()
            m.set_dpi.assert_not_called()
            self.assertIsNone(store.get("desktop_mouse_restore"))

    def test_dpi(self):
        ch = Mock()
        ch.request.return_value = bytes(16)
        for extended in (True, False):
            m = mousedpi.Mouse(ch, 1, 1)
            m.feat = {mousedpi.F_DPI: 1, mousedpi.F_XDPI: 2 if extended else None}
            with self.assertRaises(mouse_guard.Blocked):
                m.set_dpi(800)
        self.assertEqual(ch.request.call_count, 1)  # lift-off read only
        self.assertEqual(ch.request.call_args.args[2], 5)
        with patch.object(mousedpi, "_mouse") as discover:
            self.assertIn("FACEIT", mousedpi.set_dpi(800))
            discover.assert_not_called()

    def test_settings_and_polling(self):
        with patch.object(panel.ctypes, "windll") as win:
            for key in ("primary", "lines"):
                with self.assertRaises(mouse_guard.Blocked):
                    panel.write(key, 1)
            win.user32.SystemParametersInfoW.assert_not_called()
        m = Mock(pid=12, dev=1)
        m.name.return_value = "Test"
        q = dict(idx=4, fn=3, choices={500:2, 1000:3}, current=1000)
        with patch.object(mousedpi, "_mouse", return_value=m), patch.object(polling, "query", return_value=q):
            self.assertEqual(polling.rate()["current"], 1000)
            with self.assertRaises(mouse_guard.Blocked):
                polling.rate(500)
            m.ch.request.assert_not_called()
            self.assertIsNone(store.get("rate_undo"))

    def test_remap_and_flash_blocked(self):
        m = FakeHIDMouse()
        with patch.object(mousedpi, "_mouse", return_value=m):
            original = m.remaps.copy()
            with self.assertRaises(mouse_guard.Blocked):
                mouse_prog.remap_button(83, 86)
            self.assertEqual(m.remaps, original)
            with self.assertRaises(mouse_guard.Blocked):
                mouse_prog.write_onboard_slot(1, panel.inspect(m), hz=500)
            with self.assertRaises(mouse_guard.Blocked):
                mouse_prog._write_slot_sector(m,10,1,m.sectors[1])
            self.assertIsNone(m._write_slot)
            self.assertIsNone(store.get("onboard_last_backup"))

    def test_finish_one_started_sector_and_defer_runtime_restore(self):
        self.permit()
        m = FakeHIDMouse()
        original = m.request
        def change(dev, idx, op, data=b""):
            reply = original(dev, idx, op, data)
            if op == 6:
                self.snapshot.return_value = {2: ("FACEIT.exe",)}
            return reply
        m.request = change
        p = panel.inspect(m)
        with patch.object(mousedpi, "_mouse", return_value=m):
            with self.assertRaises(mouse_guard.Blocked):
                mouse_prog.write_onboard_slot(1,p,hz=500)
            self.assertTrue(mouse_prog.verify_profile_crc(m.sectors[1]))
            self.assertEqual(m.sectors[1][0], 2)
            self.assertEqual(m.live, [800,800])
            self.assertTrue(self.events.is_set())
            self.assertTrue(store.get("desktop_mouse_restore")["activity"])
            with self.assertRaises(mouse_guard.Blocked):
                mouse_prog.restore_onboard_backup(p)
            self.permit()
            panel.restore_desktop(m,p)
            self.assertEqual(m.live, [1600,1600])
            self.assertIsNone(store.get("desktop_mouse_restore"))

    def test_interrupted_profile_has_real_undo_target(self):
        for automatic in (False, True):
            m = FakeMouse()
            start = panel.inspect(m)
            target = dict(start, mode=1, slot=5)
            if automatic:
                store.put("slot_restore", dict(before=start, after=target))
            self.snapshot.side_effect=lambda: {1: ("FACEIT.exe" if m.writes else "Explorer.exe",)}
            with self.assertRaises(mouse_guard.Blocked):
                panel.select_profile(m,start,1,5)
            self.assertEqual(m.writes,[1])
            undo = store.get("slot_restore" if automatic else "onboard_previous")
            self.assertEqual(undo["before"], start)
            self.assertEqual(undo["after"], panel.inspect(m))

    def test_lost_reply_between_mode_and_slot_selection(self):
        self.permit()
        for automatic in (False, True):
            for lost in ("mode", "slot"):
                m = FakeMouse()
                start = panel.inspect(m)
                send = m.request
                def drop_reply(dev, index, op, data=b""):
                    if lost == "slot" and op == 3:
                        return None  # switching to the requested slot failed
                    result = send(dev, index, op, data)
                    if lost == "mode" and op == 1 and data == b"\1":
                        return None  # firmware switched to its previous slot
                    return result
                with patch.object(mousedpi, "_mouse", return_value=m), patch.object(m, "request", side_effect=drop_reply):
                    if automatic:
                        mode_devices.rules("Code", 5, start)
                        lanes.ON_MODE[0] = "Code"
                        with self.assertRaises(RuntimeError):
                            mode_devices.switch(None, "Code")
                        lanes.ON_MODE[0] = None
                        self.assertIsNone(store.get("slot_restore"))
                    else:
                        with self.assertRaises(RuntimeError):
                            panel.onboard(start, 1, 5)
                        changed = panel.onboard()
                        self.assertTrue(changed["undo"])
                        self.assertEqual(changed["profile"]["slot"], 1)
                        panel.onboard(changed["profile"], undo=True)
                    self.assertEqual(panel.inspect(m), start)
                    self.assertEqual(m.writes, [1, 1])

    def test_old_slot_and_desktop_records_require_manual_return_and_verification(self):
        self.permit()
        m = FakeMouse()
        m.get_dpi = Mock(return_value=(800, 800))
        m.set_dpi = Mock()
        desktop = panel.inspect(m)
        m.mode = 1
        store.put("slot_restore", dict(before=desktop, after=panel.inspect(m)))
        store.put("desktop_mouse_restore", dict(device=desktop["device"], before=dict(dpi=[1600,1600], hz=None),
                                                 inherited=dict(dpi=[800,800], hz=None)))
        with patch.object(mousedpi, "_mouse", return_value=m), patch.object(panel, "unit_binding", return_value="unit"):
            mode_devices.arm_pending()
            mode_devices.retry_pending()
            self.assertFalse(self.events.is_set())
            self.assertEqual(m.writes, [])
            panel.onboard(panel.inspect(m), 2, None)
            with self.assertRaisesRegex(ValueError, "manually"):
                mode_devices.retry()
            m.get_dpi.return_value = (1600, 1600)
            state = mode_devices.retry()
            self.assertFalse(state["pending"])
            self.assertFalse(state["note"])
            self.assertEqual(m.writes, [1])  # Only the explicit Desktop control switch.
            m.set_dpi.assert_not_called()

    def test_legacy_desktop_and_onboard_slot_can_be_verified_in_sequence(self):
        self.permit()
        m = FakeMouse()
        m.get_dpi = Mock(return_value=(1600, 1600))
        m.set_dpi = Mock()
        with patch.object(mousedpi, "_mouse", return_value=m):
            # Desktop -> manual slot 1 -> activity slot 5, before unit IDs were recorded.
            original = panel.onboard(panel.inspect(m), 1, 1)["profile"]
            mode_devices.rules("Code", 5, original)
            lanes.ON_MODE[0] = "Code"
            mode_devices.switch(None, "Code")
            lanes.ON_MODE[0] = None
            self.assertEqual(m.slot, 5)
            m.writes.clear()
            m.get_dpi.return_value = (800, 800)
            with patch.object(panel, "unit_binding", return_value="unit"):
                mode_devices.arm_pending()
                mode_devices.retry_pending()
                self.assertFalse(self.events.is_set())
                with self.assertRaisesRegex(ValueError, "Desktop control"):
                    mode_devices.retry()
                self.assertEqual(m.writes, [])
                panel.onboard(panel.inspect(m), 2, None)
                with self.assertRaisesRegex(ValueError, "manually"):
                    mode_devices.retry()
                self.assertTrue(store.get("slot_restore")["unconfirmed"])
                self.assertTrue(store.get("desktop_mouse_restore")["unconfirmed"])
                m.get_dpi.return_value = (1600, 1600)
                state = mode_devices.retry()
                self.assertIsNone(store.get("desktop_mouse_restore"))
                self.assertTrue(state["manual"])
                self.assertIn("onboard slot 1", state["note"])
                self.assertEqual(m.writes, [1])
                panel.onboard(panel.inspect(m), 1, 1)
                fresh = store.get("desktop_mouse_restore")
                self.assertEqual(fresh["unit"], "unit")
                self.assertFalse(mode_devices.retry()["manual"])
                self.assertIsNone(store.get("slot_restore"))
                self.assertEqual(store.get("desktop_mouse_restore"), fresh)
                self.assertEqual(m.writes, [1, 1, 3])  # Only the explicit user selections.
                panel.onboard(panel.inspect(m), 2, None)
                self.assertFalse(mode_devices.rules()["pending"])
                m.set_dpi.assert_not_called()

    def test_macro_stops_after_delay(self):
        self.permit()
        ran=[]
        mouse_prog.macros("Steps",[{"kind":"action","action":"show"},{"kind":"delay","ms":10},
                                  {"kind":"action","action":"media"}])
        def interrupt(_):
            self.snapshot.return_value = {}
        with self.assertRaises(mouse_guard.Blocked):
            mouse_prog.run_macro("Steps",ran.append,protected_active=False,sleep_fn=interrupt)
        self.assertEqual(ran,["show"])

    def test_rgb_recheck_and_retry(self):
        from winrt.windows.devices import enumeration, lights
        lamp = Mock(is_connected=True, is_available=True, is_enabled=False)
        key = quick.token("mouse")
        info=Mock(find_all_async=AsyncMock(return_value=[SimpleNamespace(id="mouse",name="Test")]))
        with patch.object(enumeration,"DeviceInformation",info), patch.object(lights,"LampArray",
                    Mock(from_id_async=AsyncMock(return_value=lamp))):
            with self.assertRaises(mouse_guard.Blocked):
                asyncio.run(devices.lighting(key,"#ffffff"))
            self.assertFalse(lamp.is_enabled)
            lamp.set_color.assert_not_called()
            self.permit()
            asyncio.run(devices.lighting(key,"#ffffff"))
            self.snapshot.return_value={}
            with self.assertRaises(mouse_guard.Blocked):
                asyncio.run(devices.lighting(key,None))
            self.assertTrue(lamp.is_enabled)
            self.assertTrue(devices.pending_lights())
            self.assertTrue(self.events.is_set())
            self.permit()
            asyncio.run(devices.lighting(key,"#aabbcc"))
            asyncio.run(devices._retry_lights())
            self.assertTrue(lamp.is_enabled)  # superseded
            self.assertFalse(devices.pending_lights())
            self.snapshot.return_value={}
            with self.assertRaises(mouse_guard.Blocked):
                devices.release(key)
            self.permit()
            asyncio.run(devices._retry_lights())
            self.assertFalse(lamp.is_enabled)


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
