"""Synthetic checks for startup_upgrade_trial. No installer or Windows APIs."""
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile

import startup_upgrade_trial as trial


class UpgradeInputs(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.previous = self.bundle("2.2.0")
        self.current = self.bundle("2.3.0")
        self.signature = Mock()
        self.signature.verify_artifact.return_value = trial.digest(self.previous)
        self.enterContext(patch.dict(sys.modules, update_signature=self.signature))
        self.enterContext(patch.object(trial, "BASE_DIGEST", trial.digest(self.previous)))
        self.run_process = self.enterContext(patch.object(trial.subprocess, "run"))
        self.enterContext(patch.dict(trial.os.environ, SystemRoot=str(self.root)))

    def bundle(self, version):
        path = self.root/f"Lanes-{version}-win64.zip"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr(f"{path.stem}/app/lanes_app.pyw", f'VERSION = "{version}"')
        Path(str(path)+".sha256").write_text(trial.digest(path))
        return path

    def test_two_unmodified_bundles_in_scratch_profile(self):
        def inspect(args, **kwargs):
            root = kwargs["cwd"]
            self.assertEqual(kwargs["env"]["LANES_DB"], str(root/"home/test.db"))
            for archive, version in [(self.previous, "2.2.0"), (self.current, "2.3.0")]:
                entry = root/archive.stem/"app/lanes_app.pyw"
                self.assertEqual(entry.read_text(), f'VERSION = "{version}"')
            if "--upgrade" in args:
                self.assertEqual(Path(args[0]), root/self.current.stem/"py/python.exe")
        self.run_process.side_effect = inspect
        with patch("builtins.print"):
            trial.main(self.current, self.previous)
        self.signature.verify_artifact.assert_called_once_with("2.2.0", self.previous)
        self.assertEqual(self.run_process.call_count, 2)
        self.assertIn("--upgrade", self.run_process.call_args.args[0])

    def test_approval_created_only_after_signed_baseline_upgrade(self):
        root = self.root
        for archive in (self.previous, self.current):
            trial.extract(archive, root, trial.digest(archive))
            (root/archive.stem/"py").mkdir()
            (root/archive.stem/"py/python.exe").touch()
        (root/"StartupTrialMarker.exe").touch()
        (root/"home").mkdir()
        (root/"home/test.db").touch()
        source = root/self.current.stem/"app"
        app, link = root/"local/app", root/"startup.lnk"
        rt = Mock(SRC=source, INSTALL_ROOT=app.parent, APP_DIR=app, START_MENU_LNK=root/"start.lnk",
                  STARTUP_LNK=link)
        rt.read_version = lambda path: path.read_text().split('"')[1]
        rt.installed = lambda: dict(version=rt.read_version(app/"lanes_app.pyw"))
        rt.make_shortcut = lambda path, exe, args, *rest: path.write_text(args)
        setup = Mock()
        phases = []

        def install(action):
            setup.register()  # First update raises the trial's synthetic rollback error.
            shutil.copyfile(source/"lanes_app.pyw", app/"lanes_app.pyw")
            link.write_text("--sign-in")
            return rt.installed()

        def uninstall():
            shutil.rmtree(app)
            link.unlink()
            return "removed"

        def worker(args, **kwargs):
            self.assertEqual(rt.installed()["version"], "2.3.0")
            phases.append(args[-2])
            if phases[-1] == "next":
                (root/"StartupTrialMarker.exe.ran").write_text("1")

        rt.install.side_effect = install
        rt.uninstall.side_effect = uninstall
        self.run_process.side_effect = worker
        with (patch.dict(sys.modules, install_runtime=rt, setup_files=setup, cli=Mock(), browserlink=Mock()),
              patch.object(sys, "path", sys.path.copy()),
              patch.object(sys, "executable", str(source.parent/"py/python.exe")),
              patch("builtins.print") as output):
            trial.trial(root, upgrade=True)
        self.assertEqual(phases, ["initial", "repeat", "disabled", "next", "after-repair"])
        messages = " ".join(call.args[0] for call in output.call_args_list)
        self.assertIn("created delay approval after upgrade", messages)
        self.assertNotIn("preserved approval", messages)

    def test_wrong_signed_digest(self):
        self.signature.verify_artifact.return_value = "0"*64
        with self.assertRaisesRegex(ValueError, "signed baseline"):
            trial.main(self.current, self.previous)
        self.run_process.assert_not_called()

    def test_changed_archives_fail_before_execution(self):
        for archive in (self.current, self.previous):
            with self.subTest(archive=archive.name):
                original = archive.read_bytes()
                archive.write_bytes(original+b"changed")
                with self.assertRaisesRegex(ValueError, "digest mismatch"):
                    trial.main(self.current, self.previous)
                archive.write_bytes(original)
                self.run_process.assert_not_called()

    def test_candidate_cannot_overwrite_baseline(self):
        with zipfile.ZipFile(self.current, "a") as z:
            z.writestr(f"{self.previous.stem}/app/lanes_app.pyw", "unexpected")
        Path(str(self.current)+".sha256").write_text(trial.digest(self.current))
        with self.assertRaisesRegex(ValueError, "Unsafe ZIP member"):
            trial.main(self.current, self.previous)
        self.run_process.assert_not_called()

    def test_wrong_order(self):
        with self.assertRaises(ValueError):
            trial.main(self.previous, self.current)
        self.signature.verify_artifact.assert_not_called()
        self.run_process.assert_not_called()


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
