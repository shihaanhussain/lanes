"""Synthetic profiles, sensors and device connection events for Performance Timeline."""
from pathlib import Path
import runpy
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(ROOT))
import store
import timeline220 as timeline

API = runpy.run_path(str(ROOT / "lanes_app.pyw"))["Api"]
NOW = 1798646400


class TimelineTest(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(store, "HOME", self.directory))
        self.enterContext(patch.object(store, "DB", self.directory / "profile.db"))
        self.enterContext(patch.object(store, "_ready", False))
        self.enterContext(patch.object(timeline, "device_events220", None))
        self.sample = Mock(return_value=(42, 22, 51, None, 36, "Example.exe", ""))
        self.recorder = timeline.Recorder(self.sample, lambda: NOW)
        self.enterContext(patch.object(timeline, "RECORDER", self.recorder))
        self.addCleanup(self.recorder.close)

    def read(self, period="all", pivot=None, minutes=15, device=None):
        return API.timeline220_read(None, period, pivot, minutes, device)

    def wait_for_count(self, expected):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            result = self.read()
            if result.get("count") == expected:
                return result
            time.sleep(0.01)
        self.fail(f"Expected {expected} saved samples")

    def test_disabled_validation_and_native_opt_in(self):
        self.recorder.boot()
        self.assertEqual(self.read()["points"], [])
        self.assertIsNone(self.recorder._worker)
        self.sample.assert_not_called()
        with store._db() as con:
            self.assertFalse(timeline._has_history(con))
        for args in (("wrong", None, 15, None), ([], None, 15, None), ("1h", True, 15, None),
                     ("1h", -1, 15, None), ("1h", None, [], None), ("1h", None, 15, {}),
                     ("1h", None, 15, "C:/private/example.exe"), ("1h", None, 15, "x"*257)):
            self.assertIn("error", self.read(*args))
        with patch.object(timeline.ctypes.windll.user32, "MessageBoxW", return_value=7) as confirm:
            for enabled in ("true", 1, [], None):
                self.assertIn("error", API.timeline220_record(None, enabled))
            confirm.assert_not_called()
            self.assertEqual(API.timeline220_record(None, True), {"error": "Cancelled."})
            self.assertEqual(confirm.call_args.args[3], 0x124)
            self.sample.assert_not_called()
            confirm.return_value = 6
            self.assertEqual(API.timeline220_record(None, True), {"ok": True})
        self.assertEqual(self.wait_for_count(1)["points"], [(NOW, 42, 22, 51, None, 36, "Example.exe")])
        self.assertEqual(API.timeline220_record(None, False), {"ok": True})
        self.assertFalse(self.read()["enabled"])
        self.assertEqual(self.read()["count"], 1)

    def test_restore_and_restart_preserve_local_consent_and_history(self):
        backup = self.directory / "older.db"
        store.put("sample_setting", "older")
        store.backup(backup)
        self.recorder.record(True)
        self.wait_for_count(1)
        self.recorder.close()
        store.put("sample_setting", "newer")
        self.assertTrue(store.restore(backup).is_file())
        self.assertEqual(store.get("sample_setting"), "older")
        self.assertTrue(self.read()["enabled"])
        self.assertEqual(self.read()["count"], 1)
        enabled_backup = self.directory / "enabled.db"
        store.backup(enabled_backup)

        revived_sample = Mock(return_value=(15, None, 46, None, None, "New.exe", ""))
        revived = timeline.Recorder(revived_sample, lambda: NOW + timeline.STEP)
        self.addCleanup(revived.close)
        with patch.object(timeline, "RECORDER", revived):
            revived.boot()
            self.wait_for_count(2)
            revived.record(False)
            store.restore(enabled_backup)
            self.assertFalse(self.read()["enabled"])
            self.assertEqual(self.read()["count"], 2)
        disabled = timeline.Recorder(revived_sample)
        self.addCleanup(disabled.close)
        disabled.boot()
        self.assertIsNone(disabled._worker)

    def test_in_flight_sample_is_discarded_on_stop(self):
        entered, release = threading.Event(), threading.Event()

        def blocked(_):
            entered.set()
            self.assertTrue(release.wait(3))
            return self.sample(False)

        recorder = timeline.Recorder(blocked, lambda: NOW)
        self.addCleanup(recorder.close)
        self.addCleanup(release.set)
        recorder.record(True)
        self.assertTrue(entered.wait(3))
        self.assertEqual(recorder.record(False), {"ok": True})
        self.assertIn("stopping", recorder.record(True)["error"])
        release.set()
        recorder.close()
        self.assertFalse(recorder._worker.is_alive())
        self.assertEqual(recorder.read("all", None, 15, None)["count"], 0)

    def test_capacity_stops_recording_without_deleting_and_clear_requires_consent(self):
        with patch.object(timeline, "CAPACITY", 2):
            t = NOW - 2 * timeline.STEP
            with timeline._db() as con:
                timeline._ensure_tables(con)
                con.execute("INSERT INTO timeline220_state VALUES (1,1,1)")
                con.execute("INSERT INTO timeline220_samples(slot,t,cpu,devices) VALUES(?,?,?,?)",
                            (t // timeline.STEP, t, 11, ""))
            timeline._authorize(1)
            self.recorder.boot()
            self.assertEqual([r[0] for r in self.wait_for_count(2)["points"]], [t, NOW])
            self.recorder._worker.join(3)
            self.assertFalse(self.recorder._worker.is_alive())
            self.assertFalse(self.read()["active"])
            self.assertIn("full", self.recorder.record(True)["error"])
            self.assertIn("Stop recording", self.recorder.clear(True)["error"])
            self.recorder.record(False)
            self.assertIn("error", self.recorder.clear(1))
            with patch.object(timeline.ctypes.windll.user32, "MessageBoxW", return_value=7) as confirm:
                self.assertIn("error", API.timeline220_clear(None, True))
                self.assertEqual(self.read()["count"], 2)
                confirm.return_value = 6
                self.assertEqual(API.timeline220_clear(None, True), {"ok": True})
            self.assertEqual(self.read()["count"], 0)
            self.assertFalse(self.read()["enabled"])

    def test_history_device_filter_comparison_boundaries_and_invalid_sensor_values(self):
        provider = SimpleNamespace(
            choices=lambda: [{"id": "audio:example", "label": "Example headset"},
                             {"id": "audio:example", "label": "Duplicate"},
                             {"id": "phone", "label": r"C:\Private\Personal"},
                             {"id": r"C:\Private\Device", "label": "Device"}],
            snapshot=lambda: {"audio:example", "unlisted"},
        )
        pivot = NOW - 15 * 60
        with patch.object(timeline, "device_events220", provider):
            self.assertIn(timeline._device_tag("unlisted"), timeline._connected())
            connected = timeline._connected()
            self.assertNotIn("audio:example", connected)
            with timeline._db() as con:
                timeline._ensure_tables(con)
                con.execute("INSERT INTO timeline220_state VALUES (1,0,1)")
                for t, cpu, ram, app, devices in [
                    (pivot - 901, 99, 72, "Older.exe", connected),
                    (pivot - 900, 20, 80, "Before.exe", connected),
                    (pivot - 60, 30, 120, r"C:\Private\Example.exe", ""),
                    (pivot, 50, 61, "After.exe", connected),
                    (NOW, 90, 72, "Boundary.exe", connected),
                ]:
                    # In production at most one reading is stored per minute.
                    con.execute("INSERT INTO timeline220_samples VALUES (?,?,?,?,?,?,?,?,?)",
                                (t // timeline.STEP, t, cpu, None, ram, 0, 44, app, devices))
            result = self.read("1h", pivot, 15)
            self.assertEqual(result["before"]["samples"], 2)
            self.assertEqual(result["before"]["metrics"]["cpu"], {"count": 2, "average": 25, "peak": 30})
            self.assertEqual(result["before"]["metrics"]["ram"]["count"], 1)
            self.assertEqual(result["before"]["apps"], [("Before.exe", 1)])
            self.assertEqual(result["after"]["apps"], [("After.exe", 1)])
            self.assertIn(NOW, [point[0] for point in result["points"]])
            self.assertNotIn("Private", str(result))
            self.assertIsNone(result["points"][0][4])
            self.assertEqual(self.read("1h", pivot, 15, "audio:example")["before"]["samples"], 1)
        self.assertEqual(self.read("1h", pivot, 15, "audio:example")["before"]["samples"], 1)

    def test_live_sampler_uses_existing_readers_without_retaining_paths(self):
        with patch.object(timeline.psutil, "cpu_percent", return_value=14) as cpu, \
                patch.object(timeline.psutil, "virtual_memory", return_value=SimpleNamespace(percent=34)), \
                patch.object(timeline.hw, "gpu", return_value={"load": 42, "temp": 64}) as gpu, \
                patch.object(timeline.hw, "heat", return_value={"zone_temp": 51}) as heat, \
                patch.object(timeline, "_foreground_app", return_value="Example.exe"):
            self.assertEqual(timeline._live_sample(True), (None, 42, 34, 64, 51, "Example.exe", ""))
            self.assertEqual(timeline._live_sample(False), (14, 42, 34, 64, 51, "Example.exe", ""))
            self.assertEqual(cpu.call_count, 2)
            self.assertEqual(gpu.call_count, 2)
            heat.assert_called_with({"load": 42, "temp": 64})
        self.assertIsNone(timeline._app_name(r"\\Server\Private\Example.exe"))
        self.assertIsNone(timeline._app_name("x" * 1000))

    def test_copied_or_restored_enabled_database_cannot_grant_consent(self):
        self.recorder.record(True)
        self.wait_for_count(1)
        backup = self.directory / "foreign.db"
        store.backup(backup)
        self.recorder.record(False)
        with patch.multiple(store, DB=backup, _ready=False):
            other = timeline.Recorder(self.sample)
            self.addCleanup(other.close)
            other.boot()
            self.assertFalse(other.status()["enabled"])
            self.assertIsNone(other._worker)
            self.assertEqual(other.status()["count"], 1)
            self.assertTrue(other.clear(True)["ok"])
            other.boot()
            self.assertFalse(other.status()["enabled"])
            self.assertIsNone(other._worker)

    def test_thread_start_failure_rolls_back_consent(self):
        with patch.object(threading.Thread, "start", side_effect=RuntimeError):
            self.assertIn("error", self.recorder.record(True))
        self.assertFalse(API.timeline220_status(None)["enabled"])
        self.recorder.boot()
        self.assertIsNone(self.recorder._worker)
        self.sample.assert_not_called()

    def test_stop_before_new_sensor_reads(self):
        entered, release = threading.Event(), threading.Event()
        def gpu():
            entered.set()
            release.wait(3)
            return {}
        recorder = timeline.Recorder(clock=lambda: NOW)
        self.addCleanup(recorder.close)
        self.addCleanup(release.set)
        with patch.object(timeline.psutil, "cpu_percent", return_value=14), \
                patch.object(timeline.hw, "gpu", side_effect=gpu), \
                patch.object(timeline.hw, "heat") as heat, \
                patch.object(timeline.psutil, "virtual_memory") as ram, \
                patch.object(timeline, "_foreground_app") as app, \
                patch.object(timeline, "_connected") as devices:
            recorder.record(True)
            self.assertTrue(entered.wait(2))
            self.assertEqual(recorder.record(False), {"ok": True})
            release.set()
            recorder.close()
            for reader in (heat, ram, app, devices):
                reader.assert_not_called()

    def test_clock_correction_opaque_device_and_bad_utf8(self):
        device = r"USB\VID_1234&PID_5678\EXAMPLE"
        provider = SimpleNamespace(snapshot=lambda: {device}, choices=Mock(side_effect=AssertionError))
        with patch.object(timeline, "device_events220", provider):
            connected = timeline._connected()
        provider.choices.assert_not_called()
        self.assertNotIn(device, connected)
        future = NOW + 86400
        with timeline._db() as con:
            timeline._ensure_tables(con)
            con.execute("INSERT INTO timeline220_state VALUES (1,0,1)")
            con.execute("""INSERT INTO timeline220_samples(slot,t,cpu,app,devices)
                VALUES(?,?,50,CAST(X'FF' AS TEXT),?)""",
                        (future//60, future, "a"*2100 + " " + connected))
        result = self.read("all", future, 15, device)
        self.assertEqual(result["points"][0][0], future)
        self.assertIsNone(result["points"][0][6])
        self.assertEqual(result["after"]["samples"], 1)
        self.assertEqual(self.read("1h", future, 15, device)["points"], [])

    def test_optional_module_init_failure(self):
        import builtins
        original = builtins.__import__
        def fail(name, *args, **kwargs):
            if name == "device_events220":
                raise OSError("unavailable")
            return original(name, *args, **kwargs)
        with patch.object(builtins, "__import__", side_effect=fail):
            isolated = runpy.run_path(timeline.__file__)
        self.assertEqual(isolated["_connected"](), "")
        self.assertIsNone(isolated["RECORDER"]._worker)

    def test_foreground_reader_asks_only_for_process_name(self):
        def identify(_, pid):
            pid._obj.value = 42
            return 1

        process = Mock()
        process.name.return_value = "Editor [Preview].exe"
        with patch.object(timeline.ctypes.windll.user32, "GetForegroundWindow", return_value=1234), \
                patch.object(timeline.ctypes.windll.user32, "GetWindowThreadProcessId", side_effect=identify), \
                patch.object(timeline.psutil, "Process", return_value=process) as factory:
            self.assertEqual(timeline._foreground_app(), "Editor [Preview].exe")
            factory.assert_called_once_with(42)
            process.name.assert_called_once_with()
            process.exe.assert_not_called()
            process.cmdline.assert_not_called()


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
