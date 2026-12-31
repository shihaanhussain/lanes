"""Exercise the engine loop with no imports of Windows adapters or live state."""
import ast
import json
import os
import threading
import time
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock


def exercise(folder, crash):
    # Run only the indicated functions. Every adapter is a fake.
    source = Path(__file__).resolve().parents[1] / "lanes.py"
    tree = ast.parse(source.read_text(encoding="utf8"))
    names = {"loop", "save", "load", "_replace_json", "recover", "game_mode"}
    tree.body = [f for f in tree.body if isinstance(f, ast.FunctionDef) and f.name in names]
    state = folder / "state.json"
    stop = Mock()
    stop.is_set.side_effect = [False, False, True] if crash else [False, True]
    env = dict(nullcontext=nullcontext, os=os, threading=threading, time=time, json=json, STATE=state,
               _MODE_IDS={}, _LAST_UNDO=[None], _DAEMON_BORN=[None], STOP=stop,
               ACTIVE="Work", GAME_MODES=(), ONE_MATCH=False, GB=1, TICK=0, CLOUD_SYNC=(),
               profiles=lambda: {"Work": {"trigger": []}}, by_name=dict, _key=lambda p: None,
               game_mouse=lambda game: None, named_pids=lambda *args: set(), pause=lambda *a, **kw: {},
               gpu_now=lambda: None, front_pid=lambda: None, queue_read=list, resume=lambda *a: [],
               log=lambda msg: msg.startswith("not put back:") or (_ for _ in ()).throw(AssertionError(msg)))
    for name in ("psutil", "store", "tweaks", "mode_changed", "mouse", "mouse_off",
                 "raise_priorities", "track_heat", "restore_priority", "FOCUS", "recover_panel",
                 "keep_watched", "VIB_NOW"):
        env[name] = Mock()
    env["VIB_NOW"] = None
    env["psutil"].virtual_memory.return_value.available = 2
    env["psutil"].virtual_memory.return_value.used = 1
    env["psutil"].cpu_percent.return_value = 0
    env["FOCUS"].is_set.return_value = False
    stop.wait.side_effect = lambda _: env.update(ACTIVE=None)
    def apply(profile, rec, keep):
        rec.update(power={"old": "desk"}, dnd={"old": 1})
        keep()
    def undo(rec, pending):
        pending["dnd"] = rec["dnd"]
        return ["Do Not Disturb"]
    env["tweaks"].apply.side_effect = apply
    env["tweaks"].undo.side_effect = undo
    class Crash(BaseException):
        pass
    if crash:
        env["mode_changed"].side_effect = [None, Crash()]
    exec(compile(tree, str(source), "exec"), env)
    try:
        env["loop"]([], set(), {}, {})
        assert not crash
    except Crash:
        assert crash
    for file in (state, state.with_suffix(".undo")):
        record = json.loads(file.read_text())
        assert record["profile"] == "Work" and not record["session"]
        assert record["tweaks"] == {"dnd": {"old": 1}}
        env["recover"](record)
        assert env["tweaks"].undo.call_args.args[0] == {"dnd": {"old": 1}}
    assert json.loads(state.read_text())["last"]["tweaks"]["power"]["old"] == "desk"


if __name__ == "__main__":
    for crash in (False, True):
        with TemporaryDirectory(dir=Path(__file__).resolve().parent) as folder:
            exercise(Path(folder), crash)
    print("PASS normal stop and crash during mode exit, dashboard and backup undo")
