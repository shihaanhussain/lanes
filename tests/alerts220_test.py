"""Notification Centre checks using synthetic profiles and device providers."""
import ast
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import alerts220
import lanes
import recovery210
import store


class Alerts220Tests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = self.home / "profile.db"
        self.enterContext(patch.object(store, "DB", self.db))
        self.enterContext(patch.object(store, "_ready", False))
        self.enterContext(patch.object(lanes, "STATE", self.home / "state.json"))
        self.enterContext(patch.object(lanes, "_lanes_alive", return_value=False))
        self.provider = self.enterContext(patch.object(alerts220, "_device_provider", return_value=None))
        self.health = self.enterContext(patch.object(alerts220.health210, "snapshot",
                                                     return_value={"status": "ok", "rows": []}))
        self.centre = alerts220.Centre()

    def snapshot(self, drive=None, *, busy=False):
        return self.centre.snapshot(lambda: recovery210.snapshot(busy, include_backups=False), drive)

    def test_empty_and_no_background_reads(self):
        self.health.assert_not_called()
        self.provider.assert_not_called()
        self.assertEqual(self.snapshot(), {"status": "ok", "rows": [], "unavailable": []})
        self.health.assert_called_once_with()
        self.assertEqual(list(self.home.iterdir()), [])

    def test_recovers_real_evidence_and_only_uses_allowed_details(self):
        lanes.STATE.write_text(json.dumps({
            "daemon_pid": None, "profile": "private profile", "tweaks": {"key": "private value"}
        }))
        store.put("file_power_last", {"state": "Paused", "source": "private path"})
        store.put("slot_restore", {"before": 1})
        store.add_session({"start": 100, "end": 200, "not_restored": ["private setting"]})
        store.add_session({"start": 100, "end": 200, "not_restored": ["private setting"]})
        self.health.return_value["rows"] = [
            dict(state="normal", label="Normal", action="cpu", advice="Unused"),
            dict(state="high", label="Disk C:", action="disk", evidence="96% of space used.", advice="Review files."),
            dict(state="high", label="Disk D:", action="disk", evidence="95% of space used.", advice="Review files."),
            dict(state="context", label="Startup apps", action="startup", advice="Review startup apps."),
        ]
        baseline = store.WRITES[0]
        with patch.object(recovery210, "_backups") as backups:
            report = self.snapshot({"level": "bad"})
        backups.assert_not_called()
        rows = report["rows"]
        self.assertEqual(len(rows), 9)
        self.assertEqual({row["kind"] for row in rows}, {"alert", "failure", "recommendation", "pending"})
        self.assertEqual({row["target"] for row in rows}, {"drive", "disk", "startup", "recovery", "copy"})
        self.assertEqual([row["end"] for row in rows if row["title"] == "Failed restore"], [200])
        self.assertEqual(len({row["id"] for row in rows}), len(rows))
        self.assertNotIn("private", json.dumps(report))
        self.assertEqual(store.WRITES[0], baseline)
        self.assertFalse(any(row["target"] == "copy" for row in self.snapshot(busy=True)["rows"]))

    def test_optional_device_choices_and_matched_evidence(self):
        provider = SimpleNamespace(
            snapshot=Mock(return_value={"local:☀", "unknown"}),
            choices=Mock(return_value=[
                {"id": "local:☀", "label": "Synthetic speaker"},
                {"id": "local:☀", "label": "Synthetic speaker"},
                {"id": "local:invalid", "label": "Hidden\ncontrol"},
                {"id": "other", "label": "No current event"},
            ])
        )
        self.provider.return_value = provider
        self.assertEqual(alerts220.device_choices(),
                         [{"id": "local:☀", "label": "Synthetic speaker"},
                          {"id": "other", "label": "No current event"}])
        rows = self.snapshot()["rows"]
        self.assertEqual([(row["target"], row["detail"]) for row in rows], [("devices", "Synthetic speaker")])
        self.assertNotIn("local:", str(rows))
        provider.snapshot.return_value = {None}
        self.assertEqual(self.snapshot()["unavailable"], ["device events"])
        provider.choices.side_effect = RuntimeError("private data")
        self.assertEqual(alerts220.device_choices(), [])
        self.provider.return_value = None
        self.assertEqual(self.snapshot()["unavailable"], [])

    def test_large_device_lists_and_ambiguous_labels(self):
        choices = [dict(id=f"speaker-{i}", label=f"Speaker {i}") for i in range(131)]
        conflicts = [dict(id="dock", label="Dock microphone"), dict(id="dock", label="Dock speakers")]
        provider = SimpleNamespace(snapshot=Mock(return_value={"speaker-1"}), choices=Mock(return_value=choices))
        self.provider.return_value = provider
        self.assertEqual(alerts220.device_choices(), choices)
        self.assertEqual([row["detail"] for row in self.snapshot()["rows"]], ["Speaker 1"])
        provider.snapshot.return_value = {"dock", *(choice["id"] for choice in choices)}
        for duplicates in (conflicts, conflicts[::-1]):
            provider.choices.return_value = [*duplicates, *choices]
            self.assertEqual(alerts220.device_choices(), choices)
            result = self.snapshot()
            self.assertEqual(result["unavailable"], ["device events"])
            self.assertEqual([row["detail"] for row in result["rows"]], [x["label"] for x in choices])

    def test_unreadable_state_can_be_replaced(self):
        disk = {"level": "watch"}
        store.put(alerts220.STATE_KEY, {})
        for value in ("CAST(X'FF' AS TEXT)", "CAST(zeroblob(4000000) AS TEXT)"):
            with store._db() as db:
                db.execute("UPDATE settings SET value=" + value + " WHERE key=?", (alerts220.STATE_KEY,))
                original = db.getlimit(sqlite3.SQLITE_LIMIT_LENGTH)
                with patch.object(alerts220.json, "loads", side_effect=AssertionError("Damaged bytes reached JSON")):
                    self.assertEqual(alerts220._read_state(db), {})
                self.assertEqual(db.getlimit(sqlite3.SQLITE_LIMIT_LENGTH), original)
            result = self.snapshot(disk)
            self.assertEqual(result["unavailable"], [])
            item = result["rows"][0]
            self.assertEqual(item["state"], "unread")
            self.assertEqual(self.centre.set_state(item["id"], "read")["status"], "ok")
            self.assertEqual(self.snapshot(disk)["rows"][0]["state"], "read")

    def test_dismissal_does_not_hide_later_interruptions(self):
        def interrupt(name):
            lanes.STATE.write_text(json.dumps(dict(daemon_pid=None, profile=name)))
            store.put("file_power_last", dict(state="Interrupted", source=name))

        interrupt("private A")
        original = self.snapshot()["rows"]
        self.assertEqual(len(original), 2)
        for row in original:
            self.assertEqual(self.centre.set_state(row["id"], "dismissed")["status"], "ok")
        self.centre = alerts220.Centre()
        self.assertEqual([row["state"] for row in self.snapshot()["rows"]], ["dismissed", "dismissed"])
        lanes.STATE.unlink()
        store.delete("file_power_last")
        self.assertEqual(self.snapshot()["rows"], [])
        interrupt("private B")
        later = self.snapshot()["rows"]
        self.assertEqual([row["state"] for row in later], ["unread", "unread"])
        self.assertTrue({r["id"] for r in original}.isdisjoint(r["id"] for r in later))
        self.assertNotIn("private", json.dumps(later))
        self.assertNotIn("private", json.dumps(store.get(alerts220.STATE_KEY)))

    def test_distinct_sessions_same_end_time_and_count(self):
        for start in (100, 110):
            store.add_session({"start": start, "end": 200, "not_restored": [f"private {start}"]})
        rows = self.snapshot()["rows"]
        self.assertEqual(len(rows), 2)
        self.assertNotEqual(rows[0]["id"], rows[1]["id"])
        self.assertNotIn("private", json.dumps(rows))
        self.assertEqual(self.centre.set_state(rows[0]["id"], "dismissed")["status"], "ok")
        self.assertEqual([row["state"] for row in self.snapshot()["rows"]], ["dismissed", "unread"])

    def test_state_survives_restart_and_ignores_state_from_restored_backup(self):
        store.put("slot_restore", {"before": 1})
        disk = {"level": "watch"}
        rows = self.snapshot(disk)["rows"]
        drive_id, recovery_id = [row["id"] for row in rows]
        nonexistent = "a" * 32
        self.assertEqual(self.centre.set_state(nonexistent, "read"), {"status": "invalid"})
        self.assertEqual(self.centre.set_state(recovery_id, ["read"]), {"status": "invalid"})
        self.assertEqual(self.centre.set_state(recovery_id, "read")["status"], "ok")
        backup = self.home / "external.db"
        store.backup(backup)
        with closing(sqlite3.connect(backup)) as db, db:
            db.execute("UPDATE settings SET value=? WHERE key=?",
                       (json.dumps({recovery_id: "dismissed"}), alerts220.STATE_KEY))
            db.execute("DELETE FROM settings WHERE key='slot_restore'")
            db.execute("INSERT INTO settings VALUES ('drive_health_alerts','true',0)")
        self.assertEqual(self.centre.set_state(drive_id, "dismissed")["status"], "ok")

        store.restore(backup)
        self.centre = alerts220.Centre()
        self.assertEqual(self.centre.set_state(drive_id, "unread")["status"], "invalid")
        self.assertEqual([row["state"] for row in self.snapshot(disk)["rows"]], ["dismissed", "read"])
        self.assertIsNone(store.get("drive_health_alerts"))
        self.assertEqual(self.centre.set_state(drive_id, "unread")["status"], "ok")
        self.assertEqual(self.snapshot(disk)["rows"][0]["state"], "unread")

    def test_bounded_state_busy_and_partial_results(self):
        store.put(alerts220.STATE_KEY, "x" * alerts220.MAX_STATE_BYTES)
        self.health.return_value = {"status": "busy"}
        disk = {"level": "bad"}
        report = self.snapshot(disk)
        ident = report["rows"][0]["id"]
        self.assertEqual(report["rows"][0]["state"], "unread")
        self.assertEqual(report["unavailable"], ["Lanes Health"])
        with self.centre._lock:
            self.assertEqual(self.snapshot(disk), {"status": "busy"})
            self.assertEqual(self.centre.set_state(ident, "read"), {"status": "busy"})
        store.put(alerts220.STATE_KEY, {f"{index:032x}": "read" for index in range(alerts220.MAX_STATE)})
        self.assertEqual(self.centre.set_state(ident, "dismissed")["status"], "ok")
        states = store.get(alerts220.STATE_KEY)
        self.assertEqual(len(states), alerts220.MAX_STATE)
        self.assertNotIn("0" * 32, states)
        self.assertEqual(states[ident], "dismissed")

    def test_real_bridge_methods_use_cached_summary_and_optional_choices(self):
        tree = ast.parse((ROOT / "lanes_app.pyw").read_text(encoding="utf-8"))
        api = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "Api")
        methods = [node for node in api.body if isinstance(node, ast.FunctionDef)
                   and node.name in ("alerts220_snapshot", "alerts220_set_state", "device_choices220")]
        scope = {"alerts220": alerts220}
        exec(compile(ast.Module(body=methods, type_ignores=[]), "lanes_app.pyw", "exec"), scope)
        bridge = SimpleNamespace(_alerts220=self.centre, _drive_level={"level": "watch"})
        file_power = SimpleNamespace(busy=Mock(return_value=False))
        with patch.dict(sys.modules, {"file_power": file_power}):
            report = scope["alerts220_snapshot"](bridge)
        file_power.busy.assert_called_once_with()
        self.assertEqual(report["rows"][0]["target"], "drive")
        self.assertEqual(scope["alerts220_set_state"](bridge, report["rows"][0]["id"], "read")["status"], "ok")
        self.assertEqual(scope["device_choices220"](bridge), [])


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
