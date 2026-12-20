"""The panel never harms the PC or hits the wrong program: what may be frozen or closed, cloud-sync apps,
"the app in front", scripts told apart, windows with a dialog open, efficiency mode put back.
Usage: py panel_test.py <lanes dir> <work dir>

Touches only this test's own process and its own window."""
import ctypes, os, shutil, sys
from pathlib import Path

WORK = Path(sys.argv[2]) / "paneltest"
if WORK.exists():
    shutil.rmtree(WORK, ignore_errors=True)
WORK.mkdir(parents=True, exist_ok=True)
os.environ["LANES_HOME"] = str(WORK / "home")
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import lanes, store, tweaks

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))


# ---- cloud-sync apps are never frozen, only upload-capped
check("the default pause list has no cloud-sync app", not [n for n in lanes.NET_PAUSE if n.lower() in lanes.CLOUD_SYNC])
store.put("net_pause", ["OneDrive.exe", "qbittorrent.exe", "Dropbox.exe", 7])
check("an older saved list naming OneDrive no longer pauses it", lanes.net_pause() == ["qbittorrent.exe"], lanes.net_pause())
store.put("net_pause", None)
check("cloud-sync apps are in the upload cap instead", all(n in tweaks.NET_CAP_DEFAULT for n in tweaks.CLOUD_SYNC))

# ---- what may be frozen or closed
win = os.environ.get("SystemRoot", r"C:\Windows")
check("Windows folder: normal path", lanes._in_windows(win + r"\System32\notepad.exe"))
check("Windows folder: device path", lanes._in_windows(r"\Device\HarddiskVolume3\Windows\System32\svchost.exe"))
check("not the Windows folder", not lanes._in_windows(r"\Device\HarddiskVolume3\Program Files\App\app.exe")
      and not lanes._in_windows(r"D:\WindowsApps-like\x.exe") and not lanes._in_windows(""))
snap = lanes._snapshot()
lanes.riot_pids(snap)
me = os.getpid()
check("this test's own process may be closed", lanes._closable(me, snap[me][0]), lanes._image_path(me))
check("System is never closable", not lanes._closable(4, "System"))
svc = [pid for pid, (n, _, _) in snap.items() if n.lower() == "svchost.exe"][:5]
check("Windows' own svchost is never closable", svc and not any(lanes._closable(p, "svchost.exe") for p in svc))
other = [pid for pid, (n, _, _) in snap.items() if n.lower() in ("services.exe", "lsass.exe", "csrss.exe")]
check("services, lsass, csrss are never closable", other and not any(lanes._closable(p, snap[p][0]) for p in other))
lanes._IMG[999991] = ("svchost.exe", r"\device\harddiskvolume3\users\x\appdata\roaming\svchost.exe")
check("a path outside Windows is not judged Windows' own by its name", not lanes._in_windows(lanes._IMG[999991][1]))
lanes._IMG[999992] = ("helper.exe", r"\device\harddiskvolume3\riot games\valorant\live\helper.exe")
lanes._RIOT[:] = [0, set()] if isinstance(lanes._RIOT, list) else lanes._RIOT
fake = dict(snap); fake[999992] = ("helper.exe", 0, 0)
lanes.riot_pids(fake)
check("anything in a Riot folder is never closable", not lanes._closable(999992, "helper.exe"))
lanes.riot_pids(lanes._snapshot())
for n in ("nvcontainer.exe", "MsMpEng.exe", "vgc.exe", "vgm.exe", "FACEITService.exe", "openvpn.exe", "vmware-vmx.exe",
          "LenovoVantageService.exe", "claude.exe", "VALORANT-Win64-Shipping.exe", "RiotClientServices.exe"):
    check(f"Busy now offers nothing for {n}", lanes._pids(n) == [] and lanes._pids(n, strict=True) == []
          and not lanes._closable(me, n))

# ---- scripts are told apart by their full path
class P:
    def __init__(self, pid, cmd, cwd): self.pid, self._c, self._d = pid, cmd, cwd
    def cmdline(self): return self._c
    def cwd(self): return self._d
a = lanes._script_id(P(1, ["python", "main.py"], r"C:\proj\train"))
b = lanes._script_id(P(2, ["python", "main.py"], r"C:\proj\server"))
c = lanes._script_id(P(3, ["python", r"C:\proj\train\main.py"], r"C:\other"))
check("two different main.py are different rows", a[1] != b[1] and a[0] == b[0] == "main.py", (a, b))
check("the same file, started two ways, is one row", a[1] == c[1], (a, c))
check("the row can say which folder", a[2] == "train" and b[2] == "server")
d, e = lanes._script_id(P(10, ["python"], "C:\\")), lanes._script_id(P(11, ["python"], "C:\\"))
check("processes with no script are never grouped", d[1] != e[1] and "10" in d[0], (d, e))
m = lanes._script_id(P(4, ["python", "-m", "headroom.cli", "serve"], "C:\\"))
check("a module run keeps its name", m[0] == "headroom.cli" and m[1] == "m:headroom.cli", m)

# ---- "the app in front" is not Lanes' own window
real = lanes.foreground_pid
try:
    lanes._OWN[:] = [0.0, set()]
    lanes.foreground_pid = lambda: 4
    check("another app in front is the app in front", lanes.front_pid() == 4)
    lanes.foreground_pid = lambda: me
    check("with Lanes' own window in front, it is the app from before", lanes.front_pid() == 4)
    lanes._FRONT[0] = 999990  # that app has since closed
    check("if that app is gone, fall back to what Windows says", lanes.front_pid() == me)
finally:
    lanes.foreground_pid = real

# ---- a window with a dialog open is not sent a close request
import tkinter as tk
root = tk.Tk(); root.title("lanes panel test"); root.geometry("200x80+40+40")
closed = []
root.protocol("WM_DELETE_WINDOW", lambda: closed.append(1))
root.update()
u = ctypes.windll.user32
u.GetParent.restype = ctypes.c_void_p
hwnd = u.GetParent(ctypes.c_void_p(root.winfo_id())) or root.winfo_id()
u.EnableWindow(ctypes.c_void_p(hwnd), False)  # what Windows does to a window while its Save dialog is open
r = lanes._ask_close([hwnd]); root.update()
check("a disabled window (dialog open) gets no close request", r == {"asked": 0, "busy": 1, "denied": 0} and not closed, r)
u.EnableWindow(ctypes.c_void_p(hwnd), True)
r = lanes._ask_close([hwnd]); root.update()
check("an ordinary window gets it", r["asked"] == 1 and closed == [1], (r, closed))
r = lanes._ask_close([0x7FFFFFF0]); root.destroy()
check("a window that is gone counts as not asked", r["asked"] == 0, r)

# ---- efficiency mode goes back to what the app had
class Throttle(ctypes.Structure):
    _fields_ = [("Version", ctypes.c_ulong), ("ControlMask", ctypes.c_ulong), ("StateMask", ctypes.c_ulong)]
k = ctypes.windll.kernel32
k.GetCurrentProcess.restype = ctypes.c_void_p
def eco():
    t = Throttle(1, 0, 0)
    ok = k.GetProcessInformation(ctypes.c_void_p(k.GetCurrentProcess()), 4, ctypes.byref(t), ctypes.sizeof(t))
    return (t.ControlMask & 1, t.StateMask & 1) if ok else None
before = eco()
if before is None:
    check("efficiency mode can be read on this Windows", False)
else:
    lanes._eco(me, True)
    check("ease turns efficiency mode on", eco() == (1, 1), eco())
    lanes._eco(me, False)
    check("undo puts back what it had (off)", eco() == before and me not in lanes._ECO_BEFORE, eco())
    t = Throttle(1, 1, 1)
    k.SetProcessInformation(ctypes.c_void_p(k.GetCurrentProcess()), 4, ctypes.byref(t), ctypes.sizeof(t))
    lanes._eco(me, True); lanes._eco(me, False)
    check("an app that chose efficiency mode itself keeps it after undo", eco() == (1, 1), eco())
    t = Throttle(1, 0, 0)
    k.SetProcessInformation(ctypes.c_void_p(k.GetCurrentProcess()), 4, ctypes.byref(t), ctypes.sizeof(t))

# ---- game detection: creative apps bought through a game store are not games
for n in ("blender.exe", "krita.exe", "obs64.exe", "aseprite.exe", "soundpad.exe", "wallpaper64.exe"):
    check(f"{n} in a game folder is not a game", any(w in n for w in lanes.NOT_GAMES))
check("an ordinary game name is still a game", not any(w in "eldenring.exe" for w in lanes.NOT_GAMES)
      and not any(w in "cs2.exe" for w in lanes.NOT_GAMES))

print(f"{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
