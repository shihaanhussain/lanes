"""Boxes on the desktop: real folders, notes, to-dos and a clock.

Lanes keeps and saves everything. One small process of its own (`boxes.py --boxes`, tkinter) only draws: it gets the
boxes as JSON lines on its input and answers with what the user moved, typed or ticked. It ends when Lanes does, and
Lanes stops it while a game's mode is on, so nothing is drawn or running beside a game.
A folder box shows an ordinary folder. Nothing here moves, renames or deletes a file. Riot's folders are left alone.
"""
import ctypes, json, os, queue, subprocess, sys, threading, time, uuid
from ctypes import wintypes as w

import worker
from lanelook import DARK, LIGHT, fonts, light, mark

KINDS = {"folder": "Folder", "note": "Note", "todo": "To-do", "clock": "Clock"}
SIZE = {"folder": (380, 280), "note": (280, 220), "todo": (280, 260), "clock": (280, 130)}
MOST, SHOWN, TEXT = 20, 300, 20000
CLOUD = 0x1000 | 0x40000 | 0x400000  # offline, or opened from the cloud: never fetched just for a logo
RIOT = ("riot games", "valorant", "riot client", "riot vanguard")


# ---------- Lanes' side: what is saved, and the process ----------
_LOCK, _PROC, _TRIES, _GAMING = threading.RLock(), [None], [], [False]
ERROR = [""]


def _read():
    import store
    d = store.get("boxes") or {}
    return {"on": bool(d.get("on")), "list": [b for b in d.get("list") or [] if isinstance(b, dict) and b.get("kind") in KINDS]}


def _write(d):
    import store
    store.put("boxes", d)


def status():
    d = _read()
    return {"on": d["on"], "most": MOST, "error": ERROR[0], "paused": bool(d["on"] and _GAMING[0]),
            "list": [{"id": b["id"], "kind": b["kind"], "title": b["title"], "path": b.get("path", ""),
                      "missing": b["kind"] == "folder" and not os.path.isdir(b.get("path", "")), "filled": bool(b.get("text") or b.get("items"))} for b in d["list"]]}


def add(kind, title="", path=""):
    if kind not in KINDS:
        return "That kind of box isn't one Lanes knows."
    path = os.path.normpath(str(path).strip().strip('"')) if kind == "folder" and str(path).strip() else ""
    if kind == "folder":
        if not os.path.isabs(path) or not os.path.isdir(path):
            return "That folder isn't there. Choose another one."
        if any(r in path.lower() for r in RIOT):
            return "Lanes leaves Riot's folders alone."
    with _LOCK:
        d = _read()
        if len(d["list"]) >= MOST:
            return f"There's room for {MOST} boxes. Remove one first."
        b = {"id": uuid.uuid4().hex[:8], "kind": kind, "title": (str(title).strip() or os.path.basename(path) or path or KINDS[kind])[:60], "pos": {}}
        if path:
            b["path"] = path
        _write({"on": True, "list": d["list"] + [b]})
    _TRIES.clear()
    push()
    return ""


def rename(i, title):
    return _change(i, title=str(title).strip()[:60]) if str(title).strip() else "Give the box a name."


def _change(i, **new):
    with _LOCK:
        d = _read()
        b = next((b for b in d["list"] if b["id"] == i), None)
        if not b:
            return "That box is gone already."
        b.update(new)
        _write(d)
    push()
    return ""


def remove(i):
    with _LOCK:
        d = _read()
        _write({**d, "list": [b for b in d["list"] if b["id"] != i]})
    push()
    return ""


def turn(on):
    with _LOCK:
        _write({**_read(), "on": bool(on)})
    ERROR[0] = ""
    _TRIES.clear()
    push()
    return ""


def heard(m):
    """Save what the user did in a box. Only the parts a box may change, within limits."""
    with _LOCK:
        d = _read()
        b = next((b for b in d["list"] if b["id"] == m.get("id")), None)
        if not b:
            return
        p = m.get("pos")
        if isinstance(p, dict):
            for k, v in p.items():
                if isinstance(v, list) and len(v) == 4 and all(isinstance(n, int) and abs(n) < 100000 for n in v):
                    b.setdefault("pos", {}).pop(k, None)
                    b["pos"][str(k)[:400]] = v
            b["pos"] = dict(list(b["pos"].items())[-12:])  # the last dozen screen setups
        if b["kind"] == "note" and isinstance(m.get("text"), str):
            b["text"] = m["text"][:TEXT]
        if b["kind"] == "todo" and isinstance(m.get("items"), list):
            b["items"] = [{"t": str(x.get("t", ""))[:200], "done": bool(x.get("done"))} for x in m["items"][:100] if isinstance(x, dict)]
        _write(d)


def _spawn(first):
    cmd = [sys.executable, "--boxes"] if getattr(sys, "frozen", False) else [sys.executable, "-B", os.path.abspath(__file__), "--boxes"]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8",
                         creationflags=0x08000000 | 0x4000)  # no console, below normal priority
    return worker.send_first(p, first)


def _listen(p):
    for line in p.stdout:
        try:
            m = json.loads(line)
            if m.get("ready") is True:
                p.ready.set()
            else:
                heard(m)
        except (ValueError, AttributeError, TypeError):
            pass


_SENDING = _AGAIN = False
_GENERATION = 0


def push():
    """One sender at a time. A slow pipe must not block edits or Stop."""
    global _SENDING, _AGAIN
    with _LOCK:
        if _SENDING:
            _AGAIN = True
            return
        _SENDING = True
    try:
        while True:
            with _LOCK:
                _AGAIN = False
                generation = _GENERATION
            _push(generation)
            with _LOCK:
                if not _AGAIN:
                    _SENDING = False
                    return
    except BaseException:
        with _LOCK:
            _SENDING = False
        raise


def _push(generation):
    with _LOCK:
        d, p = _read(), _PROC[0]
        want = d["on"] and d["list"] and not _GAMING[0]
        if p and p.poll() is not None:
            p = _PROC[0] = None
        if not want:
            _PROC[0] = None
    if not want:
        if p:
            _close(p)
        return
    if p:
        try:
            p.stdin.write(json.dumps({"boxes": d["list"]}) + "\n")
            p.stdin.flush()
            return
        except (OSError, ValueError):
            worker.end(p)
            with _LOCK:
                if _PROC[0] is p:
                    _PROC[0] = None
    with _LOCK:
        if generation != _GENERATION:
            return
        now = time.monotonic()
        _TRIES[:] = [t for t in _TRIES if now - t < 300]
        if len(_TRIES) >= 3:
            ERROR[0] = "The boxes keep closing on this PC. Turn them off and on to try again."
            return
        _TRIES.append(now)
    try:
        p = _spawn({"boxes": d["list"]})
    except OSError as e:
        ERROR[0] = f"Windows didn't let the boxes start ({e})."
        return
    p.ready = threading.Event()
    with _LOCK:
        if generation == _GENERATION:
            _PROC[0] = p
            p.reader = threading.Thread(target=_listen, args=(p,), daemon=True)
            p.reader.start()
            return
    worker.end(p)  # Stop arrived during launch


def _close(p):
    try:
        p.stdin.close()  # EOF asks the desktop to flush edits and quit
    except (OSError, ValueError):
        pass
    try:
        p.wait(4)
    except subprocess.TimeoutExpired:
        worker.end(p)
    p.reader.join(2)


def stop():
    """Close the boxes. They hand over anything just typed first."""
    global _GENERATION, _AGAIN
    with _LOCK:
        _GENERATION += 1
        _AGAIN = False
        p, _PROC[0] = _PROC[0], None
        sending = _SENDING
    if p:
        if sending:
            worker.end(p)  # closing a pipe another thread is writing can block
            p.reader.join(2)
        else:
            _close(p)


def tick(gaming):
    """Every few seconds from Lanes: away while a game's mode is on, back afterwards, and started again if it ended."""
    was, _GAMING[0] = _GAMING[0], bool(gaming)
    with _LOCK:
        d, p = _read(), _PROC[0]
    alive = bool(p and p.poll() is None)
    if was and not gaming:
        _TRIES.clear()  # coming back from a game isn't a crash
    if alive != bool(d["on"] and d["list"] and not gaming):
        push()


def trial():
    """Can this copy of Lanes draw boxes at all? Nothing is shown."""
    p = _spawn({"trial": True})
    try:
        p.wait(60)  # one short line; a very busy PC is slow to start it
    except subprocess.TimeoutExpired:
        worker.end(p)
    try:
        return json.loads(p.stdout.readline()).get("ready") is True
    except (ValueError, AttributeError, OSError):
        return False
    finally:
        p.stdin.close()
        p.stdout.close()


# ---------- where a box goes: plain sums, no windows ----------
def layout_key(mons):
    """A name for this set of screens. A box remembers its place for each."""
    return "|".join(f"{r - x}x{b - y}@{x},{y}*{s:g}" for x, y, r, b, s in sorted(m["all"] + (m["scale"],) for m in mons))


def _fit(rect, area):
    x, y, wd, ht = rect
    l, t, r, b = area
    wd, ht = min(wd, r - l), min(ht, b - t)
    return [max(l, min(x, r - wd)), max(t, min(y, b - ht)), wd, ht]


def place(pos, key, mons, kind, n):
    """[x, y, w, h] for a box: its own place on these screens, or a free-looking one down the right of the main screen."""
    main = next((m for m in mons if m["all"][:2] == (0, 0)), mons[0])
    if key in pos:
        x, y, wd, ht = pos[key]
        cx, cy = x + wd // 2, y + 10
        on = next((m for m in mons if m["all"][0] <= cx < m["all"][2] and m["all"][1] <= cy < m["all"][3]), main)
        return _fit([x, y, wd, ht], on["work"])
    s = main["scale"]
    l, t, r, b = main["work"]
    wd, ht = (int(v * s) for v in SIZE[kind])
    row, gap = max(1, int((b - t) // (300 * s))), int(16 * s)
    return _fit([r - (n // row + 1) * int(396 * s), t + gap + (n % row) * int(296 * s), wd, ht], main["work"])


# ---------- the boxes' own process ----------
def screens():
    class INFO(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("all", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]
    out, u = [], ctypes.windll.user32
    proto = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ssize_t)

    def each(h, _dc, _r, _l):
        i, dx, dy = INFO(ctypes.sizeof(INFO)), ctypes.c_uint(96), ctypes.c_uint(96)
        if u.GetMonitorInfoW(ctypes.c_void_p(h), ctypes.byref(i)):
            try:
                ctypes.windll.shcore.GetDpiForMonitor(ctypes.c_void_p(h), 0, ctypes.byref(dx), ctypes.byref(dy))
            except (AttributeError, OSError):
                pass
            box = lambda q: (q.left, q.top, q.right, q.bottom)
            out.append({"all": box(i.all), "work": box(i.work), "scale": dx.value / 96})
        return 1
    u.EnumDisplayMonitors(None, None, proto(each), 0)
    return out


def listing(path):
    """What a folder shows: [(shown name, path, is a folder, logo key)], folders first; hidden things left out."""
    out = []
    with os.scandir(path) as it:
        for e in it:
            try:
                a = e.stat(follow_symlinks=False).st_file_attributes
            except OSError:
                continue
            if a & 6:  # hidden or system
                continue
            isdir = e.is_dir()
            stem, ext = os.path.splitext(e.name)
            ext = "" if isdir else ext.lower()
            own = ext in (".exe", ".lnk", ".url", ".ico") and not a & CLOUD and not any(r in e.name.lower() for r in RIOT)
            out.append((stem if ext in (".lnk", ".url") else e.name, e.path, isdir, e.path if own else "/" if isdir else ext or "."))
            if len(out) >= 5000:
                break
    return sorted(out, key=lambda i: (not i[2], i[0].lower()))


def logo(key):
    """The PNG for a logo key: a file's own logo, or the one Windows shows for its type (no file is opened for that)."""
    import base64, lanes
    if len(key) < 3 or key[1] != ":" and not key.startswith("\\\\"):
        url = lanes._icon_png("x" if key in "/." else "x" + key, 0x10 if key == "/" else 0x80)
    else:
        if key.lower().endswith((".lnk", ".url")):
            with open(key, "rb") as f:
                raw = f.read(65536).replace(b"\0", b"").lower()
            if b"riot" in raw or b"valorant" in raw:  # Riot's files are never read, not even for a logo
                return logo(os.path.splitext(key)[1].lower())
        url = lanes._icon_png(key)
    return base64.b64decode(url.split(",", 1)[1]) if url else b""


def clock():
    k, a, b = ctypes.windll.kernel32, ctypes.create_unicode_buffer(80), ctypes.create_unicode_buffer(120)
    k.GetTimeFormatEx(None, 2, None, None, a, 80)  # the user's own format, no seconds
    k.GetDateFormatEx(None, 2, None, None, b, 120, None)
    return a.value, b.value


def _restore_focus(u, front):
    # If the user switched to another app during Tk startup, leave it alone.
    current = u.GetForegroundWindow()
    if not front or not current or current == front:
        return
    pid = w.DWORD()
    if (u.GetWindowThreadProcessId(ctypes.c_void_p(current), ctypes.byref(pid))
            and pid.value == os.getpid() and u.GetForegroundWindow() == current):
        u.SetForegroundWindow(ctypes.c_void_p(front))


def hidden_root(tk):
    """Tk's own main window, unseen. Tk always activates its first window, so the user's app gets the keyboard straight back."""
    u = ctypes.windll.user32
    u.GetForegroundWindow.restype = ctypes.c_void_p
    front = u.GetForegroundWindow()
    root = tk.Tk()
    root.overrideredirect(True)
    root.attributes("-toolwindow", True, "-alpha", 0)
    root.geometry("1x1+0+0")
    root.update()
    _restore_focus(u, front)
    return root


_HELPER = [False]  # True in the process that draws; tests run the boxes in their own


def worker_main():
    _HELPER[0] = True
    for s in (sys.stdin, sys.stdout):
        s.reconfigure(encoding="utf-8")
    first = json.loads(sys.stdin.readline())
    inbox, started = queue.Queue(), [None]

    def hear():
        try:
            for line in sys.stdin:
                try:
                    inbox.put(("lanes", json.loads(line)))
                except ValueError:
                    pass
        finally:
            inbox.put(("lanes", {"quit": True}))  # Lanes ended
            if started[0] is None:
                os._exit(0)  # still starting: leave at once
    threading.Thread(target=hear, daemon=True).start()
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        pass
    import tkinter as tk
    root = hidden_root(tk)
    if first.get("trial"):
        tk.PhotoImage(data=logo("/"))  # a real folder logo: the picture code works too
        print(json.dumps({"ready": True}), flush=True)
        root.destroy()
        return
    desk = Desk(root, tk)
    started[0] = desk
    desk.run(first, inbox)


class Desk:
    def __init__(self, root, tk):
        self.root, self.tk, self.boxes, self.inbox, self.pics = root, tk, {}, queue.Queue(), {}
        self.colors, self.mons, self.key, self.shown, self.n = LIGHT if light() else DARK, screens(), "", None, 0
        self.key, self.fonts = layout_key(self.mons), fonts(root)
        self.probe = root  # never seen: tells whether "Show desktop" has put the desktop over everything
        root.report_callback_exception = lambda *a: None  # one bad click never closes the boxes

    def run(self, first, inbox=None):
        if inbox is not None:
            self.inbox = inbox
        else:
            def hear():
                for line in sys.stdin:
                    try:
                        self.inbox.put(("lanes", json.loads(line)))
                    except ValueError:
                        pass
                self.inbox.put(("lanes", {"quit": True}))  # Lanes ended
            threading.Thread(target=hear, daemon=True).start()
        self.sync(first["boxes"])
        self.root.after(100, self.tick)
        self.root.after_idle(lambda: self.say(ready=True))
        self.root.mainloop()

    def say(self, **m):
        try:
            print(json.dumps(m), flush=True)
        except (OSError, ValueError):
            pass

    def sync(self, wanted):
        ids = [b["id"] for b in wanted]
        for i in [i for i in self.boxes if i not in ids]:
            self.boxes.pop(i).close()
        for n, b in enumerate(wanted):
            have = self.boxes.get(b["id"])
            if have:
                have.retitle(b["title"])
            else:
                self.boxes[b["id"]] = Box(self, b, n)
        self.level(force=True)

    def level(self, force=False):
        """Boxes sit under every window. Only when Show desktop lifts the desktop over all windows do they come along."""
        u = ctypes.windll.user32
        u.GetWindow.restype = u.GetAncestor.restype = u.GetForegroundWindow.restype = ctypes.c_void_p
        u.GetWindow.argtypes, u.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint], [ctypes.c_void_p, ctypes.c_uint]
        u.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
        probe, name, over = u.GetAncestor(self.probe.winfo_id(), 2), ctypes.create_unicode_buffer(64), False
        h = u.GetWindow(probe, 3)  # the window above
        while h:
            u.GetClassNameW(ctypes.c_void_p(h), name, 64)
            if name.value in ("Progman", "WorkerW") and u.IsWindowVisible(ctypes.c_void_p(h)) and u.FindWindowExW(ctypes.c_void_p(h), None, "SHELLDLL_DefView", None):
                over = True
                break
            h = u.GetWindow(h, 3)
        mine = [u.GetAncestor(b.win.winfo_id(), 2) for b in self.boxes.values()]
        if over != self.shown or force or not over and u.GetForegroundWindow() not in mine:
            for m in mine:
                if over:
                    u.SetWindowPos(m, -1, 0, 0, 0, 0, 0x13)  # topmost; not moved, sized or activated
                else:
                    if self.shown:
                        u.SetWindowPos(m, -2, 0, 0, 0, 0, 0x13)
                    u.SetWindowPos(m, 1, 0, 0, 0, 0, 0x13)
            if not over:
                u.SetWindowPos(probe, 1, 0, 0, 0, 0, 0x13)
            self.shown = over

    def tick(self):
        try:
            while True:
                kind, m = self.inbox.get_nowait()
                if kind == "lanes":
                    if m.get("quit"):
                        for b in self.boxes.values():
                            b.flush()
                        if _HELPER[0]:  # the notes are handed over, and closing tkinter can hang
                            try:
                                sys.stdout.flush()
                            except (OSError, ValueError):
                                pass
                            os._exit(0)
                        self.root.destroy()
                        return
                    self.sync(m.get("boxes") or [])
                elif m[0] in self.boxes:
                    self.boxes[m[0]].arrived(kind, *m[1:])
        except queue.Empty:
            pass
        self.n += 1
        self.level()
        if self.n % 5 == 0:
            mons, colors = screens(), LIGHT if light() else DARK
            if mons and (layout_key(mons) != self.key or colors is not self.colors or mons != self.mons):
                self.mons, self.key, self.colors = mons, layout_key(mons), colors
                for b in self.boxes.values():
                    b.build()
                self.level(force=True)
            for b in self.boxes.values():
                b.tock()
        self.root.after(400, self.tick)

    def mark(self, kind, size):
        key = f"mark:{kind}:{size}:{self.colors['bg']}"
        return self.pics.get(key) or self.pic(key, mark(kind, size, self.colors))

    def pic(self, key, data=None):
        if data is not None:
            try:
                self.pics[key] = self.tk.PhotoImage(data=data) if data else None
            except self.tk.TclError:
                self.pics[key] = None
        return self.pics.get(key)


class Box:
    def __init__(self, desk, b, n):
        self.desk, self.b, self.n, self.win, self.items, self.state, self.later = desk, b, n, None, [], "Looking…", None
        self.pos = dict(b.get("pos") or {})
        self.alive = True
        if b["kind"] == "folder":
            self.wake = threading.Event()
            threading.Thread(target=self.watch, daemon=True).start()
        self.build()

    # ---- drawing
    def build(self):
        self.flush()
        tk, c, d = self.desk.tk, self.desk.colors, self.desk
        if self.win:
            self.win.destroy()
        x, y, wd, ht = place(self.pos, d.key, d.mons, self.b["kind"], self.n)
        at = next((m for m in d.mons if m["all"][0] <= x + wd // 2 < m["all"][2] and m["all"][1] <= y < m["all"][3]), d.mons[0])
        s = self.s = at["scale"]
        px = self.px = lambda v: max(1, int(v * s))
        self.font = lambda size, *st, kind=0: (d.fonts[kind], -px(size), *st)
        self.win = tk.Toplevel(d.root, bg=c["line"])
        self.win.overrideredirect(True)
        self.win.attributes("-toolwindow", True, "-alpha", 0)  # unseen until drawn; hiding and showing it would take the keyboard
        self.win.title("Lanes box")
        self.win.geometry(f"{wd}x{ht}+{x}+{y}")
        inner = tk.Frame(self.win, bg=c["bg"])
        inner.pack(fill="both", expand=True, padx=1, pady=1)
        head = tk.Frame(inner, bg=c["bg"], cursor="fleur")
        head.pack(fill="x")
        self.title = tk.Label(head, text=self.b["title"], bg=c["bg"], fg=c["mut"] if self.b["kind"] == "clock" else c["ink"], font=self.font(15, kind=1), anchor="w")
        self.title.pack(side="left", fill="x", expand=True, padx=px(16), pady=(px(12), px(6)))
        for part in (head, self.title):
            part.bind("<Button-1>", self.grab)
            part.bind("<B1-Motion>", self.drag)
            part.bind("<ButtonRelease-1>", self.drop)
        if self.b["kind"] == "folder":
            link = tk.Label(head, text="Open", bg=c["bg"], fg=c["accent"], font=self.font(12), cursor="hand2")
            link.pack(side="right", padx=px(16), pady=(px(6), 0))
            link.bind("<Button-1>", lambda e: self.open(self.b["path"]))
        grip = tk.Label(inner, image=d.mark("grip", px(14)), bg=c["bg"], bd=0, cursor="size_nw_se")
        self.body = tk.Frame(inner, bg=c["bg"])
        self.body.pack(fill="both", expand=True, padx=px(16), pady=(0, px(16)))
        getattr(self, "draw_" + self.b["kind"])()
        grip.place(relx=1, rely=1, x=-px(3), y=-px(3), anchor="se")
        grip.lift()
        grip.bind("<Button-1>", self.grab)
        grip.bind("<B1-Motion>", self.size)
        grip.bind("<ButtonRelease-1>", self.drop)
        self.win.update_idletasks()
        u = ctypes.windll.user32
        h = ctypes.windll.user32.GetAncestor(ctypes.c_void_p(self.win.winfo_id()), 2)
        try:  # Windows 11's round corners; older Windows says no
            ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(h), 33, ctypes.byref(ctypes.c_int(2)), 4)
        except (AttributeError, OSError):
            pass
        u.SetWindowLongW(ctypes.c_void_p(h), -20, u.GetWindowLongW(ctypes.c_void_p(h), -20) | 0x08000000)  # never takes the keyboard by itself
        self.win.attributes("-alpha", 1)

    def draw_clock(self):
        tk, c = self.desk.tk, self.desk.colors
        self.time = tk.Label(self.body, bg=c["bg"], fg=c["ink"], font=self.font(38, kind=2), anchor="w", pady=0, bd=0)
        self.date = tk.Label(self.body, bg=c["bg"], fg=c["mut"], font=self.font(14), anchor="w")
        self.time.pack(fill="x")
        self.date.pack(fill="x")
        self.tock()

    def draw_note(self):
        c = self.desk.colors
        t = self.text = self.desk.tk.Text(self.body, bg=c["bg"], fg=c["ink"], insertbackground=c["accent"], font=self.font(14), wrap="word", spacing2=self.px(3), spacing3=self.px(3), bd=0,
                                          highlightthickness=0, undo=True, width=1, height=1, selectbackground=c["fill"], selectforeground="#ffffff")
        t.insert("1.0", self.b.get("text", ""))
        t.edit_reset()
        t.edit_modified(False)
        t.pack(fill="both", expand=True)
        t.bind("<Button-1>", lambda e: t.focus_force())
        t.bind("<<Modified>>", self.typed)

    def draw_todo(self):
        tk, c, px = self.desk.tk, self.desk.colors, self.px
        well = tk.Frame(self.body, bg=c["hover"])
        well.pack(side="bottom", fill="x", padx=(0, px(8)))
        new = tk.Entry(well, bg=c["hover"], fg=c["mut"], insertbackground=c["accent"], font=self.font(14), bd=0, highlightthickness=0)
        new.pack(fill="x", padx=px(10), pady=px(7))
        hint = "Add a to-do, then Enter"
        new.insert(0, hint)

        def inn(_e):
            if new.get() == hint:
                new.delete(0, "end")
            new.config(fg=c["ink"])

        def out(_e):
            if not new.get():
                new.config(fg=c["mut"])
                new.insert(0, hint)

        def done(_e):
            t = new.get().strip()[:200]
            if t and len(self.b.setdefault("items", [])) < 100:
                self.b["items"].append({"t": t, "done": False})
                new.delete(0, "end")
                self.rows()
                self.desk.say(id=self.b["id"], items=self.b["items"])
        new.bind("<FocusIn>", inn)
        new.bind("<FocusOut>", out)
        new.bind("<Return>", done)
        new.bind("<Button-1>", lambda e: new.focus_force())
        self.canvas = tk.Canvas(self.body, bg=c["bg"], bd=0, highlightthickness=0, width=1, height=1)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda e: self.rows())
        self.canvas.bind("<MouseWheel>", self.wheel)

    def rows(self):
        cv, c, px, y = self.canvas, self.desk.colors, self.px, 0
        cv.delete("all")
        wide = max(40, cv.winfo_width())
        if not self.b.get("items"):
            cv.create_text(0, px(4), text="Nothing to do.", anchor="nw", fill=c["mut"], font=self.font(14))
        for n, it in enumerate(self.b.get("items") or []):
            tag = f"r{n}"
            t = cv.create_text(px(28), y + px(4), text=it["t"], anchor="nw", width=wide - px(56), tags=tag,
                               fill=c["mut"] if it["done"] else c["ink"], font=self.font(14))
            low = max(cv.bbox(t)[3] + px(6), y + px(30))
            cv.create_image(0, y + px(5), image=self.desk.mark("on" if it["done"] else "off", px(18)), anchor="nw", tags=tag)
            cv.create_image(wide, y + px(5), image=self.desk.mark("x", px(18)), anchor="ne", tags="x" + tag)
            cv.tag_bind(tag, "<Button-1>", lambda e, n=n: self.mark(n))
            cv.tag_bind("x" + tag, "<Button-1>", lambda e, n=n: self.mark(n, True))
            y = low
        cv.config(scrollregion=(0, 0, wide, y))

    def mark(self, n, gone=False):
        if gone:
            self.b["items"].pop(n)
        else:
            self.b["items"][n]["done"] = not self.b["items"][n]["done"]
        self.rows()
        self.desk.say(id=self.b["id"], items=self.b["items"])

    def draw_folder(self):
        cv = self.canvas = self.desk.tk.Canvas(self.body, bg=self.desk.colors["bg"], bd=0, highlightthickness=0, width=1, height=1)
        cv.pack(fill="both", expand=True)
        cv.bind("<Configure>", lambda e: self.grid())
        cv.bind("<MouseWheel>", self.wheel)

    def grid(self):
        cv, c, px = self.canvas, self.desk.colors, self.px
        cv.delete("all")
        wide = max(40, cv.winfo_width())
        if self.state or not self.items:
            cv.create_text(0, px(4), text=self.state or "This folder is empty.", anchor="nw", width=wide, fill=c["mut"], font=self.font(14))
            return cv.config(scrollregion=(0, 0, wide, 1))
        cols = max(1, wide // px(88))
        cw, ch = wide / cols, px(88)
        for n, (name, path, _d, key) in enumerate(self.items[:SHOWN]):
            x, y, tag = (n % cols) * cw, (n // cols) * ch, f"i{n}"
            back = cv.create_rectangle(x + 2, y, x + cw - 2, y + ch - 4, fill=c["bg"], outline="", tags=tag)
            pic = self.desk.pic(key)
            if pic:
                cv.create_image(x + cw / 2, y + px(26), image=pic, tags=tag)
            t = cv.create_text(x + cw / 2, y + px(48), text=name, anchor="n", width=cw - px(8), justify="center", tags=tag, fill=c["ink"], font=self.font(12))
            cut = name
            while len(cut) > 4 and cv.bbox(t)[3] - cv.bbox(t)[1] > px(36):  # two lines at most
                cut = cut[:-2]
                cv.itemconfig(t, text=cut + "…")
            cv.tag_bind(tag, "<Enter>", lambda e, b=back: cv.itemconfig(b, fill=c["hover"]))
            cv.tag_bind(tag, "<Leave>", lambda e, b=back: cv.itemconfig(b, fill=c["bg"]))
            cv.tag_bind(tag, "<Double-Button-1>", lambda e, p=path: self.open(p))
            cv.tag_bind(tag, "<Button-3>", lambda e, p=path: self.menu(e, p))
        end = -(-min(len(self.items), SHOWN) // cols) * ch
        if len(self.items) > SHOWN:
            cv.create_text(0, end + px(4), text=f"Only the first {SHOWN} are shown. Open the folder for the rest.", anchor="nw", width=wide, fill=c["mut"], font=self.font(12))
            end += px(40)
        cv.config(scrollregion=(0, 0, wide, end))

    def wheel(self, e):
        a, b = self.canvas.yview()
        if b - a < 1:
            self.canvas.yview_scroll(int(-e.delta / 120), "units")

    def menu(self, e, path):
        m = self.desk.tk.Menu(self.win, tearoff=0)
        m.add_command(label="Open", command=lambda: self.open(path))
        m.add_command(label="Show in folder", command=lambda: subprocess.Popen(f'explorer.exe /select,"{path}"'))
        m.tk_popup(e.x_root, e.y_root)

    def open(self, path):
        def go():
            try:
                os.startfile(path)  # just like a double-click in File Explorer, with Windows' own checks
            except OSError:
                self.desk.inbox.put(("state", (self.b["id"], "Windows couldn't open that.")))
        threading.Thread(target=go, daemon=True).start()

    # ---- moving
    def grab(self, e):
        self.start = (e.x_root, e.y_root, self.win.winfo_x(), self.win.winfo_y(), self.win.winfo_width(), self.win.winfo_height())
        self.moved = False

    def drag(self, e):
        a, b, x, y, *_ = self.start
        g = self.px(8)
        self.moved = True
        self.win.geometry(f"+{(x + e.x_root - a) // g * g}+{(y + e.y_root - b) // g * g}")

    def size(self, e):
        a, b, _x, _y, wd, ht = self.start
        g = self.px(8)
        self.moved = True
        self.win.geometry(f"{max(self.px(160), (wd + e.x_root - a) // g * g)}x{max(self.px(100), (ht + e.y_root - b) // g * g)}")

    def drop(self, _e):
        if not getattr(self, "moved", False):
            return
        self.win.update_idletasks()
        self.pos[self.desk.key] = [self.win.winfo_x(), self.win.winfo_y(), self.win.winfo_width(), self.win.winfo_height()]
        at = place(self.pos, self.desk.key, self.desk.mons, self.b["kind"], self.n)  # never left where it can't be reached
        self.pos[self.desk.key] = at
        self.desk.say(id=self.b["id"], pos={self.desk.key: at})
        middle = at[0] + at[2] // 2
        if any(m["scale"] != self.s for m in self.desk.mons if m["all"][0] <= middle < m["all"][2] and m["all"][1] <= at[1] < m["all"][3]):
            self.build()  # a screen with another text size
        else:
            self.win.geometry(f"{at[2]}x{at[3]}+{at[0]}+{at[1]}")

    # ---- keeping up
    def typed(self, _e=None):
        if self.text.edit_modified():
            self.text.edit_modified(False)
            if self.later:
                self.win.after_cancel(self.later)
            self.later = self.win.after(600, self.flush)

    def flush(self):
        if self.win and self.later:
            self.win.after_cancel(self.later)
            self.later = None
            self.b["text"] = self.text.get("1.0", "end-1c")[:TEXT]
            self.desk.say(id=self.b["id"], text=self.b["text"])

    def tock(self):
        if self.b["kind"] == "clock":
            a, b = clock()
            if self.time["text"] != a or self.date["text"] != b:
                self.time.config(text=a)
                self.date.config(text=b)

    def retitle(self, title):
        self.b["title"] = title
        self.title.config(text=title)

    def close(self):
        self.alive = False
        if self.b["kind"] == "folder":
            self.wake.set()
        self.win.destroy()

    def watch(self):
        """A folder's own thread, so a slow or missing drive never freezes the boxes."""
        ctypes.windll.ole32.CoInitialize(None)
        put, path, last, seen, full = lambda k, *a: self.desk.inbox.put((k, (self.b["id"], *a))), self.b["path"], None, None, 0
        while self.alive:
            try:
                now = os.stat(path).st_mtime_ns
                if now != seen or time.monotonic() - full > 30:  # some drives don't note changes on the folder
                    new, seen, full = listing(path), now, time.monotonic()
                    if new != last:
                        last = new
                        put("list", new)
                        for key in dict.fromkeys(i[3] for i in new[:SHOWN]):
                            if not self.alive:
                                return
                            if key not in self.desk.pics:
                                try:
                                    data = logo(key)
                                except (OSError, ValueError):
                                    data = b""
                                put("logo", key, data)
                        put("drawn")
            except OSError:
                last = seen = None
                put("state", "This folder isn't here right now.")
            self.wake.wait(3)

    def arrived(self, kind, *a):
        if kind == "list":
            self.items, self.state = a[0], ""
        elif kind == "logo":
            self.desk.pic(*a)
            return
        elif kind == "state":
            if self.state == a[0]:
                return
            self.state = a[0]
            if "open" in a[0]:  # a message, not the folder's state
                self.win.after(4000, lambda: (setattr(self, "state", ""), self.grid()))
        self.grid()


if __name__ == "__main__" and sys.argv[1:2] == ["--boxes"]:
    worker_main()
