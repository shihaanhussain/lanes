"""Screenshots: an area, a window, the whole screen or a long page, then marked up, copied, pinned or read as text.

A small process of its own (`shots.py --shots`, tkinter) takes a picture of the screen the moment it starts, shows that still
picture and lets the user pick from it, so what you pick is what you get. It answers with one JSON line and ends.
Everything stays on this PC. Lanes doesn't start any of this while a game's mode is on, and nothing is ever put over a game.
"""
import worker
import base64, ctypes, io, json, os, re, subprocess, sys, threading, time
from ctypes import wintypes as w
from pathlib import Path

NOWIN = 0x08000000
MODES = ("area", "screen", "long", "color", "ruler", "record", "words")
KEPT = 60  # captures listed in Lanes
KINDS = (".png", ".mp4", ".gif")
NAME = re.compile(r"^(Screenshot|Recording|Still) [\w .,()'-]{1,120}\.(png|mp4|gif)$")
busy = [lambda: False]  # a game's mode is on
_CHILDREN, _generation = threading.Lock(), 0
_LOCK, _PICKING, _PINS, _THUMBS = threading.Lock(), [None], [], {}


# ---------- Lanes' side ----------
def folder():
    import finder
    return Path(finder._known("3081e2331e4e7646835a98395c3bc3bb", "Pictures")) / "Lanes"


def options():
    import store
    o = store.get("shots")
    o = o if isinstance(o, dict) else {}
    return {"copy": o.get("copy", True) is True, "open": o.get("open", False) is True}


def set_option(name, on):
    import store
    if name not in ("copy", "open"):
        return "That isn't a setting Lanes knows."
    store.put("shots", {**options(), name: bool(on)})
    return ""


def fresh(kind, ext):
    """A new file's path in the captures folder; two in one second don't overwrite each other."""
    d = folder()
    d.mkdir(parents=True, exist_ok=True)
    base = f"{kind} {time.strftime('%Y-%m-%d %H.%M.%S')}"
    return next(p for n in range(1, 1000) for p in [d / f"{base}{f' ({n})' if n > 1 else ''}{ext}"] if not os.path.lexists(p))


def save_png(path, image, kind="Screenshot"):
    while True:
        try:
            f = open(path, "xb")
            break
        except FileExistsError:
            path = fresh(kind, ".png")
    try:
        with f:
            if isinstance(image, bytes):
                f.write(image)
            else:
                image.save(f, "PNG", compress_level=3)
    except Exception:
        Path(path).unlink(missing_ok=True)
        raise
    return str(path)


def path_of(name):
    """A capture's own file, or None: a plain name of Lanes' own kind, inside the captures folder."""
    name = str(name)
    p = folder() / name
    return p if NAME.match(name) and p.is_file() and not p.is_symlink() else None


def recent():
    out = []
    try:
        for e in os.scandir(folder()):
            if NAME.match(e.name) and e.is_file(follow_symlinks=False):
                s = e.stat()
                out.append({"name": e.name, "kind": "picture" if e.name.lower().endswith(".png") else "video", "size": s.st_size, "t": s.st_mtime})
    except OSError:
        pass
    return sorted(out, key=lambda x: -x["t"])[:KEPT]


def picture(name):
    """The whole picture, to mark up."""
    p = path_of(name)
    if not p or p.suffix != ".png":
        return ""
    return "data:image/png;base64," + base64.b64encode(p.read_bytes()).decode()


def thumb(name):
    """A small copy for the list. A video's comes from ffmpeg, when it is here."""
    p = path_of(name)
    if not p:
        return ""
    key = (name, p.stat().st_mtime)
    if key not in _THUMBS:
        from PIL import Image
        try:
            if p.suffix == ".mp4":
                import recorder
                data = recorder.still_jpeg(str(p), 0, 420)
            else:
                with Image.open(p) as im:
                    im = im.convert("RGB")
                    im.thumbnail((420, 420))
                    out = io.BytesIO()
                    im.save(out, "JPEG", quality=84)
                    data = out.getvalue()
        except (OSError, ValueError):
            data = b""
        if len(_THUMBS) > 200:
            _THUMBS.clear()
        _THUMBS[key] = "data:image/jpeg;base64," + base64.b64encode(data).decode() if data else ""
    return _THUMBS[key]


def _marked(data):
    """The PNG inside what the window sent; ValueError when it isn't one."""
    from PIL import Image
    head, data = "data:image/png;base64,", str(data)
    if not data.startswith(head) or len(data) > 200_000_000:
        raise ValueError("Lanes couldn't read the picture.")
    raw = base64.b64decode(data[len(head):], validate=True)
    with Image.open(io.BytesIO(raw), formats=["PNG"]) as im:
        im.verify()
    return raw


def copy_marked(data):
    try:
        return copy(io.BytesIO(_marked(data)))
    except (OSError, ValueError, SyntaxError) as e:
        return f"The picture wasn't copied: {e}"


def save_marked(name, data):
    """The marked-up picture as a new file beside the first one. (new name, why not)"""
    try:
        raw = _marked(data)
        p = fresh("Screenshot", ".png")
        return Path(save_png(p, raw)).name, ""
    except (OSError, ValueError, SyntaxError) as e:
        return "", f"The picture wasn't saved: {e}"


def remove(name):
    """To the Recycle Bin."""
    import tobin
    p = path_of(name)
    if not p:
        return "That file is gone already."
    return tobin.move(str(p))


def copy(path):
    """Put a picture on the clipboard, as PNG and as a plain bitmap for older apps. "" or why not."""
    from PIL import Image
    with Image.open(path) as im:
        im = im.convert("RGB")
        bmp, png = io.BytesIO(), io.BytesIO()
        im.save(bmp, "BMP")
        im.save(png, "PNG", compress_level=1)
    u, k = ctypes.windll.user32, ctypes.windll.kernel32
    k.GlobalAlloc.restype = k.GlobalLock.restype = ctypes.c_void_p
    k.GlobalAlloc.argtypes = [w.UINT, ctypes.c_size_t]
    k.GlobalLock.argtypes = k.GlobalUnlock.argtypes = k.GlobalFree.argtypes = [ctypes.c_void_p]
    u.SetClipboardData.argtypes = [w.UINT, ctypes.c_void_p]
    u.SetClipboardData.restype = ctypes.c_void_p
    for _ in range(20):
        if u.OpenClipboard(None):
            break
        time.sleep(.05)
    else:
        return "Another app is using the clipboard. Try again."
    try:
        u.EmptyClipboard()
        for kind, data in ((u.RegisterClipboardFormatW("PNG"), png.getvalue()), (8, bmp.getvalue()[14:])):
            h = k.GlobalAlloc(2, len(data))
            p = k.GlobalLock(h) if h else None
            if not p:
                return "There wasn't enough memory to copy the picture."
            ctypes.memmove(p, data, len(data))
            k.GlobalUnlock(h)
            if not u.SetClipboardData(kind, h):
                k.GlobalFree(h)
                return "Windows wouldn't copy the picture."
    finally:
        u.CloseClipboard()
    return ""


def copy_text(text):
    """Plain text on the clipboard."""
    subprocess.run([os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "clip.exe")], input=str(text).encode("utf-16"), creationflags=NOWIN, timeout=10)


def read_text(path):
    """The words in a picture, read by Windows on this PC. (text, why not)"""
    import finder
    o = finder.Ocr()
    try:
        text = o.read(str(path)).strip()
        return (text, "") if text else ("", "Windows can't read text from pictures on this PC. Add a language with text recognition in Windows' settings." if o.off else "Lanes found no text in that picture.")
    finally:
        o.close()


def screen_words(image):
    """Send a selected rectangle through a private pipe to Windows OCR. No temp file."""
    import finder
    import system_tools
    image.thumbnail((3900, 3900))
    encoded = io.BytesIO()
    image.save(encoded, format="PNG", compress_level=1)
    script = finder.OCR_INIT + r"""
$bytes=[Convert]::FromBase64String([Console]::In.ReadLine())
$s=[Windows.Storage.Streams.InMemoryRandomAccessStream]::new()
try {
    $stream=[System.IO.WindowsRuntimeStreamExtensions]::AsStreamForWrite($s)
    $stream.Write($bytes,0,$bytes.Length)
    $stream.Flush()
    $s.Seek(0)
    $d=Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($s)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $b=Await ($d.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $r=Await ($e.RecognizeAsync($b)) ([Windows.Media.Ocr.OcrResult])
    ConvertTo-Json -Compress ([string](($r.Lines | ForEach-Object {$_.Text}) -join "`n"))
} finally { $s.Dispose() }
"""
    ps = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    try:
        result = subprocess.run([str(ps), "-NoProfile", "-NonInteractive", "-Command", script],
                                input=base64.b64encode(encoded.getvalue()) + b"\n", stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, timeout=25, check=True, env=system_tools.ps_env(),
                                creationflags=NOWIN)
        data = result.stdout.decode("utf-8-sig").strip()
        if data == "none":
            return {"error": "Windows needs a language with text recognition installed."}
        text = json.loads(data)
        if isinstance(text, str) and text.strip():
            return {"words": text.strip()}
        return {"error": "No words found. Try selecting a larger area."}
    except (OSError, ValueError, subprocess.SubprocessError):
        return {"error": "Windows could not read this selection. Check the installed OCR language."}


def _spawn(first):
    cmd = [sys.executable, "--shots"] if getattr(sys, "frozen", False) else [sys.executable, "-B", os.path.abspath(__file__), "--shots"]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8", creationflags=NOWIN)
    ctypes.windll.user32.AllowSetForegroundWindow(p.pid)
    return worker.send_first(p, first)


def pick(mode):
    """Let the user pick something on the screen. The answer, {} when they pressed Esc, or {"error"}."""
    generation = _generation
    if mode not in MODES:
        return {"error": "That isn't something Lanes can capture."}
    if busy[0]():
        return {"error": "Screenshots are off while a game's mode is on."}
    if not _LOCK.acquire(blocking=False):
        return {}
    p = None
    try:
        out = str(fresh("Screenshot", ".png")) if mode in ("area", "screen", "long") else ""
        p = _spawn({"do": mode, "out": out})
        with _CHILDREN:
            if generation == _generation:
                _PICKING[0] = p
        if _PICKING[0] is not p:
            worker.end(p)
            return {}
        line = p.stdout.readline()
        p.stdin.close()
        p.wait(20)
        got = json.loads(line) if line.strip() else {}
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        if p and p.poll() is None:
            try:
                worker.end(p)
            except OSError:
                pass
        return {"error": f"The screenshot didn't work: {e}"}
    finally:
        _PICKING[0] = None
        _LOCK.release()


def pin(name):
    """Keep a picture on top of everything until it's closed."""
    generation = _generation
    p = path_of(name)
    if not p or p.suffix != ".png":
        return "That picture is gone."
    if busy[0]():
        return "Pinned pictures wait while a game's mode is on."
    with _CHILDREN:
        _PINS[:] = [x for x in _PINS if x.poll() is None]
        if len(_PINS) >= 12:
            return "Twelve pictures are pinned already. Close one first."
    child = _spawn({"do": "pin", "path": str(p)})
    with _CHILDREN:
        if generation == _generation and len(_PINS) < 12:
            _PINS.append(child)
            return ""
    worker.end(child)
    return "The picture couldn't be pinned."


def stop():
    """Close the picker and every pinned picture: a game starts, or Lanes ends."""
    global _generation
    with _CHILDREN:
        _generation += 1
        children = [_PICKING[0], *_PINS]
        _PINS.clear()
    for p in children:
        if p:
            try:
                worker.end(p)
            except (OSError, subprocess.TimeoutExpired):
                pass


# ---------- the picker's own process ----------
class RECT(ctypes.Structure):
    _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long), ("r", ctypes.c_long), ("b", ctypes.c_long)]


def windows():
    """[(left, top, right, bottom, handle)] of the windows you can see, the front one first."""
    u, dwm, out = ctypes.windll.user32, ctypes.windll.dwmapi, []

    @ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)
    def each(h, _):
        h = ctypes.c_void_p(h)
        cls, hid, r = ctypes.create_unicode_buffer(64), ctypes.c_int(), RECT()
        u.GetClassNameW(h, cls, 64)
        dwm.DwmGetWindowAttribute(h, 14, ctypes.byref(hid), 4)
        if u.IsWindowVisible(h) and not u.IsIconic(h) and not hid.value and cls.value not in ("Progman", "WorkerW"):
            if dwm.DwmGetWindowAttribute(h, 9, ctypes.byref(r), ctypes.sizeof(r)):
                u.GetWindowRect(h, ctypes.byref(r))
            if r.r - r.l > 40 and r.b - r.t > 20 and not u.GetWindowLongW(h, -20) & 0x20:  # not one that clicks pass through
                out.append((r.l, r.t, r.r, r.b, h.value))
        return 1
    u.EnumWindows(each, None)
    return out


def monitor(x, y):
    """The screen a point is on: (left, top, right, bottom, handle)."""
    u = ctypes.windll.user32
    u.MonitorFromPoint.restype = ctypes.c_void_p

    class INFO(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("all", RECT), ("work", RECT), ("flags", w.DWORD)]
    h, i = u.MonitorFromPoint(w.POINT(x, y), 2), INFO()
    i.size = ctypes.sizeof(i)
    u.GetMonitorInfoW(ctypes.c_void_p(h), ctypes.byref(i))
    return i.all.l, i.all.t, i.all.r, i.all.b, h


def pointer():
    p = w.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def grab(box=None):
    """The screen now, as a picture. box: (left, top, right, bottom) in real pixels."""
    from PIL import ImageGrab
    return ImageGrab.grab(box, all_screens=True)


def shift(old, new, most=.9):
    """How many rows a page moved between two views of it, and how many rows at the top never moved: (rows, still).
    Both views are one narrow grey strip each: (bytes, columns, rows). (0, 0) when nothing moved, None when they don't line up."""
    (a, wide, high), (b, _, _) = old, new
    rows = lambda s: [s[i * wide:(i + 1) * wide] for i in range(high)]
    A, B = rows(a), rows(b)
    if A == B:
        return 0, 0
    head = next((i for i in range(high) if A[i] != B[i]), high)  # a header or footer that stays put doesn't count
    foot = next((i for i in range(high) if A[-1 - i] != B[-1 - i]), high)
    n = high - head - foot
    if n < 24:
        return None
    A, B = A[head:high - foot], B[head:high - foot]
    lively = next((i for i in range(n) if len(set(B[i])) > 4), None)  # the first row with something in it
    if lively is None:
        return None
    for at in (i for i in range(lively + 1, n) if A[i] == B[lively]):
        by = at - lively
        if n - by < max(12, n * (1 - most)):
            break
        if sum(A[by + k] == B[k] for k in range(n - by)) >= (n - by) * .92:
            return by, head
    return None


def long_page(box, hwnd, go=lambda: True, most=40):
    """Scroll the window under the pointer and lay what comes by over what was there, into one tall picture."""
    from PIL import Image
    u = ctypes.windll.user32
    x, y = (box[0] + box[2]) // 2, (box[1] + box[3]) // 2
    u.WindowFromPoint.argtypes, u.WindowFromPoint.restype = [w.POINT], ctypes.c_void_p
    under = u.WindowFromPoint(w.POINT(x, y)) or hwnd
    wide = max(16, min(160, (box[2] - box[0]) // 6))

    def strip(im):  # the left and right edges are left out: a scroll bar moves there
        g = im.convert("L").crop((int(im.width * .04), 0, int(im.width * .93), im.height)).resize((wide, im.height), Image.BOX)
        return bytes(v & 0xF8 for v in g.tobytes()), wide, im.height

    first = grab(box).convert("RGB")
    parts, last, turns, down, views = [(0, first)], strip(first), 3, 0, 1  # parts: (where it starts, picture)
    for n in range(most):
        if not go():
            break
        for _ in range(turns):
            u.PostMessageW(ctypes.c_void_p(under), 0x20A, ctypes.c_size_t((-120 & 0xFFFF) << 16), ctypes.c_ssize_t((y & 0xFFFF) << 16 | x & 0xFFFF))
        im = None
        for _ in range(14):  # wait for a smooth scroll to end
            time.sleep(.09)
            now = grab(box).convert("RGB")
            if im is not None and now.tobytes() == im.tobytes():
                break
            im = now
        s = strip(im)
        at = shift(last, s)
        if at is None or at[0] == 0:  # it can't be followed, or this is the end of the page
            break
        by, head = at
        down += by
        top = down + head
        while parts[-1][0] >= top:
            parts.pop()
        y0, p = parts[-1]
        parts[-1] = y0, p.crop((0, 0, p.width, min(p.height, top - y0)))
        parts.append((top, im.crop((0, head, im.width, im.height))))
        last, views = s, views + 1
        if by > im.height * .6:
            turns = max(1, turns - 1)  # keep plenty of overlap
        if down > 30000:
            break
    out = Image.new("RGB", (first.width, down + first.height))
    for y0, p in parts:
        out.paste(p, (0, y0))
    return out, views


def aware():
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except (OSError, AttributeError):
        pass


def scale_at(x, y):
    dx, dy = w.UINT(96), w.UINT(96)
    try:
        ctypes.windll.shcore.GetDpiForMonitor(ctypes.c_void_p(monitor(x, y)[4]), 0, ctypes.byref(dx), ctypes.byref(dy))
    except (OSError, AttributeError):
        pass
    return dx.value / 96


def front(win):
    """The keyboard goes to the picker, so Esc and Enter work."""
    u = ctypes.windll.user32
    u.GetParent.restype = ctypes.c_void_p
    h = u.GetParent(ctypes.c_void_p(win.winfo_id())) or win.winfo_id()
    u.SetForegroundWindow(ctypes.c_void_p(h))
    win.focus_force()


HINTS = {"words": "Drag over text, or click a window.  Enter: read this monitor  ·  Esc: cancel",
         "area": "Drag an area, or click a window.  Enter: the whole screen  ·  Esc: cancel",
         "record": "Drag an area to record, or click a window.  Enter: the whole screen  ·  Esc: cancel",
         "long": "Click the page to capture from here to its end.  Esc: cancel",
         "color": "Click a colour to copy it.  Esc: close", "ruler": "Drag to measure.  Esc: close"}


class Picker:
    """The still picture of the screen, a dimmed layer above it with a hole where the choice is, and the pointer."""

    def __init__(self, mode, out, screen=None):  # screen: a stand-in (picture, left, top, windows) for the tests
        import tkinter as tk
        from PIL import ImageTk
        import boxes, lanelook
        self.mode, self.out, self.answer = mode, out, {}
        u = ctypes.windll.user32
        self.shot, self.x0, self.y0, self.wins = screen or (grab().convert("RGB"), u.GetSystemMetrics(76), u.GetSystemMetrics(77), windows())
        W, H = self.shot.size
        self.k = scale_at(*pointer())
        self.c = lanelook.DARK
        self.root = root = boxes.hidden_root(tk)
        text = lanelook.fonts(root)[0]
        self.base = base = tk.Toplevel(root, bg="black", cursor="crosshair")
        base.withdraw()
        base.overrideredirect(True)
        base.attributes("-topmost", True)
        base.geometry(f"{W}x{H}+{self.x0}+{self.y0}")
        self.cv = cv = tk.Canvas(base, width=W, height=H, highlightthickness=0, bd=0, cursor="crosshair")
        cv.pack()
        self.pic = ImageTk.PhotoImage(self.shot)
        cv.create_image(0, 0, image=self.pic, anchor="nw")
        self.edge = cv.create_rectangle(-9, -9, -9, -9, outline=self.c["fill2"], width=max(2, round(2 * self.k)))
        self.line = cv.create_line(-9, -9, -9, -9, fill=self.c["fill2"], width=max(2, round(2 * self.k)), arrow="both")
        self.key = "#010203"
        self.dim = None
        if mode in ("area", "record", "long", "words"):
            d = self.dim = tk.Toplevel(root, bg="black", cursor="crosshair")
            d.withdraw()
            d.overrideredirect(True)
            d.attributes("-topmost", True, "-alpha", .42, "-transparentcolor", self.key)
            d.geometry(f"{W}x{H}+{self.x0}+{self.y0}")
            self.hole_cv = tk.Canvas(d, width=W, height=H, highlightthickness=0, bd=0, bg="black", cursor="crosshair")
            self.hole_cv.pack()
            self.hole = self.hole_cv.create_rectangle(-9, -9, -9, -9, fill=self.key, outline=self.key)
        self.tip = tip = tk.Toplevel(root, bg=self.c["bg"])
        tip.withdraw()
        tip.overrideredirect(True)
        tip.attributes("-topmost", True)
        self.swatch = tk.Canvas(tip, width=0, height=0, highlightthickness=0, bg=self.c["bg"])
        self.words = tk.Label(tip, bg=self.c["bg"], fg=self.c["ink"], font=(text, -round(14 * self.k)), padx=round(12 * self.k), pady=round(7 * self.k), text=HINTS[mode])
        if mode == "color":
            self.swatch.config(width=round(110 * self.k), height=round(110 * self.k))
            self.swatch.pack()
        self.words.pack()
        self.from_, self.moved = None, False
        for win in [x for x in (base, self.dim) if x]:
            win.bind("<Motion>", self.move)
            win.bind("<ButtonPress-1>", self.down)
            win.bind("<B1-Motion>", self.move)
            win.bind("<ButtonRelease-1>", self.up)
            win.bind("<ButtonPress-3>", lambda e: self.end({}))
            win.bind("<Escape>", lambda e: self.end({}))
            win.bind("<Return>", lambda e: self.whole())
        for win in [x for x in (base, self.dim, tip) if x]:
            win.deiconify()
            win.lift()
        root.update()
        front(self.dim or base)
        self.move()
        root.after(120, self.watch)

    def watch(self):  # Esc even when another app kept the keyboard
        if ctypes.windll.user32.GetAsyncKeyState(0x1B) & 0x8000:
            return self.end({})
        self.root.after(60, self.watch)

    def at(self, event=None):
        # Tk reports desktop coordinates at input time, including monitors
        # left of the primary one. A later pointer sample may be elsewhere.
        x, y = getattr(event, "x_root", None), getattr(event, "y_root", None)
        if type(x) is not int or type(y) is not int:
            x, y = pointer()
        return min(max(x - self.x0, 0), self.shot.width - 1), min(max(y - self.y0, 0), self.shot.height - 1)

    def box(self, position=None):
        """What would be taken now: (left, top, right, bottom, the window's handle or 0) inside the picture."""
        x, y = position or self.at()
        if self.from_ and self.moved:
            a, b = self.from_
            return min(a, x), min(b, y), max(a, x) + 1, max(b, y) + 1, 0
        for l, t, r, b, h in self.wins:
            l, t, r, b = l - self.x0, t - self.y0, r - self.x0, b - self.y0
            if l <= x < r and t <= y < b:
                return max(l, 0), max(t, 0), min(r, self.shot.width), min(b, self.shot.height), h
        l, t, r, b, _ = monitor(x + self.x0, y + self.y0)
        return l - self.x0, t - self.y0, r - self.x0, b - self.y0, 0

    def down(self, e):
        self.from_, self.moved = self.at(e), False

    def _track_drag(self, x, y):
        if self.from_ and not self.moved and abs(x - self.from_[0]) + abs(y - self.from_[1]) > 4 * self.k:
            self.moved = self.mode != "long"

    def move(self, e=None):
        x, y = self.at(e)
        self._track_drag(x, y)
        if self.mode == "color":
            hexa = "#%02X%02X%02X" % self.shot.getpixel((x, y))
            self.words.config(text=hexa)
            self.zoom(x, y)
        elif self.mode == "ruler":
            if self.from_:
                a, b = self.from_
                self.cv.coords(self.line, a, b, x, y)
                dx, dy = abs(x - a), abs(y - b)
                self.words.config(text=f"{round((dx * dx + dy * dy) ** .5)} px   ·   {dx} across, {dy} down")
        else:
            l, t, r, b, _ = self.box((x, y))
            self.cv.coords(self.edge, l, t, r, b)
            self.hole_cv.coords(self.hole, l, t, r, b)
            if self.moved:
                self.words.config(text=f"{r - l} × {b - t}")
        self.place(x, y)

    def zoom(self, x, y):
        from PIL import Image, ImageTk
        n = round(110 * self.k)
        im = self.shot.crop((x - 5, y - 5, x + 6, y + 6)).resize((n, n), Image.NEAREST)
        self.zoomed = ImageTk.PhotoImage(im)
        self.swatch.delete("all")
        self.swatch.create_image(0, 0, image=self.zoomed, anchor="nw")
        q = n / 11
        self.swatch.create_rectangle(5 * q, 5 * q, 6 * q, 6 * q, outline="#ffffff", width=2)

    def place(self, x, y):
        """The little label follows the pointer and stays on its screen."""
        gap = round(18 * self.k)
        tw, th = self.tip.winfo_reqwidth(), self.tip.winfo_reqheight()
        X, Y = x + self.x0, y + self.y0
        l, t, r, b, _ = monitor(X, Y)
        X = X + gap if X + gap + tw < r else X - gap - tw
        Y = Y + gap if Y + gap + th < b else Y - gap - th
        self.tip.geometry(f"+{max(l, X)}+{max(t, Y)}")

    def up(self, e):
        if not self.from_:
            return
        x, y = self.at(e)
        if self.mode == "color":
            return self.end({"color": "#%02X%02X%02X" % self.shot.getpixel((x, y))})
        if self.mode == "ruler":
            self.from_ = None
            return
        # Windows can coalesce motion between a fast press and release.
        # Never expand a drag into a capture of the entire window.
        self._track_drag(x, y)
        # Sub-threshold movement at a window edge is still a click on the
        # original target. Do not select a different window or the monitor.
        l, t, r, b, h = self.box((x, y) if self.moved else self.from_)
        self.from_ = None
        if r - l < 3 or b - t < 3:
            return
        self.take(l, t, r, b, h)

    def whole(self):
        if self.mode in ("area", "record", "words"):
            x, y = self.at()
            l, t, r, b, _ = monitor(x + self.x0, y + self.y0)
            self.take(l - self.x0, t - self.y0, r - self.x0, b - self.y0, 0)

    def take(self, l, t, r, b, h):
        real = (l + self.x0, t + self.y0, r + self.x0, b + self.y0)
        if self.mode == "words":
            # Finish the overlay before starting recognition. Never save this capture.
            self.words_image = self.shot.crop((l, t, r, b))
            return self.end({})
        if self.mode == "record":
            return self.end({"box": real})
        if self.mode == "long":
            for win in (self.base, self.dim, self.tip):
                win.withdraw()
            self.root.update()
            time.sleep(.25)
            pressed = lambda: not ctypes.windll.user32.GetAsyncKeyState(0x1B) & 0x8000
            im, parts = long_page(real, h, go=pressed)
            self.out = save_png(self.out, im)
            return self.end({"path": self.out, "w": im.width, "h": im.height, "parts": parts})
        self.out = save_png(self.out, self.shot.crop((l, t, r, b)))
        self.end({"path": self.out, "w": r - l, "h": b - t})

    def end(self, answer):
        self.answer = answer
        self.root.destroy()


def pinned(path):
    """One picture that stays on top: drag it, wheel for its size, double-click or Esc to close."""
    import tkinter as tk
    from PIL import Image, ImageTk
    import boxes
    im = Image.open(path).convert("RGB")
    root = boxes.hidden_root(tk)
    x, y = pointer()
    l, t, r, b, _ = monitor(x, y)
    size = [min(1, (r - l) * .5 / im.width, (b - t) * .6 / im.height)]
    win = tk.Toplevel(root, bg="#3158dc", padx=1, pady=1)
    win.overrideredirect(True)
    win.attributes("-topmost", True)
    lab = tk.Label(win, bd=0, cursor="fleur")
    lab.pack()

    def draw():
        wh = max(24, round(im.width * size[0])), max(24, round(im.height * size[0]))
        lab.pic = ImageTk.PhotoImage(im.resize(wh, Image.LANCZOS) if wh != im.size else im)
        lab.config(image=lab.pic)
        return wh
    ww, hh = draw()
    win.geometry(f"+{min(max(l, x - ww // 2), r - ww)}+{min(max(t, y - hh // 2), b - hh)}")
    held = {}
    lab.bind("<ButtonPress-1>", lambda e: (held.update(x=e.x_root - win.winfo_x(), y=e.y_root - win.winfo_y()), win.focus_force()))
    lab.bind("<B1-Motion>", lambda e: win.geometry(f"+{e.x_root - held['x']}+{e.y_root - held['y']}"))

    def wheel(e):
        size[0] = min(4, max(.08, size[0] * (1.1 if e.delta > 0 else 1 / 1.1)))
        draw()
    lab.bind("<MouseWheel>", wheel)
    for k in ("<Double-Button-1>", "<ButtonPress-3>"):
        lab.bind(k, lambda e: root.destroy())
    win.bind("<Escape>", lambda e: root.destroy())
    return root


def worker_main():
    for s in (sys.stdin, sys.stdout):
        s.reconfigure(encoding="utf-8")
    aware()
    ask = json.loads(sys.stdin.readline())
    if ask["do"] == "pin":
        root = pinned(ask["path"])
        threading.Thread(target=lambda: (sys.stdin.read(), os._exit(0)), daemon=True).start()  # Lanes is gone: so is the pin
        return root.mainloop()
    if ask["do"] == "take":  # what the recorder shows while it records
        import recorder
        return recorder.worker(ask)
    if ask["do"] == "screen":
        l, t, r, b, _ = monitor(*pointer())
        im = grab((l, t, r, b)).convert("RGB")
        ask["out"] = save_png(ask["out"], im)
        print(json.dumps({"path": ask["out"], "w": im.width, "h": im.height}), flush=True)
        return
    p = Picker(ask["do"], ask["out"])
    p.root.mainloop()
    if getattr(p, "words_image", None) is not None:
        p.answer = screen_words(p.words_image)
    print(json.dumps(p.answer), flush=True)


if __name__ == "__main__" and sys.argv[1:2] == ["--shots"]:
    worker_main()
