"""Offline failure injection. No installed copy, Windows integration or update keys."""
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "build")]
import setup_files
import setup_window
with patch.dict(sys.modules, update_signature=MagicMock()):
    import updater


class Recovery(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def test_interrupted_replace(self):
        source = self.folder / "source"
        source.write_bytes(b"new")
        dest = self.folder / "fixture.lnk"
        replace = setup_files.os.replace
        for existing in (True, False):
            for blocked in (False, True):
                if existing:
                    dest.write_bytes(b"original")
                else:
                    dest.unlink(missing_ok=True)
                before = dest.stat().st_ino if existing else None

                def interrupt(src, target):
                    if src.suffix == ".bak":
                        return replace(src, target)
                    if blocked:
                        raise PermissionError("locked")
                    replace(src, target)
                    raise KeyboardInterrupt

                with self.subTest(existing=existing, blocked=blocked), patch.object(
                        setup_files, "winreg"), patch.object(setup_files.os, "replace", interrupt):
                    with self.assertRaises(PermissionError if blocked else KeyboardInterrupt):
                        setup_files.commit({dest: source}, [], None, "fixture", {})
                    if existing:
                        self.assertEqual(dest.read_bytes(), b"original")
                        if blocked:
                            self.assertEqual(before, dest.stat().st_ino)
                    else:
                        self.assertFalse(dest.exists())
                    self.assertFalse(list(self.folder.glob(".lanes-*")))

    def test_partial_registration(self):
        link = self.folder / "old.lnk"
        added = self.folder / "added.lnk"
        source = self.folder / "new.lnk"
        source.write_bytes(b"new")
        link.write_bytes(b"old")
        original = {"DisplayVersion": ("1", 1)}
        for error in (PermissionError, ValueError, KeyboardInterrupt):
            with self.subTest(error=error), patch.object(setup_files, "winreg") as reg:
                state = original.copy()

                def read(key, name):
                    if name not in state:
                        raise FileNotFoundError
                    return state[name]

                def write(key, name, reserved, kind, value):
                    if name == "Publisher":
                        raise error("interrupted")
                    state[name] = (value, kind)

                reg.QueryValueEx.side_effect = read
                reg.SetValueEx.side_effect = write
                reg.DeleteValue.side_effect = lambda key, name: state.pop(name, None)
                with self.assertRaises(error):
                    setup_files.commit({link: source, added: source}, [], None, "fixture",
                                       dict(DisplayVersion="2", DisplayName="Lanes", Publisher="Lanes"))
                self.assertEqual(state, original)
                self.assertEqual(link.read_bytes(), b"old")
                self.assertFalse(added.exists())
                self.assertEqual(set(self.folder.iterdir()), {source, link})

    def test_interrupt_at_final_probe(self):
        rt = setup_window.rt
        app = self.folder / "app"
        src = self.folder / "src"
        runtime = self.folder / "runtime"
        for folder in (app, src, runtime):
            folder.mkdir()
            (folder / "lanes_app.pyw").write_text('VERSION = "1.0.0"')
        for name in ("python.exe", "pythonw.exe", rt.RUNTIME_MARK):
            (runtime / name).touch()
        (app / "prior").touch()
        with patch.multiple(rt, INSTALL_ROOT=self.folder, APP_DIR=app, SRC=src,
                            START_MENU_LNK=self.folder / "menu.lnk", STARTUP_LNK=self.folder / "start.lnk",
                            running=lambda: [], desktop_dir=lambda: self.folder,
                            winreg=MagicMock(), make_shortcut=MagicMock(), refresh_helper=MagicMock()), \
                patch.object(setup_files, "winreg"), patch.object(sys, "executable", str(runtime / "python.exe")), \
                patch.object(rt.subprocess, "run", side_effect=[MagicMock(returncode=42), KeyboardInterrupt]):
            with self.assertRaises(KeyboardInterrupt):
                rt.install("repair")
        self.assertTrue((app / "prior").is_file())
        self.assertFalse(list(self.folder.glob(".app-*")))

    def test_interrupted_download(self):
        dest = self.folder / "download.zip"
        dest.write_bytes(b"prior")
        rel = dict(url="https://example.invalid/fixture.zip", sha_url="fixture", size=50)
        with patch.object(updater, "_valid", return_value=True), patch.object(
                updater, "_get", return_value=b"0"*64), patch.object(
                updater, "_open", return_value=io.BytesIO(b"partial")):
            with self.assertRaises(TimeoutError):
                updater.download(rel, dest, MagicMock(side_effect=TimeoutError))
        self.assertEqual(dest.read_bytes(), b"prior")
        self.assertEqual(list(self.folder.iterdir()), [dest])

    def test_keyboard_recovery(self):
        ui = MagicMock()
        ui.events.empty.return_value = False
        ui.events.get.return_value = False, "Interrupted"
        back = MagicMock()
        ui.button.side_effect = [back, MagicMock()]
        setup_window.Setup.poll(ui, "update")
        back.focus_set.assert_called_once_with()
        self.assertEqual(ui.button.call_args_list[0].args[2], ui.again)


if __name__ == "__main__":
    unittest.main()
