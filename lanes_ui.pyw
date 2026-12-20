"""Lanes window. Double-click Lanes.lnk (or run: pyw lanes_ui.pyw).

Design (dashboard-design skill): header with a live pill -> four KPI cards (Mode, Free RAM, Paused, Jobs) ->
tabs of white cards. Wordless: explanations live in hover tooltips. Tokens follow the skill's light/dark set and
the Windows app theme. Deviation: tkinter has no rounded corners, so cards are square with a 1 px soft border.
"""
import ctypes, json, os, queue, shlex, subprocess, sys, threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

sys.path.insert(0, str(Path(__file__).parent))
import lanes
import vibrance
import gpu
import tweaks
from collections import deque

HIST = {k: deque(maxlen=60) for k in ("cpu", "gpu", "ram")}  # one sample a second; survives the theme switch
import psutil

ICON = Path(__file__).resolve().with_name("lanes.ico")
LOGO = Path(__file__).resolve().with_name("lanes.png")
UI_PREFS = lanes.HOME / "ui.json"  # {"theme": "light" | "dark"}; absent = follow Windows
STARTUP_LNK = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Startup/Lanes.lnk"

LIGHT = dict(page="#f8f8f6", card="#ffffff", soft="#f1f1ef", line="#e7e7e4", ink="#17171a", ink2="#48484d",
             muted="#66666d", accent="#3e63dd", accent_hi="#3354c2", on_accent="#ffffff", sel="#e9eefc",
             live="#12a150", warn="#c98a00", tip="#1f2530")
DARK = dict(page="#0b0b0d", card="#141417", soft="#1c1c20", line="#26262b", ink="#f3f3f5", ink2="#c4c4ca",
            muted="#8c8c95", accent="#7b96ff", accent_hi="#93a9ff", on_accent="#0b0b0d", sel="#1e2540",
            live="#34c48b", warn="#f6b100", tip="#2a3548")
FONT = "Segoe UI"


def palette():
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
        return LIGHT if winreg.QueryValueEx(k, "AppsUseLightTheme")[0] else DARK
    except OSError:
        return LIGHT


P = LIGHT  # set in __main__ before the window is built


def make_shortcut(lnk, args="", target=None):
    """Shortcut that opens this window with no console."""
    if target or getattr(sys, "frozen", False):  # running as Lanes.exe
        target, me = Path(target or sys.executable), ""
    else:
        target, me = Path(sys.executable).with_name("pythonw.exe"), f'"{Path(__file__).resolve()}" '
    ps = (f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{lnk}');"
          f"$s.TargetPath='{target}';$s.Arguments='{me}{args}';$s.WorkingDirectory='{target.parent}';"
          f"$s.IconLocation='{target if me == '' else ICON}';$s.Save()")  # exe carries its own icon
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True,
                   creationflags=subprocess.CREATE_NO_WINDOW)


def style(root):
    s = ttk.Style(root)
    s.theme_use("clam")
    base = (FONT, 10)
    s.configure(".", background=P["page"], foreground=P["ink"], font=base, bordercolor=P["line"],
                focuscolor=P["accent"], lightcolor=P["line"], darkcolor=P["line"], troughcolor=P["soft"])
    s.configure("TFrame", background=P["page"])
    s.configure("Card.TFrame", background=P["card"])
    s.configure("TLabel", background=P["page"])
    for name, kw in {"Card": {}, "Muted.Card": dict(foreground=P["muted"]),
                     "Head.Card": dict(font=(FONT, 10, "bold")), "Kpi.Card": dict(font=(FONT, 20)),
                     "KpiLabel.Card": dict(foreground=P["muted"], font=(FONT, 9))}.items():
        s.configure(f"{name}.TLabel", background=P["card"], **kw)
    s.configure("Title.TLabel", font=(FONT, 15, "bold"))
    s.configure("Pill.TLabel", background=P["soft"], foreground=P["ink2"], padding=(10, 3))
    s.configure("TButton", background=P["soft"], foreground=P["ink"], borderwidth=0, padding=(12, 6),
                relief="flat", focusthickness=0)
    s.map("TButton", background=[("disabled", P["soft"]), ("pressed", P["line"]), ("active", P["line"])],
          foreground=[("disabled", P["muted"])])
    s.configure("Accent.TButton", background=P["accent"], foreground=P["on_accent"])
    s.map("Accent.TButton", background=[("pressed", P["accent_hi"]), ("active", P["accent_hi"])])
    s.configure("TCheckbutton", background=P["card"], indicatorbackground=P["card"], indicatorforeground=P["accent"],
                indicatorrelief="flat", focusthickness=0)
    s.map("TCheckbutton", background=[("active", P["card"])], indicatorbackground=[("selected", P["card"])])
    s.configure("TCombobox", fieldbackground=P["card"], background=P["soft"], foreground=P["ink"],
                arrowcolor=P["ink2"], padding=(8, 4), selectbackground=P["card"], selectforeground=P["ink"])
    s.map("TCombobox", fieldbackground=[("readonly", P["card"]), ("disabled", P["soft"])],
          foreground=[("disabled", P["muted"])])
    root.option_add("*TCombobox*Listbox.background", P["card"])
    root.option_add("*TCombobox*Listbox.foreground", P["ink"])
    root.option_add("*TCombobox*Listbox.selectBackground", P["sel"])
    root.option_add("*TCombobox*Listbox.selectForeground", P["ink"])
    root.option_add("*TCombobox*Listbox.font", base)
    for kind in ("TEntry", "TSpinbox"):  # the curve editor's number fields
        s.configure(kind, fieldbackground=P["card"], foreground=P["ink"], insertcolor=P["ink"], padding=(6, 3),
                    background=P["soft"], arrowcolor=P["ink2"], selectbackground=P["sel"], selectforeground=P["ink"])
        s.map(kind, bordercolor=[("focus", P["accent"])])
    s.configure("Treeview", background=P["card"], fieldbackground=P["card"], foreground=P["ink"], rowheight=30,
                borderwidth=0, relief="flat")
    s.map("Treeview", background=[("selected", P["sel"])], foreground=[("selected", P["ink"])])
    s.configure("Treeview.Heading", background=P["card"], foreground=P["muted"], relief="flat", borderwidth=0,
                font=(FONT, 9), padding=(4, 6))
    s.map("Treeview.Heading", background=[("active", P["soft"])])
    s.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])  # no frame around the table
    s.configure("TNotebook", background=P["page"], borderwidth=0, tabmargins=(0, 0, 0, 10))
    s.configure("TNotebook.Tab", background=P["page"], foreground=P["muted"], padding=(16, 6), borderwidth=0,
                font=(FONT, 10), bordercolor=P["page"], lightcolor=P["page"], darkcolor=P["page"])
    s.map("TNotebook.Tab", background=[("selected", P["card"])], foreground=[("selected", P["ink"])],
          expand=[("selected", (0, 0, 0, 0))], padding=[("selected", (16, 6))],
          bordercolor=[("selected", P["line"])], lightcolor=[("selected", P["card"])])
    s.configure("Horizontal.TScale", background=P["accent"], troughcolor=P["soft"], sliderthickness=14,
                borderwidth=0, gripcount=0, bordercolor=P["card"], lightcolor=P["accent"], darkcolor=P["accent"],
                troughrelief="flat", sliderrelief="flat")
    s.map("Horizontal.TScale", background=[("active", P["accent_hi"])])


class Tip:
    """Dark hover tooltip: where every explanation lives."""
    def __init__(self, widget, text):
        self.w, self.text, self.top = widget, text, None
        widget.bind("<Enter>", self.show, add="+"); widget.bind("<Leave>", self.hide, add="+")

    def show(self, _):
        self.top = t = tk.Toplevel(self.w); t.wm_overrideredirect(True)
        t.wm_geometry(f"+{self.w.winfo_rootx()}+{self.w.winfo_rooty() + self.w.winfo_height() + 6}")
        tk.Label(t, text=self.text, bg=P["tip"], fg="#ffffff", font=(FONT, 9), wraplength=320, justify="left",
                 padx=10, pady=6).pack()

    def hide(self, _):
        if self.top:
            self.top.destroy(); self.top = None


def card(parent, title=None, tip=None, **pack):
    outer = tk.Frame(parent, bg=P["card"], highlightthickness=1, highlightbackground=P["line"],
                     highlightcolor=P["line"])
    outer.pack(**pack)
    inner = ttk.Frame(outer, style="Card.TFrame", padding=14)
    inner.pack(fill="both", expand=True)
    if title:
        h = ttk.Label(inner, text=title, style="Head.Card.TLabel"); h.pack(anchor="w", pady=(0, 10))
        if tip:
            Tip(h, tip)
    return inner


def button(parent, text, command, tip=None, accent=False, **pack):
    b = ttk.Button(parent, text=text, command=command, style="Accent.TButton" if accent else "TButton")
    b.pack(**pack)
    if tip:
        Tip(b, tip)
    return b


VERSION = "1.2.0"
INSTALL_DIR = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Lanes"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Lanes"
LINKS = [Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Lanes.lnk",
         Path(os.environ["USERPROFILE"]) / "OneDrive/Desktop/Lanes.lnk", Path(os.environ["USERPROFILE"]) / "Desktop/Lanes.lnk"]


def install():
    """Lanes.exe --install: copy to the per-user Programs folder, shortcuts, and an entry in Settings > Apps
    (per user, so no admin prompt)."""
    import shutil, winreg
    INSTALL_DIR.mkdir(parents=True, exist_ok=True)
    exe = INSTALL_DIR / "Lanes.exe"
    if Path(sys.executable).resolve() != exe.resolve():
        shutil.copy2(sys.executable, exe)
    pm = Path(__file__).resolve().parent / "tools" / "PresentMon.exe"  # bundled: Intel's, signed, MIT licence
    if pm.exists() and pm.resolve() != (INSTALL_DIR / "tools" / "PresentMon.exe").resolve():
        (INSTALL_DIR / "tools").mkdir(exist_ok=True)
        shutil.copy2(pm, INSTALL_DIR / "tools" / "PresentMon.exe")
    desk = next((l.parent for l in LINKS[1:] if l.parent.exists()), None)  # OneDrive's Desktop if it has one
    for lnk in [LINKS[0]] + ([desk / "Lanes.lnk"] if desk else []):
        make_shortcut(lnk, target=exe)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as k:
        for name, val in {"DisplayName": "Lanes", "DisplayVersion": VERSION, "Publisher": "Lanes",
                          "DisplayIcon": f"{exe},0", "InstallLocation": str(INSTALL_DIR),
                          "UninstallString": f'"{exe}" --uninstall', "QuietUninstallString": f'"{exe}" --uninstall'}.items():
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, val)
        winreg.SetValueEx(k, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(k, "NoRepair", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(k, "EstimatedSize", 0, winreg.REG_DWORD, exe.stat().st_size // 1024)
    return exe


def uninstall():
    """Lanes.exe --uninstall (Settings > Apps > Lanes > Uninstall): undo everything install() and Lanes made."""
    import winreg
    st = lanes.load(lanes.STATE, {})
    if st.get("daemon_pid") and psutil.pid_exists(st["daemon_pid"]) and st["daemon_pid"] != os.getpid():
        messagebox.showinfo("Lanes", "Lanes is running. Quit it first (tray icon > Quit), then uninstall again.")
        return
    if not messagebox.askyesno("Uninstall Lanes", "Remove Lanes, its shortcuts and its admin task?"):
        return
    keep = messagebox.askyesno("Uninstall Lanes", "Keep your modes, mouse curves and settings, in case you "
                                                  "install Lanes again?")
    tweaks.remove_admin()
    for lnk in LINKS + [STARTUP_LNK]:
        lnk.unlink(missing_ok=True)
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
    except OSError:
        pass
    gone = [str(INSTALL_DIR)] + ([] if keep else [str(lanes.HOME)])
    # this exe can't delete itself while running: a hidden cmd does it two seconds after we exit
    subprocess.Popen("cmd /c timeout /t 2 /nobreak >nul & " + " & ".join(f'rmdir /s /q "{d}"' for d in gone),
                     creationflags=subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS, cwd=os.environ["TEMP"])


HOTKEYS = {"G": "Gaming", "F": "Focus", "O": None, "L": "show"}  # Ctrl+Alt+<key>
ACTIONS = queue.Queue()  # tray and hotkey threads put work here; the Tk thread runs it
APP = None               # the window now (the theme switch builds a new one)


def hotkey_thread():
    """Global Ctrl+Alt hotkeys via RegisterHotKey; each press is queued for the Tk thread."""
    from ctypes import wintypes
    u = ctypes.windll.user32
    keys, taken = list(HOTKEYS), []
    for i, k in enumerate(keys, 1):
        if not u.RegisterHotKey(None, i, 0x0001 | 0x0002 | 0x4000, ord(k)):  # ALT | CONTROL | NOREPEAT
            taken.append(f"Ctrl+Alt+{k}")  # another app owns it
    if taken:
        ACTIONS.put(("note", "In use by another app: " + ", ".join(taken)))
    msg = wintypes.MSG()
    while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        if msg.message == 0x0312:  # WM_HOTKEY
            ACTIONS.put(("hotkey", keys[msg.wParam - 1]))


def tray_thread():
    """Icon by the clock: open Lanes, switch mode, quit. Clicking the icon opens the window."""
    try:
        import pystray
        from PIL import Image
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
                        pystray.MenuItem("Mode", pystray.Menu(modes)),
                        pystray.Menu.SEPARATOR,
                        pystray.MenuItem("Quit", lambda: ACTIONS.put(("quit", None))))
    icon = pystray.Icon("Lanes", Image.open(LOGO) if LOGO.exists() else Image.new("RGB", (64, 64), "#3e63dd"),
                        "Lanes", menu)
    TRAY.append(icon)
    icon.run()


TRAY = []


def pump(root):
    """Run queued tray/hotkey actions on the Tk thread."""
    try:
        while True:
            kind, arg = ACTIONS.get_nowait()
            app = APP
            if kind == "show" or kind == "hotkey" and HOTKEYS[arg] == "show":
                if root.state() == "normal" and kind == "hotkey" and root.focus_get():
                    root.withdraw()  # Ctrl+Alt+L again hides it
                else:
                    root.deiconify(); root.lift(); root.focus_force()
            elif kind in ("mode", "hotkey"):
                name = arg if kind == "mode" else HOTKEYS[arg]
                lanes.ACTIVE = None if name is None or lanes.ACTIVE == name else name
                if lanes.ACTIVE and app and not app.running():
                    app.start_stop()
                if TRAY:
                    TRAY[0].update_menu()
                    if kind == "hotkey":  # no window in sight: say what the key did
                        TRAY[0].notify(f"{lanes.ACTIVE} on" if lanes.ACTIVE else "Mode off", "Lanes")
            elif kind == "note" and app:
                app.free_msg.config(text=arg)
            elif kind == "quit" and app:
                app.close()
                return
    except queue.Empty:
        pass
    root.after(150, pump, root)


class App:
    def __init__(self, root, thread=None, manual=None):
        global APP
        APP = self
        # thread/manual carry over when the theme switch rebuilds the window
        self.root, self.thread, self.manual = root, thread, manual if manual is not None else set()
        root.title("Lanes")
        root.configure(bg=P["page"])
        if ICON.exists():
            root.iconbitmap(default=str(ICON))
        tall = min(980, root.winfo_screenheight() - 80)  # fits a 1080p screen with the taskbar
        root.geometry(f"940x{tall}"); root.minsize(840, min(760, tall))
        style(root)

        body = ttk.Frame(root, padding=(20, 16, 20, 16)); body.pack(fill="both", expand=True)

        # header: logo, title, live pill, Start/Stop, Quit
        top = ttk.Frame(body); top.pack(fill="x")
        if LOGO.exists():
            try:
                self.logo = tk.PhotoImage(file=str(LOGO)).subsample(32)
                ttk.Label(top, image=self.logo).pack(side="left", padx=(0, 8))
            except tk.TclError:
                pass
        ttk.Label(top, text="Lanes", style="Title.TLabel").pack(side="left")
        self.pill = ttk.Label(top, style="Pill.TLabel"); self.pill.pack(side="left", padx=12)
        button(top, "Quit", self.close, "Un-pauses everything and closes Lanes. The X only minimises.", side="right")
        self.toggle = button(top, "", self.start_stop, "Stop: Lanes stops managing; anything it paused resumes.",
                             side="right", padx=6)
        button(top, "☀ Light" if P is DARK else "☾ Dark", self.switch_theme, side="right")

        # KPI cards
        kpis = ttk.Frame(body); kpis.pack(fill="x", pady=(16, 16))
        self.kpi = {}
        self.spark = {}
        cards = [("mode", "Mode", "The profile switched on. Gaming turns on when a listed game runs and off after it."),
                 ("cpu", "CPU", "Processor load, last 60 seconds."),
                 ("gpu", "GPU", "Graphics card load, video memory and temperature, last 60 seconds."),
                 ("ram", "RAM", f"Memory in use, last 60 seconds. Below {lanes.RESERVE_GB:.0f} GB free, new jobs wait."),
                 ("paused", "Paused", "Apps frozen by the active profile. They resume when it turns off.")]
        for i, (key, label, tip) in enumerate(cards):
            kpis.columnconfigure(i, weight=1, uniform="kpi")
            f = tk.Frame(kpis, bg=P["card"], highlightthickness=1, highlightbackground=P["line"])
            f.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 5, 0 if i == len(cards) - 1 else 5))
            inner = ttk.Frame(f, style="Card.TFrame", padding=(14, 10)); inner.pack(fill="both", expand=True)
            lab = ttk.Label(inner, text=label, style="KpiLabel.Card.TLabel"); lab.pack(anchor="w")
            Tip(lab, tip)
            val = ttk.Label(inner, text="—", style="Kpi.Card.TLabel"); val.pack(anchor="w")
            sub = ttk.Label(inner, text="", style="Muted.Card.TLabel"); sub.pack(anchor="w")
            self.kpi[key] = (val, sub)
            if key in ("cpu", "gpu", "ram"):
                c = tk.Canvas(inner, height=26, bg=P["card"], highlightthickness=0); c.pack(fill="x", pady=(6, 0))
                self.spark[key] = c

        nb = ttk.Notebook(body); nb.pack(fill="both", expand=True)
        L = ttk.Frame(nb); nb.add(L, text="Lanes")
        A = ttk.Frame(nb); nb.add(A, text="Accel")
        V = ttk.Frame(nb); nb.add(V, text="Vibrance")
        S = ttk.Frame(nb); nb.add(S, text="Smoothness")
        self.build_lanes(L)
        self.build_accel(A)
        self.build_vibrance(V)
        self.build_smooth(S)

        root.protocol("WM_DELETE_WINDOW", self.hide)  # X keeps Lanes running; Quit really exits
        if not self.running():
            self.start_stop()  # start Lanes when the window opens
        self.refresh()

    # --- Lanes tab ------------------------------------------------------
    def build_lanes(self, L):
        m = card(L, "Mode", "Pick what you're doing and Activate. Gaming waits for any game (Steam, Epic, Riot, Xbox, "
                            "GOG, EA, Ubisoft) and switches itself off after it. The others stay on until Deactivate. "
                            "Everything a mode changes goes back when it turns off.", fill="x")
        row = ttk.Frame(m, style="Card.TFrame"); row.pack(fill="x")
        self.profile = ttk.Combobox(row, state="readonly", width=16, values=list(lanes.profiles()))
        self.profile.set("Gaming" if "Gaming" in self.profile["values"] else self.profile["values"][0])
        self.profile.pack(side="left")
        self.profile.bind("<<ComboboxSelected>>", lambda e: self.show_desc())
        self.activate = button(row, "Activate", self.arm, accent=True, side="left", padx=8)
        self.game_msg = ttk.Label(row, style="Muted.Card.TLabel"); self.game_msg.pack(side="left", padx=4)
        self.boot = tk.BooleanVar(value=STARTUP_LNK.exists())
        cb = ttk.Checkbutton(row, text="Start with Windows", variable=self.boot, command=self.set_boot)
        cb.pack(side="right")
        self.desc = ttk.Label(m, style="Muted.Card.TLabel", wraplength=760, justify="left")
        self.desc.pack(anchor="w", pady=(8, 0))
        self.show_desc()

        row2 = ttk.Frame(m, style="Card.TFrame"); row2.pack(fill="x", pady=(10, 0))
        button(row2, "Add game…", self.add_game, "Pick a game's .exe; it then turns on Gaming.", side="left")
        button(row2, "Edit profiles…", self.edit_profiles, "Opens profiles.json: triggers, pause and boost lists.",
               side="left", padx=6)
        self.free_btn = button(row2, "Free RAM now", self.free_ram,
                               "Trims background apps' memory. Nothing is closed or paused.", side="left")
        self.admin_btn = button(row2, "Allow admin tweaks…", self.allow_admin,
                                "Lets modes pause Windows Update and clear cached memory. Windows asks you once. "
                                "Lanes can then only do those two things as admin, nothing else.",
                                side="left", padx=6)
        self.free_msg = ttk.Label(row2, style="Muted.Card.TLabel"); self.free_msg.pack(side="left", padx=8)
        self.focus = tk.BooleanVar(value=lanes.FOCUS.is_set())
        fc = ttk.Checkbutton(row2, text="Boost app in front", variable=self.focus,
                             command=lambda: lanes.FOCUS.set() if self.focus.get() else lanes.FOCUS.clear())
        fc.pack(side="right")
        Tip(fc, "The window you're using gets above-normal CPU priority.")

        o = card(L, "Optimized", "What the active profile changed, before and after. When it turns off, paused apps "
                                 "resume and priorities go back by themselves; the last run stays listed here.",
                 fill="both", expand=True, pady=(12, 0))
        self.opt_head = ttk.Label(o, style="Muted.Card.TLabel"); self.opt_head.pack(anchor="w", pady=(0, 6))
        oh = ttk.Frame(o, style="Card.TFrame"); oh.pack(fill="both", expand=True)
        ocols = ("app", "change", "before", "after")
        self.opt = ttk.Treeview(oh, columns=ocols, show="headings", selectmode="none", height=7)
        for c, w, title in zip(ocols, (200, 130, 170, 170), ("APP", "CHANGE", "BEFORE", "AFTER")):
            self.opt.heading(c, text=title, anchor="w"); self.opt.column(c, width=w, anchor="w")
        self.opt.tag_configure("on", foreground=P["ink"])
        self.opt.tag_configure("done", foreground=P["ink2"])
        self.opt.pack(fill="both", expand=True)
        self.opt_empty = ttk.Label(oh, text="Nothing optimized yet", style="Muted.Card.TLabel")

        q = card(L, "Queue", "Programs start when enough RAM is free. Heavy ones are paused during games.",
                 fill="both", expand=True, pady=(12, 0))
        cols = ("state", "kind", "ram", "cmd")
        holder = ttk.Frame(q, style="Card.TFrame"); holder.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(holder, columns=cols, show="headings", selectmode="browse", height=5)
        for c, w, title, anchor in zip(cols, (140, 90, 80, 420), ("STATE", "KIND", "RAM", "COMMAND"),
                                       ("w", "w", "e", "w")):
            self.tree.heading(c, text=title, anchor=anchor); self.tree.column(c, width=w, anchor=anchor)
        self.tree.pack(fill="both", expand=True)
        self.empty = ttk.Label(holder, text="Nothing queued", style="Muted.Card.TLabel")

        bar = ttk.Frame(q, style="Card.TFrame"); bar.pack(fill="x", pady=(10, 0))
        button(bar, "Add program…", self.add_program, side="left")
        button(bar, "New Claude session…", self.add_claude, "New git worktree + Claude Code session, queued.",
               side="left", padx=6)
        self.heavy = tk.BooleanVar()
        hc = ttk.Checkbutton(bar, text="Heavy", variable=self.heavy); hc.pack(side="left", padx=6)
        Tip(hc, "Programs added while this is ticked are paused during games.")
        button(bar, "End", self.remove, "Cancels a waiting job, or ends a running one.", side="right")
        button(bar, "Resume", lambda: self.pause_selected(False), side="right", padx=6)
        button(bar, "Pause", lambda: self.pause_selected(True), side="right")

    def bg(self, work, done):
        """Run work() off the window thread, then done(result or exception) on it (Tk is single-threaded)."""
        out = []
        def run():
            try:
                out.append(work())
            except Exception as e:  # shown to the user by done()
                out.append(e)
        t = threading.Thread(target=run, daemon=True); t.start()
        def poll():
            if t.is_alive():
                return self.root.after(150, poll)
            done(out[0] if out else None)
        poll()

    # --- Accel tab (Raw Accel) ------------------------------------------
    def build_accel(self, A):
        now = card(A, "Mouse now", "Raw Accel turns mouse speed into cursor and aim movement (curves, sensitivity, "
                                   "DPI normalising). Lanes can switch curves per profile.", fill="x")
        r = ttk.Frame(now, style="Card.TFrame"); r.pack(fill="x")
        self.ra_now = ttk.Label(r, text="…", style="Card.TLabel", font=(FONT, 12)); self.ra_now.pack(side="left")
        button(r, "Refresh", self.ra_refresh, side="right")
        self.build_curve(A)

        cols = ttk.Frame(A); cols.pack(fill="x", pady=(12, 0))
        cols.columnconfigure(0, weight=1, uniform="a"); cols.columnconfigure(1, weight=1, uniform="a")
        left, right = ttk.Frame(cols), ttk.Frame(cols)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6)); right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

        ev = card(left, "Everyday mouse", "The driver forgets your curve at every reboot. Saved here, Lanes puts it "
                                          "back whenever Lanes starts.", fill="both", expand=True)
        self.ra_every = ttk.Label(ev, style="Muted.Card.TLabel"); self.ra_every.pack(anchor="w", pady=(0, 10))
        button(ev, "Save current as everyday", lambda: self.ra_save("everyday"), anchor="w")

        pf = card(right, "Per profile", "Set a curve in Raw Accel and press Apply there, then save it to a profile. "
                                        "When the profile turns on Lanes switches to it; when it turns off your "
                                        "previous curve comes back.", fill="both", expand=True)
        r2 = ttk.Frame(pf, style="Card.TFrame"); r2.pack(fill="x")
        self.ra_prof = ttk.Combobox(r2, state="readonly", width=12, values=list(lanes.profiles()))
        self.ra_prof.set(self.ra_prof["values"][0]); self.ra_prof.pack(side="left")
        button(r2, "Use current", lambda: self.ra_save(self.ra_prof.get()), side="left", padx=6)
        button(r2, "Clear", self.ra_clear, side="left")
        self.ra_map = ttk.Label(pf, style="Muted.Card.TLabel"); self.ra_map.pack(anchor="w", pady=(10, 0))

        loc = card(A, "Raw Accel", fill="x", pady=(12, 0))
        r3 = ttk.Frame(loc, style="Card.TFrame"); r3.pack(fill="x")
        self.ra_path = ttk.Label(r3, style="Muted.Card.TLabel"); self.ra_path.pack(side="left")
        button(r3, "Open Raw Accel", self.ra_open, side="right")
        button(r3, "Change…", self.ra_change, "The folder with rawaccel.exe and wrapper.dll.", side="right", padx=6)
        self.ra_msg = ttk.Label(A, style="TLabel", foreground=P["muted"]); self.ra_msg.pack(anchor="w", pady=8)
        self.ra_refresh()

    # curve editor: the common Raw Accel modes, the fields each one uses (Raw Accel's own key names)
    CURVE_FIELDS = {"noaccel": [],
                    "classic": [("acceleration", "Acceleration"), ("exponentClassic", "Exponent"),
                                ("inputOffset", "Offset")],
                    "natural": [("decayRate", "Decay rate"), ("limit", "Limit"), ("inputOffset", "Offset")],
                    "power": [("scale", "Scale"), ("exponentPower", "Exponent"), ("outputOffset", "Output offset")]}

    def build_curve(self, A):
        c = card(A, "Curve", "Edit the curve here and Apply. The preview is an approximation of Raw Accel's own graph "
                             "(caps and gain mode not drawn); Raw Accel checks the numbers when you Apply.",
                  fill="x", pady=(12, 0))
        top = ttk.Frame(c, style="Card.TFrame"); top.pack(fill="x")
        self.cv_mode = ttk.Combobox(top, state="readonly", width=10, values=list(self.CURVE_FIELDS))
        self.cv_mode.pack(side="left")
        self.cv_mode.bind("<<ComboboxSelected>>", lambda e: self.curve_fields())
        ttk.Label(top, text="Sensitivity ×", style="Card.TLabel").pack(side="left", padx=(14, 4))
        self.cv_sens = tk.StringVar()
        ttk.Spinbox(top, textvariable=self.cv_sens, from_=0.01, to=20, increment=0.05, width=7,
                    command=self.curve_draw).pack(side="left")
        self.cv_box = ttk.Frame(top, style="Card.TFrame"); self.cv_box.pack(side="left", padx=(8, 0))
        button(top, "Apply", self.curve_apply, accent=True, side="right")
        button(top, "Reset", self.ra_refresh, "Load the curve Raw Accel is using now.", side="right", padx=6)
        self.cv_vars = {}
        self.cv_plot = tk.Canvas(c, height=150, bg=P["card"], highlightthickness=0)
        self.cv_plot.pack(fill="x", pady=(10, 0))
        self.cv_plot.bind("<Configure>", lambda e: self.curve_draw())
        self.cv_sens.trace_add("write", lambda *a: self.curve_draw())
        self.ra_cfg = None

    def curve_fields(self, acc=None):
        for w in self.cv_box.winfo_children():
            w.destroy()
        acc = acc or {}
        old = {k: v.get() for k, v in self.cv_vars.items()}
        self.cv_vars = {}
        for key, label in self.CURVE_FIELDS.get(self.cv_mode.get(), []):
            ttk.Label(self.cv_box, text=label, style="Card.TLabel").pack(side="left", padx=(8, 4))
            v = tk.StringVar(value=str(acc.get(key, old.get(key, ""))))
            v.trace_add("write", lambda *a: self.curve_draw())
            ttk.Entry(self.cv_box, textvariable=v, width=7).pack(side="left")
            self.cv_vars[key] = v
        self.curve_draw()

    def curve_values(self):
        num = lambda s, d=0.0: float(s) if s.strip() else d
        try:
            return num(self.cv_sens.get(), 1.0), {k: num(v.get()) for k, v in self.cv_vars.items()}
        except ValueError:
            return None, None

    def curve_draw(self):
        import math
        c = self.cv_plot
        c.delete("all")
        w, h = c.winfo_width(), int(c["height"])
        sens, p = self.curve_values()
        if w < 50 or sens is None:
            return
        mode, xmax = self.cv_mode.get(), 100.0

        def f(x):  # sensitivity at input speed x (counts/ms)
            if mode == "classic":
                d = max(0.0, x - p.get("inputOffset", 0))
                return 1 + (p.get("acceleration", 0) * d) ** max(0.0, p.get("exponentClassic", 2) - 1) if d else 1
            if mode == "natural":
                d = max(0.0, x - p.get("inputOffset", 0))
                return 1 + (p.get("limit", 1) - 1) * (1 - math.exp(-p.get("decayRate", 0) * d))
            if mode == "power":
                return max(p.get("outputOffset", 0), (p.get("scale", 1) * x) ** p.get("exponentPower", 0)) if x else 1
            return 1.0
        try:
            ys = [sens * f(xmax * i / 200) for i in range(201)]
        except (OverflowError, ValueError, ZeroDivisionError):
            return
        top = max(max(ys) * 1.15, sens * 1.5, 0.1)
        l, b = 36, h - 18  # room for labels
        for frac in (0, 0.5, 1):
            y = b - (b - 6) * frac
            c.create_line(l, y, w - 4, y, fill=P["line"])
            c.create_text(l - 6, y, text=f"{top * frac:.2g}", anchor="e", fill=P["muted"], font=(FONT, 8))
        for sx in (0, 25, 50, 75):
            x = l + (w - 4 - l) * sx / xmax
            c.create_text(x, h - 6, text=str(sx), fill=P["muted"], font=(FONT, 8))
        c.create_text(w - 4, h - 6, text="100 counts/ms", anchor="e", fill=P["muted"], font=(FONT, 8))
        pts = [q for i, y in enumerate(ys) for q in (l + (w - 4 - l) * i / 200, b - (b - 6) * y / top)]
        c.create_line(pts, fill=P["accent"], width=2)

    def curve_load(self, cfg):
        self.ra_cfg = cfg
        p = cfg["profiles"][0]
        acc = p.get("Whole or horizontal accel parameters", {})
        mode = acc.get("mode", "noaccel")
        self.cv_mode.config(values=list(self.CURVE_FIELDS) + ([] if mode in self.CURVE_FIELDS else [mode]))
        self.cv_mode.set(mode)
        self.cv_sens.set(str(p.get("Sensitivity multiplier", 1.0)))
        self.curve_fields(acc)

    def curve_apply(self):
        if not self.ra_cfg:
            return self.ra_msg.config(text="Read Raw Accel first (Refresh).")
        mode = self.cv_mode.get()
        if mode not in self.CURVE_FIELDS:
            return self.ra_msg.config(text=f"{mode} curves are edited in Raw Accel itself.")
        sens, vals = self.curve_values()
        if sens is None:
            return self.ra_msg.config(text="Numbers only, please.")
        cfg = json.loads(json.dumps(self.ra_cfg))
        p = cfg["profiles"][0]
        p["Sensitivity multiplier"] = sens
        acc = p["Whole or horizontal accel parameters"]
        acc["mode"] = mode
        acc.update(vals)
        f = lanes.MOUSE / "_editor.json"
        lanes.MOUSE.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(cfg, indent=2))
        self.ra_msg.config(text="Applying…")
        def done(r):
            self.ra_msg.config(text=f"Raw Accel said no: {r}" if isinstance(r, Exception)
                               else "Applied. Save it as everyday or to a profile to keep it.")
            self.ra_refresh()
        self.bg(lambda: lanes.ra("apply", f), done)

    def ra_open(self):
        d = lanes.ra_dir()
        if not d or not (d / "rawaccel.exe").exists():
            return messagebox.showerror("Lanes", "Set the Raw Accel folder first (Change…).")
        subprocess.Popen([str(d / "rawaccel.exe")], cwd=str(d))

    def ra_change(self):
        d = filedialog.askdirectory(title="Folder with rawaccel.exe and wrapper.dll")
        if not d:
            return
        if not (Path(d) / "wrapper.dll").exists():
            return messagebox.showerror("Lanes", "That folder has no wrapper.dll. Pick the folder with rawaccel.exe.")
        lanes.HOME.mkdir(exist_ok=True)
        lanes.RA_DIR_FILE.write_text(d)
        self.ra_refresh()

    def ra_refresh(self):
        d = lanes.ra_dir()
        self.ra_path.config(text=str(d) if d else "Not found")
        profs = lanes.profiles()
        self.ra_map.config(text="Saved: " + (" · ".join(n for n, p in profs.items() if p.get("rawaccel")) or "—"))
        self.ra_every.config(text="Saved" if (lanes.MOUSE / "everyday.json").exists() else "Not saved")
        if not d:
            return self.ra_now.config(text="Raw Accel not found")
        self.ra_now.config(text="Reading…")
        self.bg(lambda: json.loads(lanes.ra("read")), self.ra_show)

    def ra_show(self, cfg):
        if isinstance(cfg, Exception):
            return self.ra_now.config(text=f"Couldn't read Raw Accel: {cfg}")
        p = cfg["profiles"][0]
        acc = p.get("Whole or horizontal accel parameters", {})
        sens = next((v for k, v in p.items() if "ensitivity" in k and isinstance(v, (int, float))), None)
        mode = acc.get("mode", "?")
        extra = "" if mode == "noaccel" else f"  ·  accel {acc.get('acceleration')}  ·  limit {acc.get('limit')}"
        self.ra_now.config(text=f"{mode}{extra}" + (f"  ·  sens ×{sens}" if sens is not None else ""))
        self.curve_load(cfg)

    def ra_save(self, name):
        self.ra_msg.config(text="Saving…")
        def done(r):
            self.ra_msg.config(text=f"Couldn't save: {r}" if isinstance(r, Exception) else f"Saved as {name}")
            self.ra_refresh()
        self.bg(lambda: lanes.mouse_save(name), done)

    def ra_clear(self):
        name, profs = self.ra_prof.get(), lanes.profiles()
        if profs.get(name, {}).pop("rawaccel", None):
            lanes.save(lanes.PROFILES, profs)
        self.ra_msg.config(text=f"{name}: mouse cleared")
        self.ra_refresh()

    # --- Smoothness tab -------------------------------------------------
    def build_smooth(self, S):
        c = card(S, "Smoothness", "Frame rate measured by Intel PresentMon while you play. Play a few rounds in "
                                  "Baseline (measures, changes nothing) and a few in Gaming; Lanes compares them per "
                                  "game. 1% low is the frame rate your worst 1% of frames reach: the stutter number.",
                 fill="both", expand=True)
        self.sm_need = ttk.Label(c, style="Muted.Card.TLabel"); self.sm_need.pack(anchor="w", pady=(0, 8))
        self.sm_verdict = ttk.Frame(c, style="Card.TFrame"); self.sm_verdict.pack(fill="x", pady=(0, 8))
        holder = ttk.Frame(c, style="Card.TFrame"); holder.pack(fill="both", expand=True)
        cols = ("game", "mode", "played", "avg", "low1", "low01", "n")
        self.sm = ttk.Treeview(holder, columns=cols, show="headings", selectmode="none", height=10)
        for col, w, title, anchor in zip(cols, (230, 110, 90, 90, 90, 90, 80),
                                         ("GAME", "MODE", "PLAYED", "AVG FPS", "1% LOW", "0.1% LOW", "SESSIONS"),
                                         ("w", "w", "e", "e", "e", "e", "e")):
            self.sm.heading(col, text=title, anchor=anchor); self.sm.column(col, width=w, anchor=anchor)
        self.sm.pack(fill="both", expand=True)
        self.sm_empty = ttk.Label(holder, text="No measured games yet", style="Muted.Card.TLabel")
        bar = ttk.Frame(c, style="Card.TFrame"); bar.pack(fill="x", pady=(10, 0))
        button(bar, "Measure next game without optimizing", self.baseline_next,
               "Activates Baseline: the next game is measured and nothing is changed.", side="left")
        self.sm_seen = None
        self.smooth_refresh()

    def baseline_next(self):
        lanes.ACTIVE = "Baseline"
        if not self.running():
            self.start_stop()

    def smooth_refresh(self):
        f = lanes.HOME / "sessions.jsonl"
        try:
            stamp = f.stat().st_mtime
        except OSError:
            stamp = None
        need = ("PresentMon missing from Lanes' tools folder" if not tweaks.presentmon() else
                "Needs admin tweaks (Lanes tab > Allow admin tweaks…): Windows only lets admins read frame timings"
                if not tweaks.admin_ready() else "")
        self.sm_need.config(text=need)
        if stamp == self.sm_seen:
            return
        self.sm_seen = stamp
        groups = {}
        for line in (f.read_text().splitlines() if stamp else []):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            fp = r.get("fps")
            if fp and fp.get("frames"):
                groups.setdefault((fp["game"], r["profile"]), []).append(fp)
        agg = {}
        for key, runs in groups.items():
            frames = sum(x["frames"] for x in runs)
            secs = sum(x["seconds"] for x in runs) or 1
            w = lambda k: sum(x[k] * x["frames"] for x in runs) / frames  # sessions weighted by frames
            agg[key] = {"avg": frames / secs, "low1": w("low1"), "low01": w("low01"), "secs": secs, "n": len(runs)}
        self.sm.delete(*self.sm.get_children())
        for (game, mode), a in sorted(agg.items()):
            mins = a["secs"] / 60
            self.sm.insert("", "end", values=(game, mode, f"{mins:.0f} min" if mins >= 1 else "<1 min",
                                              f"{a['avg']:.0f}", f"{a['low1']:.0f}", f"{a['low01']:.0f}", a["n"]))
        if agg:
            self.sm_empty.place_forget()
        else:
            self.sm_empty.place(relx=0.5, rely=0.5, anchor="center")
        for w_ in self.sm_verdict.winfo_children():
            w_.destroy()
        for game in sorted({g for g, _ in agg}):
            on, off = agg.get((game, "Gaming")), agg.get((game, "Baseline"))
            if not (on and off):
                continue
            if min(on["secs"], off["secs"]) < 300:  # a couple of minutes each is too noisy to call
                text, colour = f"{game}: play 5+ minutes in each mode for a fair comparison", P["muted"]
            else:
                d1, da = on["low1"] / off["low1"] - 1, on["avg"] / off["avg"] - 1
                text = f"{game}: Gaming vs Baseline · 1% low {d1:+.0%} · avg {da:+.0%}"
                colour = P["muted"] if abs(d1) < 0.03 else P["live"] if d1 > 0 else P["warn"]  # under 3% is noise
                if abs(d1) < 0.03:
                    text += " · about the same"
            ttk.Label(self.sm_verdict, text=text, style="Card.TLabel", foreground=colour,
                      font=(FONT, 11)).pack(anchor="w")

    # --- Vibrance tab ---------------------------------------------------
    def build_vibrance(self, V):
        cfg = lanes.vib_cfg()
        top = card(V, "Per-app vibrance", "Digital vibrance makes colours punchier so enemies stand out. Lanes raises "
                                          "it only while a listed app is in front, and keeps your desktop level "
                                          "everywhere else.", fill="x")
        r = ttk.Frame(top, style="Card.TFrame"); r.pack(fill="x")
        self.vib_on = tk.BooleanVar(value=cfg.get("enabled", False))
        ttk.Checkbutton(r, text="On", variable=self.vib_on,
                        command=lambda: self.vib_edit(enabled=self.vib_on.get())).pack(side="left")
        self.vib_msg = ttk.Label(r, style="Muted.Card.TLabel"); self.vib_msg.pack(side="right")

        w = card(V, "Desktop", "Level for every app not in the list below.", fill="x", pady=(12, 0))
        rw = ttk.Frame(w, style="Card.TFrame"); rw.pack(fill="x")
        self.vib_win = tk.IntVar(value=vibrance.percent(cfg.get("windows", 0)))
        self.vib_win_lbl = ttk.Label(rw, width=5, style="Card.TLabel")
        ttk.Scale(rw, from_=50, to=100, variable=self.vib_win, length=360,
                  command=lambda _: self.vib_win_lbl.config(text=f"{self.vib_win.get()}%")).pack(side="left")
        self.vib_win_lbl.pack(side="left", padx=8); self.vib_win_lbl.config(text=f"{self.vib_win.get()}%")
        button(rw, "Save", lambda: self.vib_edit(windows=self.level(self.vib_win.get())), side="left")

        a = card(V, "Apps", fill="both", expand=True, pady=(12, 0))
        self.vib_tree = ttk.Treeview(a, columns=("app", "lvl"), show="headings", height=4, selectmode="browse")
        self.vib_tree.heading("app", text="PROGRAM", anchor="w"); self.vib_tree.heading("lvl", text="VIBRANCE", anchor="e")
        self.vib_tree.column("app", width=420, anchor="w"); self.vib_tree.column("lvl", width=90, anchor="e")
        self.vib_tree.pack(fill="both", expand=True)
        ra = ttk.Frame(a, style="Card.TFrame"); ra.pack(fill="x", pady=(10, 0))
        self.vib_app = tk.IntVar(value=100)
        self.vib_app_lbl = ttk.Label(ra, width=5, text="100%", style="Card.TLabel")
        ttk.Scale(ra, from_=50, to=100, variable=self.vib_app, length=240,
                  command=lambda _: self.vib_app_lbl.config(text=f"{self.vib_app.get()}%")).pack(side="left")
        self.vib_app_lbl.pack(side="left", padx=8)
        button(ra, "Remove", self.vib_remove, side="right")
        button(ra, "Set selected", self.vib_set, side="right", padx=6)
        button(ra, "Add app…", self.vib_add, "Pick a program's .exe; it gets the level on the slider.", side="right")
        try:
            vibrance.displays()
            self.vib_msg.config(text="NVIDIA ✓")
        except OSError as e:
            self.vib_msg.config(text="No NVIDIA driver")
            Tip(self.vib_msg, f"{e}. AMD isn't supported yet.")
        self.vib_list()

    @staticmethod
    def level(pct):
        return round((int(pct) - 50) * vibrance.MAX / 50)

    def vib_edit(self, **changes):
        cfg = lanes.vib_cfg(); cfg.update(changes); lanes.save(lanes.VIBRANCE, cfg)
        self.vib_list()

    def vib_list(self):
        self.vib_tree.delete(*self.vib_tree.get_children())
        for app, lvl in sorted(lanes.vib_cfg().get("apps", {}).items()):
            self.vib_tree.insert("", "end", iid=app, values=(app, f"{vibrance.percent(lvl)}%"))

    def vib_add(self):
        exe = filedialog.askopenfilename(title="The program's .exe", filetypes=[("Programs", "*.exe")])
        if exe:
            cfg = lanes.vib_cfg()
            cfg.setdefault("apps", {})[Path(exe).name.lower()] = self.level(self.vib_app.get())
            self.vib_edit(apps=cfg["apps"])

    def vib_set(self):
        sel = self.vib_tree.selection()
        if not sel:
            return messagebox.showinfo("Lanes", "Pick an app in the list first.")
        apps = lanes.vib_cfg().get("apps", {}); apps[sel[0]] = self.level(self.vib_app.get())
        self.vib_edit(apps=apps)

    def vib_remove(self):
        sel = self.vib_tree.selection()
        if sel:
            apps = lanes.vib_cfg().get("apps", {}); apps.pop(sel[0], None)
            self.vib_edit(apps=apps)

    # --- daemon ---------------------------------------------------------
    def running(self):
        return self.thread is not None and self.thread.is_alive()

    def start_stop(self):
        if self.running():
            lanes.STOP.set()
            self.thread.join(timeout=5)
        else:
            self.thread = threading.Thread(target=self.run_daemon, daemon=True)
            self.thread.start()

    def run_daemon(self):
        try:
            lanes.daemon()
        except SystemExit as e:  # another Lanes is already running
            def bail():
                messagebox.showinfo("Lanes", "Lanes is already open. Look for it in the taskbar.")
                self.root.destroy()
            self.root.after(0, bail)

    def arm(self):
        # off works mid-match too: the loop resumes everything it paused
        lanes.ACTIVE = None if lanes.ACTIVE else self.profile.get()
        if lanes.ACTIVE and not self.running():  # Activate after Stop would otherwise do nothing
            self.start_stop()

    def add_game(self):
        exe = filedialog.askopenfilename(title="The game's .exe (the one running during a match)",
                                         filetypes=[("Programs", "*.exe")])
        if not exe:
            return
        profs = lanes.profiles()
        if "Gaming" not in profs:
            messagebox.showerror("Lanes", "There's no profile called Gaming. Use Edit profiles… instead.")
            return
        name = Path(exe).name.lower()
        if name not in profs["Gaming"]["trigger"]:
            profs["Gaming"]["trigger"].append(name)
            lanes.save(lanes.PROFILES, profs)
        messagebox.showinfo("Lanes", f"{name} now turns on the Gaming profile.")

    def show_desc(self):
        self.desc.config(text=lanes.profiles().get(self.profile.get(), {}).get("desc", ""))

    def allow_admin(self):
        if tweaks.admin_ready():
            if messagebox.askyesno("Lanes", "Turn admin tweaks off? Windows asks you to confirm."):
                threading.Thread(target=tweaks.remove_admin, daemon=True).start()
            return
        self.admin_btn.config(state="disabled"); self.free_msg.config(text="Answer the Windows prompt…")
        job = threading.Thread(target=tweaks.setup_admin, daemon=True)
        job.start()
        def done():
            if job.is_alive():
                return self.root.after(300, done)
            self.admin_btn.config(state="normal")
            self.free_msg.config(text="Admin tweaks on ✓" if tweaks.admin_ready() else "Not allowed")
        done()

    def edit_profiles(self):
        lanes.profiles()  # writes the default file the first time
        os.startfile(lanes.PROFILES)  # opens in the default .json editor (Notepad if none)

    def free_ram(self):
        self.free_btn.config(state="disabled"); self.free_msg.config(text="Freeing…")
        result = []
        job = threading.Thread(target=lambda: result.append(lanes.free_ram()), daemon=True)
        job.start()
        def done():  # Tk may only be touched from this thread, so poll instead of calling back
            if job.is_alive():
                return self.root.after(200, done)
            self.free_btn.config(state="normal")
            self.free_msg.config(text=f"{result[0]:.1f} GB trimmed" if result else "Couldn't free RAM")
        done()

    def set_boot(self):
        if self.boot.get():
            make_shortcut(STARTUP_LNK, "--min")
        else:
            STARTUP_LNK.unlink(missing_ok=True)

    def hide(self):
        if not TRAY:  # no tray icon: keep it in the taskbar instead
            return self.root.iconify()
        self.root.withdraw()
        if not getattr(App, "told", False):
            App.told = True
            TRAY[0].notify("Still running by the clock. Ctrl+Alt+L opens it, Ctrl+Alt+G toggles Gaming.", "Lanes")

    def close(self):
        if TRAY:
            TRAY[0].stop()
        if self.running():
            lanes.STOP.set()          # un-pauses anything game mode paused
            self.thread.join(timeout=5)
        self.root.destroy()           # programs Lanes started keep running

    # --- list -----------------------------------------------------------
    def jobs(self):
        state = lanes.load(lanes.STATE, {}) if self.running() else {}
        queued = [lanes.load(f, None) for f in lanes.QUEUE.glob("*.json")] if lanes.QUEUE.exists() else []
        return state, state.get("running", []), sorted(filter(None, queued), key=lambda j: j["created"])

    def refresh(self):
        state, running, queued = self.jobs()
        on = self.running()
        self.toggle.config(text="Stop" if on else "Start")
        self.pill.config(text="● Running" if on else "● Stopped", foreground=P["live"] if on else P["muted"])
        armed = lanes.ACTIVE
        vals = list(lanes.profiles())
        if list(self.profile["values"]) != vals:
            self.profile.config(values=vals); self.ra_prof.config(values=vals)
        self.profile.config(state="disabled" if armed else "readonly")
        if armed:
            self.profile.set(armed)
        self.activate.config(text="Deactivate" if armed else "Activate")
        self.admin_btn.config(text="Admin tweaks on ✓" if tweaks.admin_ready() else "Allow admin tweaks…")
        live = on and state.get("profile")
        msg = "On" if live else "Waiting for game" if armed and on else "Lanes stopped" if armed else ""
        self.game_msg.config(text=msg)

        # KPIs: grey when calm, accent when a profile is on, warn when RAM is short
        val, sub = self.kpi["mode"]
        val.config(text=armed or "Off", foreground=P["accent"] if live else P["ink"] if armed else P["muted"])
        sub.config(text=msg.lower() if armed else "no profile")
        val, sub = self.kpi["paused"]
        n = len(state.get("paused", []))
        val.config(text=str(n)); sub.config(text="processes" if n != 1 else "process")
        self.meters()
        self.smooth_refresh()

        self.show_optimized(state if on else lanes.load(lanes.STATE, {}), on)

        game_paused = set(state.get("paused", []))
        sel = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        for j in running:
            st = "Paused (profile)" if j["pid"] in game_paused else "Paused" if j["id"] in self.manual else "Running"
            self.tree.insert("", "end", iid=j["id"], values=(st + (" · heavy" if j["heavy"] else ""), j["kind"],
                             f"{j.get('rss_gb', 0):.1f} GB", " ".join(j["cmd"])))
        for j in queued:
            self.tree.insert("", "end", iid=j["id"], values=("Waiting" + (" · heavy" if j["heavy"] else ""),
                             j["kind"], "—", " ".join(j["cmd"])))
        if running or queued:
            self.empty.place_forget()
        else:
            self.empty.place(relx=0.5, rely=0.55, anchor="center")
        if sel and self.tree.exists(sel[0]):
            self.tree.selection_set(sel[0])
        self.tick = self.root.after(1000, self.refresh)

    def meters(self):
        """CPU, GPU and RAM cards: value now, one line of detail, a 60-second sparkline. Warn colour at 90%+."""
        vm = psutil.virtual_memory()
        g = gpu.stats()
        now = {"cpu": psutil.cpu_percent(None), "ram": vm.percent, "gpu": g["load"] if g else None}
        free = vm.available / lanes.GB
        detail = {"cpu": f"{psutil.cpu_count()} threads",
                  "ram": f"{free:.1f} GB free of {vm.total / lanes.GB:.0f}",
                  "gpu": f"VRAM {g['vram_used']:.1f}/{g['vram_total']:.0f} GB · {g['temp']}°C" if g else "No NVIDIA GPU"}
        for key, v in now.items():
            HIST[key].append(v or 0)
            hot = v is not None and v >= 90 or key == "ram" and free < lanes.RESERVE_GB
            val, sub = self.kpi[key]
            val.config(text="—" if v is None else f"{v:.0f}%", foreground=P["warn"] if hot else P["ink"])
            sub.config(text=detail[key])
            c = self.spark[key]
            c.delete("all")
            w, h = c.winfo_width(), 26
            pts = list(HIST[key])
            if w > 10 and len(pts) > 1 and v is not None:
                step = w / (HIST[key].maxlen - 1)
                x0 = w - step * (len(pts) - 1)
                xy = [q for i, p in enumerate(pts) for q in (x0 + i * step, h - 2 - (h - 4) * p / 100)]
                c.create_polygon(xy + [w, h, x0, h], fill=P["sel"], outline="")
                c.create_line(xy, fill=P["warn"] if hot else P["accent"], width=1.5)

    def switch_theme(self):
        global P
        P = LIGHT if P is DARK else DARK
        lanes.HOME.mkdir(exist_ok=True)
        lanes.save(UI_PREFS, {"theme": "dark" if P is DARK else "light"})
        self.root.after_cancel(self.tick)
        for w in self.root.winfo_children():
            w.destroy()
        App(self.root, self.thread, self.manual)  # same Lanes, redrawn in the other colours

    def show_optimized(self, state, on):
        """Before/after rows for the running profile, else the last run with what came back."""
        import time
        sess = state.get("session") if on else None
        rec, live = (sess, True) if sess else (state.get("last"), False)
        gb = lambda v: "<0.1 GB" if v < 0.1 else f"{v:.1f} GB"
        hhmm = lambda t: time.strftime("%H:%M", time.localtime(t))
        rows = []
        if rec:
            for r in rec.get("paused", {}).values():
                rows.append((r["name"], "Paused", f"Running · {gb(r['before_gb'])}",
                             f"Frozen · {gb(r.get('now_gb', 0))}" if live else "Resumed ✓"))
            for name in rec.get("boosted", {}).values():
                rows.append((name, "CPU priority", "Normal", "Above normal" if live else "Normal ✓"))
            if rec.get("freed"):
                rows.append(("Background apps", "RAM trimmed", f"{rec['ram_before']:.1f} GB free",
                             f"+{rec['freed']:.1f} GB freed" if live else "Reloads as needed ✓"))
            for name in rec.get("calmed", {}).values():
                rows.append((name, "Calmed (CPU hog)", "Normal", "Below normal" if live else "Normal ✓"))
            if rec.get("mouse"):
                rows.append(("Mouse", "Raw Accel", "Everyday curve",
                             f"{rec['profile']} curve" if live else "Everyday curve ✓"))
            tw = rec.get("tweaks") or {}
            if tw.get("power"):
                rows.append(("Power plan", "Switched", tw["power"]["old_name"],
                             tw["power"]["new_name"] if live else f"{tw['power']['old_name']} ✓"))
            if tw.get("dnd"):
                rows.append(("Notifications", "Do Not Disturb", "On", "Silenced" if live else "On ✓"))
            up = tw.get("updates")
            if up and up.get("stopped"):
                rows.append(("Windows Update", "Paused", "Running", "Paused" if live else "Running ✓"))
            elif up and up.get("why"):
                rows.append(("Windows Update", "Not paused", "Running", up["why"].capitalize()))
            if tw.get("standby", {}).get("ok") or rec.get("purges"):
                n = 1 + rec.get("purges", 0) if tw.get("standby", {}).get("ok") else rec["purges"]
                rows.append(("Cached memory", "Cleared", f"{n}×", f"+{tw.get('standby', {}).get('freed_gb', 0):.1f} GB free"
                             if live else "Refills as needed ✓"))
            game = f" · {rec['game']}" if rec.get("game") else ""
            if live:
                f = tweaks.fps_live() if rec.get("measuring") else None
                fps = f" · {f['avg_fps']:.0f} fps · 1% low {f['low1']:.0f}" if f else ""
                self.opt_head.config(text=f"{rec['profile']} on since {hhmm(rec['start'])}{game}{fps}")
            else:
                mins = max(1, round((rec["end"] - rec["start"]) / 60))
                pk = rec.get("peak") or {}
                peak = (f" · peak CPU {pk['cpu']}% · GPU {pk['gpu']}% · RAM {pk['ram_gb']:.0f} GB" if pk else "")
                f = rec.get("fps")
                fps = f" · {f['avg_fps']:.0f} fps · 1% low {f['low1']:.0f}" if f else ""
                self.opt_head.config(text=f"Last: {rec['profile']}{game} {hhmm(rec['start'])}–{hhmm(rec['end'])} "
                                          f"({mins} min){fps}{peak} · everything restored ✓")
        else:
            self.opt_head.config(text="")
        vib = state.get("vibrance") if on else None
        if vib and vib.get("level") != vib.get("desktop"):
            rows.append((vib.get("app") or "App in front", "Vibrance", f"{vibrance.percent(vib['desktop'])}%",
                         f"{vibrance.percent(vib['level'])}%"))
        if [self.opt.item(i, "values") for i in self.opt.get_children()] != [tuple(map(str, r)) for r in rows]:
            self.opt.delete(*self.opt.get_children())
            for r in rows:
                self.opt.insert("", "end", values=r, tags=("on" if live or r[1] == "Vibrance" else "done",))
        if rows:
            self.opt_empty.place_forget()
        else:
            self.opt_empty.place(relx=0.5, rely=0.5, anchor="center")

    def selected(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Lanes", "Pick a row first.")
            return None, None
        _, running, queued = self.jobs()
        for j in running:
            if j["id"] == sel[0]:
                return j, "running"
        return next((j for j in queued if j["id"] == sel[0]), None), "queued"

    # --- buttons --------------------------------------------------------
    def add_program(self):
        exe = filedialog.askopenfilename(title="Program to run", filetypes=[("Programs", "*.exe *.bat *.cmd"), ("All", "*.*")])
        if not exe:
            return
        args = simpledialog.askstring("Lanes", "Arguments (optional), e.g. a .blend file path:", parent=self.root)
        if args is None:
            return
        argv = [a.strip('"') for a in shlex.split(args, posix=False)]
        lanes.submit([exe, *argv], cwd=str(Path(exe).parent), heavy=self.heavy.get())

    def add_claude(self):
        repo = filedialog.askdirectory(title="Git repo for the new Claude session")
        if not repo:
            return
        branch = simpledialog.askstring("Lanes", "Branch name (leave blank for automatic):", parent=self.root)
        if branch is None:
            return
        try:
            lanes.claude(repo, branch.strip() or None)
        except (subprocess.CalledProcessError, OSError) as e:
            messagebox.showerror("Lanes", f"Couldn't create the worktree (is it a git repo, and is the branch name new?)\n\n{e}")

    def pause_selected(self, pause):
        job, where = self.selected()
        if not job:
            return
        if where != "running":
            messagebox.showinfo("Lanes", "That job hasn't started yet.")
            return
        pids = [p.pid for p in lanes.tree(job["pid"])]
        if pause:
            lanes.pause(pids); self.manual.add(job["id"])
        else:
            lanes.resume(pids); self.manual.discard(job["id"])

    def remove(self):
        job, where = self.selected()
        if not job:
            return
        if where == "queued":
            lanes.cancel(job["id"])
        elif messagebox.askyesno("Lanes", f"End {job['kind']} (pid {job['pid']})? Unsaved work in it will be lost."):
            procs = lanes.tree(job["pid"])
            lanes.resume([p.pid for p in procs])  # a frozen process can't exit cleanly
            lanes.apply(procs, lambda p: p.kill())
            self.manual.discard(job["id"])


if __name__ == "__main__":
    import ctypes
    if "--admin" in sys.argv:  # run by the "Lanes Admin" task: one fixed action, then exit
        tweaks.admin_run()
        sys.exit()
    if "--watch" in sys.argv:  # started by Lanes: cleans up if Lanes is killed mid-mode
        lanes.watch(int(sys.argv[sys.argv.index("--watch") + 1]))
        sys.exit()
    if "--fps" in sys.argv:  # started elevated by the admin task: measure one game's frame times
        tweaks.fps_capture(sys.argv[sys.argv.index("--fps") + 1])
        sys.exit()
    if "--clean" in sys.argv:  # started elevated by the admin task: the cleanup places that need admin
        import cleaner
        cleaner.run_job(tweaks.HOME)
        sys.exit()
    if "--install" in sys.argv:
        install()
        sys.exit()
    if "--uninstall" in sys.argv:
        tk.Tk().withdraw()
        uninstall()
        sys.exit()
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Lanes.App")  # own taskbar icon, not Python's
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # crisp text on scaled displays
    except (AttributeError, OSError):
        pass
    P = {"dark": DARK, "light": LIGHT}.get(lanes.load(UI_PREFS, {}).get("theme"), None) or palette()
    if "--light" in sys.argv:
        P = LIGHT
    if "--dark" in sys.argv:
        P = DARK
    root = tk.Tk()
    App(root)
    threading.Thread(target=hotkey_thread, daemon=True).start()
    threading.Thread(target=tray_thread, daemon=True).start()
    pump(root)
    if "--min" in sys.argv:  # started with Windows: wait by the clock
        root.after(1500, lambda: root.withdraw() if TRAY else root.iconify())
    root.mainloop()
