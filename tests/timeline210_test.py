"""Timeline bridge, isolated SQLite history and synthetic Windows event records."""
from contextlib import closing
import tempfile
import json
from pathlib import Path
import runpy
import sqlite3
import sys
import unittest
from unittest.mock import patch

ROOT = Path(sys.argv[1]).resolve()
SCRATCH = Path(sys.argv[2])
sys.path.insert(0, str(ROOT))
import timeline210 as timeline

API = runpy.run_path(str(ROOT / "lanes_app.pyw"))["Api"]
NOW = 1798646400
SINCE = NOW - 7 * timeline.DAY


class TimelineTest(unittest.TestCase):
    def test_bridge_requires_explicit_consent_and_valid_period(self):
        with patch.object(timeline, "_windows") as events, patch.object(timeline, "_sessions") as sessions:
            for period in (None, [], "7d\0", "7d" * 10000):
                self.assertIn("error", API.timeline210_read(None, period, True))
            for consent in (None, False, "true", 1, {}):
                self.assertIn("error", API.timeline210_read(None, "7d", consent))
            with timeline._READ:
                self.assertIn("already reading", API.timeline210_read(None, "7d", True)["error"])
            events.assert_not_called()
            sessions.assert_not_called()

    def test_real_sqlite_bridge_and_partial_history(self):
        SCRATCH.mkdir(exist_ok=True)
        db = SCRATCH / "timeline.db"
        with sqlite3.connect(db) as con:
            con.executescript(timeline.store.SCHEMA)
            def session(t, fps, profile="Gaming", **extra):
                data = json.dumps(dict(profile=profile, fps=dict(game="C:/Games/Example.exe",
                    frames=fps * 60, seconds=60, **extra)))
                con.execute("INSERT INTO sessions(start,data) VALUES (?,?)", (t, data))
            session(SINCE - 1, 200)
            session(NOW - 600, 100)
            session(NOW - 500, 40, "Quiet")
            session(NOW - 400, 80, duration_ms=60000)
            session(NOW - 300, 60, duration_ms=1000)
            con.execute("INSERT INTO sessions(start,data) VALUES (?,?)", (NOW - 200, "{"))
            con.execute("INSERT INTO sessions(start,data) VALUES (?,?)", (NOW - 100, "x" * 70000))
        con.close()
        before = db.read_bytes()
        event = dict(t=NOW - 430, id=1033, name="<Example>")
        windows = {
            "boot": dict(status="read", oldest=NOW - 500, rows=[
                dict(t=NOW - 450, ms=26000), dict(t=NOW - 480, ms=20000), dict(t=NOW - 20, ms=27000)]),
            "apps": dict(status="read", oldest=SINCE - 12, capped=True, rows=[event, event, {"invalid": True}]),
            "updates": dict(status="unavailable", rows=[]),
            "settings": dict(status="read", oldest=SINCE, rows=[]),
        }
        with patch.object(timeline.store, "DB", db), patch.object(timeline.time, "time", return_value=NOW), \
                patch.object(timeline, "_windows", return_value=windows) as reader:
            result = API.timeline210_read(None, "7d", True)
            reader.assert_called_once_with(SINCE)
            self.assertEqual(db.read_bytes(), before)
            self.assertEqual(list(SCRATCH.iterdir()), [db])
        self.assertEqual([(r["kind"], r["baseline"], r["t"], r["before"], r["after"])
                          for r in result["comparisons"]],
                         [("fps", NOW - 600, NOW - 400, 100, 80), ("boot", NOW - 480, NOW - 450, 20, 26)])
        self.assertEqual(result["comparisons"][0]["label"], "Example.exe · Gaming")
        self.assertEqual(result["changes"], [dict(kind="apps", t=NOW - 430, label="Installed · <Example>")])
        coverage = result["coverage"]
        self.assertEqual(coverage["fps"]["skipped"], 3)
        self.assertEqual(coverage["boot"]["oldest"], NOW - 500)
        self.assertEqual(coverage["apps"]["skipped"], 1)
        self.assertTrue(coverage["apps"]["capped"])
        self.assertEqual(coverage["updates"]["status"], "unavailable")
        self.assertEqual(coverage["settings"]["count"], 0)

    def test_missing_database_and_event_query_failure(self):
        db = SCRATCH / "absent.db"
        with patch.object(timeline.store, "DB", db), \
                patch.object(timeline.system_tools, "ps", side_effect=RuntimeError("private data")):
            report = API.timeline210_read(None, "30d", True)
        self.assertFalse(db.exists())
        self.assertEqual(report["changes"], [])
        self.assertEqual(report["comparisons"], [])
        self.assertEqual(report["coverage"]["fps"]["status"], "empty")
        self.assertTrue(all(report["coverage"][source]["status"] == "unavailable" for source in timeline.SOURCES))

    def test_live_and_closed_wal_preserve_history_and_skip_bad_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "history.db"
            with patch.object(timeline.store, "DB", db):
                with closing(sqlite3.connect(db)) as writer:
                    writer.execute("PRAGMA journal_mode=WAL")
                    writer.executescript(timeline.store.SCHEMA)
                    for t, frames in [(NOW - 200, 6000), (NOW - 20, 4800)]:
                        data = json.dumps(dict(profile="Gaming", fps=dict(game="Example.exe", frames=frames, seconds=60)))
                        writer.execute("INSERT INTO sessions(start,data) VALUES (?,?)", (t, data))
                    writer.execute("INSERT INTO sessions(start,data) VALUES (?,CAST(X'FF' AS TEXT))", (NOW - 100,))
                    writer.execute("INSERT INTO sessions(start,data) VALUES (?,zeroblob(4000000))", (NOW - 99,))
                    writer.commit()
                    files = set(db.parent.iterdir())
                    rows, info = timeline._sessions(SINCE, NOW)
                    self.assertEqual(info["status"], "read")
                    self.assertEqual(set(db.parent.iterdir()), files)
                    self.assertEqual(rows[1][1], None)
                    games = timeline._games(rows, lambda fp: fp["seconds"], info)
                    self.assertEqual(info["skipped"], 2)
                    self.assertEqual(len(timeline._compare([], games)), 1)
                self.assertEqual(list(db.parent.iterdir()), [db])
                self.assertEqual(timeline._sessions(SINCE, NOW)[0], rows)
                self.assertEqual(list(db.parent.iterdir()), [db])

    def test_metadata_access_failure_preserves_windows_changes(self):
        events = {"updates": dict(status="read", rows=[dict(t=NOW, name="KB123")])}
        with patch.object(timeline, "_windows", return_value=events), patch.object(timeline.time, "time", return_value=NOW), \
                patch.object(Path, "lstat", side_effect=PermissionError):
            report = API.timeline210_read(None, "7d", True)
        self.assertEqual(report["coverage"]["fps"]["status"], "unavailable")
        self.assertEqual(len(report["changes"]), 1)

    def test_game_identity_duplicates_and_unmeasured_sessions(self):
        def game(path, frames):
            return json.dumps(dict(profile="Gaming", fps=dict(game=path, frames=frames, seconds=60)))
        earlier = game("C:/Alpha/Game.exe", 7200)
        later = game("D:/Beta/Game.exe", 3600)
        duplicate = earlier.replace('"frames": 7200', '"frames": 7200, "frames": 3600')
        info = {}
        games = timeline._games([(1, earlier), (2, later), (3, duplicate)] + [(4, "{}")] * 100,
                                lambda fp: fp["seconds"], info)
        self.assertEqual(timeline._compare([], games), [])
        self.assertEqual(info, {"count": 2, "skipped": 1, "unmeasured": 100})

    def test_exact_threshold_and_distinct_changes_in_one_second(self):
        a, b, c = [str(i) * 36 for i in range(3)]
        events = {"settings": dict(status="read", rows=[dict(t=NOW, old=a, new=b), dict(t=NOW, old=b, new=c)]),
                  "boot": dict(status="read", rows=[dict(t=NOW-100, ms=25010), dict(t=NOW, ms=30012)])}
        coverage, changes, boots = timeline._event_rows(events, SINCE, NOW)
        self.assertEqual(len(changes), 2)
        self.assertEqual(coverage["settings"]["count"], 2)
        self.assertEqual(len(timeline._compare(boots, {})), 1)
        events["boot"]["rows"][1]["ms"] = 30011
        self.assertEqual(timeline._compare(timeline._event_rows(events, SINCE, NOW)[2], {}), [])

    def test_powershell_projection_without_live_event_log(self):
        fixture = r"""
function Get-WinEvent($ListLog, $LogName, $FilterHashtable, [switch]$Oldest, $MaxEvents, $ErrorAction) {
    if ($ListLog) { return @{ IsEnabled=$false; RecordCount=1 } }
    $t = [DateTimeOffset]::FromUnixTimeSeconds(__SINCE__ + 10)
    if ($Oldest) { return @{ TimeCreated=$t } }
    if ($MaxEvents -ne __LIMIT__) { throw 'Expected a limited query' }
    switch ($FilterHashtable.ProviderName) {
        'MsiInstaller' {
            $ok = @('Example','1.0','0',0) | ForEach-Object { @{Value=$_} }
            $failed = @('Failed','1.0','0',1603) | ForEach-Object { @{Value=$_} }
            $bad = @('Bad','1.0','0','') | ForEach-Object { @{Value=$_} }
            return @{ TimeCreated=$t; Id=1033; Properties=@($bad) },
                   @{ TimeCreated=$t; Id=1034; Properties=@($ok) },
                   @{ TimeCreated=$t; Id=1033; Properties=@($failed) }
        }
        'Microsoft-Windows-Diagnostics-Performance' {
            $e = [pscustomobject]@{TimeCreated=$t}
            $e | Add-Member ScriptMethod ToXml {
                '<Event><EventData><Data Name="BootStartTime">2026-12-29T00:00:00.1234567Z</Data><Data Name="BootTime">26000</Data></EventData></Event>'
            }
            $bad = [pscustomobject]@{TimeCreated=$t}
            $bad | Add-Member ScriptMethod ToXml {
                '<Event><EventData><Data Name="BootStartTime">00:01</Data><Data Name="BootTime">26000</Data></EventData></Event>'
            }
            return $e,$bad
        }
        'Microsoft-Windows-UserModePowerService'  {
            $e = [pscustomobject]@{TimeCreated=$t}
            $e | Add-Member ScriptMethod ToXml {
                '<Event><EventData><Data Name="OldSchemeGuid">{381b4222-f694-41f0-9685-ff5bb260df2e}</Data><Data Name="NewSchemeGuid">{8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c}</Data></EventData></Event>'
            }
            $same = [pscustomobject]@{TimeCreated=$t}
            $same | Add-Member ScriptMethod ToXml {
                '<Event><EventData><Data Name="OldSchemeGuid">{381b4222-f694-41f0-9685-ff5bb260df2e}</Data><Data Name="NewSchemeGuid">{381b4222-f694-41f0-9685-ff5bb260df2e}</Data></EventData></Event>'
            }
            return $e,$same
        }
        'Microsoft-Windows-WindowsUpdateClient' {
            $e = [pscustomobject]@{TimeCreated=$t}
            $e | Add-Member ScriptMethod ToXml {
                '<Event><EventData><Data Name="updateTitle">Example update KB1234567</Data><Data Name="updateGuid">fixture-secret</Data></EventData></Event>'
            }
            return $e
        }
    }
}
"""
        with patch.object(timeline, "SCRIPT", fixture + timeline.SCRIPT):
            raw = timeline._windows(SINCE)
        coverage, changes, boots = timeline._event_rows(raw, SINCE, NOW)
        self.assertEqual(boots, [(1798502400, 26.0)])
        self.assertTrue(coverage["boot"]["disabled"])
        self.assertEqual(coverage["boot"]["skipped"], 1)
        self.assertEqual(coverage["apps"]["skipped"], 1)
        self.assertEqual([r["label"] for r in changes],
                         ["Removed · Example", "Balanced → High performance", "Installed · Example update KB1234567"])
        self.assertEqual(coverage["settings"]["count"], 1)
        self.assertNotIn("fixture-secret", json.dumps(raw))


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
