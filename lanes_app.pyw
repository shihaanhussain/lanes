"""Lanes window: a web front end (web/index.html, Edge WebView2 via pywebview) over the same Lanes engine.

The page polls Api.state() once a second and calls the other Api methods for buttons. Everything Lanes does lives
in lanes.py (modes, queue), tweaks.py (Windows tweaks, admin task, frame times), vibrance.py, gpu.py and
updater.py; this file only connects them to the page, the tray icon and the global hotkeys.

  Lanes.exe                 open the window (starts Lanes)
  Lanes.exe --min           start by the clock (Start with Windows)
  Lanes.exe --install       copy to Programs, shortcuts, Settings > Apps entry
  Lanes.exe --uninstall     undo all of that
  --admin / --watch / --fps internal: the admin task, the crash watcher, the frame-time helper
"""
import ctypes, json, os, queue, shlex, shutil, sqlite3, subprocess, sys, threading, time
from pathlib import Path
from collections import deque

if __name__ == "__main__" and sys.argv[1:] == ["--home-readings"]:
    from window_rest import run_home_readings
    run_home_readings()
    raise SystemExit

if __name__ == "__main__" and len(sys.argv) == 3 and sys.argv[1] == "--watch" and sys.argv[2].isdecimal():
    import lanes
    lanes.watch(int(sys.argv[2]))
    raise SystemExit

import psutil

if "--selftest" in sys.argv or sys.argv[1:]==["--pc-check"]:
    import tempfile
    _scratch=tempfile.TemporaryDirectory(prefix="lanes-check-",ignore_cleanup_errors=True)
    os.environ["LANES_HOME"]=_scratch.name
    os.environ["LANES_DB"]=str(Path(_scratch.name)/"check.db")

import backup_schedule
import alerts220
import replay
import lanes, store, shots, recorder, torrents, aihelp, proxies, tweaks, gpu, hw, vibrance, updater, cleaner, monitors, mousecurve, gamescreen, disks, battery, modelook, temps, mousedpi, machine, tobin, finder, fetch, filedl, dltools, ramkeep, boxes, tidy, cli, pagecache, reddit, siteview, browserlink, nextup

import controls, sound_modes, action_keys, device_sessions, pc_platform
import power_policy, native_tray, rules210, performance220, studio220
from window_rest import HomeReadings, HomeUnavailable, RestingPage, is_media_source, read_home
VERSION = "2.3.0"
HERE = Path(__file__).resolve().parent
WEB = HERE / "web"
ICON, LOGO = HERE / "lanes.ico", HERE / "lanes.png"
UI_PREFS = lanes.HOME / "ui.json"
INSTALL_DIR = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Lanes"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Lanes"
STARTUP_LNK = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Startup/Lanes.lnk"
LINKS = [Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Lanes.lnk",
         Path(os.environ["USERPROFILE"]) / "OneDrive/Desktop/Lanes.lnk", Path(os.environ["USERPROFILE"]) / "Desktop/Lanes.lnk"]
ICONS = {"Meetings":"radio", "Battery Saver":"battery", "Local AI":"cpu", "Presenting":"monitor", "Photo Editing":"palette",
         "Gaming": "gamepad", "Baseline": "gauge", "Code": "code", "Motion design": "spark", "Animation": "film",
         "3D & Rendering": "cube", "Video editing": "clapper", "Streaming": "radio", "Music": "music", "Focus": "target"}
HOTKEYS = {"G": "Gaming", "F": "Focus", "O": None, "L": "show", "M": "ram", "D": "page", "V": "copied", "S": "shot"}  # Ctrl+Alt+<key>
NOWIN = 0x08000000


class _OnDemandModule:
    """Keep on-demand tools out of a session that has only opened Home."""

    def __init__(self, name):
        self.name = name

    def __getattr__(self, attribute):
        from importlib import import_module

        return getattr(import_module(self.name), attribute)


filer = _OnDemandModule("filer")
convert = _OnDemandModule("convert")
speed = _OnDemandModule("speed")
phone = _OnDemandModule("phone")


def make_shortcut(lnk, args="", target=None):
    """Shortcut that opens Lanes with no console."""
    if target or getattr(sys, "frozen", False):
        target, me, icon = Path(target or sys.executable), "", Path(target or sys.executable)
    else:
        target, me, icon = Path(sys.executable).with_name("pythonw.exe"), f'"{Path(__file__).resolve()}" ', ICON
    q = lambda s: str(s).replace("'", "''")  # inside a PowerShell single-quoted string
    ps = (f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{q(lnk)}');"
          f"$s.TargetPath='{q(target)}';$s.Arguments='{q(me)}{q(args)}';$s.WorkingDirectory='{q(target.parent)}';"
          f"$s.IconLocation='{q(icon)}';$s.Save()")
    try:
        subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True, creationflags=NOWIN, timeout=60)
    except subprocess.TimeoutExpired as exc:  # callers handle CalledProcessError; a stuck PowerShell must not hang them
        raise subprocess.CalledProcessError(1, exc.cmd) from exc


def msgbox(text, yesno=False):
    """Native message box for the moments with no window (uninstall)."""
    r = ctypes.windll.user32.MessageBoxW(None, text, "Lanes", (0x04 if yesno else 0x00) | 0x40)
    return r == 6  # IDYES


# --- install / uninstall ------------------------------------------------------
def desktop_link():
    # Ask Windows for the user's redirected Desktop, including OneDrive and managed PCs.
    buf = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buf) == 0 and buf.value:
        return Path(buf.value) / "Lanes.lnk"
    return Path.home() / "Desktop" / "Lanes.lnk"


def setup_wizard():
    import tkinter as tk
    from tkinter import ttk, messagebox
    root = tk.Tk()
    root.title("Lanes Setup")
    root.iconbitmap(str(ICON))
    root.resizable(False, False)
    root.configure(bg="white")
    pane = tk.Frame(root, bg="white", padx=28, pady=24)
    pane.pack(fill="both")
    def line(text, size=10, bold=False):
        label = tk.Label(pane, text=text, bg="white", fg="#192639", font=("Segoe UI", size, "bold" if bold else "normal"),
                         justify="left", anchor="w", wraplength=460)
        label.pack(fill="x", pady=4)
        return label
    line("LANES   /   " + VERSION, 9, True)
    target=INSTALL_DIR/"Lanes.exe"
    updating=target.is_file()
    title = line("Update Lanes" if updating else "Install Lanes", 20, True)
    body = line("Manage performance, explore your PC and queue apps. Setup installs Lanes for your Windows account and adds it to the Start menu.")
    line(str(INSTALL_DIR), 9)
    desktop = tk.BooleanVar(value=not updating or desktop_link().exists())
    choice = tk.Checkbutton(pane, text="Create a desktop shortcut", variable=desktop, bg="white", font=("Segoe UI",10))
    choice.pack(anchor="w", pady=10)
    status = line("Remove Lanes anytime from Settings > Apps > Installed apps.", 9)
    bar = ttk.Frame(root, padding=16)
    bar.pack(fill="x")
    def launch():
        import setup_files
        if setup_files.running(target):
            messagebox.showinfo("Update installed","The previous session is still open. Right-click Lanes in the Windows tray and choose Quit. Then click Open Lanes again.",parent=root)
            return
        try:
            subprocess.Popen([str(INSTALL_DIR / "Lanes.exe")], cwd=INSTALL_DIR,
                             env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT":"1"})
            root.destroy()
        except OSError as e:
            messagebox.showerror("Lanes", str(e))
    def begin():
        if not getattr(sys,"frozen",False):
            return messagebox.showerror("Lanes", "Build the Windows installer first.")
        if not _webview2():
            return messagebox.showerror("Lanes", "Install Microsoft Edge WebView2 Runtime and try again.")
        import setup_files,time
        if target.is_file():
            if not messagebox.askyesno("Update Lanes","Close Lanes and update it? Active modes will end. Saved settings will stay in place.",parent=root):
                return
        action.configure(state="disabled")
        choice.configure(state="disabled")
        started=time.monotonic()
        sent=False
        def wait_for_exit():
            nonlocal sent
            pids=setup_files.running(target)
            if not pids:
                return finish_install()
            elapsed=time.monotonic()-started
            if not sent:
                sent=setup_files.request_quit(target,pids)
            title.configure(text="Waiting for Lanes to close")
            if sent and elapsed<12:
                body.configure(text="Lanes is closing and restoring your settings. Setup will continue automatically when its processes exit.")
            else:
                body.configure(text="Right-click the Lanes icon in the Windows system tray and choose Quit. Close separate Lanes tools too.")
            status.configure(text="Setup will continue automatically. You can cancel before file replacement.")
            if elapsed>=120:
                title.configure(text="Lanes is still running")
                status.configure(text="No files were replaced. Quit Lanes and click Retry.")
                action.configure(text="Retry",state="normal")
                choice.configure(state="normal")
                return
            root.after(650,wait_for_exit)
        wait_for_exit()
    def finish_install():
        title.configure(text="Updating Lanes" if updating else "Installing Lanes")
        body.configure(text="Preparing verified files for your Windows account.")
        status.configure(text="Copying Lanes and creating shortcuts…")
        root.update_idletasks()
        try:
            install(desktop.get())
        except (OSError, subprocess.SubprocessError) as e:
            title.configure(text="Setup needs attention")
            choice.configure(state="normal")
            status.configure(text="Resolve the issue below, then click Retry.")
            action.configure(text="Retry",state="normal")
            return messagebox.showerror("Lanes Setup", str(e))
        choice.destroy()
        title.configure(text="Lanes is installed")
        body.configure(text="Find Lanes in Start. To keep it on the taskbar, right-click Lanes in Start and choose Pin to taskbar under More.")
        import setup_files
        if setup_files.running(target):
            title.configure(text="Update installed")
            body.configure(text="Your existing session is still running. The new version is installed and will start the next time you open Lanes.")
            status.configure(text="To switch now, right-click Lanes in the system tray and choose Quit. Then select Open Lanes.")
        else:
            status.configure(text="You can open Lanes now or close setup.")
        action.configure(text="Open Lanes", command=launch, state="normal")
        cancel.configure(text="Finish")
    action = ttk.Button(bar, text="Update" if updating else "Install", command=begin)
    action.pack(side="right")
    def preflight():
        try:
            subprocess.Popen([sys.executable,"--pc-check"],cwd=os.environ["SystemRoot"],
                             env={**os.environ,"PYINSTALLER_RESET_ENVIRONMENT":"1"})
        except OSError as exc:
            messagebox.showerror("Lanes PC check",str(exc))
    ttk.Button(bar,text="Check this PC",command=preflight).pack(side="left")
    cancel = ttk.Button(bar, text="Cancel", command=root.destroy)
    cancel.pack(side="right", padx=8)
    root.mainloop()


def install(desktop=True):
    """Copy to the per-user Programs folder, shortcuts, an entry in Settings > Apps (per user: no admin prompt)."""
    import setup_files
    exe=INSTALL_DIR/"Lanes.exe"
    if exe.exists():
        import winreg,re
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,UNINSTALL_KEY) as key:
                installed_version=winreg.QueryValueEx(key,"DisplayVersion")[0]
        except OSError:
            installed_version=""
        def version_parts(v):
            return tuple(map(int,v.split("."))) if isinstance(v,str) and re.fullmatch(r"\d+\.\d+\.\d+",v) else ()
        if version_parts(VERSION) and version_parts(installed_version)>version_parts(VERSION):
            raise OSError("A newer version of Lanes is already installed. Use the newest installer.")
    payload={exe:Path(sys.executable)}
    pm=HERE/"tools"/"PresentMon.exe"
    if pm.is_file():
        payload[INSTALL_DIR/"tools"/"PresentMon.exe"]=pm
    links=[LINKS[0]]+([desktop_link()] if desktop else [])
    values={"DisplayName":"Lanes","DisplayVersion":VERSION,"Publisher":"Lanes",
            "DisplayIcon":f"{exe},0","InstallLocation":str(INSTALL_DIR),
            "URLInfoAbout":f"https://github.com/{updater.REPO}",
            "UninstallString":f'"{exe}" --uninstall',"NoModify":1,"NoRepair":1,
            "EstimatedSize":sum(f.stat().st_size for f in payload.values())//1024}
    setup_files.commit(payload,links,lambda lnk:make_shortcut(lnk,target=exe),UNINSTALL_KEY,values,probe=getattr(sys,"frozen",False))
    return exe


def uninstall():
    """Settings > Apps > Lanes > Uninstall: undo everything install() and Lanes made."""
    import winreg
    st = lanes.load(lanes.STATE, {})
    if st.get("daemon_pid") and st["daemon_pid"] != os.getpid() and lanes._lanes_alive(st["daemon_pid"], st):
        return msgbox("Lanes is running. Quit it first (tray icon > Quit), then uninstall again.")
    if not msgbox("Remove Lanes, its shortcuts and its admin task?", yesno=True):
        return
    keep = msgbox("Keep your modes, mouse curves, settings and history, in case you install Lanes again?", yesno=True)
    if keep and store.DB.exists():
        store.checkpoint()  # the database already lives in ~/.lanes, which stays
    tweaks.remove_admin()
    if tweaks.admin_ready(fresh=True):
        msgbox("The admin helper is still installed, because the Windows prompt wasn't accepted.\n\n"
               "To remove it later: open Task Scheduler and delete the task \"Lanes Admin\", then delete the folder "
               "\"Lanes Admin\" in Program Files. The rest of Lanes is removed now.")
    for lnk in set(LINKS + [desktop_link(), STARTUP_LNK]):
        lnk.unlink(missing_ok=True)
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
    except OSError:
        pass
    subprocess.Popen(_remove_cmd(_uninstall_dirs(keep)), creationflags=NOWIN,
                     cwd=os.environ.get("SystemRoot", "C:\\Windows"))


def _uninstall_dirs(keep):
    """Folders uninstall deletes: the install folder, and the settings folder unless kept. The settings folder
    only when it is Lanes' own (~/.lanes): LANES_HOME can point anywhere, and that is never deleted."""
    gone = [str(INSTALL_DIR)]
    try:
        own = lanes.HOME.resolve() == (Path.home() / ".lanes").resolve()
    except OSError:
        own = False
    if not keep and own:
        gone.append(str(lanes.HOME))
    return gone


def _remove_cmd(dirs):
    """This exe can't delete itself while running: a hidden cmd tries once a second for half a minute, until the
    folders are gone. (ping is the wait: timeout needs a console and fails at once without one.)"""
    rm = " & ".join(f'rmdir /s /q "{d}" 2>nul' for d in dirs)
    gone = " ".join(f'if not exist "{d}"' for d in dirs)
    return f'cmd /c for /l %i in (1,1,30) do @(ping -n 2 127.0.0.1 >nul & {rm} & {gone} exit)'


# --- the page's view of Lanes -----------------------------------------------------
def gb(v):
    return "<0.1 GB" if v < 0.1 else f"{v:.1f} GB"


def hhmm(t):
    return time.strftime("%H:%M", time.localtime(t))


def optimized(state, on):
    """Before/after rows for the running mode, else the last run with what came back."""
    sess = state.get("session") if on else None
    rec, live = (sess, True) if sess else (state.get("last"), False)
    rows, head = [], None
    add = lambda app, change, before, after: rows.append(
        {"app": app, "change": change, "before": before, "after": after, "live": live})
    if rec:
        for r in rec.get("paused", {}).values():
            add(r["name"], "Paused", f"Running · {gb(r['before_gb'])}",
                f"Frozen · {gb(r.get('now_gb', 0))}" if live else "Resumed")
        for name in rec.get("boosted", {}).values():
            add(name, "CPU priority", "Normal", "Above normal" if live else "Normal")
        if rec.get("freed"):
            add("Background apps", "RAM trimmed", f"{rec['ram_before']:.1f} GB free",
                f"+{rec['freed']:.1f} GB freed" if live else "Reloads as needed")
        calmed = {}
        for name in rec.get("calmed", {}).values():  # one row per program, not per process
            calmed[name] = calmed.get(name, 0) + 1
        for name, n in calmed.items():
            add(name + (f" ({n} processes)" if n > 1 else ""), "Calmed CPU hog", "Normal",
                "Below normal" if live else "Normal")
        if rec.get("ram_plenty"):
            add("RAM", "Left alone", "Plenty free", "Trimming wouldn't help")
        if rec.get("mouse"):
            add("Mouse", "Lanes Mouse", "Everyday curve", f"{rec['profile']} curve" if live else "Everyday curve")
        tw = rec.get("tweaks") or {}
        if tw.get("power"):
            add("Power plan", "Switched", tw["power"]["old_name"],
                tw["power"]["new_name"] if live else tw["power"]["old_name"])
        if tw.get("dnd"):
            add("Notifications", "Do Not Disturb", "On", "Silenced" if live else "On")
        up = tw.get("updates")
        if up and up.get("stopped"):
            add("Windows Update", "Paused", "Running", "Paused" if live else "Running")
        elif up and up.get("why"):
            rows.append({"app": "Windows Update", "change": "Not paused", "before": "Running",
                         "after": up["why"].capitalize(), "live": live, "note": True})
        net = tw.get("net")
        if net and net.get("apps"):
            add("Uploads", "Capped", "Unlimited", f"{net['mbps']:g} Mbps each · {len(net['apps'])} apps" if live else "Unlimited")
        elif net and net.get("why"):
            rows.append({"app": "Uploads", "change": "Not capped", "before": "Unlimited",
                         "after": net["why"].capitalize(), "live": live, "note": True})
        st = tw.get("standby", {})
        if st.get("ok") or rec.get("purges"):
            n = (1 if st.get("ok") else 0) + rec.get("purges", 0)
            add("Cached memory", "Cleared", f"{n}×", f"+{st.get('freed_gb', 0):.1f} GB free" if live else "Refills as needed")
        f = (tweaks.fps_live() if rec.get("measuring") else None) if live else rec.get("fps")
        head = {"profile": rec["profile"], "game": rec.get("game"), "live": live, "start": hhmm(rec["start"]),
                "not_restored": [] if live else [str(x) for x in (rec.get("not_restored") or [])][:6],
                "end": None if live else hhmm(rec["end"]),
                "mins": None if live else max(1, round((rec["end"] - rec["start"]) / 60)),
                "peak": None if live else rec.get("peak"), "fps": f,
                "heat": {k: v for k, v in (rec.get("heat") or {}).items() if not k.startswith("_")}}
    vib = state.get("vibrance") if on else None
    if vib and vib.get("level") != vib.get("desktop"):
        rows.append({"app": vib.get("app") or "App in front", "change": "Vibrance", "live": True,
                     "before": f"{vibrance.percent(vib['desktop'])}%", "after": f"{vibrance.percent(vib['level'])}%"})
    return {"head": head, "rows": rows}


def frame_seconds(fp):
    """Use elapsed frame time where available. Older summaries rounded to seconds."""
    ms = fp.get("duration_ms")
    if type(ms) in (int, float) and 0 < ms < 5_000 * fp.get("frames", 0):
        return ms / 1000
    return fp.get("seconds") or 0


def smoothness():
    """Per game and mode: frame-weighted averages of every measured session, plus Gaming-vs-Baseline verdicts."""
    groups = {}
    for r in store.sessions():
        fp = r.get("fps")
        if fp and fp.get("frames"):
            groups.setdefault((fp["game"], r["profile"]), []).append(fp)
    agg = {}
    for key, runs in groups.items():
        frames = sum(x["frames"] for x in runs)
        secs = sum(frame_seconds(x) for x in runs) or 1
        w = lambda k: sum(x[k] * x["frames"] for x in runs) / frames
        agg[key] = {"avg": frames / secs, "low1": w("low1"), "low01": w("low01"), "secs": secs, "n": len(runs)}
    rows = [{"game": g, "mode": m, **a} for (g, m), a in sorted(agg.items())]
    verdicts = []
    for game in sorted({g for g, _ in agg}):
        on, off = agg.get((game, "Gaming")), agg.get((game, "Baseline"))
        if on and off:
            v = {"game": game, "ready": min(on["secs"], off["secs"]) >= 300}
            if v["ready"]:
                v.update(low1=on["low1"] / off["low1"] - 1, avg=on["avg"] / off["avg"] - 1,
                         base=off["low1"], gaming=on["low1"])
            verdicts.append(v)
    need = ("PresentMon is missing from Lanes' tools folder" if not tweaks.presentmon() else
            "admin" if not tweaks.admin_ready() else None)
    return {"rows": rows, "verdicts": verdicts, "need": need}


CRASH_LOG = lanes.HOME / "crash.log"


def log_crash(where, text):
    """Anything that breaks goes to ~/.lanes/crash.log instead of vanishing (or killing the window)."""
    try:
        lanes.HOME.mkdir(parents=True, exist_ok=True)
        if CRASH_LOG.exists() and CRASH_LOG.stat().st_size > 512 * 1024:  # keep the newest quarter megabyte
            keep = CRASH_LOG.read_bytes()[-256 * 1024:]
            CRASH_LOG.write_bytes(keep[keep.find(b"\n--- ") + 1:])
            try:
                store.put("crash_seen", 0)  # the size it was measured against is gone
            except Exception:
                pass
        with open(CRASH_LOG, "a", encoding="utf-8") as f:
            f.write(f"--- {time.strftime('%Y-%m-%d %H:%M:%S')} {VERSION} {where}\n{text}\n")
    except OSError:
        pass


def scrub(text):
    """Take the user's own details out of text that may be shared: their Windows user name and folder, the PC
    name, email addresses."""
    import re
    home = str(Path.home())
    for v in sorted({home, home.replace("\\", "/"), os.environ.get("USERPROFILE", "")}, key=len, reverse=True):
        if v:
            text = re.sub(re.escape(v), "%USERPROFILE%", text, flags=re.I)
    for v in (os.environ.get("USERNAME", ""), os.environ.get("COMPUTERNAME", "")):
        if len(v) >= 3:
            text = re.sub(r"(?<![A-Za-z0-9])" + re.escape(v) + r"(?![A-Za-z0-9])", "<name>", text, flags=re.I)
    # folders outside Windows' own say what the user keeps where (project and client names): only the drive and
    # the file name stay
    keep = tuple(os.environ.get(v, "").lower() for v in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData")
                 if os.environ.get(v))

    def short(m):
        p = m.group(1)
        if p.lower().replace("/", "\\").startswith(keep) or p.count("\\") + p.count("/") < 2:
            return m.group(0)
        return m.group(0).replace(p, p[:3] + "...\\" + re.split(r"[\\/]", p.rstrip("\\/"))[-1])
    text = re.sub(r'"([A-Za-z]:[\\/][^"\r\n]+)"', short, text)
    text = re.sub(r"(?<![A-Za-z%\"])([A-Za-z]:[\\/][^\s\"'<>|]+)", short, text)
    return re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "<email>", text)


def install_crash_log():
    import traceback
    sys.excepthook = lambda t, e, tb: log_crash("main", "".join(traceback.format_exception(t, e, tb)))
    threading.excepthook = lambda a: log_crash(f"thread {a.thread.name if a.thread else '?'}",
                                               "".join(traceback.format_exception(a.exc_type, a.exc_value,
                                                                                  a.exc_traceback)))


def _look_hook(old, new):
    """The mode that is on changed: its monitor look goes on, or the earlier looks come back."""
    r = modelook.switch(old, new)
    if r:
        lanes.log(f"look {old} -> {new}: {r}")


class Api(controls.Controls):
    """Everything the page can ask for. pywebview runs each call on its own thread and returns a promise."""

    def __init__(self):
        self._thread, self._manual, self._window = None, set(), None
        self._pdf_lock = threading.Lock()
        self._replay_lock = threading.Lock()
        self._replay_until = 0
        self._replay_epoch = object()
        self._pdf_auth = threading.Lock()
        self._pdf_pending = None
        self._dictation_service = None
        self._write_lock = threading.Lock()
        self._write_request = None
        self._write_cancelling = None
        self._write_busy = False
        self._write_epoch = object()
        self._write_source = None
        self._recording_pending = None
        self._write_until = 0
        self._write_recent = deque(maxlen=128)
        self._plug=power_policy.PlugSwitch()
        self._activation_lock=threading.RLock()
        self._rules210 = rules210.Rules(self._activation_lock)
        self._studio220 = studio220.Studio(self._activation_lock)
        self._keep_picker_lock = threading.Lock()
        self._backup_schedule = backup_schedule.BackupSchedule(store.DB)
        self._alerts220 = alerts220.Centre()
        self._performance_lock = threading.Lock()
        self._drive_lock = threading.Lock()
        self._drive_at, self._drive_level, self._drive_reading = 0.0, None, False
        self._drive_alerts = None
        self._drive_alert_due = float("-inf")
        self._update, self._update_msg = None, None

    # -- engine ---------------------------------------------------------------
    def running(self):
        return self._thread is not None and self._thread.is_alive()

    def start_stop(self):
        with self._activation_lock:
            if not self.running():
                lanes.STOP.clear()
                self._thread = threading.Thread(target=self._daemon, daemon=True)
                self._thread.start()
                return self.running()
            stopping = self._thread
            held = set(lanes.JOBS_HELD)  # jobs paused by hand leave the list with the engine, so nobody could resume them
            if held:
                lanes.job_hold(held - set(lanes.resume(held)), False)
            self._manual.clear()
            lanes.STOP.set()
        stopping.join(timeout=8)
        return self.running()

    @staticmethod
    def _startup_mouse():
        import mode_devices
        mode_devices.arm_pending()
        if store.get("mouse_dpi") and not store.get("desktop_mouse_restore") and not store.get("slot_restore"):
            # Finish the baseline write before an activity can capture it.
            try:
                lanes.mouse_guard.check()
                mousedpi.set_dpi(store.get("mouse_dpi"))
            except Exception as exc:
                lanes.log(f"Everyday DPI: {exc!r}")

    def _startup_services(self):
        if not getattr(self, "_rate_recovered", False):
            self._rate_recovered = True
            try:
                native_tray.RATE.recover()  # a rate being tried when the last Lanes ended
            except Exception as e:
                log_crash("refresh rate", repr(e))
        finder.busy[0] = fetch.busy[0] = shots.busy[0] = in_game
        recorder.done[0] = recorded
        fetch.power[0], fetch.warn[0] = power_down, downloads_ended
        if store.get("cli"):
            threading.Thread(target=cli_switch, daemon=True, name="command line").start()
        if store.get("browser_link"):
            threading.Thread(target=browser_switch, daemon=True, name="browser button").start()
        fetch.road[0], torrents.ROAD[0], proxies.changed[:] = proxies.env, proxies.for_torrents, [torrents._WAKE.set]
        if why := proxies.start():
            lanes.log(why)
        fetch.start()
        torrents.start()
        threading.Thread(target=AI.switch, daemon=True, name="ai apps").start()
        if (store.get("phone") or {}).get("on"):
            phone.start(*self._phone)
        temps.start()  # a temperature reading every minute while Lanes runs, for the PC tab's history
        import mode_devices
        self._startup_mouse()
        import mode_eq
        import mouse_prog
        if mode_eq.switch not in lanes.MODE_HOOKS:
            lanes.MODE_HOOKS.append(mode_eq.switch)
        if mode_devices.switch not in lanes.MODE_HOOKS:
            lanes.MODE_HOOKS.append(mode_devices.switch)
        import window_layouts
        if window_layouts.switch not in lanes.MODE_HOOKS:
            lanes.MODE_HOOKS.append(window_layouts.switch)
        if sound_modes.switch not in lanes.MODE_HOOKS:
            lanes.MODE_HOOKS.append(sound_modes.switch)
        if mouse_prog.apply_mode_rgb not in lanes.MODE_HOOKS:
            lanes.MODE_HOOKS.append(mouse_prog.apply_mode_rgb)
        if _look_hook not in lanes.MODE_HOOKS:
            lanes.MODE_HOOKS.append(_look_hook)

    def _daemon(self):
        try:
            lanes.daemon(app_rules=self._rules210, studio_rules=self._studio220, startup=self._startup_services)
        except SystemExit:  # another Lanes is already running
            msgbox("Lanes is already open. Look for its icon by the clock.")
            os._exit(0)
        finally:
            self._rules210.clear()
            self._studio220.mode_changed()
            self._studio220.clear()

    @store.one()
    def state(self):
        on = self.running()
        st = lanes.load(lanes.STATE, {})
        vm = psutil.virtual_memory()
        g = hw.gpu()
        profs = lanes.profiles()
        looks = modelook.all_()
        armed = lanes.ACTIVE
        live = bool(on and st.get("profile"))
        running = st.get("running", []) if on else []
        queued = sorted(lanes.queue_read(), key=lambda j: j["created"])
        game_paused = set(st.get("paused", []))
        jobs = [{"id": j["id"], "kind": j["kind"], "cmd": " ".join(j["cmd"]), "heavy": j["heavy"], "running": True,
                 "ram": f"{j.get('rss_gb', 0):.1f} GB",
                 "state": "Paused by mode" if j["pid"] in game_paused else "Paused" if j["id"] in self._manual
                 else "Running"} for j in running]
        jobs += [{"id": j["id"], "kind": j["kind"], "cmd": " ".join(j["cmd"]), "heavy": j["heavy"], "running": False,
                  "ram": "—", "state": ("Waiting · "+str(j["video_gb"])+" GB VRAM minimum"+(" · "+j["adapter"] if j.get("adapter") else "") if j.get("video_gb") else "Waiting")} for j in queued]
        return {
            "prior_home": getattr(self, "_prior_home", False),
            "version": VERSION, "running": on, "armed": armed, "live": live,
            "since": (st.get("session") or {}).get("start") if live else None,
            "status": "on" if live else "waiting" if armed and on else "stopped" if armed else "off",
            "modes": [{"name": n, "custom":bool(p.get("custom_tile")) and n not in lanes.DEFAULT_PROFILES, "desc": p.get("desc", ""), "icon": ICONS.get(n, "spark"), "look": looks.get(n) if n else None,
                       "auto": bool(p.get("trigger") or p.get("auto_games"))} for n, p in profs.items()],
            "kpi": {"cpu": hw.cpu(), "threads": psutil.cpu_count(), "ram": vm.percent,
                    "ram_free": vm.available / lanes.GB, "ram_total": vm.total / lanes.GB, "reserve": lanes.base_reserve(vm.total),
                    "gpu": g, "paused": len(st.get("paused", [])) if on else 0,
                    "fps": tweaks.fps_live() if live else None},
            "optimized": optimized(st, on),
            "jobs": jobs, "admin": tweaks.admin_ready(), "boot": STARTUP_LNK.exists(),
            "focus": lanes.FOCUS.is_set(), "update": self._update, "update_msg": self._update_msg, "admin_old": tweaks.admin_old(),
            "quick_bound": action_keys.SEARCH_BOUND, "admin_can": tweaks.can_admin(), "hotkeys_off": HOTKEYS_OFF, "shift_keys":HOTKEYS_SHIFT,
            "theme": lanes.load(UI_PREFS, {}).get("theme", "auto"),
            "heat": hw.heat(g or {}), "pomo": pomo_state(), "vram": hw.vram_pressure(g or {}),
        }

    # -- modes ------------------------------------------------------------------
    def performance220_release(self):
        try:
            return performance220.release_early()
        except (OSError, sqlite3.Error):
            return False

    def performance220_set_release(self, enabled):
        try:
            with self._performance_lock:
                enabled = performance220.set_release_early(enabled)
                page = getattr(self, "_page", None)
                if page is not None:
                    page.release_early = enabled
                return enabled
        except ValueError as exc:
            return {"error": str(exc)}
        except (OSError, sqlite3.Error):
            return {"error": "Could not save the setting."}

    def rules210_state(self):
        state = self._rules210.state(lanes.profiles())
        state["running"] = self.running() and not lanes.STOP.is_set()
        state["manual"] = bool(lanes.ACTIVE)
        return state

    def rules210_save(self, exe, mode, enabled, previous=None):
        try:
            self._rules210.save(lanes.profiles(), exe, mode, enabled, previous)
        except ValueError as exc:
            return {"error": str(exc)}
        return self.rules210_state()

    def rules210_remove(self, exe):
        try:
            self._rules210.remove(exe)
        except ValueError as exc:
            return {"error": str(exc)}
        return self.rules210_state()

    def studio220_state(self):
        profiles = lanes.profiles()
        state = self._studio220.state(profiles)
        state["legacy"] = self._rules210.state(profiles)["rules"]
        state["running"] = self.running() and not lanes.STOP.is_set()
        state["manual"] = bool(lanes.ACTIVE)
        return state

    def studio220_save(self, rule, ident=None, revision=None):
        try:
            self._studio220.save(lanes.profiles(), rule, ident, revision)
        except ValueError as exc:
            return {"error": str(exc)}
        return self.studio220_state()

    def studio220_remove(self, ident, revision):
        try:
            self._studio220.remove(ident, revision)
        except ValueError as exc:
            return {"error": str(exc)}
        return self.studio220_state()

    def studio220_extend(self, exe, mode, enabled):
        try:
            self._studio220.extend(self._rules210, exe, mode, enabled)
        except ValueError as exc:
            return {"error": str(exc)}
        return self.studio220_state()

    def activate(self, name):
        with self._activation_lock:
            if name and (not isinstance(name, str) or name not in lanes.profiles()):
                return lanes.ACTIVE  # that mode is gone: what is on stays on
            self._plug.owned=False
            self._studio220.clear()
            lanes.ACTIVE = name or None
            if lanes.ACTIVE and not self.running():
                self.start_stop()
            tray_refresh()
            return lanes.ACTIVE

    def _power_tick(self,status):
        with self._activation_lock:
            if QUITTING[0]:
                return
            enabled=store.get("unplug_saver") is True
            action=self._plug.observe(enabled,status.get("plugged") if status else None,
                                      self.running(),lanes.ACTIVE)
            if action=="start" and "Battery Saver" in lanes.profiles():
                lanes.ACTIVE="Battery Saver"
                tray_refresh()
            elif action=="stop":
                lanes.ACTIVE=None
                tray_refresh()

    def toggle(self, name):
        """The page's Activate/Deactivate button: decided on Lanes' real state, not the page's last poll."""
        with self._activation_lock:
            return self.activate(None if lanes.ACTIVE else name)

    def key_actions(self):
        return action_keys.state()

    def side_action(self,slot):
        if type(slot) is int and slot in action_keys.SIDE and slot in action_keys.BOUND and self._editor_visible():
            ACTIONS.put(("side_sequence",slot))
            return True
        return False

    def key_assign(self,slot,steps):
        return action_keys.save(slot,steps)

    def focus_toggle(self):
        """Focus tab button: Focus off if it's the mode now, else switch to Focus."""
        return self.activate(None if lanes.ACTIVE == "Focus" else "Focus")

    def ram_keep(self):
        return ramkeep.settings()

    def ram_keep_set(self, on=None, pct=None, skip=None):
        return ramkeep.save(on, pct, skip)

    def free_ram(self):
        return round(lanes.free_ram(), 1)

    def hogs(self):
        """Background apps by CPU and GPU use, for the Free CPU & GPU panel."""
        return lanes.hogs()

    def apps(self):
        """Every running program that is safe to close, for the panel's All apps view."""
        return lanes.apps()

    def home_memory(self):
        return lanes.apps(home_memory=True)

    # -- "right now" chips by the tabs ---------------------------------------------------
    _MOUSE_NOW = [0.0, None, False]  # when read, label, a read is running

    def _mouse_label(self):
        """What the mouse curve is now, read from Raw Accel at most every 30 s, in the background."""
        t, label, running = self._MOUSE_NOW
        if lanes.ra_dir() and not running and time.monotonic() - t > 30:
            self._MOUSE_NOW[2] = True

            def read():
                try:
                    s = mousecurve.from_cfg(json.loads(lanes.ra("read")))
                    self._MOUSE_NOW[1] = self._spec_label(s)
                except Exception:
                    pass
                finally:
                    self._MOUSE_NOW[0], self._MOUSE_NOW[2] = time.monotonic(), False
            threading.Thread(target=read, daemon=True).start()
        return label

    @staticmethod
    def _spec_label(s):
        for name, c in mousecurve.saved().items():  # a saved curve that matches is called by its name
            if c.get("kind") == s.get("kind") and c.get("mode") == s.get("mode") and c.get("points") == s.get("points") \
                    and abs(c.get("sens", 0) - s.get("sens", 0)) < 1e-6 and c.get("params") == s.get("params"):
                return name
        base = "Drawn curve" if s["kind"] == "drawn" else mousecurve.MODES.get(s.get("mode"), ("Off",))[0]
        return f"{base} ×{s['sens']:.2f}".rstrip("0").rstrip(".")

    def _drives_level(self, alert_only=False):
        """Windows' health of every drive with the last detailed readings, read in the background every 30 min."""
        with self._drive_lock:
            val = self._drive_level
            if alert_only and self._drive_alerts is None:
                return val
            due = self._drive_alert_due if alert_only else self._drive_at + disks.ALERT_INTERVAL
            if self._drive_reading or time.monotonic() < due:
                return val
            self._drive_reading = True
            alerts = self._drive_alerts

        def read():
            # A Home reading can still refresh the chip during a mode. Keep alerts due
            # until an eligible reading, without polling the chip on every UI refresh.
            delay = disks.ALERT_RETRY
            try:
                if alert_only:
                    with self._drive_lock:
                        if alerts is not self._drive_alerts or QUITTING[0] or lanes.ACTIVE or not TRAY:
                            delay = 0
                            return
                        # Serialize process creation with disable, never the query itself.
                        process = disks.start_probe()
                    ds = disks.drives(process)
                else:
                    ds = disks.drives()
                with self._drive_lock:
                    if alerts is not None and alerts is self._drive_alerts:
                        if QUITTING[0] or lanes.ACTIVE or not TRAY:
                            delay = 0
                        else:
                            delay = disks.ALERT_INTERVAL if alerts.observe(ds, notify) else 0
                last = store.get("disk_last") or {}
                lv = [disks.judge(d, last.get(d["id"]))[0] for d in ds]
                order = {"good": 0, "watch": 1, "bad": 2}
                self._drive_level = {"level": max(lv, key=order.get) if lv else None, "n": len(lv),
                                     "bad": sum(1 for x in lv if x != "good")}
            except Exception:
                pass
            finally:
                with self._drive_lock:
                    self._drive_at = time.monotonic()
                    if alerts is self._drive_alerts:
                        self._drive_alert_due = self._drive_at + delay
                    self._drive_reading = False

        try:
            threading.Thread(target=read, daemon=True).start()
        except RuntimeError:
            with self._drive_lock:
                self._drive_reading = False
        return val

    def _drive_alert_tick(self):
        if self._drive_alerts is not None and TRAY and not lanes.ACTIVE and not QUITTING[0]:
            self._drives_level(alert_only=True)

    _faceit_seen = -99.0, False

    @store.one()
    def now(self, chips_visible=True, mouse_visible=True):
        """Home status and search choices, plus chip-only readings when All tools is visible."""
        # Status does not need to initialize a driver or save the initial
        # saturation. The vibrance editor and engine still do that on use.
        cfg = lanes.load(lanes.VIBRANCE, {})
        if not isinstance(cfg, dict):
            cfg = {}
        try:
            front = lanes.front_name(lanes.foreground_pid())
        except Exception:
            front = ""
        games = {g.lower() for g in lanes.GAMES}
        for key in ("apps", "res"):
            if isinstance(cfg.get(key), dict):
                games.update(cfg[key])
        vn = lanes.VIB_NOW if isinstance(getattr(lanes, "VIB_NOW", None), dict) else None
        on = store.get("mon_look_on") if chips_visible is True else None
        looks = sorted(set((on or {}).values()))
        ra = chips_visible is True and bool(lanes.ra_dir())
        if time.monotonic() - self._faceit_seen[0] > 15:  # for the label only: every apply looks for itself
            self._faceit_seen = time.monotonic(), lanes.faceit_running()
        return {
            "game": front if front in games else None,
            "mouse": self._mouse_label() if ra and mouse_visible is True else None, "mouse_set": ra,
            "curves": sorted(mousecurve.saved()),
            "faceit": self._faceit_seen[1],
            "vib": {"on": bool(cfg.get("enabled")), "pct": vibrance.percent(vn["level"] if vn else cfg.get("windows", 0)),
                    "game": bool(vn)},
            "look": looks[0] if len(looks) == 1 else ("Mixed" if looks else None),
            "looks": list(monitors.LOOKS),
            "battery": battery.live(),
            "disk": self._sys_disk(),
            "drives": self._drives_level(),
            "net": self._net_total(),
            "up": round(time.time() - psutil.boot_time()),
            "loose": nextup.loose(), "later": nextup.later(),
        }

    def next_later(self, key):
        nextup.not_now(str(key))

    @staticmethod
    def _sys_disk():
        root = (os.environ.get("SystemDrive") or "C:") + "\\"
        try:
            u = psutil.disk_usage(root)
            return {"root": root[:2], "free": u.free, "total": u.total}
        except OSError:
            return None

    @staticmethod
    def _net_total():
        try:
            io = psutil.net_io_counters()
            return {"t": time.time(), "down": io.bytes_recv, "up": io.bytes_sent} if io else None
        except Exception:
            return None

    def now_curve(self, name):
        """Use a saved mouse curve from its chip."""
        c = mousecurve.saved().get(str(name))
        if not c:
            return "That curve isn't saved any more."
        err = self.mouse_set(c)
        if not err:
            self._MOUSE_NOW[:] = [time.monotonic(), str(name), False]
        return err

    def mode_looks(self):
        return {"looks": modelook.names(), "map": modelook.all_()}

    def mode_look(self, mode, look):
        """Give a mode a monitor look (None: leave the screens alone). If that mode is on now, it changes at once."""
        if mode not in lanes.profiles():
            return False
        modelook.put(mode, look or None)
        if lanes.ON_MODE[0] == mode:
            lanes.mode_changed(mode, mode)
        return True

    def now_look(self, name):
        """Put one look on every screen. {"ok": screens changed, "of": screens}."""
        done, ms = 0, monitors.list_monitors()
        for m in ms:
            try:
                done += bool(monitors.apply_look(m["id"], str(name)).get("ok"))
            except Exception:
                pass
        return {"ok": done, "of": len(ms)}

    # -- battery (read-only; laptops) ----------------------------------------------------
    def battery(self, fresh=False):
        """Windows' battery report in numbers. {"has": False} on a PC without a battery: the page hides the card."""
        return battery.report(bool(fresh))

    # -- drive health (read-only) ---------------------------------------------------------
    def _set_drive_alerts(self, enabled):
        self._drive_alerts = disks.HealthAlerts() if enabled else None
        if enabled:
            self._drive_alert_due = float("-inf")

    def _load_drive_alerts(self):
        with self._drive_lock:
            enabled = store.get("drive_health_alerts") is True
            if enabled != (self._drive_alerts is not None):
                self._set_drive_alerts(enabled)

    def disk_alerts(self, enabled=...):
        """Read or change the local opt-in without touching drive history or Windows settings."""
        if enabled is not ... and type(enabled) is not bool:
            raise ValueError("Choose whether drive health alerts are on.")
        with self._drive_lock:
            current = self._drive_alerts is not None
            if enabled is not ... and enabled != current:
                store.put("drive_health_alerts", enabled)
                self._set_drive_alerts(enabled)
                current = enabled
            return current

    def disk_health(self, fresh=False):
        """Each drive's health. The detailed readings need admin: read here when Lanes runs as admin, else asked of
        the admin task, at most every 6 hours unless the user asks again. The last reading is kept."""
        last = store.get("disk_last") or {}
        newest = max((v.get("t", 0) for v in last.values()), default=0)
        counters, why = None, None
        if fresh or time.time() - newest > 6 * 3600:
            try:
                if cleaner.is_admin():
                    counters = disks.counters_here()
                elif tweaks.admin_ready():
                    r = tweaks.admin("disk_health", wait=40)
                    if r and r.get("ok"):
                        counters = disks.clean_counters(r.get("counters"))
                    else:
                        why = "update" if r and r.get("why") == "unknown command" else "busy" if r is None else "failed"
                else:
                    why = "admin"
            except Exception:
                why = "failed"
            if counters:
                disks.remember(counters)
        try:
            ds = disks.report(counters, time.time())
        except Exception as e:
            return {"drives": [], "error": str(e)}
        return {"drives": ds, "why": why, "admin": tweaks.admin_ready(), "admin_can": tweaks.can_admin()}

    # -- storage map (read-only) ---------------------------------------------------------
    def storage_drives(self):
        import storage
        return {"drives": storage.drives(), "scans": storage.status()}

    def storage_scan(self, root):
        import storage
        try:
            return storage.start(str(root))
        except ValueError as e:
            return {"error": str(e)}

    def storage_status(self, root):
        import storage
        return storage.status(str(root))

    def storage_cancel(self, root):
        import storage
        return storage.cancel(str(root))

    def storage_view(self, root, parts=None):
        import storage
        return storage.view(str(root), [str(p) for p in (parts or [])])

    def storage_reveal(self, path):
        """Show a file or folder from the map in File Explorer."""
        import storage
        return storage.reveal(str(path))

    def storage_recycle(self, path):
        """Move one file or folder from the map to the Recycle Bin."""
        import storage
        return storage.recycle(str(path))

    # -- keep list, project junk, old installers, uninstall leftovers -----------------------
    def keep_list(self):
        return tobin.keep_list()

    def keep_add(self, path):
        return tobin.keep_add(path)

    def keep_pick_file(self):
        import webview
        if not self._keep_picker_lock.acquire(blocking=False):
            return "The file picker is already open."
        try:
            busy = "Wait for the current cleanup to finish before adding a file."
            with CLEAN_LOCK:
                if CLEAN["running"]:
                    return busy
            selected = self._window.create_file_dialog(webview.FileDialog.OPEN)
            if selected is None:
                return None
            if not isinstance(selected, (tuple, list)) or len(selected) > 1:
                return "Choose one file."
            if not selected:
                return None
            # A cleanup may have started while the native picker was open.
            # Its existing worker and elevated job already have their exclusions.
            with CLEAN_LOCK:
                return busy if CLEAN["running"] else tobin.keep_file(selected[0])
        finally:
            self._keep_picker_lock.release()

    def keep_remove(self, path):
        tobin.keep_remove(path)
        return tobin.keep_list()

    def junk_state(self):
        import junk
        return {"roots": junk.roots(), "projects": junk.status("projects"), "installers": junk.status("installers")}

    def junk_root(self, path, add=True):
        import junk
        return junk.add_root(path) if add else junk.remove_root(path) or ""

    def junk_start(self, kind):
        import junk
        try:
            return junk.start(str(kind))
        except ValueError as e:
            return {"error": str(e)}

    def junk_cancel(self, kind):
        import junk
        return junk.cancel(str(kind))

    def junk_recycle(self, kind, path):
        import junk
        return junk.recycle(str(kind), str(path))

    def junk_reveal(self, kind, path):
        import junk
        return junk.reveal(str(kind), str(path))

    def leftovers(self):
        import leftovers
        return leftovers.listing()

    def leftover_recycle(self, app_id):
        import leftovers
        return leftovers.recycle(str(app_id))

    def leftover_keep(self, app_id):
        import leftovers
        leftovers.forget(str(app_id))

    def leftover_open(self, app_id):
        import leftovers
        return leftovers.reveal(str(app_id))

    # -- search -------------------------------------------------------------------------
    def find_state(self):
        finder.update()  # at most every half hour
        return finder.state()

    def quick_apps(self):
        import quick_search
        return quick_search.apps()

    def quick_launch(self, token):
        import quick_search
        return quick_search.launch(token)

    def quick_files(self, text):
        if not isinstance(text, str) or not 2 <= len(text.strip()) <= 160:
            return []
        return [{"name": r["name"], "path": r["path"], "folder": r["folder"],
                 "reveal": finder.runs(r["path"])} for r in finder.search(text, limit=15)["items"]]

    def quick_hotkey(self, enabled):
        if enabled and _types_a_letter(ord("K")):
            raise ValueError("Your keyboard uses Ctrl+Alt+K for typing. Use Ctrl+K in Lanes.")
        return action_keys.save(action_keys.SEARCH_REQUEST, enabled)

    def find(self, q):
        return finder.search(str(q))

    def find_open(self, path):
        return finder.open_file(path)

    def find_reveal(self, path):
        return finder.reveal(path)

    def find_root(self, path, add=True):
        why = finder.add_root(path) if add else finder.remove_root(path) or ""
        if not why:
            finder.update(force=True)
        return why

    def find_pictures(self, on):
        finder.set_pictures(on)

    def find_update(self):
        finder.update(force=True)

    def find_clear(self):
        return finder.clear()

    # -- downloads ----------------------------------------------------------------------
    def dl_state(self):
        return fetch.state()

    def dl_live(self):
        return fetch.live()

    def dl_probe(self, url):
        return fetch.probe(url)

    def dl_add(self, url, kind, title="", fmt="", subs="", tags=True, at=0, auto=False, ref=""):
        return fetch.add(url, str(kind), title, str(fmt or ""), str(subs or ""), bool(tags), at if type(at) in (int, float) else 0, bool(auto), str(ref or ""))

    def dl_pause(self, job):
        return fetch.pause(job)

    def dl_resume(self, job):
        return fetch.resume(job)

    def dl_prefs(self, limit, game):
        return fetch.set_prefs(limit, game)

    def dl_helper(self, name):
        return dltools.get(str(name))

    def dl_cancel(self, job):
        return fetch.cancel(job)

    def dl_forget(self, job):
        fetch.forget(job)

    def dl_reveal(self, job):
        return fetch.reveal(job)

    def dl_watch(self, url):
        return fetch.watch(url)

    def dl_page(self, url):
        return fetch.page(url)

    def dl_check(self, job, text):
        return fetch.verify(job, text)

    def dl_relink(self, job, url):
        return fetch.relink(job, url)

    def dl_fresh_copy(self, job):
        return fetch.fresh_copy(job)

    def dl_after(self, what):
        return fetch.set_after(str(what or ""))

    def dl_stay_on(self):
        fetch.stay_on()

    def dl_folder(self, path):
        return fetch.set_folder(path)

    # -- files --------------------------------------------------------------------------
    def files_places(self):
        return {**filer.places(), "tabs": store.get("files_tabs") or []}

    def files_tabs(self, tabs):
        store.put("files_tabs", [[str(p) for p in t][:40] for t in tabs if isinstance(t, list)][:10])

    def files_look(self, path):
        return filer.look(path)

    def files_find(self, path, q):
        return filer.find(path, q)

    def files_picture(self, path):
        return filer.picture(path)

    def files_preview(self, path):
        import filekit
        r = filer.preview(path)
        if r.get("ext") == "zip" and not r.get("cloud") and not r.get("text"):
            r["text"] = filekit.peek(r["path"])
        return {**r, "convert": bool(not r.get("dir") and convert.kind_of(r.get("path", "")))}

    def files_open(self, path):
        return filer.open_path(path)

    def files_show(self, path):
        return filer.show(path)

    def files_new(self, folder, name):
        return filer.new_folder(folder, name)

    def files_rename(self, path, name):
        return filer.rename(path, name)

    def files_recycle(self, paths):
        return filer.recycle(paths)

    def files_clashes(self, paths, folder):
        return filer.clashes(paths, folder)

    def files_put(self, paths, folder, move, taken="both"):
        return filer.put(paths, folder, bool(move), str(taken))

    def files_job(self):
        return filer.job()

    def files_stop(self):
        filer.stop()

    def files_undo(self):
        return filer.undo()

    def files_rename_plan(self, paths, how, a="", b=""):
        import filekit
        return filekit.rename_plan(paths, str(how), a, b)

    def files_rename_many(self, paths, how, a="", b=""):
        import filekit
        return filekit.rename_many(paths, str(how), a, b)

    def files_zip(self, paths):
        import filekit
        return filekit.zip_up(paths)

    def clips_state(self, revision=None):
        import clipboard_history
        return clipboard_history.state(revision)

    def clips_enable(self, enabled):
        import clipboard_history
        return clipboard_history.enable(enabled)

    def clips_pin(self, item_id):
        import clipboard_history
        return clipboard_history.pin(item_id)

    def clips_copy(self, item_id):
        import clipboard_history
        return clipboard_history.copy(item_id)

    def clips_delete(self, item_id):
        import clipboard_history
        return clipboard_history.delete(item_id)

    def clips_clear(self):
        import clipboard_history
        return clipboard_history.clear()

    def workspace210_state(self):
        import workspace210
        return workspace210.state()

    def workspace210_pick(self, retained=()):
        import workspace210
        return workspace210.pick(lambda: self._open_exe("Choose a local executable"), retained)

    def workspace210_save(self, data):
        import workspace210
        return workspace210.save(data)

    def workspace210_remove(self, ident, revision):
        import workspace210
        return workspace210.remove(ident, revision)

    def workspace210_launch(self, ident, revision, layout_only=False):
        import workspace210
        return workspace210.launch(ident, revision, self.activate, layout_only)

    def workspace220_pick_folder(self, retained=()):
        import workspace220
        return workspace220.pick_folder(self.pick_folder, retained)

    def workspace220_restore(self, ident, revision, options):
        import workspace210
        if options is None:
            raise ValueError("Choose what to restore in Workspaces.")
        return workspace210.launch(ident, revision, self.activate, options=options)

    def layouts_state(self):
        import window_layouts
        return window_layouts.state()

    def layouts_save(self, data):
        import window_layouts
        return window_layouts.save(data)

    def layouts_apply(self, ident, use_main=False):
        import window_layouts
        return window_layouts.apply(ident, use_main)

    def layouts_undo(self):
        import window_layouts
        return window_layouts.undo()

    def layouts_remove(self, ident):
        import window_layouts
        return window_layouts.remove(ident)

    def viewer_list(self, path):
        import image_viewer
        return image_viewer.list_images(path)

    def viewer_read(self, path, thumbnail=False):
        import image_viewer
        return image_viewer.read_image(path, thumbnail)

    def toolbox_copy_generated(self, text):
        import clipboard_history
        return clipboard_history.copy_generated(text)

    def toolbox_pdf(self, action, options, encoded):
        import toolbox_pdf
        return toolbox_pdf.run(action, options, encoded)

    def pdf_compare_pick(self):
        import pdf_compare
        if not self._pdf_lock.acquire(blocking=False):
            return {"error": "Another PDF operation is in progress."}
        try:
            return pdf_compare.select(self._window, self._editor_visible)
        finally:
            self._pdf_lock.release()

    def pdf_editor(self, action, options, encoded):
        import pdf_editor
        import hashlib
        if action == "discard":
            with self._pdf_auth:
                if self._pdf_pending and isinstance(options, dict) and options.get("ticket") == self._pdf_pending[0]:
                    self._pdf_pending = None
            return {}
        if not self._pdf_lock.acquire(blocking=False):
            return {"error": "Finish the current PDF operation first."}
        try:
            if action in ("inspect", "fill"):
                with self._pdf_auth:
                    self._pdf_pending = None
            reply = pdf_editor.run(action, options, encoded)
            if action == "fill" and reply.get("data") and not reply.get("error"):
                import secrets
                reply["ticket"] = secrets.token_hex(16)
                digest = hashlib.sha256(reply["data"].encode("ascii")).digest()
                with self._pdf_auth:
                    self._pdf_pending = (reply["ticket"], digest)
            return reply
        finally:
            self._pdf_lock.release()

    def pdf_save_copy(self, encoded):
        """Only a current worker result and a native picker can authorize a copy."""
        import base64, hashlib, pdf_destination, pdf_editor, webview
        if not self._pdf_lock.acquire(blocking=False):
            return {"error": "Finish the current PDF operation first."}
        try:
            with self._pdf_auth:
                pending = self._pdf_pending
            if (not pending or not isinstance(encoded, str)
                    or len(encoded) > 4*((pdf_editor.LIMIT+2)//3) or not encoded.isascii()
                    or hashlib.sha256(encoded.encode("ascii")).digest() != pending[1]):
                return {"expired": True, "error": "This copy expired. Choose Save a copy to prepare it again."}
            if not self._editor_visible():
                return {"saved": False}
            chosen = self._window.create_file_dialog(webview.FileDialog.SAVE,
                save_filename="filled-copy.pdf", file_types=("PDF document (*.pdf)",))
            if not chosen or not self._editor_visible():
                return {"saved": False}
            path = chosen if isinstance(chosen, str) else chosen[0]
            raw = base64.b64decode(encoded, validate=True)
            with self._pdf_auth:
                if pending is not self._pdf_pending:
                    return {"expired": True, "error": "The draft was cleared."}
                pdf_destination.publish(path, raw)
                self._pdf_pending = None
            return {"saved": True}
        except FileExistsError:
            return {"error": "Choose a new .pdf filename. Lanes will not replace an existing file."}
        except ValueError:
            return {"error": "Choose a new .pdf file in a local folder without links."}
        except Exception:
            return {"error": "Could not save the PDF. Check permissions and available space."}
        finally:
            self._pdf_lock.release()

    def viewer_pick(self):
        import webview
        selected = self._window.create_file_dialog(webview.FileDialog.OPEN, file_types=(
            "Images (*.png;*.jpg;*.jpeg;*.gif;*.bmp;*.tif;*.tiff;*.webp)",))
        return selected[0] if selected else ""

    def power_pick(self):
        import webview
        files = self._window.create_file_dialog(webview.FileDialog.OPEN)
        return files[0] if files else ""

    def power_state(self):
        import file_power
        return file_power.state()

    def power_start(self, source, folder, hourly=False):
        import file_power
        return file_power.start(source, folder, hourly)

    def power_recover(self, source, folder):
        import file_power
        return file_power.recover(source, folder)

    def power_recover_stop(self):
        import file_power
        return file_power.stop_recovery()

    def power_pause(self):
        import file_power
        return file_power.pause()

    def power_lockers(self, path):
        import file_power
        return file_power.lockers(path)

    def archive_pick(self):
        import webview
        selected = self._window.create_file_dialog(webview.FileDialog.OPEN, file_types=(
            "7z and RAR archives (*.7z;*.rar;*.001;*.r00)", "All files (*.*)"))
        return selected[0] if selected else ""

    def archive_folder(self):
        return self.pick_folder() or ""

    def archive_scan(self, path):
        import archive_jobs
        return archive_jobs.scan(path)

    def archive_discard(self, ref):
        import archive_jobs
        archive_jobs.discard(ref)

    def archive_free(self, folder):
        import archive_jobs
        return archive_jobs.free(folder)

    def archive_add(self, ref, destination, indices):
        import archive_jobs
        return archive_jobs.add(ref, destination, indices)

    def archive_jobs(self):
        import archive_jobs
        return archive_jobs.jobs()

    def archive_cancel(self, job):
        import archive_jobs
        return archive_jobs.cancel(job)

    def files_unzip(self, path):
        import filekit
        return filekit.unzip(path)

    def files_join(self, paths):
        import filekit
        return filekit.join(paths)

    def files_pages(self, path, pages, each=False):
        import filekit
        return filekit.take(path, str(pages or ""), bool(each))

    def files_details(self, path):
        import filekit
        return filekit.details(path)

    def files_checksum(self, path):
        import filekit
        return filekit.checksum(path)

    def files_same(self, a, b):
        import filekit
        return filekit.same(a, b)

    def files_tag(self, paths, name, on):
        return filer.tag(paths, name, bool(on))

    def files_tagged(self, name):
        return filer.with_tag(str(name))

    def files_tag_edit(self, old, name="", colour=""):
        return filer.tag_edit(old, name, colour)

    def convert_state(self):
        return {**convert.state(), "helper": dict(dltools.STATE)}

    def convert_add(self, paths):
        return convert.add(paths)

    def convert_pick(self):
        import papers
        import webview
        ends = lambda s: ";".join("*." + e for e in sorted(s))
        r = self._window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=True, file_types=(
            f"Files Lanes converts ({ends(convert.PILLOW | convert.WINDOWS | convert.SOUND | convert.VIDEO | papers.WORDY | papers.SHEET | papers.SLIDES | {'pdf'})})", "All files (*.*)"))
        return convert.add(r) if r else ""

    def convert_to(self, i, to):
        convert.set_to(i, str(to))

    def convert_remove(self, i=None):
        convert.remove(i)

    def convert_option(self, name, value):
        return convert.set_option(str(name), value)

    def _conversion_service(self):
        import convert
        convert.busy[0] = in_game
        return convert

    def convert_start(self, crop=None, crop_ids=None):
        return self._conversion_service().start(crop, crop_ids)

    def convert_crop_frame(self, i, ms=0, tag=""):
        import media_crop
        if not self._editor_visible():
            return {"error": "Open Lanes to preview a crop."}
        self._conversion_service()
        return media_crop.preview(i, ms, tag)

    def convert_crop_start(self, i, tag, box):
        if not self._editor_visible():
            return "Open Lanes to start cropping."
        return self._conversion_service().start(media=(i, tag, box))

    def convert_stop(self):
        convert.stop()

    def convert_picture(self, i):
        p = convert.source(i)
        return filer.picture(p) if p else ""

    def convert_open(self, i, show=False):
        p = convert.result(i)
        return "That file isn't there any more." if not p else ("" if filer.show(p) else "It isn't there any more.") if show else filer.open_path(p)

    # -- apps -----------------------------------------------------------------------------
    def apps_list(self, fresh=False):
        """Installed apps and their updates. Not fresh: the last list if there is one, at once."""
        import apphub
        return apphub.installed(bool(fresh))

    def apps_good(self):
        import apphub
        return apphub.GOOD_FREE

    def apps_search(self, text):
        import apphub
        return apphub.search(text)

    def apps_details(self, i):
        import apphub
        return apphub.details(i)

    def apps_plan(self, action, ids):
        """What would happen, for the user to read first. Nothing changes until apps_run gets this same plan back."""
        import apphub
        return apphub.plan(action, ids)

    def apps_run(self, plan):
        import apphub
        if in_game():
            return {"ok": False, "error": "Wait until your game ends."}
        return apphub.run(plan)

    def apps_job(self):
        import apphub
        return apphub.job()

    def apps_stop(self):
        import apphub
        return apphub.stop()

    def apps_hold(self, i, on):
        import apphub
        return apphub.hold(i, on)

    def apps_skip(self, i, version):
        import apphub
        return apphub.skip(i, version)

    def apps_save(self):
        import apphub
        import webview
        r = self._window.create_file_dialog(webview.FileDialog.SAVE, save_filename="My apps.json", file_types=("List of apps (*.json)",))
        path = r if isinstance(r, str) else (r[0] if r else None)
        return apphub.save_list(path) if path else None

    def apps_open(self):
        import apphub
        import webview
        r = self._window.create_file_dialog(webview.FileDialog.OPEN, file_types=("List of apps (*.json)", "All files (*.*)"))
        return apphub.read_list(r[0]) if r else None

    # -- torrents -------------------------------------------------------------------------
    def torrents_state(self):
        game = fetch.prefs()["game"]
        return {"ready": torrents.ready(), "items": torrents.list(), "limits": torrents.limits(), "game": game, "held": game == "pause" and bool(in_game())}

    def torrents_get(self):
        return torrents.get()

    def torrents_agree(self):
        torrents.agree()

    def torrents_add(self, source):
        return torrents.add(source, fetch.folder())

    def torrents_pick(self):
        import webview
        r = self._window.create_file_dialog(webview.FileDialog.OPEN, file_types=("Torrent files (*.torrent)",))
        return r[0] if r else None

    def torrents_files(self, i):
        return torrents.files(i)

    def torrents_room(self, folder):
        return torrents.room(folder)

    def torrents_choose(self, i, files, folder):
        return torrents.choose(i, files, folder)

    def torrents_pause(self, i):
        return torrents.pause(i)

    def torrents_resume(self, i):
        return torrents.resume(i)

    def torrents_finish(self, i):
        return torrents.finish(i)

    def torrents_remove(self, i, with_files):
        return torrents.remove(i, with_files is True)

    def torrents_show(self, i):
        path = torrents.where(i)
        if not path:
            return "Those files aren't there any more."
        subprocess.Popen(f'explorer.exe /select,"{path}"')
        return ""

    def torrents_limit(self, name, value):
        return torrents.set_limits(**{str(name): value})

    def torrents_game(self, value):
        return fetch.set_prefs(fetch.prefs()["limit"], value)

    # -- ai apps --------------------------------------------------------------------------
    def ai_state(self):
        return {**AI.state(), "game": bool(in_game())}

    def ai_switch(self, on):
        return AI.switch(on is True)

    def ai_connect(self, app, name=""):
        return AI.connect(str(app), str(name))

    def ai_lane(self, app, action, level):
        return AI.lane(app, action, level)

    def ai_forget(self, app):
        return AI.forget(app)

    def ai_answer(self, i, yes):
        return AI.answer(i, yes)

    # -- proxies --------------------------------------------------------------------------
    def px_state(self):
        return proxies.state()

    def px_save(self, name, kind, address, user="", word="", i=""):
        return proxies.save(name, kind, address, user, word, i)

    def px_remove(self, i):
        return proxies.remove(i)

    def px_use(self, what, i):
        return proxies.choose(what, i)

    def px_test(self, i):
        return proxies.test(i)

    # -- phone ----------------------------------------------------------------------------
    @property
    def _phone(self):
        from types import SimpleNamespace

        def home_controls():
            try:
                volume, _ = sound_modes.output_levels()
            except Exception:
                volume = None
            return {"volume": volume}

        # Phone serves paired devices independently of the desktop document.
        # Only its authorized sound calls use these direct readers.
        remote = SimpleNamespace(state=self.state, activate=self.activate, dl_state=self.dl_state,
                                 dl_add=self.dl_add, dl_pause=self.dl_pause, dl_resume=self.dl_resume,
                                 home_volume=self.home_volume, home_controls=home_controls,
                                 playback=super().playback)
        return remote, in_game, phone_asks, fetch.folder

    def phone_state(self):
        return {**phone.state(), "folder": Path(fetch.folder()).name or fetch.folder()}

    def phone_switch(self, on):
        import phone
        phone.switch(on is True, *self._phone)

    def phone_slides(self, action, owner, grant="", layout=""):
        if action != "stop" and not self._editor_visible():
            return {"why": "Open Lanes before allowing a remote."}
        return phone.slides(action, owner, grant, layout)

    def phone_code(self):
        return phone.code()

    def phone_answer(self, i, choice):
        return phone.answer(i, choice)

    def phone_allow(self, i, rights):
        return phone.allow(i, rights)

    def phone_rename(self, i, name):
        return phone.rename(i, name)

    def phone_remove(self, i):
        return phone.remove(i)

    def phone_send(self, i, paths):
        return phone.send(i, paths)

    def phone_pick(self, i):
        import webview
        r = self._window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=True, file_types=("All files (*.*)",))
        return phone.send(i, r) if r else ""

    def phone_halt(self, i):
        return phone.halt(i)

    def phone_clear(self):
        phone.clear()

    def phone_show(self, i):
        path = phone.where(i)
        if not path:
            return "That file isn't there any more."
        subprocess.Popen(f'explorer.exe /select,"{path}"')
        return ""

    def phone_network(self):
        os.startfile("ms-settings:network")

    # -- screenshots and recording --------------------------------------------------------
    def shots_state(self):
        return {"recent": shots.recent(), "options": shots.options(), "busy": bool(in_game())}

    def shots_take(self, mode, ours=True):
        """Take one. Lanes' own window steps aside first when it was asked from there."""
        if ours and not in_game():
            self._page.hide()
            time.sleep(.3)
        try:
            if QUITTING[0] or _exit_lock.locked():
                return {}
            r = shots.pick(str(mode))
        finally:
            if ours and not QUITTING[0] and not _exit_lock.locked():
                show_window()
        if QUITTING[0] or _exit_lock.locked():
            return {}
        o = shots.options()
        if r.get("color"):
            shots.copy_text(r["color"])
        if r.get("path"):
            why = shots.copy(r["path"]) if o["copy"] else ""
            r = {"name": Path(r["path"]).name, "copied": o["copy"] and not why, "open": o["open"], "error": why}
        return r

    def shot_key(self):
        """Ctrl+Alt+S: ends a recording, or takes an area or a window."""
        def go():
            if QUITTING[0] or _exit_lock.locked():
                return
            if recorder.stop() or QUITTING[0] or _exit_lock.locked():
                return
            r = self.shots_take("area", ours=False)
            if QUITTING[0] or _exit_lock.locked():
                return
            if r.get("name") and r["open"]:
                show_window()
                if QUITTING[0] or _exit_lock.locked():
                    return
                self._page.send(f"shellGo('shots');shMark({json.dumps(r['name'])})")
            elif r.get("name") or r.get("error"):
                tell(r.get("error") or ("Screenshot saved and copied" if r["copied"] else "Screenshot saved"))
        threading.Thread(target=go, daemon=True, name="screenshot").start()

    def shots_option(self, name, on):
        return shots.set_option(str(name), on)

    def shots_thumb(self, name):
        return shots.thumb(name)

    def shots_picture(self, name):
        return shots.picture(name)

    def shots_save(self, name, data):
        return shots.save_marked(name, data)

    def shots_copy(self, name):
        p = shots.path_of(name)
        return shots.copy(p) if p else "That picture is gone."

    def shots_copy_marked(self, data):
        return shots.copy_marked(data)

    def shots_words(self, name):
        p = shots.path_of(name)
        text, why = shots.read_text(p) if p else ("", "That picture is gone.")
        if text:
            shots.copy_text(text)
        return text, why

    def shots_pin(self, name):
        return shots.pin(name)

    def shots_remove(self, name):
        return shots.remove(name)

    def shots_open(self, name, show=False):
        """Open a capture, show it in its folder, or open the folder itself."""
        p = shots.path_of(name) if name else shots.folder()
        if not name:
            p.mkdir(parents=True, exist_ok=True)
        if p and name and show:
            subprocess.Popen(f'explorer.exe /select,"{p}"')
        elif p:
            os.startfile(p)
        return bool(p)

    def rec_state(self):
        return {**recorder.state(), "helper": dict(dltools.STATE)}

    def rec_option(self, name, value):
        return recorder.set_option(str(name), value)

    def replay_status(self, indicator=False):
        # Only an already visible indicator may extend the lease. A frozen
        # renderer, a reload or a hidden window must let capture expire.
        if indicator is True and self._editor_visible() and time.monotonic() < self._replay_until:
            self._replay_until = time.monotonic() + 5
        return replay.status()

    def _replay_allowed(self):
        return (time.monotonic() < self._replay_until and self._editor_visible()
                and not in_game() and not recorder._S["state"])

    @staticmethod
    def _refresh_replay_tray():
        try:
            tray_refresh()
        except Exception:
            pass

    def replay_start(self, seconds, quality="low"):
        def denied(message):
            return {**replay.status(), "why": message}

        if type(seconds) is not int or seconds not in (15, 30, 60, 120):
            return denied("Choose 15, 30, 60 or 120 seconds.")
        presets = {"low": "720p, 15 fps", "standard": "720p, 30 fps", "high": "1080p, 30 fps"}
        if type(quality) is not str or quality not in presets:
            return denied("Choose one of the replay quality presets.")
        if not self._replay_lock.acquire(blocking=False):
            return denied("Another capture request is pending.")
        try:
            if replay.busy() or recorder._S["state"]:
                return denied("Finish the current recording or save first.")
            token = self._replay_epoch
            if not self._editor_visible() or in_game():
                return denied("Keep Lanes visible and exit game mode first.")
            prompt = (f"Buffer the last {seconds} seconds of your entire primary screen?\n\n"
                      "All visible windows, passwords and notifications could appear. "
                      f"Up to {presets[quality]}. No sound or microphone. The rolling buffer stays in memory. "
                      "Only clips you save are written to Videos\\Lanes.\n\n"
                      "Stop replay or minimize Lanes to discard unsaved footage.")
            owner = ctypes.c_void_p(self._window.native.Handle.ToInt64())
            # Yes/No with No selected. A dismissed prompt never authorizes capture.
            if ctypes.windll.user32.MessageBoxW(owner, prompt, "Lanes · Start instant replay?", 0x134) != 6:
                return denied("Replay cancelled.")
            self._replay_until = time.monotonic() + 5
            def allowed():
                return self._replay_epoch is token and self._replay_allowed()
            if not allowed():
                return denied("Replay did not start. Check visibility and game mode.")
            result = replay.start(seconds, allowed, quality)
            self._refresh_replay_tray()
            return result
        finally:
            self._replay_lock.release()

    def replay_stop(self):
        self._replay_epoch = object()
        self._replay_until = 0
        result = replay.stop()
        self._refresh_replay_tray()
        return result

    def replay_save(self, seconds):
        if type(seconds) is not int or not 1 <= seconds <= 120 or not self._replay_allowed():
            return {**replay.status(), "why": "Keep Lanes visible with replay running to save a clip."}
        return replay.save(seconds)

    def rec_start(self, what):
        if not self._replay_lock.acquire(blocking=False):
            return "Another capture request is pending."
        try:
            if replay.busy():
                return "Stop instant replay and finish saving first."
            why = recorder.start(what)
        finally:
            self._replay_lock.release()
        if not why:
            REC_OURS[0] = True
            self._page.hide()
        return why

    def rec_stop(self):
        return recorder.stop()

    def film_open(self):
        p = self._open_exe("Video", ("Videos (" + ";".join("*" + e for e in recorder.FILMS) + ")", "All files (*.*)"))
        return recorder.film(p) if p else None

    def film_state(self):
        return recorder.film()

    def film_look(self, t):
        return recorder.look(t)

    def film_save(self, t):
        return recorder.save_still(t)

    def film_scenes(self):
        return recorder.every_scene()

    def film_stop(self):
        recorder.stop_scenes()

    # -- internet speed ----------------------------------------------------------------
    def speed_state(self):
        return speed.state()

    def speed_start(self, seconds=8, lag=False, private=True, limit=0):
        import speed
        speed.busy[0] = in_game
        return speed.start(seconds, lag, private, limit)

    def speed_delete(self, stamp):
        return speed.delete(stamp)

    def speed_export(self, kind):
        import webview
        if kind not in ("csv", "json"):
            return None
        choice = self._window.create_file_dialog(webview.FileDialog.SAVE, save_filename="Internet speed." + kind,
                                                 file_types=(f"Speed history (*.{kind})",))
        path = choice if isinstance(choice, str) else (choice[0] if choice else None)
        return speed.export(path, kind) if path else None

    def speed_stop(self):
        speed.stop()

    # -- the command line ------------------------------------------------------------
    def cli_state(self):
        return {"on": bool(store.get("cli")) and COMMANDS.on, "wanted": bool(store.get("cli")), "busy": CLI_BUSY.locked(), "error": COMMANDS.error,
                "kind": CLI_KIND[0], "folder": str(cli.BIN), "recent": list(COMMANDS.recent)}

    def cli_set(self, on):
        store.put("cli", bool(on))
        cli_switch()
        return COMMANDS.error

    # -- from the browser ------------------------------------------------------------
    def browser_state(self):
        return {"on": bool(store.get("browser_link")) and BROWSER.on, "wanted": bool(store.get("browser_link")), "error": BROWSER.error,
                "folder": str(browserlink.FOLDER), "seen": dict(BROWSER.seen)}

    def browser_set(self, on):
        store.put("browser_link", bool(on))
        browser_switch()
        return BROWSER.error

    def grab(self, what):
        """Ctrl+Alt+D and Ctrl+Alt+V. The answer comes as a tray message, as the browser is in front, not Lanes."""
        hwnd = ctypes.windll.user32.GetForegroundWindow()

        def go():
            if QUITTING[0] or _exit_lock.locked():
                return
            link, why = browserlink.page(hwnd) if what == "page" else browserlink.copied()
            if QUITTING[0] or _exit_lock.locked():
                return
            why = why or add_link(link)
            if QUITTING[0] or _exit_lock.locked():
                return
            tell(why or f"Downloading from {link.split('/')[2]}")
        threading.Thread(target=go, daemon=True, name="grab").start()

    def cli_answer(self, i, yes):
        return COMMANDS.answer(str(i), yes)

    # -- tidy a folder ----------------------------------------------------------------
    def tidy_state(self):
        return tidy.state()

    def tidy_mode(self, mode):
        return tidy.set_mode(str(mode))

    def tidy_root(self, path, add=True):
        return tidy.add_root(path) if add else tidy.remove_root(str(path))

    def tidy_plan(self, root, new=False):
        return tidy.plan(str(root), bool(new))

    def tidy_go(self, plan, skip=None):
        return tidy.go(str(plan), skip)

    def tidy_stop(self):
        tidy.stop()

    def tidy_undo(self, batch, item=None):
        return tidy.undo(str(batch), item)

    def tidy_batch(self, batch):
        return tidy.batch(str(batch))

    def tidy_dismiss(self, root):
        tidy.dismiss(str(root))

    def tidy_rule(self, rule):
        return tidy.save_rule(rule)

    def tidy_rule_do(self, what, rule=""):
        {"remove": tidy.remove_rule, "up": tidy.raise_rule, "reset": lambda _: tidy.reset_rules()}[str(what)](str(rule))

    # -- drive optimize ----------------------------------------------------------------
    def optimize_start(self, letter):
        cid = f"optimize:{str(letter)[:1].upper()}"
        if not cleaner.drive_of(cid):
            return {"error": "Windows can only optimize this PC's own drives."}
        if not tweaks.admin_ready():
            return {"error": "Turn on Admin tweaks in Settings first."}
        with CLEAN_LOCK:
            if CLEAN["running"] or OPT["running"]:
                return {"error": "Lanes is already cleaning or optimizing. Try again when it's done."}
            OPT.update(running=True, letter=cid[-1], why=None, done=None)
        threading.Thread(target=optimize_worker, args=(cid,), daemon=True, name="optimize").start()
        return dict(OPT)

    def optimize_state(self):
        return dict(OPT)

    # -- PC tab: temperatures, network use, Windows events, installed apps, duplicate files ----------------
    def temps(self, hours=24):
        try:
            h = max(1, min(168, int(hours)))
        except (TypeError, ValueError):
            h = 24
        return temps.history(h)

    def net_use(self, period="today", fresh=False):
        import netuse
        return netuse.usage(str(period), bool(fresh))

    def win_events(self, period="7d", fresh=False):
        import events
        return events.report(str(period), bool(fresh))

    def timeline210_read(self, period=None, consent=False):
        import timeline210
        return timeline210.report(period, consent, frame_seconds)

    def timeline220_read(self, period="24h", pivot=None, minutes=60, device=None):
        import timeline220
        return timeline220.RECORDER.read(period, pivot, minutes, device)

    def timeline220_record(self, enabled=None):
        import timeline220
        if enabled is True:
            return timeline220.confirm_action(
                "Start recording hardware readings, foreground app names, and available device connections locally? "
                "Recording resumes when Lanes restarts until you stop it or the history is full.",
                lambda: timeline220.RECORDER.record(True))
        return timeline220.RECORDER.record(enabled)

    def timeline220_clear(self, confirm=False):
        import timeline220
        if confirm is True:
            return timeline220.confirm_action(
                "Permanently clear the saved performance samples from this Lanes profile?",
                lambda: timeline220.RECORDER.clear(True))
        return timeline220.RECORDER.clear(confirm)

    def timeline220_status(self):
        import timeline220
        return timeline220.RECORDER.status()

    def event_viewer(self):
        try:
            os.startfile("eventvwr.msc")
            return True
        except OSError:
            return False

    def installed_apps(self):
        import installed
        try:
            return installed.listing()
        except OSError as e:
            return {"apps": [], "error": str(e)}

    def app_report(self, app_id):
        import appreport
        return appreport.report(app_id)

    def replace210_scan(self):
        import replace210
        return replace210.scan()

    def replace220_state(self):
        import replace220
        return replace220.state()

    def replace220_enable(self, value):
        import replace220
        return replace220.enable(value)

    def replace220_check(self, product):
        import replace220
        return replace220.check(product, getattr(self, "device_choices220", None))

    def replace220_checkpoint(self, product, step, value):
        import replace220
        return replace220.checkpoint(product, step, value)

    def app_uninstall(self, app_id):
        import installed
        return installed.uninstall(str(app_id))

    def win_apps(self):
        import winapps
        return {**winapps.listing(), "programs": winapps.programs(), "admin": tweaks.admin_ready()}

    def win_apps_remove(self, ids, everyone=False):
        import winapps
        ids = ids if isinstance(ids, list) else []
        return winapps.remove_all(ids) if everyone else winapps.remove(ids)

    def tune_scan(self, fresh=False):
        import tune
        return tune.scan(bool(fresh))

    def tune_fix(self, row):
        import tune
        return tune.fix(str(row))

    def tune_undo(self, row):
        import tune
        return tune.undo(str(row))

    def tune_open(self, page):
        import tune
        return tune.show(str(page))

    def home_display_count(self):
        return len(boxes.screens())

    def boxes(self):
        return boxes.status()

    def box_add(self, kind, title="", path=""):
        return boxes.add(str(kind), str(title or ""), str(path or ""))

    def box_rename(self, i, title):
        return boxes.rename(str(i), str(title or ""))

    def box_remove(self, i):
        return boxes.remove(str(i))

    def boxes_on(self, on):
        return boxes.turn(bool(on))

    def win_apps_restore(self, pfn):
        import winapps
        return winapps.restore(str(pfn))

    def machine(self):
        import pc_report
        info = machine.identify()
        info.update(pc_report.quick())
        mouse = mousedpi.status()
        info["devices"] = machine.peripherals(mouse["name"] if mouse["found"] else "")
        return info

    def dx_scan(self):
        import pc_report
        return pc_report.scan()

    def health210_snapshot(self):
        import health210
        return health210.snapshot()

    def health220_snapshot(self, device_id=""):
        import health220
        return health220.snapshot(device_id)

    def maker_apps(self):
        ready = dict.fromkeys(machine.FEATURES, True)
        ready.update(vibrance=bool(lanes.vib_cfg().get("enabled")),
                     mouse_curve=lanes.driver_state() == "same" and bool(lanes.ra_dir()),
                     mouse_dpi=mousedpi.status()["found"], battery_report=machine.has_battery())
        try:
            ready["polling"] = bool(self.polling_rate().get("current"))
        except (RuntimeError, OSError, ValueError, TypeError):
            ready["polling"] = False
        if ready["mouse_curve"]:
            try:
                ready["mouse_curve"] = bool(self._ra_base())
            except (RuntimeError, OSError, ValueError, TypeError):
                ready["mouse_curve"] = False
        rows = machine.assess(machine.gather(skip_dirs=[lanes.ra_bundle()]), ready)
        return {"rows": rows, "summary": machine.summary(rows)}

    def maker_folder(self, app_id):
        facts = machine.gather(skip_dirs=[lanes.ra_bundle()])
        for row in machine.assess(facts, {}):
            folder = row["folder"]
            if row["id"] == app_id and folder and os.path.splitdrive(folder)[0].endswith(":") and os.path.isdir(folder):
                try:
                    os.startfile(folder)
                    return True
                except OSError:
                    return False
        return False

    def app_folder(self, app_id):
        import installed
        return installed.open_folder(str(app_id))

    def apps_settings(self):
        try:
            os.startfile("ms-settings:appsfeatures")
            return True
        except OSError:
            return False

    def dupes_start(self, root, min_mb=1):
        import dupes
        try:
            return dupes.start(str(root), int(float(min_mb) * 2 ** 20))
        except (ValueError, TypeError) as e:
            return {"error": str(e)}

    def dupes_status(self):
        import dupes
        return dupes.status()

    def dupes_cancel(self):
        import dupes
        return dupes.cancel()

    def dupes_result(self):
        import dupes
        return dupes.result()

    def dupes_reveal(self, path):
        import dupes
        return dupes.reveal(str(path))

    def dupes_recycle(self, path):
        import dupes
        return dupes.recycle(str(path))

    def procs(self):
        """One row per process, for the panel's Processes view."""
        return lanes.processes()

    def services(self):
        """Windows services, read-only, for the panel's Services view."""
        try:
            return {"list": lanes.services()}
        except OSError as e:
            return {"list": [], "error": str(e)}

    def services_open(self):
        """Windows' own Services window, where a service can be started, stopped or set up."""
        try:
            os.startfile("services.msc")
            return True
        except OSError:
            return False

    def perf(self):
        """One sample for the performance graphs."""
        return lanes.perf()

    def proc_end(self, pid, name):
        """End task on one process from the Processes view; Close only for Valorant, Riot Client and Claude."""
        try:
            pid, key = int(pid), str(name).lower()
        except (TypeError, ValueError):
            return {"asked": 0, "ended": 0, "busy": 0, "denied": 0}
        return lanes.close_app(key, [pid], key not in lanes.POLITE_ONLY)

    def app_icons(self, ids):
        """Program logos for the panel, by the ids the lists carry."""
        return lanes.app_icons(ids if isinstance(ids, list) else [])

    def app_tree(self, key, pids):
        """What End task tree would end, shown before the user says yes."""
        return lanes.app_tree(str(key), pids if isinstance(pids, list) else [])

    def app_end_tree(self, key, pids):
        """End a program and everything it started."""
        return lanes.end_tree(str(key), pids if isinstance(pids, list) else [])

    def app_close(self, key, pids, force=False):
        """Close a program from the All apps view: politely (its windows get the close request), or force."""
        return lanes.close_app(key, pids, bool(force))

    def mon_list(self, fresh=False):
        """Connected monitors with their controls and looks, for the Monitors tab."""
        if fresh:
            monitors.forget_caps()
        return monitors.list_monitors()

    def mon_set(self, mid, key, value):
        """One slider or pick on one monitor."""
        return monitors.set_value(str(mid), str(key), value)

    def mon_profile_state(self, fresh=False):
        return monitors.profile_state(fresh is True)

    def mon_profile_save(self, name):
        return monitors.save_profile(name)

    def mon_profile_apply(self, name):
        return monitors.apply_profile(name)

    def mon_profile_remove(self, name):
        return monitors.remove_profile(name)

    def mon_look(self, mid, name):
        return monitors.apply_look(str(mid), str(name))

    def mon_save(self, mid, name):
        return monitors.save_look(str(mid), name)

    def mon_del(self, mid, name):
        return monitors.delete_look(str(mid), str(name))

    def mon_layer(self, mid, key, value):
        """One picture slider (works on every screen)."""
        return monitors.set_layer(str(mid), str(key), value)

    def mon_plain(self, mid):
        return monitors.reset_layer(str(mid))

    def mon_restore(self, mid):
        """Put a monitor back to how it was before Lanes changed anything on it."""
        return monitors.restore(str(mid))

    def hog_act(self, act, name):
        """ease, pause, undo or close one program; undo with no name puts everything back. Returns processes changed."""
        if act == "undo":
            n = len(lanes.EASED) + len(lanes.HELD)
            lanes.release(name or None)
            return n - len(lanes.EASED) - len(lanes.HELD)
        return {"ease": lanes.ease, "pause": lanes.hold, "close": lanes.close}[act](name)

    def add_game(self):
        exe = self._open_exe("The game's .exe (the one running during a match)")
        if not exe:
            return None
        profs = lanes.profiles()
        name = Path(exe).name.lower()
        if "Gaming" in profs and name not in profs["Gaming"]["trigger"]:
            profs["Gaming"]["trigger"].append(name)
            lanes.save(lanes.PROFILES, profs)
        return name

    def create_mode(self,name,quiet,focus,calm,hold):
        name=str(name).strip()
        profiles=lanes.profiles()
        if not 1<=len(name)<=32 or not all(c.isalnum() or c in " -_&+" for c in name):
            return "Use 1–32 letters, numbers, spaces or - _ & +."
        if name.casefold() in {n.casefold() for n in profiles} or name.casefold() in {"off","constructor","prototype","__proto__"}:
            return "Choose a different mode name."
        choices=[label for flag,label in [(quiet,"Do Not Disturb"),(focus,"Prioritize the window in front"),
                 (calm,"Lower priority for busy background apps"),(hold,"Hold heavy jobs")] if flag]
        if not choices:
            return "Choose at least one action."
        profiles[name]=lanes._mode([], " · ".join(choices), power=False, free_ram=False, dnd=bool(quiet),
                   focus=bool(focus), calm_cpu=bool(calm), pause_heavy_jobs=bool(hold), custom_tile=True)
        lanes.save(lanes.PROFILES,profiles)
        tray_refresh()
        return None

    def remove_mode(self,name):
        profiles=lanes.profiles()
        if name in lanes.DEFAULT_PROFILES or not profiles.get(name,{}).get("custom_tile"):
            return "Only a mode created in this window can be removed."
        if name in (lanes.ACTIVE,lanes.ON_MODE[0]):
            return "Turn the mode off first."
        with self._activation_lock:
            self._studio220.disable_mode(name)
            del profiles[name]
            lanes.save(lanes.PROFILES,profiles)
        audio=store.get("sound_profiles",{})
        if isinstance(audio,dict) and audio.pop(name,None) is not None:
            store.put("sound_profiles",audio)
        levels=store.get("app_levels",{})
        if isinstance(levels,dict) and levels.pop(name,None) is not None:
            store.put("app_levels",levels)
        modelook.put(name,None)
        import profiles220
        profiles220.forget(name)
        tray_refresh()
        return None


    def edit_profiles(self):
        os.startfile(lanes.edit_profiles_file())

    def set_boot(self, on):
        if on:
            make_shortcut(STARTUP_LNK, "--min --sign-in")
        else:
            if "startup_launch" in sys.modules:
                sys.modules["startup_launch"].stop()
            STARTUP_LNK.unlink(missing_ok=True)
        return STARTUP_LNK.exists()

    def set_focus(self, on):
        lanes.FOCUS.set() if on else lanes.FOCUS.clear()
        return lanes.FOCUS.is_set()

    def allow_admin(self):
        if not tweaks.can_admin():
            return False
        return tweaks.setup_admin()  # Windows shows its UAC prompt; the user answers it

    def remove_admin(self):
        tweaks.remove_admin()
        return tweaks.admin_ready(fresh=True)

    def set_theme(self, theme):
        lanes.HOME.mkdir(parents=True, exist_ok=True)
        lanes.save(UI_PREFS, {**lanes.load(UI_PREFS, {}), "theme": theme})
        return theme

    # -- home ---------------------------------------------------------------------
    def _home_read(self, name, *args):
        readings = getattr(self, "_home_readings", None)
        return readings.read(name, *args) if readings is not None else read_home(name, *args)

    def _trusted_playback(self, action=None, expected=None):
        # Registered shortcuts and already admitted macros can outlive Home.
        if QUITTING[0] or _exit_lock.locked():
            raise RuntimeError("Lanes is closing.")
        return super().playback(action, expected)

    def run_lanes_macro(self, name):
        if not self._editor_visible():
            raise RuntimeError("Open Lanes to run a macro.")
        return self._run_lanes_macro(name, self._trusted_playback)

    def playback(self, action=None, expected=None):
        if action is not None:
            # A queued click can arrive after the desktop has gone to the tray.
            if not self._editor_visible():
                return {"available": False}
            return super().playback(action, expected)
        try:
            return self._home_read("playback")
        except HomeUnavailable:
            return {"available": False}

    def playback_art(self, source):
        if not is_media_source(source):
            return None
        try:
            return self._home_read("art", source)
        except HomeUnavailable:
            return None

    def dashboard_status(self):
        try:
            return self._home_read("network")
        except HomeUnavailable:
            return {}

    def home_controls(self):
        """The quick controls on Home. A control this PC doesn't have comes back as None."""
        out = {"volume": None, "mute": None, "dnd": None, "vib": None}
        try:
            out["volume"], out["mute"], saturation = self._home_read("levels")
            if saturation:
                cfg = lanes.load(lanes.VIBRANCE, {})
                custom = isinstance(cfg, dict) and cfg.get("enabled") and cfg.get("desktop") != "normal"
                out["vib"] = vibrance.percent(cfg.get("windows", 0)) if custom else 50
        except Exception:
            pass
        try:
            out["dnd"] = self.native_dnd()
        except Exception:
            pass
        return out

    def home_volume(self, pct):
        sound_modes.manual({"volume": int(pct)})

    def home_vibrance(self, pct):
        """The desktop's own level. Normal (50) hands the desktop back and leaves the games' levels alone."""
        pct = max(50, min(100, int(pct)))
        if pct == 50:
            self.vib_opts(desktop="normal")
        else:
            self.vib_edit(enabled=True, desktop=pct)
            self.vib_opts(desktop="custom")

    def mode_uses(self):
        from collections import Counter
        return dict(Counter(r["profile"] for r in store.sessions(500) if r.get("profile")))

    def weather(self, town=None):
        import weather
        return weather.now(town)

    # -- queue --------------------------------------------------------------------
    def _open_exe(self, title, kinds=("Programs (*.exe)",)):
        import webview
        r = self._window.create_file_dialog(webview.FileDialog.OPEN, file_types=kinds)
        return r[0] if r else None

    def pick_program(self):
        return self._open_exe("Program to run", ("Programs (*.exe;*.bat;*.cmd)", "All files (*.*)"))

    def add_program(self, exe, args, heavy):
        exe = Path(str(exe or "").strip().strip('"'))
        if not exe.is_absolute() or not exe.is_file() or exe.suffix.lower() not in (".exe", ".bat", ".cmd"):
            return "Pick a program that exists: a full path ending in .exe, .bat or .cmd."
        try:
            argv = [a.strip('"') for a in shlex.split(str(args or ""), posix=False)]
        except ValueError:
            return "The arguments have a quote that never closes."
        lanes.submit([str(exe), *argv], cwd=str(exe.parent), heavy=bool(heavy))

    def pick_folder(self):
        import webview
        r = self._window.create_file_dialog(webview.FileDialog.FOLDER)
        return r[0] if r else None

    def ai_tools(self):
        import ai_launch
        return ai_launch.discover()

    def pick_gguf(self):
        return self._open_exe("Choose a local model", ("GGUF models (*.gguf)",))

    def queue_ai(self, data):
        import ai_launch
        try:
            ai_launch.queue(data)
        except subprocess.CalledProcessError:
            return "Git couldn't create the worktree. Check the project and choose a new branch."
        except (ValueError, OSError) as e:
            return str(e)

    def add_claude(self, repo, branch):
        try:
            lanes.claude(repo, (branch or "").strip() or None)
            return None
        except (subprocess.CalledProcessError, OSError) as e:
            return f"Couldn't create the worktree. Is it a git repo, and is the branch name new? ({e})"

    def _job(self, jid):
        st = lanes.load(lanes.STATE, {}) if self.running() else {}
        return next((j for j in st.get("running", []) if j["id"] == jid), None)

    def pause_job(self, jid, pause):
        job = self._job(jid)
        if not job:
            return "That job hasn't started yet."
        pids = [p.pid for p in lanes.job_tree(job)]
        if pause:
            marked = lanes.job_hold(pids, True)
            if not marked:
                return "This job couldn't be paused."
            paused = lanes.pause(marked)
            lanes.job_hold(marked - paused.keys(), False)
            if not paused:
                return "This job couldn't be paused."
            self._manual.add(jid)
        else:
            held = set(pids).intersection(lanes.JOBS_HELD)
            failed = lanes.resume(held)
            lanes.job_hold(held - failed, False)
            if failed:
                return "Some apps are still paused. Try again."
            self._manual.discard(jid)

    def end_job(self, jid, waiting=False):
        job = self._job(jid)
        if not job:
            lanes.cancel(jid)
            return
        if waiting:  # it began between the click and now, and nobody said yes to losing its work
            return "It has just started, so Lanes left it running."
        procs = lanes.job_tree(job)
        lanes.resume([p.pid for p in procs])  # a frozen process can't exit cleanly
        lanes.apply(procs, lambda p: p.kill())
        self._manual.discard(jid)

    # -- mouse ------------------------------------------------------------------------
    def mouse(self):
        d = lanes.ra_dir()
        drv = lanes.driver_state()
        out = {"dir": str(d) if d else None, "everyday": (lanes.MOUSE / "everyday.json").exists(),
               "driver": drv, "own": bool(d) and d == lanes.ra_bundle(), "ra_version": lanes.RA_VERSION,
               "installing": time.time() - self._RA_INSTALL[0] < 900,
               "saved": [n for n, p in lanes.profiles().items() if p.get("rawaccel")], "spec": None, "error": None,
               "faceit": lanes.faceit_running(), "faceit_no": lanes.FACEIT_NO, "lut_max": mousecurve.LUT_MAX,
               "modes": {k: [lab, [[p, *mousecurve.P[p]] for p in keys]] for k, (lab, _, keys) in mousecurve.MODES.items()},
               "curves": mousecurve.saved()}
        if d and drv != "missing":
            try:
                out["spec"] = mousecurve.from_cfg(self._ra_base(fresh=True))
            except (RuntimeError, OSError, ValueError, KeyError, IndexError, TypeError) as e:
                out["error"] = str(e)
        return out

    _RA_BASE = [0.0, None]

    def _ra_base(self, fresh=False):
        """The driver's settings, read at most every 15 s while the curve is being edited."""
        if fresh or not self._RA_BASE[1] or time.monotonic() - self._RA_BASE[0] > 15:
            self._RA_BASE[:] = [time.monotonic(), json.loads(lanes.ra("read"))]
        return self._RA_BASE[1]

    def mouse_curve(self, spec, top=60):
        """Raw Accel's own maths for a curve, for the graph: {"pts": [[speed, sensitivity], ...]} or {"error"}.
        Run in Lanes, not in the driver: nothing changes on the mouse."""
        try:
            f = lanes.MOUSE / "_preview.json"
            lanes.MOUSE.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(mousecurve.to_cfg(self._ra_base(), mousecurve.clean(spec))))
            sp = ",".join(str(s) for s in mousecurve.speeds(top))
            return {"pts": json.loads(lanes.ra("curve", f, sp))}
        except (RuntimeError, OSError, ValueError, KeyError, IndexError, TypeError) as e:
            return {"error": str(e)}

    def mouse_set(self, spec):
        """Send a curve to Raw Accel's driver. None, or what went wrong."""
        try:
            base = self._ra_base(fresh=True)
            f = lanes.MOUSE / "_editor.json"
            lanes.MOUSE.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(mousecurve.to_cfg(base, mousecurve.clean(spec)), indent=2))
            lanes.ra("check", f)  # Raw Accel's own checks first; the driver is touched only if they pass
            with lanes._CURVE_LOCK:
                lanes.ra("apply", f)
            self._RA_BASE[0] = 0.0
            self._MOUSE_NOW[:] = [time.monotonic(), self._spec_label(mousecurve.clean(spec)), False]
            return None
        except (RuntimeError, OSError, ValueError, KeyError, IndexError, TypeError) as e:
            return str(e)

    def mouse_curve_save(self, name, spec):
        try:
            return {"name": mousecurve.save(name, spec)}
        except ValueError as e:
            return {"error": str(e)}

    def mouse_curve_del(self, name):
        return mousecurve.delete(str(name))

    def mouse_save(self, name):
        try:
            lanes.mouse_save(name)
            return None
        except (RuntimeError, OSError) as e:
            return str(e)

    def mouse_clear(self, name):
        profs = lanes.profiles()
        if profs.get(name, {}).pop("rawaccel", None):
            lanes.save(lanes.PROFILES, profs)

    def mouse_dir(self):
        d = self.pick_folder()
        if not d:
            return None
        if not (Path(d) / "wrapper.dll").exists():
            return "That folder has no wrapper.dll. Pick the folder with rawaccel.exe."
        store.put("rawaccel_dir", d)

    _RA_INSTALL = [0.0]

    def ra_install(self):
        """Run Raw Accel's own signed installer from Lanes' copy. Windows asks the user first (UAC); the driver
        starts after a restart. Nothing is installed without that click. A different driver version is replaced,
        because Lanes' own files only work with the version it carries."""
        if lanes.driver_state() == "same":
            return {"ok": False, "msg": "The Lanes Mouse driver is already installed."}
        d = lanes.ra_bundle()
        if not d:
            return {"ok": False, "msg": "This Lanes doesn't carry the mouse driver's installer."}
        try:
            lanes.mouse_guard.check()
        except RuntimeError as exc:
            return {"ok": False, "msg": str(exc)}
        r = ctypes.windll.shell32.ShellExecuteW(None, "runas", str(d / "installer.exe"), None, str(d), 1)
        if r <= 32:
            return {"ok": False, "msg": "Windows didn't start the installer (the prompt was declined)." if r == 5
                    else f"Windows couldn't start the installer (code {r})."}
        self._RA_INSTALL[0] = time.time()
        return {"ok": True, "msg": "Follow the driver's installer, then restart Windows to finish."}

    def ra_licence(self):
        d = lanes.ra_bundle()
        if d:
            os.startfile(str(d / "LICENSE"))

    def mouse_open(self):
        d = lanes.ra_dir()
        if d and (d / "rawaccel.exe").exists():
            subprocess.Popen([str(d / "rawaccel.exe")], cwd=str(d))
            return None
        return "Set the mouse driver folder first."

    # -- mouse DPI (Logitech, straight to the mouse over HID++; no G HUB) ---------------------
    def dpi(self):
        s = mousedpi.status()
        s["everyday"] = store.get("mouse_dpi")
        s["presets"] = [400, 800, 1200, 1600, 3200]
        return s

    def mouse_who(self):
        s = mousedpi.status()
        return machine.own_mouse((s["name"] or "Logitech mouse") if s["found"] else "")

    def dpi_set(self, value, everyday=False):
        """Set the mouse's DPI now; with everyday, Lanes also puts it back whenever it starts. None or the problem."""
        try:
            lanes.mouse_guard.check()
            err = mousedpi.set_dpi(value)
        except RuntimeError as exc:
            return str(exc)
        if not err and everyday:
            store.put("mouse_dpi", int(value))
        return err

    def dpi_forget(self):
        store.put("mouse_dpi", None)

    # -- vibrance -----------------------------------------------------------------------
    def vib(self):
        cfg = lanes.vib_cfg()
        try:
            vibrance.displays()
            nv = None
        except OSError as e:
            nv = str(e)
        try:
            names = {v["gdi"].upper(): v["friendly"] for v in monitors._display_config().values() if v.get("gdi")}
        except Exception:
            names = {}
        scr = []
        try:
            for i, s in enumerate(gamescreen.screens()):
                scr.append({**s, "name": names.get(s["device"].upper()) or f"Screen {i + 1}",
                            "now": gamescreen.current(s["device"])})
        except OSError:
            pass
        apps = sorted(set(cfg["apps"]) | set(cfg["res"]))
        return {"enabled": cfg.get("enabled", False), "desktop": vibrance.percent(cfg.get("windows", 0)),
                "desktop_mode": cfg["desktop"],
                "apps": [{"app": a, "pct": vibrance.percent(cfg["apps"][a]) if a in cfg["apps"] else None,
                          "res": cfg["res"].get(a)} for a in apps],
                "screens": cfg["screens"], "fullscreen_only": cfg["fullscreen_only"], "displays": scr,
                "nvidia": nv, "backend": vibrance.BACKEND}

    def vib_suggest(self):
        """One-click adds: games played with Lanes first, then programs with a window open now. Never anything
        already in the list, anti-cheat, or Windows' own programs (vib_running leaves those out)."""
        have = set(lanes.vib_cfg()["apps"])
        running = [n for n in self.vib_running() if n not in have]
        played = [g["game"] for g in self.games() if g["vib"] is None and g["game"] not in have
                  and g["game"].endswith(".exe") and not cleaner._never_name(g["game"])
                  and not any(g["game"].startswith(a) for a in set(lanes.ANTICHEAT) - {"valorant"})]
        games = {x.lower() for x in lanes.GAMES}
        played = [g for g in played if g in running or g not in games or g in self._seen_games()]
        return {"played": played[:12], "running": [n for n in running if n not in played][:12]}

    @staticmethod
    def _seen_games():
        return {((r.get("fps") or {}).get("game") or r.get("game") or "").lower() for r in store.sessions()}

    def vib_opts(self, screens=None, fullscreen_only=None, desktop=None):
        cfg = lanes.vib_cfg()
        if desktop in ("normal", "custom"):
            cfg["desktop"] = desktop
        if screens in ("all", "game", "main"):
            cfg["screens"] = screens
        if fullscreen_only is not None:
            cfg["fullscreen_only"] = bool(fullscreen_only)
        lanes.save(lanes.VIBRANCE, cfg)
        return self.vib()

    def vib_res(self, app, mode=None):
        """A game's resolution while it's in front, or None to leave the screen as it is."""
        cfg = lanes.vib_cfg()
        app = str(app or "").lower()
        if not app:
            return {"error": "No program given."}
        if mode:
            try:
                cfg["res"][app] = gamescreen.clean_mode(mode)
            except ValueError as e:
                return {"error": str(e)}
        else:
            cfg["res"].pop(app, None)
        lanes.save(lanes.VIBRANCE, cfg)
        return self.vib()

    def vib_modes(self, device=None):
        """The resolutions a screen offers (the main screen by default), for the per-game resolution."""
        try:
            device = device or gamescreen.primary()
            return {"device": device, "now": gamescreen.current(device), "modes": gamescreen.modes(device)}
        except OSError as e:
            return {"error": str(e), "modes": []}

    def vib_running(self):
        """Programs with a window open now, games Lanes knows first. Read from Windows' window and process lists;
        no program is opened. Anti-cheat, Windows' own programs and Lanes are left out."""
        try:
            names = {p: str(v[0]).lower() for p, v in lanes._snapshot().items()}
            wins = lanes._windows_by_pid()
        except Exception:
            return []
        skip = (set(lanes.ANTICHEAT) - {"valorant"}) | {"explorer.exe", "lanes.exe", "python.exe", "pythonw.exe", "applicationframehost.exe",
                                         "textinputhost.exe", "shellexperiencehost.exe", "searchhost.exe",
                                         "startmenuexperiencehost.exe", "systemsettings.exe",
                                         "msedgewebview2.exe", "nvidia overlay.exe", "nvcontainer.exe"}
        out = {names[p] for p in wins if p in names and names[p].endswith(".exe")
               and not any(names[p].startswith(s) for s in skip) and names[p] not in skip}
        games = {g.lower() for g in lanes.GAMES}
        return sorted(out, key=lambda n: (n not in games, n))

    @staticmethod
    def _level(pct):
        return round((int(pct) - 50) * vibrance.MAX / 50)

    def vib_edit(self, enabled=None, desktop=None, app=None, pct=None, remove=None):
        cfg = lanes.vib_cfg()
        if enabled is not None:
            cfg["enabled"] = bool(enabled)
        if desktop is not None:
            cfg["windows"] = self._level(desktop)
        if app and pct is not None:
            cfg.setdefault("apps", {})[app.lower()] = self._level(pct)
        if remove:
            cfg.get("apps", {}).pop(remove, None)
            cfg.get("res", {}).pop(remove, None)
        lanes.save(lanes.VIBRANCE, cfg)
        return self.vib()

    def vib_pick(self, pct):
        exe = self._open_exe("The program's .exe")
        return self.vib_edit(app=Path(exe).name, pct=pct) if exe else self.vib()

    # -- smoothness -------------------------------------------------------------------
    def smooth(self):
        return smoothness()

    # -- updates ----------------------------------------------------------------------
    def check_update(self, force=False):
        self._update = updater.check(VERSION, force=force)
        if force and not self._update and updater.ERROR[0]:
            return {"error": "Couldn't reach GitHub to check. You may be offline; try again later."}
        return self._update

    def install_update(self):
        if not self._update:
            return "No update found."
        if HERE == INSTALL_DIR / "app" and str(self._update.get("url") or "").endswith(".zip"):
            try:
                self._update_msg = "Downloading…"
                updater.open_setup(self._update, lanes.HOME / "update", lambda f: setattr(self, "_update_msg", f"Downloading… {f:.0%}"))
            except (OSError, ValueError) as e:
                return f"Update failed: {e}"
            finally:
                self._update_msg = None
            return "Setup is open. Choose Update there; Lanes closes and comes back as the new version."
        if not getattr(sys, "frozen", False):
            page = str(self._update.get("page") or "")
            if not page.startswith(f"https://github.com/{updater.REPO}/releases/"):
                return "Updates install into Lanes.exe; this is running from source."
            os.startfile(page)
            return "The download page is open. Get the win64 zip, quit Lanes, extract it, open Lanes Setup and choose Update."
        try:
            self._update_msg = "Downloading…"
            new = Path(sys.executable).with_name("Lanes.new.exe")
            updater.download(self._update, new, lambda f: setattr(self, "_update_msg", f"Downloading… {f:.0%}"))
            self._update_msg = "Restarting…"
            updater.install(new)
        except (OSError, ValueError) as e:
            self._update_msg = None
            return f"Update failed: {e}"
        threading.Thread(target=quit_all, daemon=True).start()  # puts everything back, then the swap runs

    # -- window ---------------------------------------------------------------------
    def hide(self):
        hide_window()

    def quit(self):
        request_exit()

    def write_review(self, text, spoken=False, action="check", region="keep"):
        try:
            import writing_assistant, writing_style
            if not isinstance(spoken, bool):
                raise ValueError
            edits = writing_assistant.review(text, spoken)
            # A grammatical correction takes priority over an optional rewrite.
            for choice in writing_style.review(text, action, region):
                if len(edits) >= writing_assistant.MAX_SUGGESTIONS:
                    break
                if not any(e["start"] < choice["end"] and choice["start"] < e["end"] for e in edits):
                    edits.append(choice)
            # JavaScript string offsets count UTF-16 code units, including
            # two for each supplementary character. Never normalize the draft.
            offsets = [0]
            for char in text:
                if 0xd800 <= ord(char) <= 0xdfff:
                    raise ValueError
                offsets.append(offsets[-1] + (2 if ord(char) > 0xffff else 1))
            items = [dict(e, start=offsets[e["start"]], end=offsets[e["end"]])
                     for e in sorted(edits, key=lambda e: e["start"])]
            return {"ok": True, "items": items}
        except Exception:
            return {"ok": False, "items": [], "error": "Check the review options and enter up to 36,000 characters."}

    def _editor_visible(self):
        try:
            page = self._page
            handle = self._window.native.Handle.ToInt32()
            user32 = ctypes.windll.user32
            return (not QUITTING[0] and not _exit_lock.locked() and page.phase == "shown"
                    and not page.stopped and user32.IsWindowVisible(handle) and not user32.IsIconic(handle))
        except Exception:
            return False

    def _write_id(self, value):
        import re
        return isinstance(value, str) and len(value) == 36 and bool(
            re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", value))

    def write_prepare(self, request_id, source="microphone"):
        """Reserve one short-lived UI request. This never starts capture."""
        epoch = self._write_epoch
        if source not in ("microphone", "recording") or not self._write_id(request_id) or not self._editor_visible():
            return False
        with self._write_lock:
            now = time.monotonic()
            if (epoch is not self._write_epoch or self._write_busy or request_id in self._write_recent or
                    (self._write_request is not None and now < self._write_until)):
                return False
            self._write_recent.append(request_id)
            self._write_request = request_id
            self._write_source = source
            self._write_until = now + 5
            return True

    def write_listen(self, request_id=None, region="keep"):
        return self._write_speech(request_id, "microphone", region)

    def write_transcribe(self, request_id=None, region="keep"):
        return self._write_speech(request_id, "recording", region)

    @property
    def _dictation(self):
        from speech_dictation import Dictation

        with self._write_lock:
            if self._dictation_service is None:
                self._dictation_service = Dictation()
            return self._dictation_service

    def _write_speech(self, request_id, source, region):
        recording = source == "recording"
        cancelled = {"ok": False, "text": "", "error": "Transcription cancelled." if recording else "Dictation cancelled."}
        with self._write_lock:
            if (not self._write_id(request_id) or self._write_busy or
                    source != self._write_source or request_id != self._write_request or time.monotonic() >= self._write_until):
                return cancelled
            self._write_busy = True
            if recording:
                self._recording_pending = (threading.current_thread(), threading.Event())
        try:
            # Dictation checks this under its own lock before admitting capture.
            # No bridge lock is taken there, so Stop cannot deadlock it.
            def allowed():
                return (self._write_request == request_id and not QUITTING[0] and not _exit_lock.locked()
                        and self._page.phase == "shown" and not self._page.stopped)
            if not self._editor_visible():
                return cancelled
            if recording:
                import webview
                from recording_input import load_audio, RecordingError
                if not allowed():
                    return cancelled
                chosen = self._window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=False,
                    file_types=("Audio (*.wav;*.mp3;*.m4a;*.flac;*.ogg)",))
                if not chosen or not allowed() or not self._editor_visible():
                    return cancelled
                if not isinstance(chosen, (list, tuple)) or len(chosen) != 1:
                    return cancelled
                try:
                    audio = load_audio(chosen[0], allowed)
                except RecordingError as error:
                    if not allowed() or not self._editor_visible():
                        return cancelled
                    return {"ok": False, "text": "", "error": str(error)}
                if not allowed() or not self._editor_visible():
                    return cancelled
                reply = self._dictation.transcribe(audio, allowed, region)
            else:
                reply = self._dictation.listen(allowed, region)
            return reply if self._editor_visible() and allowed() else cancelled
        except Exception:
            message = "Could not transcribe this recording." if recording else "Windows could not complete offline dictation."
            return {"ok": False, "text": "", "error": message}
        finally:
            with self._write_lock:
                self._write_request = None
                self._write_busy = False
                self._write_cancelling = None
                if recording:
                    self._recording_pending[1].set()
                    self._recording_pending = None

    def write_cancel(self, request_id=None):
        with self._write_lock:
            if request_id is not None:
                if not self._write_id(request_id):
                    return True
                # Bridge calls run on separate threads. Stop may even overtake
                # prepare. Remember only recent opaque IDs, never transcripts.
                if request_id not in self._write_recent:
                    self._write_recent.append(request_id)
                if request_id not in (self._write_request, self._write_cancelling):
                    return True
            else:
                self._write_epoch = object()
            if self._write_busy and self._write_request is not None:
                self._write_cancelling = self._write_request
            self._write_request = None
            pending = self._recording_pending
            dictation = self._dictation_service
            child = dictation.request_stop() if dictation is not None else None
        stopped = dictation is None or dictation.confirm_stop(child)
        # The file picker and decoder precede the recognition child. A reply
        # to Stop must also cover their cleanup and release the busy ticket.
        if pending:
            owner, done = pending
            if owner is threading.current_thread() or not done.wait(2):
                return False
        return stopped

    # -- focus timer ------------------------------------------------------------
    def pomo_start(self, work=25, brk=5):
        work, brk = max(1, min(180, int(work))), max(1, min(60, int(brk)))
        POMO.update(phase="work", ends=time.time() + work * 60, work=work, brk=brk, off_since=None)
        POMO_WAKE.set()
        if lanes.ACTIVE != "Focus":
            self.activate("Focus")
        return pomo_state()

    def pomo_stop(self):
        was = POMO.get("phase")
        POMO.update(phase=None, ends=None)
        if was == "work" and lanes.ACTIVE == "Focus":
            self.activate(None)
        return pomo_state()

    # -- history and per-game settings ----------------------------------------------
    def game210_comparisons(self):
        import game210
        return game210.read_history(store.DB)

    def history(self):
        """Per game, every measured session in time order: frame rate, 1% low, peak loads, hottest GPU."""
        out = {}
        for r in store.sessions():
            fp = r.get("fps")
            seconds = frame_seconds(fp) if fp and fp.get("frames") else 0
            if seconds <= 0:
                continue
            pk, ht = r.get("peak") or {}, r.get("heat") or {}
            out.setdefault(fp["game"], []).append({
                "t": r.get("start"), "mode": r.get("profile"), "avg": round(fp["frames"] / seconds, 1),
                "frames": fp["frames"], "seconds": seconds, "pacing": fp.get("pacing"),
                "low1": round(fp.get("low1", 0), 1), "low01": round(fp.get("low01", 0), 1),
                "mins": round(seconds / 60), "cpu": pk.get("cpu"), "gpu": pk.get("gpu"),
                "gpu_temp": ht.get("gpu_max"), "slow_s": round((ht.get("gpu_slow_s") or 0) + (ht.get("cpu_slow_s") or 0))})
        # Keep the full trend, but bound the extra frame breakdown sent to the UI.
        for runs in out.values():
            detailed = 0
            for run in reversed(runs):
                if run["pacing"]:
                    detailed += 1
                    if detailed > 30:
                        run["pacing"] = None
        return out

    def games(self):
        """Games Lanes has seen or been told about, each with its own mouse curve and vibrance if set."""
        seen = {(r.get("fps") or {}).get("game") or r.get("game") for r in store.sessions()}
        seen |= {g for g in lanes.profiles().get("Gaming", {}).get("trigger", []) if isinstance(g, str)}
        vib = {a.lower(): l for a, l in lanes.vib_cfg().get("apps", {}).items()}
        return [{"game": g, "mouse": bool(lanes.game_mouse(g)), "vib": vibrance.percent(vib[g]) if g in vib else None}
                for g in sorted({x.lower() for x in seen if x})]

    @staticmethod
    def _game_ok(game):
        """A game is named by its exe. The name becomes part of a file name, so nothing that could leave the folder."""
        import re
        return isinstance(game, str) and bool(re.fullmatch(r"[\w .()+\-]{1,100}", game)) and ".." not in game

    def mouse_save_game(self, game):
        if not self._game_ok(game):
            return "That isn't a game name."
        try:
            cfg = lanes.ra("read")
            lanes.MOUSE.mkdir(parents=True, exist_ok=True)
            (lanes.MOUSE / f"game-{game}.json").write_text(cfg)
            store.put(f"mouse:game-{game}", cfg)
            return None
        except (RuntimeError, OSError) as e:
            return str(e)

    def mouse_clear_game(self, game):
        if not self._game_ok(game):
            return
        (lanes.MOUSE / f"game-{game}.json").unlink(missing_ok=True)
        store.delete(f"mouse:game-{game}")

    # -- network limiter ---------------------------------------------------------
    def net(self):
        profs = lanes.profiles()
        return {"modes": {n: bool(profs.get(n, {}).get("limit_net")) for n in ("Gaming", "Streaming") if n in profs},
                "pause": lanes.net_pause(), "cap": store.get("net_cap") or tweaks.NET_CAP_DEFAULT,
                "mbps": float(store.get("net_cap_mbps") or lanes.NET_CAP_MBPS), "admin": tweaks.admin_ready()}

    def net_set(self, mode=None, on=None, mbps=None, pause=None, cap=None):
        if mode:
            profs = lanes.profiles()
            if mode in profs:
                profs[mode]["limit_net"] = bool(on)
                lanes.save(lanes.PROFILES, profs)
        if mbps is not None:
            store.put("net_cap_mbps", max(0.1, min(1000.0, float(mbps))))
        clean = lambda xs: sorted({x.strip().lower() for x in xs if tweaks.GAME_EXE.fullmatch(x.strip())})
        if pause is not None:
            store.put("net_pause", [x for x in clean(pause) if not x.startswith(lanes.NEVER_TOUCH)])
        if cap is not None:
            store.put("net_cap", [x for x in clean(cap) if not x.startswith(lanes.NEVER_TOUCH)])
        return self.net()

    # -- disk cleanup -----------------------------------------------------------------
    def clean_scan(self):
        """Every cleanup place with its size now, plus what Lanes leaves out and the last clean."""
        # Never replace the active cleanup worker's exclusion snapshot.
        with CLEAN_LOCK:
            if not CLEAN["running"]:
                cleaner.set_keep(tobin.keep_list())
        res = cleaner.scan()
        admin = tweaks.admin_ready()
        if admin:  # the admin task sees into Windows' own folders
            r = tweaks.admin("clean_scan", wait=20, keep=cleaner.KEEP)
            for cid, v in ((r or {}).get("scan") or {}).items():
                if cid in res:
                    res[cid].update(bytes=v["bytes"], files=v["files"], known=v["known"],
                                    partial=bool(v.get("partial")))
        CLEAN["scan"] = time.time()
        cats = [dict(id=cid, **v) for cid, v in res.items()]
        drives = sorted({os.path.splitdrive(r)[0].upper() + "\\" for c in cleaner.CATS.values() for r in cleaner._expand(c)}
                        | {cleaner.SYSDRIVE.upper()})
        return {"cats": cats, "groups": cleaner.GROUPS, "left_out": cleaner.LEFT_OUT, "admin": admin,
                "last": store.get("clean:last"), "total": store.get("clean:total") or 0,
                "drives": [{"drive": d, "free": shutil.disk_usage(d).free, "size": shutil.disk_usage(d).total}
                           for d in drives if os.path.exists(d)]}

    def clean_start(self, ids):
        ids = [i for i in ids if i in cleaner.CATS]
        with CLEAN_LOCK:
            if CLEAN["running"]:
                return clean_state()
            if OPT["running"]:
                return {"error": f"Windows is optimizing drive {OPT['letter']}. Clean when it's done."}
            if ids:
                CLEAN.update(running=True, step=None, result=None, started=time.time())
        if ids:
            threading.Thread(target=clean_worker, args=(ids,), daemon=True, name="clean").start()
        return clean_state()

    def clean_state(self):
        return clean_state()

    # -- startup apps, drivers, backup ---------------------------------------------
    def startup_apps(self):
        import startup_launch
        return {"apps": startup_launch.listing(), "admin": tweaks.admin_ready(),
                "delay_boot": startup_launch.shortcut_ready(STARTUP_LNK)}

    def startup_delay_prepare(self, entry, seconds, token):
        import startup_launch
        return startup_launch.prepare(entry, seconds, token)

    def startup_delay_set(self, entry, seconds, token):
        import startup_launch
        return startup_launch.configure(entry, seconds, token)

    def startup_set(self, id_, on):
        if id_.startswith("HKLM|"):
            r = tweaks.admin("startup_set", id=id_, on=bool(on))
            return bool(r and r.get("ok"))
        import startup
        ok = startup.set_enabled(id_, bool(on))
        if (ok and not on and id_.casefold() == "hkcu|startupfolder|lanes.lnk"
                and "startup_launch" in sys.modules):
            sys.modules["startup_launch"].stop()
        return ok

    def driver(self, force=False):
        """Graphics cards and drivers; for NVIDIA also the newest driver, looked up at most once a day."""
        cards, installed = hw.gpus(), gpu.driver() if gpu.stats() else None
        cached = store.get("driver_check") or {}
        latest, err = cached.get("latest"), None
        if installed and (force or time.time() - cached.get("t", 0) > 86400 or cached.get("card") != gpu.name()):
            try:
                latest = hw.latest_nvidia(gpu.name())
                store.put("driver_check", {"t": time.time(), "card": gpu.name(), "latest": latest})
            except Exception as e:  # offline: say so, keep the last answer
                err = "Couldn't reach NVIDIA" if not latest else None
        newer = bool(installed and latest and tuple(map(int, latest["version"].split("."))) >
                     tuple(map(int, installed.split("."))))
        return {"cards": cards, "installed": installed, "latest": latest, "newer": newer, "error": err,
                "checked": time.strftime("%d %b %H:%M", time.localtime(store.get("driver_check")["t"]))
                if store.get("driver_check") else None}

    # -- help: problem reports and the first-run guide --------------------------------
    def problem_report(self):
        """What a "Report a problem" issue would say: versions, hardware and the last errors, with the user's name,
        PC name and email-like text taken out. Nothing is sent: the page shows it, the user opens GitHub and posts."""
        import checkup
        import platform, re, urllib.parse
        w = checkup.windows()
        b = checkup.board()
        cpu = checkup._reg(r"HARDWARE\DESCRIPTION\System\CentralProcessor\0", "ProcessorNameString")
        cards = ", ".join(c["name"] for c in hw.gpus()) or "none found"
        log = ""
        if CRASH_LOG.exists():
            entries = CRASH_LOG.read_text(encoding="utf-8", errors="replace").split("--- ")
            # only this version's errors: older builds' crashes say nothing about the one being reported
            mine = [e for e in entries if e.split(maxsplit=3)[2:3] == [VERSION]]
            log = "".join("--- " + e for e in mine[-3:])
        text = (f"Lanes {VERSION}\n{w['name']} {w['release']} (build {w['build']})\nCPU: {cpu.strip()}\n"
                f"Graphics: {cards}\nBoard: {b['maker']} {b['model']}, BIOS {b['bios']}\n")
        if log:
            text += "\nLast errors:\n" + log[-2500:]
        text = scrub(text)
        body = ("**What happened?**\n(Describe what you did and what went wrong.)\n\n**Details from Lanes**\n```\n"
                + text + "\n```\n")
        url = f"https://github.com/{updater.REPO}/issues/new?" + urllib.parse.urlencode(
            {"title": f"Problem in Lanes {VERSION}", "body": body[:6000]})
        return {"text": text, "url": url, "has_errors": bool(log)}

    def crash_notice(self, seen=False):
        """True when errors were logged since the user last looked. seen=True marks them as looked at."""
        size = CRASH_LOG.stat().st_size if CRASH_LOG.exists() else 0
        if seen:
            store.put("crash_seen", size)
        return size > (store.get("crash_seen") or 0)

    def guide(self, done=None):
        """The first-run guide: shown until the user finishes or skips it once."""
        if done is not None:
            store.put("guide_done", bool(done))
        return bool(store.get("guide_done"))

    def checkup(self, force=False, updates=True):
        """BIOS, chipset and Windows (instant, read now), plus Windows Update and problem devices: asked at most
        once a day unless force, because Windows' own search takes 10 to 60 seconds."""
        import checkup
        out = checkup.check(do_updates=False)
        cached = store.get("checkup_updates") or {}
        if updates and (force or time.time() - cached.get("t", 0) > 86400):
            cached = {**checkup.updates(), "t": time.time()}
            if not cached.get("error"):
                store.put("checkup_updates", cached)
        if cached:
            out.update(updates=cached.get("updates", []), devices=cached.get("devices", []),
                       reboot=cached.get("reboot", False), error=cached.get("error"),
                       checked=time.strftime("%d %b %H:%M", time.localtime(cached["t"])))
        return out

    def recovery210_snapshot(self):
        import file_power
        import recovery210
        return recovery210.snapshot(file_power.busy())

    def alerts220_snapshot(self):
        import file_power
        import recovery210
        return self._alerts220.snapshot(
            lambda: recovery210.snapshot(file_power.busy(), include_backups=False), self._drive_level)

    def alerts220_set_state(self, ident, state):
        return self._alerts220.set_state(ident, state)

    def recovery220_status(self):
        import recovery220
        return recovery220.status()

    def recovery220_validate(self, name):
        import recovery220
        return recovery220.validate(name)

    def recovery220_preview(self, name):
        return _recovery220().preview(name)

    def recovery220_discard(self, token):
        _recovery220().discard(token)

    def recovery220_restore(self, token, confirmed):
        return _recovery220().restore(token, confirmed)

    def backup_status(self):
        return dict(store.backup_status(), schedule=self._backup_schedule.status())

    def backup_schedule_set(self, enabled):
        return self._backup_schedule.set_enabled(enabled)

    def history_backups(self):
        try:
            return {"names": store.history_backups()}
        except (OSError, ValueError):
            return {"message": "Could not list automatic backups."}

    def recover_history(self, name):
        try:
            added = store.recover_history(name)
        except ValueError as exc:
            return str(exc)
        except (OSError, sqlite3.Error):
            return "Could not save recovered sessions. Nothing changed."
        if not added:
            return "All sessions from this backup are already present."
        return f"Recovered {added} {'session' if added == 1 else 'sessions'}."

    def history_limit(self, limit):
        return store.set_history_limit(limit)

    def open_backups(self):
        folder = store.DB.parent / "backups"
        folder.mkdir(exist_ok=True)
        os.startfile(str(folder))

    def backup_export(self):
        import webview
        name = f"lanes-backup-{time.strftime('%Y-%m-%d')}.db"
        r = self._window.create_file_dialog(webview.FileDialog.SAVE, save_filename=name,
                                            file_types=("Lanes backup (*.db)",))
        path = r if isinstance(r, str) else (r[0] if r else None)
        if not path:
            return None
        store.backup(path)
        return f"Saved to {path}"

    def backup_import(self):
        import webview
        r = self._window.create_file_dialog(webview.FileDialog.OPEN, file_types=("Lanes backup (*.db)", "All files (*.*)"))
        if not r:
            return None
        try:
            saved = store.restore(r if isinstance(r, str) else r[0])
        except store.RestoreError as exc:
            return str(exc)
        except Exception:
            return "That file isn't a Lanes backup. Nothing changed."
        self._load_drive_alerts()
        return f"Restored settings and history. Your previous database is in Open backups as {saved.name}."

    def log_error(self, text):
        log_crash("page", str(text)[:4000])

    def open_link(self, url):
        """Only official pages (GitHub, NVIDIA, AMD, Intel, board makers) and Windows' own Update and Device Manager."""
        import checkup
        from urllib.parse import urlparse
        u = urlparse(url)
        # the whole address part must be one of ours: "https://bad.site\\@github.com" opens bad.site in a browser
        if url in checkup.LINK_SPECIAL or (u.scheme == "https" and u.netloc.lower() in checkup.LINK_HOSTS and "\\" not in url):
            os.startfile(url)


_RECOVERY220 = None
_RECOVERY220_LOCK = threading.Lock()


def _recovery220():
    import recovery220

    global _RECOVERY220
    with _RECOVERY220_LOCK:
        if _RECOVERY220 is None:
            _RECOVERY220 = recovery220.Recovery()
        return _RECOVERY220


API = Api()
TRAY, ACTIONS, TOLD = [], queue.Queue(), [False]


CLEAN = {"running": False, "step": None, "result": None, "started": None, "scan": None}


OPT = {"running": False, "letter": None, "why": None, "done": None}
CLEAN_LOCK = threading.Lock()  # one at a time: both use the admin task's single cleaner job


def optimize_worker(cid):
    why = None
    try:
        why = admin_clean([cid])[cid].get("why")
    except Exception as e:
        log_crash("optimize", repr(e))
        why = repr(e)[:200]
    OPT.update(running=False, why=why, done=time.time())


def clean_state():
    st = dict(CLEAN)
    st["step_name"] = cleaner.CATS.get(st["step"] or "", {}).get("name")
    return st


def admin_clean(adm):
    """Hand these places to the admin task's cleaner process and wait for its result."""
    if tweaks.admin_old():  # an older helper knows neither the keep list nor optimize
        return {i: dict(freed=0, files=0, skipped=0, why="update the admin helper in Settings first") for i in adm}
    CLEAN["step"] = adm[0]
    r = tweaks.admin("clean", wait=60, _cancel=True, ids=adm, keep=cleaner.KEEP)  # no answer: the request is taken back
    if r and r.get("ok") is False:
        return {i: dict(freed=0, files=0, skipped=0, why=r.get("why") or "Cleanup could not start.") for i in adm}
    t = f"{r['t']:.6f}" if r else None
    t0, end = time.time(), time.time() + 2 * 3600  # DISM can take a long time on an old install
    if any(cleaner.drive_of(i) for i in adm):
        end = t0 + cleaner.OPTIMIZE_MAX_S + 300
    got, seen = None, False
    while r and time.time() < end:
        try:
            j = json.loads((tweaks.ADMIN_NOTES / "clean_result.json").read_text())
            if f"{j.get('t', 0):.6f}" == t:
                got = j["result"]
                break
        except (OSError, ValueError, TypeError):
            pass
        try:
            pr = json.loads((tweaks.ADMIN_NOTES / "clean_progress.json").read_text())
            if f"{pr.get('t', 0):.6f}" == t:
                CLEAN["step"], seen = pr.get("step"), True
        except (OSError, ValueError, TypeError):
            pass
        if not seen and time.time() - t0 > 900:  # it never began
            break
        time.sleep(1)
    why = "the admin task didn't start, so nothing here was done" if not r else \
        "the admin task stopped answering; scan again to see what is left"
    got = got if isinstance(got, dict) else {}
    return {i: got[i] if isinstance(got.get(i), dict) else dict(freed=0, files=0, skipped=0, why=why) for i in adm}


def clean_worker(ids):
    """Clean what this user can, then hand the admin places to the admin task's cleaner process and wait for it."""
    user = [i for i in ids if not cleaner.CATS[i].get("admin")]
    adm = [i for i in ids if cleaner.CATS[i].get("admin")]
    res = {}
    try:
        cleaner.set_keep(tobin.keep_list())
        res.update(cleaner.clean(user, progress=lambda cid: CLEAN.update(step=cid)))
        if adm and not tweaks.admin_ready():
            res.update({i: dict(freed=0, files=0, skipped=0, why="needs admin tweaks") for i in adm})
        elif adm:
            res.update(admin_clean(adm))
    except Exception as e:
        log_crash("clean", repr(e))
        res.update({i: dict(freed=0, files=0, skipped=0, why=repr(e)[:200]) for i in ids if i not in res})
    freed = sum(v.get("freed", 0) for v in res.values())
    last = {"t": time.time(), "freed": freed, "result": res,
            "names": {i: cleaner.CATS[i]["name"] for i in res}}
    try:
        store.put("clean:last", last)
        store.put("clean:total", (store.get("clean:total") or 0) + freed)
    except Exception as e:
        log_crash("cleanup history", repr(e))
    finally:
        CLEAN.update(running=False, step=None, result=last)


POMO = {"phase": None, "ends": None, "work": 25, "brk": 5, "off_since": None}
POMO_WAKE = threading.Event()


def pomo_state():
    today = store.get(f"pomo:{time.strftime('%Y-%m-%d')}") or {}
    week = [(store.get(f"pomo:{time.strftime('%Y-%m-%d', time.localtime(time.time() - d * 86400))}") or {}).get("blocks", 0)
            for d in range(6, -1, -1)]
    left = max(0, round(POMO["ends"] - time.time())) if POMO.get("ends") else None
    return {"phase": POMO["phase"], "left": left, "work": POMO["work"], "brk": POMO["brk"],
            "blocks": today.get("blocks", 0), "mins": today.get("mins", 0), "week": week}


def pomo_thread():
    """25/5 blocks: Focus on for each work block, off for each break. Turning Focus off yourself stops the timer."""
    while not QUITTING[0]:
        if POMO["phase"] is None:
            POMO_WAKE.wait()
            POMO_WAKE.clear()
            continue
        time.sleep(1)
        if QUITTING[0]:
            return
        try:
            ph, now = POMO["phase"], time.time()
            if ph == "work" and lanes.ACTIVE != "Focus":
                POMO["off_since"] = POMO["off_since"] or now
                if now - POMO["off_since"] > 3:
                    POMO.update(phase=None, ends=None)
                continue
            POMO["off_since"] = None
            if ph == "work" and now >= POMO["ends"]:
                key = f"pomo:{time.strftime('%Y-%m-%d')}"
                t = store.get(key) or {}
                store.put(key, {"blocks": t.get("blocks", 0) + 1, "mins": t.get("mins", 0) + POMO["work"]})
                POMO.update(phase="break", ends=now + POMO["brk"] * 60)
                API.activate(None)
                notify(f"Block done. {POMO['brk']} minute break.")
            elif ph == "break" and now >= POMO["ends"]:
                notify("Break over. Focus is back on.")
                POMO.update(phase="work", ends=now + POMO["work"] * 60)
                API.activate("Focus")
        except Exception as e:
            log_crash("focus timer", repr(e))


def heat_thread():
    """Overheating warning, only when no mode is on (in a mode it goes in the session report instead)."""
    import local_tools
    reminder=power_policy.Reminder()
    alert_at = 0
    streak, last = 0, 0.0
    while not QUITTING[0]:
        time.sleep(5)
        try:
            if not QUITTING[0]:
                try:
                    status=power_policy.portable_battery()
                    API._power_tick(status)
                    alert=reminder.check(store.get("charge_alert",0),status,lanes.ACTIVE or not TRAY)
                    if alert:
                        notify(alert)
                except Exception as e:
                    lanes.log(f"Power monitor: {e!r}")
                try:
                    sound_modes.sync_sessions()
                except Exception:
                    pass  # A disconnected endpoint must not stop thermal checks.
                API._drive_alert_tick()
            if not lanes.ACTIVE and time.monotonic() >= alert_at:
                problems=local_tools.device_alerts()
                alert_at=time.monotonic()+(900 if problems else 60)
                if problems:
                    notify(" ".join(problems))
            h = hw.heat()
            busy_cpu = psutil.cpu_percent(None) > 50
            bad = h["gpu_hot"] or h["gpu_slowing"] or (h["cpu_slowing"] and busy_cpu)
            streak = streak + 1 if bad else 0
            if streak >= 6 and time.time() - last > 900:  # 30 s in a row, at most every 15 min
                last = time.time()
                if h["gpu_hot"] or h["gpu_slowing"]:
                    notify(f"Your GPU is at {h['gpu_temp']}°C and slowing itself down to cool off. "
                           "Check its fans and the airflow in your case.")
                else:
                    notify(f"Windows is holding your CPU at {h['cpu_limit']}% of its speed (heat or power limit). "
                           "Check the CPU cooler and your power plan.")
        except Exception as e:
            log_crash("heat check", repr(e))


def notify(msg):
    """Tray pop-up, never while a mode is on: Focus and Gaming mean nothing interrupts, Lanes included."""
    if TRAY and not lanes.ACTIVE:
        TRAY[0].notify(msg, "Lanes")
        return True
    return False


def tray_refresh():
    if TRAY:
        TRAY[0].update_menu()


def replay_busy():
    return replay.busy()


def stop_replay():
    # A hidden window must invalidate a pending consent dialog too.
    try:
        if API._replay_lock.locked() or API._replay_until or replay_busy():
            API.replay_stop()
    except Exception as exc:
        log_crash("stop replay", repr(exc))
        try:
            replay.shutdown()
        except Exception as failure:
            log_crash("replay shutdown", repr(failure))


def stop_private_inputs():
    """The window can disappear without the browser reporting visibilitychange."""
    try:
        stop_replay()
    finally:
        API.write_cancel()


def page_busy():
    phone_service = sys.modules.get("phone")
    server = getattr(phone_service, "_server", None)
    conversion = getattr(sys.modules.get("convert"), "_S", {})
    files = getattr(sys.modules.get("filer"), "_JOB", {})
    speed_test = getattr(sys.modules.get("speed"), "_S", {})
    return bool(COMMANDS.waits or AI.waits or recorder._S["state"] or replay_busy() or
                (server and (server.pending or server.receiving or phone_service.moving())) or
                ("archive_jobs" in sys.modules and sys.modules["archive_jobs"].busy()) or
                ("file_power" in sys.modules and sys.modules["file_power"].busy()) or
                conversion.get("running") or files.get("running") or speed_test.get("running") or
                dltools.STATE["busy"] or fetch._busy_jobs() or
                any(j.get("state") in ("running", "metadata", "sharing", "waiting")
                    for j in list((torrents._jobs or {}).values())))


def show_window():
    w = API._window
    if w:
        page = API._page
        with page.lock:
            if page.stopped:
                return
            page.show()
            try:
                ctypes.windll.user32.SetForegroundWindow(w.native.Handle.ToInt32())
            except Exception:  # bringing it forward is a nicety; showing it is what matters
                pass


def hide_window():
    if not TRAY:
        stop_private_inputs()
        return API._window.minimize()
    API._page.hide()
    if not TOLD[0]:
        TOLD[0] = True
        notify("Still running by the clock. Ctrl+Alt+L opens it, Ctrl+Alt+G toggles Gaming.")


_exit_lock = threading.Lock()


def request_exit():
    threading.Thread(target=quit_all, daemon=True).start()


def ram_thread():
    """Free RAM when it runs low, if the user asked for that."""
    while not QUITTING[0]:
        time.sleep(15)
        try:
            said = ramkeep.tick()
            if said:
                notify(said)
        except Exception as e:
            lanes.log(f"RAM watch: {e!r}")


def in_game():
    """A game's mode is on: indexing pauses and no new download starts."""
    st = lanes.load(lanes.STATE, {})
    name = st.get("profile")
    return bool(API.running() and name and
                (name in lanes.GAME_MODES or (st.get("session") or {}).get("gaming")))


def downloads_ended():
    """Every download has ended and the PC will sleep or shut down: show the countdown and its Cancel button."""
    if API._window:
        show_window()
        API._page.send("goTab('downloads')")


def power_down(what):
    """Sleep or shut down as the user asked. Shutting down doesn't force apps, so unsaved work can still hold it up."""
    if what == "sleep":
        return "" if ctypes.WinDLL("powrprof").SetSuspendState(0, 0, 0) else "Windows wouldn't put the PC to sleep."
    r = subprocess.run([os.path.join(os.environ["SystemRoot"], "System32", "shutdown.exe"), "/s", "/t", "0"], capture_output=True, creationflags=0x08000000)
    return "Windows wouldn't shut the PC down." if r.returncode else ""


def keep_index():
    """Look for changed files every half hour while Lanes is open, starting a minute after it opens."""
    time.sleep(60)
    while not QUITTING[0]:
        try:
            if finder.roots() and not in_game():
                finder.update()
        except Exception as e:
            log_crash("search updates", repr(e))
        time.sleep(60)


def cli_ask(q):
    """A command wants something that needs the user's yes: bring Lanes forward and ask."""
    show_window()
    API._page.send(f"window.cliAsk({json.dumps(q)})")


def ai_asks(q):
    """An AI app wants something that needs the user's yes."""
    show_window()
    API._page.send(f"window.aiAsk({json.dumps(q)})")


def phone_asks():
    """A phone wants to join or send something: bring Lanes forward, where the question is."""
    show_window()
    API._page.send("goTab('phone')")


def add_link(link, page=""):
    """A link sent from outside Lanes' window. "" or why not."""
    try:
        page = fetch.check_url(page) if page and page != link else ""
    except ValueError:
        page = ""
    return fetch.add(link, "best", auto=True, ref=page)


REC_OURS = [False]  # the recording was started from Lanes' window, which hid itself


def recorded(name, error):
    """A recording ended, or was never started because the user pressed Esc."""
    if REC_OURS[0]:
        REC_OURS[0] = False
        if not in_game():
            show_window()
    elif name or error:
        tell(error or f"Saved: {name}")


def tell(msg):
    """An answer to a key just pressed: shown in any mode but a game's."""
    if TRAY and not in_game():
        TRAY[0].notify(msg, "Lanes")


def browser_switch():
    """Make the right-click match its setting."""
    with BROWSER_BUSY:
        BROWSER.error = ""
        try:
            if store.get("browser_link"):
                browserlink.hook()
                BROWSER.start()
            else:
                BROWSER.stop()
                browserlink.unhook()
        except Exception as e:
            BROWSER.error = str(e) if isinstance(e, RuntimeError) else f"Windows didn't allow it: {e}"
            log_crash("browser button", repr(e))


def cli_switch():
    """Make the command line match the setting: starter, PATH, key and channel, or none of them."""
    with CLI_BUSY:
        COMMANDS.error = ""
        try:
            if store.get("cli"):
                CLI_KIND[0] = cli.hook()
                COMMANDS.start()
            else:
                COMMANDS.stop()
                cli.unhook()
        except Exception as e:
            COMMANDS.error = str(e) if isinstance(e, RuntimeError) else f"Windows didn't allow it: {e}"
            log_crash("command line", repr(e))


def keep_tidy():
    """New files in Downloads: counted or tidied, never while a game's mode is on."""
    time.sleep(30)
    while not QUITTING[0]:
        try:
            said = tidy.tick(in_game())
            if said:
                notify(said)
        except Exception as e:
            log_crash("tidy", repr(e))
        time.sleep(20)


def keep_boxes():
    """The desktop boxes: shown while Lanes runs, gone while a game's mode is on."""
    while not QUITTING[0]:
        try:
            boxes.tick(BOXES_OFF[0] or in_game())
            if in_game():  # nothing of Lanes stays over a game, and nothing films it
                stop_replay()
                shots.stop()
                recorder.stop()
                recorder.stop_scenes()
        except Exception as exc:
            log_crash("boxes", repr(exc))
        time.sleep(3)
    boxes.stop()


def quit_all():
    if not _exit_lock.acquire(blocking=False):
        return
    def attempt(label, fn, *args):
        try:
            fn(*args)
        except Exception as exc:
            log_crash("quit " + label, repr(exc))
    try:
        attempt("shortcuts", action_keys.request_stop)
        attempt("instant replay", replay.shutdown)
        attempt("dictation", API.write_cancel)
        if getattr(API, "_page", None):
            attempt("tray timer", API._page.stop)
        if "vpn_retry" in sys.modules:
            attempt("VPN reconnect", sys.modules["vpn_retry"].stop)
        if "startup_launch" in sys.modules:
            attempt("startup delays", sys.modules["startup_launch"].stop)
        attempt("daily backup", API._backup_schedule.stop)
        if "endpoint_tools" in sys.modules:
            attempt("reconnect", lambda: __import__("endpoint_tools").cancel_all())
        attempt("search", finder.stop)
        attempt("downloads", fetch.stop)
        attempt("tidy", tidy.stop)
        attempt("screenshots", shots.stop)
        if "clipboard_history" in sys.modules:
            attempt("clipboard", sys.modules["clipboard_history"].shutdown)
        if "archive_jobs" in sys.modules:
            attempt("archives", sys.modules["archive_jobs"].shutdown)
        if "file_power" in sys.modules:
            attempt("backups", sys.modules["file_power"].shutdown)
        if "timeline220" in sys.modules:
            attempt("performance timeline", sys.modules["timeline220"].RECORDER.close)
        if "filer" in sys.modules:
            attempt("files", lambda: filer.stop())
        if "convert" in sys.modules:
            attempt("convert", lambda: convert.stop())
        if "apphub" in sys.modules:
            attempt("apps", lambda: sys.modules["apphub"].stop())
        attempt("torrents", torrents.stop)
        attempt("proxies", proxies.stop)
        attempt("ai apps", AI.stop)
        if "phone" in sys.modules:
            attempt("phone", lambda: phone.stop())
        attempt("recording", recorder.stop)
        attempt("stills", recorder.stop_scenes)
        attempt("commands", COMMANDS.stop)
        attempt("browser button", BROWSER.stop)
        BOXES_OFF[0] = True
        attempt("boxes", boxes.tick, True)
        attempt("devices", device_sessions.shutdown)
        attempt("gpu_fan", lambda: store.get("nv_fan_override") and __import__("hardware_controls").desktop_gpu_fan(undo=True))
        attempt("wake", pc_platform.awake.update, 0)
        attempt("meter", controls.close_meter)
        attempt("temperatures", temps.save)
        attempt("screens", monitors.release_layers)
        attempt("refresh rate", native_tray.RATE.recover)
        attempt("apps", lanes.release)
        held = list(lanes.JOBS_HELD)
        def resume_jobs():
            failed = lanes.resume(held)
            lanes.job_hold(set(held) - failed, False)
        attempt("jobs", resume_jobs)
        API._manual.clear()
    finally:
        lanes.STOP.set()
        if API.running():
            attempt("engine", API._thread.join, 10)
        QUITTING[0] = True
        POMO_WAKE.set()
        if TRAY:
            attempt("tray", TRAY[0].stop)
        page = getattr(API, "_page", None)
        while True:
            try:
                if page is None:
                    API._window.destroy()
                else:
                    page.destroy()
                break
            except Exception as exc:
                log_crash("quit window", repr(exc))
                if __name__ != "__main__" or "--selftest" in sys.argv:
                    _exit_lock.release()
                    break
                answer = ctypes.windll.user32.MessageBoxW(
                    None, "Lanes couldn't finish closing. Wait and try again?\n\n"
                    "Choose No to exit immediately. Unfinished changes may be lost.",
                    "Lanes", 0x04 | 0x30 | 0x10000)  # Yes/No, warning, foreground
                if answer == 7:  # IDNO only, never on dialog failure
                    os._exit(1)
                if not answer:
                    time.sleep(1)


COMMANDS = cli.Serve(API, in_game, cli_ask, VERSION)
AI = aihelp.Control(API, in_game, ai_asks)
BROWSER, BROWSER_BUSY = browserlink.Link(add_link), threading.Lock()
CLI_BUSY, CLI_KIND = threading.Lock(), [""]
QUITTING = [False]
BOXES_OFF = [False]  # Lanes is quitting


def hotkey_thread():
    """Global Ctrl+Alt hotkeys via RegisterHotKey."""
    from ctypes import wintypes
    u = ctypes.windll.user32
    keys, taken = list(HOTKEYS), []
    owned = set()
    def stopping():
        return QUITTING[0] or _exit_lock.locked()
    try:
        for i, k in enumerate(keys, 1):
            if stopping():
                return
            if _types_a_letter(ord(k)):  # not registered: the user needs that key to type
                HOTKEYS_OFF.append({"key": f"Ctrl+Alt+{k}", "why": "letter"})
            elif not u.RegisterHotKey(None, i, 0x0001 | 0x0002 | 0x4000, ord(k)):  # ALT | CONTROL | NOREPEAT
                if not _types_a_letter(ord(k),True) and u.RegisterHotKey(None,i,0x4007,ord(k)):
                    owned.add(i)
                    HOTKEYS_SHIFT.append(k)
                    continue
                taken.append(f"Ctrl+Alt+{k}")
                HOTKEYS_OFF.append({"key": f"Ctrl+Alt+{k}", "why": "taken"})
            else:
                owned.add(i)
        HOTKEYS_TAKEN.extend(taken)
        action_keys.initialize(u,lambda slot: None if stopping() else ACTIONS.put(("sequence",slot)))
        if stopping():
            return
        if store.get("quick_search_hotkey") is True:
            try:
                if _types_a_letter(ord("K")):
                    HOTKEYS_OFF.append({"key":"Ctrl+Alt+K","why":"letter"})
                else:
                    action_keys.search_binding(u,True,persist=False)
            except ValueError:
                HOTKEYS_OFF.append({"key":"Ctrl+Alt+K","why":"taken"})
        HOTKEYS_READY.set()
        msg = wintypes.MSG()
        while not stopping() and u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if stopping():
                break
            if msg.message==action_keys.REFRESH:
                action_keys.process(u, stopping=stopping)
            elif msg.message==0x0312:
                if "--selftest" in sys.argv:
                    continue  # the trial dispatches its own actions, never the user's keystrokes
                if msg.wParam in owned:
                    if HOTKEYS[keys[msg.wParam-1]] in ("page","copied"):  # the window in front now, not when its turn comes
                        API.grab(HOTKEYS[keys[msg.wParam-1]])
                    elif HOTKEYS[keys[msg.wParam-1]]=="shot":  # a menu that is open now is still open
                        API.shot_key()
                    else:
                        ACTIONS.put(("hotkey",keys[msg.wParam-1]))
                elif msg.wParam == action_keys.SEARCH_ID and action_keys.SEARCH_BOUND:
                    ACTIONS.put(("quick_search",None))
                elif msg.wParam-action_keys.ID_BASE in action_keys.BOUND:
                    ACTIONS.put(("sequence",msg.wParam-action_keys.ID_BASE))
    finally:
        # Windows bindings belong to this thread. Never release another owner's IDs.
        for identifier in owned:
            if not u.UnregisterHotKey(None, identifier):
                log_crash("shortcut release", str(identifier))
        action_keys.release_all(u)



HOTKEYS_READY = threading.Event()
HOTKEYS_SHIFT = []
HOTKEYS_TAKEN = []
HOTKEYS_OFF = []  # [{key, why: "letter" | "taken"}] hotkeys that aren't working this run, shown once in the window


def _types_a_letter(vk, shift=False):
    """On keyboards with an AltGr key (most outside the US), Ctrl+Alt+letter is how some characters are typed
    (AltGr+L is the Polish l-stroke, AltGr+G a Greek letter...). A hotkey there would swallow the character."""
    u = ctypes.windll.user32
    try:
        u.GetKeyboardLayout.restype = ctypes.c_void_p
        state = (ctypes.c_ubyte * 256)()
        state[0x11] = state[0x12] = 0x80  # Ctrl and Alt held
        if shift:
            state[0x10]=0x80
        buf = ctypes.create_unicode_buffer(8)
        n = u.ToUnicodeEx(vk, u.MapVirtualKeyW(vk, 0), state, buf, 8, 4, ctypes.c_void_p(u.GetKeyboardLayout(0)))
        return n != 0  # a character, or a dead key waiting for the next one
    except Exception:
        return False


def action_thread():
    """Run tray and hotkey actions one at a time."""
    while True:
        kind, arg = ACTIONS.get()
        if QUITTING[0] or _exit_lock.locked():
            return
        try:
            target = HOTKEYS.get(arg) if kind == "hotkey" else arg
            if kind in ("sequence", "side_sequence"):
                try:
                    if kind == "side_sequence" and not API._editor_visible():
                        continue
                    media = API._trusted_playback if kind == "sequence" else API.playback
                    action_keys.execute(arg, API, show_window, playback=media,
                                        stopping=lambda: QUITTING[0] or _exit_lock.locked())
                except Exception as exc:
                    notify("Shortcut stopped. "+str(exc)[:120])
            elif kind == "show" or target == "show":
                show_window()
            elif kind == "ram" or target == "ram":
                notify(ramkeep.free())
            elif kind == "quick_search":
                show_window()
                if not QUITTING[0] and not _exit_lock.locked():
                    API._page.send("window.requestQuickSearch()")
            elif kind == "quick":
                show_window()
                if not QUITTING[0] and not _exit_lock.locked():
                    API._page.send("window.openQuick()")
            elif kind == "quit":
                quit_all()
                return
            elif kind in ("mode", "hotkey"):
                API.activate(None if target is None or lanes.ACTIVE == target else target)
                if kind == "hotkey":
                    notify("Mode off")  # silent when a mode just turned on: that's the point of it
        except Exception as e:  # one bad action must not kill the tray
            print(f"action {kind}: {e!r}")


class _TrayArtwork:
    """pystray on Windows serializes its image with save(stream, format="ICO")."""
    def __init__(self, data):
        self.data = data

    def save(self, stream, format):
        if format.upper() != "ICO":
            raise ValueError("Expected a Windows icon")
        stream.write(self.data)


def _tray_artwork():
    # Keep the original DPI variants. Check that Windows can load the file
    # with pystray's flags before relying on it for access to a hidden window.
    try:
        user32 = ctypes.WinDLL("user32")
        user32.LoadImageW.restype = ctypes.c_void_p
        handle = user32.LoadImageW(None, str(ICON), 1, 0, 0, 0x50)  # IMAGE_ICON, DEFAULTSIZE | LOADFROMFILE
        if handle:
            user32.DestroyIcon(ctypes.c_void_p(handle))
            return _TrayArtwork(ICON.read_bytes())
    except OSError:
        pass
    from PIL import Image
    try:
        with Image.open(LOGO) as source:
            return source.resize((64, 64), Image.Resampling.LANCZOS)
    except (OSError, ValueError):
        return Image.new("RGB", (64, 64), "#3e63dd")


def tray_thread():
    try:
        import pystray
        art = _tray_artwork()
    except ImportError:
        return
    def mode_item(name):
        return pystray.MenuItem(name, lambda: ACTIONS.put(("mode", name)),
                                checked=lambda _: lanes.ACTIVE == name, radio=True)
    def modes():
        return [mode_item(n) for n in lanes.profiles()] + [
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Off", lambda: ACTIONS.put(("mode", None)), checked=lambda _: lanes.ACTIVE is None,
                             radio=True)]
    menu = pystray.Menu(pystray.MenuItem("Open Lanes", lambda: ACTIONS.put(("show", None)), default=True),
                        pystray.MenuItem("Quick controls", lambda: ACTIONS.put(("quick", None))),
                        pystray.MenuItem("Stop instant replay", stop_replay, visible=lambda _: replay_busy()),
                        pystray.MenuItem("Free RAM", lambda: ACTIONS.put(("ram", None))),
                        pystray.MenuItem("Mode", pystray.Menu(modes)),
                        pystray.Menu.SEPARATOR,
                        pystray.MenuItem("Quit", request_exit))
    icon = pystray.Icon("Lanes", art, "Lanes", menu)
    TRAY.append(icon)
    threading.Thread(target=show_in_tray, daemon=True).start()
    icon.run()


def show_in_tray():
    """Windows 11 tucks a new tray icon away under the ^ arrow. Show Lanes' icon on the taskbar once; if the user
    has made a choice for it (IsPromoted set either way), that choice stands."""
    if not getattr(sys, "frozen", False):
        return  # from source the icon belongs to python.exe: leave Python's setting alone
    import winreg
    me = Path(sys.executable).resolve()
    root = r"Control Panel\NotifyIconSettings"
    for _ in range(30):  # Windows writes the entry a moment after the icon first appears
        time.sleep(2)
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, root) as k:
                subs = [winreg.EnumKey(k, i) for i in range(winreg.QueryInfoKey(k)[0])]
            for sub in subs:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"{root}\{sub}", 0,
                                    winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
                    try:
                        path = Path(winreg.QueryValueEx(k, "ExecutablePath")[0])
                    except OSError:
                        continue
                    if path.name.lower() != me.name.lower() or path.resolve() != me:
                        continue
                    try:
                        winreg.QueryValueEx(k, "IsPromoted")
                    except FileNotFoundError:
                        winreg.SetValueEx(k, "IsPromoted", 0, winreg.REG_DWORD, 1)
                    return
        except OSError:
            continue


def update_thread():
    while not QUITTING[0]:
        try:
            if API.check_update():
                notify(f"Lanes {API._update['version']} is ready. Open Lanes to update.")
        except Exception as e:  # never let the update check bother the user
            print(f"update check: {e!r}")
        time.sleep(updater.EVERY)


def main():
    import webview
    if getattr(sys,"frozen",False) and "--selftest" not in sys.argv and Path(sys.executable).resolve()==(INSTALL_DIR/"Lanes.exe").resolve():
        import setup_files
        if any(INSTALL_DIR.glob(".lanes-retired-*.exe")):
            others=set(setup_files.running(INSTALL_DIR/"Lanes.exe"))-{os.getppid()}
            if others:
                msgbox("The update is installed. Quit the previous Lanes session from the system tray, then open Lanes again.")
                return
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Lanes.App")
    theme = lanes.load(UI_PREFS, {}).get("theme", "auto")
    dark = theme in ("dark", "black") or theme == "auto" and not _windows_light()
    if not _webview2() and "--selftest" not in sys.argv:
        msgbox("Lanes shows its window with Microsoft's WebView2 Runtime, and this PC doesn't seem to have it.\n\n"
               "It is free from Microsoft: search for \"WebView2 Runtime\" and install the Evergreen version, "
               "then open Lanes again.\n\nLanes will try to open anyway; the window may stay blank.")
    API._prior_home = pagecache.classic_home(lanes.HOME / "webview", store.get("guide_done"))
    w = webview.create_window("Lanes", str(WEB / "index.html"), js_api=API, width=1120, height=_fit_height(900),
                              min_size=(940, 600), background_color="#0e1015" if dark else "#f3f4f8",
                              hidden="--min" in sys.argv)
    if "--selftest" not in sys.argv:
        import window_placement
        window_placement.attach(w, lanes.HOME / "main-window.json", lanes.load, lanes.save, log_crash)
    API._window = w
    API._home_readings = HomeReadings(__file__)
    API._page = RestingPage(w, page_busy, log_crash, readings=API._home_readings,
                            release_early=API.performance220_release(), on_hide=stop_private_inputs, edit_menu=True)
    w.events.minimized += API._page.stop_media
    w.events.minimized += stop_private_inputs
    w.events.before_load += stop_private_inputs
    siteview.opener[0] = siteview.window(lambda address: webview.create_window(
        "Play the video for a few seconds, then close this window", address, width=1100, height=_fit_height(850)))
    reddit.opener[0] = reddit.window(lambda address: webview.create_window("Reddit: pass its check here if it asks, and Lanes takes it from there", address, width=1000, height=_fit_height(800)))

    def closing():  # X hides to the tray; Quit really exits
        stop_private_inputs()
        if QUITTING[0]:
            # An Alt+F4 during Quit must not bypass the pending bridge replies.
            page = getattr(API, "_page", None)
            return page is None or page.allow_close or bool(ctypes.windll.user32.GetSystemMetrics(0x2000))
        if ctypes.windll.user32.GetSystemMetrics(0x2000):  # Windows is shutting down or signing out
            if "startup_launch" in sys.modules:
                sys.modules["startup_launch"].stop()
            API._backup_schedule.stop()
            controls.close_meter()
            if "timeline220" in sys.modules:
                sys.modules["timeline220"].RECORDER.close()
            # don't hold it up, and put things back now: apps resumed, the mode's Windows changes undone
            QUITTING[0] = True
            POMO_WAKE.set()
            try:
                monitors.release_layers()
            except Exception:
                pass
            try:
                lanes.release()
                lanes.STOP.set()
                if API._thread:
                    API._thread.join(timeout=3)
            except Exception:
                pass
            return True
        threading.Thread(target=hide_window, daemon=True).start()
        return False
    w.events.closing += closing
    home = []

    def loaded():  # the window only ever shows Lanes' own page: a dropped file or a link can't take it over
        if "archive_jobs" in sys.modules:
            sys.modules["archive_jobs"].discard()
        try:
            url = w.get_current_url() or ""
        except Exception:
            return
        if not home:
            home.append(url)
            if "--min" in sys.argv:
                API._page.hide()
        elif url.split("/", 3)[:3] != home[0].split("/", 3)[:3]:
            w.load_url(home[0])
        try:  # files dropped on Files or Convert: the page can't see where they are, Windows tells Lanes
            w.dom.document.events.drop += dropped
        except Exception as exc:
            log_crash("drop", repr(exc))

    def dropped(e):
        paths = [f["pywebviewFullPath"] for f in (e.get("dataTransfer") or {}).get("files", []) if f.get("pywebviewFullPath")]
        if paths:
            API._page.send(f"filesDropped({json.dumps(paths)})")
    w.events.loaded += loaded
    API.start_stop()  # Lanes starts with the window
    API._load_drive_alerts()
    if "--selftest" not in sys.argv:
        if "--min" in sys.argv and "--sign-in" in sys.argv and STARTUP_LNK.is_file():
            try:
                import startup_launch
                if startup_launch.shortcut_ready(STARTUP_LNK):
                    startup_launch.boot(STARTUP_LNK)
            except Exception as exc:
                log_crash("Skipped startup delays", type(exc).__name__)
        API._backup_schedule.start()
        import timeline220
        timeline220.RECORDER.boot()
    if "--selftest" not in sys.argv and store.get("file_power_plan"):
        import file_power
        file_power.schedule()
    if (getattr(sys,"frozen",False) and "--selftest" not in sys.argv and
            Path(sys.executable).resolve()==(INSTALL_DIR/"Lanes.exe").resolve()):
        import setup_files
        setup_files.cleanup_retired(INSTALL_DIR)
        threading.Thread(target=setup_files.listen_for_upgrade,
                         args=(sys.executable,request_exit,lambda:QUITTING[0]),
                         daemon=True).start()
    elif HERE == INSTALL_DIR / "app" and "--selftest" not in sys.argv:  # installed with Python: Setup can ask it to quit
        import setup_files
        threading.Thread(target=setup_files.listen_for_upgrade,
                         args=(HERE / "lanes_app.pyw", request_exit, lambda: QUITTING[0]), daemon=True).start()
    for t in (hotkey_thread, tray_thread, action_thread, update_thread, pomo_thread, heat_thread, ram_thread, tidy_install,
              screen_thread, keep_index, keep_tidy, keep_boxes):
        threading.Thread(target=t, daemon=True).start()
    lanes.HOME.mkdir(parents=True, exist_ok=True)
    try:
        pagecache.fresh(lanes.HOME / "webview", VERSION)
    except Exception as e:  # the window still opens
        print(f"fresh pages: {e!r}")
    try:
        webview.start(storage_path=str(lanes.HOME / "webview"), private_mode=False, debug="--debug" in sys.argv,
                      http_port=page_port(42011 if "--selftest" in sys.argv else 42001),
                      icon=str(ICON) if ICON.exists() else None)  # else Windows shows pythonw.exe's Python icon
    finally:
        API._home_readings.close()


def _webview2():
    """Is the WebView2 Runtime installed? (Part of Windows 11; Windows 10 usually has it, not always.)"""
    import winreg
    guid = r"\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    for root, base in ((winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node"), (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE"),
                       (winreg.HKEY_CURRENT_USER, "Software")):
        try:
            with winreg.OpenKey(root, base + guid) as k:
                v = winreg.QueryValueEx(k, "pv")[0]
                if v and v != "0.0.0.0":
                    return True
        except OSError:
            pass
    return False


def _fit_height(want):
    """The window's starting height: what Lanes likes, or what the screen has (a 1080p laptop at 150% scaling
    has 720 rows, less the taskbar)."""
    from ctypes import wintypes
    u = ctypes.windll.user32
    try:
        r = wintypes.RECT()
        if not u.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0):  # SPI_GETWORKAREA
            return want
        scale = (u.GetDpiForSystem() or 96) / 96
        return int(max(600, min(want, (r.bottom - r.top) / scale - 30)))
    except Exception:
        return want


def screen_thread():
    """Each screen's picture goes back on at start, and again after Windows resets the colours (sleep, a display
    change). A curve a game or another app set is left alone."""
    first = True
    while not QUITTING[0]:
        try:
            monitors.keep_layers(first)
            first = False
        except Exception as e:
            lanes.log(f"screens: {e!r}")
        time.sleep(4)


def tidy_install():
    """A little after a good start: the copy kept by the last update can go, and Settings > Apps shows this
    version (an update replaces the exe; nothing else rewrites that entry)."""
    if "--selftest" in sys.argv:
        return  # A frozen trial must leave rollback files and Settings registration alone.
    time.sleep(60)
    if not getattr(sys, "frozen", False) or QUITTING[0]:
        return
    exe = Path(sys.executable)
    try:
        exe.with_name(exe.stem + ".old" + exe.suffix).unlink(missing_ok=True)
    except OSError:
        pass
    try:
        if exe.resolve() == (INSTALL_DIR / "Lanes.exe").resolve():
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
                if winreg.QueryValueEx(k, "DisplayVersion")[0] != VERSION:
                    winreg.SetValueEx(k, "DisplayVersion", 0, winreg.REG_SZ, VERSION)
    except OSError:
        pass


def page_port(want):
    """The page's local port. The same one each run keeps the saved theme (the browser stores it per address); if
    something else holds it (another copy of Lanes, another app), a free one, so the window never shows their page."""
    import socket
    for port in (want, 0):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
            except OSError:
                pass
    return None


def _test_profiles():
    """The native UI trial must not promote, suspend or auto-start user workloads."""
    return {name: {**p, "boost": [], "focus": False, "pause": [], "trigger": [],
                   "auto_games": False, "pause_heavy_jobs": False, "reserve_gb": 0,
                   "dnd": False, "power": False, "pause_updates": False, "purge_standby": False,
                   "measure": False, "free_ram": False, "calm_cpu": False, "limit_net": False,
                   "energy_saver": False, "power_policy": {}, "power_plan": None}
            for name, p in lanes.DEFAULT_PROFILES.items()}


def _test_shortcut():
    if any(str(n) in action_keys.load() for n in action_keys.SLOTS):
        return False
    for n in reversed(action_keys.SLOTS):
        try:
            row = API.key_assign(n, ["show"])
        except ValueError:
            continue
        removed = API.key_assign(n, [])
        return n in row["bound"] and n not in removed["bound"]
    return False


def selftest():
    """Exercise the native window and engine only in a disposable Windows environment.

    A temporary database cannot isolate system hotkeys, process inventory or integrations.
    """
    import installed
    report = Path(sys.argv[sys.argv.index("--selftest") + 1]) if len(sys.argv) > sys.argv.index("--selftest") + 1 \
        else lanes.HOME / "selftest.json"
    profs = _test_profiles()
    lanes.save(lanes.PROFILES, profs)
    # Only the isolated test DB. Reproduce the legacy profile migration even
    # if startup read defaults before the test fixture was written.
    store.put("mig_160_calm", False)
    lanes.profiles()
    globals()["update_thread"] = lambda: None
    res, test_started = [], time.time()

    def check(name, ok, info=""):
        res.append({"check": name, "ok": bool(ok), "info": str(info)[:200], "at": round(time.time() - test_started, 1)})

    def drive():
        import appreport, events
        try:
            def until(cond, secs=15):
                end = time.monotonic() + secs
                while not cond():
                    left = end - time.monotonic()
                    if left <= 0:
                        return False
                    time.sleep(min(0.3, left))
                return True

            if not until(lambda: API._window is not None, 30):
                raise TimeoutError("The window didn't open.")
            w = API._window
            js = lambda code: w.evaluate_js(code)
            for _ in range(80):
                time.sleep(0.25)
                try:
                    if js("!!(window.pywebview && document.querySelector('#tiles .tile'))"):
                        break
                except Exception:
                    pass
            # A replacement page loses the marker. An early fault survives until this check.
            js("window.__lanesTrialDocument=true;true")
            time.sleep(2)
            check("window and page load", js("document.querySelectorAll('#tiles .tile').length") == len(profs))
            check("engine running", API.running())
            check("live numbers arrive", js("document.querySelector('#k-ram .val').textContent").strip() not in ("", "—"))
            check("tray icon", len(TRAY) == 1)
            check("frame limit controls",js("['cap-read','cap-save','cap-off','cap-undo'].every(id=>!!document.getElementById(id).onclick)"))
            check("quick mixer and taskbar buttons",js("!!document.getElementById('q-mix-read').onclick && !!document.getElementById('q-autohide').onclick"))
            check("quick mixer live read",isinstance(API.quick_mixer(),list))
            check("per-mode audio fields",js("['profile-gain','profile-ceiling','profile-calls'].every(id=>!!document.getElementById(id))"))
            js("document.getElementById('effects-read').click()")
            for _ in range(50):
                if js("document.getElementById('effects-body').textContent.length>0"):
                    break
                time.sleep(.1)
            check("hardware effects scan completed",js("document.getElementById('effects-body').textContent.length>0"))
            check("mouse rules and EQ export",js("!!document.getElementById('slot-save').onclick && !!document.getElementById('eq-export').onclick && document.getElementById('slot-mode').options.length>0"))
            check("game and task controls",js("['game-save','task-scan'].every(k=>!!document.getElementById(k).onclick) && !!document.getElementById('game-preset').onchange"))
            check("adapter, audio and reconnect controls",js("['gpu-read','tone-read','q-classic-read'].every(k=>!!document.getElementById(k).onclick) && !!document.getElementById('ai-adapter')"))
            check("read physical adapters",isinstance(API.gpu_cards(),list))
            check("read Bluetooth audio endpoints",isinstance(API.classic_audio(),list))
            js("document.getElementById('gpu-read').click()")
            time.sleep(.5)
            check("adapter panel rendered",js("document.getElementById('gpu-cards').textContent.indexOf('Check load')!==0"))
            check("sleep timer available",API.keep_awake()["seconds"]==0 and js("!!document.getElementById('q-awake-start').onclick"))
            check("desktop chassis data",bool(machine.identify().get("chassis")))
            check("power policy available",isinstance(API.power_details()["current"],dict))
            check("power policy controls attached",js("!!document.getElementById('policy-save').onclick && !!document.getElementById('battery-flow').onclick"))
            js("document.getElementById('eq-presets').value='Bass';document.getElementById('eq-presets').dispatchEvent(new Event('change'))")
            bass=js("document.querySelector('#eq-bands input')?.value")
            js("document.getElementById('eq-presets').value='Flat';document.getElementById('eq-presets').dispatchEvent(new Event('change'));document.getElementById('eq-space').click()")
            check("preview sliders and direction",bass=="5" and js("!document.getElementById('eq-angle').disabled && !!document.getElementById('noise-start').onclick && document.getElementById('noise-stop').disabled"),str(bass))
            js("document.getElementById('eq-space').click()")
            check("equalizer components",js("document.querySelectorAll('#eq-bands input').length===10 && !!document.getElementById('eq-file').onchange"))
            check("Windows input controls",len(API.input_options()["values"])==4)
            js("showTab('files')")
            for _ in range(40):
                if js("!!document.querySelector('#fx-cols .fx-col') && !!document.querySelector('#fx-places .fx-r')"):
                    break
                time.sleep(.1)
            check("Files shows folders side by side", js("!!document.querySelector('#fx-cols .fx-col') && document.querySelectorAll('#fx-places .fx-r').length>3"))
            js("showTab('apps')")
            check("Apps lists what's installed", until(lambda: js("!!document.querySelector('#ap-list [data-app], #ap-list .ap-say') && !AP.loading"), 45) and js("document.querySelectorAll('#ap-side button').length===10"), js("document.querySelector('#ap-list').textContent.length"))
            js("showTab('torrents')")
            check("Torrents says what to know first", until(lambda: js("!!TR.s && !document.getElementById('tr-work').hidden && document.querySelectorAll('.tr-first li').length===3 && !!document.querySelector('#tr-work [data-do=start]')"), 10))
            js("showTab('phone')")
            check("Phone says what to know first", until(lambda: js("!!PH.s && !PH.s.on && document.querySelectorAll('#ph-work li').length===3 && !!document.querySelector('#ph-work [data-do=on]')"), 10))
            js("showTab('ai')")
            check("AI offers the apps to connect", until(lambda: js("!!AI.s && !AI.s.on && document.querySelectorAll('#ai-body [data-do=connect]').length===3"), 10))
            js("showTab('proxies')")
            check("Proxies asks for an address", until(lambda: js("!!PX.s && !PX.s.lost && !!document.querySelector('#px-at')"), 10))
            js("Layouts.set('px','route'); Layouts.set('ai','words')")
            check("page layouts are kept", js("Layouts.get('px')==='route' && JSON.parse(localStorage['lanes-ui-layouts']).ai==='words' && document.querySelectorAll('.lay button').length===6"))
            js("Layouts.set('px','wires'); Layouts.set('ai','lanes')")
            js("showTab('convert')")
            check("Convert is ready for files", until(lambda: js("!!CV.s && !!document.getElementById('cv-drop').onclick && typeof filesDropped==='function'")))
            check("device control buttons",js("['input-read','onboard-read','thermal-open'].every(k=>!!document.getElementById(k).onclick)"))
            check("video memory field",js("document.getElementById('ai-video').type==='number'"))
            # Stop is bound for each watch. Test the actual lifecycle without probing the network.
            check("network comparison and recovery controls",js("""(() => {
              const watch=document.getElementById('path-watch'), stop=document.getElementById('path-stop');
              if(typeof document.getElementById('path-test').onclick!=='function'||watch.hidden||!stop.hidden)return false;
              const original=api.observe_path, local=document.getElementById('path-watch-local');
              const saved=local.checked;
              try {
                local.checked=false;
                api.observe_path=async()=>null;
                watch.click();
                if(stop.hidden||!watch.disabled||typeof stop.onclick!=='function')return false;
                stop.click();
                return stop.hidden&&!watch.disabled&&document.getElementById('path-summary').textContent==='Stopped';
              }finally{api.observe_path=original;local.checked=saved;}
            })()"""))
            check("fan curve controls",js("!!document.getElementById('curve-sample').onclick && document.querySelectorAll('#fan-values input').length===10"))
            check("dashboard controls",js("['dash-audio','dash-wifi','dash-bluetooth','pin-mode','review-mode','h-dnd'].every(id=>!!document.getElementById(id).onclick)"))
            check("home shows every mode", js("document.querySelectorAll('#h-alt .row-tile').length") == len(profs) == js("document.querySelectorAll('#h-stage .ht').length"))
            js("Home.pick(true)")
            check("mode picker opens and closes", js("document.querySelector('.app').matches('.picking:not(.row)')") and not js("Home.pick(false), document.querySelector('.app').matches('.picking')"))
            check("quick controls read this PC", until(lambda: not js("document.querySelector('#h-dnd small').textContent").startswith("Checking")), js("document.querySelector('#h-dnd small').textContent + ', sound ' + document.querySelector('#h-sound').parentNode.querySelector('small').textContent"))
            check("every tool opens", not js("""(() => { const bad = []; for (const t of ALL) { if (typeof t[3] === 'function') continue; runTool(t[0]); if (!document.querySelector('#v-' + t[2]).offsetHeight || (t[3] && shellSec !== t[3])) bad.push(t[0]); } runTool('Home'); return bad.join(', '); })()"""))
            js("Look.open(true)")
            check("look and feel opens", js("document.querySelectorAll('#look [aria-pressed=true]').length >= 6 && document.querySelector('.app').matches('.look-on')"))
            js("Look.open(false)")
            js("showTab('memory')")
            check("Memory is a page", until(lambda: js("!!document.querySelector('#v-memory .hogs tbody tr') && !document.querySelector('.modal-bg:not([hidden]) .hogs')"), 20), str(js("JSON.stringify([tab, document.hidden, !!document.querySelector('#v-memory .hogs'), document.querySelectorAll('#v-memory .hogs tbody tr').length, document.querySelectorAll('.modal-bg').length])")))
            js("""window._looks = null; runTool('Settings'); openSection('Look'); (async () => { const bad = [], pick = (k, v) => [...document.querySelectorAll('#lv-look [data-lk=' + k + ']')].find(b => b.dataset.to === v).click();
              for (const b of [...document.querySelectorAll('#lv-look [data-lk=theme]')]) { const to=b.dataset.to, match=()=>b.getAttribute('aria-pressed')==='true' && (document.documentElement.dataset.style||'Normal')===b.querySelector('.lk-pic').classList[1]; pick('theme',to); for(let n=0;n<40&&!match();n++)await new Promise(r=>setTimeout(r,50)); if(!match()) bad.push(to); }
              for (const f of document.fonts) await f.load().catch(() => bad.push(f.family));
              pick('theme', 'Lanes'); for (let n = 0; n < 40 && document.documentElement.dataset.style; n++) await new Promise(r => setTimeout(r, 50)); if (document.fonts.size < 8 || document.documentElement.dataset.style || document.documentElement.hasAttribute('data-font')) bad.push('Normal'); window._looks = bad.join(', ') || 'ok'; })()""")
            check("every look and font loads, and Normal comes back", until(lambda: js("window._looks") is not None, 60) and js("window._looks") == "ok", str(js("window._looks")))
            js("runTool('Home')")
            js("document.getElementById('k-cpu').click()")
            check("performance history chart",js("document.getElementById('inspector').open && !!document.getElementById('history-chart')"))
            js("document.getElementById('inspector-close').click(); document.getElementById('review-mode').click()")
            check("saved mode review",until(lambda:js("document.querySelectorAll('#inspector .summary-row').length===6")))
            js("document.getElementById('inspector-close').click()")
            check("header version",js("document.querySelector('#logo #header-version').textContent")=="v"+VERSION)
            check("screenshots page",js("['sh-copy','rec-stop','film-open'].every(id=>{const e=document.getElementById(id);return !!(e.onclick||e.onchange)})") and API.shots_state()["options"]["copy"] is True)
            check("desktop mouse rule controls",js("!!document.getElementById('desktop-read').onclick && !!document.getElementById('desktop-save').onclick"))
            check("backup and six-step editor",js("!!document.getElementById('slot-backup').onclick && !!document.getElementById('slot-compare').onclick && document.querySelectorAll('#key-steps select').length===6"))
            check("mode EQ and side buttons",js("!!document.getElementById('eq-link').onclick && typeof sideAction==='function' && document.getElementById('key-slot').options.length===24 && !!document.getElementById('eq-mix')"))
            check("shortcut editor",js("!!document.getElementById('key-slot').onchange"))
            check("register and release shortcut", _test_shortcut())
            check("device settings attached", js("['lamp-find','gpu-select','permission-check','mix-refresh'].every(id=>typeof document.getElementById(id).onclick==='function')"))
            check("lighting discovery", isinstance(API.device_lights(),list))
            check("privacy review", len(API.privacy_report())==6)
            check("hotkeys free", HOTKEYS_READY.is_set() and not (HOTKEYS_TAKEN or HOTKEYS_OFF or HOTKEYS_SHIFT),
                  {"unavailable": HOTKEYS_OFF, "fallback": HOTKEYS_SHIFT})
            for theme in ("dark", "light", "auto"):
                js(f"document.querySelector('#theme [data-v={theme}]').click()")
                time.sleep(0.3)
            check("theme switch", js("document.documentElement.dataset.theme") in ("light", "dark"))
            for tab in ("pc", "mouse", "vibrance", "smooth", "focus", "speed", "settings", "overview"):
                js(f"document.querySelector('#tabs [data-v={tab}]').click()")
                time.sleep(1.2)
                check(f"{tab} tab opens", js(f"document.querySelector('#v-{tab}').classList.contains('on')"))
                if tab=="pc":
                    for _ in range(40):
                        if js("document.getElementById('power-label').textContent.length>0"):
                            break
                        time.sleep(.1)
                    check("power editor loaded",js("document.querySelectorAll('#power-grid input').length===8 && document.querySelectorAll('#power-grid select').length===4 && !!document.getElementById('policy-draft').onchange && document.getElementById('power-label').textContent.length>0"))
                    js("openSection('Device controls')")  # its section, or there is nothing to measure
                    js("document.getElementById('policy-card').open=true")
                    check("power editor fits",js("document.getElementById('power-grid').clientWidth>0 && document.getElementById('power-grid').scrollWidth<=document.getElementById('power-grid').clientWidth+1"))
                    js("document.getElementById('policy-card').open=false")
            lost = js("""(() => { const out = []; for (const v in SECTIONS) { goTab(v); for (const u of units(v)) { if (u.hidden) continue;
                const n = secOf(v, u)[0]; if (![...document.querySelectorAll('#v-' + v + ' .sec-row')].some(b => b.dataset.sec === n)) out.push(v + ': ' + n);
                openSection(n); if (!u.offsetHeight && !u.matches('#cl-groups')) out.push(v + ' stays shut: ' + n); shellBack(); } } goTab('overview'); return out.join(', '); })()""")
            check("every section is listed and opens", lost == "", lost)
            js("document.querySelector('#add-ai').click()")
            for _ in range(50):
                if js("document.querySelector('#ai-dialog').open"):
                    break
                time.sleep(0.1)
            check("AI session chooser", js("document.querySelector('#ai-dialog').open && document.querySelector('#ai-tool').options.length >= 8"))
            for _ in range(30):
                if js("!document.querySelector('#ai-gpu-info').textContent.startsWith('Checking')"):
                    break
                time.sleep(.1)
            check("AI GPU choices populated",js("document.querySelector('#ai-adapter').options.length>0 && !document.querySelector('#ai-gpu-info').textContent.startsWith('Checking')"))
            js("document.getElementById('ai-tool').value='llama';document.getElementById('ai-tool').onchange();document.getElementById('ai-placement').value='fit';document.getElementById('ai-placement').onchange()")
            check("GGUF memory margin",js("!document.getElementById('ai-gguf').hidden && !document.getElementById('ai-margin').disabled && document.getElementById('ai-layers').disabled"))
            js("document.getElementById('ai-placement').value='cpu';document.getElementById('ai-placement').onchange()")
            check("CPU-only ignores VRAM",js("document.getElementById('ai-video').disabled && document.getElementById('ai-adapter').disabled"))
            check("local access history controls",js("!!document.getElementById('privacy-read').onclick && !!document.getElementById('privacy-hide').onclick"))
            js("document.querySelector('#ai-cancel').click()")
            js("document.getElementById('quick').showModal();document.getElementById('q-classic-read').click();document.getElementById('game-preset').value='capture';document.getElementById('game-preset').dispatchEvent(new Event('change'))")
            check("capture rule explained",js("document.getElementById('game-explain').textContent.includes('capture')"))
            for _ in range(40):
                if js("!document.getElementById('q-classic-read').disabled"):
                    break
                time.sleep(.1)
            check("Bluetooth endpoint scan rendered",js("document.getElementById('q-classic-list').textContent.length>0"))
            js("document.getElementById('quick').close()")
            check("device controls initialized", js("document.querySelector('#tool-mode').options.length > 0 && document.querySelector('#link-run') !== null"))
            check("world clocks", js("document.querySelectorAll('.clock .t')[0]?.textContent.length > 3"))
            js("document.querySelector('#new-mode').click(); document.querySelector('.modal-bg [data-f]').value='Trial mode'; document.querySelector('.modal-bg [data-ok]').click()")
            check("custom mode created", until(lambda: js("!!document.querySelector('.tile[data-name=\"Trial mode\"]')")))
            js("document.querySelector('.tile[data-name=\"Trial mode\"]')?.click(); document.querySelector('#remove-mode').click(); document.querySelector('.modal-bg [data-ok]')?.click()")
            check("custom mode removed",until(lambda: js("!document.querySelector('.tile[data-name=\"Trial mode\"]')")))
            check("Windows audio list", until(lambda: js("document.querySelector('#out-device').options.length > 0 && !document.querySelector('#audio-save').disabled")))
            check("power plans", until(lambda: js("document.querySelector('#tool-plan').options.length > 0")))
            js("document.querySelector('#float-perf').click()")
            try:
                check("floating readings",until(lambda: controls._meter is not None and controls._meter.events.loaded.wait(0.3) and controls._meter.evaluate_js("document.querySelectorAll('main b').length === 6 && document.querySelector('main').textContent.includes('%')")))
            finally:
                controls.close_meter()
            js("document.querySelector('#dash-wifi').click()")
            check("Overview Wi-Fi opens controls",js("document.querySelector('#quick').open && !!document.querySelector('.dashboard-target #q-wifi')"))
            check("quick controls",until(lambda: js("document.querySelector('#quick').open && !document.querySelector('#q-audio').hidden && !document.querySelector('#q-bluetooth').disabled && document.querySelector('#q-net').options.length>0")))
            js("document.querySelector('#dash-bluetooth').click()")
            check("Overview Bluetooth targets devices",js("!!document.querySelector('.dashboard-target #q-bluetooth') && document.querySelectorAll('.dashboard-target').length===1 && !!document.querySelector('#quick-button').onclick"))
            check("brightness and media panel",until(lambda: js("!document.querySelector('#q-screens').textContent.startsWith('Checking') && !document.querySelector('#q-track').textContent.startsWith('Looking')")))
            js("document.querySelector('#q-drivers').click()")
            check("audio driver list",until(lambda: js("document.querySelector('#q-driver-list').textContent.length>0")))
            js("document.querySelector('#q-hardware').click()")
            check("connected devices",until(lambda: js("document.querySelector('#q-hardware-list').textContent.length>0")))
            js("document.querySelector('#q-close').click()")
            check("PC inventory", until(lambda: js("document.querySelectorAll('#machine-body dt').length > 0 && document.querySelector('#maker-body').dataset.loaded === 'yes'")))
            live = lambda name: lanes.load(lanes.STATE, {}).get("profile", False) == name
            if not until(lambda: js("!!document.querySelector('.tile[data-name=\"Code\"]:enabled') && !S.armed")):
                raise TimeoutError("Code couldn't be selected.")
            js("document.querySelector('.tile[data-name=\"Code\"]').click()")
            if not until(lambda: js("!!document.querySelector('.tile.sel[data-name=\"Code\"]') && !!document.querySelector('#activate:enabled')")):
                raise TimeoutError("The Code button didn't become available.")
            js("document.querySelector('#activate').click()")
            on = until(lambda: lanes.ACTIVE == "Code" and live("Code") and
                       js("S.armed==='Code' && !!document.querySelector('#activate:enabled')"), 45)
            check("Code mode on from the page", on, f"active={lanes.ACTIVE} saved={live('Code')} page=" + str(js("JSON.stringify([S.armed, document.querySelector('#activate')?.disabled, document.querySelector('#activate')?.textContent, document.hidden])")))
            if on:
                js("document.querySelector('#activate').click()")
            check("Code mode off, session remembered", on and until(lambda: lanes.ACTIVE is None and live(None)
                  and js("!S.armed && !!document.querySelector('#activate:enabled')")
                  and any(r.get("profile") == "Code" for r in store.sessions()), 45))
            ACTIONS.put(("hotkey", "F"))
            check("Focus on by hotkey", until(lambda: lanes.ACTIVE == "Focus" and live("Focus")))
            ACTIONS.put(("hotkey", "O"))
            check("any mode off by hotkey", until(lambda: lanes.ACTIVE is None and live(None)))
            check("settings saved in lanes.db", store.get("profiles") and store.DB.exists())
            ra_own = lanes.ra_bundle()
            check("Raw Accel built in", ra_own and all(lanes._same_file(lanes.RA_BUNDLE / f, ra_own / f) for f in lanes.RA_FILES),
                  f"driver {lanes.driver_state()}")
            tp, ev = temps.sample(), events.report("24h")
            check("PC tab readers", isinstance(tp[1], (int, float)) and installed.read_entries() and "error" not in ev,
                  ev.get("error", ""))
            p = API.pomo_start(1, 1)
            check("focus timer starts Focus", p["phase"] == "work" and until(lambda: lanes.ACTIVE == "Focus"))
            check("focus timer stops", API.pomo_stop()["phase"] is None and until(lambda: lanes.ACTIVE is None))
            check("startup apps listed", isinstance(API.startup_apps()["apps"], list))
            check("network settings", "Gaming" in API.net()["modes"])
            g = hw.gpu()
            check("GPU readings", g is None or 0 <= g["load"] <= 100, g)
            check("heat readings", isinstance(API.state()["heat"], dict))
            bk = lanes.HOME / "selftest-backup.db"
            store.backup(bk)
            store.restore(bk)
            check("backup and restore", bk.exists() and store.get("profiles"))
            check("history reads", isinstance(API.history(), dict) and isinstance(API.games(), list))
            first = js("!!document.querySelector('.guide')")
            check("first-run guide shows once", first == (not store.get("guide_done")) or store.get("guide_done"))
            js("document.querySelector('.guide [data-skip]')?.click()"); time.sleep(0.5)
            check("guide skipped and remembered", API.guide() and not js("!!document.querySelector('.guide')"))
            t0 = time.time(); hogs = API.hogs()
            check("Free CPU & GPU reads background apps", isinstance(hogs, list) and time.time() - t0 < 5 and not any(
                k in h["name"].lower() for h in hogs for k in ("riot", "vgc", "valorant")), f"{time.time() - t0:.1f} s")
            v = hw.vram_pressure()
            check("graphics memory check runs", v is None or (v["app"] and v["total"] > 0), v)
            creative = lanes.profiles()
            check("creative modes calm CPU hogs", all(creative.get(n, {}).get("calm_cpu") for n in lanes.CREATIVE_MODES))
            pm = tweaks.presentmon()
            check("PresentMon found wherever Lanes runs from", pm is not None and pm.exists() and "_MEI" not in str(pm), pm)
            al = lanes.apps()
            bad = {a["name"].lower() for a in al["apps"]} & {"explorer.exe", "svchost.exe", "dwm.exe", "csrss.exe", "lanes.exe"}
            check("All apps hides Windows parts", not bad and al["hidden"] > 0, bad)
            try:
                sp = mousecurve.clean({"kind": "drawn", "sens": 1, "points": [[30, 2], [1, 1], [10, 1.4]]})
                bad = 0
                for b in ({"kind": "drawn", "points": [[1, 1]]}, {"kind": "formula", "mode": "evil"},
                          {"kind": "drawn", "sens": 1, "points": [[1, 1]] * 300}):
                    try:
                        mousecurve.clean(b)
                    except ValueError:
                        bad += 1
                check("mouse curves are checked before Raw Accel sees them",
                      [p[0] for p in sp["points"]] == [1, 10, 30] and bad == 3, sp)
            except Exception as e:
                check("mouse curves are checked before Raw Accel sees them", False, repr(e))
            ml = monitors.list_monitors()  # reads only
            check("monitors are listed", isinstance(ml, list) and all(m["id"] and m["name"] and
                  (m["ok"] or m["why"]) for m in ml), [(m["name"], m["ok"]) for m in ml])
            locked = {s["name"].lower() for s in al["system"]}
            check("Windows' own programs are listed as locked, anti-cheat never",
                  "svchost.exe" in locked and not any(n.startswith(lanes.ANTICHEAT) for n in locked), len(locked))
            ids = [r["ico"] for r in al["apps"] + al["system"] if r["ico"]][:12]
            got = lanes.app_icons(ids)
            check("program logos load", ids and got and all(v.startswith("data:image/png;base64,") for v in got.values()),
                  f"{len(got)}/{len(ids)}")
            rep = API.problem_report()
            who = os.environ.get("USERNAME", "")
            check("problem report leaves out the user's name", rep["url"].startswith("https://github.com/") and
                  (len(who) < 3 or who.lower() not in rep["text"].lower()), rep["text"][:200])
            ck = API.checkup(updates=False)  # BIOS, chipset, Windows: read from the registry
            check("system checkup reads BIOS and Windows", ck["board"]["bios"] and ck["windows"]["build"], ck)
            sc = cleaner.scan(budget=8)  # read-only: sizes only, nothing deleted
            check("cleanup scan", len(sc) == len(cleaner.CATS) and all(v["bytes"] >= 0 for v in sc.values()))
            js_ = API.junk_state()  # read-only: nothing is searched or moved
            check("cleanup lists answer", js_["projects"] is None and js_["installers"] is None and API.keep_list() == []
                  and API.leftovers()["items"] == [] and not API.optimize_state()["running"], js_)
            wa = API.win_apps()  # read-only: Windows' own list
            check("Windows' own apps are read", "error" not in wa and wa["apps"] and all(a["advice"] in ("safe", "choice", "keep") for a in wa["apps"]), wa)
            tn = API.tune_scan()  # read-only: nothing is changed
            check("desktop boxes can be drawn", boxes.trial() and API.boxes()["list"] == [], API.boxes())
            check("the performance check reads this PC", len(tn["rows"]) >= 5 and all(r["state"] in ("do", "ok", "note") for r in tn["rows"]), tn)
            check("RAM keeper answers", API.ram_keep()["pct"] in ramkeep.LIMITS and API.ram_keep_set(pct=1) != "")
            fs, ds = finder.state(), API.dl_state()  # read-only: no indexing, no download
            check("search and downloads answer", isinstance(fs["roots"], list) and "items" in API.find("x")
                  and ds["jobs"] == [] and ds["version"] and "error" in API.dl_probe("file:///c:/x"), (fs, ds))
            ar = API.app_report("HKLM64|no such app")
            some = next((a for a in API.installed_apps()["apps"] if not a["riot"] and not a.get("store")), None)
            full = appreport.report(some["id"]) if some else {"loading": []}
            check("an app report opens, and an unknown app has none", ar.get("error") and ("commands" in full or not some), ar)
            js("openReport('HKLM64|no such app','Test')")
            end = time.time() + 10
            while not js("!!document.querySelector('.ar-body p')") and time.time() < end:
                time.sleep(0.1)
            check("the report shows in the window", js("document.querySelector('.ar-body p')?.textContent||''") == ar.get("error"))
            js("document.querySelector('.ar [data-x]')?.click()")
            cs = API.cli_state()  # read-only: nothing is switched on
            check("the command line is off until asked for", not cs["on"] and not cs["wanted"] and COMMANDS.run(["status"])["ok"]
                  and COMMANDS.run(["format"])["code"] == 2, cs)
            said = []
            asker = threading.Thread(target=lambda: said.append(COMMANDS._ask("Test question", "Nothing happens.", "Yes")), daemon=True)
            asker.start()
            end = time.time() + 15
            while not js("!!document.querySelector('.modal [data-ok]')") and time.time() < end:
                time.sleep(0.1)
            js("document.querySelector('.modal [data-ok]')?.click()")
            asker.join(10)
            check("a command's question reaches the window and its answer comes back", said == [""], said)
            td = API.tidy_state()  # read-only: nothing is moved
            check("folder tidying answers", td["mode"] == "suggest" and len(td["rules"]) == 6 and td["roots"] and td["log"] == []
                  and "error" in API.tidy_plan("C:\\Windows"), td)
            check("Windows and program folders can't go to the Recycle Bin", all(tobin.refuse(p) for p in (
                cleaner.WIN, cleaner.WIN / "System32", tweaks._program_files(), Path.home(), "C:\\")))
            rows, end = 0, time.time() + 60  # the restore above reloads the page; the scan asks the admin task
            while not js("!!document.querySelector('#tabs [data-v=clean]')") and time.time() < end:
                time.sleep(0.5)
            js("document.querySelector('#tabs [data-v=clean]')?.click()")
            while not rows and time.time() < end:
                time.sleep(1)
                rows = js("document.querySelectorAll('#cl-groups .cl-row').length")
            check("clean tab shows places", bool(rows), js("JSON.stringify([location.href, document.querySelectorAll('#tabs button').length, !!document.getElementById('v-clean'), !!document.querySelector('#tabs [data-v=clean]'), window.lanesPageFault])"))
            js("document.querySelector('#tabs [data-v=overview]')?.click()")
            hide_window(); time.sleep(1)
            ACTIONS.put(("show", None)); time.sleep(1.5)
            check("hide to tray and show again", bool(js("1")))
            check("hardware controls summary", isinstance(API.hardware_summary(), dict) and "charge" in API.hardware_summary())
            check("mouse programming store", isinstance(API.lanes_macros(), dict) and isinstance(API.rgb_mode_profiles(), dict))
            check("system-wide audio DSP status", isinstance(API.audio_dsp_status(), dict) and "apo_installed" in API.audio_dsp_status())
            check("GPU multi-vendor overview", isinstance(API.gpu_vendors_overview(), dict) and "adapters" in API.gpu_vendors_overview())
            check("native Windows tray controls", isinstance(API.native_tray_state(), dict) and "refresh_rate" in API.native_tray_state())
            check("AI VRAM budget", isinstance(API.ai_vram_budget(), dict) and "adapters" in API.ai_vram_budget())
            check("1.41-1.46 UI buttons wired", js("['hw-refresh','onboard-write','remap-read','macro-save','dsp-refresh','gpu-vendor-read','q-native-refresh','svc-scan','ai-provider-check','ai-rec-run'].every(id=>typeof document.getElementById(id)?.onclick==='function')"))
            page_ok = js("window.__lanesTrialDocument === true && window.lanesPageFault === false")
            check("no page errors", page_ok is True, page_ok)
        except Exception as e:  # the test itself must not hang the app
            import traceback
            check("self-test ran to the end", False, str(traceback.extract_tb(e.__traceback__)[0].lineno)+" "+repr(e))
        finally:
            report.parent.mkdir(parents=True, exist_ok=True)
            report.write_text(json.dumps({"version": VERSION, "seconds": round(time.time() - test_started, 1),
                                          "passed": sum(r["ok"] for r in res), "total": len(res), "checks": res},
                                         indent=1))
            if TRAY:
                hide_window()
                TRAY[0].menu.items[-1](TRAY[0])
            else:
                quit_all()

    threading.Thread(target=drive, daemon=True).start()
    main()
    check_exit = QUITTING[0] and not API.running() and _exit_lock.locked()
    res.append({"check":"tray Quit closed hidden window and engine", "ok":check_exit, "info":""})
    crashed = CRASH_LOG.exists()
    if crashed:
        res.append({"check": "no crash logged", "ok": False, "info": CRASH_LOG.read_text()[-500:]})
    report.write_text(json.dumps({"version": VERSION, "seconds":round(time.time()-test_started,1), "passed": sum(r["ok"] for r in res), "total": len(res),
                                      "checks": res}, indent=1))
    os._exit(0 if all(r["ok"] for r in res) and res else 1)


def _windows_light():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 1
    except OSError:
        return True


if __name__ == "__main__":
    if sys.argv[1:]==["--verify-install"]:
        # Include pages and proxy support that normally load on first use.
        import asyncio, apphub, appreport, filekit, events, winapps, storage, dupes, leftovers, checkup
        sys.exit(42)
    if sys.argv[1:]==["--pc-check"]:
        import pc_check
        pc_check.window(VERSION,ICON,_webview2)
    elif sys.argv[1:]==["--legion-panel"]:
        import thermal_panel
        try:
            thermal_panel.panel()
        except Exception:
            msgbox("The Lenovo firmware panel is unavailable on this PC.")
    elif sys.argv[1:]==["--lan-repair"]:
        import failover
        try:
            msgbox(failover.elevated(msgbox))
        except Exception:
            msgbox("Could not verify route priority. Check the connection and restart Windows if needed to clear temporary priorities.")
    elif len(sys.argv)==4 and sys.argv[1]=="--display-update":
        import local_tools
        try:
            result=local_tools.windows_display_driver(sys.argv[2],int(sys.argv[3]))
            if result.get("cancelled"):
                sys.exit(0)
            msgbox(("Display driver installed." + (" Restart Windows to finish." if result.get("reboot") else ""))
                   if result.get("installed") else "Windows could not confirm installation. Check Update history.")
        except Exception:
            msgbox("Display driver setup could not finish. Check Windows Update, System Protection and Update history. No automatic restart was requested.")
    elif "--admin" in sys.argv:  # run by the "Lanes Admin" task: one fixed action, then exit
        tweaks.admin_run()
    elif "--watch" in sys.argv:  # started by Lanes: cleans up if Lanes is killed mid-mode
        lanes.watch(int(sys.argv[sys.argv.index("--watch") + 1]))
    elif "--clean" in sys.argv:  # started elevated by the admin task: the cleanup places that need admin
        import cleaner
        cleaner.run_cli(sys.argv)
    elif sys.argv[1:2] == ["--find-index"]:  # the packaged exe's own copy of finder.py's and fetch.py's processes
        finder.index_main(sys.argv[2:])
    elif sys.argv[1:2] == ["--fetch"]:
        fetch.worker_main()
    elif sys.argv[1:2] == ["--proxy-undo"]:
        proxies.recover()
    elif sys.argv[1:2] == ["--pdf-editor"]:
        import pdf_editor
        pdf_editor.worker_main()
    elif sys.argv[1:2] == ["--shots"]:
        shots.worker_main()
    elif sys.argv[1:2] == ["--boxes"]:
        boxes.worker_main()
    elif "--fps" in sys.argv:  # started elevated by the admin task: one game's frame times
        index = sys.argv.index("--fps")
        if len(sys.argv) == index + 3:
            tweaks.fps_capture(sys.argv[index+1], sys.argv[index+2])
    elif getattr(sys, "frozen", False) and Path(sys.executable).stem.lower().startswith("lanes-setup"):
        setup_wizard()
    elif "--install" in sys.argv:
        install()
    elif "--uninstall" in sys.argv:
        uninstall()
    elif "--selftest" in sys.argv:
        install_crash_log()
        selftest()
    else:
        install_crash_log()
        try:
            main()
        except Exception as e:  # never a silent nothing: say what happened and where the details are
            import traceback
            log_crash("start", traceback.format_exc())
            msgbox(f"Lanes couldn't start.\n\n{type(e).__name__}: {str(e)[:300]}\n\nDetails are in {CRASH_LOG}")
            os._exit(1)
