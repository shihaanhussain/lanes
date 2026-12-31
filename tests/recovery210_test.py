"""Exercise Recovery Centre against disposable profile records."""
import json
import sqlite3
import stat
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import recovery210
import lanes
import store


class RecoveryCentreTests(unittest.TestCase):
    def setUp(self):
        scratch = self.enterContext(tempfile.TemporaryDirectory())
        self.home = Path(scratch)
        self.db = self.home / "lanes.db"
        self.state = self.home / "state.json"
        self.enterContext(patch.object(lanes, "STATE", self.state))
        self.enterContext(patch.object(store, "DB", self.db))
        self.enterContext(patch.object(store, "_ready", False))
        self.alive = self.enterContext(patch.object(lanes, "_lanes_alive", return_value=False))

    def test_empty_profile_does_not_initialize_anything(self):
        self.assertEqual(recovery210.snapshot(False), {
            "interrupted_mode": False, "interrupted_copy": None, "pending": [],
            "failures": [], "backups": [], "more_backups": False, "unavailable": [],
        })
        self.assertEqual(list(self.home.iterdir()), [])

    def test_uses_existing_records_without_mutating_or_disclosing_values(self):
        self.state.write_text(json.dumps({
            "daemon_pid": 123, "profile": "private profile", "tweaks": {"power": "private value"}
        }))
        store.put("file_power_last", {"state": "Interrupted", "source": "private path"})
        store.put("slot_restore", {"before": 1, "after": 2})
        store.put("sound_restore", [["private endpoint", None, "private device"]])
        store.put("native_hz_undo", {"stage": "undoing", "before": 60, "after": 120})
        store.add_session({"start": 10, "end": 20, "not_restored": ["private setting"]})

        before = self.state.read_bytes(), store.WRITES[0], self.db.read_bytes()
        result = recovery210.snapshot(False)
        self.assertTrue(result["interrupted_mode"])
        self.assertEqual(result["interrupted_copy"], "Interrupted")
        self.assertEqual(result["pending"], ["mode", "mouse", "audio", "display"])
        self.assertEqual(result["failures"], [{"end": 20, "count": 1}])
        self.assertEqual(result["unavailable"], [])
        self.assertNotIn("private", json.dumps(result))
        self.assertEqual((self.state.read_bytes(), store.WRITES[0], self.db.read_bytes()), before)

        self.alive.return_value = True
        live = recovery210.snapshot(True)
        self.assertFalse(live["interrupted_mode"])
        self.assertIsNone(live["interrupted_copy"])
        self.assertEqual(live["pending"], ["display"])
        self.assertEqual(live["failures"], result["failures"])

    def test_database_link_is_rejected_before_sqlite_opens(self):
        store.add_session({"start": 1, "end": 2, "not_restored": ["private"]})
        other = self.home / "another.db"
        other.hardlink_to(self.db)
        with patch.object(sqlite3, "connect") as connect:
            result = recovery210.snapshot(False)
            connect.assert_not_called()
        self.assertEqual(result["failures"], [])
        self.assertEqual(result["unavailable"], ["database"])

    def test_reparse_attributes_on_open_handles_block_both_sources(self):
        self.state.write_text('{"daemon_pid":null,"paused":[5]}')
        store.put("sound_restore", [["private"]])
        original = recovery210.file_power._attributes

        def attributes(handle):
            flags = original(handle)
            return flags if flags & stat.FILE_ATTRIBUTE_DIRECTORY else flags | stat.FILE_ATTRIBUTE_REPARSE_POINT

        with patch.object(recovery210.file_power, "_attributes", side_effect=attributes):
            result = recovery210.snapshot(False)
        self.assertEqual(result["pending"], [])
        self.assertEqual(result["unavailable"], ["engine", "database"])

    def test_state_link_swapped_in_at_open_is_rejected(self):
        self.state.write_text('{"daemon_pid":null}')
        other = self.home / "other.json"
        other.write_text('{"daemon_pid":null,"paused":[5]}')
        original = recovery210.file_power._file_stream

        def swap(path, *args):
            if path == self.state:
                path.unlink()
                path.hardlink_to(other)
            return original(path, *args)

        with patch.object(recovery210.file_power, "_file_stream", side_effect=swap):
            result = recovery210.snapshot(False)
        self.assertEqual(result["pending"], [])
        self.assertEqual(result["unavailable"], ["engine"])

    def test_live_wal_is_visible(self):
        store.put("sound_restore", [])
        with closing(sqlite3.connect(self.db)) as writer:
            writer.execute("UPDATE settings SET value='[[1]]' WHERE key='sound_restore'")
            writer.commit()
            self.assertEqual(recovery210.snapshot(False)["pending"], ["audio"])

    def test_sqlite_rejects_oversize_before_decoding(self):
        store.put("file_power_last", {})
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE settings SET value=zeroblob(?) WHERE key='file_power_last'",
                       (2 * recovery210.MAX_RECORD,))
        with patch.object(recovery210, "_decode") as decode:
            self.assertEqual(recovery210.snapshot(False)["unavailable"], ["database"])
            decode.assert_not_called()

    def test_bad_audio_record_reports_incomplete_data(self):
        store.put("sound_restore", [])
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE settings SET value=x'ff' WHERE key='sound_restore'")
        self.assertEqual(recovery210.snapshot(False)["unavailable"], ["database"])

    def test_damaged_dashboard_uses_bounded_undo_record(self):
        self.state.write_bytes(b" " * (recovery210.MAX_RECORD + 1))
        undo = self.state.with_suffix(".undo")
        undo.write_text('{"daemon_pid":null,"paused":[5]}')
        self.assertEqual(recovery210.snapshot(False)["pending"], ["mode"])
        undo.write_text('{"daemon_pid":"not a PID","paused":[5]}')
        broken = recovery210.snapshot(False)
        self.assertEqual(broken["pending"], [])
        self.assertEqual(broken["unavailable"], ["engine"])

    def test_history_window_and_damaged_database(self):
        store.add_session({"start": 1, "end": 2, "not_restored": ["old change"]})
        for start in range(2, 27):
            store.add_session({"start": start, "end": start + 1})
        self.assertEqual(recovery210.snapshot(False)["failures"], [])
        store.add_session({"start": 27, "end": 28, "not_restored": ["recent change"]})
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE sessions SET data=? WHERE start=26", ("[" * 1500, ))
        result = recovery210.snapshot(False)
        self.assertEqual(result["failures"], [{"end": 28, "count": 1}])
        self.assertEqual(result["unavailable"], ["database"])
        self.db.write_bytes(b"Invalid SQLite database")
        self.assertEqual(recovery210.snapshot(False)["unavailable"], ["database"])

    def test_backup_inventory_uses_fixed_location_names_and_limits(self):
        folder = self.home / "backups"
        folder.mkdir()
        for day in range(1, 26):
            (folder / f"lanes-202601{day:02d}-090000-abcd1234.db").write_bytes(b"fixture")
        safety = "before-restore-20260131-090000-abcd1234.db"
        (folder / safety).write_bytes(b"fixture")
        (folder / "lanes-20260202-090000-abcd1234.db").mkdir()
        (folder / "lanes-20260201-090000-abcd1234.db").touch()
        (folder / "lanes-20260203-090000-abcd1234.tmp").write_bytes(b"fixture")
        (folder / "lanes-private-token.db").write_bytes(b"fixture")
        result = recovery210.snapshot(False)
        self.assertEqual(len(result["backups"]), 25)
        self.assertEqual(result["backups"][0], {"name": safety, "kind": "safety"})
        self.assertTrue(result["more_backups"])
        self.assertNotIn("private", json.dumps(result))
        with patch.object(recovery210, "BACKUP_SCAN_LIMIT", 1):
            limited = recovery210.snapshot(False)
        self.assertLessEqual(len(limited["backups"]), 1)
        self.assertTrue(limited["more_backups"])


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
