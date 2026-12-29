"""Mode engine regression tests. No live games, input devices, FPS capture, or OS changes."""
from contextlib import ExitStack
from pathlib import Path
import runpy
import sys
import unittest
from unittest.mock import Mock, patch

src = Path(sys.argv[1])
sys.path.insert(0, str(src))
import graphics_pref
import lanes
import store

FIRST, SECOND = "mock-first.exe", "mock-second.exe"
A, B = {FIRST: [11]}, {SECOND: [22]}
BOTH = {**A, **B}


class Handoff(unittest.TestCase):
    def exercise(self, ticks, mode="Gaming", rules=False, **options):
        profile = dict(trigger=[FIRST, SECOND], pause=[], boost=[], measure=True)
        profile.update(options)
        calls, records = [], []
        with ExitStack() as stack:
            def fake(obj, name, **kw):
                return stack.enter_context(patch.object(obj, name, **kw))
            for name, value in dict(pause={}, resume=set(), named_pids=set(), queue_read=[],
                                    profiles={mode: profile}, load={}, gpu_now={}, auto_games=[]).items():
                fake(lanes, name, return_value=value)
            for name in ("keep_watched", "mode_changed", "restore_priority", "save",
                         "raise_priorities", "track_heat"):
                fake(lanes, name)
            fake(lanes, "ACTIVE", new=mode)
            fake(lanes, "ONE_MATCH", new=True)
            fake(lanes, "FOCUS").is_set.return_value = False
            fake(lanes, "STOP").is_set.side_effect = [False] * len(ticks) + [True]
            tick = iter(ticks)
            front = fake(lanes, "front_pid")
            def names():
                apps, front.return_value = next(tick)
                return apps
            fake(lanes, "by_name", side_effect=names)
            if not rules:
                fake(graphics_pref, "match", return_value=None)
            fake(lanes.tweaks, "apply")
            fake(lanes.tweaks, "undo", return_value=[])
            fake(lanes.tweaks, "fps_start", side_effect=lambda game: calls.append(("start", game)))
            fake(lanes.tweaks, "fps_stop", side_effect=lambda: calls.append(("stop",)))
            fake(lanes, "game_mouse", side_effect=lambda game: "curve-" + game if game else None)
            fake(lanes, "mouse", side_effect=lambda fn, *args: calls.append((fn.__name__, *args)))
            fake(store, "add_session", side_effect=records.append)
            errors = fake(lanes, "log")
            lanes.loop([], set(), {}, {})
            errors.assert_not_called()
            self.assertIsNone(lanes.ACTIVE)
        return calls, records

    def test_fps_switch_without_idle_tick(self):
        calls, records = self.exercise([(A, 11), (B, 22), (B, 22), ({}, 0)])
        self.assertEqual([c for c in calls if c[0] in ("start", "stop")],
                         [("start", FIRST), ("stop",), ("start", SECOND), ("stop",)])
        self.assertEqual([r["game"] for r in records], [FIRST, SECOND])

    def test_mouse_switch_when_both_running_then_focus_leaves(self):
        calls, records = self.exercise([(A, 11), (BOTH, 22), (BOTH, 99), (B, 22), ({}, 0)],
                                       mode="Baseline", measure=False)
        self.assertEqual(calls, [("mouse_on", "curve-" + FIRST), ("mouse_off",),
                                 ("mouse_on", "curve-" + SECOND), ("mouse_off",)])
        self.assertEqual([r["game"] for r in records], [FIRST, SECOND])

    def test_rule_follows_second_game(self):
        first, second = "c:\\games\\" + FIRST, "c:\\games\\" + SECOND
        rules = {first: "capture", second: "light"}
        with patch.object(store, "get", return_value=rules), patch.object(lanes.psutil, "Process") as proc:
            proc.side_effect = lambda pid: Mock(exe=Mock(return_value={11: first, 22: second}[pid]))
            _, records = self.exercise([(A, 11), (BOTH, 22), (BOTH, 99), ({}, 0)], rules=True)
        self.assertEqual([(r["game"], r["game_rule"]) for r in records],
                         [(FIRST, "capture"), (SECOND, "light")])

    def test_frame_helper_finishes_cleanup_before_allowing_restart(self):
        import json
        import tempfile
        t = lanes.tweaks
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
            live = Path(tmp) / "live"
            stack.enter_context(patch.object(t, "FPS_LIVE", live))
            stack.enter_context(patch.object(t, "FPS_STOP", Path(tmp) / "stop"))
            stack.enter_context(patch.object(t, "presentmon", return_value="fake"))
            proc = stack.enter_context(patch.object(t.subprocess, "Popen"))
            proc.return_value.stdout = []
            proc.return_value.poll.return_value = 0
            cleanup = stack.enter_context(patch.object(t, "_run"))
            cleanup.side_effect = lambda *a, **k: self.assertFalse(json.loads(live.read_text())["done"])
            t._fps_write("first", FIRST)
            t.fps_capture(FIRST, "first")
            cleanup.assert_called_once()
            self.assertTrue(json.loads(live.read_text())["done"])

    def test_delayed_helper_timeout_and_stale_completion(self):
        import tempfile
        t = lanes.tweaks
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
            live = Path(tmp) / "live"
            stop = Path(tmp) / "stop"
            stack.enter_context(patch.object(t, "FPS_LIVE", live))
            stack.enter_context(patch.object(t, "FPS_STOP", stop))
            stack.enter_context(patch.object(t, "presentmon", return_value="fake"))
            proc = stack.enter_context(patch.object(t.subprocess, "Popen"))
            admin = stack.enter_context(patch.object(t, "admin"))
            token = t._launch_fps(FIRST)
            self.assertEqual(t._fps_read()["session"], token)
            self.assertIsNone(t.fps_stop(wait=0))
            self.assertEqual(stop.read_text(), token)
            self.assertTrue(t.fps_start(SECOND))
            admin.assert_not_called()
            with self.assertRaises(RuntimeError):
                t._launch_fps(SECOND)
            t.fps_capture(FIRST, token)
            proc.assert_called_once()  # cancelled before PresentMon launch
            other = t._launch_fps(SECOND)
            t.fps_capture(FIRST, token)
            self.assertEqual(t._fps_read()["session"], other)
            self.assertFalse(t._fps_read()["done"])
            live.write_text("{")
            self.assertTrue(t.fps_start(FIRST))
            admin.assert_not_called()

    def test_work_trigger_is_not_a_game(self):
        calls, records = self.exercise([(A, 11), (B, 22), ({}, 0)], mode="Writing", measure=False)
        self.assertFalse(any(c[0] in ("start", "mouse_on") for c in calls))
        self.assertEqual([r.get("game") for r in records], [None])

    def test_old_trigger_record_does_not_pause_downloads(self):
        app = runpy.run_path(str(src / "lanes_app.pyw"))
        state = {"profile": "Writing", "session": {"game": FIRST}}
        with patch.object(app["API"], "running", return_value=True), patch.object(lanes, "load", return_value=state):
            self.assertFalse(app["in_game"]())
            for name in ("Gaming", "Baseline"):
                state["profile"] = name
                self.assertTrue(app["in_game"]())


unittest.main(argv=sys.argv[:1])
