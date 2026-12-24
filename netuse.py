"""Network use per app: how much each program downloaded and uploaded, from Windows' own data-usage records (the
numbers behind Settings > Network > Data usage). Windows keeps them for about 30 days whether Lanes runs or not.

They are read through Windows' NetworkInformation API in Windows PowerShell, which every Windows 10 and 11 PC has.
No admin, nothing changed. Riot, Vanguard and anti-cheat programs are left out."""
import base64, json, ntpath, os, subprocess, threading, time

import system_tools
from cleaner import _never_name

PERIODS = {"today": None, "7d": 7, "30d": 30}
ALL = {}     # period -> every program's row, for the app report
_CACHE = {}  # period -> (monotonic time, result)
_LOCK = threading.Lock()

SCRIPT = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | ? { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
[void][Windows.Networking.Connectivity.NetworkInformation, Windows.Networking.Connectivity, ContentType = WindowsRuntime]
$states = New-Object Windows.Networking.Connectivity.NetworkUsageStates
$states.Roaming = [Windows.Networking.Connectivity.TriStates]::DoNotCare
$states.Shared = [Windows.Networking.Connectivity.TriStates]::DoNotCare
$end = [DateTimeOffset]::Now; $start = [DateTimeOffset]::FromUnixTimeSeconds(__START__).ToLocalTime()
$t = [System.Collections.Generic.IReadOnlyList[Windows.Networking.Connectivity.AttributedNetworkUsage]]
$out = @{}
foreach ($p in [Windows.Networking.Connectivity.NetworkInformation]::GetConnectionProfiles()) {
  try { $task = $asTask.MakeGenericMethod($t).Invoke($null, @($p.GetAttributedNetworkUsageAsync($start, $end, $states))); $task.Wait(-1) | Out-Null; $list = $task.Result } catch { continue }
  foreach ($u in $list) {
    $k = $u.AttributionId
    if (-not $out.ContainsKey($k)) { $out[$k] = @{ id = $k; name = $u.AttributionName; down = [int64]0; up = [int64]0 } }
    $out[$k].down += [int64]$u.BytesReceived; $out[$k].up += [int64]$u.BytesSent
  }
}
ConvertTo-Json -Compress -InputObject @($out.Values)
"""


def _start_of(period, now=None):
    now = now or time.time()
    days = PERIODS[period]
    if days is None:
        lt = time.localtime(now)
        return int(time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1)))
    return int(now - days * 86400)


def _read(start):
    """[{id, name, down, up}] from Windows. Raises OSError when Windows doesn't answer."""
    code = SCRIPT.replace("__START__", str(int(start)))
    enc = base64.b64encode(code.encode("utf-16-le")).decode()
    r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                        "-EncodedCommand", enc], capture_output=True, timeout=90, env=system_tools.ps_env(),
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    text = r.stdout.decode("utf-8", "replace").strip()
    if r.returncode or not text:
        raise OSError("Windows didn't share its data-usage records.")
    data = json.loads(text)
    return data if isinstance(data, list) else [data]


def _blocked(exe, path):
    low = exe.lower()
    import lanes
    return low.startswith(lanes.ANTICHEAT) or any(_never_name(x) for x in path.replace("/", "\\").split("\\") if x)


def tidy(rows, dos_path=None):
    """Windows' rows -> one row per program: {key, name, path, down, up, total}. Desktop programs come as a device
    path to their exe; Store apps and Windows services by name. Riot, Vanguard and anti-cheat rows are dropped."""
    if dos_path is None:
        import lanes
        dos_path = lanes._dos_path
    out = {}
    for r in rows:
        rid, name = str(r.get("id") or ""), str(r.get("name") or "")
        down, up = int(r.get("down") or 0), int(r.get("up") or 0)
        if not rid and not name:
            continue
        if rid.lower().startswith("\\device\\"):
            exe = ntpath.basename(rid)
            path = dos_path(rid) or ""
            if _blocked(exe, rid):
                continue
            key, label = (path or rid).lower(), name or exe
        else:
            if _blocked(name or rid, rid):
                continue
            key, label, path = rid.lower(), name or rid, ""
        o = out.setdefault(key, {"key": key, "name": label, "path": path, "down": 0, "up": 0})
        o["down"] += down
        o["up"] += up
    rows = sorted(out.values(), key=lambda o: -(o["down"] + o["up"]))
    for o in rows:
        o["total"] = o["down"] + o["up"]
    return rows


def _pretty(path, exe):
    """The program's own name from its file (FileDescription), else the exe name without .exe."""
    import ctypes
    from ctypes import wintypes
    try:
        v = ctypes.windll.version
        size = v.GetFileVersionInfoSizeW(path, None)
        if size:
            buf = ctypes.create_string_buffer(size)
            if v.GetFileVersionInfoW(path, 0, size, buf):
                p, n = ctypes.c_void_p(), wintypes.UINT()
                if v.VerQueryValueW(buf, r"\VarFileInfo\Translation", ctypes.byref(p), ctypes.byref(n)) and n.value >= 4:
                    lang = ctypes.cast(p, ctypes.POINTER(ctypes.c_uint16 * 2)).contents
                    sub = rf"\StringFileInfo\{lang[0]:04x}{lang[1]:04x}\FileDescription"
                    if v.VerQueryValueW(buf, sub, ctypes.byref(p), ctypes.byref(n)) and n.value > 1:
                        s = ctypes.wstring_at(p.value, n.value - 1).strip()
                        if s:
                            return s
    except Exception:
        pass
    return exe[:-4] if exe.lower().endswith(".exe") else exe


def usage(period="today", fresh=False):
    """{"apps": [...], "total": {"down", "up"}, "period", "since"} or {"error"}. Cached for 2 minutes."""
    if period not in PERIODS:
        period = "today"
    with _LOCK:
        c = _CACHE.get(period)
        if c and not fresh and time.monotonic() - c[0] < 120:
            return c[1]
    start = _start_of(period)
    try:
        rows = tidy(_read(start))
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        return {"apps": [], "error": str(e) if isinstance(e, OSError) else "Windows didn't share its data-usage records.",
                "period": period, "since": start}
    ALL[period] = rows
    import hashlib, lanes
    for o in rows[:60]:
        if o["path"]:
            exe = ntpath.basename(o["path"])
            o["name"] = _pretty(o["path"], exe) if os.path.isfile(o["path"]) else o["name"]
            i = hashlib.md5(o["path"].encode("utf-8", "replace")).hexdigest()[:12]
            lanes._ICON_SRC[i] = o["path"]
            o["ico"] = i
    res = {"apps": rows[:60], "more": max(0, len(rows) - 60),
           "total": {"down": sum(o["down"] for o in rows), "up": sum(o["up"] for o in rows)},
           "period": period, "since": start}
    with _LOCK:
        _CACHE[period] = (time.monotonic(), res)
    return res
