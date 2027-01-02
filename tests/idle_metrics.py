"""Process-tree accounting for the disposable Windows idle benchmark."""
from contextlib import ExitStack, contextmanager, nullcontext
import ctypes as c
from ctypes import wintypes as w
import time

import psutil


# A tree scan can take tens of milliseconds on a busy machine. Sample within
# each 45 s window, while keeping the sampler's own CPU in the reported total.
POLL_SECONDS = 15


class ProcessTree:
    """Track the disposable benchmark and its descendants in a Windows job."""

    def __init__(self):
        self.kernel = c.WinDLL("kernel32", use_last_error=True)
        for name, result, args in (
            ("CreateJobObjectW", w.HANDLE, (c.c_void_p, w.LPCWSTR)),
            ("GetCurrentProcess", w.HANDLE, ()),
            ("AssignProcessToJobObject", w.BOOL, (w.HANDLE, w.HANDLE)),
            ("QueryInformationJobObject", w.BOOL, (w.HANDLE, c.c_int, c.c_void_p, w.DWORD, c.c_void_p)),
            ("OpenProcess", w.HANDLE, (w.DWORD, w.BOOL, w.DWORD)),
            ("IsProcessInJob", w.BOOL, (w.HANDLE, w.HANDLE, c.POINTER(w.BOOL))),
            ("CloseHandle", w.BOOL, (w.HANDLE,)),
        ):
            function = getattr(self.kernel, name)
            function.restype, function.argtypes = result, args

    def __enter__(self):
        self.job = self.kernel.CreateJobObjectW(None, None)
        if not self.job:
            raise c.WinError(c.get_last_error())
        # Associate the harness before launching the app. The kernel tracks
        # children even when every intermediate parent has already exited.
        if not self.kernel.AssignProcessToJobObject(self.job, self.kernel.GetCurrentProcess()):
            error = c.WinError(c.get_last_error())
            self.__exit__()
            raise RuntimeError("Could not track the disposable benchmark process tree") from error
        return self

    def __exit__(self, *exc):
        self.kernel.CloseHandle(self.job)

    def pids(self):
        capacity = 32
        while capacity <= 65_536:
            class ProcessIds(c.Structure):
                _fields_ = [("assigned", w.DWORD), ("listed", w.DWORD), ("pids", c.c_size_t * capacity)]

            info = ProcessIds()
            if self.kernel.QueryInformationJobObject(self.job, 3, c.byref(info), c.sizeof(info), None):
                if info.listed == info.assigned:
                    return set(info.pids[:info.listed])
            elif c.get_last_error() != 234:  # ERROR_MORE_DATA
                raise c.WinError(c.get_last_error())
            capacity = max(capacity * 2, info.assigned)
        raise RuntimeError("Benchmark process list did not fit")

    @contextmanager
    def children(self, root, incomplete=None):
        members = self.pids()
        if root.pid not in members:
            raise RuntimeError("Benchmark root is missing from its job")
        with ExitStack() as handles:
            children = []
            for pid in sorted(members - {root.pid}):
                handle = self.kernel.OpenProcess(0x0400, False, pid)  # PROCESS_QUERY_INFORMATION
                if not handle:
                    error = c.WinError(c.get_last_error())
                    if pid not in self.pids():
                        continue  # Exited after the job snapshot.
                    raise error
                handles.callback(self.kernel.CloseHandle, handle)
                # The PID might already have been reused. Pin the opened process
                # through the sample and verify its job before reading counters.
                member = w.BOOL()
                if not self.kernel.IsProcessInJob(handle, self.job, c.byref(member)):
                    raise c.WinError(c.get_last_error())
                if member:
                    try:
                        children.append(psutil.Process(pid))
                    except psutil.NoSuchProcess:
                        pass
            if incomplete is not None:
                # Departures and reused PIDs are invisible to the second
                # snapshot. Keep the first membership list authoritative.
                incomplete.update(members.difference({root.pid, *(p.pid for p in children)}))
            yield children


def _sample(root, last, started, final=False, incomplete=None, cpu_missing=None, buckets=None, tree=None):
    """Accumulate observed CPU. A child can still run and exit between polls."""
    scope = tree.children(root, incomplete if final else None) if tree is not None else nullcontext(root.children(recursive=True))
    with scope as children:
        cpu, private, rss, root_cpu = _sample_processes(root, children, last, started, final, incomplete,
                                                         cpu_missing, buckets, job_snapshot=tree is not None)
        if final and tree is not None and incomplete is not None:
            # A member born during the counter reads was outside this sample.
            incomplete.update(tree.pids().difference({root.pid, *(p.pid for p in children)}))
    return cpu, private, rss, root_cpu


def _sample_processes(root, children, last, started, final, incomplete, cpu_missing, buckets, *, job_snapshot):
    cpu = root_cpu = private = rss = 0
    for process in [root, *children]:
        try:
            created = process.create_time()
            times = process.cpu_times()
        except psutil.Error as error:
            if process is root:
                raise
            if cpu_missing is not None and not isinstance(error, psutil.NoSuchProcess):
                cpu_missing.add(process.pid)
            if incomplete is not None and final and (job_snapshot or not isinstance(error, psutil.NoSuchProcess)):
                incomplete.add(process.pid)
            continue
        key = process.pid, created
        current = times.user + times.system
        # Only children born during this window start at zero. Keep high-water
        # marks even if a process vanishes or one counter read fails.
        previous = last.get(key, 0 if created >= started else current)
        delta = max(0, current - previous)
        cpu += delta
        if process is root:
            root_cpu = delta
        elif buckets is not None and delta:
            # Retain only a broad class, never paths, arguments, or identifiers.
            try:
                group = "webview" if process.name().casefold() == "msedgewebview2.exe" else "other"
            except psutil.Error:
                group = "unknown"
            buckets[group] = buckets.get(group, 0) + delta
        last[key] = max(current, previous)
        if final:
            try:
                mem = process.memory_info()
            except psutil.Error as error:
                if process is root:
                    raise
                if incomplete is not None and (job_snapshot or not isinstance(error, psutil.NoSuchProcess)):
                    incomplete.add(process.pid)
                continue
            private += mem.private
            rss += mem.rss
    return cpu, private, rss, root_cpu


def measure(name, seconds, *, tree=None):
    root = psutil.Process()
    last = {}
    started = time.time()
    cpu_missing = set()
    _sample(root, last, started, cpu_missing=cpu_missing, tree=tree)
    start = time.monotonic()
    sampler_start = time.thread_time()
    end = start + seconds
    cpu = root_cpu = 0
    incomplete = set()
    buckets = {}
    while True:
        now = time.monotonic()
        deadline = min(now + POLL_SECONDS, end)
        time.sleep(max(0, deadline - now))
        final = time.monotonic() >= end
        delta, private, rss, root_delta = _sample(root, last, started, final, incomplete, cpu_missing, buckets, tree)
        cpu += delta
        root_cpu += root_delta
        if final:
            break
    elapsed = time.monotonic() - start
    core_pct = 100 * cpu / elapsed
    # The sampler thread is part of root CPU. Only root and descendants add
    # up to the tree total, before rounding. Keep thresholds on the raw total.
    root_pct = 100 * root_cpu / elapsed
    descendants_pct = 100 * (cpu - root_cpu) / elapsed
    sampler_pct = 100 * (time.thread_time() - sampler_start) / elapsed
    if cpu_missing:
        raise RuntimeError(f'{name} CPU incomplete for {len(cpu_missing)} child processes')
    if incomplete:
        print(name, "Incomplete memory sample, child readings unavailable", len(incomplete), flush=True)
    print(name, dict(core_pct=round(core_pct, 3), root_core_pct=round(root_pct, 3),
                     descendants_core_pct=round(descendants_pct, 3),
                     child_breakdown_pct={k: round(100*v/elapsed, 3) for k,v in buckets.items()},
                     private_MB=None if incomplete else round(private / 1e6, 2),
                     rss_MB=None if incomplete else round(rss / 1e6, 2), sampler_core_pct=round(sampler_pct, 3)), flush=True)
    if name == "Home" and seconds >= 45 and core_pct >= 5:
        raise AssertionError("Home reached or exceeded 5% of one core")
    if name == "Released" and seconds >= 35 and (incomplete or private >= 160_000_000):
        raise AssertionError("Released private memory unavailable or at least 160 MB")
    return core_pct


def release_samples(page, since, *, offsets=(0, 1, 3, 6), tree=None):
    """Measure around the real deadline. Never force the WebView to close."""
    root = psutil.Process()
    met = False
    for offset in offsets:
        expected = 600 + offset  # fixed budget, independent of the disposal timer
        time.sleep(max(0, since + expected - time.monotonic()))
        at = time.monotonic() - since
        phase = page.phase
        if page.since != since:
            raise RuntimeError("Tray interval interrupted during deadline measurements")
        missing = set()
        _, private, rss, _ = _sample(root, {}, time.time(), True, missing, tree=tree)
        completed = time.monotonic() - since
        if page.since != since:
            raise RuntimeError("Tray interval interrupted while reading memory")
        if (offset == 0 and 600 <= at <= completed <= 600.5 and phase == page.phase == "closed"
                and not missing and private < 160_000_000 and rss < 160_000_000):
            met = True
        print("Tray deadline", dict(expected=expected, elapsed=round(at, 3),
              measured_until=round(completed, 3), phase=phase,
              private_MB=None if missing else round(private / 1e6, 2),
              rss_MB=None if missing else round(rss / 1e6, 2)), flush=True)
    return met
