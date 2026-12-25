"""Downloads straight from the browser: the page in front, the copied link, and the right-click "Download with Lanes".

  page(window)   the address in the bar of the browser in front, read through Windows' accessibility interface when the
                 hotkey is pressed. Only the address box is asked for by name, never anything on the page.
  copied()       the web link on the clipboard, read when the hotkey is pressed
  Link           the inside half of the right-click: a private channel like the command line's, that can add a download
                 and nothing else
  main()         the outside half, which the browser starts for its extension (native messaging, no open port)"""
import ctypes, hashlib, json, os, re, struct, sys, time, winreg
from ctypes import wintypes as w
from pathlib import Path
import cli

NAME = "com.lanes.link"
FOLDER = Path(__file__).resolve().parent / "browser"  # the extension
FIREFOX_ID = "{6b2d5a4e-3c1f-4e0a-9a53-1f0c7e6d2b48}"
SOFT = "Software"  # tests use their own
KEYS = {"Chrome": r"Google\Chrome", "Edge": r"Microsoft\Edge", "Brave": r"BraveSoftware\Brave-Browser", "Firefox": "Mozilla"}
BOX = {"chrome.exe": (30012, "OmniboxViewViews"), "msedge.exe": (30012, "OmniboxViewViews"),  # (property, its value)
       "brave.exe": (30011, "view_1012"), "firefox.exe": (30011, "urlbar-input")}
NO_PAGE = "Open the page in Chrome, Edge, Brave or Firefox first, then press the keys."


# ---------- the address bar ----------
class _GUID(ctypes.Structure):
    _fields_ = [("b", ctypes.c_ubyte * 16)]


class _VARIANT(ctypes.Structure):
    _fields_ = [("vt", ctypes.c_ushort), ("r", ctypes.c_ushort * 3), ("p", ctypes.c_void_p), ("q", ctypes.c_void_p)]


_PP = ctypes.POINTER(ctypes.c_void_p)


def _call(o, i, types, *a, back=ctypes.HRESULT):
    table = ctypes.cast(o, ctypes.POINTER(_PP))[0]
    return ctypes.WINFUNCTYPE(back, ctypes.c_void_p, *types)(table[i])(o, *a)


def _box(hwnd, prop, name):
    """The text of the one element with that name in a window, or None."""
    ole, auto = ctypes.OleDLL("ole32"), ctypes.WinDLL("oleaut32")
    auto.SysAllocString.restype, auto.SysAllocString.argtypes = ctypes.c_void_p, [ctypes.c_wchar_p]
    auto.VariantClear.argtypes = [ctypes.POINTER(_VARIANT)]

    def guid(s):
        g = _GUID()
        ole.CLSIDFromString(ctypes.c_wchar_p(s), ctypes.byref(g))
        return ctypes.byref(g)
    started = ctypes.windll.ole32.CoInitializeEx(None, 0) in (0, 1)
    ui, el, want, hit = (ctypes.c_void_p() for _ in range(4))
    try:
        ole.CoCreateInstance(guid("{FF48DBA4-60EF-4201-AA87-54103EEF594E}"), None, 1, guid("{30CBE57D-D9D0-452A-AB13-7AC5AC4825EE}"), ctypes.byref(ui))
        _call(ui, 6, [w.HWND, _PP], hwnd, ctypes.byref(el))  # ElementFromHandle
        v = _VARIANT(vt=8, p=auto.SysAllocString(name))
        try:
            _call(ui, 23, [ctypes.c_int, _VARIANT, _PP], prop, v, ctypes.byref(want))  # CreatePropertyCondition
        finally:
            auto.VariantClear(ctypes.byref(v))
        _call(el, 5, [ctypes.c_int, ctypes.c_void_p, _PP], 4, want, ctypes.byref(hit))  # FindFirst, anywhere below
        if not hit:
            return None
        out = _VARIANT()
        _call(hit, 10, [ctypes.c_int, ctypes.POINTER(_VARIANT)], 30045, ctypes.byref(out))  # its value
        try:
            return ctypes.wstring_at(out.p) if out.vt == 8 and out.p else ""
        finally:
            auto.VariantClear(ctypes.byref(out))
    finally:
        for o in (hit, want, el, ui):
            if o:
                _call(o, 2, [], back=ctypes.c_ulong)  # Release
        if started:
            ctypes.windll.ole32.CoUninitialize()


def _exe(hwnd):
    import psutil
    pid = w.DWORD()
    ctypes.windll.user32.GetWindowThreadProcessId(w.HWND(hwnd), ctypes.byref(pid))
    try:
        return psutil.Process(pid.value).name().lower() if pid.value else ""
    except psutil.Error:
        return ""


def address(text):
    """What an address bar shows, as a web link: browsers leave out https://. "" for a search or a browser's own page."""
    t = (text or "").strip()
    if re.search(r"\s", t) or not re.match(r"(?i)^(https?://)?[\w-]+(\.[\w-]+)+(:\d+)?([/?#]|$)", t):
        return ""
    return t if "://" in t else "https://" + t


def page(hwnd):
    """(link, why not) for the browser window in front."""
    box = BOX.get(_exe(hwnd))
    if not box:
        return "", NO_PAGE
    text, end = None, time.monotonic() + 4
    while text is None and time.monotonic() < end:  # the first look can wake the browser's accessibility up
        try:
            text = _box(hwnd, *box)
        except OSError:
            pass
        if text is None:
            time.sleep(0.25)
    if text is None:
        return "", "Lanes couldn't read this browser's address bar. Copy the link and press Ctrl+Alt+V."
    link = address(text)
    return (link, "") if link else ("", "That isn't a web page Lanes can download from. Open the video's or file's own page first.")


def copied():
    """(link, why not) from the clipboard."""
    u, k = ctypes.windll.user32, ctypes.windll.kernel32
    u.GetClipboardData.restype = k.GlobalLock.restype = ctypes.c_void_p
    k.GlobalLock.argtypes = k.GlobalUnlock.argtypes = [ctypes.c_void_p]
    text = ""
    for _ in range(10):
        if u.OpenClipboard(None):
            try:
                h = u.GetClipboardData(13)  # plain text
                p = k.GlobalLock(h) if h else None
                if p:
                    text = ctypes.wstring_at(p)[:4000]
                    k.GlobalUnlock(h)
            finally:
                u.CloseClipboard()
            break
        time.sleep(0.05)
    link = address(text)
    return (link, "") if link else ("", "Copy a web link first, then press the keys.")


# ---------- the right-click, inside Lanes ----------
class Link(cli.Serve):
    """add(link, page) puts a download in the list: "" or why not. Nothing else can be asked for here."""

    def __init__(self, add):
        super().__init__(None, lambda: False, lambda q: None, side="browser")
        self.add, self.seen = add, {}

    def run(self, argv):
        if len(argv) != 4 or argv[0] != "add" or len(argv[1]) > 2000 or len(argv[2]) > 2000:
            return cli._no("Not understood.")
        who = argv[3] if argv[3] in KEYS else ""
        if who:
            self.seen[who] = time.time()
        if argv[1] == "hello":
            return cli._yes("Lanes is ready.")
        why = self.add(argv[1], argv[2])
        return cli._no(why) if why else cli._yes("Added to Lanes.")


# ---------- the right-click, started by the browser ----------
def _read(f):
    head = f.read(4)
    n = struct.unpack("<I", head)[0] if len(head) == 4 else 0
    return json.loads(f.read(n)) if 0 < n <= 65536 else None


def main(f, out):
    """One message in, one answer out."""
    try:
        m = _read(f)
        ask = ["add", *(str(m.get(x) or "") for x in ("url", "page", "browser"))]
        r = cli.ask(ask, "browser")
    except cli.Away:
        r = {"ok": False, "text": "Open Lanes first, and check that the browser button is on in its Settings."}
    except (ValueError, AttributeError, OSError):
        r = {"ok": False, "text": "Not understood."}
    b = json.dumps({"ok": r["ok"], "text": r["text"]}).encode()
    out.write(struct.pack("<I", len(b)) + b)
    out.flush()


def chrome_id():
    """The extension's fixed id, worked out from the public key in its manifest as Chrome does."""
    import base64
    key = json.loads((FOLDER / "manifest.json").read_text(encoding="utf-8"))["key"]
    return "".join(chr(97 + int(c, 16)) for c in hashlib.sha256(base64.b64decode(key)).hexdigest()[:32])


def hook():
    """Tell the browsers where Lanes' outside half is. For this Windows user only; nothing in a browser changes."""
    if getattr(sys, "frozen", False):
        raise RuntimeError("This older kind of Lanes can't do it. Update with Lanes Setup.")
    home, py = cli.HOME / "link", Path(sys.executable).with_name("python.exe")
    if not py.is_file():
        raise RuntimeError("Lanes' own Python is incomplete. Repair Lanes with Lanes Setup.")
    home.mkdir(parents=True, exist_ok=True)
    key = cli.key_file("browser")
    if not key.exists():
        key.write_bytes(os.urandom(32).hex().encode())
    q = lambda p: str(p).replace("%", "%%")
    (home / "link.cmd").write_text(f'@echo off\nsetlocal\nset "LANES_HOME={q(cli.HOME.absolute())}"\n"{q(py)}" -B -s -E "{q(Path(__file__).resolve())}"\n',
                                   encoding="oem", errors="replace", newline="\r\n")
    base = {"name": NAME, "description": "Download with Lanes", "path": str((home / "link.cmd").absolute()), "type": "stdio"}
    (home / "chrome.json").write_text(json.dumps({**base, "allowed_origins": [f"chrome-extension://{chrome_id()}/"]}), encoding="utf-8")
    (home / "firefox.json").write_text(json.dumps({**base, "allowed_extensions": [FIREFOX_ID]}), encoding="utf-8")
    for who, key in KEYS.items():
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{SOFT}\{key}\NativeMessagingHosts\{NAME}") as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, str((home / ("firefox.json" if who == "Firefox" else "chrome.json")).absolute()))


def unhook():
    for key in KEYS.values():
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, rf"{SOFT}\{key}\NativeMessagingHosts\{NAME}")
        except OSError:
            pass
    for f in (cli.key_file("browser"), *(cli.HOME / "link" / n for n in ("link.cmd", "chrome.json", "firefox.json"))):
        try:
            f.unlink(missing_ok=True)
        except OSError:
            pass
    try:
        (cli.HOME / "link").rmdir()
    except OSError:
        pass


if __name__ == "__main__":
    main(sys.stdin.buffer, sys.stdout.buffer)
