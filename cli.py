"""Lanes from the command line: "lanes status", "lanes find invoice" and so on, for people, scripts and AI apps.

The client half needs only the standard library, so a command starts fast. It talks to the running Lanes through a named
pipe that only this Windows user can open, never from another PC, and both sides prove they know a key kept in Lanes'
folder. The serving half runs inside Lanes and offers the few commands below, nothing else: it can't delete, uninstall,
change settings or start programs. Moving files is asked in Lanes' window each time."""
import hashlib, hmac, json, os, re, sys, time
from pathlib import Path

HOME = Path(os.environ.get("LANES_HOME") or Path.home() / ".lanes")
KEY, BIN = HOME / "cli.key", HOME / "bin"
LIMIT = 1 << 16   # one request
ASK_S = 120       # a question in Lanes waits this long
QUIET_S = 60      # after a no, no new question for this long
IO_S = 5
HELP = """Lanes commands (Lanes has to be open)

  lanes status                       mode, game, processor, RAM and graphics
  lanes mode                         the modes, and which one is on
  lanes mode gaming                  turn a mode on
  lanes mode off                     turn it off
  lanes find <words>                 search the folders picked in Lanes' Search tab
  lanes download <link>              --sound for sound only, --quality 1080, or - to read the link from input
  lanes downloads                    the list and how far each one is
  lanes tidy [folder]                what tidying Downloads would move; nothing moves
  lanes tidy [folder] --go           move them; Lanes asks you first
  lanes tidy --undo                  put the last tidy back; Lanes asks you first
  lanes apps [words]                 the apps on this PC
  lanes app <name>                   what one is, its licence, and what can drive it
  lanes ram                          free RAM that background apps aren't using

Add --json for output that programs can read. While a game's mode is on, only status and mode off work.
Exit codes: 0 done, 1 refused or failed, 2 not a command, 3 Lanes isn't open or this is switched off."""
_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u200e\u200f\u202a-\u202e\u2066-\u2069]")


def key_file(side=""):
    return HOME / f"{side}.key" if side else KEY


def pipe_name(side=""):  # side: "" for commands, "browser" for the right-click (browserlink.py)
    return "\\\\.\\pipe\\lanes-" + hashlib.sha256((os.path.normcase(str(HOME.absolute())) + side).encode()).hexdigest()[:24]


def _sign(key, side, *parts):
    return hmac.new(key, "\n".join((side, *parts)).encode(), "sha256").hexdigest()


# ---------- the client ----------
class Away(Exception):
    pass


def _connect(side=""):
    end = time.monotonic() + 5
    while True:
        try:
            if side == "ai" and os.name == "nt":
                # Never let a program squatting on the pipe impersonate the client.
                return _pipe_file(pipe_name(side))
            return open(pipe_name(side), "r+b", buffering=0)
        except OSError as e:
            if time.monotonic() > (end if e.errno == 22 or getattr(e, "winerror", None) == 231 else end - 4.5):  # 22: every seat is taken for a moment
                raise Away from None
            time.sleep(0.05)


def _pipe_file(path, create=False):
    """Create a user-only key, or open a pipe with anonymous security QoS."""
    import ctypes, msvcrt
    from ctypes import wintypes as w
    k, a = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("advapi32", use_last_error=True)

    class SA(ctypes.Structure):
        _fields_ = [("n", w.DWORD), ("sd", ctypes.c_void_p), ("inherit", w.BOOL)]
    k.CreateFileW.restype = w.HANDLE
    k.CreateFileW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.POINTER(SA), w.DWORD, w.DWORD, w.HANDLE]
    sd = ctypes.c_void_p()
    if create:
        sid = _sid(k, a)
        if sid == "OW" or not a.ConvertStringSecurityDescriptorToSecurityDescriptorW(
                f"D:P(A;;GA;;;{sid})", 1, ctypes.byref(sd), None):
            raise OSError
    try:
        sa = SA(ctypes.sizeof(SA), sd, False)
        h = k.CreateFileW(str(path), 0xC0000000, 0, ctypes.byref(sa) if create else None,
                          1 if create else 3, 0x80 if create else 0x100000, None)
        if h == w.HANDLE(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        return os.fdopen(msvcrt.open_osfhandle(h, os.O_RDWR | os.O_BINARY), "r+b", buffering=0)
    finally:
        if sd:
            k.LocalFree(sd)


def new_ai_key(path):
    path.unlink(missing_ok=True)  # never reuse or write through an old key or link
    with (_pipe_file(path, True) if os.name == "nt" else
          os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb")) as f:
        key = os.urandom(32).hex().encode()
        if f.write(key) != 64:
            raise OSError
    return key


def ask(argv, side=""):
    """Send one command to Lanes and return its answer."""
    try:
        with key_file(side).open("rb") as f:
            key = f.read(65)
        if len(key) != 64:
            raise Away
    except OSError:
        raise Away from None
    with _connect(side) as f:
        try:
            nonce = json.loads(_line(f))["n"]
            if not re.fullmatch("[0-9a-f]{32}", nonce):
                raise Away
            body, mine = json.dumps(argv), os.urandom(16).hex()
            f.write(json.dumps({"b": body, "c": mine, "m": _sign(key, "ask", nonce, mine, body)}).encode() + b"\n")
            r = json.loads(_line(f, LIMIT if side == "ai" else 1 << 24))
            if not hmac.compare_digest(r["m"], _sign(key, "answer", nonce, mine, r["b"])):
                raise Away
            return json.loads(r["b"])
        except (OSError, ValueError, KeyError, TypeError, RecursionError):
            raise Away from None


def _line(f, limit=LIMIT):
    out = bytearray()
    while not out.endswith(b"\n"):
        got = f.read(65536 if limit > LIMIT else 4096)
        if not got or len(out) + len(got) > limit:
            raise ValueError("cut off")
        out += got
    return bytes(out)


def main(argv):
    for s in (sys.stdout, sys.stderr):
        if s and not s.isatty():
            s.reconfigure(encoding="utf-8", errors="replace")
    js = "--json" in argv
    argv = [a for a in argv if a != "--json"]
    if not argv or argv[0] in ("help", "--help", "-h", "/?"):
        print(HELP)
        return 0
    if argv[0] == "download" and "-" in argv:
        link = sys.stdin.readline().strip()
        argv = [link if a == "-" else a for a in argv]
    try:
        r = ask(argv)
    except Away:
        r = {"ok": False, "code": 3, "text": "Lanes isn't open, or “Let scripts and AI apps use Lanes” is off in its Settings."}
    except KeyboardInterrupt:
        return 1
    if js:
        print(json.dumps({"ok": r["ok"], "message": r["text"], **({"data": r["data"]} if "data" in r else {})}))
    else:
        text = _CTRL.sub("", r["text"])  # names of files and videos can't play tricks on the terminal
        try:
            print(text, file=sys.stdout if r["ok"] else sys.stderr)
        except UnicodeEncodeError:
            print(text.encode("ascii", "replace").decode(), file=sys.stdout if r["ok"] else sys.stderr)
    return r.get("code", 0 if r["ok"] else 1)


# ---------- inside Lanes ----------
class Serve:
    """api: the page's own functions. show(question) puts a question in Lanes' window; its answer comes to answer()."""

    def __init__(self, api, in_game, show, version="", side=""):
        import collections, threading
        self.api, self.in_game, self.show, self.version = api, in_game, show, version
        self.side = side
        self.recent = collections.deque(maxlen=50)
        self.on, self.thread, self.error = False, None, ""
        self.asking, self.no_until, self.waits = threading.Lock(), 0.0, {}
        self.threading = threading

    # -- the pipe
    def start(self, key=None):
        if self.on or self.thread and self.thread.is_alive():
            return
        self.key = key or key_file(self.side).read_bytes()
        self.on, self.error = True, ""
        ready = self.threading.Event()
        self.thread = self.threading.Thread(target=self._loop, args=(ready,), daemon=True, name="commands")
        self.thread.start()
        if not ready.wait(5):
            self.on, self.error = False, "The private channel is unavailable."

    def stop(self):
        self.on = False
        for e in list(self.waits.values()):
            e["closed"] = True
            e["event"].set()
        t, end = self.thread, time.monotonic() + 5
        while t and t.is_alive():
            if time.monotonic() >= end:
                self.error = "The private channel is still closing."
                return
            try:
                (_pipe_file(pipe_name(self.side)) if self.side == "ai" else open(pipe_name(self.side), "r+b", buffering=0)).close()  # wakes the loop so it can end
            except OSError:
                pass
            t.join(0.2)
        if self.thread is t:
            self.thread = None

    def _loop(self, ready):
        import ctypes, msvcrt
        from ctypes import wintypes as w
        k, a = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("advapi32", use_last_error=True)

        class SA(ctypes.Structure):
            _fields_ = [("n", w.DWORD), ("sd", ctypes.c_void_p), ("inherit", w.BOOL)]
        k.CreateNamedPipeW.restype = w.HANDLE
        k.CreateNamedPipeW.argtypes = [w.LPCWSTR] + [w.DWORD] * 6 + [ctypes.POINTER(SA)]
        k.FlushFileBuffers.argtypes = [w.HANDLE]
        k.ConnectNamedPipe.argtypes = [w.HANDLE, ctypes.c_void_p]
        k.CloseHandle.argtypes = [w.HANDLE]
        k.LocalFree.argtypes = [ctypes.c_void_p]
        k.CancelIoEx.argtypes = [w.HANDLE, ctypes.c_void_p]
        a.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [w.LPCWSTR, w.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p]
        sd = ctypes.c_void_p()
        sid = _sid(k, a)
        if sid == "OW" or not a.ConvertStringSecurityDescriptorToSecurityDescriptorW(f"D:P(A;;GA;;;{sid})", 1, ctypes.byref(sd), None):
            self.error, self.on = "Windows didn't allow the private channel.", False
            return ready.set()
        sa, first = SA(ctypes.sizeof(SA), sd, False), 0x00080000  # the first one also makes sure nobody else owns the name
        while self.on:
            h = k.CreateNamedPipeW(pipe_name(self.side), 0x3 | first, 0x8, 8, LIMIT, LIMIT, 0, ctypes.byref(sa))  # 0x8: not from another PC
            if h in (None, w.HANDLE(-1).value):
                if first:
                    self.error, self.on = "Another program already uses Lanes' private channel.", False
                    break
                time.sleep(0.1)  # all seats taken
                continue
            first = 0
            ready.set()
            if not self.on:
                k.CloseHandle(h)
                break
            if not k.ConnectNamedPipe(h, None) and ctypes.get_last_error() != 535 or not self.on:
                k.CloseHandle(h)
                continue
            f = os.fdopen(msvcrt.open_osfhandle(h, os.O_RDWR | os.O_BINARY), "r+b", buffering=0)
            self.threading.Thread(target=self._client, args=(f, k, msvcrt, self.key), daemon=True).start()
        k.LocalFree(sd)
        ready.set()

    def _client(self, f, k, msvcrt, key=None):
        key = key or self.key
        # Bound both the initial read and the final write/flush, even for a silent peer.
        done = self.threading.Event()
        deadline = time.monotonic() + IO_S
        def extend():
            nonlocal deadline
            deadline = time.monotonic() + IO_S

        def watchdog():
            import ctypes
            handle = ctypes.c_void_p(msvcrt.get_osfhandle(f.fileno()))
            while not done.wait(max(.05, deadline - time.monotonic())):
                if time.monotonic() >= deadline:
                    k.CancelIoEx(handle, None)
        guard = self.side == "ai" and os.name == "nt"
        with f:
            if guard:
                watcher = self.threading.Thread(target=watchdog, daemon=True)
                watcher.start()
            try:
                self._exchange(f, k, msvcrt, key, extend)
            finally:
                done.set()
                if guard:
                    watcher.join()

    def _exchange(self, f, k, msvcrt, key, extend):
        try:
            nonce = os.urandom(16).hex()
            f.write(json.dumps({"n": nonce}).encode() + b"\n")
            q = json.loads(_line(f))
            if not re.fullmatch("[0-9a-f]{32}", q["c"]) or not hmac.compare_digest(q["m"], _sign(key, "ask", nonce, q["c"], q["b"])):
                return
            argv = json.loads(q["b"])
            if not isinstance(argv, list) or not argv or not all(isinstance(x, str) for x in argv):
                return
            if key != self.key or not self.on:
                return
            if self.side == "ai":
                def connected():
                    if os.name != "nt":
                        return True
                    import ctypes
                    h = ctypes.c_void_p(msvcrt.get_osfhandle(f.fileno()))
                    return bool(k.PeekNamedPipe(h, None, 0, None, None, None))
                r = json.dumps(self.run(argv, key=key, connected=connected))
            else:
                r = json.dumps(self.run(argv))
            extend()
            packet = json.dumps({"b": r, "m": _sign(key, "answer", nonce, q["c"], r)}).encode() + b"\n"
            if self.side == "ai" and len(packet) > LIMIT:
                r = json.dumps(_no("Too much to show. Try a narrower search."))
                packet = json.dumps({"b": r, "m": _sign(key, "answer", nonce, q["c"], r)}).encode() + b"\n"
            f.write(packet)
            k.FlushFileBuffers(msvcrt.get_osfhandle(f.fileno()))
        except (OSError, ValueError, KeyError, TypeError, RecursionError):
            pass

    # -- the commands
    def run(self, argv):
        cmd, rest = argv[0].lower(), argv[1:]
        fn = {"status": self._status, "mode": self._mode, "find": self._find, "download": self._download, "downloads": self._downloads,
              "tidy": self._tidy, "apps": self._apps, "app": self._app, "ram": self._ram}.get(cmd)
        if not fn:
            return {"ok": False, "code": 2, "text": f"There's no command “{argv[0][:40]}”. Try: lanes help"}
        try:
            if self.in_game() and not (cmd == "status" or cmd == "mode" and [x.lower() for x in rest] == ["off"]):
                r = _no("A game's mode is on, so only status and mode off work.")
            else:
                r = fn(rest)
        except Exception as e:
            r = _no(f"Lanes couldn't do that: {type(e).__name__}")
        self.recent.appendleft({"t": time.time(), "line": " ".join(["lanes", *argv])[:200], "ok": r["ok"], "said": r["text"].splitlines()[0][:160]})
        return r

    def _status(self, rest):
        import fetch, hw, lanes, psutil
        if rest:
            return _usage("lanes status")
        st = lanes.load(lanes.STATE, {})
        vm, g = psutil.virtual_memory(), hw.gpu() or {}
        d = {"version": self.version, "mode": lanes.ACTIVE, "game": bool(self.in_game()), "active": bool(self.api.running() and st.get("profile")),
             "cpu_percent": round(psutil.cpu_percent(0.2)), "ram_percent": round(vm.percent), "ram_free_gb": round(vm.available / 2 ** 30, 1),
             "gpu": {x: v for x, v in g.items() if isinstance(v, (int, float, str))},
             "downloads_running": 0 if self.side == "ai" else sum(j["state"] == "running" for j in fetch.state()["jobs"])}
        mode = f"{d['mode']}{'' if d['active'] else ' (waiting)'}" if d["mode"] else "off"
        return _yes(f"Mode: {mode}\nProcessor: {d['cpu_percent']}%\nRAM: {d['ram_percent']}% used, {d['ram_free_gb']} GB free"
                    + (f"\nGraphics: {g['load']:.0f}%" if isinstance(g.get("load"), (int, float)) else "") + f"\nDownloads running: {d['downloads_running']}", d)

    def _mode(self, rest):
        import lanes
        names = list(lanes.profiles())
        if not rest:
            return _yes("\n".join(("* " if n == lanes.ACTIVE else "  ") + n for n in names), {"modes": names, "on": lanes.ACTIVE})
        want = " ".join(rest).casefold()
        if want == "off":
            self.api.activate(None)
            return _yes("Mode off.", {"on": None})
        name = next((n for n in names if n.casefold() == want), None)
        if not name:
            return _no(f"There's no mode “{want[:40]}”. The modes: {', '.join(names)}")
        self.api.activate(name)
        return _yes(f"{name} is on.", {"on": name})

    def _find(self, rest):
        import finder
        q = " ".join(rest).strip()
        if not q:
            return _usage("lanes find <words>")
        if not finder.roots():
            return _no("Pick folders in Lanes' Search tab first.")
        r = finder.search(q, 20)
        if r.get("error"):
            return _no(r["error"])
        plain = lambda s: s.replace("\x02", "").replace("\x03", "")
        items = [{"path": i["path"], "size": i["size"], "modified": i["mtime"], "text": plain(i["snippet"])} for i in r["items"]]
        return _yes("\n".join(i["path"] + (f"\n    {i['text']}" if i["text"] else "") for i in items) or "Nothing found.",
                    {"items": items, "more": r["more"], "meant": r["meant"]})

    def _download(self, rest):
        import fetch
        kind, link, how = "best", None, "lanes download <link> [--sound] [--quality 1080]"
        while rest:
            a, rest = rest[0], rest[1:]
            if a == "--sound":
                kind = "sound"
            elif a == "--quality" and rest:
                kind, rest = rest[0].lower().removesuffix("p"), rest[1:]
            elif link is None and not a.startswith("-"):
                link = a
            else:
                return _usage(how)
        if not link:
            return _usage(how)
        if kind not in fetch.KINDS or kind == "file":
            return _no("Pick a quality: " + ", ".join(sorted((x for x in fetch.KINDS if x.isdigit()), key=int, reverse=True)))
        why = fetch.add(link, kind, auto=kind == "best")
        return _no(why) if why else _yes(f"Added. It saves to {fetch.folder()}", {"folder": fetch.folder()})

    def _downloads(self, rest):
        import fetch
        if rest:
            return _usage("lanes downloads")
        jobs = [{"title": j["title"], "state": j["state"], "percent": j["pct"], "file": j["file"], "error": j["error"]} for j in fetch.state()["jobs"][:30]]
        return _yes("\n".join(f"{j['state']:<10}{'' if j['percent'] is None else str(j['percent']) + '%':<6}{j['title']}" for j in jobs) or "Nothing downloaded yet.", {"jobs": jobs})

    def _ram(self, rest):
        import ramkeep
        return _usage("lanes ram") if rest else _yes(ramkeep.free())

    def _apps(self, rest):
        import appreport
        apps = [{"name": a["name"], "version": a["version"], "publisher": a["publisher"]} for a in sorted(appreport.find(" ".join(rest)), key=lambda a: a["name"].casefold())]
        return _yes("\n".join(f"{a['name']}  {a['version']}".strip() for a in apps) or "No app matches.", {"apps": apps})

    def _app(self, rest):
        import appreport
        q = " ".join(rest).strip()
        if not q:
            return _usage("lanes app <name>")
        hits = appreport.find(q)
        if not hits:
            return _no("No app matches. Try: lanes apps")
        if len(hits) > 1:
            return _no("Which one? " + ", ".join(a["name"] for a in hits[:12]) + ("…" if len(hits) > 12 else ""))
        r = appreport.full(hits[0]["id"])
        return _no(r["error"]) if r.get("error") else _yes(appreport.words(r), {k: v for k, v in r.items() if k not in ("id", "ico", "how")})

    def _tidy(self, rest):
        import tidy
        flags, names = {a for a in rest if a.startswith("--")}, [a for a in rest if not a.startswith("--")]
        if flags - {"--go", "--undo"} or len(flags) > 1 or len(names) > 1 or "--undo" in flags and names:
            return _usage("lanes tidy [folder] [--go], or lanes tidy --undo")
        if "--undo" in flags:
            b = next((b for b in tidy.state()["log"] if b["left"]), None)
            if not b:
                return _no("There's nothing to put back.")
            why = self._ask("Put tidied files back?", f"A command wants to put {_n(b['left'])} back into {b['folder']}.", "Put them back") or tidy.undo(b["id"])
        else:
            roots = tidy.roots()
            root = roots[0] if not names else next((r for r in roots if names[0].casefold() in (r.casefold(), os.path.basename(r).casefold())), None)
            if not root:
                return _no("Lanes tidies only these: " + ", ".join(roots))
            p = tidy.plan(root, keep="--go" in flags)
            if p.get("error"):
                return _no(p["error"])
            into = {}
            for i in p["items"]:
                into[i["folder"]] = into.get(i["folder"], 0) + 1
            if not into:
                return _yes("Nothing to tidy.", {"folders": {}, "files": []})
            if "--go" not in flags:
                return _yes("\n".join(f"{c:>6}  {d}" for d, c in sorted(into.items(), key=lambda x: -x[1])) + f"\n{_n(len(p['items']))} would move. Nothing has moved. Add --go to move them.",
                            {"folders": into, "files": [{"name": i["name"], "folder": i["folder"], "new": i["new"]} for i in p["items"]]})
            tops = sorted({d.split("\\")[0] if not os.path.isabs(d) else d for d in into})
            why = self._ask("Tidy this folder?", f"A command wants to move {_n(len(p['items']))} in {root} into: {', '.join(tops[:8])}{'…' if len(tops) > 8 else ''}. You can undo it.", "Move them") \
                or tidy.go(p["id"])
        if why:
            return _no(why)
        end = time.monotonic() + 120
        while tidy._JOB["running"]:
            if time.monotonic() >= end:
                return _no("Tidy is still working. Check its progress in Lanes.")
            time.sleep(0.1)
        r = tidy._JOB["result"] or {}
        if r.get("error"):
            return _no(r["error"])
        left = sum(x[1] for x in r.get("left", ()))
        return _yes(f"{'Put back' if r.get('undo') else 'Moved'} {_n(r.get('moved', 0))}." + (f" {left} stayed." if left else ""),
                    {"moved": r.get("moved", 0), "stayed": dict(r.get("left", ()))})

    # -- the question in Lanes' window
    def _ask(self, title, text, yes):
        """"" when the user said yes, else why not."""
        if time.monotonic() < self.no_until:
            return "You said no a moment ago. Lanes asks again in a minute."
        if not self.asking.acquire(blocking=False):
            return "Lanes is already asking something."
        i = os.urandom(8).hex()
        w = self.waits[i] = {"event": self.threading.Event(), "yes": False}
        try:
            self.show({"id": i, "title": title, "text": text, "yes": yes})
            answered = w["event"].wait(ASK_S) and not w.get("closed")
            if answered and w["yes"]:
                return "A game's mode came on, so nothing moved." if self.in_game() else ""
            self.no_until = time.monotonic() + QUIET_S
            return "The answer in Lanes was no." if answered else "Nobody answered in Lanes, so nothing moved."
        finally:
            self.waits.pop(i, None)
            self.asking.release()

    def answer(self, i, yes):
        w = self.waits.get(i)
        if w:
            w["yes"] = yes is True
            w["event"].set()
        return bool(w)


def _yes(text, data=None):
    return {"ok": True, "text": text, **({"data": data} if data is not None else {})}


def _no(text):
    return {"ok": False, "text": text}


def _usage(text):
    return {"ok": False, "code": 2, "text": "Use it like this: " + text}


def _n(n):
    return f"{n:,} file{'' if n == 1 else 's'}"


def _sid(k, a):
    """This Windows user's SID as text."""
    import ctypes
    from ctypes import wintypes as w
    k.GetCurrentProcess.restype = w.HANDLE
    a.OpenProcessToken.argtypes = [w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE)]
    a.GetTokenInformation.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD)]
    a.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    tok, n, buf, out = w.HANDLE(), w.DWORD(), ctypes.create_string_buffer(256), ctypes.c_void_p()
    if not a.OpenProcessToken(k.GetCurrentProcess(), 8, ctypes.byref(tok)):
        return "OW"
    try:
        if not a.GetTokenInformation(tok, 1, buf, 256, ctypes.byref(n)) \
                or not a.ConvertSidToStringSidW(ctypes.cast(buf, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.byref(out)):
            return "OW"
        text = ctypes.wstring_at(out)
        k.LocalFree(out)
        return text
    finally:
        k.CloseHandle(tok)


# ---------- the "lanes" starter and PATH ----------
ENV = "Environment"  # under this user's registry; tests use their own


def _path(add):
    """Add Lanes' small folder to this user's PATH, or take it out. Everything else on PATH stays as it is."""
    import ctypes, winreg
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, ENV, 0, winreg.KEY_READ | winreg.KEY_WRITE) as key:
        try:
            old, kind = winreg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            old, kind = "", winreg.REG_EXPAND_SZ
        if kind not in (winreg.REG_SZ, winreg.REG_EXPAND_SZ):
            return
        me = os.path.normcase(str(BIN))
        have = any(os.path.normcase(p.strip().strip('"').rstrip("\\")) == me for p in old.split(";"))
        if have == add:
            return
        new = (old + ("" if not old or old.endswith(";") else ";") + str(BIN)) if add else \
            ";".join(p for p in old.split(";") if os.path.normcase(p.strip().strip('"').rstrip("\\")) != me)
        if new or old and not add:
            winreg.SetValueEx(key, "Path", 0, kind, new)
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x1A, 0, "Environment", 2, 2000, None)  # new terminals see it at once


def cmd_path(path):
    """A path for a .cmd file. Those can't hold every letter, so an unusual Windows user name goes in by its variable."""
    text = str(path)
    try:
        text.encode("oem")
    except UnicodeEncodeError:
        home = os.environ.get("USERPROFILE", "")
        if home and text.lower().startswith(home.lower() + "\\"):
            return "%USERPROFILE%" + text[len(home):].replace("%", "%%")
    return text.replace("%", "%%")


def hook(exe=None):
    """Make the "lanes" starter. Returns "exe" or "script", or raises with a reason in plain words."""
    import shutil, subprocess
    if getattr(sys, "frozen", False):
        raise RuntimeError("This older kind of Lanes can't do it. Update with Lanes Setup.")
    py, me = Path(sys.executable).with_name("python.exe"), Path(__file__).resolve()
    if not py.is_file():
        raise RuntimeError("Lanes' own Python is incomplete. Repair Lanes with Lanes Setup.")
    BIN.mkdir(parents=True, exist_ok=True)
    if not KEY.exists():
        KEY.write_bytes(os.urandom(32).hex().encode())
    src, out = Path(exe or me.parent / "tools" / "lanes.exe"), BIN / "lanes.exe"
    (BIN / "lanes.txt").write_text(f"{py}\n{me}\n{HOME.absolute()}\n", encoding="utf-8")
    kind = ""
    if src.is_file():
        try:
            if not out.is_file() or out.read_bytes() != src.read_bytes():
                shutil.copyfile(src, out)
            if subprocess.run([str(out), "help"], capture_output=True, timeout=20, creationflags=0x08000000).returncode == 0:
                kind = "exe"
        except (OSError, subprocess.SubprocessError):  # Smart App Control or a virus scanner said no
            pass
    if not kind:
        out.unlink(missing_ok=True)
        q = cmd_path
        (BIN / "lanes.cmd").write_text(f'@echo off\nsetlocal\nset "LANES_HOME={q(HOME.absolute())}"\n"{q(py)}" -B -s -E "{q(me)}" %*\n', encoding="oem", errors="replace", newline="\r\n")
        sh = lambda p: "'" + str(p).replace("\\", "/").replace("'", "'\\''") + "'"
        (BIN / "lanes").write_text(f"#!/bin/sh\nLANES_HOME={sh(HOME.absolute())} exec {sh(py)} -B -s -E {sh(me)} \"$@\"\n", encoding="utf-8", newline="\n")
        kind = "script"
    else:
        for name in ("lanes.cmd", "lanes"):
            (BIN / name).unlink(missing_ok=True)
    _path(True)
    return kind


def unhook():
    """Take the starter, its PATH entry and the key away again."""
    _path(False)
    KEY.unlink(missing_ok=True)
    for name in ("lanes.exe", "lanes.txt", "lanes.cmd", "lanes"):
        try:
            (BIN / name).unlink(missing_ok=True)
        except OSError:
            pass
    try:
        BIN.rmdir()
    except OSError:
        pass


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
