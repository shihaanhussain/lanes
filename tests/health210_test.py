"""Isolated evidence and bridge tests, with no device or profile access."""
import ast
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from threading import Event
from unittest.mock import Mock, patch

SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC))

import health210
import pc_report


class WindowsDisks:
    def __init__(self):
        self.types = {"C:\\": 3}
        self.flags = 0
        self.free = 10 * 2**30
        self.total = 100 * 2**30
        self.GetLogicalDrives = Mock(side_effect=lambda: sum(1 << (ord(s[0])-65) for s in self.types))
        self.GetDriveTypeW = Mock(side_effect=lambda path: self.types.get(path, 3))
        self.GetVolumeNameForVolumeMountPointW = Mock(side_effect=self.resolve)
        self.GetVolumeInformationW = Mock(side_effect=self.info)
        self.GetDiskFreeSpaceExW = Mock(side_effect=self.space)

    def resolve(self, root, name, length):
        name.value = "volume-" + root[0]
        return True

    def info(self, volume, name, size, serial, limit, flags, fs, length):
        flags._obj.value = self.flags
        return True

    def space(self, volume, free, total, physical):
        free._obj.value = self.free
        total._obj.value = self.total
        if physical is not None:
            physical._obj.value = 100 * 2**30
        return True


class Health210(unittest.TestCase):
    def setUp(self):
        self.cpu = self.stub(health210.psutil, "cpu_percent", return_value=80)
        self.ram = self.stub(health210.psutil, "virtual_memory",
                             return_value=SimpleNamespace(percent=85, available=2 * 2**30))
        self.api = WindowsDisks()
        self.stub(health210.ctypes, "WinDLL", create=True, return_value=self.api)
        self.parts = self.api.GetLogicalDrives
        self.disk = self.api.GetDiskFreeSpaceExW
        self.startup = self.stub(pc_report, "startup_review_count", return_value=2)

    def stub(self, obj, name, **args):
        mock = patch.object(obj, name, **args)
        self.addCleanup(mock.stop)
        return mock.start()

    def test_thresholds_and_evidence(self):
        rows = health210.snapshot()["rows"]
        self.cpu.assert_called_once_with(interval=0.8)
        self.assertEqual([row["state"] for row in rows], ["high", "high", "high", "context"])
        self.assertEqual([row["action"] for row in rows], ["cpu", "memory", "disk", "startup"])
        for row, evidence in zip(rows, ["80%", "2.0 GiB available", "10.0 GiB free", "review: 2"]):
            self.assertIn(evidence, row["evidence"])
            self.assertTrue(row["advice"])

        self.cpu.return_value = 79.9
        self.ram.return_value.percent = 84.9
        self.api.free = int(10.1 * 2**30)
        self.startup.return_value = 0
        rows = health210.snapshot()["rows"]
        self.assertEqual([row["state"] for row in rows], ["normal", "normal", "normal", "context"])
        self.assertTrue(all("action" not in row for row in rows))

    def test_bad_drive_isolated_and_only_local_fixed_roots_used(self):
        self.api.types.update({"D:\\": 3, "E:\\": 2, "R:\\": 4, "Q:\\": 5})

        def space(volume, *args):
            if volume == "volume-C":
                raise OSError("detail to omit")
            return self.api.space(volume, *args)

        self.disk.side_effect = space
        with patch.object(health210.psutil, "disk_partitions") as old:
            rows = health210.snapshot()["rows"]
            old.assert_not_called()
        self.assertEqual([c.args[0] for c in self.api.GetVolumeNameForVolumeMountPointW.call_args_list],
                         ["C:\\", "D:\\", "D:\\"])
        self.assertEqual([c.args[0] for c in self.disk.call_args_list], ["volume-C", "volume-D"])
        self.assertEqual([row["label"] for row in rows], ["Processor", "Memory", "Disk C:", "Disk D:", "Startup apps"])
        self.assertEqual(rows[2]["state"], "unavailable")
        self.assertNotIn("detail to omit", str(rows))
        self.assertEqual(rows[3]["state"], "high")

    def test_decode_failure_preserves_other_readings(self):
        self.parts.side_effect = UnicodeDecodeError("ascii", b"\xff", 0, 1, "bad volume")
        rows = health210.snapshot()["rows"]
        self.assertEqual([row["state"] for row in rows], ["high", "high", "unavailable", "context"])

    def test_quota_uses_caller_free_bytes_and_no_move_promise(self):
        self.api.free, self.api.total = 0, 10 * 2**30
        row = health210.snapshot()["rows"][2]
        self.assertEqual(row["evidence"], "100.0% of your space used, 0.0 GiB free.")
        self.assertIsNone(self.disk.call_args.args[-1])
        self.assertNotIn("move", row["advice"].lower())
        self.assertNotIn("move", (SRC / "docs/210-health.md").read_text(encoding="utf-8").lower())
        for self.api.free, self.api.total in [(11, 10), (0, 0)]:
            self.assertEqual(health210.snapshot()["rows"][2]["state"], "unavailable")

    def test_read_only_and_reassigned_drive_have_no_recommendation(self):
        self.api.flags = 0x80000
        row = health210.snapshot()["rows"][2]
        self.assertEqual(row["state"], "unavailable")
        self.assertNotIn("action", row)
        self.disk.assert_not_called()
        self.api.flags = 0
        self.api.GetDriveTypeW.side_effect = [3, 4]
        self.assertEqual(health210.snapshot()["rows"][2]["state"], "unavailable")
        self.disk.assert_not_called()
        self.api.GetDriveTypeW.side_effect = [3, 3]
        self.api.GetVolumeNameForVolumeMountPointW.side_effect = (
            lambda *args: False if self.disk.called else self.api.resolve(*args))
        self.assertEqual(health210.snapshot()["rows"][2]["state"], "unavailable")
        self.assertEqual(self.disk.call_args.args[0], "volume-C")

    def test_stalled_scan_does_not_block_retry_or_create_extra_workers(self):
        release = Event()
        self.parts.side_effect = lambda: release.wait(5) and 4
        try:
            with patch.object(health210, "_DISK_TIMEOUT", 0.05):
                for _ in range(2):
                    rows = health210.snapshot()["rows"]
                    self.assertEqual([r["state"] for r in rows], ["high", "high", "unavailable", "context"])
                self.parts.assert_called_once()
        finally:
            release.set()
            self.assertTrue(health210._disk_lock.acquire(timeout=2))
            health210._disk_lock.release()
        self.assertEqual(health210.snapshot()["rows"][2]["state"], "high")

    def test_missing_readings_do_not_claim_normal(self):
        for probe in (self.cpu, self.ram, self.parts, self.startup):
            probe.side_effect = OSError("detail to omit")
        report = health210.snapshot()
        self.assertEqual(report["status"], "ok")
        self.assertTrue(all(row["state"] == "unavailable" and "action" not in row for row in report["rows"]))
        self.assertEqual(len(report["rows"]), 4)
        self.disk.assert_not_called()

    def test_busy_and_recovery(self):
        with health210._sample_lock:
            self.assertEqual(health210.snapshot(), {"status": "busy"})
            self.cpu.assert_not_called()
        self.assertEqual(health210.snapshot()["status"], "ok")

    def test_desktop_bridge_delegates_without_initializing_app(self):
        tree = ast.parse((SRC / "lanes_app.pyw").read_text(encoding="utf-8-sig"))
        api = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "Api")
        method = next(node for node in api.body if isinstance(node, ast.FunctionDef)
                      and node.name == "health210_snapshot")
        namespace = {}
        exec(compile(ast.Module(body=[method], type_ignores=[]), "lanes_app.pyw", "exec"), namespace)
        result = namespace["health210_snapshot"](object())
        self.assertEqual(result["status"], "ok")
        self.cpu.assert_called_once()

    def test_startup_count_excludes_protected_and_ignores_private_fields(self):
        fake = SimpleNamespace(apps=lambda: [
            {"on": True, "locked": False, "command": "private startup command"},
            {"on": True, "locked": True}, {"on": False, "locked": False},
        ])
        self.startup.side_effect = self.real_startup_count
        with patch.dict(sys.modules, {"startup": fake}):
            row = health210.snapshot()["rows"][-1]
        self.assertIn("review: 1", row["evidence"])
        self.assertNotIn("private startup command", str(row))

    real_startup_count = staticmethod(pc_report.startup_review_count)


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
