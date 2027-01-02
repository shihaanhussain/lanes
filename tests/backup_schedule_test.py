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

    def test_unconfirmed_schedule_does_not_start_rechecks(self):
        with patch.object(self.schedule, "_saved_time", side_effect=PermissionError("locked")):
            self.schedule.start()
            self.timer.assert_not_called()
        self.schedule._save_time(self.now, b"malformed")
        self.schedule.start()
        self.timer.assert_not_called()

    def test_locked_marker_at_start_recovers_without_opening_settings(self):
        store.put("profiles", {"Test": {}})
        import file_power as fp
        previous = self.now - 2 * daily.DAY
        reservation = f"{previous}|lanes-20261231-120000-fixture.db|0|0".encode("ascii")
        self.schedule._save_time(self.now, reservation)
        with fp._file_stream(self.schedule.marker, fp._READ, 0, fp._OPEN_EXISTING, "rb"):
            with self.assertRaises(PermissionError):
                self.schedule._saved_time()
            self.schedule.start()
            self.assertIsNotNone(self.schedule._timer)
            self.fire(daily.RECHECK)
            self.assertEqual(store.history_backups(), [])
        self.fire(daily.RECHECK)
        self.assertEqual(len(store.history_backups()), 1)
        self.assertAlmostEqual(self.schedule._next, self.now + daily.DAY, delta=1)

    def test_locked_marker_after_sleep_rechecks_opt_in(self):
        store.put("profiles", {})
        self.schedule.set_enabled(True)
        with patch.object(self.schedule, "_saved_time", side_effect=PermissionError("locked")):
            self.fire(3 * daily.DAY)
        self.assertIsNotNone(self.schedule._timer)
        self.schedule.marker.unlink()  # Another owner disabled it.
        self.fire(daily.RECHECK)
        self.assertIsNone(self.schedule._timer)
        self.assertEqual(store.history_backups(), [])

    def test_marker_read_error_preserves_retry_backoff(self):
        store.put("profiles", {})
        self.schedule.set_enabled(True)
        with patch.object(self.schedule, "_snapshot", side_effect=OSError("no space")):
            self.fire(daily.DAY)
        due = self.now + daily.RETRY
        with patch.object(self.schedule, "_saved_time", side_effect=PermissionError("locked")):
            self.fire(daily.RECHECK)
        self.assertEqual(self.schedule._next, due)
        self.fire(daily.RECHECK)
        self.assertEqual(store.history_backups(), [])
        self.fire(due - self.now)
        self.assertEqual(len(store.history_backups()), 1)

    def test_unexpected_snapshot_failure_does_not_leave_saving_forever(self):
        store.put("profiles", {})
        self.schedule.set_enabled(True)
        with patch.object(self.schedule, "_snapshot", side_effect=RuntimeError("worker failed")):
            self.fire(daily.DAY)
        self.assertIn("Next attempt", self.schedule.status()["message"])
        self.fire(daily.RETRY)
        self.assertEqual(len(store.history_backups()), 1)

    def test_unhandled_worker_error_reports_failure_and_retries_once(self):
        store.put("profiles", {})
        self.schedule.set_enabled(True)
        stale = self.schedule._cancel
        with patch.object(self.schedule, "_snapshot", side_effect=TypeError("bad result")):
            with self.assertRaisesRegex(TypeError, "bad result"):
                self.fire(daily.DAY)
        self.assertFalse(self.schedule._workers)
        self.assertIn("Next attempt", self.schedule.status()["message"])
        self.assertEqual(self.schedule._next, self.now + daily.RETRY)
        self.assertTrue(stale.is_set())
        self.schedule._run(stale)
        self.assertEqual(store.history_backups(), [])
        self.fire(daily.RETRY)
        self.assertEqual(len(store.history_backups()), 1)
        self.assertFalse(self.schedule._failed)

    def test_failed_old_worker_cannot_replace_reenabled_schedule(self):
        store.put("profiles", {})
        self.schedule.set_enabled(True)
        old = self.schedule._cancel

        def replace(cancel, expected):
            self.schedule.set_enabled(False)
            self.assertTrue(cancel.is_set())
            self.schedule.set_enabled(True)
            raise TypeError("old worker")

        with patch.object(self.schedule, "_snapshot", side_effect=replace):
            with self.assertRaisesRegex(TypeError, "old worker"):
                self.fire(daily.DAY)
        self.schedule._run(old)
        self.assertFalse(self.schedule._workers)
        self.assertFalse(self.schedule._failed)
        self.assertEqual(self.timer.call_count, 2)
        self.assertEqual(self.schedule._next, self.now + daily.DAY)
        self.assertEqual(store.history_backups(), [])
        self.fire(daily.DAY)
        self.assertEqual(len(store.history_backups()), 1)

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
            def cancel(part, dest, identity):
                self.schedule.set_enabled(False)
                publish(part, dest, identity)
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

    def test_interruption_before_publish_retries_due_time(self):
        store.put("profiles", {})
        self.schedule.set_enabled(True)
        original = self.schedule._saved_time()
        with patch("file_power._publish_recovery", side_effect=SystemExit("interrupted")):
            with self.assertRaises(SystemExit):
                self.fire(daily.DAY)
        self.schedule.stop()
        self.assertEqual(store.history_backups(), [])
        restarted = daily.BackupSchedule(self.db)
        self.addCleanup(restarted.stop)
        self.assertEqual(restarted._saved_time(), original)
        restarted.start()
        self.fire(0)
        self.assertEqual(len(store.history_backups()), 1)
        self.assertEqual(restarted.marker.stat().st_size, 0)

    def test_interruption_after_publish_does_not_duplicate(self):
        store.put("profiles", {})
        self.schedule.set_enabled(True)
        original = self.schedule._save_time
        def interrupt(when, reservation=b""):
            if not reservation:
                raise SystemExit("interrupted")
            original(when, reservation)
        with patch.object(self.schedule, "_save_time", side_effect=interrupt):
            with self.assertRaises(SystemExit):
                self.fire(daily.DAY)
        self.schedule.stop()
        names = store.history_backups()
        self.assertEqual(len(names), 1)
        restarted = daily.BackupSchedule(self.db)
        self.addCleanup(restarted.stop)
        restarted.start()
        self.assertAlmostEqual(restarted._next, self.now + daily.DAY, delta=1)
        self.fire(daily.RECHECK)
        self.assertEqual(store.history_backups(), names)

    def test_wrong_file_at_reserved_name_does_not_count(self):
        store.put("profiles", {})
        self.schedule.set_enabled(True)
        backup = daily.db_safety.before_upgrade(self.db)
        expected = self.schedule._saved_time()
        self.now += daily.DAY
        self.schedule._save_time(self.now, f"{expected}|{backup.name}|0|0".encode("ascii"))
        self.assertEqual(self.schedule._saved_time(), expected)
        self.schedule.start()
        self.fire(0)
        self.assertEqual(len(store.history_backups()), 2)
        self.assertTrue(backup.is_file())

    def test_malformed_reservation_is_not_followed(self):
        store.put("profiles", {})
        self.schedule._save_time(self.now, b"1|../untrusted.db|1|2")
        self.assertFalse(self.schedule.status()["available"])
        self.timer.assert_not_called()

    def test_rename_failure_retries_and_final_marker_error_is_safe(self):
        store.put("profiles", {})
        self.schedule.set_enabled(True)
        with patch("file_power._publish_recovery", return_value=False):
            self.fire(daily.DAY)
        self.assertEqual(store.history_backups(), [])
        self.assertIn("Next attempt", self.schedule.status()["message"])
        original = self.schedule._save_time
        def blocked(when, reservation=b""):
            if not reservation:
                raise PermissionError("locked")
            original(when, reservation)
        with patch.object(self.schedule, "_save_time", side_effect=blocked):
            self.fire(daily.RETRY)
        self.assertEqual(len(store.history_backups()), 1)
        self.assertAlmostEqual(self.schedule._saved_time(), self.now, delta=1)
        self.assertIn("Next backup", self.schedule.status()["message"])

    def test_stage_is_pinned_during_reservation(self):
        store.put("profiles", {})
        self.schedule.set_enabled(True)
        original = self.schedule._save_time
        attempts = []
        def swap(when, reservation=b""):
            original(when, reservation)
            if reservation:
                stage, = (self.db.parent / "backups").glob("lanes-*.tmp")
                with self.assertRaises(PermissionError):
                    stage.rename(stage.with_suffix(".moved"))
                with self.assertRaises(PermissionError):
                    stage.write_bytes(b"replacement")
                attempts.append(stage)
        with patch.object(self.schedule, "_save_time", side_effect=swap):
            self.fire(daily.DAY)
        self.assertEqual(len(attempts), 1)
        self.assertEqual(len(store.history_backups()), 1)
        self.assertFalse(attempts[0].exists())

    def test_swap_before_pin_neither_publishes_nor_removes_replacement(self):
        store.put("profiles", {})
        self.schedule.set_enabled(True)
        original = daily.db_safety.before_upgrade
        def swap_before_pin(db, *, cancelled, publish):
            def swap(part, dest, identity):
                part.rename(part.with_suffix(".moved"))
                part.write_bytes(b"unrelated")
                publish(part, dest, identity)
            return original(db, cancelled=cancelled, publish=swap)
        with patch.object(daily.db_safety, "before_upgrade", side_effect=swap_before_pin):
            self.fire(daily.DAY)
        self.assertEqual(store.history_backups(), [])
        stage, = (self.db.parent / "backups").glob("lanes-*.tmp")
        self.assertEqual(stage.read_bytes(), b"unrelated")
        self.assertIn("Next attempt", self.schedule.status()["message"])

    def test_validation_reads_disk_instead_of_cached_pages(self):
        store.put("profiles", {})
        self.schedule.set_enabled(True)
        digest = daily.db_safety.snapshot_digest
        def damage(stream, check):
            if isinstance(stream.name, str):
                with open(stream.name, "r+b") as f:
                    f.write(b"damage")
            return digest(stream, check)
        with patch.object(daily.db_safety, "snapshot_digest", side_effect=damage) as hook:
            self.fire(daily.DAY)
        self.assertEqual(store.history_backups(), [])
        hook.assert_called_once()
        self.assertIn("Next attempt", self.schedule.status()["message"])

    def test_same_file_edit_before_pin_aborts_publication(self):
        store.put("profiles", {})
        self.schedule.set_enabled(True)
        original = daily.db_safety.before_upgrade
        def edit_before_pin(db, *, cancelled, publish):
            def edit(part, dest, proof):
                before = part.stat()
                with part.open("r+b") as stream:
                    stream.write(b"broken")
                os.utime(part, ns=(before.st_atime_ns, before.st_mtime_ns))
                publish(part, dest, proof)
            return original(db, cancelled=cancelled, publish=edit)
        with patch.object(daily.db_safety, "before_upgrade", side_effect=edit_before_pin):
            self.fire(daily.DAY)
        self.assertEqual(store.history_backups(), [])
        self.assertIn("Next attempt", self.schedule.status()["message"])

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
