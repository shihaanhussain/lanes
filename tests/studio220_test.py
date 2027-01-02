"""Studio consent, arbitration and desktop lifecycle using synthetic data only."""
from contextlib import ExitStack
from datetime import datetime
import os
from pathlib import Path
import runpy
import sys
import tempfile
from threading import Event, Thread
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE))
scratch = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["LANES_HOME"] = scratch.name
os.environ["LANES_DB"] = str(Path(scratch.name) / "profile.db")

import lanes
import rules210
import store
import studio220

MONDAY = datetime(2026, 1, 5, 9)
DEVICE_ID = r"synthetic-device-1"


def processes(*apps):
    return {index: (name, 0, 0) for index, name in enumerate(("System", *apps), 4)}


def event(kind, value):
    return dict(kind=kind, value=value)


def schedule(minute=540, duration=10, days=None):
    return dict(kind="schedule", days=[0] if days is None else days, minute=minute, duration=duration)


def rule(mode="Code", triggers=None, conditions=None, priority=0, enabled=True):
    return dict(name="Synthetic " + mode, mode=mode, enabled=enabled, priority=priority,
                triggers=[event("app", "code.exe")] if triggers is None else triggers,
                conditions=[] if conditions is None else conditions)


class StudioTests(unittest.TestCase):
    def setUp(self):
        for key in (studio220.KEY, studio220.CLOCK_KEY, rules210.KEY):
            store.delete(key)
        self.profiles = {"Code": {"trigger": ["custom.exe"]}, "Music": {"trigger": []}}
        self.snapshot = Mock(return_value=processes())
        self.devices = Mock(return_value=set())
        self.studio = studio220.Studio(read_devices=self.devices)

    def add(self, *args, **kwargs):
        self.studio.save(self.profiles, rule(*args, **kwargs))
        return self.studio.state(self.profiles)["rules"][-1]

    def tick(self, *apps, manual=False, now=MONDAY):
        self.snapshot.return_value = processes(*apps)
        selection, _ = self.studio.match(self.profiles, self.snapshot, manual, now)
        return selection.mode if selection else None

    def test_consent_and_existing_app_baseline(self):
        row = self.add(enabled=False)
        self.assertIsNone(self.tick("code.exe"))
        self.snapshot.assert_not_called()
        self.devices.assert_not_called()
        self.studio.save(self.profiles, rule(), row["id"], row["revision"])
        self.assertIsNone(self.tick("CODE.EXE"))
        self.assertIsNone(self.tick())
        self.assertEqual(self.tick("CODE.EXE", "code.exe"), "Code")
        self.assertEqual(self.tick("code.exe"), "Code")
        self.assertIsNone(self.tick())

    def test_priorities_hold_ties_and_never_queue_blocked_triggers(self):
        self.add()
        self.add("Music", triggers=[event("app", "music.exe")], priority=10)
        self.add("Code", triggers=[event("app", "alternate.exe")], priority=10)
        self.assertIsNone(self.tick())
        self.assertEqual(self.tick("code.exe"), "Code")
        self.assertEqual(self.tick("code.exe", "music.exe", "alternate.exe"), "Music")
        self.assertIsNone(self.tick("code.exe", "alternate.exe"))
        self.assertIsNone(self.tick("code.exe", "music.exe", manual=True))
        self.assertIsNone(self.tick("code.exe", "music.exe"))
        self.assertIsNone(self.tick("code.exe"))
        self.assertEqual(self.tick("code.exe", "music.exe"), "Music")

    def test_alternative_trigger_conditions_and_failed_app_read(self):
        self.add(triggers=[event("app", "code.exe"), event("app", "other.exe")],
                 conditions=[event("app", "helper.exe"), event("app_closed", "block.exe")])
        self.assertIsNone(self.tick())
        self.assertIsNone(self.tick("code.exe"))
        self.assertIsNone(self.tick("code.exe", "helper.exe"))
        self.assertEqual(self.tick("code.exe", "other.exe", "helper.exe"), "Code")
        self.assertIsNone(self.tick("code.exe", "other.exe", "helper.exe", "block.exe"))
        self.assertIsNone(self.tick("other.exe", "helper.exe"))
        self.assertIsNone(self.tick("helper.exe"))
        self.assertEqual(self.tick("helper.exe", "other.exe"), "Code")
        with patch.object(self.snapshot, "side_effect", OSError):
            self.assertIsNone(self.studio.match(self.profiles, self.snapshot)[0])
        self.assertIsNone(self.tick("helper.exe", "other.exe"))

    def test_schedule_overnight_clock_rollback_restart_and_restore(self):
        clock = self.enterContext(patch.object(studio220, "monotonic", return_value=100))
        self.add("Music", triggers=[schedule(1439, 2)])
        start = MONDAY.replace(hour=23, minute=59)
        before = start.replace(minute=58)
        after = datetime(2026, 1, 6)
        backup = store.backup(Path(scratch.name) / "before-studio-schedule.db")
        self.assertIsNone(self.tick(now=before))
        self.assertEqual(self.tick(now=start), "Music")
        clock.return_value += 60
        self.assertEqual(self.tick(now=after), "Music")
        clock.return_value += 60
        self.assertIsNone(self.tick(now=after.replace(minute=1)))
        self.assertIsNone(self.tick(now=start))
        store.restore(backup)
        self.studio = studio220.Studio()
        self.assertIsNone(self.tick(now=before))
        self.assertIsNone(self.tick(now=start))
        self.assertIsNone(self.tick(now=after))
        self.snapshot.assert_not_called()

    def test_schedule_skips_missed_start_and_manual_mode(self):
        self.add(triggers=[schedule(days=[0, 1])])
        self.assertIsNone(self.tick(now=MONDAY.replace(hour=8)))
        self.assertIsNone(self.tick(now=MONDAY.replace(minute=1)))
        tomorrow = MONDAY.replace(day=6)
        self.assertIsNone(self.tick(now=tomorrow, manual=True))
        self.assertIsNone(self.tick(now=tomorrow))
        self.assertIsNone(self.tick(now=tomorrow.replace(minute=1)))

    def test_start_minute_transient_ledger_error_and_uncertain_commit(self):
        before = MONDAY.replace(hour=8, minute=59)
        for failure in ("read", "write", "uncertain", "manual", "expired", "persistent", "slow_retry"):
            with self.subTest(failure=failure):
                store.delete(studio220.CLOCK_KEY)
                store.delete(studio220.KEY)
                self.studio = studio220.Studio()
                self.add(triggers=[schedule()])
                self.assertIsNone(self.tick(now=before))
                read, write = rules210.saved_setting, store.put
                clock = Mock(return_value=10.)
                attempts = []

                def get(key):
                    if failure == "read" and not attempts:
                        attempts.append(key)
                        raise studio220.DatabaseError("busy")
                    return read(key)

                def put(key, value):
                    attempts.append(key)
                    if len(attempts) == 1 or failure == "persistent":
                        if failure == "uncertain":
                            write(key, value)
                        if failure == "expired":
                            clock.return_value += .2
                        raise OSError("transient")
                    if failure == "slow_retry":
                        clock.return_value += 2
                    write(key, value)

                start = MONDAY.replace(second=59, microsecond=950000) if failure == "expired" else MONDAY
                with patch.object(rules210, "saved_setting", side_effect=get), patch.object(store, "put", side_effect=put), \
                        patch.object(studio220, "monotonic", clock):
                    expected = "Code" if failure in ("read", "write") else None
                    self.assertEqual(self.tick(now=start, manual=failure == "manual"), expected)
                    self.assertEqual(len(attempts), 1 if failure in ("expired", "uncertain") else 2)
                if failure not in ("expired", "persistent"):
                    stamp = MONDAY.toordinal() * 1440 + 540
                    self.assertEqual(read(studio220.CLOCK_KEY), [stamp])
                self.assertIsNone(self.tick(now=start, manual=True))
                self.assertIsNone(self.tick(now=before))
                self.assertIsNone(self.tick(now=MONDAY))

    def test_stalled_ledger_rebaselines_inputs_and_cannot_poison_legacy_cache(self):
        from functools import cache
        before = MONDAY.replace(hour=8, minute=59)
        provider = SimpleNamespace(choices=lambda: [dict(id=DEVICE_ID, label="Synthetic dock")])
        with patch.dict(sys.modules, device_events220=provider):
            self.add(triggers=[schedule(), event("app", "code.exe"), event("device", DEVICE_ID)])
        self.assertIsNone(self.tick(now=before))
        clock = Mock(return_value=100.)
        write = store.put
        self.devices.return_value = {DEVICE_ID}

        def stall(key, value):
            write(key, value)
            clock.return_value += 14.9

        @cache
        def snapshot():
            return processes("code.exe", "legacy.exe") if clock.return_value == 100 else processes("code.exe")

        with patch.object(store, "put", side_effect=stall), patch.object(studio220, "monotonic", clock):
            self.assertIsNone(self.studio.match(self.profiles, snapshot, now=MONDAY)[0])
            self.assertNotIn("legacy.exe", rules210.process_names(snapshot()))
            self.assertIsNone(self.tick("code.exe"))
            self.assertIsNone(self.tick())
            self.assertEqual(self.tick("code.exe"), "Code")

    def test_stalled_clock_read_never_starts_second_io(self):
        self.add(triggers=[schedule()])
        self.tick(now=MONDAY.replace(hour=8, minute=59))
        clock = Mock(return_value=100.)
        def stall(key):
            clock.return_value += 14.9
            return []
        with patch.object(rules210, "saved_setting", side_effect=stall), patch.object(store, "put") as write, \
                patch.object(studio220, "monotonic", clock):
            self.assertIsNone(self.tick())
            write.assert_not_called()

    def test_failed_read_after_ambiguous_commit_does_not_duplicate_minutes(self):
        self.add(triggers=[schedule(), schedule(541)])
        self.tick(now=MONDAY.replace(hour=8, minute=59))
        write = store.put
        def uncertain(key, value):
            write(key, value)
            raise OSError
        with patch.object(store, "put", side_effect=uncertain), \
                patch.object(rules210, "saved_setting", side_effect=[[], OSError()]):
            self.assertIsNone(self.tick())
        self.assertEqual(self.tick(now=MONDAY.replace(minute=1)), "Code")
        stamp = MONDAY.toordinal() * 1440 + 540
        self.assertEqual(rules210.saved_setting(studio220.CLOCK_KEY), [stamp, stamp + 1])

    def test_sqlite_ledger_busy_wait_bounded_and_restored(self):
        self.add(triggers=[schedule()])
        self.tick(now=MONDAY.replace(hour=8, minute=59))
        waits = []
        write = store.put
        def observed(key, value):
            with store._db() as db:
                waits.append(db.execute("PRAGMA busy_timeout").fetchone()[0])
            write(key, value)
        with store.one(), patch.object(store, "put", side_effect=observed):
            with store._db() as db:
                db.execute("PRAGMA busy_timeout=5025")
            self.assertEqual(self.tick(), "Code")
            with store._db() as db:
                self.assertEqual(db.execute("PRAGMA busy_timeout").fetchone()[0], 5025)
        self.assertEqual(len(waits), 1)
        self.assertLessEqual(waits[0], 100)

    def test_concurrent_write_in_temporary_profile_does_not_block_activation(self):
        import sqlite3
        import time
        from contextlib import closing
        self.add(triggers=[schedule()])
        self.tick(now=MONDAY.replace(hour=8, minute=59))
        with closing(sqlite3.connect(store.DB)) as writer:
            writer.execute("BEGIN IMMEDIATE")
            start = time.monotonic()
            self.assertIsNone(self.tick())
            elapsed = time.monotonic() - start
            writer.rollback()
        self.assertLess(elapsed, 1.5)
        self.assertIsNone(self.tick())
        self.assertIsNone(self.tick(now=MONDAY.replace(hour=8, minute=59)))
        self.assertIsNone(self.tick())

    def test_schedule_restart_baseline_cannot_repeat_in_clock_fold(self):
        self.add(triggers=[schedule()])
        self.assertIsNone(self.tick())
        self.studio = studio220.Studio()
        self.assertIsNone(self.tick(now=MONDAY.replace(hour=8, minute=59)))
        self.assertIsNone(self.tick())

    def test_slow_commit_across_minute_boundary_never_launches_late(self):
        self.add(triggers=[schedule()])
        self.assertIsNone(self.tick(now=MONDAY.replace(hour=8, minute=59)))
        write = store.put
        clock = Mock(return_value=10.)
        def delayed(key, value):
            write(key, value)
            clock.return_value += .25
        with patch.object(store, "put", side_effect=delayed), patch.object(studio220, "monotonic", clock):
            self.assertIsNone(self.tick(now=MONDAY.replace(second=59, microsecond=900000)))

    def test_device_failure_baseline_and_restore_settle(self):
        provider = SimpleNamespace(choices=lambda: [dict(id=DEVICE_ID, label="Synthetic dock")])
        with patch.dict(sys.modules, device_events220=provider):
            self.add(triggers=[event("device", DEVICE_ID)])
        with patch.object(studio220, "monotonic", return_value=100) as clock:
            self.assertIsNone(self.tick())
            self.devices.return_value = {DEVICE_ID}
            self.assertEqual(self.tick(), "Code")
            self.assertEqual(self.tick(), "Code")
            self.studio.mode_changed()
            self.devices.return_value = None  # provider failure, not a disconnect
            self.assertIsNone(self.tick())
            self.studio.mode_changed()
            self.devices.return_value = set()
            self.assertIsNone(self.tick())
            self.devices.return_value = {DEVICE_ID}
            self.assertIsNone(self.tick())
            clock.return_value += studio220.DEVICE_SETTLE + 1
            self.assertIsNone(self.tick())
            self.devices.return_value = set()
            self.assertIsNone(self.tick())
            self.devices.return_value = {DEVICE_ID}
            self.assertEqual(self.tick(), "Code")
        self.snapshot.assert_not_called()

    def test_optional_adapter_failure_and_single_pending_read(self):
        with patch.dict(sys.modules, device_events220=None):
            self.assertEqual(studio220.device_choices(), [])
            with self.assertRaises(ImportError):
                studio220.device_snapshot()
        release = Event()
        started = Event()

        def snapshot():
            started.set()
            release.wait(3)
            raise OSError

        workers = []

        def worker(*args, **kwargs):
            thread = Thread(*args, **kwargs)
            workers.append(thread)
            return thread

        reader = studio220.DeviceReader(snapshot)
        with patch.object(studio220, "Thread", side_effect=worker):
            try:
                self.assertIsNone(reader.sample())
                self.assertTrue(started.wait(1))
                self.assertIsNone(reader.sample())
                self.assertEqual(len(workers), 1)
            finally:
                release.set()
                for thread in workers:
                    thread.join(3)
                    self.assertFalse(thread.is_alive())
        self.assertIsNone(reader._sample[1])

    def test_validation_revisions_and_consent_survive_restore(self):
        for bad in (
            rule(mode="Missing"), rule(priority=True), rule(priority=101),
            rule(triggers=[event("app", "url:x.exe")]), rule(triggers=[event("device", "unknown")]),
            rule(triggers=[schedule(days=[True])]), rule(triggers=[schedule(duration=1441)]),
            rule(triggers=[event("app", "x.exe")] * 9), dict(rule(), command="run"),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.studio.save(self.profiles, bad)
        row = self.add()
        backup = store.backup(Path(scratch.name) / "studio-consent.db")
        self.studio.save(self.profiles, rule(enabled=False), row["id"], row["revision"])
        with self.assertRaises(ValueError):
            self.studio.remove(row["id"], row["revision"])
        store.restore(backup)
        self.assertFalse(studio220.Studio().enabled())
        latest = self.studio.state(self.profiles)["rules"][0]
        self.studio.remove(latest["id"], latest["revision"])
        store.restore(backup)
        self.assertEqual(studio220.Studio().state(self.profiles)["rules"], [])

    def test_existing_automation_moves_once_and_never_bypasses_conditions(self):
        api = runpy.run_path(str(SOURCE / "lanes_app.pyw"))["API"]
        with patch.object(lanes, "profiles", return_value=self.profiles):
            api.rules210_save("code.exe", "Code", True)
            old, = api.studio220_state()["legacy"]
            state = api.studio220_extend(old["exe"], old["mode"], old["enabled"])
            self.assertFalse(state["legacy"])
            self.assertFalse(rules210.Rules().enabled())
            draft, = state["rules"]
            self.assertFalse(draft["enabled"])
            self.assertIn("error", api.studio220_extend("code.exe", "Code", True))
            self.assertNotIn("error", api.studio220_save(rule(conditions=[event("app", "helper.exe")]),
                                                        draft["id"], draft["revision"]))
            self.studio = api._studio220
            self.assertIsNone(self.tick())
            self.assertIsNone(self.tick("code.exe"))
            self.assertIsNone(self.tick())
            self.assertEqual(self.tick("code.exe", "helper.exe"), "Code")

    def test_fold_distinct_schedule_and_elapsed_time(self):
        self.add(triggers=[schedule(540, 10), schedule(510, 10)])
        with patch.object(studio220, "monotonic", return_value=100) as clock:
            self.tick(now=MONDAY.replace(hour=8, minute=59))
            self.assertEqual(self.tick(), "Code")
            clock.return_value += 60
            self.assertEqual(self.tick(now=MONDAY.replace(hour=10, minute=1)), "Code")
            clock.return_value += 540
            self.assertIsNone(self.tick(now=MONDAY.replace(hour=8)))
            self.studio = studio220.Studio()
            self.tick(now=MONDAY.replace(hour=8))
            self.assertEqual(self.tick(now=MONDAY.replace(hour=8, minute=30)), "Code")
            clock.return_value += 601
            self.assertIsNone(self.tick())

    def test_empty_process_snapshot_and_malformed_utf8(self):
        self.add(triggers=[schedule()], conditions=[event("app_closed", "editor.exe")])
        self.studio.match(self.profiles, dict, now=MONDAY.replace(hour=8))
        self.assertEqual(self.studio.match(self.profiles, dict, now=MONDAY)[0].mode, "Code")
        with store._db() as db:
            db.execute("UPDATE settings SET value=CAST(x'80' AS TEXT) WHERE key=?", (studio220.KEY,))
        self.assertFalse(studio220.Studio().enabled())

    def test_removed_mode_requires_new_consent(self):
        old = self.add()
        self.studio.disable_mode("Code")
        self.assertFalse(studio220.Studio().enabled())
        with self.assertRaises(ValueError):
            self.studio.save(self.profiles, rule(), old["id"], old["revision"])

    def test_late_reconnect_and_large_inventory(self):
        provider = SimpleNamespace(choices=lambda: [dict(id=str(i), label=str(i)) for i in range(513)])
        with patch.dict(sys.modules, device_events220=provider):
            self.add(triggers=[event("device", "512")])
        with patch.object(studio220, "monotonic", return_value=100) as clock:
            self.tick()
            self.devices.return_value = {"512"}
            self.assertEqual(self.tick(), "Code")
            self.studio.mode_changed()
            self.devices.return_value = set()
            self.assertIsNone(self.tick())
            self.studio.mode_changed()
            self.studio.clear()
            clock.return_value += 9
            self.tick()
            clock.return_value += 2
            self.devices.return_value = {"512"}
            self.assertIsNone(self.tick())
            self.devices.return_value = set()
            self.tick()
            self.devices.return_value = {"512"}
            self.assertEqual(self.tick(), "Code")

    def test_reader_timeout_reset_and_stale_sample(self):
        blocked, done = Event(), Event()
        def read():
            if not blocked.is_set():
                blocked.set()
                done.wait(2)
                return {"old"}
            return {str(i) for i in range(513)}
        reader = studio220.DeviceReader(read)
        with patch.object(studio220, "monotonic", return_value=100) as clock:
            try:
                reader.sample()
                self.assertTrue(blocked.wait(1))
                reader.clear()
                reader.sample()
                for _ in range(100):
                    if reader._sample[1] is not None:
                        break
                    done.wait(.005)
                self.assertEqual(len(reader._sample[1]), 513)
                clock.return_value = 102
                reader.sample()
                self.assertEqual(reader.last_started, 100)
            finally:
                done.set()

    def test_validation_choices_retry_after_timeout(self):
        release = Event()
        def wait():
            release.wait(2)
            return []
        try:
            with patch.object(studio220, "CHOICE_TIMEOUT", .05), patch.object(
                    studio220, "_device_choices", side_effect=wait) as choices:
                self.assertEqual(studio220.device_choices(), [])
                choices.side_effect = lambda: [{"id": "ok"}]
                self.assertEqual(studio220.device_choices(), [{"id": "ok"}])
        finally:
            release.set()

    def test_sample_from_before_settle_cannot_become_baseline(self):
        with patch.object(studio220, "device_choices", return_value=[{"id": DEVICE_ID}]):
            self.add(triggers=[event("device", DEVICE_ID)])
        self.studio._read_devices = None
        reader = self.studio._reader
        with patch.object(reader, "sample", return_value=set()) as read:
            self.studio._device_resume = 108
            reader.last_started = 107.5
            self.tick()
            self.assertIsNone(self.studio._devices)
            reader.last_started = 109
            read.return_value = {DEVICE_ID}
            self.assertIsNone(self.tick())
            self.assertEqual(self.studio._devices, {DEVICE_ID})

    def test_desktop_bridge_and_correct_mode_lifecycle(self):
        api = runpy.run_path(str(SOURCE / "lanes_app.pyw"))["API"]
        provider = SimpleNamespace(choices=lambda: [
            dict(id=DEVICE_ID, label="Synthetic dock"), dict(id=DEVICE_ID, label="Duplicate"),
            dict(id=True, label="Invalid"),
        ])
        with patch.dict(sys.modules, device_events220=provider), patch.object(lanes, "profiles", return_value=self.profiles):
            self.assertNotIn("device_choices220", type(api).__dict__)
            self.assertEqual(studio220.device_choices(), [dict(id=DEVICE_ID, label="Synthetic dock")])
            self.assertFalse(api.studio220_state()["running"])
            self.assertIn("error", api.studio220_save(rule(mode="Unknown")))
            self.assertTrue(api.studio220_save(rule())["rules"][0]["enabled"])

        frames = iter([(None, ()), (None, ("code.exe",)), ("Music", ("code.exe",)),
                       (None, ("code.exe",)), (None, ()), (None, ("code.exe",))])
        stop, windows = Mock(), Mock()
        windows.undo.return_value = []
        windows.without.side_effect = lambda profile, _: profile

        def advance():
            try:
                active, apps = next(frames)
            except StopIteration:
                return True
            lanes.ACTIVE = active
            self.snapshot.return_value = processes(*apps)
            return False

        stop.is_set.side_effect = advance
        vm = SimpleNamespace(available=2 * lanes.GB, used=lanes.GB)
        with ExitStack() as patches:
            for name, replacement in dict(
                ACTIVE=None, STOP=stop, FOCUS=Mock(is_set=lambda: False), tweaks=windows,
                profiles=lambda: self.profiles, by_name=dict, _rules210_snapshot=self.snapshot,
                load=lambda *_: {}, save=Mock(), keep_watched=Mock(), mode_changed=Mock(), _retry_mouse=Mock(),
                pause=Mock(return_value={}), resume=Mock(return_value=[]), named_pids=Mock(return_value=set()),
                raise_priorities=Mock(), restore_priority=Mock(), game_mouse=Mock(return_value=None),
                mouse=Mock(), gpu_now=Mock(return_value=None), front_pid=Mock(return_value=None),
                track_heat=Mock(), queue_read=list, log=Mock(),
            ).items():
                patches.enter_context(patch.object(lanes, name, replacement))
            patches.enter_context(patch.object(lanes.psutil, "virtual_memory", return_value=vm))
            patches.enter_context(patch.object(lanes.psutil, "cpu_percent", return_value=0))
            lanes.loop([], set(), {}, {}, api._rules210, api._studio220)
            self.assertEqual(lanes.mode_changed.call_args_list, [call(None, "Code"), call("Code", "Music"),
                                                                call("Music", None), call(None, "Code")])
            lanes.log.assert_not_called()
            self.assertEqual(windows.apply.call_count, 3)
            self.assertEqual(windows.undo.call_count, 3)
            # A scheduled/device selection carries no app. Retain Gaming targets.
            self.profiles["Gaming"] = {"trigger": ["game.exe"], "measure": True}
            frames = iter([(None, ("game.exe",))])
            selection = studio220.Selection("scheduled", "Gaming", None)
            api._studio220._selected = selection
            windows.fps_start.return_value = None
            windows.fps_stop.return_value = {}
            with patch.object(api._studio220, "match", return_value=(selection, None)), \
                    patch.object(lanes, "by_name", return_value={"game.exe": [10]}), \
                    patch("graphics_pref.match", return_value=None) as match:
                lanes.loop([], set(), {}, {}, api._rules210, api._studio220)
                match.assert_called_once_with({"game.exe": [10]}, None, None)
                windows.fps_start.assert_called_once_with("game.exe")
            lanes.log.assert_not_called()


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
