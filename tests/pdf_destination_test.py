"""Windows-only publication tests using isolated folders and synthetic payloads."""
import _winapi
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
PDF = b"%PDF-1.7\n%%EOF"


class DestinationTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="lanes-pdf-")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.saved = self.root / "new PDF"
        self.saved.mkdir()
        self.target = self.saved / "R\u00e9sum\u00e9.PDF"
        env = patch.dict(os.environ, LANES_HOME=str(self.root/"home"), LANES_DB=str(self.root/"home/db"))
        env.start()
        self.addCleanup(env.stop)
        import pdf_destination
        self.dest = pdf_destination

    def test_exact_size_and_unicode(self):
        data = PDF.ljust(8 * 1024**2, b" ")
        self.assertIsNone(self.dest.publish(str(self.target), data))
        self.assertEqual(self.target.read_bytes(), data)
        self.assertEqual(list(self.saved.iterdir()), [self.target])

    def test_validation(self):
        for data in (None, b"", b"not a pdf", bytearray(PDF), PDF.ljust(8 * 1024**2 + 1, b" ")):
            with self.assertRaises(ValueError):
                self.dest.publish(self.target, data)
        for name in ("NUL.pdf", "con.pdf", "COM1.pdf", "LPT\u00b2.pdf", "a.pdf:evil.pdf",
                     "a.exe", "sub.\\a.pdf", "abc?.pdf", "test\0.pdf", ".pdf", "..\\a.pdf"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.dest.publish(str(self.saved) + "\\" + name, PDF)
        for path in (None, "a.pdf", r"\\host\share\file.pdf", r"\\?\C:\file.pdf", r"C:file.pdf"):
            with self.assertRaises(ValueError):
                self.dest.publish(path, PDF)
        self.assertEqual(list(self.saved.iterdir()), [])

    def test_occupied(self):
        for content in (b"", b"another file"):
            self.target.write_bytes(content)
            with self.assertRaises(FileExistsError):
                self.dest.publish(self.target, PDF)
            self.assertEqual(self.target.read_bytes(), content)
        self.assertEqual(list(self.saved.iterdir()), [self.target])

    def test_race_and_parent_pin(self):
        publish = self.dest.fp._publish_recovery
        def compete(handle, target):
            with self.assertRaises(OSError):
                self.saved.rename(self.root / "moved")
            self.assertFalse(target.exists())
            target.write_bytes(b"other")
            return publish(handle, target)
        with patch.object(self.dest.fp, "_publish_recovery", compete), self.assertRaises(FileExistsError):
            self.dest.publish(self.target, PDF)
        self.assertEqual(self.target.read_bytes(), b"other")
        self.assertEqual(list(self.saved.iterdir()), [self.target])

    def test_file_wrapper_failure(self):
        with patch.object(os, "fdopen", side_effect=OSError("no buffer")), self.assertRaises(OSError):
            self.dest.publish(self.target, PDF)
        self.assertEqual(list(self.saved.iterdir()), [])

    def test_flush_failure_preserves_unrelated_temp(self):
        other = self.saved / ".lanes-12345678.part"
        other.write_bytes(b"untouched")
        with patch.object(os, "fsync", side_effect=OSError("full")), self.assertRaises(OSError):
            self.dest.publish(self.target, PDF)
        self.assertEqual(list(self.saved.iterdir()), [other])
        self.assertEqual(other.read_bytes(), b"untouched")

    def test_stage_collision_never_discards_an_existing_file(self):
        other = self.saved / (".lanes-" + "a" * 32 + ".part")
        other.write_bytes(b"unrelated")
        with patch.object(self.dest.uuid, "uuid4") as token:
            token.return_value.hex = "a" * 32
            with self.assertRaises(OSError):
                self.dest.publish(self.target, PDF)
        self.assertEqual(list(self.saved.iterdir()), [other])
        self.assertEqual(other.read_bytes(), b"unrelated")

    def test_junction_ancestor(self):
        link = self.root / "redirect"
        _winapi.CreateJunction(str(self.saved), str(link))
        with self.assertRaises(ValueError):
            self.dest.publish(link / "out.pdf", PDF)
        self.assertEqual(list(self.saved.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
