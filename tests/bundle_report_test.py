"""No real install, process, desktop or registry access. Fake the child report only."""
import json
import ast
from types import SimpleNamespace
from unittest.mock import Mock
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

import bundle_trial
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build import release


class ReportTest(unittest.TestCase):
    checks = [{"check": name, "ok": True} for name in bundle_trial.mandatory_checks()]
    valid = {"version": "2.2.0", "total": len(checks), "passed": len(checks), "checks": checks}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.destination = self.base / "results" / "trial.json"

    def check_child_scratch(self, cmd, env):
        scratch = Path(cmd[-1]).parent / "scratch"
        for key in ("TEMP", "TMP", "TMPDIR"):
            self.assertEqual(Path(env[key]), scratch)
        self.assertTrue(scratch.is_dir())
        # Simulate a child exiting without running its own tempfile finalizers.
        (scratch / "leftover.db").write_bytes(b"synthetic")
        self.addCleanup(lambda: self.assertFalse(scratch.exists()))

    def trial(self, data, exit_code=0):
        def child(cmd, **kwargs):
            self.check_child_scratch(cmd, kwargs["env"])
            path = Path(cmd[-1])
            self.assertEqual(cmd[-2], "--selftest")
            self.assertTrue(path.is_relative_to(self.base))
            self.assertNotEqual(path, self.destination)
            self.assertFalse(path.exists())
            if data is not None:
                path.write_bytes(data if isinstance(data, bytes) else json.dumps(data).encode())
            return subprocess.CompletedProcess(cmd, exit_code)
        with patch.object(bundle_trial.subprocess, "run", side_effect=child), patch("builtins.print"):
            bundle_trial.window_report("fake-pythonw", self.base / "app", self.base, {},
                                       "2.2.0", self.destination)

    def simulate_setup(self, failure, *, cleanup_error=False):
        """Exercise the real trial driver without starting an installer or accessing HKCU."""
        import zipfile
        archive = self.base / (failure + ".zip")
        with zipfile.ZipFile(archive, "w") as bundle:
            bundle.writestr("Lanes-test/app/lanes.py", "fixture")
        calls = []
        registration = {}
        registry = Mock(HKEY_CURRENT_USER="fake")
        registry.OpenKey.side_effect = lambda root, key: registration[key] if key in registration else missing()
        registry.QueryValueEx.side_effect = lambda key, name: (key, 1)
        registry.DeleteKey.side_effect = lambda root, key: registration.pop(key, None)

        def missing():
            raise FileNotFoundError()

        def child(cmd, **kwargs):
            from contextlib import nullcontext
            if "-c" in cmd:
                return subprocess.CompletedProcess(cmd, 0, "fixture")
            if "--verify-install" in cmd:
                return subprocess.CompletedProcess(cmd, 42 if failure == "success" else 0)
            base, key, turn = Path(cmd[4]), cmd[5], cmd[6]
            self.addCleanup(lambda: self.assertFalse(base.exists()))
            self.assertEqual(str(base / "Local"), kwargs["env"]["LOCALAPPDATA"])
            self.assertTrue(key.startswith("Software\\LanesBundleTrial_"))
            app = base / "Local/Programs/Lanes/app"
            desktop = base / "Desktop/Lanes.lnk"
            menu = base / "Roaming/Microsoft/Windows/Start Menu/Programs/Lanes.lnk"
            calls.append(turn)
            if turn == "uninstall":
                if failure in ("success", "verify"):
                    self.assertEqual(Path(cmd[0]), app / "py/python.exe")
                    self.assertEqual(Path(cmd[7]), app / "install_runtime.py")
                else:
                    self.assertEqual(Path(cmd[0]), base / "Lanes-test/py/python.exe")
                    self.assertEqual(Path(cmd[7]), base / "Lanes-test/app/build/install_runtime.py")
                if cleanup_error:
                    raise OSError("simulated cleanup failure")
                registration.clear()
                for item in (desktop, menu, app / "py/pythonw.exe", app / "setup_window.py", app / "lanes.py"):
                    item.unlink(missing_ok=True)
                (app / "py").rmdir()
                app.rmdir()
                return subprocess.CompletedProcess(cmd, 0, "removed")
            for item in (menu, app / "py/pythonw.exe", app / "setup_window.py", app / "lanes.py"):
                item.parent.mkdir(exist_ok=True, parents=True)
                item.write_text("fixture")
            if turn != "update":
                desktop.parent.mkdir(exist_ok=True)
                desktop.touch()
            registration[key] = nullcontext(str(app))
            registration[key + "Old"] = nullcontext(str(app))
            if turn == failure:
                raise subprocess.TimeoutExpired(cmd, 120)
            path = self.base if failure == "outside" else app
            payload = dict(app_dir=str(path), desktop_shortcut=str(desktop),
                           start_menu_shortcut=str(menu), version="test", pythonw=str(app/"py/pythonw.exe"))
            return subprocess.CompletedProcess(cmd, 0, json.dumps(payload))

        with patch.object(bundle_trial.subprocess, "run", side_effect=child), \
                patch.object(bundle_trial, "winreg", registry), patch("builtins.print"):
            if failure == "success":
                bundle_trial.main(archive)
            else:
                error = {"outside": RuntimeError, "verify": AssertionError}.get(failure, subprocess.TimeoutExpired)
                with self.assertRaises(error) as caught:
                    bundle_trial.main(archive)
        self.assertEqual(calls.count("uninstall"), 1)
        self.assertEqual(calls[-1], "uninstall")
        self.assertEqual(registration, {})
        if cleanup_error:
            self.assertIn("simulated cleanup failure", str(caught.exception.__notes__))

    def test_setup_failure_always_cleans_from_extracted_copy(self):
        for failure in ("install", "update", "repair", "outside"):
            with self.subTest(failure=failure):
                self.simulate_setup(failure)

    def test_cleanup_failure_preserves_original_setup_exception(self):
        self.simulate_setup("repair", cleanup_error=True)
        self.simulate_setup("verify", cleanup_error=True)

    def test_completed_setup_uses_installed_uninstaller(self):
        self.simulate_setup("success")
        self.simulate_setup("verify")

    def test_standalone_release_requires_the_same_complete_trial(self):
        exe = self.base / "Lanes.exe"
        exe.write_bytes(b"fixture")
        sha = exe.with_name("Lanes.exe.sha256")

        signature = exe.with_name("Lanes.exe.sig")
        signature.write_bytes(b"test signature")
        def attempt(data, code=0, change=None):
            def child(cmd, **kwargs):
                self.assertEqual(cmd[:2], [str(exe), "--selftest"])
                self.check_child_scratch(cmd, kwargs["env"])
                if data is not None:
                    Path(cmd[-1]).write_text(json.dumps(data), encoding="utf8")
                if change:
                    change.write_bytes(b"changed")
                return subprocess.CompletedProcess(cmd, code)
            with patch.object(release, "check_publisher"), \
                    patch.object(release.update_signature, "verify_artifact", return_value="a"*64), \
                    patch.object(release.subprocess, "run", side_effect=child):
                return release.standalone(exe, self.valid["version"])

        for data, code in [
            (dict(self.valid, checks=self.checks[:1], total=1, passed=1), 0),
            (dict(self.valid, checks=[dict(c, ok=False) if c["check"] == "hotkeys free" else c
                                      for c in self.checks]), 0),
            (dict(self.valid, checks=self.checks[:-1]), 0),
            (dict(self.valid, version="1.0.0"), 0),
            (self.valid, 1), (None, 0)
        ]:
            with self.subTest(code=code), self.assertRaises(SystemExit):
                attempt(data, code)
            self.assertFalse(sha.exists())
        for file in (exe, signature):
            before = file.read_bytes()
            with self.subTest(file=file.name), self.assertRaises(SystemExit):
                attempt(self.valid, change=file)
            self.assertFalse(sha.exists())
            file.write_bytes(before)
        self.assertIn(sha, attempt(self.valid))
        self.assertEqual(sha.read_text("ascii"), "a"*64 + "  Lanes.exe\n")

    def test_frozen_trial_skips_rollback_and_registration_cleanup(self):
        tree = ast.parse((release.ROOT / "lanes_app.pyw").read_text("utf8"))
        tree.body = [f for f in tree.body if isinstance(f, ast.FunctionDef) and f.name == "tidy_install"]
        env = dict(sys=SimpleNamespace(argv=["Lanes.exe", "--selftest"], frozen=True),
                   time=Mock(), Path=Mock(), QUITTING=[False])
        exec(compile(tree, "lanes_app.pyw", "exec"), env)
        env["tidy_install"]()
        env["time"].sleep.assert_not_called()
        env["Path"].assert_not_called()

    def test_no_page_errors_requires_intact_clean_document(self):
        # Exercise the driver's actual final check without launching WebView.
        tree = ast.parse((release.ROOT / "lanes_app.pyw").read_text("utf8"))
        trial = next(f for f in tree.body if isinstance(f, ast.FunctionDef) and f.name == "selftest")
        driver = next(f for f in trial.body if isinstance(f, ast.FunctionDef) and f.name == "drive")
        body = next(block for block in driver.body if isinstance(block, ast.Try)).body
        tree.body = body[-2:]
        code = compile(tree, "lanes_app.pyw", "exec")
        for log in (True, None, 1, False, "", {}, ["runtime error"], []):
            check = Mock()
            js = Mock(return_value=log)
            exec(code, dict(js=js, check=check))
            js.assert_called_once_with("window.__lanesTrialDocument === true && window.lanesPageFault === false")
            check.assert_called_once_with("no page errors", log is True, log)

    def test_trial_neutralizes_workload_profiles_and_requires_a_real_slot(self):
        tree = ast.parse((Path(__file__).resolve().parents[1]/"lanes_app.pyw").read_text("utf8"))
        tree.body = [f for f in tree.body if isinstance(f, ast.FunctionDef) and
                     f.name in ("_test_profiles", "_test_shortcut", "hotkey_thread")]
        defaults = {"Code": {"boost":["editor.exe"]}, "Focus":{"focus": True},
                    "Gaming":{"trigger":["game.exe"], "pause":["editor.exe"], "auto_games":True}}
        api = Mock()
        keys = Mock(SLOTS=(1, 2), REFRESH=99, ID_BASE=100, BOUND=set(), SEARCH_ID=90)
        keys.load.return_value = {}
        env = dict(lanes=SimpleNamespace(DEFAULT_PROFILES=defaults), action_keys=keys, API=api)
        exec(compile(tree, "lanes_app.pyw", "exec"), env)
        profiles = env["_test_profiles"]()
        for profile in profiles.values():
            for key in ("boost", "focus", "trigger", "pause", "auto_games", "pause_heavy_jobs",
                        "power", "free_ram", "dnd", "pause_updates"):
                self.assertFalse(profile[key])
        self.assertTrue(defaults["Focus"]["focus"])
        api.key_assign.side_effect = ValueError("unavailable")
        self.assertFalse(env["_test_shortcut"]())
        self.assertEqual(api.key_assign.call_count, 2)
        api.key_assign.side_effect = [{"bound":[2]}, {"bound":[]}]
        self.assertTrue(env["_test_shortcut"]())
        api.key_assign.assert_called_with(2, [])
        api.key_assign.side_effect = [{"bound":[2]}, {"bound":[2]}]
        self.assertFalse(env["_test_shortcut"]())
        # Fake the OS message loop. Even a registered capture key must not
        # cause a real action when pressed during the disposable trial.
        user = Mock()
        def messages(ref, *args):
            if not ref._obj.message:
                ref._obj.message = 0x0312
                ref._obj.wParam = 1
                return 1
            return 0
        user.GetMessageW.side_effect = messages
        import ctypes
        fake = SimpleNamespace(windll=SimpleNamespace(user32=user), byref=ctypes.byref)
        env.update(ctypes=fake, QUITTING=[False], _exit_lock=threading.Lock(), HOTKEYS={"S":"shot"}, HOTKEYS_READY=Mock(),
                   HOTKEYS_TAKEN=[], HOTKEYS_OFF=[], HOTKEYS_SHIFT=[], ACTIONS=Mock(),
                   sys=SimpleNamespace(argv=["Lanes", "--selftest"]),
                   store={}, _types_a_letter=lambda *args: False)
        env["hotkey_thread"]()
        api.shot_key.assert_not_called()
        env["HOTKEYS_READY"].set.assert_called_once()
        env["sys"].argv = ["Lanes"]
        env["hotkey_thread"]()
        api.shot_key.assert_called_once()

        # A stale message for an unavailable key, or any message during
        # shutdown, must never trigger a capture.
        with env["_exit_lock"]:
            env["hotkey_thread"]()
        api.shot_key.assert_called_once()
        user.RegisterHotKey.return_value = False
        env["hotkey_thread"]()
        api.shot_key.assert_called_once()
        self.assertEqual(env["HOTKEYS_TAKEN"], ["Ctrl+Alt+S"])
        user.RegisterHotKey.reset_mock()
        env["_types_a_letter"] = lambda *args: True
        env["hotkey_thread"]()
        user.RegisterHotKey.assert_not_called()
        api.shot_key.assert_called_once()
        self.assertEqual(env["HOTKEYS_OFF"][-1]["why"], "letter")
        env["_types_a_letter"] = lambda *args: False
        user.RegisterHotKey.side_effect = [False, True]
        user.UnregisterHotKey.reset_mock()
        env["hotkey_thread"]()
        self.assertEqual(api.shot_key.call_count, 2)
        self.assertEqual(env["HOTKEYS_SHIFT"], ["S"])
        user.UnregisterHotKey.assert_called_once_with(None, 1)

        # Quit can start during the blocking GetMessage call. Even the first
        # message Windows returns after that point must be ignored.
        def closing(ref, *args):
            env["_exit_lock"].acquire()
            return messages(ref, *args)
        user.GetMessageW.side_effect = closing
        user.RegisterHotKey.side_effect = None
        user.RegisterHotKey.return_value = True
        user.UnregisterHotKey.reset_mock()
        keys.release_all.reset_mock()
        api.shot_key.reset_mock()
        env["hotkey_thread"]()
        api.shot_key.assert_not_called()
        user.UnregisterHotKey.assert_called_once_with(None, 1)
        keys.release_all.assert_called_once_with(user)

    def test_delayed_shortcuts_stop_during_quit(self):
        from shortcut_shutdown import run
        run()

    def test_five_file_path_requires_matching_native_release_evidence(self):
        from build import upgrade_evidence as proof
        version = "9.1.2"
        (self.base/"lanes_app.pyw").write_text(f'VERSION = "{version}"\n', "utf8")
        upgrade = self.base/"private-upgrade.json"
        setup = self.base/f"Lanes-Setup-{version}.exe"
        archive = self.base/f"Lanes-{version}-win64.zip"
        archive.write_bytes(b"test zip")
        setup.write_bytes(b"test setup test zip")
        paths = [setup, self.base/"test.sha", archive, Path(str(archive)+".sha256"), Path(str(archive)+".sig")]
        evidence = self.base/"evidence.json"
        valid = dict(self.valid, version=version, checks=[dict(c, info="private") for c in self.checks])

        def fake_trial(setup, path):
            path.write_text(json.dumps(valid), "utf8")

        for sidecar in (paths[1], paths[3], paths[4]):
            sidecar.write_bytes(b"original")

        def publish(allow=False, during=None):
            args = ["release", "--dist", str(self.base), "--publish", "--window-report", str(evidence)]
            args.extend(["--upgrade-report", str(upgrade)])
            with patch.object(release, "ROOT", self.base), patch.object(release, "HERE", self.base/"build"), \
                    patch.object(sys, "argv", args), patch.object(release, "bundle_assets", return_value=paths), \
                    patch.object(release, "check_publisher", side_effect=during), patch.object(release.subprocess, "run") as command, \
                    patch("builtins.print"):
                if not allow:
                    with self.assertRaises(SystemExit):
                        release.main()
                    command.assert_not_called()
                else:
                    release.main()
                    command.assert_called_once()
                    call = command.call_args.args[0]
                    self.assertEqual(call[:3], ["gh", "release", "create"])
                    self.assertNotIn(str(evidence), call)
                    self.assertNotIn(str(upgrade), call)
                    self.assertTrue(all(str(p) in call for p in paths))

        # A missing report must stop publication before launching a standalone
        # test with system-wide shortcuts, even if an executable is present.
        legacy = self.base / "Lanes.exe"
        legacy.write_bytes(b"fixture")
        with patch.object(release, "standalone") as standalone:
            publish()
            standalone.assert_not_called()
        legacy.unlink()
        with patch.object(bundle_trial, "main", side_effect=fake_trial):
            bundle_trial.release_trial(setup, archive, evidence)
            with self.assertRaises(FileExistsError):
                bundle_trial.release_trial(setup, archive, evidence)
        self.assertNotIn("private", evidence.read_text())
        publish()  # The native report alone cannot authorize the upgrade.
        record = dict(proof.identity(version, archive), checks=proof.CHECKS)
        upgrade.write_text(json.dumps(record), "utf8")
        publish(True)

        def alter_sidecar(*_args):
            paths[4].write_bytes(b"changed")
            return []

        publish(during=alter_sidecar)
        paths[4].write_bytes(b"original")
        legacy.write_bytes(b"fixture")
        with patch.object(release, "standalone", side_effect=alter_sidecar) as trial:
            publish()
            trial.assert_called_once()
        legacy.unlink()
        paths[4].write_bytes(b"original")
        passed = json.loads(evidence.read_text())
        for bad in (dict(passed, passed=0), dict(passed, trial="unfinished"),
                    dict(passed, zip_sha256="wrong"), dict(passed, checks=passed["checks"][:-1])):
            evidence.write_text(json.dumps(bad), "utf8")
            publish()
        evidence.write_text(json.dumps(passed), "utf8")
        setup.write_bytes(b"changed test setup test zip")
        publish()
        evidence.unlink()

        def fail_after_report(setup, path):
            fake_trial(setup, path)
            raise RuntimeError("uninstall failed")

        with patch.object(bundle_trial, "main", side_effect=fail_after_report), self.assertRaises(RuntimeError):
            bundle_trial.release_trial(setup, archive, evidence)
        self.assertFalse(evidence.exists())

        def mutate(setup, path):
            fake_trial(setup, path)
            setup.write_bytes(b"different test zip")

        with patch.object(bundle_trial, "main", side_effect=mutate), self.assertRaises(ValueError):
            bundle_trial.release_trial(setup, archive, evidence)
        self.assertFalse(evidence.exists())

    def test_complete_report_exported(self):
        self.trial(self.valid)
        self.assertEqual(json.loads(self.destination.read_bytes()), self.valid)

    def test_crash_with_complete_output_is_failure(self):
        with self.assertRaises(subprocess.CalledProcessError):
            self.trial(self.valid, exit_code=1)
        self.assertFalse(self.destination.exists())

    def test_stale_output_never_read_as_current(self):
        self.destination.parent.mkdir()
        old = json.dumps(self.valid).encode()
        self.destination.write_bytes(old)
        with self.assertRaises(FileNotFoundError):
            self.trial(None)
        self.assertEqual(self.destination.read_bytes(), old)

    def test_terminal_markers_alone_are_not_a_full_trial(self):
        with self.assertRaises(ValueError):
            self.trial(dict(self.valid, total=2, passed=2, checks=self.checks[-2:]))
        self.assertFalse(self.destination.exists())

    def test_additional_conditional_checks_are_allowed(self):
        extended = [*self.checks[:10], {"check": "hardware-specific", "ok": True}, *self.checks[10:]]
        valid = dict(self.valid, total=len(extended), passed=len(extended), checks=extended)
        self.trial(valid)
        self.assertEqual(json.loads(self.destination.read_bytes()), valid)

    def test_all_unconditional_checks_are_required_in_order(self):
        names = [c["check"] for c in self.checks]
        self.assertGreaterEqual(len(names), 128)
        markers = ["register and release shortcut", "hotkeys free", "window and page load", "engine running", "tray icon", "every tool opens",
                   "hide to tray and show again", "no page errors", "tray Quit closed hidden window and engine"]
        for name in markers:
            with self.subTest(name=name):
                incomplete = self.checks.copy()
                incomplete[names.index(name)] = {"check": "unrelated", "ok": True}
                with self.assertRaises(ValueError):
                    self.trial(dict(self.valid, checks=incomplete))
        reordered = self.checks.copy()
        reordered[3], reordered[4] = reordered[4], reordered[3]
        with self.assertRaises(ValueError):
            self.trial(dict(self.valid, checks=reordered))
        self.assertFalse(self.destination.exists())

    def test_reject_malformed_incomplete_wrong_version_and_false_positive(self):
        for data in [
            b"{", [], {}, dict(self.valid, version="2.1.0"),
            dict(self.valid, total=0, passed=0, checks=[]),
            dict(self.valid, total=2, passed=2, checks=self.checks[:2]),
            dict(self.valid, total=2), dict(self.valid, passed=2), dict(self.valid, passed=float(len(self.checks))),
            dict(self.valid, checks=[None, *self.checks[1:]]),
            dict(self.valid, checks=[{"check": "launch", "ok": 1}, *self.checks[1:]]),
            dict(self.valid, checks=[*self.checks[:-1], dict(self.checks[-1], ok=False)]),
            dict(self.valid, checks=[self.checks[1], self.checks[0], self.checks[2]]),
        ]:
            with self.subTest(data=data), self.assertRaises(ValueError):
                self.trial(data)
            self.assertFalse(self.destination.exists())


if __name__ == "__main__":
    unittest.main(argv=["bundle_report_test"])
