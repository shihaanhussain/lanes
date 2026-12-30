"""Exercise daily backups with a fake clock and timers and disposable SQLite profiles."""
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, sys.argv[1])
import backup_schedule as daily
import store


class BackupScheduleTests(unittest.TestCase):
    def setUp(self):
        scratch = self.enterContext(tempfile.TemporaryDirectory())
        self.db = Path(scratch) / "lanes.db"
        self.enterContext(patch.object(store, "DB", self.db))
        self.enterContext(patch.object(store, "_ready", False))
        self.now = time.time()
        self.enterContext(patch.object(daily, "time", SimpleNamespace(
            time=lambda: self.now, strftime=time.strftime, localtime=time.localtime)))
        self.timer = self.enterContext(patch.object(daily.threading, "Timer", side_effect=lambda *_: Mock()))
        self.schedule = daily.BackupSchedule(self.db)
        self.addCleanup(self.schedule.stop)

    def fire(self, delay):
        actual, run, args = self.timer.call_args.args
        self.assertAlmostEqual(actual, min(daily.RECHECK, delay), delta=1)
        self.now += delay
        run(*args)

    def test_off_and_validation_do_not_arm_or_create_files(self):
        self.schedule.start()
        self.assertFalse(self.schedule.status()["on"])
        for value in (0, 1, "true", [], None):
            with self.assertRaises(ValueError):
                self.schedule.set_enabled(value)
        self.assertFalse(self.schedule.set_enabled(False)["on"])
        self.timer.assert_not_called()
        self.assertEqual(list(self.db.parent.iterdir()), [])

    def test_daily_snapshot_includes_wal_and_works_with_recovery(self):
        store.put("profiles", {"Default": {}})
        store.put("rate_undo", 125)
        self.assertTrue(self.schedule.set_enabled(True)["on"])
        self.schedule.set_enabled(True)
        self.timer.assert_called_once()
        self.assertEqual(store.history_backups(), [])
        with closing(sqlite3.connect(self.db)) as live:
            live.execute("PRAGMA wal_autocheckpoint=0")
            live.execute("INSERT INTO sessions (start, data) VALUES (1, '{}')")
            live.commit()
            self.assertTrue(self.db.with_suffix(".db-wal").stat().st_size)
            self.fire(daily.DAY)
        names = store.history_backups()
        self.assertEqual(len(names), 1)
        path = self.db.parent / "backups" / names[0]
        with closing(sqlite3.connect(path.as_uri() + "?immutable=1", uri=True)) as snapshot:
            self.assertEqual(snapshot.execute("PRAGMA quick_check").fetchone(), ("ok",))
            self.assertEqual(snapshot.execute("SELECT start FROM sessions").fetchall(), [(1,)])
        self.assertEqual(store.recover_history(names[0]), 0)
        store.put("rate_undo", 500)
        store.restore(path)
        self.assertEqual(store.get("profiles"), {"Default": {}})
        self.assertEqual(store.get("rate_undo"), 500)
        self.assertTrue(self.schedule.status()["on"])
        self.assertEqual(self.timer.call_args.args[0], daily.RECHECK)
        self.assertFalse(self.schedule.set_enabled(False)["on"])
        self.assertEqual(store.history_backups(), names)

    def test_restart_catches_up_once_and_retries_failure(self):
        store.put("profiles", {})
        self.schedule.set_enabled(True)
        stale = self.timer.call_args.args[1:]
        first_timer = self.schedule._timer
        self.schedule.stop()
        first_timer.cancel.assert_called_once()
        when = self.now - daily.DAY * 3
        os.utime(self.schedule.marker, (when, when))
        resumed = daily.BackupSchedule(self.db)
        self.addCleanup(resumed.stop)
        with patch.object(daily.db_safety, "before_upgrade", side_effect=OSError("fixture")) as snapshot:
            stale[0](*stale[1])
            snapshot.assert_not_called()
            resumed.start()
            self.fire(0)
            snapshot.assert_called_once()
            self.assertIn("Next attempt", resumed.status()["message"])
        self.assertEqual(store.history_backups(), [])
        self.fire(daily.RETRY)
        self.assertEqual(len(store.history_backups()), 1)
        self.assertEqual(self.timer.call_args.args[0], daily.RECHECK)

    def test_disable_cancels_copy_before_publication(self):
        store.put("profiles", {})
        self.schedule.set_enabled(True)
        original = daily.db_safety.before_upgrade

        def cancel_during_copy(db, *, cancelled, publish):
            def disable():
                if disable.started:
                    self.schedule.set_enabled(False)
                disable.started = True
                return cancelled()
            disable.started = False
            return original(db, cancelled=disable, publish=publish)

        with patch.object(daily.db_safety, "before_upgrade", side_effect=cancel_during_copy):
            self.fire(daily.DAY)
        self.timer.assert_called_once()
        self.assertFalse(self.schedule.status()["on"])
        self.assertEqual(list((self.db.parent / "backups").iterdir()), [])

    def test_unavailable_schedule_does_not_follow_unexpected_path(self):
        self.schedule.marker.mkdir()
        self.schedule.start()
        self.assertFalse(self.schedule.status()["available"])
        with self.assertRaisesRegex(RuntimeError, "Could not change"):
            self.schedule.set_enabled(True)
        self.timer.assert_not_called()


    def test_schedule_pins_destination_and_upgrade_retains_legacy_directory(self):
        store.put("profiles", {})
        self.schedule.set_enabled(True)
        original = daily.db_safety.before_upgrade
        folder = self.db.parent / "backups"
        denied = []
        def check_folder(*a, **kw):
            try:
                folder.rename(self.db.parent / "moved")
            except PermissionError:
                denied.append(True)
            return original(*a, **kw)
        with patch.object(daily.db_safety, "before_upgrade", side_effect=check_folder):
            self.fire(daily.DAY)
        self.assertEqual(denied, [True])
        self.assertEqual(len(store.history_backups()), 1)
        # Simulate an existing redirected backups folder. Upgrades must not
        # inherit the daily schedule's stricter policy.
        with patch("file_power._pin_folder", side_effect=ValueError("junction")):
            self.fire(daily.DAY)
            self.assertEqual(len(store.history_backups()), 1)
            self.assertTrue(original(self.db).is_file())

    def test_low_free_space_skips_and_preserves_history(self):
        store.put("profiles", {})
        old = daily.db_safety.before_upgrade(self.db)
        self.schedule.set_enabled(True)
        with patch.object(daily.db_safety.shutil,"disk_usage",return_value=SimpleNamespace(free=1 << 30)):
            self.fire(daily.DAY)
        self.assertEqual(store.history_backups(), [old.name])
        self.assertIn("free space", self.schedule.status()["message"])
        self.assertFalse(list(old.parent.glob("*.tmp")))

    def test_cancel_before_rename_and_marker_errors_never_publish(self):
        store.put("profiles", {})
        self.schedule.set_enabled(True)
        original = daily.db_safety.before_upgrade
        def disable_at_publish(db, *, cancelled, publish):
            def cancel(part, dest):
                self.schedule.set_enabled(False)
                publish(part, dest)
            return original(db, cancelled=cancelled, publish=cancel)
        with patch.object(daily.db_safety, "before_upgrade", side_effect=disable_at_publish):
            self.fire(daily.DAY)
        self.assertEqual(store.history_backups(), [])
        self.schedule.set_enabled(True)
        with patch.object(self.schedule, "_save_time", side_effect=PermissionError("marker locked")):
            self.fire(daily.DAY)
            self.fire(daily.RETRY)
        self.assertEqual(list((self.db.parent / "backups").iterdir()), [])
        self.fire(daily.RETRY)
        self.assertEqual(len(store.history_backups()), 1)

    def test_stop_waits_for_temp_cleanup(self):
        import threading
        store.put("profiles", {})
        self.schedule.set_enabled(True)
        copying = threading.Event()
        done = threading.Event()
        def interrupted(db, *, cancelled, publish):
            path = self.db.parent / "backups" / "pending.tmp"
            path.touch()
            copying.set()
            self.schedule._cancel.wait(5)
            path.unlink()
            done.set()
        with patch.object(daily.db_safety, "before_upgrade", side_effect=interrupted):
            worker = threading.Thread(target=self.fire, args=(daily.DAY,))
            worker.start()
            self.assertTrue(copying.wait(5))
            self.schedule.stop()
            self.assertTrue(done.is_set())
            worker.join(5)
            self.assertFalse(worker.is_alive())
            self.assertEqual(list((self.db.parent / "backups").iterdir()), [])

    def test_clock_changes_and_missed_timer(self):
        store.put("profiles", {})
        self.schedule.set_enabled(True)
        self.now += daily.DAY * 3
        self.assertIn("due now",self.schedule.status()["message"])
        self.fire(0)
        self.assertEqual(len(store.history_backups()),1)
        # A clock correction leaves a future marker on the next launch.
        self.schedule.stop()
        self.now -= daily.DAY * 7
        resumed = daily.BackupSchedule(self.db)
        self.addCleanup(resumed.stop)
        resumed.start()
        self.fire(0)
        self.assertEqual(len(store.history_backups()),2)
        self.assertAlmostEqual(resumed._next, self.now + daily.DAY)
        resumed.stop()
        reopened = daily.BackupSchedule(self.db)
        self.addCleanup(reopened.stop)
        self.now += daily.DAY / 2
        reopened.start()
        self.assertAlmostEqual(reopened._next, self.now + daily.DAY / 2, delta=1)

    def test_failed_start_and_restored_marker(self):
        broken = Mock()
        broken.start.side_effect = RuntimeError("thread error")
        with patch.object(daily.threading, "Timer", return_value=broken):
            with self.assertRaises(RuntimeError):
                self.schedule.set_enabled(True)
        self.assertFalse(self.schedule.marker.exists())
        self.assertIsNone(self.schedule._timer)
        self.schedule.marker.touch()
        self.schedule.set_enabled(True)
        self.assertIsNotNone(self.schedule._timer)
        self.schedule.set_enabled(False)
        self.schedule.marker.touch()
        self.assertTrue(self.schedule.status()["on"])
        self.assertIsNotNone(self.schedule._timer)

    def test_two_owners_only_publish_once(self):
        store.put("profiles", {})
        self.schedule.set_enabled(True)
        first = self.timer.call_args.args[1:]
        other = daily.BackupSchedule(self.db)
        self.addCleanup(other.stop)
        other.start()
        second = self.timer.call_args.args[1:]
        self.now += daily.DAY
        first[0](*first[1])
        second[0](*second[1])
        self.assertEqual(len(store.history_backups()),1)
        self.assertAlmostEqual(other._next, self.now + daily.DAY, delta=1)


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
