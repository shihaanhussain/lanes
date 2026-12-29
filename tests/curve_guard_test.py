"""Exercise mouse safety with a fake process list, bridge, and Logitech device."""
from pathlib import Path
import json
import runpy
import sys
import threading
import unittest
from unittest.mock import Mock, patch

src = Path(sys.argv[1])
sys.path.insert(0, str(src))
import lanes, mouse_guard, mousedpi, store

Api = runpy.run_path(str(src / "lanes_app.pyw"))["Api"]


class MouseProtection(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(lanes, "_CURVE_WAITING", threading.Event()))
        self.enterContext(patch.object(lanes, "log"))
        self.snapshot = self.enterContext(patch.object(lanes, "_snapshot"))
        self.clear()
        self.enterContext(patch.object(lanes, "ra_dir", return_value=lanes.HOME))
        self.enterContext(patch.object(lanes, "driver_state", return_value="same"))
        self.bridge = self.enterContext(patch.object(lanes.subprocess, "run", side_effect=self.fake))
        self.dpi = self.enterContext(patch.object(mousedpi, "set_dpi"))
        self.devices = Mock()
        self.devices.waiting = threading.Event()
        self.enterContext(patch.dict(sys.modules, {"mode_devices": self.devices}))
        self.home = Path(sys.argv[2]) / self._testMethodName
        self.home.mkdir(parents=True)
        self.enterContext(patch.object(lanes, "MOUSE", self.home))
        self.enterContext(patch.object(lanes, "MOUSE_RESTORE", self.home / "_restore.json"))
        self.live = {"sensitivity": 1}
        self.target = self.home / "test.json"
        self.target.write_text('{"sensitivity":2}')
        self.writes = []

    def clear(self):
        self.snapshot.return_value = {30: ("explorer.exe", 0, 0)}

    def protect(self):
        self.snapshot.return_value = {1: ("FACEITService.exe", 0, 0)}

    def fake(self, argv, **kw):
        self.assertEqual(argv[4], "-File")
        cmd = argv[7]
        if cmd == "apply":
            self.live = json.loads(Path(argv[8]).read_text())
            self.writes.append(self.live)
        else:
            self.assertEqual(cmd, "read")
        return Mock(returncode=0, stdout=json.dumps(self.live), stderr="")

    def test_unknown_and_protected(self):
        for value in ({}, {77: ("FACEIT.exe", 0, 0)}):
            self.snapshot.return_value = value
            with self.assertRaises(mouse_guard.Blocked):
                lanes.mouse_on(self.target)
            with self.assertRaises(mouse_guard.Blocked):
                lanes.ra("apply", self.target)
            self.assertFalse(lanes.MOUSE_RESTORE.exists())
            self.bridge.assert_not_called()

    def test_cannot_bypass_with_capitalization(self):
        self.protect()
        with self.assertRaises(RuntimeError):
            lanes.ra("Apply", self.target)
        self.bridge.assert_not_called()

    def test_blocked_restore_during_bridge_launch(self):
        lanes.mouse_on(self.target)
        def block(argv, **kw):
            if argv[7] == "apply":
                return Mock(returncode=3, stderr=mouse_guard.FACEIT_NO)
            return self.fake(argv, **kw)
        self.bridge.side_effect = block
        with self.assertRaises(mouse_guard.Blocked):
            lanes.mouse_off()
        self.assertTrue(lanes.MOUSE_RESTORE.exists())
        self.bridge.side_effect = self.fake
        lanes._retry_mouse()
        self.assertEqual(self.writes, [{"sensitivity":2}, {"sensitivity":1}])

    def test_blocked_in_bridge(self):
        self.bridge.side_effect = None
        self.bridge.return_value = Mock(returncode=3, stderr=mouse_guard.FACEIT_NO)
        with self.assertRaises(mouse_guard.Blocked):
            lanes.ra("apply", self.target)

    def test_mid_mode_then_restart(self):
        lanes.mouse_on(self.target)
        self.protect()
        with self.assertRaises(mouse_guard.Blocked):
            lanes.mouse_off()
        self.assertTrue(lanes.MOUSE_RESTORE.exists())
        (self.home / "everyday.json").write_text('{"sensitivity":3}')
        lanes._CURVE_WAITING.clear()
        lanes._startup_curve()
        self.assertTrue(lanes._CURVE_WAITING.is_set())
        lanes._retry_mouse()
        self.assertEqual(len(self.writes), 1)
        self.clear()
        lanes._retry_mouse()
        lanes._retry_mouse()
        self.assertEqual(self.writes, [{"sensitivity":2}, {"sensitivity":1}])
        self.assertFalse(lanes.MOUSE_RESTORE.exists())
        self.assertFalse(lanes._CURVE_WAITING.is_set())

    def test_manual_change_wins(self):
        lanes.mouse_on(self.target)
        self.protect()
        with self.assertRaises(mouse_guard.Blocked):
            lanes.mouse_off()
        self.live = {"sensitivity": 5}
        self.clear()
        lanes._retry_mouse()
        self.assertEqual(self.live, {"sensitivity": 5})
        self.assertEqual(len(self.writes), 1)

    def test_legacy_snapshot_preserved(self):
        lanes.MOUSE_RESTORE.write_text('{"sensitivity": 7}')
        self.protect()
        lanes._startup_curve()
        self.clear()
        lanes._retry_mouse()
        self.assertEqual(self.writes, [])
        self.assertEqual(json.loads(next(self.home.glob("_legacy-*.json")).read_text()), {"sensitivity": 7})

    def test_no_unnecessary_retry(self):
        lanes._retry_mouse()
        self.snapshot.assert_not_called()
        self.devices.waiting.set()
        self.protect()
        lanes._retry_mouse()
        self.devices.retry_pending.assert_not_called()
        self.clear()
        lanes._retry_mouse()
        self.devices.retry_pending.assert_called_once()

    def test_guarded_dpi(self):
        self.enterContext(patch.object(store, "get", side_effect={"mouse_dpi": 1600}.get))
        self.protect()
        Api._startup_mouse()
        self.devices.arm_pending.assert_called_once()
        self.assertEqual(Api.dpi_set(None, 1200), mouse_guard.FACEIT_NO)
        self.dpi.assert_not_called()
        self.clear()
        Api._startup_mouse()
        self.dpi.assert_called_once_with(1600)


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
