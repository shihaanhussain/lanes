"""Windows tweaks a profile switches on and Lanes switches back off: power plan, Do Not Disturb, background
updates, standby memory. apply(profile) returns an undo record; undo(record) puts everything back.

Admin-only parts (pausing Windows Update / Delivery Optimization / BITS, clearing standby memory) run through a
scheduled task, "Lanes Admin", that the user allows once with a UAC prompt (setup_admin). Lanes asks it to act by
writing a file per request in admin_q; the task can only do the fixed actions in admin_run(), nothing else.
"""
import ctypes, json, os, re, subprocess, sys, time
from bisect import bisect_left
from ctypes import wintypes
from pathlib import Path

HOME = Path(os.environ.get("LANES_HOME") or Path.home() / ".lanes")
ADMIN_CMD = HOME / "admin_cmd.json"
ADMIN_Q = HOME / "admin_q"  # one file per request, done in order: a later request never overwrites an earlier one
UNDO_CMDS = ("updates_on", "net_restore", "startup_set", "clean_scan")  # safe however late they run; the others go stale
TASK = "Lanes Admin"
HIGH_PERF = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"
ULTIMATE = "e9a42b02-d5df-448d-aa00-03f14749eb61"
UPDATE_SERVICES = ("wuauserv", "DoSvc", "BITS")  # Windows Update, Delivery Optimization, background downloads
NOWIN = 0x08000000  # CREATE_NO_WINDOW


def _run(*cmd, timeout=20):
    return subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout, creationflags=NOWIN)


# --- power plan ----------------------------------------------------------
def power_get():
    m = re.search(r"([0-9a-f-]{36})\s+\((.*)\)", _run("powercfg", "/getactivescheme").stdout)
    return (m.group(1), m.group(2)) if m else (None, None)


def power_plans():
    return dict(re.findall(r"([0-9a-f-]{36})\s+\((.*)\)", _run("powercfg", "/list").stdout))


def power_best():
    """Ultimate Performance if this PC has it, else High performance, else None."""
    plans = power_plans()
    for guid, name in plans.items():  # the name is in the PC's language; a copied plan keeps the English one
        if guid == ULTIMATE or "ultimate" in name.lower():
            return guid
    return HIGH_PERF if HIGH_PERF in plans else None


def power_set(guid):
    return _run("powercfg", "/setactive", guid).returncode == 0


# --- Do Not Disturb (Windows' quiet-hours state, the switch Focus / DND uses) --------
_WNF_QUIET = ctypes.c_ulonglong(0x0D83063EA3BF1C75)  # WNF_SHEL_QUIETHOURS_ACTIVE_PROFILE_CHANGED


def dnd_get():
    """0 = notifications on, 1 = priority only, 2 = alarms only (Do Not Disturb). None if unavailable."""
    nt = ctypes.windll.ntdll
    stamp, buf, size = wintypes.ULONG(), wintypes.DWORD(), wintypes.ULONG(4)
    st = nt.NtQueryWnfStateData(ctypes.byref(_WNF_QUIET), None, None, ctypes.byref(stamp), ctypes.byref(buf),
                                ctypes.byref(size))
    return buf.value if st == 0 else None


def dnd_set(level):
    nt = ctypes.windll.ntdll
    buf = wintypes.DWORD(level)
    return nt.NtUpdateWnfStateData(ctypes.byref(_WNF_QUIET), ctypes.byref(buf), 4, None, None, 0, 0) == 0


# --- admin helper ----------------------------------------------------------
def _self_cmd(*args):
    """How to start this app again: Lanes.exe, or pythonw + lanes_app.pyw when running from source."""
    if getattr(sys, "frozen", False):
        return [sys.executable, *args]
    here = Path(__file__).resolve().parent
    if here == ADMIN_DIR / "app":  # inside the protected helper: its own isolated Python and entry point
        return [sys.executable, "-I", "-B", str(here / "admin_boot.py"), *args]
    return [str(Path(sys.executable).with_name("pythonw.exe")), str(here / "lanes_app.pyw"), *args]


def elevate_target(*args):
    """Executable, argument string and working folder for ShellExecuteW(..., 'runas', ...)."""
    cmd = _self_cmd(*args)
    exe = cmd[0]
    params = " ".join(f'"{a}"' if " " in str(a) else str(a) for a in cmd[1:])
    cwd = str(Path(exe).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent)
    return exe, params, cwd


def _program_files():
    buf = ctypes.create_unicode_buffer(260)
    try:  # asked from Windows, not from %ProgramFiles%: any program can change an environment variable
        if ctypes.windll.shell32.SHGetFolderPathW(None, 0x26, None, 0, buf) == 0 and buf.value:
            return Path(buf.value)
    except (OSError, AttributeError):
        pass
    return Path(os.environ.get("ProgramFiles", r"C:\Program Files"))


# The elevated task runs this copy of Lanes.exe and PresentMon.exe. Only an administrator can write here, so a
# normal program can't swap the file the task runs (it could when the task ran the exe from the user's own folders).
ADMIN_DIR = _program_files() / "Lanes Admin"
# Only the inbound queue is writable by an unelevated client. Never follow
# old flags, jobs or log paths in the user's profile from the admin helper.
ADMIN_NOTES = ADMIN_DIR / "state"
ADMIN_STATE = ADMIN_NOTES / "admin_state.json"
ADMIN_LOG = ADMIN_NOTES / "admin_log.txt"
HELPER_PY = ADMIN_DIR / "py" / "pythonw.exe"
HELPER_APP = ADMIN_DIR / "app"
# Parts of the Python install the helper never needs (it uses the standard library only)
HELPER_SKIP = ("site-packages", "test", "tests", "Doc", "include", "libs", "Scripts", "tcl", "idlelib", "tkinter",
               "turtledemo", "ensurepip", "__pycache__")
_ready = [0.0, False, False]  # when asked, the task exists, the task needs setting up again


def _source_dir():
    return Path(__file__).resolve().parent


def _helper_current():
    """Does the protected copy match this Lanes' Python files, one for one?"""
    src = sorted(p.name for p in _source_dir().glob("*.py"))
    try:
        have = sorted(p.name for p in HELPER_APP.glob("*.py"))
    except OSError:
        return False
    return src == have and all(_same_file(_source_dir() / n, HELPER_APP / n) for n in src)


def _same_file(a, b):
    try:
        sa, sb = a.stat(), b.stat()
        return sa.st_size == sb.st_size and abs(sa.st_mtime - sb.st_mtime) < 3
    except OSError:
        return False


def _admin_query():
    try:
        r = subprocess.run(["schtasks", "/query", "/tn", TASK, "/xml"], capture_output=True, text=True,
                           errors="replace", timeout=20, creationflags=NOWIN)
        ok, out = r.returncode == 0, r.stdout or ""
    except (OSError, subprocess.TimeoutExpired):
        ok, out = False, ""
    old = False
    if ok and not getattr(sys, "frozen", False):
        m = re.search(r"<Command>(.*?)</Command>", out, re.S)
        cmd = (m.group(1) if m else "").strip().strip('"').lower()
        old = cmd != str(HELPER_PY).lower() or not _helper_current()
    if ok and getattr(sys, "frozen", False):
        m = re.search(r"<Command>(.*?)</Command>", out, re.S)
        cmd = (m.group(1) if m else "").strip().strip('"').lower()
        mine = ADMIN_DIR / "Lanes.exe"
        # old: set up by a Lanes before 1.7 (runs an exe in a user folder), or this Lanes is newer than the copy
        old = cmd != str(mine).lower() or not _same_file(mine, Path(sys.executable))
    _ready[:] = [time.time(), ok, old]


def admin_ready(fresh=False):
    """Is the elevated task set up? Cached for a minute: Lanes asks every tick."""
    if fresh or time.time() - _ready[0] > 60:
        _admin_query()
    return _ready[1]


def admin_old():
    """The task exists but should be set up again (one Windows prompt): it predates the protected folder, or
    Lanes was updated since."""
    return admin_ready() and _ready[2]


def free_list_gb():
    """Truly free RAM (Windows' Free & Zero page lists), not counting the standby cache. None if unreadable."""
    pdh = ctypes.windll.pdh
    q, c = wintypes.HANDLE(), wintypes.HANDLE()
    if pdh.PdhOpenQueryW(None, None, ctypes.byref(q)):
        return None
    try:
        if pdh.PdhAddEnglishCounterW(q, "\\Memory\\Free & Zero Page List Bytes", None, ctypes.byref(c)) \
                or pdh.PdhCollectQueryData(q):
            return None

        class VAL(ctypes.Structure):
            _fields_ = [("status", wintypes.DWORD), ("pad", wintypes.DWORD), ("value", ctypes.c_longlong)]
        v = VAL()
        if pdh.PdhGetFormattedCounterValue(c, 0x400, None, ctypes.byref(v)):  # PDH_FMT_LARGE
            return None
        return v.value / 1024 ** 3
    finally:
        pdh.PdhCloseQuery(q)


def standby_low(free_gb=0.5, standby_gb=2.0):
    """ISLC's rule: clear the standby cache only when free memory is under free_gb and the cache holds over
    standby_gb. Clearing when there is no pressure just throws away useful cache."""
    if not admin_ready():
        return False
    import psutil
    free = free_list_gb()
    return free is not None and free < free_gb and psutil.virtual_memory().available / 1024 ** 3 - free > standby_gb


def setup_admin():
    """Create the elevated task; Windows shows a UAC prompt the user answers. Returns True if it now exists."""
    if not can_admin():
        return False
    if not getattr(sys, "frozen", False):
        return _setup_admin_source()
    exe, *args = _self_cmd("--admin")
    q = lambda s: "'" + str(s).replace("'", "''") + "'"  # PowerShell single-quoted literal
    argline = " ".join(f'"{a}"' if " " in a else a for a in args)
    copy, run = "", q(exe)
    if getattr(sys, "frozen", False):  # the task gets its own copy in Program Files, which only admins can change
        pm = presentmon()
        copy = f"""$ErrorActionPreference = 'Stop'
$d = Join-Path ([Environment]::GetFolderPath('ProgramFiles')) 'Lanes Admin'
New-Item -ItemType Directory -Force (Join-Path $d 'tools') | Out-Null
Stop-ScheduledTask -TaskName {q(TASK)} -ErrorAction SilentlyContinue
Copy-Item -LiteralPath {q(exe)} -Destination (Join-Path $d 'Lanes.exe') -Force
"""
        if pm and pm.parent != ADMIN_DIR / "tools":
            copy += f"Copy-Item -LiteralPath {q(pm)} -Destination (Join-Path $d 'tools\\PresentMon.exe') -Force\n"
        run = "(Join-Path $d 'Lanes.exe')"
    sid = _my_sid()  # the prompt answered with someone else's account must not make a task this user can't run
    guard = f"if ([Security.Principal.WindowsIdentity]::GetCurrent().User.Value -ne '{sid}') {{ exit 1 }}\n" if sid else ""
    _elevated(f"""{guard}{copy}$a = New-ScheduledTaskAction -Execute {run} -Argument {q(argline)}
$p = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Highest
$s = New-ScheduledTaskSettingsSet -Priority 4 -MultipleInstances Parallel -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 12)
Register-ScheduledTask -TaskName {q(TASK)} -Action $a -Principal $p -Settings $s -Force | Out-Null""")
    return admin_ready(fresh=True) and not admin_old()


def _setup_admin_source():
    """From source: copy the Python runtime (standard library only) and Lanes' .py files into Program Files during
    the one UAC prompt, and point the task there. Running the user's own folders as administrator would let any
    program become administrator by editing a file; the copies can only be changed by an administrator."""
    q = lambda s: "'" + str(s).replace("'", "''") + "'"
    pyhome = Path(sys.executable).resolve().parent
    pm = presentmon()
    keep_pm = bool(pm and Path(pm).parent == ADMIN_DIR / "tools")
    skip = " ".join(HELPER_SKIP)
    sid = _my_sid()
    guard = f"if ([Security.Principal.WindowsIdentity]::GetCurrent().User.Value -ne '{sid}') {{ exit 1 }}\n" if sid else ""
    pm_copy = "" if not pm or keep_pm else f"Copy-Item -LiteralPath {q(pm)} -Destination (Join-Path $d 'tools\\PresentMon.exe') -Force\n"
    _elevated(f"""{guard}$ErrorActionPreference = 'Stop'
$d = Join-Path ([Environment]::GetFolderPath('ProgramFiles')) 'Lanes Admin'
Stop-ScheduledTask -TaskName {q(TASK)} -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process | Where-Object {{ $_.ExecutablePath -and $_.ExecutablePath.StartsWith($d + '\\', 'OrdinalIgnoreCase') }} | ForEach-Object {{ Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }}
if (Test-Path -LiteralPath $d) {{ Get-ChildItem -LiteralPath $d -Force | Where-Object Name -notin 'tools','state' | Remove-Item -Recurse -Force }}
New-Item -ItemType Directory -Force (Join-Path $d 'tools'), (Join-Path $d 'app'), (Join-Path $d 'py') | Out-Null
& robocopy.exe {q(pyhome)} (Join-Path $d 'py') /E /XD {skip} /XF *.pyc /R:1 /W:1 /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) {{ throw 'Python copy failed' }}
Copy-Item -Path (Join-Path {q(_source_dir())} '*.py') -Destination (Join-Path $d 'app') -Force
{pm_copy}$py = Join-Path $d 'py\\pythonw.exe'
$arg = '-I -B "' + (Join-Path $d 'app\\admin_boot.py') + '" --admin'
$a = New-ScheduledTaskAction -Execute $py -Argument $arg
$p = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Highest
$s = New-ScheduledTaskSettingsSet -Priority 4 -MultipleInstances Parallel -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 12)
Register-ScheduledTask -TaskName {q(TASK)} -Action $a -Principal $p -Settings $s -Force | Out-Null""")
    return admin_ready(fresh=True) and not admin_old()  # the old task alone is not success


def _elevated(script):
    """Run a PowerShell script as admin: Windows shows its UAC prompt, the user answers it.
    The script travels on the command line, never as a file: a file could be swapped while the prompt is up."""
    import base64
    b64 = base64.b64encode(script.encode("utf-16-le")).decode()
    try:
        folder = ctypes.create_unicode_buffer(32768)
        if not 0 < ctypes.windll.kernel32.GetSystemDirectoryW(folder, len(folder)) < len(folder):
            return False
        shell = Path(folder.value) / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        command = ("$ErrorActionPreference='Stop'; "
                   "$child = Start-Process (Join-Path $PSHOME 'powershell.exe') -Verb RunAs -Wait -PassThru "
                   f"-WindowStyle Hidden -ArgumentList '-NoProfile','-NonInteractive','-EncodedCommand','{b64}'; "
                   "exit $child.ExitCode")
        result = subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-Command", command],
                                env={k:v for k,v in os.environ.items() if k.upper() != "PSMODULEPATH"},
                                capture_output=True, creationflags=NOWIN, timeout=180)
        return result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def remove_admin():
    if admin_ready(fresh=True):
        _elevated(f"Unregister-ScheduledTask -TaskName '{TASK}' -Confirm:$false\n"
                  "$d = Join-Path ([Environment]::GetFolderPath('ProgramFiles')) 'Lanes Admin'\n"
                  "if (Test-Path $d) { Remove-Item -LiteralPath $d -Recurse -Force -ErrorAction SilentlyContinue }")
        admin_ready(fresh=True)


def _task_busy():
    """Is the admin task working through its queue right now? Asked of its own lock, not of schtasks' status
    text, which is in the PC's language."""
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenMutexW.restype = wintypes.HANDLE
    k.OpenMutexW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    h = k.OpenMutexW(0x00100000, False, "Global\\LanesAdminQueue")  # SYNCHRONIZE
    if h:
        k.CloseHandle(h)
        return True
    return ctypes.get_last_error() == 5  # it exists, and belongs to the elevated task


_CAN = []


def can_admin():
    """Can this Windows account answer the admin prompt itself? On a standard account the prompt asks for
    another person's password, and the task would then belong to that person: it could never run for this one.
    False only when Windows clearly says this is a standard account."""
    if not _CAN:
        ok = True
        try:
            if not ctypes.windll.shell32.IsUserAnAdmin():
                adv, k32 = ctypes.WinDLL("advapi32"), ctypes.WinDLL("kernel32")
                k32.GetCurrentProcess.restype = wintypes.HANDLE
                k32.CloseHandle.argtypes = [wintypes.HANDLE]
                adv.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
                adv.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                                    ctypes.POINTER(wintypes.DWORD)]
                tok, kind, n = wintypes.HANDLE(), wintypes.DWORD(), wintypes.DWORD()
                if adv.OpenProcessToken(k32.GetCurrentProcess(), 0x0008, ctypes.byref(tok)):  # TOKEN_QUERY
                    try:
                        if adv.GetTokenInformation(tok, 18, ctypes.byref(kind), 4, ctypes.byref(n)):
                            ok = kind.value != 1  # TokenElevationTypeDefault: no administrator token behind this one
                    finally:
                        k32.CloseHandle(tok)
        except Exception:
            ok = True
        _CAN.append(ok)
    return _CAN[0]


def _my_sid():
    try:
        m = re.search(r"S-1-[0-9-]+", _run("whoami", "/user", "/fo", "csv", "/nh").stdout)
        return m.group(0) if m else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def admin(cmd, wait=15, _cancel=False, **args):
    """Queue cmd for the elevated task ('updates_off' | 'updates_on' | 'purge' | 'fps' | 'net_limit' | 'net_restore' |
    'startup_set' | 'store_remove') and wait up to `wait` seconds for its result. None if it isn't done by then: it still runs later."""
    if not admin_ready():
        return None
    if admin_old():
        return None  # Never queue work to a helper using the previous reply location.
    if HOME.resolve() != (Path.home() / ".lanes").resolve():
        return None  # the helper reads requests only from ~/.lanes: a test's own folder would wait for nothing
    ADMIN_Q.mkdir(parents=True, exist_ok=True)
    stamp = time.time()
    # The wall clock can jump between a change and its undo.
    request = f"q{time.monotonic_ns():020d}-{os.urandom(6).hex()}"
    f = ADMIN_Q / f"{request}.json"
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps({"cmd": cmd, "t": stamp, "request": request, **args}))
    os.replace(tmp, f)  # the task never sees half a file
    _run("schtasks", "/run", "/tn", TASK)  # ignored if it's already running: it reads the queue until it's empty
    end, kick = time.monotonic() + wait, time.monotonic() + 5
    while time.monotonic() < end:
        try:
            res = json.loads(ADMIN_STATE.read_text()).get("results", {}).get(request)
            if res:
                return res
        except (OSError, ValueError, AttributeError, RecursionError):
            pass
        if time.monotonic() > kick:  # the task may have been finishing as we queued: start it again if it stopped
            kick = time.monotonic() + 5
            if f.exists() and not _task_busy():
                _run("schtasks", "/run", "/tn", TASK)
        time.sleep(0.25)
    if _cancel:  # no answer in time: take the request back, unless the task has already picked it up
        try:
            f.unlink()
        except FileNotFoundError:
            return {"t": stamp, "ok": None, "started": True}
        except OSError:
            pass
    return None


CLOUD_SYNC = ["onedrive.exe", "dropbox.exe", "googledrivefs.exe", "megasync.exe", "iclouddrive.exe", "box.exe"]
NET_CAP_DEFAULT = ["steam.exe", "epicgameslauncher.exe", "battle.net.exe", "agent.exe", "eadesktop.exe", "upc.exe",
                   "chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "opera_gx.exe", *CLOUD_SYNC]


def _net_clear():
    return ("Get-NetQosPolicy -PolicyStore ActiveStore -ErrorAction SilentlyContinue | Where-Object Name -like 'Lanes *'"
            " | Remove-NetQosPolicy -PolicyStore ActiveStore -Confirm:$false;")


def _svc_running(name):
    return "RUNNING" in _run("sc", "query", name).stdout


def purge_standby():
    """Empty Windows' standby list (cached memory). Needs admin. Returns True on success."""
    class LUID(ctypes.Structure):
        _fields_ = [("Low", wintypes.DWORD), ("High", wintypes.LONG)]

    class TP(ctypes.Structure):
        _fields_ = [("Count", wintypes.DWORD), ("Luid", LUID), ("Attr", wintypes.DWORD)]

    adv, k32, nt = ctypes.WinDLL("advapi32"), ctypes.WinDLL("kernel32"), ctypes.WinDLL("ntdll")
    k32.GetCurrentProcess.restype = wintypes.HANDLE  # 64-bit handles: without these, ctypes cuts them to 32 bits
    adv.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    adv.AdjustTokenPrivileges.argtypes = [wintypes.HANDLE, wintypes.BOOL, ctypes.c_void_p, wintypes.DWORD,
                                          ctypes.c_void_p, ctypes.c_void_p]
    nt.NtSetSystemInformation.argtypes = [ctypes.c_int, ctypes.c_void_p, wintypes.ULONG]
    nt.NtSetSystemInformation.restype = ctypes.c_long
    tok, luid = wintypes.HANDLE(), LUID()
    adv.OpenProcessToken(k32.GetCurrentProcess(), 0x0020 | 0x0008, ctypes.byref(tok))  # ADJUST_PRIVILEGES | QUERY
    adv.LookupPrivilegeValueW(None, "SeProfileSingleProcessPrivilege", ctypes.byref(luid))
    tp = TP(1, luid, 2)  # SE_PRIVILEGE_ENABLED
    adv.AdjustTokenPrivileges(tok, False, ctypes.byref(tp), 0, None, None)
    k32.CloseHandle(tok)
    what = ctypes.c_int(4)  # MemoryPurgeStandbyList
    st = nt.NtSetSystemInformation(80, ctypes.byref(what), 4)  # SystemMemoryListInformation
    return st == 0 or f"NTSTATUS 0x{st & 0xFFFFFFFF:08X}"


def admin_run():
    """Entry point of the elevated task: do every queued request, oldest first, until the queue is empty."""
    # Task Scheduler starts tasks at below-normal priority: on a busy PC (a game, a training run) a request then
    # waits minutes for CPU time. Run at normal priority, and fix the task itself once for every later run.
    ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x20)  # NORMAL
    ADMIN_NOTES.mkdir(parents=True, exist_ok=True)
    flag = ADMIN_NOTES / "admin_prio_set"
    if not flag.exists():
        r = _run("powershell", "-NoProfile", "-Command", f"$t = Get-ScheduledTask -TaskName '{TASK}'; "
                 "$t.Settings.Priority = 4; Set-ScheduledTask -InputObject $t | Out-Null", timeout=120)
        if r.returncode == 0:
            flag.write_text("4")
    # one run at a time, so requests happen in the order they were made (a cap, then its removal): a second run
    # waits for the first to finish, then does whatever is still queued
    k32 = ctypes.windll.kernel32
    k32.CreateMutexW.restype = wintypes.HANDLE
    lock = k32.CreateMutexW(None, False, "Global\\LanesAdminQueue")
    if not lock:
        return
    try:
        if k32.WaitForSingleObject(lock, 600_000) not in (0, 0x80):  # 0x80: abandoned, now ours
            return
        try:
            _admin_queue()
        finally:
            k32.ReleaseMutex(lock)
    finally:
        k32.CloseHandle(lock)


def _admin_queue():
    # Caller holds the scheduler mutex. A previous worker could have stopped
    # after changing Windows but before recording the result. Never replay it.
    if not ADMIN_Q.exists():
        return
    for claimed in ADMIN_Q.glob("q*.working"):
        if not re.fullmatch(r"q[0-9]{20}-[a-f0-9]{12}", claimed.stem):
            continue
        _admin_do({"request": claimed.stem, "t": 0}, failure="Interrupted. Check the current setting before retrying.")
        claimed.unlink(missing_ok=True)
    for _ in range(100):
        reqs = sorted(ADMIN_Q.glob("*.json"))
        if not reqs:
            return
        for f in reqs:
            if not re.fullmatch(r"q[0-9]{20}-[a-f0-9]{12}", f.stem):
                continue
            mine = f.with_suffix(".working")
            try:
                f.rename(mine)
            except FileNotFoundError:
                continue  # caller cancelled
            except OSError:
                return  # preserve ordering if another program locked the oldest request
            try:
                req = json.loads(mine.read_text())
            except OSError:
                mine.rename(f)  # unread, so it is safe to try again
                return
            except (ValueError, RecursionError):
                req = None
            if (not isinstance(req, dict) or req.get("request") != f.stem or
                    not isinstance(req.get("cmd"), str) or type(req.get("t")) not in (float, int) or
                    not 0 < req["t"] < 1e12):
                _admin_do({"request": f.stem, "t": 0}, failure="Invalid request.")
            else:
                _admin_do(req)
            mine.unlink(missing_ok=True)


def _save_admin(state):
    for path, data in ((ADMIN_STATE,state),(ADMIN_STATE.with_suffix(".undo"),{"stopped":state.get("stopped",[])})):
        tmp = path.with_suffix("." + os.urandom(8).hex() + ".tmp")
        with tmp.open("x") as f:
            json.dump(data,f)
        for n in range(20):
            try:
                os.replace(tmp,path)
                break
            except PermissionError:  # Lanes is reading it at this very moment
                if n == 19:
                    tmp.unlink(missing_ok=True)
                    raise
                time.sleep(0.05)


def _admin_do(req, *, failure=None):
    """One request. A change asked for over 5 minutes ago is dropped (the mode it was for has moved on);
    putting things back always runs."""
    state = {}
    for path in (ADMIN_STATE, ADMIN_STATE.with_suffix(".undo")):
        try:
            saved = json.loads(path.read_text())
            if isinstance(saved,dict) and isinstance(saved.get("stopped",[]),list) and isinstance(saved.get("results",{}),dict):
                state = saved
                break
        except (ValueError,RecursionError,FileNotFoundError):
            pass
    if failure and req["request"] in state.get("results", {}):
        return  # the note was saved before interruption
    cmd, res = req.get("cmd"), {"t": req.get("t"), "ok": True}
    stale = cmd not in UNDO_CMDS and time.time() - float(req.get("t") or 0) > 300
    try:
        if failure:
            res.update(ok=False, why=failure)
        elif stale:
            res.update(ok=False, why="request too old")
        elif cmd == "updates_off":
            if _svc_running("TrustedInstaller"):  # an update is installing right now: never interrupt that
                res.update(ok=False, why="an update is installing")
            else:
                stopped = []
                for s in UPDATE_SERVICES:
                    if _svc_running(s):
                        state["stopped"] = sorted(set(state.get("stopped", [])) | {s})
                        _save_admin(state)
                        if _run("sc", "stop", s).returncode == 0:
                            stopped.append(s)
                res["stopped"] = stopped
        elif cmd == "updates_on":
            back = [s for s in state.get("stopped", []) if s in UPDATE_SERVICES]  # the file is user-writable
            res["started"], state["stopped"] = [], []
            for s in back:
                try:
                    if _run("sc", "start", s).returncode in (0, 1056):  # already running
                        res["started"].append(s)
                        continue
                except (OSError, subprocess.TimeoutExpired):
                    pass
                state["stopped"].append(s)
                res["ok"] = False
        elif cmd == "purge":
            r = purge_standby()
            res.update(ok=r is True, **({} if r is True else {"why": r}))
        elif cmd == "fps":  # start the frame-time helper for one game; the name must be a plain exe name
            name = str(req.get("game", ""))
            if not GAME_EXE.fullmatch(name) or not presentmon():
                res.update(ok=False, why="bad game name" if presentmon() else "PresentMon missing")
            else:
                res["session"] = _launch_fps(name)
        elif cmd == "net_limit":  # upload caps, in the ActiveStore only: they vanish at reboot whatever happens
            apps = [a for a in req.get("apps", []) if isinstance(a, str) and GAME_EXE.fullmatch(a)]
            bps = max(100_000, min(1_000_000_000, int(req.get("bps", 2_000_000))))
            ps = _net_clear() + "".join(
                f"New-NetQosPolicy -Name 'Lanes {a}' -AppPathNameMatchCondition '{a}' -ThrottleRateActionBitsPerSecond "
                f"{bps} -PolicyStore ActiveStore -Confirm:$false | Out-Null;" for a in apps)
            r = _run("powershell", "-NoProfile", "-Command", ps, timeout=240)
            res.update(ok=r.returncode == 0, capped=apps, **({} if r.returncode == 0 else {"why": r.stderr[-300:]}))
        elif cmd == "net_restore":
            r = _run("powershell", "-NoProfile", "-Command", _net_clear(), timeout=240)
            res.update(ok=r.returncode == 0)
        elif cmd == "clean_scan":  # sizes of the cleanup places a user can't see into
            import cleaner
            cleaner.set_keep(req.get("keep"))
            ids = [i for i, c in cleaner.CATS.items() if c.get("admin")]
            res["scan"] = cleaner.scan(ids=ids, elevated=True, budget=20)
        elif cmd == "clean":  # cleaning can take many minutes (DISM): its own elevated process, so the queue moves on
            import cleaner
            ids = [i for i in req.get("ids", []) if isinstance(i, str) and (cleaner.CATS.get(i, {}).get("admin") or cleaner.drive_of(i))]
            job = "clean-" + os.urandom(16).hex() + ".json"
            note = ADMIN_NOTES / job
            with note.open("x") as output:
                json.dump({"t": req.get("t"), "ids": ids, "keep": req.get("keep") or []}, output)
            try:
                subprocess.Popen(_self_cmd("--clean", job), creationflags=NOWIN | subprocess.DETACHED_PROCESS, close_fds=True)
            except OSError:
                note.unlink(missing_ok=True)
                raise
            res["ids"] = ids
        elif cmd == "fw":  # one fixed Legion firmware operation; hardware_controls checks the name and every number
            import hardware_controls
            res["value"] = hardware_controls.fw_run(str(req.get("op", "")), req.get("params") or {})
        elif cmd == "legion_read":
            import system_tools
            res["values"] = system_tools.legion()
        elif cmd == "checkpoint":
            import system_tools
            res["created"] = system_tools.restore_point()
        elif cmd == "disk_health":  # read-only: each drive's reliability readings (temperature, wear, hours, errors)
            import disks
            res["counters"] = disks.counters_here()
        elif cmd == "store_remove":  # apps that came with Windows, for everyone; winapps checks each name against its own list
            import winapps
            res["done"] = winapps.remove_all_here(req.get("ids"))
        elif cmd == "startup_set":  # Task Manager's own enabled/disabled flag for an all-users startup entry
            import startup
            res.update(ok=startup.set_enabled(req.get("id", ""), bool(req.get("on")), elevated=True))
        else:
            res.update(ok=False, why="unknown command")
    except Exception as e:  # the result file is the only place the user can see what went wrong
        res.update(ok=False, why=repr(e))
    state["result"] = res
    results = state.get("results", {})
    request = req.get("request")
    if not isinstance(request, str) or not re.fullmatch("q[0-9]{20}-[a-f0-9]{12}", request):
        request = f"{float(req.get('t') or 0):.6f}"
    results[request] = res
    state["results"] = dict(list(results.items())[-30:])
    _save_admin(state)
    try:  # a short line per request (no scan tables); the log keeps its last 500 lines
        if ADMIN_LOG.exists() and ADMIN_LOG.stat().st_size > 200_000:
            ADMIN_LOG.write_text("".join(ADMIN_LOG.read_text(errors="replace").splitlines(True)[-500:]))
    except OSError:
        pass
    try:
        with open(ADMIN_LOG, "a") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {cmd!r} {({k: v for k, v in res.items() if k != 'scan'})}\n")
    except OSError:
        pass  # logging must not turn a completed action into an interrupted request


# --- frame times (Intel PresentMon, tools\PresentMon.exe) -------------------
FPS_LIVE, FPS_STOP = ADMIN_NOTES / "fps_live.json", HOME / "fps_stop"
GAME_EXE = re.compile(r"[\w .()+\-]{1,100}\.exe", re.I)
BIN = 0.05  # ms per histogram bin


def presentmon():
    """Path to PresentMon.exe. Looked for next to Lanes, then in the installed copy's folder. A Lanes run from
    anywhere else (the Desktop copy, a download) has PresentMon inside its own exe: it is copied once to
    HOME/tools, because the exe's unpack folder is deleted when Lanes closes."""
    base = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
    local = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    inside = Path(getattr(sys, "_MEIPASS", base)) / "tools" / "PresentMon.exe"
    try:
        elevated = bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (OSError, AttributeError):
        elevated = False
    if elevated:  # running as admin: never a copy from a folder any program can write to
        for f in (ADMIN_DIR / "tools" / "PresentMon.exe", base / "tools" / "PresentMon.exe", inside):
            if f.exists():
                return f
        return None
    for f in (ADMIN_DIR / "tools" / "PresentMon.exe", base / "tools" / "PresentMon.exe",
              local / "Programs" / "Lanes" / "tools" / "PresentMon.exe", HOME / "tools" / "PresentMon.exe"):
        if f.exists():
            return f
    if inside.exists():
        try:
            import shutil
            (HOME / "tools").mkdir(parents=True, exist_ok=True)
            shutil.copy2(inside, HOME / "tools" / "PresentMon.exe")
            return HOME / "tools" / "PresentMon.exe"
        except OSError:
            return inside
    return None


# Capture exact target counts in one bucket per frame. Sampled histogram bins alone
# cannot distinguish a frame either side of e.g. 1000/144 ms.
FRAME_TARGETS = (540, 500, 480, 360, 300, 280, 250, 240, 200, 180, 165, 160, 144, 120, 100, 90, 75, 60, 50, 48, 45, 40, 30)
FRAME_BUDGETS = tuple(1000 / hz for hz in FRAME_TARGETS)


class FrameStats:
    """Frame times kept as a histogram: hours of play in a few KB, exact enough for percentiles."""
    def __init__(self, game):
        self.game, self.hist, self.frames, self.ms = game, {}, 0, 0.0
        self.budgets = [0] * (len(FRAME_BUDGETS) + 1)
        self.long_frames = 0

    def add(self, ms):
        if 0 < ms < 5000:  # 5 s+ is a pause or a loading screen, not a frame
            b = int(ms / BIN)
            self.hist[b] = self.hist.get(b, 0) + 1
            self.frames += 1
            self.ms += ms
            self.budgets[bisect_left(FRAME_BUDGETS, ms)] += 1
            if ms >= 50:
                self.long_frames += 1

    def pct(self, p):
        """Frame time (ms) that p of frames are faster than."""
        need, seen = self.frames * p, 0
        for b in sorted(self.hist):
            seen += self.hist[b]
            if seen >= need:
                return (b + 0.5) * BIN
        return 0.0

    def summary(self):
        if self.frames < 100:
            return None
        fps = lambda ms: round(1000 / ms, 1) if ms else 0
        p99 = self.pct(.99)
        met = {}
        count = 0
        for hz, n in zip(FRAME_TARGETS, self.budgets):
            count += n
            met[str(hz)] = count
        return {"game": self.game, "frames": self.frames, "seconds": round(self.ms / 1000),
                "duration_ms": round(self.ms, 3),
                "pacing": {"met": met, "long": self.long_frames, "p50": round(self.pct(.50), 3),
                           "p95": round(self.pct(.95), 3), "p99": round(p99, 3)},
                "avg_fps": fps(self.ms / self.frames), "low1": fps(p99), "low01": fps(self.pct(0.999)),
                "p99_ms": round(p99, 2)}


def summarize(lines, game, on_progress=None):
    """Read PresentMon CSV lines; returns FrameStats. on_progress(stats) is called about every 5 s."""
    stats, col, last = FrameStats(game), None, time.time()
    import csv
    for line in lines:
        # Application names can contain commas. Keep the fast path for plain rows.
        if '"' in line:
            try:
                cells = next(csv.reader([line]))
            except (csv.Error, StopIteration):
                continue
        else:
            cells = line.rstrip("\r\n").split(",")
        if col is None:
            col = next((cells.index(c) for c in ("MsBetweenPresents", "FrameTime", "msBetweenPresents") if c in cells),
                       None)
            continue
        try:
            stats.add(float(cells[col]))
        except (ValueError, IndexError):
            continue
        if on_progress and time.time() - last > 5:
            last = time.time()
            on_progress(stats)
    return stats


def _fps_read():
    """None means absent. An unreadable note must not authorize another trace."""
    try:
        record = json.loads(FPS_LIVE.read_text())
        if isinstance(record, dict) and isinstance(record.get("session"), str):
            return record
    except FileNotFoundError:
        return None
    except (OSError, ValueError, RecursionError):
        pass
    return {}


def _fps_write(session, game, done=False, summary=None):
    note = {"t": time.time(), "session": session, "game": game, "done": done, **(summary or {})}
    tmp = FPS_LIVE.with_suffix("." + os.urandom(8).hex() + ".tmp")
    try:
        with tmp.open("x") as f:
            json.dump(note, f)
        for retry in range(20):
            try:
                os.replace(tmp, FPS_LIVE)
                break
            except PermissionError:
                if retry == 19:
                    raise
                time.sleep(.02)
    finally:
        tmp.unlink(missing_ok=True)


def _launch_fps(game):
    # The serialized admin queue reserves the trace BEFORE acknowledging launch.
    old = _fps_read()
    if old is not None and old.get("done") is not True:
        raise RuntimeError("Previous frame capture has not stopped.")
    session = os.urandom(16).hex()
    _fps_write(session, game)
    try:
        subprocess.Popen(_self_cmd("--fps", game, session), creationflags=NOWIN | subprocess.DETACHED_PROCESS,
                         close_fds=True)
    except Exception:
        _fps_write(session, game, True)
        raise
    return session


def fps_capture(game, session):
    """A delayed helper must honor a stop sent before it started."""
    import threading
    note = _fps_read() or {}
    if not session or note.get("session") != session or note.get("game") != game or note.get("done"):
        return

    def stopped():
        try:
            with FPS_STOP.open() as f:
                return f.read(33) == session
        except (OSError, ValueError):
            return False

    if stopped():
        _fps_write(session, game, True)
        return
    try:
        p = subprocess.Popen([str(presentmon()), "--process_name", game, "--output_stdout", "--no_console_stats",
                              "--v1_metrics", "--terminate_on_proc_exit", "--no_track_input", "--session_name", "Lanes",
                              "--stop_existing_session"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                             creationflags=NOWIN)
    except Exception:
        _fps_write(session, game, True)
        raise

    def stopper():
        while p.poll() is None:
            if stopped():
                p.terminate()
                return
            time.sleep(.25)
    threading.Thread(target=stopper, daemon=True).start()
    stats = None
    try:
        stats = summarize(p.stdout, game, lambda s: _fps_write(session, game, summary=s.summary()))
    finally:
        if p.poll() is None:
            p.terminate()
        p.wait(timeout=3)  # on timeout leave the reservation active
        try:
            _run("logman", "stop", "Lanes", "-ets", timeout=3)
        except (OSError, subprocess.TimeoutExpired):
            pass
        _fps_write(session, game, True, stats.summary() if stats else None)


def fps_start(game):
    if not presentmon():
        return "PresentMon missing"
    old = _fps_read()
    if old is not None and old.get("done") is not True:
        return "Previous frame capture has not stopped."
    r = admin("fps", game=game)
    return None if r and r.get("ok") and r.get("session") else (r or {}).get("why", "admin tweaks not allowed")


def fps_stop(wait=6):
    """Only the caller writes the stop token. A timeout leaves that request intact."""
    end = time.monotonic() + wait
    note = _fps_read()
    while note == {} and time.monotonic() < end:
        time.sleep(.05)
        note = _fps_read()
    if not note:
        return None
    session = note["session"]
    if not note.get("done"):
        FPS_STOP.parent.mkdir(parents=True, exist_ok=True)
        FPS_STOP.write_text(session)
    while True:
        if note and note.get("session") == session and note.get("done") is True:
            try:
                if FPS_STOP.read_text() == session:
                    FPS_STOP.unlink(missing_ok=True)
            except (OSError, ValueError):
                pass
            return note if note.get("frames") else None
        if time.monotonic() >= end or (note and note.get("session") != session):
            return None
        time.sleep(.1)
        note = _fps_read()


def fps_live():
    s = _fps_read()
    return s if s and s.get("frames") and time.time() - s["t"] < 15 else None


# --- profile on / off -------------------------------------------------------
def apply(prof, rec=None, keep=None):
    """Switch on what the profile asks for. Returns the undo record (also shown in the before/after list).
    rec: the record to fill in. keep(): called with each change on record BEFORE it is made, so the caller can
    save it: if Lanes is killed a moment later, the saved record still undoes that change."""
    rec = {} if rec is None else rec
    keep = keep or (lambda: None)
    explicit = prof.get("power_plan")
    if prof.get("power") or explicit:
        old, old_name = power_get()
        best = (explicit if isinstance(explicit,str) and explicit in power_plans() else None) if explicit else power_best()
        if best and old and best != old:
            rec["power"] = {"old": old, "old_name": old_name, "new": best,
                            "new_name": power_plans().get(best, "High performance")}
            keep()
            if not power_set(best) and power_get()[0] == old:  # keep the note unless it surely didn't change
                rec.pop("power")
    if prof.get("power_policy"):
        import power_policy
        if explicit and power_get()[0]!=explicit:
            import store
            store.put("last_power_result","Saved power plan unavailable. Limits were skipped.")
        else:
            power_policy.mode_apply(prof["power_policy"],rec,keep)
    if prof.get("energy_saver"):
        import quick
        quick.mode_saver(rec,keep)
    if prof.get("dnd"):
        old = dnd_get()
        if old is not None and old != 2:
            rec["dnd"] = {"old": old}
            keep()
            if not dnd_set(2) and dnd_get() == old:
                rec.pop("dnd")
    if prof.get("pause_updates"):
        rec["updates"] = {"stopped": [], "asked": admin_ready(), "why": "still starting"}
        keep()
        r = admin("updates_off")
        rec["updates"].update(stopped=r.get("stopped", []) if r and r.get("ok") else [],
                              why=None if r and r.get("ok") else (r or {}).get(
                                  "why", "still starting" if admin_ready() else "admin tweaks not allowed"))
    if prof.get("limit_net"):
        import store
        apps = [a for a in (store.get("net_cap") or NET_CAP_DEFAULT) if isinstance(a, str) and GAME_EXE.fullmatch(a)]
        # cloud-sync apps are upload-capped (never paused), whatever an older saved list holds
        apps += [a for a in CLOUD_SYNC if a not in [x.lower() for x in apps]]
        try:
            mbps = float(store.get("net_cap_mbps") or 2)
        except (TypeError, ValueError):
            mbps = 2.0
        rec["net"] = {"apps": [], "mbps": mbps, "asked": admin_ready(), "why": "still starting"}
        keep()
        r = admin("net_limit", apps=apps, bps=int(mbps * 1_000_000))
        rec["net"].update(apps=apps if r and r.get("ok") else [],
                          why=None if r and r.get("ok") else (r or {}).get(
                              "why", "still starting" if admin_ready() else "admin tweaks not allowed"))
    if prof.get("purge_standby"):
        import psutil
        before = psutil.virtual_memory().available
        r = admin("purge")
        rec["standby"] = {"ok": bool(r and r.get("ok")),
                          "freed_gb": round(max(0, psutil.virtual_memory().available - before) / 1024 ** 3, 1)}
    keep()
    return rec


def without(prof, pending):
    """The profile less what an earlier mode changed and couldn't put back yet: setting it again would lose the user's
    own value. The rest of the mode still works."""
    asks = {"power": ("power", "power_plan", "power_policy"), "power_policy": ("power_policy",), "energy_saver": ("energy_saver",),
            "dnd": ("dnd",), "updates": ("pause_updates",), "net": ("limit_net",)}
    drop = {k for p in pending for k in asks.get(p, ())}
    return {k: v for k, v in prof.items() if k not in drop}


def undo(rec, pending=None):
    """Put back everything apply() changed. Safe to call twice.
    Returns what could not be put back, in plain words ([] when everything is back)."""
    left = []
    if not rec:
        return left
    # Only what is still as Lanes left it goes back. A power plan or Do Not Disturb setting the user changed
    # themself while the mode was on is theirs and stays.
    def restore(key, label):
        change = rec.get(key) or {}
        if not change:
            return
        try:
            if key == "energy_saver":
                import quick
                ok = quick.restore_saver(change)
            elif key == "power_policy":
                import power_policy
                change = dict(change, changes=dict(change.get("changes", {})))
                ok = power_policy.mode_restore(change)
            elif key == "power":
                now = power_get()[0]
                ok = not change.get("old") or bool(now and (now != change.get("new") or power_set(change["old"])))
            elif key == "dnd":
                now = dnd_get()
                ok = change.get("old") is None or bool(now is not None and (now != 2 or dnd_set(change["old"])))
            else:
                # The helper may finish after the original request timed out.
                if not (change.get("asked") or change.get("stopped" if key == "updates" else "apps")):
                    return
                result = admin("updates_on" if key == "updates" else "net_restore")
                ok = result and result.get("ok")
        except Exception:
            ok = False
        if not ok:
            # only queued, and as far as Lanes knows nothing changed: tried again later, but no reason to worry anyone
            if key not in ("updates", "net") or change.get("stopped" if key == "updates" else "apps"):
                left.append(label)
            if pending is not None:
                pending[key] = change

    restore("energy_saver", "energy saver threshold")
    restore("power_policy", "processor and timeout settings")
    restore("power", "power plan")
    restore("dnd", "Do Not Disturb")
    restore("updates", "Windows Update")
    restore("net", "upload limit")
    return left


if __name__ == "__main__":
    print("power:", power_get(), "best:", power_best())
    print("dnd:", dnd_get())
    print("admin task:", admin_ready())
    print("free list GB:", free_list_gb())
