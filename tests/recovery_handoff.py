"""Exercise the real Windows profile mutex, JSON journals and crash recovery in two processes.

Run: python -B tests/recovery_handoff.py
Uses only temporary profiles, simulated process identities and stand-in device operations.
"""
import ast
from collections import Counter
from contextlib import contextmanager, nullcontext
import ctypes
import json
import multiprocessing
import os
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace


SOURCE = Path(__file__).resolve().parents[1] / "lanes.py"
PENDING = {"owners": {"32": {"born": 12}, "34": {"born": 14}, "36": {"born": 16}},
           "paused": [32], "calmed": {"34": 8}, "boosted": {"36": 16}, "tweaks": {"retry": True}}
DONE = ["screens", "proxy", "rate", "mode_eq", "mode_devices", "sound_modes", "window_layouts",
        "modelook", "rgb", "fan", "curve", "vibrance", "resolution", "fps", "power",
        "resume31", "priority33", "priority35"]


class ReachedLoop(Exception):
    pass


def worker(home, role, old_pid, first, holding, waiting, entered, proceed):
    # Load only the functions under test. No app imports or live process inspection.
    wanted = {"watch", "_watch_parent", "_ownership", "_recovery_guard", "_recover_after_exit",
              "recover", "load", "save", "_replace_json", "daemon"}
    tree = ast.parse(SOURCE.read_text(encoding="utf8"))
    tree.body = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in wanted]
    assert {n.name for n in tree.body} == wanted
    actions = []
    def mark(label):
        return lambda *args, **kwargs: actions.append(label)

    def resume(pids, since):
        for pid in pids:
            if pid != 32:
                actions.append(f"resume{pid}")
        return set(pids) & {32}

    def restore(todo, since):
        for pid in list(todo):
            if pid not in (34, 36):
                actions.append(f"priority{pid}")
                del todo[pid]

    def undo(old, outstanding):
        if old.get("power"):
            actions.append("power")
        outstanding.update(retry=old["retry"])

    def reached(*args):
        # Verify pending fields have made it through daemon startup, then stop
        # before launching threads or entering the daemon's run/exit handlers.
        assert set(env["_TOUCHED"]) == {32, 34, 36}
        assert env["_MODE_IDS"] == PENDING["owners"]
        raise ReachedLoop

    devices = {key: SimpleNamespace(switch=mark(key)) for key in
               ("mode_eq", "mode_devices", "sound_modes", "window_layouts", "modelook")}
    devices.update(monitors=SimpleNamespace(release_layers=mark("screens")),
                   proxies=SimpleNamespace(recover=mark("proxy")),
                   native_tray=SimpleNamespace(RATE=SimpleNamespace(recover=mark("rate"))),
                   mouse_prog=SimpleNamespace(apply_mode_rgb=mark("rgb")),
                   hardware_controls=SimpleNamespace(desktop_gpu_fan=mark("fan")),
                   vibrance=SimpleNamespace(set_all=mark("vibrance")),
                   gamescreen=SimpleNamespace(restore_all=mark("resolution")))

    def safe_import(name, *args, **kwargs):
        if name in ("ctypes", "hashlib"):
            return __import__(name, *args, **kwargs)
        return devices[name]

    def process(pid=None):
        return SimpleNamespace(create_time=lambda: 1 if pid else 2, wait=mark("parent-exit"))

    env = dict(__builtins__={**vars(__import__("builtins")), "__import__": safe_import},
               ctypes=ctypes, os=os, time=time, json=json, threading=threading,
               contextmanager=contextmanager, HOME=home, STATE=home/"state.json", QUEUE=home/"queue",
               _MODE_IDS={}, _DAEMON_BORN=[None], _LAST_UNDO=[None], _TOUCHED={},
               _key=lambda path: None, log=mark("unexpected log"), _lanes_alive=lambda *_: False,
               psutil=SimpleNamespace(Process=process), spawn_watcher=mark("spawn"),
               profiles=lambda: {}, store=SimpleNamespace(one=nullcontext,
                   get=lambda key: key in {"rgb_mode_profiles", "nv_fan_override"}),
               mouse=mark("curve"), mouse_off=None, _desktop_level=lambda _: 50, vib_cfg=lambda: {},
               resume=resume, restore_priority=restore, recover_panel=lambda: None,
               tweaks=SimpleNamespace(undo=undo, fps_stop=mark("fps")),
               _startup_curve=mark("startup curve"), mode_changed=reached)
    exec(compile(tree, str(SOURCE), "exec"), env)
    guard = env["_recovery_guard"]

    @contextmanager
    def ordered_guard():
        # The watcher already read the old PID and completed its simulated wait.
        # This forces the same contender order without changing mutex semantics.
        if role != first:
            assert holding.wait(20)
            waiting.set()
        with guard() as acquired:
            assert acquired
            if role == first:
                holding.set()
                assert proceed.wait(20)
            else:
                entered.set()
            yield acquired

    env["_recovery_guard"] = ordered_guard
    if role == "watcher":
        env["watch"](old_pid)
    else:
        try:
            env["daemon"](startup=mark("services"))
        except ReachedLoop:
            pass
        else:
            raise AssertionError("Daemon never reached the run boundary")
    (home/f"actions-{role}.json").write_text(json.dumps(actions))


def trial(first):
    ctx = multiprocessing.get_context("spawn")
    holding, waiting, entered, proceed = [ctx.Event() for _ in range(4)]
    with tempfile.TemporaryDirectory(prefix="lanes-handoff-") as tmp:
        home = Path(tmp)
        initial = dict(daemon_pid=os.getpid(), daemon_born=1, profile="Gaming",
                       session=dict(measuring=True, mouse=True), vibrance=True, owners=PENDING["owners"],
                       tweaks=dict(power=True, retry=True), paused=[31, 32],
                       calmed={"33": 4, "34": 8}, boosted={"35": 4, "36": 16})
        (home/"state.json").write_text(json.dumps(initial))
        jobs = {}
        try:
            for role in ("watcher", "startup"):
                child = ctx.Process(target=worker, args=(home, role, os.getpid(), first,
                                                         holding, waiting, entered, proceed))
                child.start()
                jobs[role] = child
            assert waiting.wait(25), "contender never requested the profile lock"
            assert not entered.wait(.3), "competing worker bypassed profile lock"
            proceed.set()
            assert entered.wait(20), "contender failed to enter after release"
            for job in jobs.values():
                job.join(20)
                assert job.exitcode == 0, (first, job.exitcode)
            results = {role: json.loads((home/f"actions-{role}.json").read_text()) for role in jobs}
            assert Counter(results["watcher"] + results["startup"]) == Counter(
                DONE + ["parent-exit", "services", "spawn", "startup curve"]), results
            assert set(DONE).issubset(results[first]), results
            if first == "startup":
                assert results[first].index("services") > max(results[first].index(k) for k in DONE)
            note = json.loads((home/"watcher.json").read_text())
            assert note == {"of": os.getpid(), "pid": jobs["watcher"].pid, "born": 2}
            for journal in ("state.json", "state.undo"):
                state = json.loads((home/journal).read_text())
                assert state["daemon_pid"] == jobs["startup"].pid and state["daemon_born"] == 2
                assert not state["session"] and state["profile"] is None
                assert {k: state[k] for k in PENDING} == PENDING, state
            print(f"PASS {first} first, contender blocked, {len(DONE)} effects once, pending state and undo intact")
        finally:
            proceed.set()
            for child in jobs.values():
                if child.is_alive():
                    child.terminate()
                child.join(5)
                child.close()


if __name__ == "__main__":
    if os.name != "nt" or not __debug__:
        raise SystemExit("Run on Windows with assertions enabled")
    for first in ("watcher", "startup"):
        trial(first)
