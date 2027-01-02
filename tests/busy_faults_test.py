"""Delayed Windows and WebView replies. No desktop, settings or real process lookups."""
import ast, io, os, subprocess, sys, threading, time, unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

src = Path(sys.argv[1])
sys.path.insert(0, str(src))
import boxes, cli, controls, convert, finder, lanes, papers, proxies, recorder, shots

# Load only the methods under test. Never start the app or its window check.
app = ast.parse((src / "lanes_app.pyw").read_text(encoding="utf8"))
api = next(n for n in app.body if isinstance(n, ast.ClassDef) and n.name == "Api")


def methods(*names, **env):
    nodes = [n for n in api.body if isinstance(n, ast.FunctionDef) and n.name in names]
    exec(compile(ast.Module(nodes, []), "Api", "exec"), env)
    return type("Api", (), {n.name: env[n.name] for n in nodes})()


class Child:
    """Windows accepts a kill before the process has actually exited."""
    def __init__(self):
        self.stdin, self.stdout = io.StringIO(), io.StringIO()
        self.killed = self.exited = False
        self.reader = Mock()
        self.returncode = None

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        if timeout is None:
            raise AssertionError("unbounded wait")
        if not self.killed:
            raise subprocess.TimeoutExpired("helper", timeout)
        self.exited, self.returncode = True, 1
        return 1

    def kill(self):
        self.killed = True

    terminate = kill


class Slow(unittest.TestCase):
    def test_boxes_stop(self):
        p = Child()
        with patch.object(boxes, "_PROC", [p]):
            boxes.stop()
        self.assertTrue(p.exited)

    def test_boxes_trial(self):
        p = Child()
        p.stdout.write('{"ready": true}\n')
        p.stdout.seek(0)
        p.communicate = Mock(side_effect=subprocess.TimeoutExpired("slow exit", 20))
        with patch.object(boxes, "_spawn", return_value=p):
            self.assertTrue(boxes.trial())
        self.assertTrue(p.exited)

    def test_boxes_lock(self):
        p = Child()
        observed = []
        def write(line):
            observed.append(boxes._LOCK._is_owned())
        p.stdin.write = write
        with patch.object(boxes, "_PROC", [p]), patch.object(boxes, "_read", return_value={"on": True, "list": [1]}):
            boxes.push()
        self.assertEqual(observed, [False])

    def test_failed_first_write(self):
        p = Child()
        p.stdin.write = Mock(side_effect=BrokenPipeError)
        with patch.object(subprocess, "Popen", return_value=p), self.assertRaises(OSError):
            boxes._spawn({})
        self.assertTrue(p.exited)

    def test_reuse(self):
        p = Mock(pid=7)
        p.create_time.return_value = 100
        with patch.object(lanes, "riot_pids", return_value=set()), patch.object(lanes.psutil, "Process", return_value=p):
            lanes.resume([7], 40)
            p.resume.assert_not_called()
            lanes.resume([7], 99.8)
            p.resume.assert_not_called()
            lanes.resume([7], 101)
            p.resume.assert_called_once()

    def test_daemon_identity(self):
        p = Mock()
        p.name.return_value = "python.exe"
        p.create_time.return_value = 100
        with patch.object(lanes.psutil, "Process", return_value=p):
            self.assertFalse(lanes._lanes_alive(7, {"t": 99.8}))
            with patch.object(lanes, "load", return_value={"pid": 7, "of": os.getpid(), "born": 99.8}):
                self.assertFalse(lanes._watched())

    def test_queue_read(self):
        root = Path(os.environ["LANES_HOME"]) / "queue"
        root.mkdir(parents=True, exist_ok=True)
        f = root / "123456.json"
        f.write_text("{}")
        os.utime(f, (1, 1))
        with patch.object(lanes, "QUEUE", root), patch.object(Path, "read_text", side_effect=PermissionError), patch.object(lanes, "log"):
            self.assertEqual(lanes.queue_read(), [])
        self.assertTrue(f.exists())

    def test_job_reuse(self):
        p = Mock(pid=7)
        p.create_time.return_value = 120
        p.children.return_value = []
        a = methods("end_job", lanes=lanes)
        a._job, a._manual = lambda jid: {"id": jid, "pid": 7, "born": 100}, set()
        with patch.object(lanes.psutil, "Process", return_value=p), patch.object(lanes, "resume") as resume, patch.object(lanes, "apply") as apply:
            a.end_job("j")
        self.assertFalse(resume.call_args and resume.call_args.args[0])
        self.assertFalse(apply.call_args and apply.call_args.args[0])

    def test_lookup_denied(self):
        stop = Mock()
        stop.is_set.side_effect = [False, True]
        job = dict(pid=7, id="j", kind="test", peak_gb=1, rss_gb=1, born=100)
        with patch.multiple(lanes, STOP=stop, keep_watched=Mock(), load=Mock(return_value={}),
                            save=Mock(), front_pid=Mock(), queue_read=Mock(return_value=[]), log=Mock()), \
             patch.object(lanes.psutil, "Process", side_effect=lanes.psutil.AccessDenied(7)), \
             patch.object(lanes.psutil, "virtual_memory", return_value=NS(available=10*lanes.GB)):
            lanes.loop([job], set(), {}, {})
            self.assertEqual(lanes.save.call_args.args[1]["running"], [job])

    def test_stop_during_start(self):
        stop = threading.Event()
        stop.set()
        with patch.multiple(lanes, STOP=stop, load=Mock(return_value={}), keep_watched=Mock(side_effect=stop.set),
                            front_pid=Mock(), queue_read=Mock(return_value=[]), save=Mock(), log=Mock()):
            lanes.loop([], set(), {}, {})
            lanes.keep_watched.assert_not_called()

    def test_two_starts(self):
        created = []
        entered, release = threading.Event(), threading.Event()
        class Starting:
            alive = False
            def __init__(self, **kw):
                created.append(self)
            def start(self):
                entered.set()
                release.wait(3)
                self.alive = True
            def is_alive(self):
                return self.alive
            def join(self, timeout):
                pass
        a = methods("running", "start_stop", "activate", threading=NS(Thread=Starting),
                    lanes=NS(STOP=threading.Event(), ACTIVE=None), tray_refresh=lambda: None)
        a._thread, a._daemon, a._plug = None, None, NS()
        a._activation_lock = threading.RLock()
        t = threading.Thread(target=a.start_stop)
        t.start()
        self.assertTrue(entered.wait(2))
        second = threading.Thread(target=a.activate, args=("Code",))
        second.start()
        second.join(.1)
        release.set()
        t.join(3)
        second.join(3)
        self.assertEqual(len(created), 1)

    def test_meter(self):
        w = Mock()
        w.events.loaded.wait.return_value = False
        w.evaluate_js.side_effect = RuntimeError
        with patch.object(controls, "_meter", w), patch.object(controls, "meter_values", return_value=[]):
            controls.meter_loop(w)
            w.evaluate_js.assert_not_called()
            self.assertIsNone(controls._meter)

    def test_pin_stop(self):
        p = Child()
        with patch.object(shots, "_PINS", []), patch.object(shots, "path_of", return_value=Path("x.png")), \
             patch.object(shots, "_spawn", side_effect=lambda first: shots.stop() or p):
            shots.pin("x.png")
            self.assertTrue(p.exited)
            self.assertFalse(shots._PINS)

    def test_record_stop(self):
        p = Child()
        p.wait = Mock(return_value=0)
        with patch.object(recorder, "_S", dict(state="picking", proc=None)), \
             patch.object(shots, "_spawn", side_effect=lambda first: (recorder.stop(), p)[1]), \
             patch.object(shots, "fresh", return_value=Path("x.mp4")), patch.object(lanes.store, "get", return_value=None):
            recorder._run("screen", "tool", {"kind": "mp4"})
        self.assertIn("stop", p.stdin.getvalue())

    def test_record_stop_closes_picker(self):
        p = Child()
        with patch.object(recorder, "_S", dict(state="picking", proc=None)), patch.object(shots, "_PICKING", [p]):
            self.assertTrue(recorder.stop())
        self.assertTrue(p.exited)

    def test_convert_stop(self):
        p = Child()
        p.communicate = Mock(return_value=(None, b""))
        with patch.object(convert, "_S", dict(stop=False, procs=set())), \
             patch.object(subprocess, "Popen", side_effect=lambda *a, **kw: convert.stop() or p):
            with self.assertRaises(convert.Stopped):
                convert._about("tool", "file")
        self.assertTrue(p.exited)

    def test_index_stop(self):
        p = Child()
        with patch.object(finder, "_S", dict(closing=False, proc=None)), \
             patch.object(subprocess, "Popen", side_effect=lambda *a, **kw: finder.stop() or p):
            finder._follow()
        self.assertTrue(p.exited)

    def test_office_timeout(self):
        p = Child()
        def communicate(timeout=None):
            if timeout is None:
                raise AssertionError("inherited pipe never closed")
            raise subprocess.TimeoutExpired("tool", timeout)
        p.communicate = communicate
        with patch.object(subprocess, "Popen", return_value=p):
            self.assertEqual(papers._go([], {"procs": set()}), (-1, "slow"))
        self.assertTrue(p.exited)

    def test_relay_late_start(self):
        relay = proxies.Relay()
        relay.thread = Mock()
        relay.thread.is_alive.return_value = True
        relay.stop()
        self.assertFalse(relay.port)

    def test_fetch_after_exit(self):
        import fetch
        p = Child()
        p.pid, p.returncode = 7, 0
        other = Mock()
        other.children.return_value = []
        with patch.object(lanes.psutil, "Process", return_value=other):
            fetch._end(p)
        other.suspend.assert_not_called()

    def test_fetch_eof(self):
        import fetch
        p = Child()
        with patch.object(fetch, "_start", return_value=p), patch.object(fetch, "_end", side_effect=lambda p: p.kill()), \
             patch.object(fetch.threading, "Timer", return_value=Mock()):
            fetch._ask({}, 2)
        self.assertTrue(p.exited)

    def test_record_eof(self):
        take = recorder.Take.__new__(recorder.Take)
        take.proc, take.work, take.tool, take.sounds = Child(), Path("."), "tool", []
        with patch.object(recorder, "info", return_value={}), patch.object(take, "clean"):
            take.finish()
        self.assertTrue(take.proc.exited)

    def test_film_eof(self):
        p = Child()
        p.stderr = io.BytesIO()
        with patch.object(convert, "_about", return_value={"v": True}), patch.object(convert, "ways", return_value=[[]]), \
             patch.object(subprocess, "Popen", return_value=p), patch.dict(convert._S, stop=False, procs=set()):
            with self.assertRaises(ValueError):
                convert._film("tool", "in", "out", {"kind": "video", "to": "MP4"}, "high")
        self.assertTrue(p.exited)

    def test_pending_pid(self):
        job = dict(id="job", pid=7, kind="test", peak_gb=1, rss_gb=1)
        p = Child()
        p.pid = 7
        stop = Mock()
        stop.is_set.side_effect = [False, True]
        with patch.multiple(lanes, STOP=stop, keep_watched=Mock(), load=Mock(return_value={}), save=Mock(),
                            front_pid=Mock(), queue_read=Mock(return_value=[]), log=Mock()), \
             patch.object(lanes, "_JOB_PROCS", {"job": p}, create=True), \
             patch.object(lanes.psutil, "Process", side_effect=lanes.psutil.NoSuchProcess(7)), \
             patch.object(lanes.psutil, "virtual_memory", return_value=NS(available=10*lanes.GB)):
            lanes.loop([job], set(), {}, {})
            self.assertEqual(lanes.save.call_args.args[1]["running"], [job])

    def test_late_box(self):
        p = Child()
        with patch.object(boxes, "_read", return_value={"on": True, "list": [1]}), \
             patch.object(boxes, "_PROC", [None]), patch.object(boxes, "_TRIES", []), \
             patch.object(boxes, "_spawn", side_effect=lambda first: boxes.stop() or p):
            boxes.push()
            self.assertIsNone(boxes._PROC[0])
            self.assertTrue(p.exited)

    def test_unconfirmed_daemon(self):
        with patch.object(lanes.psutil, "Process", side_effect=lanes.psutil.AccessDenied(7)):
            self.assertTrue(lanes._lanes_alive(7, {"t": 50}))
            with patch.object(lanes, "load", return_value={"pid": 7, "of": os.getpid(), "born": 99}):
                self.assertTrue(lanes._watched())

    def test_office_reuse(self):
        p = Mock(pid=7)
        p.name.return_value = "writer.exe"
        p.create_time.return_value = 103
        p.wait.side_effect = lanes.psutil.TimeoutExpired(0)
        note = Path("office-note")
        with patch.object(lanes.psutil, "Process", return_value=p):
            note.write_text("7")
            papers._close(note, "writer", 99, True)
            note.write_text("7:116444737000000000")  # original started at 100
            papers._close(note, "writer", 99, True)
            p.kill.assert_not_called()
            p.create_time.return_value = 100
            papers._close(note, "writer", 99, True)
            p.kill.assert_called_once()

    def test_watcher_slow_start(self):
        # The detached launcher returns before the watcher imports Lanes and writes its PID.
        clock = [0]
        with patch.multiple(lanes, _WATCH_T=[None], WATCH_EVERY=1.5, log=Mock()), \
             patch.object(lanes, "_WATCH_PENDING", [0]), \
             patch.object(lanes.time, "monotonic", lambda: clock[0]), \
             patch.object(lanes, "_watched", side_effect=[False, True, False, False]), \
             patch.object(lanes.subprocess, "Popen") as launch:
            lanes.spawn_watcher()
            clock[0] = 1.6
            lanes.keep_watched()
            self.assertEqual(launch.call_count, 1)
            clock[0] = 3.2
            lanes.keep_watched()
            self.assertEqual(launch.call_count, 1)
            clock[0] = 4.8
            lanes.keep_watched()
            self.assertEqual(launch.call_count, 2)
            clock[0] = 25  # never announced itself: retry after the bounded startup grace
            lanes.keep_watched()
            self.assertEqual(launch.call_count, 3)

    def test_watcher_duplicate_cannot_replace_owner(self):
        k = Mock()
        k.CreateMutexW.return_value = 123
        k.WaitForSingleObject.side_effect = [258, 128, 0, 0]  # other owner, abandoned, then acquired
        with patch.object(lanes.ctypes, "WinDLL", return_value=k), \
             patch.object(lanes.psutil, "Process", return_value=Mock(create_time=lambda: 100)), \
             patch.object(lanes, "save") as save, patch.object(lanes, "load", side_effect=[
                 {"daemon_pid": 7, "daemon_born": 101}, {"daemon_pid": 8}, {"daemon_pid": 8}]):
            lanes.watch(7)
            save.assert_not_called()
            k.ReleaseMutex.assert_not_called()
            lanes.watch(7)
            save.assert_called_once()
            self.assertEqual(k.ReleaseMutex.call_count, 2)
            lanes.watch(7)  # a retired daemon must not overwrite the new daemon's note
            save.assert_called_once()
            self.assertEqual(k.CloseHandle.call_count, 4)

    def test_watcher_mutex_error(self):
        k = Mock()
        k.CreateMutexW.side_effect = [None, 123]
        k.WaitForSingleObject.return_value = -1
        with patch.object(lanes.ctypes, "WinDLL", return_value=k), \
             patch.object(lanes, "_watch_parent") as watch_parent, patch.object(lanes, "log") as log:
            lanes.watch(7)
            lanes.watch(7)
            watch_parent.assert_not_called()
            self.assertEqual(log.call_count, 2)
            k.CloseHandle.assert_called_once()
            k.ReleaseMutex.assert_not_called()

    def test_startup_and_retiring_watcher_require_ownership(self):
        import tempfile
        from contextlib import nullcontext
        with tempfile.TemporaryDirectory() as temp, patch.multiple(
                lanes, HOME=Path(temp), QUEUE=Path(temp)/"queue",
                _recovery_guard=Mock(side_effect=lambda: nullcontext(False)),
                load=Mock(return_value={"daemon_pid":7}), save=Mock(),
                recover=Mock(), _recover_after_exit=Mock()), patch.object(lanes.psutil, "Process") as proc:
            lanes._watch_parent(7)
            proc.return_value.wait.assert_called_once()
            lanes._recover_after_exit.assert_not_called()
            startup = Mock()
            with self.assertRaisesRegex(RuntimeError, "ownership"):
                lanes.daemon(startup=startup)
            startup.assert_not_called()
            lanes.recover.assert_not_called()
            self.assertEqual(lanes._recovery_guard.call_count, 2)

    def test_replacement_recovers_before_services(self):
        import tempfile
        from contextlib import nullcontext
        events = []
        with tempfile.TemporaryDirectory() as temp, patch.multiple(
                lanes, HOME=Path(temp), QUEUE=Path(temp)/"queue", _MODE_IDS=set(), _DAEMON_BORN=[None],
                _recovery_guard=Mock(return_value=nullcontext(True)),
                _lanes_alive=Mock(return_value=False), recover=Mock(),
                load=Mock(side_effect=[{"daemon_pid":7,"daemon_born":10},{"daemon_pid":None}]),
                save=Mock(side_effect=lambda *_: events.append("claimed")),
                spawn_watcher=Mock(), _startup_curve=Mock(), _TOUCHED={}, profiles=Mock(return_value={}),
                mode_changed=Mock(), _recover_after_exit=Mock(side_effect=lambda *a: events.append(a) or
                    {"paused":[17],"boosted":{"18":32},"calmed":{"19":64}})), \
                patch.object(lanes.store,"one",return_value=nullcontext()), patch.object(lanes.store,"get",return_value=None), \
                patch.object(lanes.threading, "Thread", side_effect=StopIteration):
            with self.assertRaises(StopIteration):
                lanes.daemon(startup=lambda:events.append("services"))
            lanes.recover.assert_not_called()
            self.assertEqual(events, [(7,10), "services", "claimed"])
            self.assertEqual(set(lanes._TOUCHED), {17,18,19})
            lanes.load.side_effect = [{"daemon_pid":os.getpid(),"daemon_born":1},{"daemon_pid":None}]
            with self.assertRaises(StopIteration):
                lanes.daemon()
            lanes._recover_after_exit.assert_called_with(os.getpid(),1)

    def test_watcher_reuse(self):
        p = Mock()
        p.create_time.return_value = 101
        p.wait.side_effect = AssertionError("waiting on a replacement")
        before = dict(daemon_pid=7, daemon_born=100)
        with patch.object(lanes.psutil, "Process", return_value=p), patch.object(lanes, "save"), \
             patch.object(lanes, "load", side_effect=[before, dict(daemon_pid=8)]):
            lanes.watch(7)
        p.wait.assert_not_called()

    def test_tidy_unanswered(self):
        s = cli.Serve(None, None, None)
        s._ask = lambda *a: ""
        tidy = NS(state=lambda: {"log": [dict(left=1, folder="example", id="a")]},
                  undo=lambda key: "", _JOB={"running": True})
        clock = [0]
        def delay(seconds):
            clock[0] += seconds
            if clock[0] > 300:
                raise AssertionError("waiting forever")
        with patch.dict(sys.modules, tidy=tidy), patch.object(time, "monotonic", lambda: clock[0]), \
             patch.object(time, "sleep", delay):
            result = s._tidy(["--undo"])
        self.assertFalse(result["ok"])
        self.assertIn("still", result["text"])
        self.assertTrue(tidy._JOB["running"])

    def test_pipe_stop(self):
        s = cli.Serve(None, None, None)
        t = s.thread = Mock()
        t.is_alive.return_value = True
        clock = [0]
        def join(secs):
            clock[0] += secs
            if clock[0] > 10:
                raise AssertionError("unbounded stop")
        t.join.side_effect = join
        with patch.object(cli, "pipe_name", return_value="fake"), patch("builtins.open", side_effect=OSError), \
             patch.object(time, "monotonic", lambda: clock[0]):
            s.stop()
        self.assertIs(s.thread, t)


if __name__ == "__main__":
    unittest.main(argv=[__file__], verbosity=2)
