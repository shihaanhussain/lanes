"""Offline checks for the packaged PDF gate. No embedded Python is launched."""
from contextlib import redirect_stdout
import hashlib
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import call, patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import packaged_pdf as runner


class VerdictTests(unittest.TestCase):
    def test_forms_require_full_count_and_exact_ok(self):
        for count, status, accepted in (
            (0, "OK", False), (1, "OK", False), (27, "OK", False),
            (28, "OK", True), (31, "OK", True), (28, "NOT OK", False),
            (28, "OK (skipped=1)", False), (28, "FAILED", False),
        ):
            with self.subTest(count=count, status=status):
                output = f"Ran {count} tests in 0.123s\n\n{status}\n"
                self.assertEqual(runner.verdict("pdf_forms_test", 0, output), accepted)

    def test_exit_status_and_diagnostics_override_success_marker(self):
        name = "pdf_choice_render"
        output = "PASS Windows choice pixels\n"
        self.assertTrue(runner.verdict(name, 0, output))
        self.assertFalse(runner.verdict(name, 1, output))
        for diagnostic in ("SKIP", "skipped", "FAIL", "Failed", "Traceback"):
            with self.subTest(diagnostic=diagnostic):
                self.assertFalse(runner.verdict(name, 0, diagnostic + "\n" + output))

    def test_tools_require_every_scenario(self):
        with patch.dict(runner.CHECKS, runner.TOOLS):
            for name, markers in runner.TOOLS.items():
                self.assertTrue(runner.verdict(name, 0, "\n".join(markers)))
                for i in range(len(markers)):
                    with self.subTest(name=name, missing=markers[i]):
                        partial = "\n".join(markers[:i] + markers[i+1:])
                        self.assertFalse(runner.verdict(name, 0, partial))

    def test_windows_require_final_evidence(self):
        for name, early in (("file_tools_window", "PASS list selections"),
                            ("pdf_compare_window", "PASS extracted amount")):
            with self.subTest(name=name):
                self.assertFalse(runner.verdict(name, 0, early))
                markers = runner.CHECKS[name]
                self.assertTrue(runner.verdict(name, 0, "\n".join(markers)))
                for i in range(len(markers)):
                    partial = "\n".join(markers[:i] + markers[i+1:])
                    self.assertFalse(runner.verdict(name, 0, partial), markers[i])


    @patch.object(sys, "argv", ["packaged_pdf.py", "--native-dialogs"])
    @patch.object(subprocess, "run")
    def test_native_dialogs_require_their_own_evidence(self, launch):
        for name, (flag, marker) in runner.NATIVE.items():
            with self.subTest(name=name), redirect_stdout(io.StringIO()):
                output = "\n".join(runner.CHECKS[name])
                def accepts(rows):
                    data = "\r\n".join([output, *rows]).encode()
                    launch.return_value = subprocess.CompletedProcess([], 0, stdout=data)
                    return runner.one(Path("fixture"), name)
                self.assertFalse(accepts([]))
                self.assertIn(flag, launch.call_args.args[0])
                cancel = runner.CANCEL[name]
                rows = [cancel, "PASS actual Windows Save As and independent disk readback"]
                if name == "pdf_compare_window":
                    rows = [marker + " " + item for item in runner.SELECTED]
                    rows.insert(2, cancel)
                    self.assertFalse(accepts(rows[:-1] + rows[:1]))
                self.assertTrue(accepts(rows))
                self.assertFalse(accepts(rows + [cancel]))
                self.assertFalse(accepts(rows[::-1]))
                for index in range(len(rows)):
                    self.assertFalse(accepts(rows[:index] + rows[index+1:]))


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.archive = Path(folder.name) / "build.zip"
        self.target = Path(folder.name) / "destination"

    def test_wrong_digest_stops_before_zip_read(self):
        self.archive.write_bytes(b"not a ZIP")
        with self.assertRaisesRegex(ValueError, "digest"):
            runner.extract(self.archive, "0" * 64, self.target)
        self.assertFalse(self.target.exists())

    def test_invalid_names_rejected_before_any_extraction(self):
        for invalid in ("build/../../escape", "build/../escape", "other/asset",
                        "/build/asset", "build/asset:stream", r"other\asset", "BUILD/ASSET",
                        "build/ASSET"):
            with self.subTest(invalid=invalid):
                with ZipFile(self.archive, "w") as bundle:
                    bundle.writestr("build/asset", b"fixture")
                    bundle.writestr(invalid, b"unsafe")
                digest = hashlib.sha256(self.archive.read_bytes()).hexdigest()
                with self.assertRaisesRegex(ValueError, "path"):
                    runner.extract(self.archive, digest, self.target)
                self.assertFalse(self.target.exists())


class ContinuationTests(unittest.TestCase):
    @patch.object(runner, "one")
    def test_fail_timeout_and_launch_error_do_not_hide_later_results(self, one):
        names = list(runner.CHECKS)
        one.side_effect = [False, subprocess.TimeoutExpired("fixture", 1, output=b"partial output"),
                           OSError("cannot start")] + [True] * (len(names)-3)
        with redirect_stdout(io.StringIO()) as log:
            self.assertEqual(runner.run(Path("fixture")), 1)
        self.assertEqual(one.call_args_list, [call(Path("fixture"), n) for n in names])
        self.assertIn("partial output", log.getvalue())
        self.assertIn("cannot start", log.getvalue())
        for name in names[:3]:
            self.assertIn("FAIL " + name, log.getvalue())
        self.assertIn("PASS " + names[-1], log.getvalue())

    @patch.object(runner, "one", return_value=True)
    def test_success_requires_running_entire_set(self, one):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(runner.run(Path("fixture")), 0)
        self.assertEqual(one.call_count, len(runner.CHECKS))


if __name__ == "__main__":
    unittest.main()
