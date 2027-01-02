"""Deterministic archive writer and queue tests with no decoder or external data.
Usage: python -B tests/archive_queue_test.py <source> <scratch>
"""
from contextlib import closing, nullcontext
import hashlib
import json
import os
import subprocess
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
os.environ["LANES_DB"] = os.environ.get("LANES_ARCHIVE_TEST_DB", str(ROOT / "queue-profile" / "test.db"))
decoder = ModuleType("archive_reader")
with patch.dict(sys.modules, {"archive_reader": decoder}):
    import archive_jobs as jobs


class ReceiptRegistry:
    """Stand in for per-user Windows state using only the disposable profile."""
    HKEY_CURRENT_USER = jobs.winreg.HKEY_CURRENT_USER
    KEY_QUERY_VALUE = jobs.winreg.KEY_QUERY_VALUE
    KEY_SET_VALUE = jobs.winreg.KEY_SET_VALUE
    REG_BINARY = jobs.winreg.REG_BINARY

    def OpenKey(self, hive, name, reserved, access):
        directory = ROOT / "receipt-state" / name.rsplit("\\", 1)[-1]
        if not directory.is_dir():
            raise FileNotFoundError
        return nullcontext(directory)

    def CreateKeyEx(self, hive, name, reserved, access):
        directory = ROOT / "receipt-state" / name.rsplit("\\", 1)[-1]
        directory.mkdir(parents=True, exist_ok=True)
        return nullcontext(directory)

    def SetValueEx(self, key, job, reserved, kind, digest):
        (key / job).write_bytes(digest)

    def DeleteValue(self, key, job):
        (key / job).unlink()


def read_registry(key, job, capacity):
    try:
        with (key / job).open("rb") as source:
            digest = source.read(capacity + 1)
    except FileNotFoundError:
        return b""
    return digest if len(digest) <= capacity else b""


session_read = jobs._read_registry
jobs.winreg = ReceiptRegistry()
jobs._read_registry = read_registry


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
        profile = str(self.root / "profile" / "test.db")
        env = patch.dict(os.environ, LANES_DB=profile, LANES_ARCHIVE_TEST_DB=profile)
        env.start()
        self.addCleanup(env.stop)
        decoder.scan = lambda parts, **kw: [entry()]
        decoder.stream = normal
        # Only usage reports are synthetic. All writes use real temporary files.
        self.free = jobs.RESERVE + 4096
        usage = patch.object(jobs.shutil, "disk_usage",
                             side_effect=lambda folder: SimpleNamespace(free=self.free))
        usage.start()
        self.addCleanup(usage.stop)

    def scan(self):
        return jobs.scan(str(self.archive))["id"]

    def journal_fixture(self):
        return closing(jobs.sqlite3.connect(jobs._journal_path()))

    def crash_stage(self):
        program = """
import os, sys, time
source, scratch, archive, output = sys.argv[1:]
sys.path.insert(0, os.path.join(source, 'tests'))
from archive_queue_test import decoder, jobs
row = dict(name='file.txt', size=4, kind='file')
decoder.scan = lambda parts: [row]
def crash(parts, begin, write, end, check):
    if begin(0, row):
        write(b'data')
        end()
        os._exit(73)
decoder.stream = crash
jobs.add(jobs.scan(archive)['id'], output, [0])
while jobs.busy():
    time.sleep(.01)
"""
        before = set(self.out.iterdir())
        result = subprocess.run([sys.executable, "-B", "-c", program, sys.argv[1], str(ROOT),
                                 str(self.archive), str(self.out)], timeout=20)
        self.assertEqual(result.returncode, 73)
        stage, = (path for path in self.out.iterdir() if path not in before)
        return stage

    def test_abrupt_exit_reports_only_original_stage(self):
        stage = self.crash_stage()
        with self.journal_fixture() as db, db:
            db.executemany("INSERT OR REPLACE INTO stages VALUES (?,?)",
                           [(f"{i:032x}", "invalid") for i in range(65)])
        row, = [j for j in jobs.jobs() if j["destination"] == str(stage)]
        self.assertEqual(row["status"], "failed")
        self.assertIn(str(stage), row["message"])
        self.assertEqual((stage / "file.txt").read_bytes(), b"data")
        stage.rename(self.out / "saved")
        stage.mkdir()
        (stage / "other.txt").write_bytes(b"mine")
        self.assertFalse(any(j["id"] == row["id"] for j in jobs.jobs()))
        self.assertEqual((stage / "other.txt").read_bytes(), b"mine")
        with jobs._journal() as db:
            self.assertFalse(db.execute("SELECT 1 FROM stages WHERE job=?", (row["id"],)).fetchone())

    def reminder_id(self, stage):
        row, = (j for j in jobs.jobs() if j["destination"] == str(stage))
        return row["id"]

    def test_restart_requires_new_selection_and_keeps_old_stage(self):
        stage = self.crash_stage()
        key = self.reminder_id(stage)
        self.assertTrue(self.get(key)["restartable"])
        self.assertNotIn(str(self.archive), repr(self.get(key)))
        self.assertFalse(jobs.busy())
        self.assertEqual(set(self.out.iterdir()), {stage})
        rows = [entry("first.txt"), entry("second.txt")]
        decoder.scan = lambda parts, **kw: rows
        plan = jobs.scan({"restart": key})
        self.assertEqual(plan["destination"], str(self.out))
        self.assertEqual(plan["rows"], rows)
        self.assertNotEqual(plan["id"], key)
        with self.assertRaisesRegex(ValueError, "Choose one"):
            jobs.add(plan["id"], str(self.out), [])
        with self.assertRaisesRegex(ValueError, "temporary extraction"):
            jobs.add(plan["id"], str(stage), [0])
        self.free = jobs.RESERVE + 3
        with self.assertRaisesRegex(ValueError, "space"):
            jobs.add(plan["id"], str(self.out), [0])
        self.assertEqual(set(self.out.iterdir()), {stage})
        self.free += 1

        def select(parts, begin, write, end, check):
            self.assertEqual(len(list(self.out.glob(".lanes-extract-*"))), 2)
            for i, row in enumerate(rows):
                if begin(i, row):
                    write(b"okay")
                    end()

        decoder.stream = select
        new = jobs.add(plan["id"], str(self.out), [1])
        self.assertNotEqual(new, key)
        self.completed(new, "done", retained=stage)
        self.assertEqual([p.name for p in (self.out / "sample").iterdir()], ["second.txt"])
        self.assertEqual((stage / "file.txt").read_bytes(), b"data")
        self.assertTrue(self.get(key)["restartable"])

    def test_forged_restart_records_cannot_open_a_source(self):
        stage = self.crash_stage()
        key = self.reminder_id(stage)
        another = self.root / "another.7z"
        another.write_bytes(b"other archive")
        parts, _ = jobs.policy.resolve_parts(another)
        with self.journal_fixture() as db, db:
            original, = db.execute("SELECT record FROM stages WHERE job=?", (key,)).fetchone()
            forged = json.loads(original)
            forged[3:] = [str(another), jobs._source_digest(parts, jobs._stamp(parts), lambda: None)]
            forged = json.dumps(forged)
            db.execute("UPDATE stages SET record=? WHERE job=?", (forged, key))
            copied = "a" * 32
            db.execute("INSERT INTO stages VALUES (?,?)", (copied, original))
        old_receipts = jobs.store.db_path().with_suffix(".archive-restarts.sqlite")
        with closing(jobs.sqlite3.connect(old_receipts)) as db:
            with db:
                db.execute("CREATE TABLE IF NOT EXISTS receipts (job TEXT PRIMARY KEY, digest TEXT)")
                db.executemany("INSERT OR REPLACE INTO receipts VALUES (?,?)", [
                    (key, hashlib.sha256(forged.encode()).hexdigest()),
                    (copied, hashlib.sha256(original.encode()).hexdigest()),
                ])
        with patch.object(decoder, "scan") as scan, patch.object(jobs.policy, "resolve_parts") as resolve:
            for request in (key, copied, str(another), {}, {"restart": [key]},
                            {"restart": key, "path": str(another)}, {"restart": str(another)}):
                with self.subTest(request=request), self.assertRaisesRegex(ValueError, "restarted"):
                    jobs.scan(request if isinstance(request, dict) else {"restart": request})
            scan.assert_not_called()
            resolve.assert_not_called()
        self.assertFalse(self.get(key)["restartable"])
        self.assertFalse(self.get(copied)["restartable"])
        self.assertEqual((stage / "file.txt").read_bytes(), b"data")

    def test_legacy_stage_record_remains_a_reminder(self):
        stage = self.crash_stage()
        key = self.reminder_id(stage)
        with self.journal_fixture() as db, db:
            value, = db.execute("SELECT record FROM stages WHERE job=?", (key,)).fetchone()
            db.execute("UPDATE stages SET record=? WHERE job=?", (json.dumps(json.loads(value)[:3]), key))
        self.assertFalse(self.get(key)["restartable"])
        with self.assertRaisesRegex(ValueError, "restarted"):
            jobs.scan({"restart": key})

    def test_source_replaced_or_edited_with_same_size_and_mtime(self):
        stage = self.crash_stage()
        key = self.reminder_id(stage)
        original = self.archive.stat()
        self.archive.write_bytes(b"another")
        os.utime(self.archive, ns=(original.st_atime_ns, original.st_mtime_ns))
        with patch.object(decoder, "scan") as scan:
            with self.assertRaisesRegex(ValueError, "changed"):
                jobs.scan({"restart": key})
            self.archive.rename(self.root / "saved.7z")
            self.archive.write_bytes(b"archive")
            os.utime(self.archive, ns=(original.st_atime_ns, original.st_mtime_ns))
            with self.assertRaisesRegex(ValueError, "changed"):
                jobs.scan({"restart": key})
            scan.assert_not_called()
        self.assertEqual((stage / "file.txt").read_bytes(), b"data")

    def test_content_changed_with_identical_windows_stamps(self):
        stage = self.crash_stage()
        key = self.reminder_id(stage)
        plan = jobs.scan({"restart": key})
        parts = [str(self.archive)]
        original = jobs._stamp(parts)
        kernel = jobs.power._kernel
        info = jobs._FileBasicInfo()
        handle = jobs.power._open_handle(self.archive, 0x180, 7, jobs.power._OPEN_EXISTING)
        try:
            self.assertTrue(kernel.GetFileInformationByHandleEx(handle, 0, jobs.ct.byref(info), jobs.ct.sizeof(info)))
            self.archive.write_bytes(b"another")
            self.assertTrue(kernel.SetFileInformationByHandle(handle, 0, jobs.ct.byref(info), jobs.ct.sizeof(info)))
        finally:
            kernel.CloseHandle(handle)
        self.assertEqual(jobs._stamp(parts), original)
        with patch.object(decoder, "scan") as scan, patch.object(decoder, "stream") as stream:
            with self.assertRaisesRegex(ValueError, "changed"):
                jobs.scan({"restart": key})
            self.failed(jobs.add(plan["id"], str(self.out), [0]), "changed", retained=stage)
            scan.assert_not_called()
            stream.assert_not_called()
        self.assertEqual((stage / "file.txt").read_bytes(), b"data")

    def test_malformed_rows_do_not_hide_or_materialize_before_valid_reminder(self):
        stage = self.crash_stage()
        key = self.reminder_id(stage)
        with self.journal_fixture() as db, db:
            db.executemany("INSERT OR REPLACE INTO stages VALUES (?,?)",
                           [(f"{i:032x}", "[]") for i in range(jobs._RECENT)])
            db.execute("INSERT INTO stages VALUES (?,CAST(X'80' AS TEXT))", ("b" * 32,))
            db.execute("INSERT INTO stages VALUES (CAST(X'80' AS TEXT), '[]')")
            db.execute("INSERT INTO stages VALUES (? || char(0) || hex(zeroblob(?)), '[]')",
                       ("c" * 32, 16 * 1024 * 1024))
            db.execute("INSERT INTO stages VALUES (?, '[]' || char(0) || hex(zeroblob(?)))",
                       ("d" * 32, jobs._MAX_RECORD))
        with jobs._journal() as db:
            self.assertEqual(list(jobs._stage_rows(db, job="d" * 32)), [None])
        self.assertTrue(self.get(key)["restartable"])
        self.assertEqual(self.reminder_id(stage), key)
        # A later edit rebuilds from bounded rows and never deletes the huge
        # key through its original index.
        jobs._forget(key)
        with jobs._journal() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM stages").fetchone(), (0,))

    def test_rollback_sidecar_hard_link_is_never_opened_for_pruning(self):
        valid = self.crash_stage()
        key = self.reminder_id(valid)
        stale = self.crash_stage()
        old = self.reminder_id(stale)
        stale.rename(self.out / "saved")
        with self.journal_fixture() as db, db:
            db.execute("INSERT INTO stages VALUES (?, '[]')", ("c" * 32,))
        unrelated = self.root / "keep.bin"
        payload = b"\0keep these bytes"
        unrelated.write_bytes(payload)
        sidecar = Path(str(jobs._journal_path()) + "-journal")
        os.link(unrelated, sidecar)
        self.assertTrue(self.get(key)["restartable"])
        self.assertEqual(unrelated.read_bytes(), payload)
        self.assertEqual(sidecar.read_bytes(), payload)
        self.assertTrue(os.path.samefile(unrelated, sidecar))
        with jobs._journal() as db:
            self.assertFalse(db.execute("SELECT 1 FROM stages WHERE job=?", (old,)).fetchone())

    def test_shadowed_rowid_is_rejected_before_reading_any_rows(self):
        self.crash_stage()
        with self.journal_fixture() as db, db:
            db.execute("ALTER TABLE stages RENAME TO original")
            db.execute("CREATE TABLE stages (job TEXT PRIMARY KEY, record TEXT, rowid TEXT)")
            db.execute("INSERT INTO stages SELECT job, record, CAST(X'80' AS TEXT) FROM original")
            db.execute("INSERT INTO stages VALUES (?, '[]', hex(zeroblob(?)))",
                       ("b" * 32, 16 * 1024 * 1024))
        with patch.object(jobs, "_stage_rows", wraps=jobs._stage_rows) as read:
            self.assertFalse(any(j.get("restartable") for j in jobs.jobs()))
            read.assert_not_called()

    def test_newer_forged_rows_cannot_hide_trusted_recent_reminder(self):
        stage = self.crash_stage()
        key = self.reminder_id(stage)
        with self.journal_fixture() as db, db:
            db.executemany("INSERT INTO stages VALUES (?, ?)", (
                (f"{i:032x}", json.dumps([
                    str(self.root / f"missing-{i}" / stage.name), [3, 2, 1], [1, 2, 3],
                ])) for i in range(jobs._READ_LIMIT + 1)
            ))
        self.assertTrue(self.get(key)["restartable"])
        self.assertTrue(self.get(key)["restartable"])
        plan = jobs.scan({"restart": key})
        self.completed(jobs.add(plan["id"], plan["destination"], [0]), "done", retained=stage)
        self.assertTrue(self.get(key)["restartable"])
        self.assertEqual((stage / "file.txt").read_bytes(), b"data")

    def test_success_at_display_capacity_does_not_displace_receipts(self):
        # Create a full first page with distinct real stages and signed records.
        rows = []
        jobs._journal_path().parent.mkdir()
        for i in range(jobs._RECENT):
            stage = self.out / f".lanes-extract-{i:08d}"
            stage.mkdir()
            rows.append((f"{i:032x}", json.dumps([str(stage), jobs._token(self.out.stat()),
                         jobs._token(stage.stat()), str(self.archive), "a" * 64])))
        with self.journal_fixture() as db, db:
            db.execute(jobs._STAGE_SCHEMA)
            db.executemany("INSERT INTO stages VALUES (?,?)", rows)
        with jobs._receipts(write=True, create=True) as key:
            jobs._save_binary(key, "receipts", b"".join(
                j.encode() + jobs._digest_record(v) for j, v in reversed(rows)))
        done = self.add()
        until_idle()
        self.assertEqual(self.get(done)["status"], "done")
        with self.journal_fixture() as db, db:
            db.executemany("INSERT INTO stages VALUES (?,?)", (
                (f"{1000+i:032x}", json.dumps([str(self.root / f"missing-{i}" / stage.name),
                                               [1, 2, 3], [1, 2, 3]])) for i in range(jobs._READ_LIMIT)))
        self.assertEqual({j["id"] for j in jobs.jobs() if j.get("restartable")}, {j for j, _ in rows})

    def test_eviction_bounds_receipts_and_discards_evicted_ids(self):
        with patch.object(jobs, "_READ_LIMIT", 4):
            for i in range(7):
                stage = self.out / f".lanes-extract-{i:08d}"
                stage.mkdir()
                jobs._record_stage(f"{i:032x}", stage, self.out.stat(), stage.stat(), self.archive, "a"*64)
            with jobs._receipts() as key, jobs._journal() as db:
                expected = {f"{i:032x}" for i in range(3, 7)}
                self.assertEqual(set(jobs._receipt_map(key)), expected)
                self.assertEqual({r[0] for r in db.execute("SELECT job FROM stages")}, expected)
                self.assertEqual({f.name for f in key.iterdir()}, {"pending", "receipts"})

    def test_rejected_journal_does_not_block_ordinary_extraction(self):
        path = jobs._journal_path()
        path.parent.mkdir()
        path.write_bytes(b"unrecognized")
        for _ in range(2):
            self.completed(self.add(), "done")
            self.assertEqual(path.read_bytes(), b"unrecognized")

    def test_compatible_not_null_record_journal(self):
        jobs._journal_path().parent.mkdir()
        with self.journal_fixture() as db, db:
            db.execute("CREATE TABLE stages (job TEXT PRIMARY KEY, record TEXT NOT NULL)")
        self.assertTrue(self.get(self.reminder_id(self.crash_stage()))["restartable"])

    def test_custom_profile_receipts_are_in_memory_only(self):
        # Neither the production registry nor the test filesystem adapter
        # should be consulted for a disposable WebView profile.
        with (patch.object(jobs, "_system_registry", jobs.winreg),
              patch.object(jobs, "_read_registry", session_read),
              patch.object(jobs.winreg, "OpenKey", side_effect=AssertionError),
              patch.object(jobs.winreg, "CreateKeyEx", side_effect=AssertionError)):
            stage = self.out / ".lanes-extract-abcdefgh"
            stage.mkdir()
            key = "b" * 32
            jobs._record_stage(key, stage, self.out.stat(), stage.stat(), self.archive, "a"*64)
            self.assertTrue(self.get(key)["restartable"])
            with patch.dict(os.environ, LANES_DB=str(self.root / "other.db")):
                with jobs._receipts() as session:
                    self.assertEqual(jobs._receipt_map(session), {})

    def test_rejected_ancestor_never_gets_mkdir(self):
        # Simulate a refused junction without touching a network share.
        with (patch.object(jobs.power, "_pin_folder", side_effect=ValueError("junction")),
              patch.object(Path, "mkdir") as mkdir, self.assertRaisesRegex(ValueError, "junction")):
            with jobs._journal_writer(jobs._journal_path(), create=True):
                self.fail("Entered unsafe journal")
        mkdir.assert_not_called()

    def test_large_source_requires_explicit_fingerprint_opt_in(self):
        with self.archive.open("r+b") as source:
            source.truncate(jobs._AUTO_HASH_BYTES + 1)
        with patch.object(jobs, "_source_digest", wraps=jobs._source_digest) as digest:
            plan = jobs.scan(str(self.archive))
            self.assertTrue(plan["offer_restart"])
            self.completed(jobs.add(plan["id"], str(self.out), [0]), "done")
            digest.assert_not_called()
            self.completed(jobs.add(self.scan(), str(self.out), {"indices": [0], "verify": True}), "done")
            digest.assert_called_once()

    def test_snapshot_exit_during_flush_and_immediately_before_rename(self):
        program = """
import os, sys
source, scratch, point = sys.argv[1:]
sys.path.insert(0, os.path.join(source, 'tests'))
from archive_queue_test import jobs
if point == 'flush':
    jobs.os.fsync = lambda fd: os._exit(74)
else:
    original = jobs.power._kernel.SetFileInformationByHandle
    def crash(handle, kind, *args):
        if kind == jobs.power._FILE_RENAME_INFO:
            os._exit(74)
        return original(handle, kind, *args)
    jobs.power._kernel.SetFileInformationByHandle = crash
jobs._change_stages(add=('b'*32, '[]'))
"""
        path = jobs._journal_path()
        pending = path.with_suffix(".pending")
        for point in ("flush", "rename"):
            result = subprocess.run([sys.executable, "-B", "-c", program, sys.argv[1], str(ROOT), point],
                                    timeout=20)
            self.assertEqual(result.returncode, 74)
            self.assertEqual(pending.exists(), point == "rename")
            self.completed(self.add(), "done")
            self.assertFalse(pending.exists())
        pending.write_bytes(b"foreign")
        self.completed(self.add(), "done")
        self.assertEqual(pending.read_bytes(), b"foreign")

    def test_queue_does_not_open_a_locked_legacy_receipt_database(self):
        stage = self.crash_stage()
        key = self.reminder_id(stage)
        old_receipts = jobs.store.db_path().with_suffix(".archive-restarts.sqlite")
        connect = jobs.sqlite3.connect
        with closing(connect(old_receipts)) as locked:
            locked.execute("BEGIN EXCLUSIVE")
            with patch.object(jobs.sqlite3, "connect", wraps=connect) as opens:
                self.assertTrue(self.get(key)["restartable"])
            self.assertEqual(opens.call_count, 1)
            self.assertIn(".archive-stages.sqlite", opens.call_args.args[0])

    def test_journal_path_stays_pinned_until_sqlite_closes(self):
        path = jobs.store.db_path().with_suffix(".archive-stages.sqlite")
        self.crash_stage()
        connect = jobs.sqlite3.connect

        def replace_before_connect(*args, **kwargs):
            with self.assertRaises(PermissionError):
                path.rename(path.with_suffix(".moved"))
            return connect(*args, **kwargs)

        with patch.object(jobs.sqlite3, "connect", side_effect=replace_before_connect) as opens:
            with jobs._journal() as db:
                self.assertIsNotNone(db)
            opens.assert_called_once()

    def test_multipart_restart_checks_legacy_selection_and_all_siblings(self):
        first = self.root / "legacy.part1.rar"
        first.write_bytes(b"first")
        self.archive = self.root / "legacy.part1.r00"
        self.archive.write_bytes(b"second")
        stage = self.crash_stage()
        key = self.reminder_id(stage)
        with patch.object(decoder, "scan", return_value=[entry()]) as scan:
            plan = jobs.scan({"restart": key})
            self.assertEqual(scan.call_args.args, ([str(first), str(self.archive)],))
            self.assertTrue(callable(scan.call_args.kwargs["check"]))
            scan.reset_mock()
            extra = self.root / "legacy.part1.r01"
            extra.write_bytes(b"third")
            with self.assertRaisesRegex(ValueError, "changed"):
                jobs.scan({"restart": key})
            self.failed(jobs.add(plan["id"], str(self.out), [0]), "changed", retained=stage)
            extra.unlink()
            self.archive.unlink()
            with self.assertRaisesRegex(ValueError, "changed"):
                jobs.scan({"restart": key})
            scan.assert_not_called()

    def test_cancel_restart_review_and_running_job(self):
        stage = self.crash_stage()
        key = self.reminder_id(stage)
        plan = jobs.scan({"restart": key})
        jobs.discard(plan["id"])
        with self.assertRaisesRegex(ValueError, "Open the archive again"):
            jobs.add(plan["id"], str(self.out), [0])
        self.assertFalse(jobs.busy())
        self.assertEqual(set(self.out.iterdir()), {stage})
        plan = jobs.scan({"restart": key})
        decoder.stream = self.stalled
        new = jobs.add(plan["id"], str(self.out), [0])
        self.assertTrue(self.pause.wait(5))
        with self.assertRaises(PermissionError):
            self.archive.rename(self.root / "swapped.7z")
        self.assertTrue(jobs.cancel(new))
        self.resume.set()
        self.completed(new, "cancelled", retained=stage)
        self.assertFalse((self.out / "sample").exists())
        self.assertEqual((stage / "file.txt").read_bytes(), b"data")
        self.assertTrue(self.get(key)["restartable"])

    def test_cancel_restart_while_checking_source_bytes(self):
        stage = self.crash_stage()
        key = self.reminder_id(stage)
        plan = jobs.scan({"restart": key})
        digest = jobs._source_digest

        def pause(parts, stamp, check):
            self.pause.set()
            self.assertTrue(self.resume.wait(5))
            return digest(parts, stamp, check)

        with patch.object(jobs, "_source_digest", side_effect=pause), patch.object(decoder, "stream") as stream:
            new = jobs.add(plan["id"], str(self.out), [0])
            self.assertTrue(self.pause.wait(5))
            self.assertTrue(jobs.cancel(new))
            self.resume.set()
            self.completed(new, "cancelled", retained=stage)
            stream.assert_not_called()
        self.assertEqual((stage / "file.txt").read_bytes(), b"data")
        self.assertTrue(self.get(key)["restartable"])

    def test_cancel_verification_from_queue_releases_review_without_a_plan(self):
        stage = self.crash_stage()
        key = self.reminder_id(stage)
        token = jobs.scan({"prepare_restart": key})
        request = {"restart": key, "verification": token}
        cancellation = {"verification": token}
        result = []
        digest = jobs._source_digest

        def pause(parts, stamp, check):
            self.pause.set()
            self.assertTrue(self.resume.wait(5))
            return digest(parts, stamp, check)

        with patch.object(jobs, "_source_digest", side_effect=pause), patch.object(decoder, "scan") as scan:
            worker = threading.Thread(target=lambda: result.append(jobs.scan(request)))
            worker.start()
            try:
                self.assertTrue(self.pause.wait(5))
                self.assertFalse(jobs.cancel({"verification": key}))
                self.assertTrue(jobs.cancel(cancellation))
            finally:
                self.resume.set()
                worker.join(5)
            self.assertFalse(worker.is_alive())
            self.assertEqual(result, [None])
            scan.assert_not_called()
        self.assertNotIn(token, jobs._plans)
        self.assertFalse(jobs.busy())
        self.assertTrue(self.get(key)["restartable"])
        self.assertEqual((stage / "file.txt").read_bytes(), b"data")
        token = jobs.scan({"prepare_restart": key})
        self.assertTrue(jobs.cancel({"verification": token}))
        self.assertIsNone(jobs.scan({"restart": key, "verification": token}))

    def test_stage_replaced_after_reminder_cannot_restart(self):
        stage = self.crash_stage()
        key = self.reminder_id(stage)
        saved = stage.rename(self.out / "saved")
        stage.mkdir()
        with patch.object(decoder, "scan") as scan:
            with self.assertRaisesRegex(ValueError, "restarted"):
                jobs.scan({"restart": key})
            scan.assert_not_called()
        self.assertTrue(stage.is_dir())
        self.assertEqual((saved / "file.txt").read_bytes(), b"data")

    def test_moved_stage_cannot_be_selected_as_destination(self):
        stage = self.crash_stage()
        plan = jobs.scan({"restart": self.reminder_id(stage)})
        saved = stage.rename(self.out / "saved")
        with self.assertRaisesRegex(ValueError, "temporary extraction"):
            jobs.add(plan["id"], str(saved), [0])
        self.assertEqual((saved / "file.txt").read_bytes(), b"data")

    def test_destination_replaced_while_restart_waits(self):
        stage = self.crash_stage()
        key = self.reminder_id(stage)
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir()
        decoder.stream = self.stalled
        first = jobs.add(self.scan(), str(elsewhere), [0])
        self.assertTrue(self.pause.wait(5))
        plan = jobs.scan({"restart": key})
        destination = self.root / "new-output"
        destination.mkdir()
        new = jobs.add(plan["id"], str(destination), [0])
        destination.rename(self.root / "saved-output")
        destination.mkdir()
        (destination / "keep.txt").write_bytes(b"mine")
        self.resume.set()
        self.completed(first, "done", retained=stage)
        self.failed(new, "changed", retained=stage)
        self.assertEqual([p.name for p in destination.iterdir()], ["keep.txt"])
        self.assertEqual((destination / "keep.txt").read_bytes(), b"mine")
        self.assertEqual((stage / "file.txt").read_bytes(), b"data")

    def test_junction_replacement_cannot_redirect_displayed_destination(self):
        stage = self.crash_stage()
        plan = jobs.scan({"restart": self.reminder_id(stage)})
        original = self.out.rename(self.root / "original")
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir()
        junction = subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(self.out), str(elsewhere)],
                                  capture_output=True, timeout=5)
        self.assertEqual(junction.returncode, 0, junction.stderr)
        self.addCleanup(self.out.rmdir)
        with self.assertRaisesRegex(ValueError, "changed"):
            jobs.add(plan["id"], plan["destination"], [0])
        self.assertFalse(jobs.busy())
        self.assertFalse(list(elsewhere.iterdir()))
        self.assertEqual((original / stage.name / "file.txt").read_bytes(), b"data")

    def test_locked_cleanup_keeps_other_reminders_visible(self):
        valid = self.crash_stage()
        key = self.reminder_id(valid)
        stale = self.crash_stage()
        old = self.reminder_id(stale)
        stale.rename(self.out / "moved")
        # The newest record needs pruning first. Readers still work while a
        # second connection holds the write lock, but DELETE must fail.
        with jobs._journal_writer(jobs._journal_path(), create=False), jobs._journal() as db:
            self.assertEqual(self.reminder_id(valid), key)
            self.assertTrue(db.execute("SELECT 1 FROM stages WHERE job=?", (old,)).fetchone())
        self.assertEqual(self.reminder_id(valid), key)
        with jobs._journal() as db:
            self.assertFalse(db.execute("SELECT 1 FROM stages WHERE job=?", (old,)).fetchone())

    def test_offline_drive_keeps_reminder_until_reconnected(self):
        stage = self.crash_stage()
        key = self.reminder_id(stage)
        with patch.object(jobs.ct.windll.kernel32, "GetDriveTypeW", return_value=1):
            self.assertFalse(any(j["id"] == key for j in jobs.jobs()))
        self.assertEqual(self.reminder_id(stage), key)
        self.assertEqual((stage / "file.txt").read_bytes(), b"data")

    def test_regular_file_replacement_prunes_only_reminder(self):
        stage = self.crash_stage()
        key = self.reminder_id(stage)
        saved = self.out / "saved"
        stage.rename(saved)
        stage.write_bytes(b"unrelated")
        self.assertFalse(any(j["id"] == key for j in jobs.jobs()))
        with jobs._journal() as db:
            self.assertFalse(db.execute("SELECT 1 FROM stages WHERE job=?", (key,)).fetchone())
        self.assertEqual(stage.read_bytes(), b"unrelated")
        self.assertEqual((saved / "file.txt").read_bytes(), b"data")

    def test_settings_backup_excludes_stage_records(self):
        stage = self.crash_stage()
        key = self.reminder_id(stage)
        with patch.object(jobs.store, "DB", jobs.store.db_path()), patch.object(jobs.store, "_ready", False):
            jobs.store.put("archive_test_marker", "included")
            backup = jobs.store.backup(self.root / "settings.db")
        data = backup.read_bytes()
        self.assertIn(b"archive_test_marker", data)
        self.assertNotIn(key.encode("ascii"), data)
        self.assertNotIn(stage.name.encode("ascii"), data)
        self.assertNotIn(self.archive.name.encode("ascii"), data)
        self.assertEqual(self.reminder_id(stage), key)

    def test_pin_failure_shows_retained_path(self):
        with patch.object(jobs, "_pin", side_effect=PermissionError("busy")):
            key = self.add()
            until_idle()
            row = self.get(key)
            self.assertEqual(row["status"], "failed")
        stage, = self.out.iterdir()
        self.assertIn(str(stage), row["message"])
        self.assertFalse(list(stage.iterdir()))

    def test_clean_publish_removes_stage_record(self):
        key = self.add()
        self.completed(key, "done")
        with jobs._journal() as db:
            self.assertFalse(db.execute("SELECT 1 FROM stages WHERE job=?", (key,)).fetchone())

    def test_queue_survives_unreadable_recovery_database(self):
        key = self.add()
        until_idle()
        with patch.object(jobs, "_journal", side_effect=jobs.sqlite3.OperationalError("locked")):
            self.assertEqual(self.get(key)["status"], "done")

    def test_live_job_started_during_recovery_read(self):
        def interleave(active):
            jobs._jobs["new"] = {"id": "new", "status": "running"}
            yield {"id": "new", "status": "failed"}
        with patch.dict(jobs._jobs, {}, clear=True), patch.object(jobs, "_interrupted", interleave):
            self.assertEqual(jobs.jobs(), [{"id": "new", "status": "running"}])

    def test_live_pin_excludes_reminder_for_second_reader(self):
        def block(*args):
            self.pause.set()
            self.resume.wait(5)
            normal(*args)
        decoder.stream = block
        key = self.add()
        self.assertTrue(self.pause.wait(5))
        self.assertFalse(any(j["id"] == key for j in jobs._interrupted(set())))
        self.resume.set()
        self.completed(key, "done")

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

    def completed(self, key, status, *, retained=None):
        until_idle()
        j = self.get(key)
        self.assertEqual(j["status"], status, j)
        self.assertTrue(all(not k.startswith("_") for k in j))
        self.assertEqual(set(self.out.glob(".lanes-extract-*")), {retained} if retained else set())
        return j

    def failed(self, key, reason, *, retained=None):
        j = self.completed(key, "failed", retained=retained)
        self.assertIn(reason.lower(), j["message"].lower(), j)
        self.assertEqual(set(self.out.iterdir()), {retained} if retained else set())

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
        # Exercise the normal extractor when a source cannot be pinned for a receipt.
        with patch.object(jobs, "_pin_original", side_effect=ValueError("unavailable")):
            self.failed(self.add(), "changed")

    def test_volume_added_during_scan(self):
        self.archive = self.root / "preview.part1.rar"
        self.archive.write_bytes(b"first")
        def grow(parts):
            (self.root / "preview.part2.rar").write_bytes(b"extra")
            return [entry()]
        decoder.scan = grow
        with self.assertRaisesRegex(ValueError, "changed"):
            self.scan()

    def test_volume_added_after_preview(self):
        self.archive = self.root / "group.7z.002"
        self.archive.write_bytes(b"second")
        (self.root / "group.7z.001").write_bytes(b"first")
        ref = self.scan()
        (self.root / "group.7z.003").write_bytes(b"extra")
        calls = []
        decoder.stream = lambda *args: calls.append(True)
        self.failed(jobs.add(ref, str(self.out), [0]), "changed")
        self.assertFalse(calls)

    def test_duplicate_volume_before_publication(self):
        self.archive = self.root / "bundle.part2.rar"
        self.archive.write_bytes(b"second")
        (self.root / "bundle.part1.rar").write_bytes(b"first")
        decoder.stream = self.stalled
        key = self.add()
        self.assertTrue(self.pause.wait(5))
        (self.root / "bundle.part02.rar").write_bytes(b"duplicate")
        self.resume.set()
        self.failed(key, "changed")

    def test_legacy_selection_named_like_modern_volume(self):
        # Re-resolving from the first part would misclassify this old-style set.
        self.archive = self.root / "legacy.part1.r00"
        self.archive.write_bytes(b"second")
        (self.root / "legacy.part1.rar").write_bytes(b"first")
        (self.root / "unrelated.r01").write_bytes(b"unrelated")
        self.completed(self.add(), "done")
        self.assertEqual((self.out / "legacy.part1/sub/result.txt").read_bytes(), b"okay")

    def test_stage_cannot_move_before_or_after_writes(self):
        moves = []
        def attempt():
            stage, = self.out.glob(".lanes-extract-*")
            try:
                stage.rename(self.root / "moved-stage")
            except PermissionError:
                moves.append("blocked")
            else:
                stage.mkdir()
                (stage / "keep.txt").write_text("mine")
                moves.append("replaced")
        def swap(*args):
            attempt()
            normal(*args)
            attempt()
        decoder.stream = swap
        key = self.add()
        until_idle()
        self.assertEqual(moves, ["blocked", "blocked"])
        self.completed(key, "done")
        self.assertEqual((self.out / "sample/sub/result.txt").read_bytes(), b"okay")

    def test_foreign_file_neither_published_nor_deleted(self):
        extra = []
        def inject(*args):
            normal(*args)
            stage, = self.out.glob(".lanes-extract-*")
            user_file = stage / "sub" / "keep.txt"
            user_file.write_bytes(b"mine")
            extra.append(user_file)
        decoder.stream = inject
        key = self.add()
        until_idle()
        self.assertEqual(self.get(key)["status"], "failed")
        self.assertFalse((self.out / "sample").exists())
        self.assertEqual(extra[0].read_bytes(), b"mine")

    def test_replaced_file_survives_cleanup(self):
        replaced = []
        def swap(*args):
            normal(*args)
            stage, = self.out.glob(".lanes-extract-*")
            path = stage / "sub/result.txt"
            path.rename(self.root / "saved")
            path.write_bytes(b"mine")
            replaced.append(path)
            raise ValueError("Synthetic error")
        decoder.stream = swap
        key = self.add()
        until_idle()
        self.assertEqual(self.get(key)["status"], "failed")
        self.assertEqual(replaced[0].read_bytes(), b"mine")
        self.assertEqual((self.root / "saved").read_bytes(), b"okay")

    def test_stage_pinned_during_error_cleanup(self):
        attempted = []
        original = jobs._check_tree
        def attempt(root, contents, check, *, cleanup=False):
            if cleanup and root.parent == self.out:
                with self.assertRaises(PermissionError):
                    root.rename(self.root / "moved-stage")
                attempted.append(True)
            original(root, contents, check, cleanup=cleanup)
        def corrupt(*args):
            normal(*args)
            raise ValueError("CRC failure")
        decoder.stream = corrupt
        with patch.object(jobs, "_check_tree", attempt):
            self.failed(self.add(), "CRC failure")
        self.assertEqual(attempted, [True])

    def test_swapped_subfolder_before_cleanup_is_left_alone(self):
        replaced = []
        def swap(*args):
            normal(*args)
            stage, = self.out.glob(".lanes-extract-*")
            child = stage / "sub"
            child.rename(self.root / "original-sub")
            child.mkdir()
            user_file = child / "result.txt"
            user_file.write_bytes(b"mine")
            replaced.append(user_file)
        decoder.stream = swap
        key = self.add()
        until_idle()
        self.assertEqual(self.get(key)["status"], "failed")
        self.assertFalse((self.out / "sample").exists())
        self.assertEqual(replaced[0].read_bytes(), b"mine")
        self.assertEqual((self.root / "original-sub/result.txt").read_bytes(), b"okay")

    def test_modified_file_rejects_publish_and_survives_rollback(self):
        for replacement, fail in [(b"mine", False), (b"longer", True)]:
            with self.subTest(replacement=replacement):
                work = self.out / str(len(replacement))
                work.mkdir()
                changed = []
                def edit(*args):
                    normal(*args)
                    stage, = work.glob(".lanes-extract-*")
                    name = stage / "sub/result.txt"
                    prior = name.stat()
                    name.write_bytes(replacement)
                    # Force a distinct timestamp for same-size edits, or keep
                    # it unchanged to exercise the size-only check.
                    os.utime(name, ns=(prior.st_atime_ns, prior.st_mtime_ns + (0 if fail else 3000000000)))
                    changed.append(name)
                    if fail:
                        raise ValueError("Synthetic CRC failure")
                decoder.stream = edit
                key = jobs.add(self.scan(), str(work), [0])
                until_idle()
                report = self.get(key)
                self.assertEqual(report["status"], "failed")
                self.assertIn(str(changed[0].parents[1]), report["message"])
                self.assertEqual(changed[0].read_bytes(), replacement)
                self.assertFalse((work / "sample").exists())

    def test_same_timestamp_same_size_content_change_retained(self):
        for fail in (False, True):
            with self.subTest(rollback=fail):
                work = self.out / str(fail)
                work.mkdir()
                changed = []
                def edit(*args):
                    normal(*args)
                    stage, = work.glob(".lanes-extract-*")
                    name = stage / "sub/result.txt"
                    prior = name.stat()
                    self.assertEqual(name.read_bytes(), b"okay")
                    name.write_bytes(b"mine")
                    os.utime(name, ns=(prior.st_atime_ns, prior.st_mtime_ns))
                    after = name.stat()
                    self.assertTrue(os.path.samestat(prior, after))
                    self.assertEqual((after.st_size, after.st_mtime_ns),
                                     (prior.st_size, prior.st_mtime_ns))
                    changed.append(name)
                    if fail:
                        raise ValueError("Synthetic CRC failure")
                decoder.stream = edit
                key = jobs.add(self.scan(), str(work), [0])
                until_idle()
                report = self.get(key)
                self.assertEqual(report["status"], "failed")
                self.assertIn(str(changed[0].parents[1]), report["message"])
                self.assertEqual(changed[0].read_bytes(), b"mine")
                self.assertFalse((work / "sample").exists())

    def test_cancel_during_digest_retains_unverified_output(self):
        # Block inside the chunk loop, before the second block is read.
        payload = b"a" * (jobs.power.BLOCK + 1)
        self.free = jobs.RESERVE + len(payload)
        row = entry(size=len(payload))
        decoder.scan = lambda parts: [row]
        def extract(parts, begin, write, end, check):
            self.assertTrue(begin(0, row))
            write(payload)
            end()
        decoder.stream = extract
        real = jobs.power._digest
        def pause_digest(stream, check):
            def pause():
                self.assertEqual(stream.tell(), jobs.power.BLOCK)
                self.pause.set()
                self.assertTrue(self.resume.wait(5))
                check()
            return real(stream, pause)
        with patch.object(jobs.power, "_digest", pause_digest):
            key = self.add()
            self.assertTrue(self.pause.wait(5))
            self.assertTrue(jobs.cancel(key))
            self.resume.set()
            until_idle()
        stage, = self.out.glob(".lanes-extract-*")
        report = self.get(key)
        self.assertEqual(report["status"], "cancelled")
        self.assertIn(str(stage), report["message"])
        self.assertEqual((stage / row["name"]).read_bytes(), payload)
        self.assertFalse((self.out / "sample").exists())

    def test_cleanup_skips_replacement_but_removes_remaining_siblings(self):
        rows = [entry("one"), entry("two")]
        decoder.scan = lambda parts: rows
        changed = []
        def inject(parts, begin, write, end, check):
            for i, row in enumerate(rows):
                self.assertTrue(begin(i, row))
                write(b"okay")
                end()
            stage, = self.out.glob(".lanes-extract-*")
            (stage / "one").rename(self.root / "original")
            (stage / "one").write_bytes(b"mine")
            changed.append(stage)
            raise ValueError("Synthetic CRC failure")
        decoder.stream = inject
        key = jobs.add(self.scan(), str(self.out), [0, 1])
        until_idle()
        self.assertEqual(self.get(key)["status"], "failed")
        self.assertEqual((changed[0] / "one").read_bytes(), b"mine")
        self.assertFalse((changed[0] / "two").exists())

    def test_new_file_during_final_volume_check(self):
        real = jobs._unchanged
        added = []
        def change(*args):
            result = real(*args)
            for stage in self.out.glob(".lanes-extract-*"):
                extra = stage / "sub/new.txt"
                extra.write_bytes(b"mine")
                added.append(extra)
            return result
        decoder.stream = normal
        with patch.object(jobs, "_unchanged", change):
            key = self.add()
            until_idle()
        self.assertEqual(self.get(key)["status"], "failed")
        self.assertFalse((self.out / "sample").exists())
        self.assertEqual(added[0].read_bytes(), b"mine")

    def test_mixed_case_parent_keeps_both_files(self):
        rows = [entry("Docs/one"), entry("docs/two")]
        decoder.scan = lambda parts: rows
        def both(parts, begin, write, end, check):
            for i, row in enumerate(rows):
                self.assertTrue(begin(i, row))
                write(b"okay")
                end()
        decoder.stream = both
        self.completed(jobs.add(self.scan(), str(self.out), [0, 1]), "done")
        for row in rows:
            self.assertEqual((self.out / "sample" / row["name"]).read_bytes(), b"okay")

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

    def test_space_lost_during_verification(self):
        real = jobs.power._digest
        def fill(*args):
            result = real(*args)
            self.free = jobs.RESERVE - 1
            return result
        with patch.object(jobs.power, "_digest", fill):
            self.failed(self.add(), "space")

    def test_long_retained_location_preserved(self):
        # Synthetic path avoids depending on Windows long-path policy.
        location = self.out.joinpath(*(["nested"] * 70), ".lanes-extract-test")
        with patch.object(jobs, "_extract", side_effect=jobs._Retained(location)):
            report = self.completed(self.add(), "failed")
        self.assertIn(str(location), report["message"])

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

