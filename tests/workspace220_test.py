"""Workspace Plus restore checks using only synthetic profiles and native stand-ins."""
from contextlib import contextmanager
import ctypes
import os
from pathlib import Path, PureWindowsPath
import runpy
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
scratch = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.update(LANES_HOME=scratch.name, LANES_DB=str(Path(scratch.name) / "lanes.db"))

import store
import workspace210 as ws
import workspace220 as plus
from workspace220_data import folder_path

FOLDER = r"C:\Workspace Fixtures\Notes & Drafts"
APP = r"C:\Workspace Fixtures\Editor.exe"
DEVICE = {"id": "fixture-headset", "label": "Test headset"}


class WorkspacePlusTests(unittest.TestCase):
    def setUp(self):
        for key in (ws.KEY, store.WORKSPACE210_APPROVAL, ws.window_layouts.UNDO):
            store.delete(key)
        ws._picks.clear()
        plus._picks.clear()
        self.stamp = [1, 2, 3]
        self.provider = Mock()
        self.provider.choices.return_value = [DEVICE]
        self.provider.snapshot.return_value = {DEVICE["id"]}
        self.enterContext(patch.object(plus, "_devices", self.provider))
        self.enterContext(patch.object(plus, "checked_folder", self.checked_folder))
        self.enterContext(patch.object(ws, "_checked_exe", self.checked_app))
        self.enterContext(patch.object(ws, "_layouts", return_value=[
            dict(id="desk", name="Desk", automatic=False, mode=None)]))
        self.enterContext(patch.object(ws.lanes, "profiles", return_value={"Focus": {}}))
        self.confirm = self.enterContext(patch.object(ws, "_confirm", return_value=True))
        self.effects = Mock()
        self.effects.activate.return_value = "Focus"
        self.effects.layout.return_value = "Moved 1 window."
        self.enterContext(patch.object(ws, "_start", self.effects.app))
        self.enterContext(patch.object(plus, "open_folder", self.effects.folder))
        self.enterContext(patch.object(ws, "_wait_for_layout", self.effects.wait))
        self.enterContext(patch.object(ws.window_layouts, "apply", self.effects.layout))

    @contextmanager
    def checked_folder(self, path):
        self.assertEqual(path, FOLDER)
        yield PureWindowsPath(path), self.stamp

    @contextmanager
    def checked_app(self, path):
        self.assertEqual(path, APP)
        yield PureWindowsPath(path), [1, 2, 3, 4, 5, "a" * 64]

    def save(self, **changes):
        data = dict(id="", revision="", name="Synthetic", apps=[], folders=[],
                    layout="", mode="", devices=[])
        data.update(changes)
        ident = ws.save(data)
        return next(row for row in ws.state()["workspaces"] if row["id"] == ident)

    def folder(self):
        return plus.pick_folder(lambda: FOLDER)

    def restore(self, row, layout=False, mode=False, layout_only=False):
        return ws.launch(row["id"], row["revision"], self.effects.activate, layout_only,
                         options=dict(layout=layout, mode=mode))

    def test_picks_persist_with_native_confirmation_and_explicit_options(self):
        folder = self.folder()
        app = ws.pick(lambda: APP)
        row = self.save(folders=[folder["id"]], apps=[app["id"]], layout="desk", mode="Focus")
        self.assertEqual(self.effects.mock_calls, [])
        plus._picks.clear()
        ws._picks.clear()
        self.assertTrue(ws.state()["workspaces"][0]["folders"][0]["picked"])
        self.confirm.return_value = False
        self.assertEqual(self.restore(row, True, True), "Cancelled.")
        self.assertEqual(self.effects.mock_calls, [])
        self.confirm.return_value = True
        with self.assertRaisesRegex(ValueError, "Choose what to restore"):
            ws.launch(row["id"], row["revision"], self.effects.activate)
        self.assertIn("Confirmed 1 of 1", self.restore(row))
        self.assertEqual([call[0] for call in self.effects.mock_calls], ["app", "folder"])
        self.assertEqual((self.confirm.call_args.args[0]["layout"], self.confirm.call_args.args[0]["mode"]), ("", ""))
        self.effects.reset_mock()
        self.restore(row, True, True)
        self.assertEqual([call[0] for call in self.effects.mock_calls], ["app", "folder", "wait", "layout", "activate"])
        self.effects.reset_mock()
        self.restore(row, layout_only=True)
        self.assertEqual([call[0] for call in self.effects.mock_calls], ["layout"])

    def test_layout_retry_is_independent_of_saved_devices(self):
        row = self.save(layout="desk", devices=[DEVICE["id"]])
        self.provider.snapshot.return_value = set()
        self.assertEqual(self.restore(row, layout_only=True), "Moved 1 window.")
        self.provider.snapshot.assert_not_called()

    def test_large_snapshot_and_unconfirmed_explorer_request(self):
        row = self.save(folders=[self.folder()["id"]], devices=[DEVICE["id"]])
        self.provider.snapshot.return_value.update(str(i) for i in range(3072))
        self.effects.folder.side_effect = OSError("No confirmation")
        self.assertIn("Confirmed 0 of 1", self.restore(row))

    def test_layout_edit_during_confirmation_rejects_restore(self):
        row = self.save(layout="desk", folders=[self.folder()["id"]])
        original = dict(id="desk", rules=[{"x": 20}])
        store.put(ws.window_layouts.SAVED, [original])
        def edit(*args):
            store.put(ws.window_layouts.SAVED, [dict(id="desk", rules=[{"x": 40}])])
            return True
        self.confirm.side_effect = edit
        with self.assertRaisesRegex(ValueError, "changed"):
            self.restore(row, layout=True)
        self.assertEqual(self.effects.mock_calls, [])

    def test_layout_edit_after_launch_does_not_apply_new_positions(self):
        row = self.save(layout="desk", folders=[self.folder()["id"]])
        store.put(ws.window_layouts.SAVED, [dict(id="desk", rules=[{"x": 20}])])
        self.effects.wait.side_effect = lambda _: store.put(ws.window_layouts.SAVED, [dict(id="desk", rules=[])])
        self.assertIn("changed", self.restore(row, layout=True))
        self.effects.layout.assert_not_called()

    def test_changed_folder_prevents_all_launches(self):
        row = self.save(folders=[self.folder()["id"]], apps=[ws.pick(lambda: APP)["id"]])
        self.stamp = [1, 9, 3]
        with self.assertRaisesRegex(ValueError, "Pick the folder again"):
            self.restore(row)
        self.assertEqual(self.effects.mock_calls, [])

    def test_restore_clears_pick_and_keeps_local_undo_and_preferences(self):
        row = self.save(folders=[self.folder()["id"]], layout="desk", devices=[DEVICE["id"]])
        backup = Path(scratch.name) / "workspace-plus.db"
        store.backup(backup)
        undo = {"rows": [{"window": "synthetic"}]}
        store.put(ws.window_layouts.UNDO, undo)
        store.restore(backup)
        restored = ws.state()["workspaces"][0]
        self.assertEqual(store.get(ws.window_layouts.UNDO), undo)
        self.assertEqual(restored["devices"], row["devices"])
        self.assertEqual(restored["folders"], [dict(row["folders"][0], picked=False)])
        self.assertEqual(set(store.get(ws.KEY)[0]["folders"][0]), {"id", "path"})
        with self.assertRaisesRegex(ValueError, "Pick the folder again"):
            self.restore(restored)
        self.assertEqual(self.effects.mock_calls, [])
        self.assertFalse(self.confirm.called)
        picked = self.folder()
        revised = self.save(id=row["id"], revision=row["revision"], folders=[picked["id"]],
                            layout="desk", devices=row["devices"])
        self.assertIn("Confirmed 1", self.restore(revised))

    def test_backup_restore_invalidates_layout_prompt_even_when_workspace_is_unchanged(self):
        row = self.save(layout="desk")
        backup = Path(scratch.name) / "same-workspace.db"
        store.backup(backup)
        store.put(ws.window_layouts.SAVED, [{"id": "e" * 32, "rules": []}])
        before = store.workspace210_snapshot()
        self.confirm.side_effect = lambda *_: bool(store.restore(backup))
        with self.assertRaisesRegex(ValueError, "changed"):
            self.restore(row, layout=True)
        self.assertEqual(store.workspace210_snapshot(), before)
        self.assertEqual(self.effects.mock_calls, [])

    def test_device_snapshot_is_checked_again_after_approval(self):
        row = self.save(folders=[self.folder()["id"]], devices=[DEVICE["id"]])
        self.provider.snapshot.side_effect = [{DEVICE["id"]}, set()]
        with self.assertRaisesRegex(ValueError, "Connect the workspace"):
            self.restore(row)
        self.confirm.assert_called_once()
        self.confirm.reset_mock()
        with patch.object(plus, "_devices", None):
            self.assertEqual(plus._device_choices(), [])
            with self.assertRaisesRegex(ValueError, "Connect the workspace"):
                self.restore(row)
        self.assertFalse(self.confirm.called)
        self.assertEqual(self.effects.mock_calls, [])

    def test_only_bounded_native_picks_and_supported_device_ids_can_save(self):
        picked = self.folder()["id"]
        for fields in (dict(folders=[FOLDER]), dict(folders=[{"path": FOLDER}]),
                       dict(folders=[picked, picked]), dict(folders=["0" * 32] * 9),
                       dict(folders=[picked], devices=["unknown"]),
                       dict(folders=[picked], devices=[DEVICE["id"]] * 2),
                       dict(folders=[picked], devices=["x" * 257])):
            with self.assertRaises(ValueError):
                self.save(**fields)
        for path in (r"\\host\share\notes", r"C:\folder\..\test", r"C:\folder:stream",
                     r"C:\folder.", r"C:folder", "C:\\"):
            with self.assertRaises(ValueError):
                folder_path(path)
        self.provider.choices.return_value = [DEVICE, dict(DEVICE, action="bad"), None,
                                              dict(id=[], label="bad"), dict(id="bad", label="\n")]
        self.assertEqual(plus._device_choices(), [DEVICE])
        self.provider.choices.return_value = [DEVICE] * (plus.MAX_DEVICE_CHOICES + 1)
        with self.assertRaisesRegex(ValueError, "3,073"):
            plus._device_choices()
        self.provider.snapshot.return_value = {str(i) for i in range(3074)}
        with self.assertRaisesRegex(ValueError, "3,073"):
            plus._connected()

    def test_bridge_uses_native_picker_and_honors_cancel(self):
        api = runpy.run_path(str(ROOT / "lanes_app.pyw"))["API"]
        with patch.object(api, "pick_folder", return_value=FOLDER) as pick:
            row = self.save(folders=[api.workspace220_pick_folder()["id"]])
            pick.assert_called_once_with()
        actual_confirm = ACTUAL_CONFIRM
        with patch.object(ws, "_confirm", actual_confirm), \
                patch.object(ctypes.windll.user32, "MessageBoxW", return_value=7) as dialog:
            result = api.workspace220_restore(row["id"], row["revision"], dict(layout=False, mode=False))
        self.assertEqual(result, "Cancelled.")
        self.assertIn(FOLDER, dialog.call_args.args[1])
        self.assertEqual(dialog.call_args.args[3], 0x124)
        from controls import Controls
        self.assertIs(api.device_choices220.__func__, Controls.device_choices220)
        with patch.dict(sys.modules, {"device_events220": self.provider}):
            self.assertEqual(api.device_choices220(), [DEVICE])
        self.assertEqual(self.effects.mock_calls, [])


ACTUAL_CONFIRM = ws._confirm


class NativeFolderTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows folder pinning")
    def test_pins_synthetic_folder_and_rejects_regular_file(self):
        with tempfile.TemporaryDirectory(dir=scratch.name) as directory:
            path = Path(directory) / "Folder & Notes"
            path.mkdir()
            with plus.checked_folder(str(path)) as (checked, stamp):
                self.assertEqual(checked, path)
                self.assertEqual(len(stamp), 3)
                with self.assertRaises(OSError):
                    path.rename(path.with_name("Moved"))
            path.rename(path.with_name("Moved"))
            path.touch()
            with self.assertRaises(ValueError):
                with plus.checked_folder(str(path)):
                    self.fail("Expected a folder.")

    @unittest.skipUnless(os.name == "nt", "Windows Explorer invocation")
    def test_shell_folder_identifiers_preserve_separators(self):
        for path in (r"C:\Fixtures\Notes,2026", r"C:\Fixtures\Notes=2026"):
            shell, ole = Mock(), Mock()
            def parse(raw, context, pointer, flags, attributes):
                self.assertEqual(raw, path)
                pointer._obj.value = 123
            shell.SHParseDisplayName.side_effect = parse
            with patch.object(plus.ctypes, "WinDLL", side_effect=[shell, ole]):
                plus._show_folder(Path(path))
            args = shell.SHOpenFolderAndSelectItems.call_args.args
            self.assertEqual(args[0].value, 123)
            self.assertEqual(args[1:], (0, None, 0))
            ole.CoTaskMemFree.assert_called_once_with(args[0])
        for path in (r"C:\Fixtures\Notes.{01234567-0000-0000-0000-012345678901}",
                     r"C:\Fixtures\Notes.{01234567-0000-0000-0000-012345678901}\Inside"):
            with self.assertRaises(ValueError):
                folder_path(path)

    def test_pins_until_explorer_confirmation_and_times_out(self):
        import sound_modes
        import comtypes.client
        with tempfile.TemporaryDirectory(dir=scratch.name) as directory:
            path = Path(directory) / "Folder"
            path.mkdir()
            def visible(shell, target):
                self.assertEqual(target, path)
                with self.assertRaises(OSError):
                    path.rename(path.with_name("Moved"))
                return True
            with patch.object(comtypes.client, "CreateObject"), patch.object(plus, "_show_folder"), \
                    patch.object(plus, "_visible", side_effect=visible) as seen:
                with plus.checked_folder(str(path)) as (checked, stamp):
                    plus.open_folder(checked)
                seen.assert_called_once()
                seen.side_effect = None
                seen.return_value = False
                with patch.object(plus.time, "monotonic", side_effect=[0, 6]), self.assertRaises(OSError):
                    plus.open_folder(path)


if __name__ == "__main__":
    try:
        unittest.main(argv=[sys.argv[0]], exit=False).result.wasSuccessful() or sys.exit(1)
    finally:
        scratch.cleanup()
