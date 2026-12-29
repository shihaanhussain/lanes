"""Mode-hook regression tests with simulated process snapshots and a fake mouse.

Run via python -B tests/run_checks.py faceit_guard. No physical device or
protected process is needed, and every test uses a new disposable database.
"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, sys.argv[1])
import lanes
import mode_devices as devices
import polling
import store


class MouseProtection(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(store, "db_path", return_value=Path(folder) / "test.db"))
        self.enterContext(patch.object(lanes, "ON_MODE", [None]))
        self.enterContext(patch.object(lanes, "_MODE_TICKET", [None]))
        self.enterContext(patch.object(lanes, "MODE_HOOKS", [devices.switch]))
        self.enterContext(patch.object(lanes, "profiles", return_value={"Code": {}, "Baseline": {}}))
        self.enterContext(patch.object(lanes, "log"))
        self.snapshot = self.enterContext(patch.object(lanes, "_snapshot"))
        self.clean()
        self.profile = dict(mode=2, slot=None, device=[1, 2, "Fake"], format=8, enabled=[1])
        self.dpi, self.hz = (1600, 1600), 1000
        self.writes = []
        mouse = Mock()
        mouse.get_dpi.side_effect = lambda: self.dpi

        def set_dpi(x, y=None):
            self.dpi = (x, y or x)
            self.writes.append(("dpi", self.dpi))
            return True

        def packet(mouse, idx, fn, data):
            self.hz = {2: 500, 3: 1000}[data[0]]
            self.writes.append(("hz", self.hz))

        def select(mouse, profile, mode, slot):
            self.profile = dict(profile, mode=mode, slot=slot)
            self.writes.append(("profile", mode, slot))

        mouse.set_dpi.side_effect = set_dpi
        self.enterContext(patch.object(devices.hid, "_mouse", return_value=mouse))
        self.enterContext(patch.object(devices.panel, "inspect", side_effect=lambda m: self.profile))
        self.enterContext(patch.object(devices.panel, "packet", side_effect=packet))
        self.enterContext(patch.object(devices.panel, "select_profile", side_effect=select))
        self.enterContext(patch.object(polling, "query", side_effect=lambda m: dict(
            current=self.hz, idx=30, fn=3, choices={1000: 3, 500: 2})))
        devices.desktop("Code", self.profile, 1500, 500)

    def clean(self):
        self.snapshot.side_effect = None
        self.snapshot.return_value = {42: ("explorer.exe", 1, 1)}

    def protected(self):
        self.snapshot.return_value = {42: ("explorer.exe", 1, 1), 54: ("FACEITService.exe", 1, 1)}

    def go(self, new):
        lanes.mode_changed(lanes.ON_MODE[0], new, wait=True)

    def assert_unchanged(self):
        self.assertEqual(self.writes, [])
        self.assertEqual((self.dpi, self.hz), ((1600, 1600), 1000))

    def test_faceit_blocks_activity_desktop_rule(self):
        self.snapshot.return_value = {123: ("FACEIT.exe", 1, 1)}
        self.assertTrue(lanes.faceit_running())
        self.go("Code")
        self.assert_unchanged()
        self.go(None)
        self.assert_unchanged()

    def test_service_blocks_activity_slot_rule(self):
        devices.rules("Code", 1, self.profile)
        self.protected()
        self.go("Code")
        self.assert_unchanged()
        self.assertEqual(self.profile["mode"], 2)

    def test_failed_snapshot_blocks_write(self):
        self.snapshot.return_value = {}  # lanes._snapshot returns this on NT query failure.
        self.go("Code")
        self.assert_unchanged()

    def test_snapshot_exception_blocks_write(self):
        self.snapshot.side_effect = OSError("Process list unavailable")
        self.go("Code")
        self.assert_unchanged()

    def test_manual_polling_matches_blocked_target(self):
        self.snapshot.side_effect = lambda: {42: ("FACEIT.exe" if self.writes else "Explorer.exe",)}
        self.go("Code")
        self.assertEqual(self.writes, [("dpi", (1500,1500))])
        self.go(None)
        self.hz = 500  # Manual change during protection.
        self.clean()
        devices.retry_pending()
        self.assertEqual((self.dpi,self.hz), ((1600,1600),500))

    def test_malformed_snapshot_blocks_write(self):
        for snapshot in ({1:"FACEIT.exe"}, {"bad":("explorer.exe",)}, {1:("",)}):
            self.snapshot.return_value = snapshot
            self.go("Code")
            self.assert_unchanged()
            self.go(None)

    def begin_deferred_restore(self):
        self.go("Code")
        self.assertEqual((self.dpi, self.hz), ((1500, 1500), 500))
        self.writes.clear()
        self.protected()
        self.go(None)
        self.assertEqual(self.writes, [])
        self.assertTrue(devices.rules()["pending"])
        devices.retry_pending()
        self.assertEqual(self.writes, [])
        self.assertTrue(devices.rules()["pending"])

    def test_mid_mode_protection_defers_restore_once(self):
        self.begin_deferred_restore()
        self.clean()
        devices.retry_pending()
        self.assertEqual((self.dpi, self.hz), ((1600, 1600), 1000))
        self.assertFalse(devices.rules()["pending"])
        self.assertEqual(len(self.writes), 2)
        self.writes.clear()
        devices.retry_pending()
        self.assert_unchanged()

    def test_deferred_restore_preserves_manual_override(self):
        self.begin_deferred_restore()
        self.dpi = (1800, 1800)
        self.clean()
        devices.retry_pending()
        self.assertEqual(self.writes, [("hz", 1000)])
        self.assertEqual(self.dpi, (1800, 1800))
        self.assertFalse(devices.rules()["pending"])

    def test_retry_ignores_different_device(self):
        self.begin_deferred_restore()
        original = self.profile
        self.profile = dict(original, device=[42, 3, "Other"])
        self.clean()
        devices.retry_pending()
        self.assertEqual(self.writes, [])
        self.assertTrue(devices.rules()["pending"])
        self.profile = original
        devices.retry_pending()
        self.assertEqual((self.dpi, self.hz), ((1600, 1600), 1000))
        self.assertFalse(devices.rules()["pending"])

    def test_disconnected_light_does_not_block_restore(self):
        self.begin_deferred_restore()
        self.clean()
        with patch("device_sessions.pending_lights",return_value=True), patch("device_sessions.retry_lights",side_effect=OSError("disconnected")):
            devices.retry_pending()
            self.assertEqual((self.dpi,self.hz),((1600,1600),1000))
            self.assertTrue(devices.waiting.is_set())

    def test_deferred_slot_restore(self):
        devices.rules("Code", 1, self.profile)
        self.go("Code")
        self.assertEqual(self.writes, [("profile", 1, 1)])
        self.writes.clear()
        self.protected()
        self.go(None)
        self.assertEqual(self.writes, [])
        self.assertTrue(devices.rules()["pending"])
        self.clean()
        devices.retry_pending()
        self.assertEqual(self.writes, [("profile", 2, None)])
        self.assertFalse(devices.rules()["pending"])


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
