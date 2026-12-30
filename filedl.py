"""Ordinary file downloads: several connections at once, a speed limit, and carrying on where it stopped.

Runs inside a download's own process (fetch.worker_main). The file is fetched in pieces, taken in order, into one part
file; a note beside it says how far each piece got. A later run carries on only when the site can send parts of a file
and says it is still the same file. Redirects are checked like the link itself."""
import collections, email.utils, hashlib, json, mimetypes, os, re, shutil, threading, time, urllib.error, urllib.request, zlib
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, unquote, urldefrag, urljoin, urlsplit, urlunsplit

PIECE = 8 << 20
LINKS = 4  # connections for one file
MAX_SIZE = (1 << 63) - 1
NOTE_LIMIT = 32 << 10
AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Lanes"
PAGES = {"text/html", "application/xhtml+xml", "application/vnd.apple.mpegurl", "application/x-mpegurl", "audio/mpegurl", "audio/x-mpegurl", "application/dash+xml"}
RESERVED = re.compile(r"(?i)^(con|prn|aux|nul|com\d|lpt\d)(\..*)?$")


class Changed(Exception):
    def __str__(self):
        return "The site sent a different file or an unexpected download response. Try again."


class RecoveryBlocked(Exception):
    def __str__(self):
        return "This link can't safely resume the saved bytes. Try a new link or start a fresh copy."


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
        newurl = urldefrag(fetch.check_url(newurl))[0]
        if req.has_header("If-range"):
            raise Changed()
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _quoted(url):
    """The address as it is sent, with a site's stray characters escaped."""
    s = urlsplit(url)
    host = s.netloc if s.netloc.isascii() else s.netloc.encode("idna").decode()
    return urlunsplit((s.scheme, host, quote(s.path, "/%:@!$&'()*+,;=~"), quote(s.query, "/%:@!$&'()*+,;=~?[]"), ""))


def _open(url, span=None, same=None):
    h = {"User-Agent": AGENT, "Accept": "*/*", "Accept-Encoding": "identity"}
    if span:
        h["Range"] = f"bytes={span[0]}-{span[1]}"
    if same:
        h["If-Range"] = same
    return urllib.request.build_opener(_Redirects).open(urllib.request.Request(_quoted(url), headers=h), timeout=25)


def clean(name):
    """A safe Windows file name from whatever a site sent."""
    n = re.split(r"[\\/]", str(name or ""))[-1]
    n = re.sub(r'[\x00-\x1f\x7f<>:"|?*\u200e\u200f\u202a-\u202e\u2066-\u2069]', "", n).strip(" .")
    stem, dot, ext = n.rpartition(".")
    if dot and len(ext) <= 12:
        n = stem[:150].rstrip(" .") + "." + ext
    n = n[:170].strip(" .")
    return "_" + n if RESERVED.match(n) else n or "download"


def _header(headers, name):
    values = headers.get_all(name, [])
    if len(set(values)) > 1:
        raise Changed()
    return values[0].strip() if values else None


def _number(text):
    if not re.fullmatch(r"[0-9]{1,19}", text) or int(text) > MAX_SIZE:
        raise Changed()
    return int(text)


def _length(headers):
    size, transfer = _header(headers, "Content-Length"), headers.get("Transfer-Encoding")
    # http.client reads "chunked " (with a trailing space) as an ordinary body, framing and all.
    if (transfer is not None and (transfer.lower() != "chunked" or size is not None)
            or headers.get_content_type() == "multipart/byteranges"):
        raise Changed()
    return _number(size) if size is not None else None


def _version(headers):
    """What tells one version of a file from the next: a strong ETag, else a settled Last-Modified. "" for neither."""
    tag = _header(headers, "ETag") or ""
    if re.fullmatch(r'"[\x21\x23-\x7e\x80-\xff]{0,1024}"', tag):
        return tag
    when = _header(headers, "Last-Modified") or ""
    try:  # a date this fresh could still be followed by another change in the same second
        age = email.utils.parsedate_to_datetime(_header(headers, "Date") or "") - email.utils.parsedate_to_datetime(when)
        return when if age.total_seconds() >= 60 else ""
    except (TypeError, ValueError):
        return ""


def _span(headers):
    """(first, last, total) of a 206 answer, with None for a total it doesn't say. () when there is none."""
    m = re.fullmatch(r"bytes +([0-9]{1,19})-([0-9]{1,19})/([0-9]{1,19}|\*)", _header(headers, "Content-Range") or "", re.I)
    return tuple(None if g == "*" else int(g) for g in m.groups()) if m else ()


def _marks(headers):
    """Everything a site says about the version, however weak."""
    return [_header(headers, name) for name in ("ETag", "Last-Modified")]


def _same(headers, version, marks):
    """Whether a piece is from the version asked for. A server may leave the date out of a 206, but not the ETag."""
    if version.startswith('"'):
        return _version(headers) == version
    if version:
        return _marks(headers)[1] in (None, version)
    # Too weak to resume on another day, but a difference still shows that the file changed under us.
    return all(None in pair or pair[0] == pair[1] for pair in zip(marks, _marks(headers)))


def _page(headers):
    return headers.get_content_type() in PAGES and headers.get_content_disposition() != "attachment"


def sniff(url):
    """Inspect the representation served by the final address."""
    try:
        r = _open(url, (0, 0))
    except urllib.error.HTTPError as e:
        if e.code != 416:  # an empty file has no first byte
            raise
        e.close()
        r = _open(url)
    with r:
        h = r.headers
        page = _page(h)
        total, ranges, version = None, False, ""
        if not page:
            length, version = _length(h), _version(h)
            if r.status == 206:  # an odd answer only means it has to come whole
                span = _span(h)
                ranges = bool(span and span[:2] == (0, 0) and 0 < (span[2] or 0) <= MAX_SIZE and length in (None, 1))
                total = span[2] if ranges else None
            elif r.status == 200:
                total = length
        kind = h.get_content_type() if h.get("Content-Type") else ""
        name = h.get_filename() or unquote(urlsplit(r.url).path.rsplit("/", 1)[-1]) or unquote(urlsplit(url).path.rsplit("/", 1)[-1])
        name = clean(name)
        if "." not in name:
            name += mimetypes.guess_extension(kind) or ""
        return {"url": r.url, "name": name, "total": total, "ranges": ranges, "same": version, "marks": [] if page else _marks(h),
                "type": kind, "page": page}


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


def _part_size(part):
    try:
        return part.stat().st_size
    except FileNotFoundError:
        return 0


def _pieces(total):
    piece = max(PIECE, total // 400 + 1)
    return piece, [min(piece, total - a) for a in range(0, total, piece)]


def _source(info):
    # Validators are scoped to a resource. Never store signed URLs in a checkpoint.
    return hashlib.sha256(info["url"].encode("utf-8")).hexdigest()


def _checkpoint(info, work, size, piece, want):
    if not (info["ranges"] and info["same"]) or info["page"] or size > info["total"]:
        return None
    try:
        with (work / "data.json").open("rb") as f:
            raw = f.read(NOTE_LIMIT + 1)
        if len(raw) > NOTE_LIMIT:
            return None
        old = json.loads(raw)
        got = old["got"]
        if (old["same"] == info["same"] and old["total"] == info["total"] and old["piece"] == piece
                and isinstance(got, list) and len(got) == len(want)
                and all(type(g) is int and 0 <= g <= w for g, w in zip(got, want))
                and max((k * piece + g for k, g in enumerate(got) if g), default=0) <= size):
            crc = old.get("crc")  # notes from before 1.92 have none
            trusted = (isinstance(crc, list) and len(crc) == len(want)
                       and all(type(c) is int and 0 <= c <= 0xffffffff for c in crc))
            return got, crc if trusted else None, trusted and old.get("source") == _source(info)
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return None
    return None


def continues(url, work):
    """Check a replacement link against the same checkpoint validation as the transfer."""
    work = Path(work)
    size = _part_size(work / "data.part")
    if not size:
        return None
    info = sniff(url)
    return bool(info["total"] and _checkpoint(info, work, size, *_pieces(info["total"])) is not None)


def _checked(part, piece, got, crc, tell):
    """[(bytes, checksum)] for each piece as it is on the drive now. A piece that was damaged since counts as nothing."""
    out, read = [], 0
    with part.open("rb") as f:
        for k, left in enumerate(got):
            f.seek(k * piece)
            sum_ = 0
            while left and (b := f.read(min(left, 1 << 20))):
                sum_, left, read = zlib.crc32(b, sum_), left - len(b), read + len(b)
                tell(read)
            out.append((0, 0) if left or crc and crc[k] != sum_ else (got[k], sum_))
    return out


def _held(part):
    """Bytes of the drive the part file already has, gaps included."""
    import ctypes
    from ctypes import wintypes
    size = ctypes.windll.kernel32.GetCompressedFileSizeW
    size.argtypes, size.restype = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)], wintypes.DWORD
    high = wintypes.DWORD()
    low = size(str(part), ctypes.byref(high))
    return 0 if low == 0xFFFFFFFF and not high.value else high.value << 32 | low


def _room(work, need):
    if need > shutil.disk_usage(work).free:
        raise OSError(28, "No space left on the drive")


def _write(file, data):
    if file.write(data) != len(data):
        raise OSError(28, "No space left on the drive")


def run(url, work, say, pace):
    """Fetch url into work. Returns (part file, name)."""
    work = Path(work)
    part, note = work / "data.part", work / "data.json"
    size = _part_size(part)
    try:
        i = sniff(url)
    except Changed:
        if size:
            raise RecoveryBlocked() from None
        raise
    total = i["total"]
    resume = bool(i["ranges"] and i["same"])
    piece, want = _pieces(total or 0)
    saved = _checkpoint(i, work, size, piece, want) if size else None
    if i["page"]:
        raise ValueError("The site sent a web page instead of the file. The link may have run out.")
    # No note: the site never could carry on, so these bytes were never of use.
    if size and saved is None and note.exists():
        raise RecoveryBlocked()
    say(title=i["name"], resume=resume)
    seen, last = collections.deque(maxlen=8), [0.0]

    def tell(got):
        now = time.monotonic()
        if now - last[0] < 0.5:
            return
        last[0] = now
        seen.append((now, got))
        speed = (got - seen[0][1]) / (now - seen[0][0]) if len(seen) > 1 else None
        say(pct=round(min(99.0, got / total * 100), 1) if total else None, speed=speed, eta=(total - got) / speed if total and speed else None, size=total or got)

    def whole():
        """The file as one answer on one connection."""
        note.unlink(missing_ok=True)
        part.open("wb").close()  # what is no use mustn't take up the room
        _room(work, total or 1)
        with _open(i["url"]) as r:
            length = _length(r.headers)
            if r.status != 200 or _page(r.headers) or None not in (length, total) and length != total:
                raise Changed()
            size, count = length if total is None else total, 0
            with part.open("wb", buffering=0) as f:
                while b := r.read1(1 << 17):
                    if size is None:
                        _room(work, len(b))
                    elif count + len(b) > size:
                        raise Changed()
                    _write(f, b)
                    count += len(b)
                    pace.take(len(b))
                    tell(count)
        if size is not None and count != size:
            raise ConnectionError("connection closed early")
        return str(part), i["name"]

    if not resume:  # Without a validator, even concurrent responses can describe different files.
        return whole()

    def validate(r, a, end):
        _header(r.headers, "Content-Type")  # said twice, it could hide a multipart answer
        span = _span(r.headers)
        if (r.status != 206 or r.url not in (i["url"], _quoted(i["url"])) or span[:2] != (a, end) or span[2] not in (None, total)
                or _length(r.headers) not in (None, end - a + 1) or not _same(r.headers, i["same"], i["marks"]) or _page(r.headers)):
            raise Changed()

    fresh = saved is None
    if fresh:
        note.unlink(missing_ok=True)
        part.open("wb").close()  # what is no use mustn't take up the room
        _room(work, total)
        mark = [(0, 0)] * len(want)
    else:
        _room(work, total - _held(part))
        counts, checksums, trusted = saved
        mark = _checked(part, piece, counts, checksums, tell)
        if not trusted:
            # A different link can reuse the same ETag and length. Compare every retained byte
            # before writing anything. This also checks old notes that predate piece checksums.
            try:
                with part.open("rb") as f:
                    for k, (n, _) in enumerate(mark):
                        if not n:
                            continue
                        a = k * piece
                        end = a + n - 1
                        f.seek(a)
                        with _open(i["url"], (a, end), i["same"]) as r:
                            validate(r, a, end)
                            while n:
                                b = r.read1(min(1 << 17, n))
                                if not b or b != f.read(len(b)):
                                    raise RecoveryBlocked()
                                n -= len(b)
                                pace.take(len(b))
            except Changed:
                raise RecoveryBlocked() from None
            except urllib.error.HTTPError as e:
                if e.code != 416:
                    raise
                e.close()
                raise RecoveryBlocked() from None
        seen.clear()  # reading the drive says nothing about the connection
    got = [n for n, _ in mark]
    lock, halt, taken, bad = threading.Lock(), threading.Event(), [False] * len(want), [None]
    alive = [min(LINKS, len(want))]

    def one(k):
        a, end = k * piece + got[k], k * piece + want[k] - 1
        with _open(i["url"], (a, end), i["same"]) as r, part.open("r+b", buffering=0) as f:
            validate(r, a, end)
            f.seek(a)
            while got[k] < want[k] and not halt.is_set():
                b = r.read1(min(1 << 17, want[k] - got[k]))
                if not b:
                    raise ConnectionError("connection closed early")
                _write(f, b)
                got[k] += len(b)
                mark[k] = got[k], zlib.crc32(b, mark[k][1])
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
                if isinstance(e, urllib.error.HTTPError):
                    e.close()
                if code == 416:
                    e = Changed()
                if not isinstance(bad[0], Changed):  # what the others meet after it says less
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
        now = list(mark)  # first what is known, then the data onto the drive, then the note: it never claims too much
        with open(part, "r+b") as f:
            os.fsync(f.fileno())
        tmp = note.with_suffix(".new")
        tmp.unlink(missing_ok=True)  # never write through a link left in its place
        with tmp.open("x", encoding="utf-8") as f:
            json.dump({"source": _source(i), "same": i["same"], "total": total, "piece": piece, "got": [n for n, _ in now], "crc": [c for _, c in now]}, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, note)

    if fresh and resume:
        save()  # Record the identity before any bytes can reach the part file.
    threads = [threading.Thread(target=pull, daemon=True) for _ in range(alive[0])]
    kept = time.monotonic()
    try:
        for t in threads:
            t.start()
        while any(t.is_alive() for t in threads):
            time.sleep(0.05)
            tell(sum(got))
            if resume and time.monotonic() - kept > 2:
                save()
                kept = time.monotonic()
        if resume:
            save()
    finally:
        if any(t.is_alive() for t in threads):
            halt.set()
            pace.set(0)
            for t in threads:
                if t.ident:
                    t.join(5)  # a site that keeps a connection waiting mustn't hold up the reason
    if got != want:
        if isinstance(bad[0], Changed):
            if not resume or fresh and not any(got):  # it can't really send parts, or they can't be trusted to match
                return whole()
            raise RecoveryBlocked() from None  # trying again would only meet the same answer
        raise bad[0] or ConnectionError("connection closed early")
    return str(part), i["name"]
