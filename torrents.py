"""Torrents: what may be saved and where, the queue, the limits and the sharing. torhelper.py does the transfers.

A torrent comes from a stranger, so its file list is read and checked here first, and only the files the user ticked are
passed on. Files grow in a hidden folder beside their destination and are moved out, one by one, once they are complete.
While they are shared the engine may read them but no longer write, and a file the user changes or moves ends the sharing."""
import atexit, base64, builtins, contextlib, hashlib, json, os, queue, re, secrets, shutil, subprocess, sys, threading, time
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit

import dltools, fetch, filedl, store, tobin

HERE = Path(__file__).resolve().parent
VERSION = "2.1.3"
PARTS = (  # address, SHA-256, the files taken from it, and where they go
    ("https://www.python.org/ftp/python/3.13.17/python-3.13.17-embed-amd64.zip", "9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38",
     ("python.exe", "python313.dll", "python313.zip", "vcruntime140.dll", "vcruntime140_1.dll", "LICENSE.txt")),
    ("https://files.pythonhosted.org/packages/3f/9e/76a7f60686c985e25f3483766aa9e3df68d3408551f058fe96669496e85b/libtorrent-2.1.3-cp313-cp313-win_amd64.whl",
     "1c281deb5049370c7d5f0e0c09ebaa736644db8be003878bb2f1314ef3b33e37", ("libtorrent/__init__.cp313-win_amd64.pyd",)))
KIT = store.HOME / "tools" / f"torrents-{VERSION}"
STATE = {"busy": False, "msg": "", "ok": True}
MAX = 8 << 20
SHARE_HOURS = 24  # with nobody taking anything, a share ratio alone would never be reached
BAD = "This torrent is damaged or unsafe. Try another copy."
STOPPED = "The torrent engine stopped. Try again."
FULL = "The drive is full. Free some space and try again."
EXISTS = "A file with that name is already there. Move it or choose another folder."
FOLDER = "Choose a folder you can write to."
GONE = "That torrent isn't here any more."
MISSING = "The torrent engine isn't on this PC yet."
BLOCKED = "Windows blocks the torrent engine on this PC, because its maker doesn't sign it. Leave Smart App Control on; the rest of Lanes works without it."
PRIVACY = "Other people in a torrent can see your internet address while you download or share."
RISK = set("exe msi bat cmd ps1 vbs js lnk scr com pif cpl dll sys msp mst reg inf hta jar jse vbe wsf wsh "
           "msc psd1 psm1 application appx appxbundle msix msixbundle url scf chm iso img py pyw sh wsc gadget".split())


class Problem(Exception):
    """Only these messages may reach the page."""


def unpack(blobs, into):
    """The checked downloads' needed files, as one folder that runs by itself."""
    import io, zipfile
    for data, (_, digest, names) in zip(blobs, PARTS):
        if hashlib.sha256(data).hexdigest() != digest:
            raise RuntimeError("The download didn't match its published checksum, so it wasn't used.")
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for n in names:
                (into / n).parent.mkdir(parents=True, exist_ok=True)
                (into / n).write_bytes(z.read(n))
    (into / "python313._pth").write_text("python313.zip\n.\n", encoding="ascii")


def engine():
    """The engine's own python.exe: inside Lanes, or fetched before. "" when neither."""
    for base in (Path(sys.executable).resolve().parent / "torrents", KIT):
        if (base / "python.exe").is_file() and (base / PARTS[1][2][0]).is_file():
            return str(base / "python.exe")
    return ""


def get():
    """Fetch the engine in the background. "" when started, else why not."""
    with _LOCK:
        if STATE["busy"]:
            return "It is being fetched already."
        STATE.update(busy=True, msg="", ok=True)

    def work():
        new = KIT.with_name(f"new-{os.getpid()}-{time.time_ns()}")
        try:
            unpack([dltools._get(url, 40 << 20) for url, _, _ in PARTS], new)
            if not runs(str(new / "python.exe")):
                raise RuntimeError(BLOCKED)
            shutil.rmtree(KIT, ignore_errors=True)
            os.rename(new, KIT)
            msg, ok = "", True
        except RuntimeError as e:
            msg, ok = str(e), False
        except Exception:
            msg, ok = "That couldn't be fetched. Check your connection and try again.", False
        finally:
            shutil.rmtree(new, ignore_errors=True)
        STATE.update(busy=False, msg=msg, ok=ok)
    threading.Thread(target=work, daemon=True, name="torrent engine").start()
    return ""


def runs(exe):
    """Whether Windows lets it start: Smart App Control can block a file that isn't signed."""
    try:
        return subprocess.run([exe, "-c", "import libtorrent"], stdin=subprocess.DEVNULL, capture_output=True, timeout=30, creationflags=dltools.NOWIN).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def ready():
    return dict(engine=bool(engine()), agreed=store.get("torrent_agreed") is True, **STATE)


def agree():
    store.put("torrent_agreed", True)


def _require(ok):
    if not ok:
        raise Problem(BAD)


def _decode(data):
    """Canonical bencode. Hash the original info bytes, never a re-encoding."""
    _require(0 < len(data) <= MAX)
    pos = count = 0
    info = None

    def read(depth):
        nonlocal pos, count, info
        count += 1
        _require(depth <= 48 and count <= 150000 and pos < len(data))
        tag = data[pos:pos+1]
        pos += 1
        if tag == b"i":
            end = data.find(b"e", pos, pos+21)
            _require(end >= pos and re.fullmatch(rb"0|-?[1-9]\d{0,18}", data[pos:end]))
            n = int(data[pos:end])
            pos = end + 1
            return n
        if tag in (b"d", b"l"):
            value = {} if tag == b"d" else []
            last = None
            while data[pos:pos+1] != b"e":
                item = read(depth+1)
                if tag == b"l":
                    value.append(item)
                else:
                    _require(isinstance(item, bytes) and (last is None or item > last))
                    last, start = item, pos
                    value[item] = read(depth+1)
                    if depth == 0 and item == b"info":
                        info = data[start:pos]
            pos += 1
            return value
        end = data.find(b":", pos-1, pos+8)
        _require(end >= pos and re.fullmatch(rb"0|[1-9]\d*", data[pos-1:end]))
        start = end + 1
        pos = start + int(data[pos-1:end])
        _require(pos <= len(data))
        return data[start:pos]

    top = read(0)
    _require(pos == len(data) and info and isinstance(top[b"info"], dict))
    return top[b"info"], info


def _name(raw):
    _require(isinstance(raw, bytes))
    name = raw.decode("utf8")
    stem = name.split(".")[0].rstrip().upper()
    _require(name and (name == ".pad" or name == filedl.clean(name)) and not re.search(r"~\d", name)
             and not re.fullmatch(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³]", stem))
    return name


def _length(row):
    _require(isinstance(row, dict) and b"symlink path" not in row and isinstance(row.get(b"attr", b""), bytes)
             and b"l" not in row.get(b"attr", b""))
    n = row.get(b"length")
    _require(isinstance(n, int) and 0 <= n < 2**63)
    return n


def _torrent(data):
    info, raw = _decode(data)
    root = _name(info.get(b"name"))
    _require(info.get(b"name.utf-8", info[b"name"]) == info[b"name"])
    piece = info.get(b"piece length")
    _require(isinstance(piece, int) and 0 < piece <= 1 << 30)
    hashes, rows, tree = {}, [], []
    if b"meta version" in info or b"file tree" in info:
        _require(info.get(b"meta version") == 2 and piece >= 16384 and not piece & (piece-1))

        def walk(node, parts):
            _require(isinstance(node, dict) and node)
            for key, child in node.items():
                if key:
                    walk(child, parts + [_name(key)])
                else:
                    _require(parts and len(node) == 1)
                    size = _length(child)
                    digest = child.get(b"pieces root")
                    _require((not size and digest is None) or (size and isinstance(digest, bytes) and len(digest) == 32))
                    tree.append((parts, size))
        walk(info.get(b"file tree"), [])
        hashes["v2"] = hashlib.sha256(raw).hexdigest()
    if b"pieces" in info:
        _require((b"length" in info) != (b"files" in info))
        visible = []
        if b"files" in info:
            group = info[b"files"]
            _require(isinstance(group, builtins.list) and group)
            for f in group:
                size = _length(f)
                path = f.get(b"path")
                _require(isinstance(path, builtins.list) and path and f.get(b"path.utf-8", path) == path)
                parts = [_name(k) for k in path]
                rows.append(([root] + parts, size))
                if b"p" not in f.get(b"attr", b""):
                    visible.append((parts, size))
        else:
            rows.append(([root], _length(info)))
            visible = rows
        total = sum(n for _, n in rows)
        _require(0 < total < 2**63 and isinstance(info[b"pieces"], bytes)
                 and len(info[b"pieces"]) == 20 * ((total + piece - 1) // piece))
        _require(not tree or visible == tree)
        rows = [([root]+p, n) for p, n in visible] if b"files" in info else rows
        hashes["v1"] = hashlib.sha1(raw).hexdigest()
    else:
        _require(tree and b"files" not in info and b"length" not in info)
        rows = [([root]+p, n) for p, n in tree]
    _require(0 < len(rows) <= 10000)
    _require(sum((n + piece - 1) // piece for _, n in rows) <= MAX // 20 + len(rows))
    seen, dirs, files = set(), set(), []
    for i, (parts, size) in enumerate(rows, 1):
        path = "/".join(parts)
        key = path.upper()
        _require(len(path) <= 1024 and key not in seen and key not in dirs and not key.endswith(".ARIA2"))
        for j in range(1, len(parts)):
            parent = "/".join(parts[:j]).upper()
            _require(parent not in seen)
            dirs.add(parent)
        seen.add(key)
        risk = parts[-1].split(".")[-1].lower() in RISK
        files.append(dict(index=i, path=path, size=size, risk=risk))
    return hashes, files


def _magnet(source):
    source = source.replace("&amp;", "&").replace(" ", "%20")  # as copied from a page
    _require(len(source) <= 16384 and source.lower().startswith("magnet:?") and "#" not in source
             and not re.search(r"[\x00-\x20]|%(?![0-9a-fA-F]{2})", source))
    hashes, pairs, name = {}, [], ""
    for k, v in parse_qsl(source[8:], strict_parsing=True, keep_blank_values=True, errors="strict", max_num_fields=128):
        _require(not re.search(r"[\x00-\x1f\x7f]", k+v))
        if k == "xt":
            v = v.lower()
            if v.startswith("urn:btih:"):
                h = v[9:]
                if re.fullmatch("[a-z2-7]{32}", h):
                    h = base64.b32decode(h.upper()).hex()
                _require(re.fullmatch("[0-9a-f]{40}", h) and "v1" not in hashes)
                hashes["v1"] = h
            else:
                _require(re.fullmatch("urn:btmh:1220[0-9a-f]{64}", v) and "v2" not in hashes)
                hashes["v2"] = v[-64:]
        elif k == "tr":
            u = urlsplit(v)
            _require(u.scheme in ("udp", "http", "https") and u.hostname and not u.username)
            pairs.append((k, v))
        elif k == "dn":
            name = name or filedl.clean(v)
    _require(hashes)
    # Nothing else in the link is passed on: no web addresses, other sources or choice of files.
    xt = [f"xt=urn:{kind}{hashes[v]}" for v, kind in (("v1", "btih:"), ("v2", "btmh:1220")) if v in hashes]
    return hashes, "magnet:?" + "&".join(xt + ([urlencode(pairs)] if pairs else [])), name


class Helper:
    """One engine process. Asked one thing at a time, under _LOCK."""

    def __init__(self):
        exe = engine()
        if not exe:
            raise Problem(MISSING)
        try:
            self.proc = subprocess.Popen([exe, "-B", str(HERE / "torhelper.py"), *LISTEN], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.DEVNULL, creationflags=dltools.NOWIN | 0x4000)  # below normal priority
        except OSError:
            raise Problem(BLOCKED) from None
        self.said, self.n = queue.Queue(maxsize=2), 0
        threading.Thread(target=self._read, daemon=True).start()
        try:
            self.call("hello", wait=20)
        except Problem:
            self.close()
            raise Problem(STOPPED if runs(exe) else BLOCKED) from None

    def _read(self):
        while True:
            try:
                line = self.proc.stdout.readline(MAX + 1)
            except (OSError, ValueError):
                line = None
            if not line or len(line) > MAX:
                line = None
            try:
                self.said.put_nowait(line)
            except queue.Full:
                return
            if not line:
                return

    def call(self, do, wait=75, **args):
        self.n += 1
        try:
            self.proc.stdin.write(json.dumps({"id": self.n, "do": do, "with": args}).encode() + b"\n")
            self.proc.stdin.flush()
            line = self.said.get(timeout=wait)
        except (OSError, ValueError, queue.Empty):
            line = None
        try:
            reply = json.loads(line) if line else None
        except (ValueError, RecursionError):
            raise Lost(STOPPED) from None
        if (not isinstance(reply, dict) or type(reply.get("id")) != int or reply["id"] != self.n
                or type(reply.get("ok")) != bool):
            raise Lost(STOPPED)
        if not reply["ok"]:
            if not isinstance(reply.get("why"), str):
                raise Lost(STOPPED)
            raise Problem({"exists": EXISTS, "full": FULL, "disk": FOLDER}.get(reply["why"], BAD))
        value = reply.get("value")
        if ("value" not in reply or do == "state" and not isinstance(value, dict)
                or do == "hello" and not isinstance(value, str)):
            raise Lost(STOPPED)
        return value

    def close(self):
        try:
            self.proc.stdin.close()  # it saves its progress and ends
        except OSError:
            pass
        try:
            self.proc.wait(timeout=8)
        except subprocess.TimeoutExpired:  # hung: it is Lanes' own process, and it may still be sharing
            self.proc.kill()
            self.proc.wait(timeout=4)
        self.proc.stdout.close()


class Lost(Problem):
    """The engine itself is gone, so every running torrent is."""


ROAD = [lambda: None]  # Lanes puts proxies.for_torrents here: {host, port, user, word} of a SOCKS5 proxy, or None
_road = None  # the way the engine that runs now goes
LISTEN = []  # tests keep it on this PC with an address here
_DEFAULT = dict(download=0, upload=2, connections=60, at_once=3, ratio=1.0)
_LOCK = threading.RLock()
_WAKE = threading.Event()
_jobs = _thread = _helper = _told = None
_live = {}  # what the engine last said, by id
_queue = store.HOME / "torrents.json"


def limits():
    return {**_DEFAULT, **{k: v for k, v in (store.get("torrent_limits") or {}).items() if k in _DEFAULT}}


def set_limits(**changes):
    """download and upload in MB/s, 0 for no limit; people per torrent; how many at once; ratio 0 stops sharing at the end."""
    v = {**limits(), **changes}
    if (v.keys() != _DEFAULT.keys() or any(type(n) not in (int, float) or not 0 <= n <= 100000 for n in v.values())
            or any(type(v[k]) != int for k in ("connections", "at_once")) or not 2 <= v["connections"] <= 500 or not 1 <= v["at_once"] <= 16):
        return False
    store.put("torrent_limits", v)
    _WAKE.set()
    return True


def _save():
    store.HOME.mkdir(parents=True, exist_ok=True)
    tmp = _queue.with_suffix(".tmp")
    tmp.write_text(json.dumps(_jobs), encoding="utf8")
    tmp.replace(_queue)


def _load():
    global _jobs
    if _jobs is None:
        try:
            saved = json.loads(_queue.read_text(encoding="utf8")) if _queue.exists() else {}
            if not isinstance(saved, dict):
                raise ValueError
            for key, j in saved.items():
                if (not re.fullmatch("[0-9a-f]{24}",key) or not isinstance(j,dict) or j.get("id") != key
                        or not isinstance(j.get("files"),builtins.list) or not isinstance(j.get("published"),dict)
                        or not isinstance(j.get("hashes"),dict) or not j["hashes"]
                        or not isinstance(j.get("selected"),builtins.list)
                        or not all(type(i) is int and 1 <= i <= len(j["files"]) for i in j["selected"])
                        or not all(isinstance(j.get(k),str) for k in ("state","folder","magnet","name","error"))
                        or not all(type(j.get(k)) in (float,int) for k in ("size","completed","uploaded","shared","at"))):
                    raise ValueError
            _jobs = saved
        except (ValueError, RecursionError):  # damaged: keep it, start again
            os.replace(_queue, _queue.with_name(f"torrents-damaged-{time.time_ns()}.json"))
            _jobs = {}
        for j in _jobs.values():
            if j["state"] in ("running", "metadata", "sharing"):
                j["state"] = "waiting"


def _work(j):
    _require(re.fullmatch("[0-9a-f]{24}", j["id"]))
    base = Path(j["folder"])
    _require(base.is_absolute() and base.resolve() == base)
    work = base / (".lanes-" + j["id"])
    _require(not work.is_junction() and not work.is_symlink())
    return work


def _safe(base, path):
    _require(not base.is_symlink() and not base.is_junction())
    p = base
    for part in path.split("/"):
        _name(part.encode())
        p /= part
        _require(not p.is_symlink() and not p.is_junction())
    return p


def _read(path):
    with path.open("rb") as f:
        return f.read(MAX+1)


def _disk(e):
    return FULL if e.errno == 28 or getattr(e, "winerror", 0) == 112 else EXISTS if isinstance(e, FileExistsError) else FOLDER


def add(source, folder):
    """A magnet link, or a .torrent file's path. {id, error}. A file can be looked into before the user agreed to anything."""
    try:
        source = str(source).strip()
        if source.lower().startswith("magnet:"):
            hashes, magnet, name = _magnet(source)
            data, rows = None, []
            if store.get("torrent_agreed") is not True:
                raise Problem(PRIVACY)
        else:
            path = Path(source)
            if path.suffix.lower() != ".torrent" or not path.is_file():
                raise Problem("Paste a magnet link, or choose a .torrent file.")
            data = _read(path)
            hashes, rows = _torrent(data)
            magnet, name = "", rows[0]["path"].split("/")[0]
        dest = Path(folder or "").resolve(strict=True)
        if not folder or not dest.is_dir():
            raise Problem(FOLDER)
        with _LOCK:
            _load()
            twin = next((j for j in _jobs.values() if any(j["hashes"].get(k) == h for k, h in hashes.items()) and j["state"] != "done"), None)
            if twin:
                return dict(id=twin["id"], error="" if twin["state"] == "choose" else "That torrent is already in your list.")
            key = secrets.token_hex(12)
            job = dict(id=key, name=name or "Torrent", hashes=hashes, folder=str(dest), magnet=magnet, files=rows, selected=[], at=time.time(),
                       state="waiting" if magnet else "choose", error="", completed=0, uploaded=0, shared=0, published={}, size=0)
            work = _work(job)
            work.mkdir()
            subprocess.run(["attrib", "+h", str(work)], creationflags=dltools.NOWIN, timeout=10)
            if data:
                (work / "source.torrent").write_bytes(data)
            _jobs[key] = job
            _save()
            if magnet:
                start()
            return dict(id=key, error="")
    except Problem as e:
        msg = str(e)
    except (OSError, subprocess.SubprocessError) as e:
        msg = _disk(e) if isinstance(e, OSError) else FOLDER
    except (ValueError, TypeError, KeyError, OverflowError):
        msg = BAD
    return dict(id="", error=msg)


def list():
    """What the page shows, newest first."""
    with _LOCK:
        _load()
        out = []
        for j in _jobs.values():
            now = _live.get(j["id"], {})
            out.append({k: j[k] for k in ("id", "name", "state", "error", "folder", "completed", "size", "uploaded")}
                       | dict(files=len(j["selected"]) or len(j["files"]), at=j["at"], here=bool(j["published"]), down=now.get("down", 0), up=now.get("up", 0),
                              people=now.get("people", 0), cells=now.get("cells", ""), checking=now.get("checking", False)))
        return sorted(out, key=lambda j: -j["at"])


def files(id):
    with _LOCK:
        _load()
        j = _jobs.get(id)
        return dict(files=[dict(f, on=f["index"] in j["selected"]) for f in j["files"]], folder=j["folder"], free=room(j["folder"])) if j else dict(files=[], folder="", free=0)


def room(folder):
    try:
        return shutil.disk_usage(folder).free
    except OSError:
        return 0


def _selected(j):
    return [j["files"][i-1] for i in j["selected"]]


def _targets(j):
    for f in _selected(j):
        if os.path.lexists(_safe(Path(j["folder"]), f["path"])) and f["path"] not in j["published"]:
            raise Problem(EXISTS)


def choose(id, indexes, folder=""):
    with _LOCK:
        _load()
        j = _jobs.get(id)
        if not j or j["state"] != "choose":
            return GONE
        if store.get("torrent_agreed") is not True:
            return PRIVACY
        if not isinstance(indexes, builtins.list) or any(type(i) != int or not 1 <= i <= len(j["files"]) for i in indexes):
            return "Choose at least one file."
        size = sum(j["files"][i-1]["size"] for i in set(indexes))
        if not size:
            return "Choose at least one file."
        was = dict(j)
        try:
            if folder and Path(folder).resolve(strict=True) != Path(j["folder"]):
                old, new = _work(j), Path(folder).resolve(strict=True)
                j["folder"] = str(new)
                shutil.move(old, _work(j))
            j["selected"] = sorted(set(indexes))
            _targets(j)
            if shutil.disk_usage(j["folder"]).free < size + (100 << 20):
                raise Problem(f"There isn't enough room on {Path(j['folder']).drive} for these files.")
        except (Problem, OSError) as e:
            if j["folder"] != was["folder"] and not _work(j).exists():
                j["folder"] = was["folder"]
            j["selected"] = []
            return str(e) if isinstance(e, Problem) else _disk(e)
        j.update(state="waiting", size=size, error="")
        _save()
        start()
        return ""


def _detach(j):
    if j["id"] in _live:
        _live.pop(j["id"])
        _helper.call("drop", key=j["id"])


def _change(id, allowed, state):
    with _LOCK:
        _load()
        j = _jobs.get(id)
        if not j or j["state"] not in allowed:
            return GONE
        try:
            _detach(j)
        except Problem:
            _lost()
            return STOPPED
        j.update(state=state, error="")
        _save()
        start()
        return ""


def pause(id):
    return _change(id, ("waiting", "running", "metadata"), "paused")


def resume(id):
    return _change(id, ("paused", "failed"), "waiting")


def finish(id):
    """Stop sharing. The files stay where they are."""
    with _LOCK:
        j = _jobs.get(id) if _jobs else None
        if not j or not j["published"] or len(j["published"]) < len(j["selected"]):
            return GONE
    why = _change(id, ("sharing", "waiting", "paused"), "done")
    if not why:
        _tidy(j)
    return why


def _tidy(j):
    """The hidden folder holds only leftovers by now: unticked files' edges, the torrent and its progress."""
    try:
        shutil.rmtree(_work(j))
    except (Problem, OSError):
        pass


def _identity(p):
    s = p.stat()
    return [s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns]


def _same(j):
    """Whether the finished files are still as they were put there."""
    try:
        return all(_identity(_safe(Path(j["folder"]), n)) == i for n, i in j["published"].items())
    except (Problem, OSError):
        return False


def remove(id, with_files=False):
    """Off the list. Files that are finished stay unless with_files; those, and anything unfinished, go to the Recycle Bin."""
    with _LOCK:
        _load()
        j = _jobs.get(id)
        if not j:
            return GONE
        try:
            _detach(j)
        except Problem:
            _lost()
        try:
            if j["state"] != "done":
                j["state"] = "paused"
            if with_files:
                for name, identity in j["published"].copy().items():
                    p = _safe(Path(j["folder"]), name)
                    if p.exists():
                        if _identity(p) != identity:
                            return "A file has changed since, so Lanes left it in place."
                        why = tobin.move(p)
                        if why:
                            return why
                    del j["published"][name]
            work = _work(j)
            if work.exists():
                if j["completed"] and not j["published"] and (work / "data").exists():
                    why = tobin.move(work)
                    if why:
                        return why
                else:
                    _tidy(j)
            del _jobs[id]
            _save()
            _WAKE.set()
            return ""
        except (Problem, OSError):
            return "Close the files and try again."


def where(id):
    """The finished file, or the folder they are in, to show in File Explorer. "" when there is nothing yet."""
    with _LOCK:
        _load()
        j = _jobs.get(id)
        if not j or not j["published"]:
            return ""
        p = Path(j["folder"]) / next(iter(j["published"])).split("/")[0]
        return str(p) if p.exists() else ""


def _checked(j):
    """Read the torrent again each time: its hash must still be the one the user chose from."""
    try:
        hashes, rows = _torrent(_read(_safe(_work(j), "source.torrent")))
    except (OSError, TypeError, ValueError, KeyError):
        raise Problem(BAD) from None
    _require(all(hashes.get(k) == v for k, v in j["hashes"].items()) and (not j["files"] or rows == j["files"]))
    return rows


def _submit(j, v):
    work = _work(j)
    work.mkdir(exist_ok=True)
    for name in ("source.torrent", "progress", "progress.tmp"):
        path = _safe(work, name)
        _require(not path.exists() or path.is_file() and path.stat().st_nlink == 1)
    both = dict(key=j["id"], folder=str(_safe(work, "data")), progress=str(work / "progress"), peers=v["connections"])
    if not j["files"]:
        _helper.call("add", magnet=j["magnet"], **both)
        j["state"] = "metadata"
    else:
        _checked(j)
        whole = len(j["published"]) == len(j["selected"])
        if whole and not _same(j):
            j["state"] = "done"
            return
        _targets(j)
        _safe(work, "data").mkdir(exist_ok=True)
        for f in _selected(j):
            p = _safe(work / "data", f["path"])
            _require(not p.exists() or (p.is_file() and p.stat().st_nlink == 1))
        _helper.call("add", magnet=j["magnet"], source=str(work / "source.torrent"), files={f["path"]: f["size"] for f in _selected(j)},
                     placed={n: str(_safe(Path(j["folder"]), n)) for n in j["published"]} if whole else None, **both)
        j["state"] = "sharing" if whole else "running"
    _live[j["id"]] = {"given": 0, "at": time.monotonic(), "looked": time.monotonic()}


def _place(j):
    """Complete: move the files to where the user wants them. They can be opened from now on, also while they are shared."""
    _targets(j)
    _helper.call("place", key=j["id"], to={f["path"]: str(_safe(Path(j["folder"]), f["path"])) for f in _selected(j)})
    for f in _selected(j):
        p = _safe(Path(j["folder"]), f["path"])
        _require(p.is_file() and p.stat().st_nlink == 1 and p.stat().st_size == f["size"])
        try:
            Path(str(p)+":Zone.Identifier").write_text("[ZoneTransfer]\nZoneId=3\n", encoding="ascii")  # Windows warns as for any download
        except OSError:
            pass  # a drive without such marks
    j["published"] = {f["path"]: _identity(_safe(Path(j["folder"]), f["path"])) for f in _selected(j)}


def _poll(j, now, v):
    if (not isinstance(now,dict) or not isinstance(now.get("error"),str)
            or any(type(now.get(k)) is not bool for k in ("full","finished","checking"))
            or type(now.get("info",False)) is not bool
            or any(type(now.get(k)) is not int or not 0 <= now[k] < 2**63
                   for k in ("size","given","down","up","people","done"))
            or not isinstance(now.get("cells"),str) or not re.fullmatch("[012]{0,216}",now["cells"])):
        raise Lost(STOPPED)
    if now["done"] < now["size"]:
        now["finished"] = False
    live = _live[j["id"]]
    t = time.monotonic()
    if j["state"] == "metadata":
        if now.get("info"):
            _helper.call("meta", key=j["id"], to=str(_safe(_work(j), "source.torrent")))
            rows = _checked(j)
            _detach(j)
            j.update(files=rows, name=rows[0]["path"].split("/")[0], state="choose")
            return
    else:
        j["uploaded"] += max(0, now["given"] - live["given"])
        if now["error"]:
            if j["state"] == "sharing":  # the file was moved or is locked: nothing is lost
                _end(j)
                return
            raise Problem(FULL if now["full"] else FOLDER)
        if j["state"] == "running":
            if not now["checking"]:
                j["completed"] = now["done"]
            if now["finished"]:
                _place(j)
                j.update(state="sharing", completed=j["size"])
                _save()
        if j["state"] == "sharing":
            j["shared"] += t - live["at"]
            if t - live["looked"] > 5:
                live["looked"] = t
                if not _same(j):
                    _end(j)
                    return
            if j["uploaded"] >= j["size"]*v["ratio"] or j["shared"] >= SHARE_HOURS*3600:
                _end(j)
                return
    live.update(now, at=t)


def _end(j):
    _detach(j)
    j["state"] = "done"
    _tidy(j)


def _close():
    global _helper, _told
    if _helper:
        _helper.close()
    _helper = _told = None


@contextlib.contextmanager
def reroute():
    """End the old session before publishing a new choice. Don't restart in between."""
    with _LOCK:
        if _helper:
            _close()
            for key in _live:
                _jobs[key]["state"] = "waiting"
            _live.clear()
        yield


def _lost():
    """The engine is gone. What was running can be tried again; shared files simply wait."""
    for key in _live:
        j = _jobs[key]
        j.update(state="waiting" if j["published"] else "failed", error="" if j["published"] else STOPPED)
    _live.clear()
    _close()
    _save()


def _round():
    global _helper, _told, _road
    v, prefs = limits(), fetch.prefs()
    try:
        way, stuck = ROAD[0](), ""
    except Exception as e:  # nothing goes out directly because a proxy's password can't be read
        way, stuck = None, str(e) if isinstance(e, Problem) and str(e) else "Check the torrent proxy."
    game = prefs["game"] if fetch.busy[0]() else "off"
    down = min((x for x in (v["download"], prefs["limit"], 1 if game == "slow" else 0) if x), default=0)
    up = min((x for x in (v["upload"], .1 if game == "slow" else 0) if x), default=0)
    room = 0 if game == "pause" or store.get("torrent_agreed") is not True else v["at_once"]
    slots = lambda: sum(_jobs[k]["state"] != "sharing" for k in _live)  # sharing takes no download's place
    if _helper and (not room or stuck or way != _road):  # another way: the engine starts again, so no old connection stays
        for key in tuple(_live):
            _detach(_jobs[key])
            _jobs[key]["state"] = "waiting"
        _close()
    if stuck and room:
        for j in _jobs.values():
            if j["state"] == "waiting":
                j.update(state="failed", error=stuck)
    if _live:
        said = _helper.call("state")
        if not isinstance(said, dict) or said.keys() != _live.keys():
            raise Lost(STOPPED)
        for key in tuple(_live):
            j = _jobs[key]
            try:
                _poll(j, said[key], v)
            except Lost:
                raise
            except (Problem, OSError) as e:
                _detach(j)
                j.update(state="failed", error=str(e) if isinstance(e, Problem) else _disk(e))
    for j in sorted(_jobs.values(), key=lambda j: j["at"]):
        whole = j["published"] and len(j["published"]) == len(j["selected"])
        if j["state"] != "waiting" or not room or (slots() >= room and not whole):
            continue
        try:
            if not _helper:
                _helper = Helper()
                try:
                    _helper.call("road", **(way or {}))
                except Exception:
                    _close()  # never reuse an engine whose route wasn't accepted
                    raise
                _road = way
            _submit(j, v)
        except Lost:
            j.update(state="failed", error=STOPPED)
            raise
        except (Problem, OSError) as e:
            j.update(state="failed", error=str(e) if isinstance(e, Problem) else _disk(e))
    if not _live:
        _close()
    elif _told != (down, up, v["connections"], len(_live)):
        _helper.call("limits", down=int(down*1000000), up=int(up*1000000), peers=v["connections"])
        _told = down, up, v["connections"], len(_live)


def _loop():
    global _thread
    kept = 0
    while True:
        with _LOCK:
            if _thread is not threading.current_thread():
                return
            before = _progress()
            try:
                _round()
            except Exception:
                alone = not _live
                _lost()
                if alone:
                    for j in _jobs.values():
                        if j["state"] == "waiting":
                            j.update(state="failed", error=STOPPED)
            after = _progress()
            if [x[0] for x in before] != [x[0] for x in after] or (before != after and time.monotonic() - kept > 15):
                _save()
                kept = time.monotonic()
            if not _live and not any(j["state"] == "waiting" for j in _jobs.values()):
                _thread = None
                return
        _WAKE.wait(1)
        _WAKE.clear()


def _progress():
    return [(j["state"], j["completed"], j["uploaded"], int(j["shared"])) for j in _jobs.values()]


def start():
    global _thread
    with _LOCK:
        _load()
        if _thread is None and any(j["state"] == "waiting" for j in _jobs.values()):
            _thread = threading.Thread(target=_loop, daemon=True, name="torrents")
            _thread.start()
        else:
            _WAKE.set()


def stop():
    global _thread
    with _LOCK:
        _thread = None
        _WAKE.set()
        for key in _live:
            _jobs[key]["state"] = "waiting"
        _live.clear()
        _close()
        if _jobs is not None:
            _save()


atexit.register(stop)
