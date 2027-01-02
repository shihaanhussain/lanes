"""Synthetic counters, clocks and disposable Windows processes. No app or device access."""
from math import isclose
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
from unittest.mock import Mock, patch

import psutil
import idle_metrics


def process(pid, created, *totals):
    proc = Mock(pid=pid)
    proc.create_time.return_value = created
    proc.cpu_times.side_effect = [
        SimpleNamespace(user=t * .75, system=t * .25) if isinstance(t, (int, float)) else t
        for t in totals
    ]
    proc.memory_info.return_value = SimpleNamespace(private=2_000_000, rss=3_000_000)
    return proc


# A long-lived child exits after doing work. Its replacement reuses the PID.
# Its lifetime CPU and the original child's observed increase both count.
root = process(1, 10, 30, 30.25, 30.5, 30.75)
old = process(2, 20, 100, 100.5)
new = process(2, 118, .25, .5)
old.name.return_value = "msedgeWebView2.exe"
new.name.side_effect = psutil.NoSuchProcess(2)
root.children.side_effect = [[old], [old], [new], [new]]
clock = Mock()
clock.time.return_value = 100
clock.monotonic.return_value = 0
clock.thread_time.side_effect = [7, 7.09]


def sleep(delay):
    assert 0 < delay <= 15
    clock.monotonic.return_value += delay


clock.sleep.side_effect = sleep
with patch.object(idle_metrics, "time", clock), patch.object(psutil, "Process", return_value=root), \
        patch("builtins.print") as output:
    result = idle_metrics.measure("Home", 45)
    assert isclose(result, 100 * (.75 + .5 + .5) / 45)
    assert clock.monotonic() == 45 and clock.sleep.call_count == 3
    assert all(call.kwargs == {"recursive": True} for call in root.children.call_args_list)
    output.assert_called_once_with("Home", dict(core_pct=3.889, private_MB=4, rss_MB=6,
                                                sampler_core_pct=.2, root_core_pct=1.667,
                                                descendants_core_pct=2.222,
                                                child_breakdown_pct={"webview":1.111, "unknown":1.111}), flush=True)
    old.memory_info.assert_not_called()
    root.memory_info.assert_called_once()
    new.memory_info.assert_called_once()

# Root work includes the sampler and a process with no children reports zero
# descendant CPU. The returned total retains precision for acceptance checks.
root = process(1, 10, 3, 3.125)
root.children.return_value = []
clock.monotonic.return_value = 0
clock.thread_time.side_effect = [0, .05]
with patch.object(idle_metrics, "time", clock), patch.object(psutil, "Process", return_value=root), \
        patch("builtins.print") as output:
    assert isclose(idle_metrics.measure("Home", 15), 100 * .125 / 15)
    report = output.call_args.args[1]
    assert report["root_core_pct"] == report["core_pct"] == .833
    assert report["descendants_core_pct"] == 0

# A missed sample and a regressing counter cannot count the same work twice.
# An older child missed at baseline cannot contribute its whole lifetime.
root = process(1, 10, 1, 1, 1, 1, 1)
child = process(2, 20, psutil.AccessDenied(2), 80, psutil.NoSuchProcess(2), 79, 81)
root.children.return_value = [child]
last = {}
assert [idle_metrics._sample(root, last, 100)[0] for _ in range(5)] == [0, 0, 0, 0, 1]

# A child exiting between the CPU and memory reads still contributed CPU.
root = process(1, 10, 40)
child = process(2, 101, .25)
child.memory_info.side_effect = psutil.NoSuchProcess(2)
root.children.return_value = [child]
assert idle_metrics._sample(root, {}, 100, final=True) == (.25, 2_000_000, 3_000_000, 0)

missing = set()
root = process(1, 10, 40, 41)
child = process(2, 101, .25)
child.memory_info.side_effect = psutil.AccessDenied(2)
root.children.return_value = [child]
assert idle_metrics._sample(root, {}, 100, True, missing)[0] == .25
assert missing == {2}
root.memory_info.side_effect = psutil.AccessDenied(1)
try:
    idle_metrics._sample(root, {}, 100, True, missing)
except psutil.AccessDenied:
    pass
else:
    raise AssertionError("Root memory error was suppressed")

# Incomplete CPU accounting must never pass a performance threshold.
for counters in ((psutil.AccessDenied(2), 1), (1, psutil.AccessDenied(2))):
    root = process(1, 10, 1, 2)
    root.children.return_value = [process(2, 20, *counters)]
    with patch.object(psutil, "Process", return_value=root):
        try:
            idle_metrics.measure("Home", 0)
        except RuntimeError as exc:
            assert "CPU incomplete" in str(exc)
        else:
            raise AssertionError("Incomplete CPU accepted")

# Compare bytes before rounding. Distinguish an unreadable child from an exited one.
for private, failure, accepted in (
        (159_999_999, None, True), (160_000_000, None, False),
        (100_000_000, psutil.AccessDenied(2), False),
        (100_000_000, psutil.NoSuchProcess(2), True)):
    root = process(1, 10, 0, 1, 2, 3)
    child = process(2, 20, 0, 1, 2, 3)
    root.children.return_value = [child]
    root.memory_info.return_value = SimpleNamespace(private=private, rss=190_000_000)
    child.memory_info.return_value = SimpleNamespace(private=0, rss=0)
    child.memory_info.side_effect = failure
    clock.monotonic.return_value = 0
    clock.thread_time.side_effect = [0, .1]
    with patch.object(idle_metrics, "time", clock), patch.object(psutil, "Process", return_value=root), patch("builtins.print"):
        try:
            idle_metrics.measure("Released", 35)
        except AssertionError as exc:
            assert not accepted and "Released private memory" in str(exc)
        else:
            assert accepted

# Sampling must not move the next deadline or misreport missing child memory as zero.
now = [100.]
clock = Mock()
clock.monotonic.side_effect = lambda: now[0]
def advance(seconds):
    now[0] += seconds
clock.sleep.side_effect = advance
def sample(root, history, epoch, include_memory, missing, *, tree=None):
    if now[0] == 701.:
        missing.add(33)
    advance(.25)
    return 0, 145_000_000, 159_999_999, 0
with patch.object(idle_metrics, "time", clock), patch.object(psutil, "Process", Mock()), \
        patch.object(idle_metrics, "_sample", sample), patch("builtins.print") as output:
    assert idle_metrics.release_samples(SimpleNamespace(seconds=600, since=100., phase="closed"), 100.)
    rows = [call.args[1] for call in output.call_args_list]
    assert [r["elapsed"] for r in rows] == [600, 601, 603, 606]
    assert [r["private_MB"] for r in rows] == [145, None, 145, 145]
    assert [r["rss_MB"] for r in rows] == [160, None, 160, 160]
    assert not idle_metrics.release_samples(SimpleNamespace(seconds=600, since=100., phase="asleep"), 100.)
    try:
        idle_metrics.release_samples(SimpleNamespace(seconds=600, since=None, phase="shown"), 100.)
    except RuntimeError as exc:
        assert "interrupted" in str(exc)
    else:
        raise AssertionError("Interrupted tray interval accepted")
    page = SimpleNamespace(seconds=600, since=100., phase="closed")
    for interrupt in (False, True):
        now[0] = 100.
        def late_sample(*args, **kwargs):
            advance(.8 if not interrupt else .1)
            if interrupt:
                page.since = None
                page.phase = "shown"
            return 0, 120_000_000, 140_000_000, 0
        with patch.object(idle_metrics, "_sample", late_sample):
            try:
                assert not idle_metrics.release_samples(page, 100., offsets=(0,))
            except RuntimeError as exc:
                assert interrupt and "interrupted" in str(exc)
            else:
                assert not interrupt

    # A successful read before or after 600 seconds cannot rescue a missed target.
    page = SimpleNamespace(seconds=595, since=100., phase="closed")
    for failed in ("missing", "private", "resident", "open", None):
        now[0] = 100.
        def timed_read(root, history, epoch, include_memory, missing, *, tree=None):
            deadline = now[0] == 700.
            if deadline and failed == "missing":
                missing.add(44)
            page.phase = "asleep" if deadline and failed == "open" else "closed"
            private = 160_000_000 if deadline and failed == "private" else 130_000_000
            rss = 160_000_000 if deadline and failed == "resident" else 153_000_000
            return 0, private, rss, 0
        with patch.object(idle_metrics, "_sample", timed_read):
            assert idle_metrics.release_samples(page, 100., offsets=(-5,-4,0,1,3,6)) == (failed is None)

# An intermediate process can be born and exit entirely between two polls.
# The surviving helper remains in the job even after both ancestors exit.
now[0] = 100.
clock.time.side_effect = lambda: now[0]
root = process(1, 10, 0, 0, 0)
root.memory_info.return_value = SimpleNamespace(private=90_000_000, rss=130_000_000)
browser = process(2, 20, 0)
helper = process(4, 695.8, 0, 0)
helper.memory_info.return_value = SimpleNamespace(private=20_000_000, rss=40_000_000)
replacement = process(2, 695.7, 0)


def resolve(pid=1):
    return {1: root, 2: browser, 4: helper}[pid]


tree = idle_metrics.ProcessTree.__new__(idle_metrics.ProcessTree)
tree.job = 10
tree.kernel = Mock()
tree.kernel.OpenProcess.side_effect = lambda access, inherit, pid: pid + 100
tree.kernel.IsProcessInJob.side_effect = lambda handle, job, member: setattr(member._obj, "value", True) or True
with (patch.object(idle_metrics, "time", clock), patch.object(psutil, "Process", side_effect=resolve),
      patch.object(tree, "pids", side_effect=[{1, 2}, {1, 2}, {1, 4}, {1, 4}, {1, 4}, {1, 4}]),
      patch("builtins.print") as output):
    assert not idle_metrics.release_samples(SimpleNamespace(since=100., phase="closed"), 100.,
                                            offsets=(-5, -4, 0), tree=tree)
    assert [call.args[1]["rss_MB"] for call in output.call_args_list] == [133, 170, 170]

# Even if a 40 MB helper exits during the deadline sample, the remaining
# 130 MB cannot establish that the first snapshot was under budget.
for failure in ("open", "lookup", "cpu", "memory"):
    now[0] = 100.
    root = process(1, 10, 0)
    root.memory_info.return_value = SimpleNamespace(private=90_000_000, rss=130_000_000)
    helper = process(4, 695.8, 0)
    helper.memory_info.return_value = SimpleNamespace(private=20_000_000, rss=40_000_000)
    if failure == "cpu":
        helper.cpu_times.side_effect = psutil.NoSuchProcess(4)
    if failure == "memory":
        helper.memory_info.side_effect = psutil.NoSuchProcess(4)
    snapshots = [{1, 4}, {1}, {1}]
    with (patch.object(idle_metrics, "time", clock),
          patch.object(tree.kernel, "OpenProcess", return_value=0 if failure == "open" else 104),
          patch.object(psutil, "Process", side_effect=[root, psutil.NoSuchProcess(4) if failure == "lookup" else helper]),
          patch.object(tree, "pids", side_effect=snapshots), patch("builtins.print") as output):
        assert not idle_metrics.release_samples(SimpleNamespace(since=100., phase="closed"), 100.,
                                                offsets=(0,), tree=tree), failure
        assert output.call_args.args[1]["rss_MB"] is None

# The browser PID is still in the first snapshot, but its handle now belongs
# to a replacement outside the job. Its surviving child never enters the job.
root = process(1, 10, 0, 0)
root.memory_info.return_value = SimpleNamespace(private=90_000_000, rss=130_000_000)
tree.kernel.IsProcessInJob.side_effect = lambda handle, job, member: True  # BOOL stays false
with (patch.object(tree, "pids", side_effect=[{1, 2}, {1}]),
      patch.object(psutil, "Process", return_value=replacement) as lookup):
    missing = set()
    assert idle_metrics._sample(root, {}, 100, True, missing, tree=tree)[1:3] == (90_000_000, 130_000_000)
    assert missing == {2}  # The original member was never measured.
    lookup.assert_not_called()
    replacement.memory_info.assert_not_called()
    tree.kernel.CloseHandle.assert_called_with(102)

# A member starting during the counters must prevent a false passing sample.
with patch.object(tree, "pids", side_effect=[{1}, {1, 4}]):
    missing = set()
    idle_metrics._sample(root, {}, 100, True, missing, tree=tree)
    assert missing == {4}

# Exercise the Windows job itself. Both intermediate processes have already
# exited when the sampler first opens a handle to the surviving leaf.
leaf_code = """
import os, sys, time
from pathlib import Path
directory = Path(sys.argv[1])
with (directory / 'pid.tmp').open('w') as stream:
    stream.write(str(os.getpid()))
(directory / 'pid.tmp').rename(directory / 'pid')
deadline = time.monotonic() + 10
while time.monotonic() < deadline and not (directory / 'stop').exists():
    time.sleep(.02)
"""
spawn_code = """
import subprocess, sys
subprocess.Popen([sys.executable, '-B', '-c', *sys.argv[1:]],
                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
"""
parent_code = """
import subprocess, sys
subprocess.run([sys.executable, '-B', '-c', *sys.argv[1:]], check=True, timeout=4)
"""
with TemporaryDirectory(ignore_cleanup_errors=True) as tmp, idle_metrics.ProcessTree() as native:
    ready, stop = Path(tmp) / "pid", Path(tmp) / "stop"
    root = psutil.Process()
    try:
        subprocess.run([sys.executable, "-B", "-c", parent_code, spawn_code, leaf_code, tmp], check=True, timeout=6)
        deadline = time.monotonic() + 4
        while not ready.exists() and time.monotonic() < deadline:
            time.sleep(.02)
        assert ready.exists(), "Disposable leaf did not start"
        leaf = psutil.Process(int(ready.read_text()))
        with native.children(root) as children:
            assert [child.pid for child in children] == [leaf.pid]
    finally:
        stop.touch()
        if ready.exists():
            try:
                psutil.Process(int(ready.read_text())).wait(timeout=12)
            except psutil.NoSuchProcess:
                pass
