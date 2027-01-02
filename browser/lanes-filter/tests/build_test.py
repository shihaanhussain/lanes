"""Standalone packaging checks. All builds use disposable copies and paths."""
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile


SOURCE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("filter_build", SOURCE / "build.py")
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


class PackageTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.folder = root / "browser" / "lanes-filter"
        self.folder.mkdir(parents=True)
        for name in builder.FILES:
            shutil.copyfile(SOURCE / name, self.folder / name)
        shutil.copyfile(SOURCE.parents[1] / "LICENSE", root / "LICENSE")
        self.dest = root / "filter.zip"
        self.manifest = self.folder / "manifest.json"
        self.enterContext(patch.object(builder, "HERE", self.folder))

    def test_repeatable_runtime_only_and_license(self):
        (self.folder / "private.log").write_bytes(b"not for distribution")
        builder.build(self.dest)
        other = self.dest.with_name("second.zip")
        builder.build(other)
        self.assertEqual(self.dest.read_bytes(), other.read_bytes())
        with ZipFile(self.dest) as bundle:
            self.assertEqual(bundle.namelist(), ["manifest.json", "index.html", "filter.css",
                                                "filter.js", "LanesDots.ttf", "lanes.png", "LICENSE"])
            for name in builder.FILES:
                self.assertEqual(bundle.read(name), (SOURCE / name).read_bytes())
            self.assertEqual(bundle.read("LICENSE"), (SOURCE.parents[1] / "LICENSE").read_bytes())

    def test_never_replace_existing_destination(self):
        self.dest.write_bytes(b"previous build")
        with self.assertRaises(FileExistsError):
            builder.build(self.dest)
        self.assertEqual(self.dest.read_bytes(), b"previous build")

    def test_manifest_constraints(self):
        valid = json.loads(self.manifest.read_bytes())
        for change in ({"manifest_version": 2}, {"minimum_chrome_version": "144"},
                       {"action": dict(valid["action"], default_popup="missing.html")},
                       {"permissions": valid["permissions"] + ["tabs"]},
                       {"host_permissions": ["<all_urls>"]}, {"background": {}},
                       {"content_security_policy": {}}, {"icons": {"128": "unknown.png"}},
                       {"version": "1.0.01"}, {"version": "1.0.65536"}, {"version": "0.0.0"}):
            with self.subTest(change=change):
                self.manifest.write_text(json.dumps(valid | change), encoding="utf-8")
                with self.assertRaises(ValueError):
                    builder.build(self.dest)
                self.assertFalse(self.dest.exists())
        self.manifest.write_text('{"permissions":[],' + json.dumps(valid)[1:], encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            builder.build(self.dest)

    def test_missing_or_wrong_assets(self):
        for name, old, new in (("index.html", b"filter.js", b"other.js"),
                               ("index.html", b"filter.css", b"other.css"),
                               ("filter.css", b"LanesDots.ttf", b"other.ttf"),
                               ("filter.js", None, b" "), ("lanes.png", None, b"wrong"),
                               ("LanesDots.ttf", None, b"wrong")):
            with self.subTest(name=name, replacement=new):
                path = self.folder / name
                original = path.read_bytes()
                path.write_bytes(original.replace(old, new) if old else new)
                with self.assertRaises(ValueError):
                    builder.build(self.dest)
                self.assertFalse(self.dest.exists())
                path.write_bytes(original)
        (self.folder / "lanes.png").unlink()
        with self.assertRaises(FileNotFoundError):
            builder.build(self.dest)
        self.assertFalse(self.dest.exists())

    def test_incomplete_output_removed_and_retry_succeeds(self):
        with patch.object(ZipFile, "writestr", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(OSError, "disk full"):
                builder.build(self.dest)
        self.assertFalse(self.dest.exists())
        with patch.object(ZipFile, "testzip", return_value="filter.js"):
            with self.assertRaisesRegex(ValueError, "Unexpected ZIP"):
                builder.build(self.dest)
        self.assertFalse(self.dest.exists())
        builder.build(self.dest)

    def test_changed_bytes_with_valid_zip_crc_are_rejected(self):
        write = ZipFile.writestr

        def change(bundle, item, data, **kwargs):
            if item.filename == "filter.js":
                data += b"// unexpected"
            return write(bundle, item, data, **kwargs)

        with patch.object(ZipFile, "writestr", change):
            with self.assertRaisesRegex(ValueError, "Incorrect bytes for filter.js"):
                builder.build(self.dest)
        self.assertFalse(self.dest.exists())


if __name__ == "__main__":
    unittest.main()
