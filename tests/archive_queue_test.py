"""Deterministic archive writer and queue tests with no decoder or external data.
Usage: python -B tests/archive_queue_test.py <source> <scratch>
"""
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
ROOT = Path(sys.argv[2]).resolve()
ROOT.mkdir(parents=True, exist_ok=True)
os.environ["LANES_HOME"] = str(ROOT / "queue-profile")
os.environ["LANES_DB"] = str(ROOT / "queue-profile" / "test.db")
decoder = ModuleType("archive_reader")
with patch.dict(sys.modules, {"archive_reader": decoder}):
    import archive_jobs as jobs


def entry(name="sub/result.txt", size=4, kind="file"):
    return dict(name=name, size=size, kind=kind)


def normal(parts, begin, write, end, check):
    if begin(0, entry()):
        write(b"ok")
        write(b"ay")
        end()


def until_idle():
    deadline = time.monotonic() + 10
    while jobs.busy():
        if time.monotonic() > deadline:
            raise AssertionError("Archive queue did not finish")
        time.sleep(0.01)


class Writer(unittest.TestCase):
    def setUp(self):
        until_idle()
        self.work = tempfile.TemporaryDirectory(dir=ROOT)
        self.root = Path(self.work.name)
        self.archive = self.root / "sample.7z"
        self.archive.write_bytes(b"archive")
        self.out = self.root / "out"
        self.out.mkdir()
        self.pause = threading.Event()
        self.resume = threading.Event()
        self.addCleanup(self.work.cleanup)
        self.addCleanup(until_idle)
        self.addCleanup(self.resume.set)
        decoder.scan = lambda parts: [entry()]
        decoder.stream = normal
        # Only usage reports are synthetic. All writes use real temporary files.
        self.free = jobs.RESERVE + 4096
        usage = patch.object(jobs.shutil, "disk_usage",
                             side_effect=lambda folder: SimpleNamespace(free=self.free))
        usage.start()
        self.addCleanup(usage.stop)

    def scan(self):
        return jobs.scan(str(self.archive))["id"]

    def test_review_discard(self):
        decoder.scan = lambda parts: [entry(str(i)+".txt") for i in range(10000)]
        ref=self.scan()
        self.assertIn(ref,jobs._plans)
        jobs.discard(ref)
        self.assertFalse(jobs._plans)
        with self.assertRaises(ValueError):
            jobs.add(ref,str(self.out),[0])

    def add(self):
        return jobs.add(self.scan(), str(self.out), [0])

    def get(self, key):
        return next(j for j in jobs.jobs() if j["id"] == key)

    def completed(self, key, status):
        until_idle()
        j = self.get(key)
        self.assertEqual(j["status"], status, j)
        self.assertTrue(all(not k.startswith("_") for k in j))
        self.assertFalse(list(self.out.glob(".lanes-extract-*")))
        return j

    def failed(self, key, reason):
        j = self.completed(key, "failed")
        self.assertIn(reason.lower(), j["message"].lower(), j)
        self.assertFalse(list(self.out.iterdir()))

    def stalled(self, parts, begin, write, end, check):
        if begin(0, entry()):
            write(b"ok")
            self.pause.set()
            if not self.resume.wait(10):
                raise RuntimeError("Timed out waiting for the queue test")
            write(b"ay")
            end()

    def test_cancel_queued_and_running_then_continue(self):
        decoder.stream = self.stalled
        first = self.add()
        self.assertTrue(self.pause.wait(5))
        second = self.add()
        last = self.add()
        self.assertEqual(self.get(first)["done"], 2)
        self.assertEqual(self.get(second)["status"], "waiting")
        self.assertEqual(self.get(last)["status"], "waiting")
        self.assertFalse((self.out / "sample").exists())
        self.assertTrue(jobs.cancel(second))
        self.assertFalse(jobs.cancel(second))
        self.assertTrue(jobs.cancel(first))
        self.resume.set()
        self.completed(first, "cancelled")
        self.completed(second, "cancelled")
        self.completed(last, "done")
        self.assertFalse(jobs.cancel(last))
        self.assertEqual((self.out / "sample/sub/result.txt").read_bytes(), b"okay")
        self.assertEqual(len(list(self.out.iterdir())), 1)

    def test_queue_limit(self):
        decoder.stream = self.stalled
        first = self.add()
        self.assertTrue(self.pause.wait(5))
        all_ids = [first] + [self.add() for _ in range(7)]
        with self.assertRaisesRegex(ValueError, "Wait"):
            self.add()
        for key in all_ids:
            self.assertTrue(jobs.cancel(key))
        self.resume.set()
        for key in all_ids:
            self.completed(key, "cancelled")
        self.assertFalse(list(self.out.iterdir()))

    def test_corruption_after_last_byte(self):
        def corrupt(*args):
            normal(*args)
            raise ValueError("CRC failure")
        decoder.stream = corrupt
        self.failed(self.add(), "CRC failure")

    def test_short_or_excess_output(self):
        for chunk, reason in [(b"abc", "incomplete"), (b"abcde", "exceeded")]:
            def malformed(parts, begin, write, end, check):
                if begin(0, entry()):
                    write(chunk)
                    end()
            decoder.stream = malformed
            self.failed(self.add(), reason)

    def test_entry_mismatch_and_missing(self):
        decoder.stream = lambda p, begin, *rest: begin(0, entry("../new.txt"))
        self.failed(self.add(), "changed")
        decoder.stream = lambda *args: None
        self.failed(self.add(), "incomplete")

    def test_archive_changed_during_scan(self):
        def replace(parts):
            self.archive.write_bytes(b"changed archive")
            return [entry()]
        decoder.scan = replace
        with self.assertRaisesRegex(ValueError, "changed"):
            self.scan()

    def test_archive_changed_after_scan(self):
        ref = self.scan()
        self.archive.write_bytes(b"changed archive")
        self.failed(jobs.add(ref, str(self.out), [0]), "changed")

    def test_archive_changed_after_stream(self):
        def replace(*args):
            normal(*args)
            self.archive.write_bytes(b"new data")
        decoder.stream = replace
        self.failed(self.add(), "changed")

    def test_preflight_reserve_and_exact_fit(self):
        ref = self.scan()
        self.free = jobs.RESERVE + 3
        with self.assertRaisesRegex(ValueError, "space"):
            jobs.add(ref, str(self.out), [0])
        self.assertFalse(list(self.out.iterdir()))
        self.free = jobs.RESERVE + 4
        self.completed(jobs.add(ref, str(self.out), [0]), "done")
        with self.assertRaises(ValueError):
            jobs.add(ref, str(self.out), [0])

    def test_midstream_reserve(self):
        decoder.stream = self.stalled
        key = self.add()
        self.assertTrue(self.pause.wait(5))
        self.free = jobs.RESERVE + 1
        self.resume.set()
        self.failed(key, "space")
        self.assertEqual(self.get(key)["done"], 2)

    def test_space_lost_before_publish(self):
        def fill(*args):
            normal(*args)
            self.free = jobs.RESERVE - 1
        decoder.stream = fill
        self.failed(self.add(), "space")

    def test_no_clobber_and_mark(self):
        existing = self.out / "sample"
        existing.mkdir()
        old = existing / "keep.txt"
        old.write_bytes(b"mine")
        mark = b"[ZoneTransfer]\r\nZoneId=3\r\n"
        Path(str(self.archive) + ":Zone.Identifier").write_bytes(mark)
        done = self.completed(self.add(), "done")
        target = Path(done["destination"])
        self.assertEqual(target, self.out / "sample (2)")
        self.assertEqual(old.read_bytes(), b"mine")
        extracted = target / "sub/result.txt"
        self.assertEqual(extracted.read_bytes(), b"okay")
        self.assertEqual(Path(str(extracted) + ":Zone.Identifier").read_bytes(), mark)

    def test_unsafe_and_selective_extraction(self):
        rows = [entry(), entry("../escape"), entry("second"), entry("folder", 0, "dir"),
                entry("sub/RESULT.txt"), entry("link", 0, "blocked")]
        decoder.scan = lambda parts: rows
        plan = jobs.scan(str(self.archive))
        self.assertEqual([x["kind"] for x in plan["rows"]],
                         ["file", "blocked", "file", "dir", "blocked", "blocked"])
        for invalid in ([], [1], [0, 3], [0, 4], [5], [0, 0], [-1], [6], ["0"], [False], None):
            with self.assertRaises(ValueError):
                jobs.add(plan["id"], str(self.out), invalid)
        def select(parts, begin, write, end, check):
            for i, row in enumerate(rows):
                if begin(i, row):
                    write(b"okay")
                    end()
        decoder.stream = select
        key = jobs.add(plan["id"], str(self.out), [2])
        result = self.completed(key, "done")
        self.assertEqual((result["total"], result["done"]), (4, 4))
        self.assertEqual([p.relative_to(self.out).as_posix() for p in self.out.rglob("*") if p.is_file()],
                         ["sample/second"])


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]], verbosity=2)

