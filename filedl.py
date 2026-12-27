"""Ordinary file downloads: several connections at once, a speed limit, and carrying on where it stopped.

Runs inside a download's own process (fetch.worker_main). The file is fetched in pieces, taken in order, into one part
file; a note beside it says how far each piece got. A later run carries on only when the site can send parts of a file
and says it is still the same file. Redirects are checked like the link itself."""
import collections, json, mimetypes, os, re, shutil, threading, time, urllib.error, urllib.request
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, unquote, urldefrag, urljoin, urlsplit, urlunsplit

PIECE = 8 << 20
LINKS = 4  # connections for one file
AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Lanes"
PAGES = {"text/html", "application/xhtml+xml", "application/vnd.apple.mpegurl", "application/x-mpegurl", "audio/mpegurl", "audio/x-mpegurl", "application/dash+xml"}
RESERVED = re.compile(r"(?i)^(con|prn|aux|nul|com\d|lpt\d)(\..*)?$")


class Changed(Exception):
    def __str__(self):
        return "The file on the site changed while it was downloading. Try again."


class Pace:
    """A speed limit shared by every connection in this process. rate: bytes a second, 0 for none."""
    def __init__(self, rate=0):
        self.rate, self._at, self._turn, self._lock = rate, 0.0, 0, threading.Lock()

    def set(self, rate):
        with self._lock:
            self.rate, self._at = max(0, rate), 0.0
            self._turn += 1

    def take(self, n):
        with self._lock:
            if not self.rate:
                return
            turn = self._turn
            self._at = until = max(self._at, time.monotonic()) + n / self.rate
        while turn == self._turn and (left := until - time.monotonic()) > 0:  # a changed limit counts at once
            time.sleep(min(0.2, left))


class _Redirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        import fetch
        fetch.check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url, span=None, same=None):
    h = {"User-Agent": AGENT, "Accept": "*/*", "Accept-Encoding": "identity"}
    if span:
        h["Range"] = f"bytes={span[0]}-{span[1]}"
    if same:
        h["If-Range"] = same
    s = urlsplit(url)
    host = s.netloc if s.netloc.isascii() else s.netloc.encode("idna").decode()
    url = urlunsplit((s.scheme, host, quote(s.path, "/%:@!$&'()*+,;=~"), quote(s.query, "/%:@!$&'()*+,;=~?[]"), ""))
    return urllib.request.build_opener(_Redirects).open(urllib.request.Request(url, headers=h), timeout=25)


def clean(name):
    """A safe Windows file name from whatever a site sent."""
    n = re.split(r"[\\/]", str(name or ""))[-1]
    n = re.sub(r'[\x00-\x1f\x7f<>:"|?*\u200e\u200f\u202a-\u202e\u2066-\u2069]', "", n).strip(" .")
    stem, dot, ext = n.rpartition(".")
    if dot and len(ext) <= 12:
        n = stem[:150].rstrip(" .") + "." + ext
    n = n[:170].strip(" .")
    return "_" + n if RESERVED.match(n) else n or "download"


def sniff(url):
    """What a link points to: {url, name, total, ranges, same, type, page}. page: a web page or a video playlist."""
    try:
        r = _open(url, (0, 0))
    except urllib.error.HTTPError as e:
        if e.code != 416:  # an empty file has no first byte
            raise
        r = _open(url)
    with r:
        h, m = r.headers, re.fullmatch(r"bytes 0-0/(\d+)", (r.headers.get("Content-Range") or "").strip())
        ranges = r.status == 206 and bool(m)
        size = h.get("Content-Length") or ""
        etag, kind = h.get("ETag") or "", h.get_content_type() if h.get("Content-Type") else ""
        name = h.get_filename() or unquote(urlsplit(r.url).path.rsplit("/", 1)[-1]) or unquote(urlsplit(url).path.rsplit("/", 1)[-1])
        name = clean(name)
        if "." not in name:
            name += mimetypes.guess_extension(kind) or ""
        return {"url": r.url, "name": name, "total": int(m[1]) if ranges else int(size) if r.status == 200 and size.isdigit() else None,
                "ranges": ranges, "same": etag if etag and not etag.startswith("W/") else h.get("Last-Modified") or "", "type": kind,
                "page": kind in PAGES and not (h.get_content_disposition() == "attachment")}


TYPES = {"Pictures": "jpg jpeg png gif webp avif bmp svg tif tiff heic ico psd",
         "Documents": "pdf doc docx xls xlsx ppt pptx odt ods odp rtf txt csv epub mobi md",
         "Archives and apps": "zip 7z rar gz tgz xz bz2 zst tar iso exe msi msix msixbundle appx apk jar whl deb rpm dmg",
         "Video": "mp4 mkv webm mov avi m4v wmv", "Sound": "mp3 m4a flac wav ogg opus aac"}
TYPE = {"." + e: t for t, es in TYPES.items() for e in es.split()}
PAGE_MAX, FILES_MAX = 8 << 20, 300


class _Files(HTMLParser):
    """The addresses a page links to or shows. Nothing on the page is run."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.base, self.title, self.found, self._in = "", "", [], False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self._in = tag == "title"
        if tag == "base" and not self.base:
            self.base = a.get("href") or ""
        for u in (a.get("href") if tag == "a" else None, a.get("src") if tag in ("img", "video", "audio", "source") else None):
            if u:
                self.found.append(u.strip())

    def handle_endtag(self, tag):
        self._in = False

    def handle_data(self, data):
        if self._in and not self.title:
            self.title = " ".join(data.split())[:150]


def page_files(url):
    """The files a web page links to: {url, title, items: [{url, title, type}], total}."""
    import fetch
    with _open(url) as r:
        if r.headers.get_content_type() not in ("text/html", "application/xhtml+xml"):
            raise ValueError("That link is a file, not a page. Use Look up.")
        raw, at = r.read(PAGE_MAX), r.url
        try:
            text = raw.decode(r.headers.get_content_charset() or "utf-8", "replace")
        except LookupError:
            text = raw.decode("utf-8", "replace")
    p = _Files()
    p.feed(text)
    base, out = urljoin(at, p.base), {}
    for u in p.found:
        try:
            u = fetch.check_url(quote(urldefrag(urljoin(base, u))[0], "/%:@!$&'()*+,;=~?[]#"))
        except ValueError:
            continue
        name = clean(unquote(urlsplit(u).path.rsplit("/", 1)[-1]))
        kind = TYPE.get(os.path.splitext(name)[1].lower())
        if kind:
            out.setdefault(u, {"url": u, "title": name, "type": kind})
    return {"url": at, "title": p.title or urlsplit(at).hostname, "items": list(out.values())[:FILES_MAX], "total": len(out)}


def continues(url, work):
    """Whether a new link is to the very file whose part is in work. None when there is no part to lose."""
    try:
        old = json.loads(Path(work, "data.json").read_text(encoding="utf-8"))
        if not any(old["got"]):
            return None
    except (OSError, ValueError, KeyError, TypeError):
        return None
    i = sniff(url)
    return bool(i["ranges"] and i["same"] and i["same"] == old.get("same") and i["total"] == old.get("total"))


def _room(work, need):
    if need > shutil.disk_usage(work).free:
        raise OSError(28, "No space left on the drive")


def run(url, work, say, pace):
    """Fetch url into work. Returns (part file, name)."""
    i = sniff(url)
    if i["page"]:
        raise ValueError("The site sent a web page instead of the file. The link may have run out.")
    part, note = os.path.join(work, "data.part"), os.path.join(work, "data.json")
    resume = bool(i["ranges"] and i["same"])
    say(title=i["name"], resume=resume)
    total, seen, last = i["total"], collections.deque(maxlen=8), [0.0]

    def tell(got):
        now = time.monotonic()
        if now - last[0] < 0.5:
            return
        last[0] = now
        seen.append((now, got))
        speed = (got - seen[0][1]) / (now - seen[0][0]) if len(seen) > 1 else None
        say(pct=round(min(99.0, got / total * 100), 1) if total else None, speed=speed, eta=(total - got) / speed if total and speed else None, size=total or got)

    if not i["ranges"] or not total:  # the site can only send it whole, on one connection
        _room(work, total or 1)
        got = 0
        with _open(i["url"]) as r, open(part, "wb", buffering=0) as f:
            while b := r.read1(1 << 17):
                if total is None:
                    _room(work, len(b))
                f.write(b)
                got += len(b)
                pace.take(len(b))
                tell(got)
        if total is not None and got != total:
            raise ConnectionError("connection closed early")
        return part, i["name"]

    piece = max(PIECE, total // 400 + 1)
    want = [min(piece, total - a) for a in range(0, total, piece)]
    got = [0] * len(want)
    try:
        old = json.loads(Path(note).read_text(encoding="utf-8"))
        if (resume and old["same"] == i["same"] and old["total"] == total and old["piece"] == piece and len(old["got"]) == len(want)
                and all(type(g) is int and 0 <= g <= w for g, w in zip(old["got"], want))
                and os.path.getsize(part) >= max((k * piece + g for k, g in enumerate(old["got"]) if g), default=0)):
            got = old["got"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    if not any(got):
        open(part, "wb").close()
    _room(work, total - sum(got))
    lock, halt, taken, bad = threading.Lock(), threading.Event(), [False] * len(want), [None]
    alive = [min(LINKS, len(want))]

    def one(k):
        a = k * piece + got[k]
        with _open(i["url"], (a, k * piece + want[k] - 1), i["same"]) as r, open(part, "r+b", buffering=0) as f:
            if r.status != 206 or (r.headers.get("Content-Range") or "").strip() not in [f"bytes {a}-{k * piece + want[k] - 1}/{t}" for t in (total, "*")]:
                raise Changed()
            f.seek(a)
            while got[k] < want[k] and not halt.is_set():
                b = r.read1(1 << 17)[:want[k] - got[k]]
                if not b:
                    raise ConnectionError("connection closed early")
                f.write(b)
                got[k] += len(b)
                pace.take(len(b))

    def pull():
        tries = 0
        while not halt.is_set():
            with lock:
                k = next((k for k in range(len(want)) if not taken[k] and got[k] < want[k]), None)
                if k is None:
                    alive[0] -= 1
                    return
                taken[k] = True
            before = got[k]
            try:
                one(k)
                tries = 0
                continue
            except Exception as e:
                code = getattr(e, "code", 0)
                bad[0] = e
                tries = 1 if got[k] > before else tries + 1
                if isinstance(e, (Changed, ValueError)) or getattr(e, "errno", 0) == 28 or code in (401, 403, 404, 410):
                    halt.set()
                    return
                with lock:
                    taken[k] = False
                    if alive[0] > 1 and (code in (429, 503) or tries > 2):  # the site wants fewer connections
                        alive[0] -= 1
                        return
                if tries > 5:
                    halt.set()
                    return
            halt.wait(min(20, 2 ** tries))

    def save():
        now = list(got)  # first what is known, then the data onto the drive, then the note: it never claims too much
        with open(part, "r+b") as f:
            os.fsync(f.fileno())
        tmp = note + ".new"
        Path(tmp).write_text(json.dumps({"same": i["same"], "total": total, "piece": piece, "got": now}), encoding="utf-8")
        os.replace(tmp, note)

    threads = [threading.Thread(target=pull, daemon=True) for _ in range(alive[0])]
    for t in threads:
        t.start()
    saved = time.monotonic()
    while any(t.is_alive() for t in threads):
        time.sleep(0.05)
        tell(sum(got))
        if resume and time.monotonic() - saved > 2:
            save()
            saved = time.monotonic()
    if resume:
        save()
    if got != want:
        raise bad[0] or ConnectionError("connection closed early")
    return part, i["name"]
