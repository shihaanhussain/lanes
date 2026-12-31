"""Exercise the workspace bridge, launch boundaries, and backup/restore in a disposable profile."""
from contextlib import contextmanager
import ctypes
import os
from pathlib import Path, PureWindowsPath
import runpy
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
scratch = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.update(LANES_HOME=scratch.name, LANES_DB=str(Path(scratch.name) / "lanes.db"))

import store
import workspace210 as ws

EDITOR = r"C:\Apps\Editor.exe"
TERMINAL = r"C:\Apps\Terminal.exe"
LAYOUT = dict(id="layout", name="Writing desk", automatic=False, mode=None)


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        store.delete(ws.KEY)
        store.delete(store.WORKSPACE210_APPROVAL)
        ws._picks.clear()
        self.events = []
        self.pinned = set()
        self.stamps = {EDITOR: [1, 2, 3, 4, 5, "a"*64], TERMINAL: [1, 2, 4, 4, 5, "b"*64]}
        for name, value in (("_checked_exe", self.check_exe), ("_start", self.start),
                            ("_wait_for_layout", lambda ident: self.events.append(("wait", ident)))):
            context = patch.object(ws, name, value)
            context.start()
            self.addCleanup(context.stop)
        for context in (patch.object(ws, "_confirm", return_value=True),
                        patch.object(ws, "_layouts", return_value=[LAYOUT.copy()]),
                        patch.object(ws.lanes, "profiles", return_value={"Focus": {}}),
                        patch.object(ws.window_layouts, "apply", side_effect=self.apply)):
            context.start()
            self.addCleanup(context.stop)

    @contextmanager
    def check_exe(self, path):
        if path not in self.stamps:
            raise ValueError("Unavailable")
        self.pinned.add(path)
        try:
            yield PureWindowsPath(path), self.stamps[path]
        finally:
            self.pinned.remove(path)

    def start(self, path):
        self.assertIn(str(path), self.pinned)
        self.events.append(("start", path.name))
        return object()

    def apply(self, ident):
        self.events.append(("layout", ident))
        return "Moved 1 window."

    def activate(self, name):
        self.events.append(("mode", name))
        return name

    def make(self, apps=(), **changes):
        data = dict(id="", revision="", name="Writing", layout="layout", mode="Focus",
                    apps=[app["id"] for app in apps])
        data.update(changes)
        ident = ws.save(data)
        return next(row for row in ws.state()["workspaces"] if row["id"] == ident)

    def picked(self, path=EDITOR):
        return ws.pick(lambda: path)

    def launch(self, row, layout_only=False):
        return ws.launch(row["id"], row["revision"], self.activate, layout_only,
                         options={"layout": bool(row["layout"]), "mode": bool(row["mode"])})

    def test_native_confirmation_blocks_direct_bridge_call_and_restore(self):
        saved = self.make([self.picked()])
        api = runpy.run_path(str(ROOT / "lanes_app.pyw"))["API"]
        with patch.object(ws, "_confirm", CONFIRM), patch.object(ctypes.windll.user32, "MessageBoxW", return_value=7) as ask:
            with self.assertRaisesRegex(ValueError, "Choose what to restore"):
                api.workspace210_launch(saved["id"], saved["revision"])
            ask.assert_not_called()
            for retry in [False, True]:
                result = (api.workspace210_launch(saved["id"], saved["revision"], True) if retry else
                          api.workspace220_restore(saved["id"], saved["revision"], dict(layout=True, mode=True)))
                self.assertEqual(result, "Cancelled.")
                self.assertEqual(ask.call_args.args[3], 0x124)
                self.assertIn("Writing desk", ask.call_args.args[1])
                self.assertEqual(EDITOR in ask.call_args.args[1], not retry)
        with patch.object(ws, "_confirm", side_effect=lambda *_: store.delete(ws.KEY) or True):
            with self.assertRaisesRegex(ValueError, "changed"):
                self.launch(saved)
        self.assertEqual(self.events, [])

    def test_layout_grace_period_with_matching_window_already_present(self):
        windows = ["existing"]
        def arrive(seconds):
            self.assertEqual(seconds, 4)
            windows.append("new")
        with patch.object(ws, "_wait_for_layout", WAIT), patch.object(ws.time, "sleep", side_effect=arrive), \
             patch.object(ws.window_layouts, "_snapshot", return_value=([], windows)), \
             patch.object(ws.window_layouts, "apply", side_effect=lambda _: ",".join(windows)):
            self.assertIn("existing,new", self.launch(self.make([self.picked()])))

    def test_pick_cache_protects_active_form_and_unicode_paths(self):
        first = self.picked()
        for _ in range(ws.MAX_PICKS + 1):
            self.picked(TERMINAL)
        self.assertEqual(len(ws._picks), 2)
        for n in range(ws.MAX_PICKS + 1):
            path = rf"C:\Apps\Tool{n}.exe"
            self.stamps[path] = self.stamps[EDITOR]
            ws.pick(lambda: path, [first["id"]])
        self.assertEqual(len(ws._picks), ws.MAX_PICKS)
        self.make([first])
        paths = [r"C:\Apps\Maße.exe", r"C:\Apps\Masse.exe"]
        for path in paths:
            self.stamps[path] = self.stamps[EDITOR]
        saved = self.make([self.picked(path) for path in paths], name="Unicode")
        self.assertEqual([a["path"] for a in saved["apps"]], paths)

    def test_restore_discards_extra_fields_approvals_and_noop_rows(self):
        self.make([self.picked()])
        row = store.get(ws.KEY)[0]
        row["notes"] = "private"
        row["apps"][0]["extra"] = "private"
        store.put(ws.KEY, [row, dict(row, id="b"*32, apps=[], layout="", mode="")])
        backup = Path(scratch.name) / "extra.db"
        store.backup(backup)
        store.restore(backup)
        restored = store.get(ws.KEY)
        self.assertEqual(len(restored), 1)
        self.assertNotIn("notes", restored[0])
        self.assertEqual(set(restored[0]["apps"][0]), {"id", "path"})

    def test_oversized_workspace_rejected_before_decode_and_restore(self):
        store.put(ws.KEY, [{"notes": "x" * store.WORKSPACE210_LIMIT}])
        with self.assertRaisesRegex(ValueError, "could not be read"):
            ws.state()
        backup = Path(scratch.name) / "oversized.db"
        store.backup(backup)
        store.delete(ws.KEY)
        self.make()
        with self.assertRaises(store.RestoreError):
            store.restore(backup)
        self.assertEqual(ws.state()["workspaces"][0]["name"], "Writing")

    def test_restore_between_read_and_write_wins_save_and_remove(self):
        self.make(name="Restored")
        backup = Path(scratch.name) / "concurrent.db"
        store.backup(backup)
        write = store.workspace210_write
        def interleave(expected, rows):
            store.restore(backup)
            return write(expected, rows)
        for action in ("save", "remove"):
            store.delete(ws.KEY)
            saved = self.make()
            with patch.object(store, "workspace210_write", side_effect=interleave):
                with self.assertRaisesRegex(ValueError, "changed"):
                    if action == "save":
                        self.make(name="New")
                    else:
                        ws.remove(saved["id"], saved["revision"])
            self.assertEqual([r["name"] for r in ws.state()["workspaces"]], ["Restored"])

    def test_picker_and_launch_sequence(self):
        self.assertIsNone(ws.pick(lambda: None))
        saved = self.make([self.picked(), self.picked(TERMINAL)])
        self.assertEqual(self.events, [])
        self.assertIn("Started 2 of 2", self.launch(saved))
        self.assertEqual(self.events, [("start", "Editor.exe"), ("start", "Terminal.exe"),
                                       ("wait", "layout"), ("layout", "layout"), ("mode", "Focus")])
        self.events.clear()
        self.assertEqual(self.launch(saved, layout_only=True), "Moved 1 window.")
        self.assertEqual(self.events, [("layout", "layout")])
        ws.remove(saved["id"], saved["revision"])
        self.assertEqual(ws.state()["workspaces"], [])

    def test_restoring_own_backup_revokes_picks_without_launching(self):
        saved = self.make([self.picked()])
        backup = Path(scratch.name) / "restore-workspace.db"
        store.backup(backup)
        store.restore(backup)
        self.assertIsNone(store.get(store.WORKSPACE210_APPROVAL))
        self.assertEqual(ws.state()["workspaces"][0]["apps"][0]["path"], EDITOR)
        self.assertFalse(ws.state()["workspaces"][0]["apps"][0]["picked"])
        self.assertEqual(self.events, [])
        with self.assertRaisesRegex(ValueError, "Pick the executable again"):
            self.launch(saved)
        self.assertEqual(self.events, [])
        revised = self.make([self.picked()], id=saved["id"], revision=saved["revision"])
        self.assertIn("Started 1 of 1", self.launch(revised))

    def test_stale_changed_missing_or_busy_cannot_partly_start(self):
        old = self.make([self.picked(), self.picked(TERMINAL)])
        current = self.make(old["apps"], name="Editing", id=old["id"], revision=old["revision"])
        with self.assertRaisesRegex(ValueError, "changed"):
            self.launch(old)
        self.stamps[TERMINAL] = [6, 7, 8, 9, 10]
        with self.assertRaisesRegex(ValueError, "Pick the executable again"):
            self.launch(current)
        del self.stamps[TERMINAL]
        with self.assertRaisesRegex(ValueError, "Pick the executable again"):
            self.launch(current)
        with ws._action(), self.assertRaisesRegex(ValueError, "already in progress"):
            self.launch(current)
        self.assertEqual(self.events, [])
        self.assertEqual(self.pinned, set())

    def test_rejects_injected_duplicate_missing_or_conflicting_inputs(self):
        for value in (EDITOR, {"path": EDITOR}, None):
            with self.assertRaises(ValueError):
                ws.save(dict(id="", revision="", name="Writing", layout="", mode="", apps=[value]))
        pick = self.picked()
        with self.assertRaisesRegex(ValueError, "once"):
            self.make([pick, self.picked()])
        with self.assertRaisesRegex(ValueError, "available window layout"):
            self.make(layout="missing")
        with self.assertRaisesRegex(ValueError, "available activity mode"):
            self.make(mode="missing")
        with patch.object(ws, "_layouts", return_value=[{**LAYOUT, "automatic": True, "mode": "Focus"}]):
            with self.assertRaisesRegex(ValueError, "already applies"):
                self.make()
            self.launch(self.make(layout=""))
        self.assertEqual(self.events, [("mode", "Focus")])

    def test_partial_failure_and_layout_retry(self):
        saved = self.make([self.picked(), self.picked(TERMINAL)])
        with patch.object(ws, "_start", side_effect=[object(), OSError("internal details")]):
            with patch.object(ws.window_layouts, "apply", side_effect=ValueError("Undo the automatic layout.")):
                result = self.launch(saved)
        self.assertIn("Started 1 of 2 apps.", result)
        self.assertIn("Terminal.exe", result)
        self.assertIn("Undo the automatic layout.", result)
        self.assertNotIn("internal details", result)
        self.assertEqual(self.events, [("wait", "layout"), ("mode", "Focus")])
        self.events.clear()
        self.launch(saved, layout_only=True)
        self.assertEqual(self.events, [("layout", "layout")])

    def test_path_syntax_and_createprocess_arguments(self):
        for path in (r"\\nas\share\App.exe", r"\\?\C:\Apps\App.exe", r"C:App.exe", r"C:\..\App.exe",
                     r"C:\Apps\App.lnk", r"C:\Apps\Launch.cmd", 'C:\\Apps\\App.exe "--flag"', "x" * 300):
            with self.subTest(path=path), self.assertRaises(ValueError):
                ws._exe_path(path)
        app = PureWindowsPath(r"C:\Test Path\Tool.exe")
        with patch.object(ws.subprocess, "Popen") as popen:
            # Bypass this class's launch mock and assert the production invocation.
            START(app)
        popen.assert_called_once_with([str(app)], executable=str(app), cwd=str(app.parent), shell=False)


CONFIRM = ws._confirm
WAIT = ws._wait_for_layout
START = ws._start
CHECK_EXE = ws._checked_exe


class NativeChecks(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows file pinning")
    def test_checks_a_real_local_file_without_launching_it(self):
        path = Path(scratch.name) / "Workspace Test.exe"
        shutil.copyfile(sys.executable, path)
        with CHECK_EXE(str(path)) as (checked, stamp):
            self.assertTrue(checked.samefile(path))
            self.assertEqual(len(stamp), 6)
            with self.assertRaises(OSError):
                path.rename(path.with_name("Moved.exe"))
        times = path.stat()
        with path.open("r+b") as stream:
            stream.write(b"XX")
        os.utime(path, ns=(times.st_atime_ns, times.st_mtime_ns))
        with CHECK_EXE(str(path)) as (_, updated):
            self.assertEqual(stamp[:5], updated[:5])
            self.assertNotEqual(stamp[5], updated[5])
        with self.assertRaisesRegex(ValueError, "Pick the executable again"):
            with CHECK_EXE(str(path)):
                raise ValueError(ws._REPICK)
        path.unlink()
        with self.assertRaises(ValueError):
            with CHECK_EXE(str(path)):
                self.fail("A removed file cannot be checked")

    @unittest.skipUnless(os.name == "nt", "Windows file pinning")
    def test_large_approved_executable_still_verifies(self):
        path = Path(scratch.name) / "Synthetic Large.exe"
        with path.open("wb") as stream:
            stream.truncate(513 * 1024**2)
        try:
            with CHECK_EXE(str(path)) as (_, stamp):
                self.assertEqual(stamp[3], 513 * 1024**2)
            with CHECK_EXE(str(path)) as (_, current):
                self.assertEqual(stamp, current)
        finally:
            path.unlink()

    @unittest.skipUnless(os.name == "nt", "Windows desktop bridge")
    def test_normal_bridge_entrypoints(self):
        app = runpy.run_path(str(ROOT / "lanes_app.pyw"))
        api = app["API"]
        with patch.object(api, "_open_exe", return_value=None):
            self.assertIsNone(api.workspace210_pick())
        with patch.object(ws, "state", return_value={"workspaces": []}) as state:
            self.assertEqual(api.workspace210_state(), {"workspaces": []})
        state.assert_called_once_with()
        with patch.object(ws, "launch", return_value="Done") as launch:
            self.assertEqual(api.workspace210_launch("id", "revision"), "Done")
        launch.assert_called_once_with("id", "revision", api.activate, False)


if __name__ == "__main__":
    try:
        unittest.main(argv=[sys.argv[0]], exit=False).result.wasSuccessful() or sys.exit(1)
    finally:
        scratch.cleanup()
