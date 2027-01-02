"""Test delayed launches using synthetic entries, clocks, process lists and a fake launcher."""
from contextlib import contextmanager
import importlib.util
import os
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from threading import Barrier, Thread

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
assert os.environ.get("LANES_HOME") and Path(os.environ["LANES_HOME"]) != Path.home() / ".lanes"
import startup_launch as launch

KEY = "HKCU|Run|Notes"
PATH = r"C:\Apps\Notes.exe"


class LaunchTests(unittest.TestCase):
    def setUp(self):
        self.row = dict(id=KEY, name="Notes", command=PATH, where="You", admin=False, locked=False, on=False)
        self.rows = [self.row]
        self.stamp = [1, 0, 4, 100, 1500, "d" * 64]
        self.pinned = False
        launch.store.delete(launch.KEY)
        launch.store.delete(launch._SIGNIN_KEY)
        self.sign_in = patch.object(launch, "_sign_in", return_value=(1, 1000)).start()
        self.binary = patch.object(launch, "_binary", return_value=True).start()
        launch._stop.clear()
        launch._outcome.clear()
        launch._started = False
        launch._link = None
        self.state = patch.object(launch, "_state", return_value="Disabled").start()
        self.addCleanup(patch.stopall)
        patch.object(launch.startup, "apps", side_effect=lambda: [dict(r) for r in self.rows]).start()
        patch.object(launch.workspace210, "_checked_exe", self.check_exe).start()
        self.open = patch.object(launch.workspace210, "_start", side_effect=self.start).start()
        self.running = patch.object(launch.lanes, "by_name", return_value={"other.exe": [12]}).start()
        self.allowed = patch.object(launch, "_allowed", return_value=True).start()
        self.clock = patch.object(launch.time, "monotonic", return_value=130).start()
        self.thread = patch.object(launch.threading, "Thread").start()

    @contextmanager
    def check_exe(self, path):
        self.assertEqual(path, PATH)
        self.pinned = True
        try:
            yield Path(path), self.stamp.copy()
        finally:
            self.pinned = False

    def start(self, path):
        self.assertTrue(self.pinned)
        self.assertEqual(path, Path(PATH))

    def save(self):
        row = launch.listing()[0]
        token = launch.prepare(KEY, 30, row["delay_token"])
        self.assertTrue(launch.configure(KEY, 30, token))
        self.assertEqual(launch.listing()[0]["delay"], 30)
        return launch._saved()[KEY]

    def test_unknown_process_requires_complete_independent_readback(self):
        old = self.save()
        self.running.return_value = {"": [432], "other.exe": [12]}
        with patch.object(launch, "_snapshot_names") as snapshot:
            for incomplete in ({}, {432: ""}, {431: "Secure System"}):
                snapshot.return_value = incomplete
                self.assertIn("Skipped", launch._due(KEY, old, 100))
            snapshot.return_value = {432: "Secure System", 515: "NOTES.EXE"}
            self.assertEqual(launch._due(KEY, old, 100), "Already running")
            snapshot.return_value = {432: "Secure System"}
            self.running.return_value = {"": [432], "notes.exe": [15]}
            self.assertEqual(launch._due(KEY, old, 100), "Already running")
            self.open.assert_not_called()
            self.running.return_value = {"": [432]}
            self.assertEqual(launch._due(KEY, old, 100), "Started")
            self.open.assert_called_once()

    def test_due_inside_lock_once(self):
        self.assertIn(launch.KEY, launch.store.KEEP_ON_RESTORE)
        old = self.save()
        with patch.object(launch, "shortcut_ready", return_value=True):
            launch.boot(Path("Lanes.lnk"))
            launch.boot(Path("Lanes.lnk"))
            self.thread.assert_called_once()
            with patch.object(launch._stop, "wait", return_value=False):
                launch._run({KEY: old}, 100)
        self.open.assert_called_once()
        self.assertEqual(launch.listing()[0]["delay_status"], "Started")

    def test_no_background_when_off_or_elevated(self):
        launch.boot(None)
        self.thread.assert_not_called()
        launch._started = False
        launch._link = None
        self.state = patch.object(launch, "_state", return_value="Disabled").start()
        old = self.save()
        self.allowed.return_value = False
        launch.boot(None)
        self.thread.assert_not_called()
        self.assertEqual(launch._due(KEY, old, 100), "Cancelled")
        self.open.assert_not_called()

    def test_review_and_cancel(self):
        token = launch.listing()[0]["delay_token"]
        self.row["on"] = True
        with self.assertRaises(ValueError):
            launch.configure(KEY, 30, token)
        with self.assertRaises(ValueError):
            launch.configure(KEY, 30, launch.listing()[0]["delay_token"])
        self.row["on"] = False
        old = self.save()
        self.rows.clear()
        missing = launch.listing()[0]
        self.assertTrue(missing["missing"])
        launch.configure(KEY, 0, missing["delay_token"])
        self.assertEqual(launch._due(KEY, old, 100), "Cancelled")
        self.open.assert_not_called()

    def test_skip_changed_file_duplicate_and_late(self):
        old = self.save()
        self.running.return_value = {"NOTES.EXE": [12]}
        self.assertEqual(launch._due(KEY, old, 100), "Already running")
        self.running.return_value = {"other.exe": [12]}
        self.stamp[-1] = "e" * 64
        self.assertIn("Skipped", launch._due(KEY, old, 100))
        self.stamp[-1] = "d" * 64
        self.assertIn("Skipped", launch._due(KEY, old, 1))
        self.row["on"] = True
        launch._run({KEY: old}, 100)
        self.assertIn("Skipped", launch.listing()[0]["delay_status"])
        self.open.assert_not_called()

    def test_review_is_bound_to_time_entry_duration_and_file(self):
        token = launch.listing()[0]["delay_token"]
        approval = launch.prepare(KEY, 30, token)
        self.stamp[-1] = "e" * 64
        with self.assertRaises(ValueError):
            launch.configure(KEY, 30, approval)
        with self.assertRaises(ValueError):
            launch.configure(KEY, 60, launch.prepare(KEY, 30, token))
        approval = launch.prepare(KEY, 30, token)
        self.clock.return_value += 180
        with self.assertRaises(ValueError):
            launch.configure(KEY, 30, approval)
        self.assertEqual(launch._saved(), {})

    def test_reapproval_does_not_revive_a_pending_timer(self):
        old = self.save()
        launch.configure(KEY, 0, launch.listing()[0]["delay_token"])
        self.save()
        self.assertEqual(launch._due(KEY, old, 100), "Cancelled")
        self.row["command"] = r"C:\Apps\New.exe"
        self.assertIn("changed", launch.listing()[0]["delay_status"])
        self.open.assert_not_called()

    def test_late_after_checks_and_unsupported_rows(self):
        old = self.save()
        def slow():
            self.clock.return_value = 1800
            return {"other.exe": [12]}
        self.running.side_effect = slow
        self.assertIn("Skipped", launch._due(KEY, old, 100))
        self.open.assert_not_called()
        self.row.update(command="notes.cmd", on=True)
        self.assertNotIn("Turn off", launch.listing()[0]["delay_reason"])

    def test_real_shell_link_in_scratch_only(self):
        import sound_modes
        import comtypes
        from comtypes.shelllink import ShellLink, IShellLinkW
        from comtypes.persist import IPersistFile
        with TemporaryDirectory() as tmp, patch.object(launch, "_state", return_value="Enabled") as enabled:
            link = Path(tmp) / "example.lnk"
            shortcut = comtypes.CoCreateInstance(ShellLink._reg_clsid_, interface=IShellLinkW)
            target = Path(sys.executable).with_name("pythonw.exe")
            script = Path(launch.__file__).resolve().with_name("lanes_app.pyw")
            args = f'"{script}" --min --sign-in'
            stale = f'-B "{Path(tmp) / "Lanes App" / "lanes_app.pyw"}" --min --sign-in'
            for exe, flags, expected in [
                    (target, args, True), (target, "-B " + args, True),
                    (target, stale, False), (target.with_name("python.exe"), args, False),
                    (target, "--min --sign-in", False), (target, args + " --extra", False),
                    (target, f'"{script}" --min', False)]:
                with self.subTest(exe=exe, flags=flags):
                    shortcut.SetPath(str(exe))
                    shortcut.SetArguments(flags)
                    shortcut.QueryInterface(IPersistFile).Save(str(link), True)
                    self.assertEqual(launch.shortcut_ready(link), expected)
            shortcut.SetArguments(args)
            shortcut.QueryInterface(IPersistFile).Save(str(link), True)
            enabled.return_value = "Disabled"
            self.assertFalse(launch.shortcut_ready(link))
            self.open.assert_not_called()

    def test_restart_after_disable_quit_upgrade_and_removal(self):
        # Exercise the timer entry point and actual desktop controls without
        # opening a window, creating startup entries or touching the registry.
        with TemporaryDirectory() as tmp, patch.dict(os.environ, APPDATA=tmp, LOCALAPPDATA=tmp):
            app = runpy.run_path(str(Path(launch.__file__).with_name("lanes_app.pyw")))
            api = app["API"]
            link = Path(tmp) / "Lanes.lnk"
            enabled = True
            def toggle(key, on):
                nonlocal enabled
                self.assertEqual(key, "HKCU|StartupFolder|Lanes.lnk")
                enabled = on
                return True

            def ready(path):
                self.assertEqual(path, link)
                return enabled and path.is_file() and path.read_text() == "--min --sign-in"

            def shortcut(path, args):
                self.assertEqual(path, link)
                link.write_text(args)

            sign_in = 0
            def session(during_wait):
                nonlocal sign_in
                sign_in += 1
                # New process globals, same isolated SQLite preferences.
                spec = importlib.util.spec_from_file_location("startup_launch", launch.__file__)
                worker = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(worker)
                worker._state = self.state
                worker._sign_in = lambda: (1, sign_in)
                worker._binary = self.binary
                worker.shortcut_ready = ready
                worker.ctypes = SimpleNamespace(windll=SimpleNamespace(
                    shell32=SimpleNamespace(IsUserAnAdmin=lambda: False),
                    user32=SimpleNamespace(GetSystemMetrics=lambda _: 0)))
                self.thread.reset_mock()
                self.clock.return_value = 100
                def wait(seconds):
                    self.assertEqual(seconds, 30)
                    during_wait(worker)
                    self.clock.return_value += seconds
                    return worker._stop.is_set()
                with patch.dict(sys.modules, startup_launch=worker), patch.object(worker._stop, "wait", wait):
                    if ready(link):
                        worker.boot(link)
                        worker.boot(link)
                        self.thread.assert_called_once()
                        call = self.thread.call_args.kwargs
                        call["target"](*call["args"])
                    else:
                        self.thread.assert_not_called()
                return worker

            with patch.dict(api.set_boot.__globals__, STARTUP_LNK=link, make_shortcut=shortcut), \
                    patch.object(launch.startup, "set_enabled", side_effect=toggle):
                saved = self.save()
                self.assertTrue(api.set_boot(True))
                def disable(worker):
                    self.assertFalse(api.set_boot(False))
                    self.assertTrue(worker._stop.is_set())
                    self.assertTrue(api.set_boot(True))
                session(disable)
                def disable_in_startup(worker):
                    for on in (False, True):
                        self.assertTrue(api.startup_set("HKCU|StartupFolder|Lanes.lnk", on))
                    self.assertTrue(worker._stop.is_set())
                session(disable_in_startup)
                session(lambda worker: worker.stop())
                session(lambda worker: link.unlink())
                self.assertFalse(link.exists())
                self.assertEqual(launch._saved()[KEY], saved)
                self.open.assert_not_called()
                self.assertTrue(api.set_boot(True))
                # Replacing the selected executable invalidates the old consent
                # even if its name, path and startup state are unchanged.
                self.stamp[-1] = "e" * 64
                changed = session(lambda worker: None)
                self.assertIn("Skipped", changed._outcome[KEY])
                self.open.assert_not_called()
                self.save()
                restarted = session(lambda worker: None)
                self.assertEqual(restarted._outcome[KEY], "Started")
                self.open.assert_called_once()

    def test_simultaneous_claims_from_separate_connections(self):
        gate = Barrier(6, timeout=5)
        outcomes = []
        def claim():
            gate.wait()
            outcomes.append(launch._claim_sign_in())
        threads = [Thread(target=claim) for _ in range(6)]
        for th in threads:
            th.start()
        for th in threads:
            th.join(10)
        self.assertEqual(sorted(outcomes), [False] * 5 + [True])
        markers = launch.store.get(launch._SIGNIN_KEY)
        self.assertEqual(list(markers), ["1"])
        self.assertRegex(markers["1"], "^[0-9a-f]{64}$")
        self.open.assert_not_called()

    def test_corrupt_sign_in_marker_cannot_rearm_delays(self):
        self.save()
        launch.store.put(launch._SIGNIN_KEY, {"1": None})
        with patch.object(launch, "shortcut_ready", return_value=True):
            launch.boot(Path("Lanes.lnk"))
        self.thread.assert_not_called()
        self.assertEqual(launch.store.get(launch._SIGNIN_KEY), {"1": None})

    def test_restarted_process_consumes_each_sign_in_once(self):
        self.save()
        def invoke(session):
            # Separate module instances model separate minimized invocations.
            spec = importlib.util.spec_from_file_location("startup_launch", launch.__file__)
            worker = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(worker)
            worker._allowed = lambda: True
            worker._sign_in = lambda: session
            worker.shortcut_ready = lambda _: True
            worker.boot(Path("Lanes.lnk"))
            return worker
        invoke(None)
        self.thread.assert_not_called()
        invoke((1, 500))
        again = invoke((1, 500))
        self.assertIn("already handled", again._outcome[KEY])
        self.thread.assert_called_once()
        invoke((2, 600))
        invoke((1, 500))
        self.assertEqual(self.thread.call_count, 2)
        invoke((1, 700))
        self.assertEqual(self.thread.call_count, 3)
        self.open.assert_not_called()

    def test_sign_in_requires_an_enabled_valid_shortcut(self):
        self.save()
        launch.boot(None)
        self.thread.assert_not_called()
        self.sign_in.assert_not_called()
        launch._started = False
        with patch.object(launch, "shortcut_ready", return_value=False):
            launch.boot(Path("old.lnk"))
        self.thread.assert_not_called()
        self.sign_in.assert_not_called()

    def test_incomplete_process_list_and_late_start(self):
        old = self.save()
        for broken in ({}, None, {" ": [1]}, {"other.exe": []}, {"other.exe": [False]}, {"app.exe": None}):
            self.running.return_value = broken
            self.assertIn("Skipped", launch._due(KEY, old, 100))
        self.running.return_value = {"other.exe": [10]}
        launch._link = Path("Lanes.lnk")
        def app_started_while_reading_shortcut(_):
            self.running.return_value = {"notes.exe": [15]}
            return True
        with patch.object(launch, "shortcut_ready", app_started_while_reading_shortcut):
            self.assertEqual(launch._due(KEY, old, 100), "Already running")
        self.open.assert_not_called()

    def test_duplicate_pid_is_not_a_complete_snapshot(self):
        old = self.save()
        for names in ({"other.exe": [12, 12]}, {"other.exe": [12], "demo.exe": [12]},
                      {"": [12], "other.exe": [12]}):
            with self.subTest(names=names), patch.object(launch, "_snapshot_names", return_value={12:"Secure System"}):
                self.running.return_value = names
                self.assertIn("Skipped", launch._due(KEY, old, 100))
        self.open.assert_not_called()

    def test_shortcut_disabled_during_process_check(self):
        old = self.save()
        launch._link = Path("Lanes.lnk")
        with patch.object(launch, "shortcut_ready", return_value=True) as ready:
            def check_processes():
                ready.return_value = False
                return {"other.exe": [12]}
            self.running.side_effect = check_processes
            self.assertEqual(launch._due(KEY, old, 100), "Cancelled")
        self.open.assert_not_called()

    def test_choice_removed_during_final_startup_scan(self):
        old = self.save()
        checked_processes = False
        def check_processes():
            nonlocal checked_processes
            checked_processes = True
            return {"other.exe": [12]}

        def rescan():
            if checked_processes:
                launch.store.delete(launch.KEY)
            return [dict(self.row)]

        self.running.side_effect = check_processes
        with patch.object(launch.startup, "apps", side_effect=rescan):
            self.assertEqual(launch._due(KEY, old, 100), "Cancelled")
        self.open.assert_not_called()

    def test_non_application_rejected_before_and_after_review(self):
        row = launch.listing()[0]
        self.binary.return_value = False
        with self.assertRaises(ValueError):
            launch.prepare(KEY, 30, row["delay_token"])
        self.binary.return_value = True
        approval = launch.prepare(KEY, 30, row["delay_token"])
        self.binary.return_value = False
        with self.assertRaises(ValueError):
            launch.configure(KEY, 30, approval)
        self.binary.return_value = True
        saved = self.save()
        self.binary.return_value = False
        with self.assertRaises(ValueError):
            launch._due(KEY, saved, 100)
        self.open.assert_not_called()

    def test_change_in_final_scan_cancels_launch(self):
        old = self.save()
        def changed():
            self.row["name"] = "Changed"
            return {"other.exe": [11]}
        self.running.side_effect = changed
        self.assertIn("Skipped", launch._due(KEY, old, 100))
        self.open.assert_not_called()

    def test_unconfirmed_windows_state_and_disabled_lanes_link(self):
        old = self.save()
        self.state.return_value = "Unknown"
        self.assertTrue(launch.listing()[0]["delay_reason"])
        with self.assertRaises(ValueError):
            launch._due(KEY, old, 100)
        self.state.return_value = "Disabled"
        launch._link = Path("test.lnk")
        with patch.object(launch, "shortcut_ready", return_value=False):
            self.assertEqual(launch._due(KEY, old, 100), "Cancelled")
        self.open.assert_not_called()

    def test_stop_during_final_probe(self):
        old = self.save()
        self.allowed.side_effect = [True, True, True, False]
        self.assertEqual(launch._due(KEY, old, 100), "Cancelled")
        self.open.assert_not_called()

    def test_broken_preferences_leave_windows_controls(self):
        launch.store.put(launch.KEY, {KEY: {"delay": True}})
        self.assertTrue(launch.listing()[0]["delay_reason"])
        with self.assertRaises(ValueError):
            launch.boot(None)
        self.thread.assert_not_called()


class AdapterTests(unittest.TestCase):
    def test_windows_session_layout_and_release_on_failure(self):
        c = launch.ctypes
        fixture = launch._SessionInfo(session=4, logon=12345)
        self.assertEqual(c.sizeof(fixture), 216)
        self.assertEqual(launch._SessionInfo.logon.offset, 200)
        length = c.sizeof(fixture)
        def query(server, session, op, data, size):
            self.assertEqual((server, session, op), (None, 0xFFFFFFFF, 24))
            data._obj.value = c.addressof(fixture)
            size._obj.value = length
            return True
        api = Mock()
        api.WTSQuerySessionInformationW.side_effect = query
        with patch.object(c, "WinDLL", return_value=api):
            self.assertEqual(launch._sign_in(), (4, 12345))
            fixture.state = 4  # disconnected
            self.assertIsNone(launch._sign_in())
            fixture.state = 0
            length -= 1
            self.assertIsNone(launch._sign_in())
            self.assertEqual(api.WTSFreeMemory.call_count, 3)
            api.WTSQuerySessionInformationW.side_effect = None
            api.WTSQuerySessionInformationW.return_value = False
            self.assertIsNone(launch._sign_in())
            self.assertEqual(api.WTSFreeMemory.call_count, 3)

    def test_renamed_nonexecutables_rejected_without_launch(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "fake.exe"
            for data in (b"Not an executable", b"MZ" + bytes(500), b"\x7fELF" + bytes(200)):
                path.write_bytes(data)
                self.assertFalse(launch._binary(path))


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
