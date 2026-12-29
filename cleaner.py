"""Disk cleanup: what CCleaner, BleachBit and Windows' own Disk Cleanup remove, done the careful way.

scan() measures every place; clean(ids) empties the chosen ones and says what it freed. Places that need admin
(Windows' own temp, update caches, Windows.old) run through the "Lanes Admin" task: tweaks.admin_run calls
clean(ids, elevated=True) and only takes ids from CATS.

Rules every place follows:
- Only files inside the named folders; never the folder itself, never through a link or junction.
- A file in use is skipped, never forced.
- Temp folders: a top-level item where anything changed in the last 24 hours belongs to something running
  (an installer, an app's working files) and is left whole.
- App caches: only while that app is closed; otherwise the place says "close X first".
- Never cookies, passwords, history, sessions, saved games, Downloads, the registry, Prefetch or restore points.
"""
import ctypes, glob, os, re, shutil, subprocess, sys, time
from ctypes import wintypes
from pathlib import Path

LOCAL = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
ROAM = Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming"))


def _sys_dir(csidl, env, default):
    """A Windows folder asked from Windows itself. The admin places are cleaned elevated, and an environment
    variable (which any program can set for the user) must not be able to point that at another folder."""
    buf = ctypes.create_unicode_buffer(260)
    try:
        if ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, buf) == 0 and buf.value:
            return Path(buf.value)
    except (OSError, AttributeError):
        pass
    return Path(os.environ.get(env, default))


WIN = _sys_dir(0x24, "SystemRoot", r"C:\Windows")
PDATA = _sys_dir(0x23, "ProgramData", r"C:\ProgramData")
SYSDRIVE = (WIN.drive or "C:") + "\\"
REPARSE = 0x400
DAY = 24 * 3600
OPTIMIZE_MAX_S = 6 * 3600  # a large, full hard disk takes hours
NOWIN = 0x08000000
# anti-cheat: never touched, even deep inside a cache or temp folder. Judged per folder or file name:
# the name is one of NEVER, or starts with one of NEVER_STARTS. "Patriot" or "Call of Duty Vanguard" are not Riot.
NEVER = ("riot", "vanguard", "valorant", "vgk", "vgc", "vgm", "vgtray")
NEVER_STARTS = ("easy-anti-cheat", "easy_anti_cheat", "easyanticheat", "easy anti-cheat", "faceit", "battleye", "beservice", "eac_launcher", "eaanticheat", "riot ", "riot-", "riot_", "riotclient", "riotgames", "valorant", "vgk.", "vgc.", "vgm.", "vgtray.")


def _temp_dir():
    """The user's temp folder, only if %TEMP% is a real temp folder. A %TEMP% pointing at a drive, the profile,
    Desktop, Documents, Downloads or a cloud folder falls back to the standard one: cleaning there would delete
    personal files."""
    std = LOCAL / "Temp"
    t = os.environ.get("TEMP") or ""
    try:
        real = Path(os.path.realpath(t)) if t and os.path.isabs(t) else None
    except OSError:
        real = None
    if not real or not real.is_dir() or real.name.lower() not in ("temp", "tmp") or real.parent == real:
        return str(std)
    home = Path.home()
    if real == home or real.parent == home or "onedrive" in str(real).lower():
        return str(std)
    return str(real)

CHROMIUM_CACHE = ("Cache", "Code Cache", "GPUCache", "DawnCache", "DawnWebGPUCache", "DawnGraphiteCache")


def _chromium(root):
    """Cache folders of every profile of a Chromium browser (never cookies, history, logins or sessions)."""
    pats = [str(root / p / c) for p in ("Default", "Profile *", "Guest Profile") for c in CHROMIUM_CACHE]
    return pats + [str(root / "ShaderCache"), str(root / "GrShaderCache"), str(root / "GraphiteDawnCache")]


# id: name, group, folder globs, options
#   admin: needs the admin task   apps: exe names that must be closed   temp: the 24-hour rule
#   on: ticked by default          note: shown under the name          how: a non-file method
CATS = {
    "user_temp": dict(name="Temporary files", group="Windows", paths=[_temp_dir()],
                      temp=True, on=True, note="Left by installers and apps. Anything used in the last day stays."),
    "win_temp": dict(name="Windows temporary files", group="Windows", paths=[str(WIN / "Temp")], admin=True, temp=True,
                     on=True, note="Windows' own temp folder. Anything used in the last day stays."),
    "crash": dict(name="Crash dumps and error reports", group="Windows", on=True,
                  paths=[str(LOCAL / "CrashDumps"), str(LOCAL / "Microsoft/Windows/WER/ReportArchive"),
                         str(LOCAL / "Microsoft/Windows/WER/ReportQueue")],
                  note="Copies of memory from apps that crashed. Only useful to the app's makers."),
    "sys_crash": dict(name="System crash dumps and error reports", group="Windows", admin=True, on=True,
                      paths=[str(PDATA / "Microsoft/Windows/WER/ReportArchive"), str(PDATA / "Microsoft/Windows/WER/ReportQueue"),
                             str(PDATA / "Microsoft/Windows/WER/Temp"), str(WIN / "Minidump"), str(WIN / "LiveKernelReports"),
                             str(WIN / "MEMORY.DMP")],
                      note="Left after a blue screen or a driver reset. Keep them only if you're chasing a crash."),
    "thumbs": dict(name="Thumbnail cache", group="Windows", paths=[str(LOCAL / "Microsoft/Windows/Explorer/thumbcache_*.db")],
                   note="Picture previews in File Explorer. Windows makes them again as you browse. The ones File Explorer has open right now are skipped."),
    "recycle": dict(name="Recycle Bin", group="Windows", how="recycle",
                    note="Everything in the Recycle Bin on every drive, for good."),
    "do_cache": dict(name="Delivery Optimization files", group="Windows updates", admin=True, how="do_cache", on=True,
                     paths=[str(WIN / "ServiceProfiles/NetworkService/AppData/Local/Microsoft/Windows/DeliveryOptimization/Cache")],
                     note="Update pieces Windows keeps to share with other PCs."),
    "wu_cache": dict(name="Downloaded Windows updates", group="Windows updates", admin=True, how="wu_cache",
                     paths=[str(WIN / "SoftwareDistribution/Download")],
                     note="Updates already installed. Skipped while an update is installing."),
    "old_windows": dict(name="Previous Windows installation", group="Windows updates", admin=True, how="cleanmgr",
                        handlers=["Previous Installations", "Upgrade Discarded Files", "Windows Upgrade Log Files",
                                  "Temporary Setup Files", "Windows ESD installation files", "Setup Log Files"],
                        paths=[SYSDRIVE + "Windows.old", SYSDRIVE + "$Windows.~BT", SYSDRIVE + "$Windows.~WS"],
                        note="Windows.old and upgrade leftovers, through Windows' own Disk Cleanup. "
                             "After this you can't go back to the earlier Windows version."),
    "component": dict(name="Old versions of Windows components", group="Windows updates", admin=True, how="dism",
                      note="Superseded parts of updates in WinSxS, through Windows' own DISM. Takes several minutes. "
                           "Size is only known after it runs."),
    "shader": dict(name="Graphics shader caches", group="Games",
                   paths=[str(LOCAL / "D3DSCache"), str(LOCAL / "NVIDIA/DXCache"), str(LOCAL / "NVIDIA/GLCache"),
                          str(LOCAL / "NVIDIA Corporation/NV_Cache"), str(ROAM / "NVIDIA/ComputeCache"),
                          str(LOCAL / "AMD/DxCache"), str(LOCAL / "AMD/DxcCache"), str(LOCAL / "AMD/VkCache"),
                          str(LOCAL / "AMD/GLCache"), str(LOCAL / "Intel/ShaderCache")],
                   note="Games build these again and may stutter for a while. Clear only after a driver update "
                        "or when a game shows glitches."),
    "steam": dict(name="Steam web cache", group="Games", apps=["steam.exe", "steamwebhelper.exe"],
                  paths=[str(LOCAL / "Steam/htmlcache" / sub / c) for sub in ("", "Default") for c in CHROMIUM_CACHE] +
                        [p + "/appcache/httpcache" for p in (r"C:\Program Files (x86)\Steam", r"C:\Program Files\Steam")],
                  on=True, note="Store and library pages Steam saved. Games and downloads aren't touched."),
    "epic": dict(name="Epic Games Launcher web cache", group="Games", apps=["epicgameslauncher.exe", "epicwebhelper.exe"],
                 paths=[str(LOCAL / "EpicGamesLauncher/Saved/webcache*" / sub / c) for sub in ("", "Default")
                        for c in CHROMIUM_CACHE], on=True,
                 note="Store pages the launcher saved. Games aren't touched."),
    "chrome": dict(name="Chrome cache", group="Browsers", apps=["chrome.exe"],
                   paths=_chromium(LOCAL / "Google/Chrome/User Data"), on=True,
                   note="Saved copies of web pages. Cookies, history and passwords stay."),
    "edge": dict(name="Edge cache", group="Browsers", apps=["msedge.exe"],
                 paths=_chromium(LOCAL / "Microsoft/Edge/User Data"), on=True,
                 note="Saved copies of web pages. Cookies, history and passwords stay. Edge often keeps running in the background: quit it from its tray icon if this stays blocked."),
    "brave": dict(name="Brave cache", group="Browsers", apps=["brave.exe"],
                  paths=_chromium(LOCAL / "BraveSoftware/Brave-Browser/User Data"), on=True,
                  note="Saved copies of web pages. Cookies, history and passwords stay."),
    "vivaldi": dict(name="Vivaldi cache", group="Browsers", apps=["vivaldi.exe"],
                    paths=_chromium(LOCAL / "Vivaldi/User Data"), on=True,
                    note="Saved copies of web pages. Cookies, history and passwords stay."),
    "opera": dict(name="Opera cache", group="Browsers", apps=["opera.exe"], on=True,
                  paths=[str(LOCAL / f"Opera Software/{o}/{c}") for o in ("Opera Stable", "Opera GX Stable")
                         for c in CHROMIUM_CACHE],
                  note="Opera and Opera GX. Cookies, history and passwords stay."),
    "firefox": dict(name="Firefox cache", group="Browsers", apps=["firefox.exe"], on=True,
                    paths=[str(LOCAL / "Mozilla/Firefox/Profiles/*/cache2"), str(LOCAL / "Mozilla/Firefox/Profiles/*/startupCache"),
                           str(LOCAL / "Mozilla/Firefox/Profiles/*/thumbnails")],
                    note="Saved copies of web pages. Cookies, history and passwords stay."),
    "discord": dict(name="Discord cache", group="Apps", apps=["discord.exe"], on=True,
                    paths=[str(ROAM / f"discord/{c}") for c in CHROMIUM_CACHE],
                    note="Images and pages Discord saved. Messages and settings stay."),
    "spotify": dict(name="Spotify cache", group="Apps", apps=["spotify.exe"], on=True,
                    paths=[str(LOCAL / "Spotify/Browser/Cache"), str(LOCAL / "Spotify/Browser/Code Cache"),
                           str(LOCAL / "Spotify/Browser/GPUCache")],
                    note="Pages and pictures Spotify saved. Songs, offline downloads included, stay."),
    "dev": dict(name="Developer package caches", group="Apps",
                apps=["pip.exe", "uv.exe", "yarn.exe", "pnpm.exe", "nuget.exe", "node.exe:npm", "node.exe:yarn", "node.exe:pnpm"],
                paths=[str(LOCAL / "pip/cache"), str(LOCAL / "npm-cache/_cacache"), str(ROAM / "npm-cache/_cacache"),
                       str(LOCAL / "Yarn/Cache"), str(LOCAL / "NuGet/v3-cache"), str(LOCAL / "NuGet/http-cache"),
                       str(LOCAL / "uv/cache")],
                note="Packages pip, npm, yarn, uv and NuGet downloaded. They download again when needed."),
}
GROUPS = ["Windows", "Windows updates", "Browsers", "Games", "Apps"]

# What Lanes deliberately leaves out, and why (shown on the page)
LEFT_OUT = [
    ("Registry cleaning", "Microsoft says it gives no speed-up, and a wrong delete can break apps."),
    ("Prefetch", "Windows uses it to start apps faster; clearing it makes them slower for a while."),
    ("Cookies, history and passwords", "They sign you in to sites; Lanes only clears caches."),
    ("Downloads folder", "Your own files."),
    ("Restore points", "Your way back if an update or driver goes wrong."),
]


# ---------- walking safely ----------
def _is_link(entry):
    try:
        return entry.is_symlink() or bool(entry.stat(follow_symlinks=False).st_file_attributes & REPARSE)
    except OSError:
        return True


def _junction(path):
    try:
        return bool(os.lstat(path).st_file_attributes & REPARSE)
    except OSError:
        return False


def _never_name(name):
    n = name.lower()
    return n in NEVER or n.startswith(NEVER_STARTS)


# folders and files the user said must never be cleaned; the elevated cleaner gets the same list with its job
KEEP = []


def is_kept(path, keep=None):
    """True if this path is on the keep list, inside something on it, or holds something on it."""
    p = os.path.normcase(os.path.abspath(str(path))).rstrip("\\")
    for k in KEEP if keep is None else keep:
        k = os.path.normcase(os.path.abspath(str(k))).rstrip("\\")
        if p == k or p.startswith(k + "\\") or k.startswith(p + "\\"):
            return True
    return False


def set_keep(paths):
    """Real paths too, so a kept folder reached through a link is still the kept folder."""
    paths = [p for p in paths or [] if isinstance(p, str) and os.path.isabs(p)]
    KEEP[:] = sorted({x for p in paths for x in (os.path.abspath(p), os.path.realpath(p))})


def _never(path):
    """True if any folder or file name on this path is Riot's, Vanguard's or Valorant's."""
    return any(_never_name(part) for part in Path(str(path)).parts)


def _age_time(st):
    """When a file was last written or put here, whichever is later. A file unzipped a minute ago keeps its old
    modified date but has a new created date."""
    return max(st.st_mtime, getattr(st, "st_birthtime", st.st_ctime))


def _dir_in_use(path):
    """True if any file under this folder is open in a running program (a loaded DLL, an open log): Windows then
    refuses to rename the folder. The folder is renamed and put straight back."""
    probe = path + ".lanes-check"
    try:
        os.rename(path, probe)
    except OSError:
        return True
    try:
        os.rename(probe, path)
    except OSError:
        return True  # couldn't put the name back: leave it exactly as it is
    return False


_OWN = os.path.normcase(os.path.realpath(getattr(sys, "_MEIPASS", ""))) if getattr(sys, "_MEIPASS", None) else None


def _expand(cat):
    out = []
    for pat in cat.get("paths", []):
        hits = glob.glob(pat) if any(c in pat for c in "*?[") and not os.path.exists(pat) else ([pat] if os.path.exists(pat) else [])
        out += [h for h in hits if not _never(h) and not _never(os.path.realpath(h))]
    return sorted(set(out))


def _tree(path, deadline):
    """(bytes, files, newest write or creation time, keep) of a folder, without following links.
    keep is True when the item must be left whole: a Riot name somewhere inside, or the walk ran out of time
    before seeing everything (an unseen file might be fresh)."""
    size = files = 0
    newest = 0.0
    keep = False
    stack = [path]
    while stack:
        if time.time() >= deadline:
            return size, files, newest, True
        d = stack.pop()
        try:
            with os.scandir(d) as it:
                for e in it:
                    if _never_name(e.name):
                        keep = True
                        continue
                    if _is_link(e):
                        continue
                    try:
                        if e.is_dir(follow_symlinks=False):
                            stack.append(e.path)
                            newest = max(newest, _age_time(e.stat(follow_symlinks=False)))
                        else:
                            st = e.stat(follow_symlinks=False)
                            size += st.st_size
                            files += 1
                            newest = max(newest, _age_time(st))
                    except OSError:
                        pass
        except OSError:
            pass
    return size, files, newest, keep


def _units(root, cat, deadline):
    """What clean() would remove under one root: [(path, bytes, files, is_dir)]."""
    if _junction(root):
        return []  # the folder is a link: what it leads to isn't a cache Lanes knows
    if os.path.isfile(root):
        if is_kept(root):
            return []
        st = os.stat(root)
        return [(root, st.st_size, 1, False)]
    out, now = [], time.time()
    try:
        entries = list(os.scandir(root))
    except OSError:
        return out
    for e in entries:
        if time.time() > deadline:
            break
        if _is_link(e) or _never_name(e.name) or is_kept(e.path):
            continue
        if _OWN and os.path.normcase(e.path) == _OWN:
            continue  # Lanes' own unpacked files
        try:
            if e.is_dir(follow_symlinks=False):
                size, files, newest, keep = _tree(e.path, deadline)
                if keep:
                    continue  # a Riot folder inside, or too big to check in time: the whole item stays
                newest = max(newest, _age_time(e.stat(follow_symlinks=False)))
                if cat.get("temp") and now - newest < DAY:
                    continue  # something here is in use: the whole item stays
                out.append((e.path, size, files, True))
            else:
                st = e.stat(follow_symlinks=False)
                if cat.get("temp") and now - _age_time(st) < DAY:
                    continue
                out.append((e.path, st.st_size, 1, False))
        except OSError:
            pass
    return out


def running(names):
    """Which of these apps run now. "node.exe:npm" means node.exe running npm (its command line names it)."""
    import psutil
    plain = {n.lower() for n in names if ":" not in n}
    sub = {}
    for n in names:
        if ":" in n:
            exe, word = n.lower().split(":", 1)
            sub.setdefault(exe, []).append(word)
    found = set()
    for p in psutil.process_iter(["name"]):
        n = (p.info["name"] or "").lower()
        if n in plain:
            found.add(n)
        elif n in sub:
            try:
                cmd = " ".join(p.cmdline()).lower()
            except (psutil.Error, OSError):
                continue
            found.update(w for w in sub[n] if w in cmd)
    return sorted(found)


# ---------- recycle bin ----------
class _RBInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("i64Size", ctypes.c_longlong), ("i64NumItems", ctypes.c_longlong)]


def recycle_size():
    info = _RBInfo(ctypes.sizeof(_RBInfo), 0, 0)
    r = ctypes.windll.shell32.SHQueryRecycleBinW(None, ctypes.byref(info))
    return (info.i64Size, info.i64NumItems) if r == 0 else (0, 0)


def recycle_empty():
    # no confirmation box, no progress, no sound: the page already asked
    return ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 0x1 | 0x2 | 0x4) in (0, -2147418113)  # S_OK, E_UNEXPECTED=empty


# ---------- scan ----------
def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except OSError:
        return False


def scan(ids=None, elevated=False, budget=20.0):
    """{id: {name, group, bytes, files, on, admin, note, blocked, known}} for every place (or the ids given).
    known=False: Lanes can't see inside without admin, or Windows only knows the size after cleaning."""
    deadline = time.time() + budget
    out = {}
    for cid, c in CATS.items():
        if ids and cid not in ids:
            continue
        r = dict(name=c["name"], group=c["group"], on=bool(c.get("on")), admin=bool(c.get("admin")),
                 note=c["note"], bytes=0, files=0, known=True, partial=False, blocked=[])
        if c.get("apps"):
            r["blocked"] = running(c["apps"])
        if c.get("how") == "recycle":
            r["bytes"], r["files"] = recycle_size()
        elif c.get("how") == "dism":
            r["known"] = False
        else:
            per = max(2.0, (deadline - time.time()) / 3)
            for root in _expand(c):
                limit = min(deadline, time.time() + per)
                for _, b, f, _ in _units(root, c, limit):
                    r["bytes"] += b
                    r["files"] += f
                if time.time() >= limit:  # the time for scanning ran out here: what was counted is a part
                    r["partial"] = True
            if r["partial"] and not r["bytes"]:
                r["known"] = False  # "not measured", never a false "0 MB"
            if c.get("admin") and not elevated and not is_admin() and cid in ("win_temp", "sys_crash"):
                r["known"] = False  # users can't list these folders; the admin scan fills them in
        out[cid] = r
    return out


# ---------- clean ----------
def _remove(path, is_dir):
    """Delete a file or a folder tree; returns (bytes freed, files removed, files skipped as in use)."""
    if not is_dir:
        try:
            b = os.stat(path).st_size
            os.remove(path)
            return b, 1, 0
        except OSError:
            try:  # read-only files: clear the flag once and try again
                st = os.stat(path)
                if not st.st_file_attributes & 1 or st.st_nlink > 1:  # in use, or the same file under another name too
                    return 0, 0, 1
                os.chmod(path, 0o666)
                try:
                    os.remove(path)
                except OSError:
                    os.chmod(path, 0o444)  # it stays, so it stays as it was
                    return 0, 0, 1
                return st.st_size, 1, 0
            except OSError:
                return 0, 0, 1
    if _junction(path):  # swapped for a link since it was listed
        return 0, 0, 1
    # Our own walk: os.walk treats a junction as a plain folder and would delete what it points to.
    freed = done = skipped = 0
    order, stack = [], [path]
    while stack:
        d = stack.pop()
        order.append(d)
        try:
            entries = list(os.scandir(d))
        except OSError:
            continue
        for e in entries:
            if _never_name(e.name):
                skipped += 1
                continue
            if _is_link(e):  # a link or junction: remove the link itself, never anything behind it
                try:
                    os.rmdir(e.path) if e.is_dir(follow_symlinks=False) or _junction(e.path) else os.remove(e.path)
                except OSError:
                    pass
                continue
            try:
                is_dir = e.is_dir(follow_symlinks=False)
            except OSError:
                continue
            if is_dir:
                stack.append(e.path)
            else:
                b, n, sk = _remove(e.path, False)
                freed += b
                done += n
                skipped += sk
    for d in reversed(order):  # deepest first; folders still holding an in-use file stay
        try:
            os.rmdir(d)
        except OSError:
            pass
    return freed, done, skipped


def _cleanmgr(handlers, timeout=3600):
    """Windows' own Disk Cleanup with only these handlers ticked (its sageset/sagerun switches)."""
    import winreg
    base = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\VolumeCaches"
    flag = "StateFlags0777"
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base) as k:
        names = [winreg.EnumKey(k, i) for i in range(winreg.QueryInfoKey(k)[0])]
    saved = {}
    access = winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE
    try:
        for n in names:
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, f"{base}\\{n}", 0, access) as k:
                    try:
                        old = winreg.QueryValueEx(k, flag)
                    except FileNotFoundError:
                        old = None
                    winreg.SetValueEx(k, flag, 0, winreg.REG_DWORD, 2 if n in handlers else 0)
                    saved[n] = old
            except OSError:
                pass  # Windows keeps this one to itself; the others still get cleaned
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 0
        subprocess.run(["cleanmgr.exe", "/sagerun:777"], startupinfo=si, timeout=timeout)
    finally:
        failed = False
        for n, old in saved.items():
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, f"{base}\\{n}", 0, access) as k:
                    if old is None:
                        winreg.DeleteValue(k, flag)
                    else:
                        winreg.SetValueEx(k, flag, 0, old[1], old[0])
            except OSError:
                failed = True
        if failed:
            raise OSError("Some Disk Cleanup settings couldn't be put back.")


def _free(drive=SYSDRIVE):
    return shutil.disk_usage(drive).free


def clean(ids, elevated=False, progress=None):
    """Empty the chosen places. Returns {id: {freed, files, skipped, why}}. Places that need admin are left for
    the admin task (why='admin') unless this is it. One place failing never stops the others."""
    out = {}
    for cid in ids:
        c = CATS.get(cid)
        if not c and not drive_of(cid):
            continue
        if progress:
            try:
                progress(cid)
            except Exception:
                pass
        r = dict(freed=0, files=0, skipped=0, why=None)
        out[cid] = r
        try:
            _clean_one(c, r, elevated) if c else _optimize(drive_of(cid), r, elevated)
        except Exception as e:  # this place stops here; the next ones still run
            r["why"] = r["why"] or ("stopped: " + repr(e))[:200]
    return out


def drive_of(cid):
    """"optimize:C" -> "C" for a fixed drive of this PC, else None."""
    m = re.fullmatch(r"optimize:([A-Z])", str(cid))
    return m.group(1) if m and ctypes.windll.kernel32.GetDriveTypeW(m.group(1) + ":\\") == 3 else None


def _optimize(letter, r, elevated):
    """Windows' own drive optimize. /O picks what suits the drive: TRIM for an SSD, defragmenting for a hard disk."""
    if not elevated:
        r["why"] = "admin"
        return
    p = subprocess.run([str(WIN / "System32" / "defrag.exe"), letter + ":", "/O"], capture_output=True, timeout=OPTIMIZE_MAX_S,
                       creationflags=NOWIN)
    if p.returncode:
        r["why"] = f"Windows couldn't optimize this drive (code {p.returncode})"


def _svc_running(name):
    p = subprocess.run(["sc", "query", name], capture_output=True, text=True, timeout=30, creationflags=NOWIN)
    if p.returncode:
        raise OSError(f"Windows didn't say whether {name} is running.")  # not knowing isn't "stopped"
    return "RUNNING" in p.stdout


def _clean_one(c, r, elevated):
    if c.get("admin") and not elevated:
        r["why"] = "admin"
        return
    if c.get("apps") and (busy := running(c["apps"])):
        r["why"] = "close " + ", ".join(busy) + " first"
        return
    how = c.get("how")
    if how in ("cleanmgr", "do_cache") and any(is_kept(p) for p in c.get("paths", [])):
        r["why"] = "on your keep list"  # Windows' own tool empties these whole
        return
    if how == "recycle":
        b, n = recycle_size()
        if recycle_empty():
            r.update(freed=b, files=n)
        else:
            r["why"] = "Windows refused"
        return
    if how in ("cleanmgr", "dism"):
        before = _free()
        try:
            if how == "cleanmgr":
                _cleanmgr(c["handlers"])
            else:
                p = subprocess.run(["dism.exe", "/Online", "/Cleanup-Image", "/StartComponentCleanup"],
                                   capture_output=True, timeout=3600, creationflags=NOWIN)
                if p.returncode not in (0, 3010):  # 3010: done, takes effect after a restart
                    r["why"] = f"Windows' DISM stopped (code {p.returncode})"
        except (OSError, subprocess.SubprocessError) as e:
            r["why"] = repr(e)[:200]
        r["freed"] = max(0, _free() - before)
        return
    restart = refused = False
    try:
        if how == "wu_cache":
            if _svc_running("TrustedInstaller"):
                r["why"] = "an update is installing"
                return
            if _svc_running("wuauserv"):
                restart = True  # from here on, whatever happens, it is started again below
                subprocess.run(["net", "stop", "wuauserv"], capture_output=True, timeout=120, creationflags=NOWIN)
                if _svc_running("wuauserv"):
                    r["why"] = "Windows Update wouldn't stop"
                    return
        if how == "do_cache":
            before = _free()
            p = subprocess.run(["powershell", "-NoProfile", "-Command", "Delete-DeliveryOptimizationCache -Force"],
                               capture_output=True, timeout=600, creationflags=NOWIN)
            r["freed"] = max(0, _free() - before)
            refused = p.returncode != 0
        deadline = time.time() + 600
        for root in _expand(c):
            for path, _, _, is_dir in _units(root, c, deadline):
                if is_dir and c.get("temp") and _dir_in_use(path):
                    r["skipped"] += 1  # a running program (older than a day) still works from this folder
                    continue
                b, n, s = _remove(path, is_dir)
                r["freed"] += b
                r["files"] += n
                r["skipped"] += s
        if refused and not r["freed"]:
            r["why"] = "Windows refused"
    finally:
        if restart:
            subprocess.run(["net", "start", "wuauserv"], capture_output=True, timeout=120, creationflags=NOWIN)
            if not _svc_running("wuauserv"):
                r["why"] = "Windows Update didn't start again. Restart the PC, or start it in Windows Services."


def run_cli(argv):
    import tweaks
    index = argv.index("--clean") + 1
    if index < len(argv):
        run_job(tweaks.ADMIN_NOTES, argv[index])


def run_job(home, job_name):
    """The elevated cleaner reads the protected job named by its parent.
    Progress goes to clean_progress.json, the result to clean_result.json, each tagged with the job's time."""
    import json
    home = Path(home)
    try:
        if not re.fullmatch(r"clean-[a-f0-9]{32}\.json", job_name):
            return
        note = home / job_name
        job = json.loads(note.read_text())
        note.unlink()  # a worker can only claim this job once
    except (OSError, ValueError):
        return
    t = job.get("t")
    set_keep(job.get("keep"))
    ids = [i for i in job.get("ids", []) if (i in CATS and CATS[i].get("admin")) or drive_of(i)]
    step = lambda cid: (home / "clean_progress.json").write_text(json.dumps({"t": t, "step": cid}))
    try:
        res = clean(ids, elevated=True, progress=step)
    except Exception as e:  # the page must hear back whatever happens
        res = {i: dict(freed=0, files=0, skipped=0, why=repr(e)[:200]) for i in ids}
    (home / "clean_result.json").write_text(json.dumps({"t": t, "result": res}))


if __name__ == "__main__":
    t = time.time()
    res = scan()
    for g in GROUPS:
        print(g)
        for cid, r in res.items():
            if r["group"] == g:
                print(f"  {r['name']:42} {r['bytes'] / 1024 ** 3:7.2f} GB {r['files']:7} files"
                      f"{'' if r['known'] else ' (size unknown)'}{' blocked: ' + ', '.join(r['blocked']) if r['blocked'] else ''}")
    print(f"total {sum(r['bytes'] for r in res.values()) / 1024 ** 3:.2f} GB in {time.time() - t:.1f} s")
