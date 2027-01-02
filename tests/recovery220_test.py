"""Recovery Centre tests using disposable databases and synthetic devices."""
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
PROFILE = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.update(LANES_HOME=PROFILE.name, LANES_DB=str(Path(PROFILE.name) / "lanes.db"))

import convert
import db_safety
import recovery220 as feature
import store


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory(dir=PROFILE.name)))
        self.db = self.home / "lanes.db"
        self.enterContext(patch.object(store, "DB", self.db))
        self.enterContext(patch.object(store, "_ready", False))
        self.enterContext(patch.object(store, "WRITES", [0]))
        self.enterContext(patch.object(db_safety.shutil, "disk_usage", return_value=SimpleNamespace(free=1 << 40)))
        self.service = feature.Recovery()
        self.folder = self.home / "backups"
        self.folder.mkdir()
        self.name = "lanes-20261230-111111-fixture1.db"
        self.backup = self.folder / self.name

    def seed(self):
        store.put("convert", {"quality": "small", "side": 1280, "clean": True, "folder": "backup-path"})
        store.put("cli", True)
        store.put("slot_restore", {"before": "older"})
        store.put("backup_schedule", True)
        store.put(feature.RECEIPT, {"at": 1, "safety": "before-restore-20261229-111111-fixture2.db"})
        store.backup(self.backup)
        store.put("convert", {"quality": "high", "folder": str(self.home), "last": {"image": "png"}})
        store.put("cli", False)
        store.put("slot_restore", {"before": "current"})
        store.put("backup_schedule", False)
        store.delete(feature.RECEIPT)
        store.add_session({"start": 5, "end": 6})

    def test_preview_restore_verify_and_reverse_from_verified_safety_copy(self):
        self.seed()
        before = store.WRITES[0]
        preview = self.service.preview(self.name)
        self.assertTrue(feature.validate(self.name)["valid"])
        self.assertEqual(preview["changes"], [
            {"label": "Conversion quality", "before": "High", "after": "Small"},
            {"label": "Maximum long side", "before": "Original size", "after": "1280 px"},
            {"label": "Remove metadata", "before": "Off", "after": "On"},
        ])
        self.assertNotIn("backup-path", repr(preview))
        self.assertEqual(store.WRITES[0], before)
        self.assertEqual(list(self.folder.iterdir()), [self.backup])
        for flag in (None, False, 1, "true"):
            self.assertIn("error", self.service.restore(preview["token"], flag))
        self.assertIn("error", feature.Recovery().restore(preview["token"], True))
        result = self.service.restore(preview["token"], True)
        saved = result["verified"]["safety"]
        self.assertTrue(feature.validate(saved)["valid"])
        self.assertEqual(convert.options()["quality"], "small")
        self.assertEqual(store.get("convert"), {
            "quality": "small", "side": 1280, "clean": True, "folder": str(self.home), "last": {"image": "png"},
        })
        self.assertIs(store.get("cli"), False)
        self.assertEqual(store.get("slot_restore"), {"before": "current"})
        self.assertIs(store.get("backup_schedule"), False)
        self.assertEqual(len(store.sessions()), 1)
        self.assertIn("error", self.service.restore(preview["token"], True))
        self.assertEqual(self.service.preview(self.name), {"changes": []})
        self.assertEqual(feature.status()["last"], result["verified"])
        reverse = feature.Recovery()
        self.assertIn("verified", reverse.restore(reverse.preview(saved)["token"], True))
        self.assertEqual(convert.options()["quality"], "high")
        self.assertEqual(convert.options()["side"], 0)
        self.assertIs(convert.options()["clean"], False)

    def test_custom_long_side_restore_and_reverse(self):
        store.put("convert", {"side": 1538})
        store.backup(self.backup)
        store.put("convert", {"side": 2790, "folder": "current"})
        preview = self.service.preview(self.name)
        self.assertEqual(preview["changes"], [
            {"label": "Maximum long side", "before": "2790 px", "after": "1538 px"}])
        result = self.service.restore(preview["token"], True)
        self.assertEqual(store.get("convert"), {"side": 1538, "folder": "current"})
        reverse = self.service.preview(result["verified"]["safety"])
        self.assertIn("verified", self.service.restore(reverse["token"], True))
        self.assertEqual(store.get("convert"), {"side": 2790, "folder": "current"})

    def test_long_side_backup_limits(self):
        self.seed()
        for side in (0, 64, 8192, 62, 65, 8193, 8194, -64, True, False, 64.0, "64", None, []):
            with self.subTest(side=side):
                with closing(sqlite3.connect(self.backup)) as db, db:
                    db.execute("UPDATE settings SET value=? WHERE key='convert'", (json.dumps({"side": side}),))
                if type(side) is int and side in (0, 64, 8192):
                    self.assertTrue(feature.validate(self.name)["valid"])
                else:
                    self.assertIn("error", self.service.preview(self.name))

    def test_receipt_is_preserved_by_existing_full_restore(self):
        self.seed()
        token = self.service.preview(self.name)["token"]
        outcome = self.service.restore(token, True)["verified"]
        store.restore(self.backup)
        self.assertEqual(feature.status()["last"], outcome)

    def test_malformed_links_and_unsupported_backups(self):
        self.seed()
        for name in (None, {}, "../" + self.name, self.name + ":stream", self.name * 500):
            self.assertIn("error", feature.validate(name))
        linked = self.folder / "lanes-20261230-111111-fixture2.db"
        linked.hardlink_to(self.backup)
        self.assertIn("error", feature.validate(self.name))
        self.assertIn("error", feature.validate(linked.name))
        linked.unlink()
        with closing(sqlite3.connect(self.backup)) as db, db:
            db.execute("PRAGMA user_version=99")
        self.assertIn("error", feature.validate(self.name))
        with closing(sqlite3.connect(self.backup)) as db, db:
            db.execute("PRAGMA user_version=1")
            db.execute("UPDATE settings SET value=? WHERE key='convert'", ('{"side":true}',))
        self.assertIn("error", feature.validate(self.name))
        with closing(sqlite3.connect(self.backup)) as db, db:
            db.execute("UPDATE settings SET value=zeroblob(?) WHERE key='convert'", (feature.MAX_RECORD + 1,))
        self.assertIn("error", feature.validate(self.name))
        self.backup.write_bytes(b"not sqlite")
        self.assertIn("error", feature.validate(self.name))

    def test_stale_discarded_expired_and_replaced_previews_refuse_changes(self):
        self.seed()
        token = self.service.preview(self.name)["token"]
        store.put("convert", {"quality": "medium"})
        with patch.object(store, "_before_restore") as safety:
            self.assertIn("error", self.service.restore(token, True))
            token = self.service.preview(self.name)["token"]
            self.service.discard(token)
            self.assertIn("error", self.service.restore(token, True))
            token = self.service.preview(self.name)["token"]
            with patch.object(feature.time, "monotonic", return_value=self.service._preview.expires + 1):
                self.assertIn("error", self.service.restore(token, True))
            token = self.service.preview(self.name)["token"]
            moved = self.backup.with_suffix(".old")
            self.backup.rename(moved)
            self.backup.write_bytes(moved.read_bytes())
            self.assertIn("error", self.service.restore(token, True))
            safety.assert_not_called()
        self.assertEqual(store.get("convert"), {"quality": "medium"})

    def test_refuses_busy_writer_without_retry(self):
        self.seed()
        token = self.service.preview(self.name)["token"]
        with closing(sqlite3.connect(self.db)) as writer, patch.object(store, "_before_restore") as safety:
            writer.execute("BEGIN IMMEDIATE")
            self.assertIn("error", self.service.restore(token, True))
            writer.rollback()
            self.assertIn("error", self.service.restore(token, True))
            safety.assert_not_called()

    def test_safety_copy_and_verification_failures_leave_current_settings(self):
        self.seed()
        before = store.get("convert")
        token = self.service.preview(self.name)["token"]
        with patch.object(store, "_before_restore", side_effect=OSError("private")) as safety:
            result = self.service.restore(token, True)
            self.assertNotIn("private", result["error"])
            self.assertIn("error", self.service.restore(token, True))
            safety.assert_called_once()
        self.assertEqual(store.get("convert"), before)
        token = self.service.preview(self.name)["token"]
        original = feature._row

        def mismatch(db, key):
            row, record = original(db, key)
            if key == feature.RECEIPT:
                return row, {}
            return row, record

        with patch.object(feature, "_row", side_effect=mismatch):
            self.assertIn("error", self.service.restore(token, True))
        self.assertEqual(store.get("convert"), before)
        self.assertIsNone(store.get(feature.RECEIPT))
        self.assertEqual(len(list(self.folder.glob("before-restore-*.db"))), 1)

    def test_restore_appearance_mode_reserve_and_damaged_current_field_only(self):
        store.put("ui", {"theme": "light", "path": "private backup"})
        store.put("profiles", {"Work": {"reserve_gb": 5, "trigger": ["private.exe"], "power": True},
                               "Foreign": {"reserve_gb": 2}})
        store.put("convert", {"quality": "high"})
        store.put("alerts220_state", {"backup": "dismissed"})
        store.backup(self.backup)
        store.put("ui", {"theme": "dark", "key": "kept"})
        store.put("convert", {"quality": "legacy", "folder": "current"})
        store.put("profiles", {"Work": {"reserve_gb": 1, "trigger": [], "power": False}})
        store.put("alerts220_state", {"live": "read"})
        preview = self.service.preview(self.name)
        self.assertEqual([r["label"] for r in preview["changes"]],
                         ["Conversion quality", "Appearance", "Work queued-job RAM reserve"])
        self.assertEqual(preview["changes"][0]["before"], "Invalid saved value")
        self.assertNotIn("private", str(preview))
        result = self.service.restore(preview["token"], True)
        self.assertEqual(result["theme"], "light")
        self.assertEqual(store.get("convert"), {"quality": "high", "folder": "current"})
        self.assertEqual(store.get("ui"), {"theme": "light", "key": "kept"})
        self.assertEqual(store.get("profiles"), {"Work": {"reserve_gb": 5, "trigger": [], "power": False}})
        self.assertEqual(store.get("alerts220_state"), {"live": "read"})
        self.assertNotIn("incident", str(result))

    def test_appearance_only_stale_and_invalid_theme(self):
        store.put("ui", {"theme": "light"})
        store.backup(self.backup)
        store.put("ui", {"theme": "dark"})
        preview = self.service.preview(self.name)
        self.assertEqual(preview["changes"], [{"label": "Appearance", "before": "Dark", "after": "Light"}])
        store.put("ui", {"theme": "black"})
        self.assertIn("error", self.service.restore(preview["token"], True))
        with closing(sqlite3.connect(self.backup)) as db, db:
            db.execute("UPDATE settings SET value=? WHERE key='ui'", (json.dumps({"theme": "invalid"}),))
        self.assertIn("error", feature.validate(self.name))

    def test_rejects_sidecars_ambiguous_rows_and_parallel_validation(self):
        self.seed()
        with self.service._lock, patch.object(feature, "_backup") as scan:
            self.assertIn("error", feature.validate(self.name))
            self.assertIn("error", feature.Recovery().preview(self.name))
            scan.assert_not_called()
        for suffix in ("-journal", "-wal", "-shm"):
            sidecar = self.folder / (self.name + suffix)
            sidecar.write_bytes(b"pending transaction")
            self.assertIn("error", feature.validate(self.name))
            self.assertIn("error", self.service.preview(self.name))
            sidecar.unlink()
        with closing(sqlite3.connect(self.backup)) as db, db:
            db.execute("ALTER TABLE settings RENAME TO old")
            db.execute("CREATE TABLE settings AS SELECT * FROM old")
            db.execute("INSERT INTO settings VALUES ('convert', ?, 123)", (json.dumps({"quality": "high"}),))
        self.assertIn("error", feature.validate(self.name))

    def test_oversized_merge_fails_before_safety_copy(self):
        self.seed()
        original = {"quality": "high", "preserve": ""}
        original["preserve"] = "x" * (feature.MAX_RECORD - len(json.dumps(original)) - 1)
        store.put("convert", original)
        with patch.object(store, "_before_restore") as safety:
            self.assertIn("error", self.service.preview(self.name))
            safety.assert_not_called()
        self.assertEqual(store.get("convert"), original)

    def test_optional_devices_and_empty_profile_are_read_only(self):
        with patch.dict(sys.modules, {"device_events220": None}):
            self.assertEqual(feature.device_choices(), [])
            self.assertEqual(feature.status(), {"last": None, "devices": None})
        provider = SimpleNamespace(snapshot=lambda: {"fake:1", "unlisted"}, choices=lambda: [
            {"id": "fake:1", "label": "Test headset", "other": "private"},
            {"id": "fake:1", "label": "Test headset"},
            {"id": "fake:2", "label": "Disconnected microphone"},
            {"id": "fake:3", "label": "x" * 121},
            {"id": "bad\nidentifier", "label": "Invalid"},
        ])
        with patch.dict(sys.modules, {"device_events220": provider}):
            self.assertEqual(feature.device_choices(), [
                {"id": "fake:1", "label": "Test headset"},
                {"id": "fake:2", "label": "Disconnected microphone"},
            ])
            self.assertEqual(feature.status(), {"last": None, "devices": ["Test headset"]})
        self.assertFalse(self.db.exists())


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
