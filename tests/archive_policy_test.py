"""Standalone policy checks. Use only made-up file names and temporary parts."""
from pathlib import Path
from types import SimpleNamespace
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import archive_policy as policy


class Parts(unittest.TestCase):
    def setUp(self):
        root = Path(sys.argv[2])
        root.mkdir(exist_ok=True, parents=True)
        self.scratch = tempfile.TemporaryDirectory(dir=root)
        self.addCleanup(self.scratch.cleanup)
        self.root = Path(self.scratch.name)

    def files(self, *names):
        paths = [self.root / name for name in names]
        for p in paths:
            p.write_bytes(b"test")
        return paths

    def check_parts(self, stem, *names):
        paths = self.files(*names)
        for p in paths:
            self.assertEqual(policy.resolve_parts(p), (list(map(str, paths)), stem))

    def test_single(self):
        self.check_parts("My data.v1", "My data.v1.7Z")
        self.check_parts("Stuff", "Stuff.RAR")

    def test_split(self):
        self.check_parts("demo", "demo.7z.001", "demo.7z.002", "demo.7z.003")
        self.check_parts("demo", "demo.part01.rar", "demo.part02.RAR")
        self.check_parts("other", "other.RAR", "other.r00", "other.r01")
        self.check_parts("many", *(f"many.part{i}.rar" for i in range(1, 12)))

    def test_gaps(self):
        for a, b, need in [("a.7z.001", "a.7z.003", "a.7z.002"),
                           ("b.part1.rar", "b.part3.rar", "b.part2.rar"),
                           ("c.rar", "c.r01", "c.r00")]:
            paths = self.files(a, b)
            with self.assertRaisesRegex(ValueError, need):
                policy.resolve_parts(paths[0])

    def test_no_first_part(self):
        for part in self.files("a.7z.002", "b.part3.rar", "c.r00"):
            with self.assertRaisesRegex(ValueError, "Missing"):
                policy.resolve_parts(part)

    def test_numbers_and_names(self):
        for part in self.files("a.7z.000", "b.part0.rar", "b.part1.rar",
                               "c.part1.rar", "c.part01.rar", "d.7z.001", "d.7z.0002",
                               "e.7z.999999", "f.bin", "g.7z.01"):
            with self.assertRaises(ValueError):
                policy.resolve_parts(part)

    def test_volume_limit_before_gap_scan(self):
        within, over = self.files("max.7z.4096", "over.7z.4097")
        with self.assertRaisesRegex(ValueError, "Missing max.7z.0001"):
            policy.resolve_parts(within)
        with self.assertRaisesRegex(ValueError, "4096"):
            policy.resolve_parts(over)

    def test_not_regular(self):
        first, = self.files("a.part1.rar")
        (self.root/"a.part2.rar").mkdir()
        for path in (first, self.root/"missing.7z", r"\\server\folder\file.rar"):
            with self.assertRaises(ValueError):
                policy.resolve_parts(path)
        info = SimpleNamespace(st_mode=stat.S_IFREG, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
        with patch.object(policy.os, "stat", return_value=info):
            with self.assertRaises(ValueError):
                policy.resolve_parts(first)


def record(name, kind="file", size=0):
    return {"name": name, "kind": kind, "size": size}


class Entries(unittest.TestCase):
    def test_valid_and_ordered(self):
        rows = [record(r"Folder\file.txt", size=7), record("Folder/", "dir"), record("東京/📄.txt")]
        before = [r.copy() for r in rows]
        self.assertEqual(policy.validate(rows), [record("Folder/file.txt", size=7), record("Folder", "dir"), rows[-1]])
        self.assertEqual(rows, before)

    def test_unsafe(self):
        names = ["", ".", "..", "../x", "a/../../b", "a//b", r"a\..\b", "/a", "//server/share",
                 r"\\?\C:\x", r"\\server\share", "D:/abc", "D:abc", "a/file:zone", "con", "nul.txt",
                 "a/prn.exe", "LPT1 .txt", "COM¹.txt", "conout$", "a.", "b ", "NUL.", "file\x00.txt",
                 "folder\u0002", "bad*", "a/PROGRA~1/a", "x"*241]
        rows = [record(n) for n in names] + [record("link", "symlink"), record("h", "hardlink"),
                                              record("j", "junction"), record("b", "blocked")]
        self.assertTrue(all(r["kind"] == "blocked" for r in policy.validate(rows)))

    def test_duplicate_and_collision(self):
        rows = [record("A"), record("a"), record("A/f"), record("a/", "dir"),
                record("B/f"), record("b"), record("B/", "dir"), record("B/", "dir"),
                record("Café"), record("Cafe\u0301"), record("root/", "dir"), record("root")]
        self.assertEqual([r["kind"] for r in policy.validate(rows)],
                         ["file", "blocked", "blocked", "blocked", "file", "blocked", "dir",
                          "blocked", "file", "blocked", "dir", "blocked"])

    def test_limits(self):
        for bad in [None, -1, 0.5, "1", True, 2**63]:
            with self.assertRaises(ValueError):
                policy.validate([record("f", size=bad)])
        with self.assertRaises(ValueError):
            policy.validate([record("a", size=policy.MAX_BYTES), record("b", size=1)])
        with self.assertRaises(ValueError):
            policy.validate([record("a/" * policy.MAX_DEPTH + "f")])
        with self.assertRaises(ValueError):
            policy.validate(record("f") for _ in range(policy.MAX_ENTRIES+1))
        self.assertEqual(policy.validate([record("a", size=policy.MAX_BYTES)])[0]["kind"], "file")


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]], verbosity=2)

