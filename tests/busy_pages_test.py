"""Replay delayed page events from the driver's action order. Never import or run the window check."""
import ast, sys, unittest
from unittest.mock import Mock, patch
import child_ready
from pathlib import Path

src = Path(sys.argv[1])
app = ast.parse((src / "lanes_app.pyw").read_text(encoding="utf8"))
drive = next(n for n in ast.walk(app) if isinstance(n, ast.FunctionDef) and n.name == "drive")
steps = next(n for n in drive.body if isinstance(n, ast.Try)).body


def actions(start, end):
    active = False
    for stmt in steps:
        code = ast.unparse(stmt)
        if end in code:
            break
        if start in code:
            active = True
        if active:
            yield stmt


def replay(tiles, reply):
    # A disabled tile ignores the click. The button stays disabled until the bridge answers.
    now, selected, active, saved = 0, False, False, False
    clicks = []
    for stmt in actions("live = lambda", "ACTIONS.put"):
        code = ast.unparse(stmt)
        wait = "until(" in code
        if wait and ":enabled" in code and "data-name" in code:
            now = max(now, tiles)
        for n in ast.walk(stmt):
            if not isinstance(n, ast.Constant) or not isinstance(n.value, str):
                continue
            js = n.value
            if "data-name" in js and ".click()" in js:
                selected = now >= tiles
            if "#activate" in js and ".click()" in js and (not clicks or now >= reply):
                active = selected and not active
                clicks.append(active)
                saved |= selected and not active
        if wait and "Code mode on" in code:
            now = max(now, 2)  # daemon state is available
        if wait and "#activate" in code and ":enabled" in code and clicks:
            now = max(now, reply)
    return clicks, saved


class Readiness(unittest.TestCase):
    def test_code_on(self):
        self.assertEqual(replay(1, 2)[0][:1], [True])

    def test_code_off(self):
        self.assertEqual(replay(0, 4), ([True, False], True))

    def test_convert(self):
        now = 0
        for stmt in actions("showTab('convert')", "device control buttons"):
            code = ast.unparse(stmt)
            if "time.sleep" in code:
                now += stmt.value.args[0].value
            if "CV.s" in code and "until(" in code:
                now = max(now, .9)
        self.assertGreaterEqual(now, .9)

    def test_wait_ready(self):
        child, marker, clock = Mock(pid=7), Mock(), [0]
        child.poll.return_value = None
        with patch.object(child_ready.time, "monotonic", lambda: clock[0]), \
             patch.object(child_ready.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s)):
            marker.exists.side_effect = lambda: clock[0] >= 4
            child_ready.wait_ready(child, marker)
            self.assertGreaterEqual(clock[0], 4)
            marker.exists.side_effect = lambda: False
            with self.assertRaises(TimeoutError):
                child_ready.wait_ready(child, marker, .5)


if __name__ == "__main__":
    unittest.main(argv=[__file__])
