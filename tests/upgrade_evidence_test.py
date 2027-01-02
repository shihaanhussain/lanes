"""Offline release gate tests. No signing, installer, remote host or real publication."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from build import upgrade_evidence as proof
from build import release


class Evidence(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.report = self.root/"private.json"
        self.archive = self.root/"Lanes-2.3.0-win64.zip"
        self.paths = [Path(str(self.archive) + suffix) for suffix in ("", ".sha256", ".sig")]
        for p in self.paths:
            p.write_bytes(p.name.encode("ascii"))
        self.good = dict(proof.identity("2.3.0", self.archive), checks=list(proof.CHECKS))

    def check(self, data):
        self.report.write_text(json.dumps(data), "utf8")
        proof.require_upgrade_evidence(self.report, self.archive, "2.3.0")

    def test_only_complete_report(self):
        self.check(self.good)
        for key in self.good:
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.check({k:v for k,v in self.good.items() if k!=key})
        for k, v in (("previous", "2.1.0"), ("version", "2.4.0"), ("previous_sha256","0"*64),
                     ("checks", proof.CHECKS[:-1]), ("checks", list(reversed(proof.CHECKS)))):
            with self.subTest(k=k), self.assertRaises(ValueError):
                self.check({**self.good,k:v})
        with self.assertRaises(ValueError):
            proof.require_upgrade_evidence(None,self.archive,"2.3.0")

    def test_changed_assets(self):
        for path in self.paths:
            saved = path.read_bytes()
            path.write_bytes(saved + b"changed")
            with self.subTest(path=path.name), self.assertRaises(ValueError):
                self.check(self.good)
            path.write_bytes(saved)

    def test_same_and_older_are_not_upgrades(self):
        for version in ("2.2.0","2.1.99","2.2","2.3.0-beta","02.3.0"):
            with self.subTest(version=version), self.assertRaises(ValueError):
                proof.identity(version,self.root/f"Lanes-{version}-win64.zip")

    def test_optimized_interpreter_refused(self):
        result=subprocess.run([sys.executable,"-B","-O",str(ROOT/"tests/live_update_trial.py")],
                              capture_output=True, timeout=20)
        self.assertNotEqual(result.returncode,0)
        self.assertIn(b"requires Python assertions",result.stderr)

    def test_release_refuses_missing_report_before_external_command(self):
        (self.root/"lanes_app.pyw").write_text('VERSION = "2.3.0"\n')
        setup=self.root/"setup.exe"
        setup.write_bytes(b"fixture")
        self.archive.touch()
        with (patch.object(release, "ROOT", self.root),
              patch.object(release, "HERE", self.root/"build"),
              patch.object(release, "bundle_assets", return_value=[setup,setup,*self.paths]),
              patch.object(release, "check_publisher"),
              patch.object(release, "require_release_evidence"),
              patch.object(sys,"argv",["release.py","--dist",str(self.root),"--publish"]),
              patch.object(subprocess, "run") as external):
            with self.assertRaisesRegex(SystemExit,"upgrade-report"):
                release.main()
            external.assert_not_called()


if __name__ == "__main__":
    unittest.main()
