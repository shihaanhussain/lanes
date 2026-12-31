"""Game Intelligence against an isolated Lanes session database."""

import json
import os
from pathlib import Path
import runpy
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class Game210Tests(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory(ignore_cleanup_errors=True))
        self.db = Path(self.temp) / "test.db"
        with patch.dict(os.environ, {"LANES_HOME": self.temp, "LANES_DB": str(self.db)}):
            import game210
            import store
        self.game210, self.store = game210, store
        self.enterContext(patch.object(store, "DB", self.db))
        self.enterContext(patch.object(store, "_ready", False))

    def save(self, mode, game, frames=None, seconds=300, low=40, **extra):
        fps = None if frames is None else dict(game=game, frames=frames, seconds=seconds, low1=low)
        if fps and "duration_ms" in extra:
            fps["duration_ms"] = extra.pop("duration_ms")
        self.store.add_session(dict(start=extra.pop("start", 10), end=400, profile=mode, game=game, fps=fps, **extra))

    def read_bridge(self):
        before = self.db.read_bytes()
        with patch.dict(os.environ, {"LANES_HOME": self.temp, "LANES_DB": str(self.db)}):
            bridge = runpy.run_path(str(ROOT / "lanes_app.pyw"))["Api"]
            with patch.object(self.store, "_db", side_effect=AssertionError("Read-only route")):
                result = bridge.game210_comparisons(None)
        self.assertEqual(self.db.read_bytes(), before)
        self.assertIsNone(result["error"])
        return result

    def test_local_bridge_compares_weighted_measurements_without_writing(self):
        self.save("Baseline", "Demo.EXE", 9000, seconds=100, low=30, duration_ms=100000)
        self.save("Baseline", "demo.exe", 10000, seconds=200, low=20)
        self.save("Gaming", "demo.exe", 24000, low=18, heat={"gpu_slow_s": 40})
        self.save("Gaming", "demo.exe")
        self.save("Streaming", "demo.exe", 30000)
        result = self.read_bridge()
        game, = result["games"]
        self.assertEqual(game["game"], "demo.exe")
        self.assertTrue(game["complete"])
        self.assertEqual(game["before"]["seconds"], 300)
        self.assertAlmostEqual(game["before"]["average_fps"], 19000 / 300)
        self.assertIsNone(game["before"]["low1_fps"])
        self.assertEqual(game["after"]["sessions"], 2)
        self.assertEqual(game["after"]["measured"], 1)
        self.assertAlmostEqual(game["change_percent"]["average_fps"], 100 * (24000 / 19000 - 1))
        self.assertNotIn("low1_fps", game["change_percent"])
        self.assertNotIn("lower 1% lows", game["recommendations"][0])
        self.assertIn("thermal slowing", game["recommendations"][1])

    def test_incomplete_results_never_borrow_from_other_games_or_modes(self):
        self.save("Baseline", "first.exe", 12000, seconds=299)
        self.save("Gaming", "first.exe", 16000, low=float("nan"))
        self.save("Gaming", "second.exe", 24000)
        self.save("Baseline", "idle.exe")
        self.save("Gaming", "<script>.exe", 24000)
        first, idle, second = self.game210.read_history(self.db)["games"]
        self.assertEqual([row["game"] for row in (first, idle, second)], ["first.exe", "idle.exe", "second.exe"])
        for row in (first, idle, second):
            self.assertFalse(row["complete"])
            self.assertIsNone(row["change_percent"])
        self.assertEqual(first["reasons"], ["Baseline has less than five measured minutes.",
                                             "Gaming has no usable FPS measurement."])
        self.assertIsNone(idle["before"]["average_fps"])
        self.assertEqual(second["after"]["measured"], 1)

    def test_same_profile_before_after_uses_play_order_and_valid_names(self):
        self.save("Gaming", "O'Brien.exe", 22500, low=30, start=800)
        self.save("Gaming", "O'Brien.exe", 18000, low=40, start=100)
        game, = self.read_bridge()["games"]
        self.assertTrue(game["complete"])
        self.assertEqual(game["game"], "o'brien.exe")
        self.assertEqual(game["labels"], ("Before", "After"))
        self.assertEqual(game["change_percent"], {"average_fps": 25, "low1_fps": -25})
        self.assertIn("lower 1% lows", game["recommendations"][0])

    def test_pooled_percentiles_do_not_produce_stutter_advice(self):
        self.save("Baseline", "demo.exe", 27000, seconds=900, low=30)
        self.save("Baseline", "demo.exe", 27000, seconds=300, low=90)
        self.save("Gaming", "demo.exe", 13500, low=45)
        game, = self.game210.read_history(self.db)["games"]
        self.assertIsNone(game["before"]["low1_fps"])
        self.assertEqual(game["change_percent"], {"average_fps": 0})
        self.assertNotIn("stutter", game["recommendations"][0])
        pair, = game["alternatives"]
        self.assertEqual(pair["change_percent"]["low1_fps"], 200)

    def test_rounding_and_conflicting_durations(self):
        for ms in (17638, 132783, 149579):
            self.save("Baseline", "demo.exe", 5000, seconds=round(ms / 1000), duration_ms=ms)
        self.save("Gaming", "demo.exe", 18000, seconds=30, duration_ms=300000)
        game, = self.game210.read_history(self.db)["games"]
        profiles = game["alternatives"][-1]
        self.assertEqual(profiles["before"]["seconds"], 300)
        self.assertEqual(profiles["after"]["measured"], 0)
        self.assertFalse(profiles["complete"])
        self.save("Gaming", "demo.exe", 18000)
        self.assertTrue(self.game210.read_history(self.db)["games"][0]["complete"])

    def test_invalid_text_and_oversized_values_are_skipped_before_loading(self):
        self.save("Gaming", "demo.exe", 18000)
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute("INSERT INTO sessions(data) VALUES (CAST(x'80' AS TEXT)), (CAST(zeroblob(1048576) AS TEXT))")
        connect = sqlite3.connect

        def bounded(*args, **kwargs):
            con = connect(*args, **kwargs)
            con.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 70000)
            return con

        with patch.object(sqlite3, "connect", bounded):
            result = self.game210.read_history(self.db)
        self.assertIsNone(result["error"])
        self.assertEqual(result["skipped"], 2)
        self.assertEqual(result["games"][0]["game"], "demo.exe")

    def test_live_and_closed_wal_reads_preserve_sidecars(self):
        with closing(sqlite3.connect(self.db)) as writer:
            self.assertEqual(writer.execute("PRAGMA journal_mode=WAL").fetchone(), ("wal",))
            writer.execute("PRAGMA wal_autocheckpoint=0")
            writer.executescript(self.store.SCHEMA)
            fps = dict(game="Demo.exe", frames=18000, seconds=300, low1=40)
            writer.execute("INSERT INTO sessions(data) VALUES (?)",
                           (json.dumps(dict(profile="Gaming", fps=fps)),))
            writer.commit()
            files = set(self.db.parent.iterdir())
            self.assertTrue({Path(str(self.db) + suffix) for suffix in ("-wal", "-shm")} <= files)
            live = self.game210.read_history(self.db)
            self.assertIsNone(live["error"])
            self.assertEqual(live["games"][0]["after"]["average_fps"], 60)
            self.assertEqual(set(self.db.parent.iterdir()), files)
        self.assertEqual(set(self.db.parent.iterdir()), {self.db})
        before = self.db.read_bytes()
        self.assertEqual(self.game210.read_history(self.db), live)
        self.assertEqual(set(self.db.parent.iterdir()), {self.db})
        self.assertEqual(self.db.read_bytes(), before)

    def test_empty_and_corrupt_history_and_scan_bound(self):
        self.assertEqual(self.game210.read_history(self.db)["games"], [])
        self.assertFalse(self.db.exists())
        self.save("Baseline", "older.exe", 12000)
        self.save("Baseline", "recent.exe", 12000)
        with closing(sqlite3.connect(self.db)) as con, con:
            con.executemany("INSERT INTO sessions(data) VALUES (?)", [("{",), ("x" * 65537,)])
        with patch.object(self.game210, "HISTORY_LIMIT", 3):
            result = self.game210.read_history(self.db)
        self.assertTrue(result["limited"])
        self.assertEqual(result["skipped"], 2)
        self.assertEqual([row["game"] for row in result["games"]], ["recent.exe"])
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute("PRAGMA user_version=999")
        result = self.game210.read_history(self.db)
        self.assertEqual(result["games"], [])
        self.assertIn("could not be read", result["error"])


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
