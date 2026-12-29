"""Search: find files by name or by the words inside them, in the folders the user picks.

The index is one SQLite file, search.db in Lanes' own folder: names plus the text read from documents, notes, code
and pictures (Windows' own text recognition). It never leaves this PC, and Lanes only reads the files.

A separate low-priority process does the reading (index_main), so a slow or damaged document can't disturb the
window. A file that brings that process down twice is left out. It waits while a game is on.

Not read: hidden and system files, links, folders tools build (node_modules and similar), Riot and anti-cheat, the
keep list. Key files are left out, and files named like passwords are listed by name only.

The idea and the query words (type:, ext:, in:, modified:, size:) follow Kensaku (MIT, github.com/yjid/kensaku);
the code is Lanes' own."""
import ctypes, difflib, email, html, json, os, re, sqlite3, stat, subprocess, sys, threading, time, zipfile
from pathlib import Path

import cleaner, oldoffice, store, tobin, worker

NOWIN = 0x08000000
HIDDEN, SYSTEM, REPARSE = 0x2, 0x4, 0x400
CLOUD = 0x1000 | 0x40000 | 0x400000  # not on this PC: reading it would download it
TEXT_MAX = 300_000      # characters kept per file
FILE_MAX = 100 << 20    # bigger documents are listed by name only
STUCK_S = 45            # one document may take this long
SCAN_PAGES = 40         # pages read from one scanned PDF
READS = 2               # goes up when Lanes learns to read more kinds, so files it knew by name only are read again
PAGE = 60

TYPES = {
    "pdf": "pdf", "doc": "doc docx odt rtf epub txt md markdown pages", "sheet": "xls xlsx ods csv tsv",
    "slides": "ppt pptx odp", "image": "png jpg jpeg bmp tif tiff gif webp heic svg psd",
    "video": "mp4 mkv mov avi webm wmv m4v", "audio": "mp3 wav flac m4a aac ogg opus wma",
    "archive": "zip 7z rar gz tar iso", "app": "exe msi msix lnk", "email": "eml msg",
    "code": "py pyw js mjs ts tsx jsx c h cpp hpp cs java rs go php rb lua sql sh ps1 bat cmd html css scss json xml "
            "yml yaml toml vue swift kt r ipynb"}
TYPES = {k: v.split() for k, v in TYPES.items()}
ALIAS = {"docs": "doc", "document": "doc", "documents": "doc", "images": "image", "picture": "image", "pictures": "image",
         "photo": "image", "photos": "image", "screenshot": "image", "videos": "video", "music": "audio",
         "spreadsheet": "sheet", "excel": "sheet", "word": "doc", "powerpoint": "slides", "mail": "email", "pdfs": "pdf"}
PLAIN = set(TYPES["code"]) | set("txt md markdown log csv tsv ini cfg conf tex srt vtt svg rst org properties".split())
ZIPPED = {"docx": r"word/(document|header\d*|footer\d*|footnotes)\.xml", "pptx": r"ppt/(slides|notesSlides)/[^/]+\.xml",
          "xlsx": r"xl/(sharedStrings|worksheets/[^/]+)\.xml", "odt": r"content\.xml", "ods": r"content\.xml",
          "odp": r"content\.xml", "epub": r".*\.x?html?"}
PICTURES = {"png", "jpg", "jpeg", "bmp", "tif", "tiff"}
SKIP_DIRS = {"node_modules", "venv", "env", "__pycache__", "site-packages", "appdata", "target", "bower_components"}
KEY_EXT = {"pem", "key", "pfx", "p12", "kdbx", "kdb", "ppk", "jks", "keystore", "asc", "gpg", "ovpn", "wallet"}
KEY_NAME = re.compile(r"^(id_(rsa|dsa|ecdsa|ed25519)|\.env.*|credentials.*|.*-keypair\.json)$", re.I)
SECRET_NAME = re.compile(r"passw|passwd|secret|credential|recovery.?(code|key)|seed.?phrase|private.?key", re.I)
CJK = "\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af"


def db_path():
    return store.DB.with_name("search.db")


def _open(write=False):
    p = db_path()
    if not write and not p.exists():
        return None
    p.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(p, timeout=10)
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA synchronous=NORMAL")
    if write:
        c.execute("PRAGMA secure_delete=ON")
        c.executescript("""
CREATE TABLE IF NOT EXISTS files (id INTEGER PRIMARY KEY, path TEXT UNIQUE NOT NULL, name TEXT NOT NULL, ext TEXT NOT NULL,
    size INTEGER NOT NULL, mtime REAL NOT NULL, how TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS files_time ON files (mtime);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS stuck (path TEXT PRIMARY KEY, tries INTEGER NOT NULL);
CREATE VIRTUAL TABLE IF NOT EXISTS body USING fts5(text, tokenize="unicode61 remove_diacritics 2");
CREATE VIRTUAL TABLE IF NOT EXISTS words USING fts5vocab(body, 'row');
INSERT INTO body (body, rank) VALUES ('secure-delete', 1);""")  # words from a folder taken off the list don't linger
    return c


# ---------- folders ----------
def roots():
    return [r for r in (store.get("search_roots") or []) if isinstance(r, str)]


def _known(guid, fallback):
    raw = (ctypes.c_ubyte * 16).from_buffer_copy(bytes.fromhex(guid))
    out = ctypes.c_wchar_p()
    try:
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(raw), 0, None, ctypes.byref(out)) == 0 and out.value:
            try:
                return out.value
            finally:
                ctypes.windll.ole32.CoTaskMemFree(out)
    except (OSError, AttributeError):
        pass
    return str(Path.home() / fallback)


def suggested():
    """Documents, Desktop, Downloads and Pictures, wherever the user moved them."""
    found = [_known("d09ad3fd8f23af46adb46c85480369c7", "Documents"),
             _known("3accbfb42cdb4c42b0297fe99a87c641", "Desktop"),
             _known("90e24d373f126545916439c4925e467b", "Downloads"),
             _known("3081e2331e4e7646835a98395c3bc3bb", "Pictures")]
    return [p for p in dict.fromkeys(found) if os.path.isdir(p)]


def add_root(path):
    """"" when added, else why not."""
    raw = str(path or "").strip()
    if not os.path.isabs(raw) or raw.startswith("\\\\") or not os.path.isdir(raw):
        return "That folder isn't there."
    p, n = os.path.abspath(raw), tobin.norm(raw)
    if len(n) > 2 and n.split("\\")[1] in tobin.TOP_SYSTEM:
        return "Pick a folder with your own files."
    if cleaner._never(p):
        return "Lanes doesn't look inside Riot's folders."
    have = roots()
    if any(tobin.inside(n, tobin.norm(x)) for x in have):
        return "Lanes already searches there."
    store.put("search_roots", [x for x in have if not tobin.inside(tobin.norm(x), n)] + [p])
    return ""


def remove_root(path):
    store.put("search_roots", [x for x in roots() if tobin.norm(x) != tobin.norm(path)])


# ---------- reading text ----------
def _spaced(s):
    """Chinese, Japanese and Korean have no spaces between words: each character becomes a word of its own."""
    return re.sub(f"([{CJK}])", r" \1 ", s)


def _unspaced(s):
    return re.sub(f"(?<=[{CJK}])([\x02\x03]*) +([\x02\x03]*)(?=[{CJK}])", r"\1\2", s)


def _strip(xml):
    xml = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", xml)
    xml = re.sub(r"(?i)</(w:p|a:p|p|div|li|tr|h\d|si|text:p)>|<br\s*/?>", "\n", xml)
    return html.unescape(re.sub(r"<[^>]*>", " ", xml))


def _plain(path, limit=TEXT_MAX * 3):
    with open(path, "rb") as f:
        b = f.read(limit if limit is not None else 100_000_001)
        if limit is None and len(b) > 100_000_000:
            raise ValueError("That document is too big to read.")
    if b[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return b.decode("utf-16", "replace")
    if b"\0" in b[:4096]:
        return ""
    try:
        return b.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        return b.decode("utf-8", "ignore") if e.start > len(b) - 4 else b.decode("cp1252", "replace")


def _zipped(path, pattern):
    out, n = [], 0
    with zipfile.ZipFile(path) as z:
        for i in z.infolist():
            if n >= TEXT_MAX:
                break
            if re.fullmatch(pattern, i.filename):
                with z.open(i) as f:
                    t = _strip(f.read(8 << 20).decode("utf-8", "replace"))  # never more than this, whatever the zip claims
                out.append(t)
                n += len(t)
    return "\n".join(out)


def _pdf(path, ocr=None):
    import logging
    import pypdf
    logging.getLogger("pypdf").setLevel(logging.CRITICAL)
    out, n = [], 0
    r = pypdf.PdfReader(path)
    if r.is_encrypted and not r.decrypt(""):
        return ""
    for i, page in enumerate(r.pages):
        if n >= TEXT_MAX or i >= 600:
            break
        t = page.extract_text() or ""
        out.append(t)
        n += len(t)
    if len("".join("".join(out).split())) < 20 * len(out):  # pages without words: pictures of paper, from a scanner
        if not ocr:
            raise Scan
        for i in range(min(len(out), SCAN_PAGES)):
            if n >= TEXT_MAX or not ocr.go():
                break
            t = ocr.page(path, i)
            out.append(t)
            n += len(t)
    return "\n".join(out)


class Scan(Exception):
    """A scanned PDF, met while reading pictures is switched off."""


def _mail(path):
    from email import policy
    with open(path, "rb") as f:
        m = email.message_from_bytes(f.read(8 << 20), policy=policy.default)
    part = m.get_body(("plain", "html"))
    t = part.get_content() if part else ""
    if part and part.get_content_type() == "text/html":
        t = _strip(t)
    return "\n".join([str(m.get(h) or "") for h in ("subject", "from", "to")] + [t])


OCR_INIT = r"""
$ErrorActionPreference='Stop';$u=[Text.UTF8Encoding]::new($false);[Console]::OutputEncoding=$u;[Console]::InputEncoding=$u
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null=[Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]
$null=[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$null=[Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics,ContentType=WindowsRuntime]
$null=[Windows.Data.Pdf.PdfDocument,Windows.Data.Pdf,ContentType=WindowsRuntime]
$null=[Windows.Storage.Streams.InMemoryRandomAccessStream,Windows.Storage.Streams,ContentType=WindowsRuntime]
$n=([System.WindowsRuntimeSystemExtensions].GetMethods()|?{$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncAction'})[0]
$m=([System.WindowsRuntimeSystemExtensions].GetMethods()|?{$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'})[0]
function Await($o,$t){$k=$m.MakeGenericMethod($t).Invoke($null,@($o));if(-not $k.Wait(20000)){throw 'slow'};$k.Result}
$e=[Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if(-not $e){'none';exit}
"""
OCR_PS = OCR_INIT + r"""
'ready'
while($null -ne ($p=[Console]::In.ReadLine())){try{
$p,$q=$p.Split("`t")
$f=Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($p)) ([Windows.Storage.StorageFile])
if($null -ne $q){if($p -ne $was){$doc=Await ([Windows.Data.Pdf.PdfDocument]::LoadFromFileAsync($f)) ([Windows.Data.Pdf.PdfDocument]);$was=$p}
$g=$doc.GetPage([uint32]$q);$o=[Windows.Data.Pdf.PdfPageRenderOptions]::new();$w=[Math]::Min(2200,[Math]::Max(1000,$g.Size.Width*2));$o.DestinationWidth=[uint32][Math]::Min($w,2200*$g.Size.Width/$g.Size.Height)
$s=[Windows.Storage.Streams.InMemoryRandomAccessStream]::new();if(-not $n.Invoke($null,@($g.RenderToStreamAsync($s,$o))).Wait(20000)){throw 'slow'};$g.Dispose()
}else{$s=Await ($f.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])}
try{$d=Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($s)) ([Windows.Graphics.Imaging.BitmapDecoder])
$x=[Math]::Max($d.PixelWidth,$d.PixelHeight);if($x -gt [Windows.Media.Ocr.OcrEngine]::MaxImageDimension){throw 'big'}
$b=Await ($d.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$r=Await ($e.RecognizeAsync($b)) ([Windows.Media.Ocr.OcrResult]);ConvertTo-Json -Compress ([string]$r.Text)}finally{$s.Dispose()}
}catch{'""'}}
"""


class Ocr:
    """Windows' own text recognition, through one PowerShell that stays open while pictures are read."""
    def __init__(self, go=lambda: True, procs=None):
        self.p, self.off, self.go, self.procs = None, False, go, procs

    def page(self, path, i):
        """The words on one page of a PDF, which Windows draws first."""
        return self.read(path, f"\t{int(i)}")

    def read(self, path, page=""):
        if self.off or "\n" in path or "\t" in path:
            return ""
        try:
            if not self.p or self.p.poll() is not None:
                import system_tools
                ps = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
                self.p = subprocess.Popen([str(ps), "-NoProfile", "-NonInteractive", "-Command", OCR_PS], stdin=subprocess.PIPE,
                                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8", creationflags=NOWIN, env=system_tools.ps_env())
                if self.procs is not None:
                    self.procs.add(self.p)
                if self.p.stdout.readline().strip() != "ready":  # no language Windows can read, or no such feature
                    self.close()
                    self.off = True
                    return ""
            self.p.stdin.write(path + page + "\n")
            self.p.stdin.flush()
            line = self.p.stdout.readline()
            return json.loads(line) if line else ""
        except (OSError, ValueError):
            self.close()
            return ""

    def close(self):
        if self.p:
            try:
                self.p.stdin.close()
                self.p.wait(3)
            except (OSError, subprocess.TimeoutExpired):
                worker.end(self.p)
            if self.procs is not None:
                self.procs.discard(self.p)
            self.p = None


def text_of(path, ext, size, ocr=None):
    """The words in a file, or "" when there are none to read."""
    if size == 0 or size > FILE_MAX or SECRET_NAME.search(os.path.basename(path)):
        return ""
    if ext in PLAIN:
        t = _plain(path)
        t = _strip(t) if ext in ("html", "svg") else t
    elif ext in ZIPPED:
        t = _zipped(path, ZIPPED[ext])
    elif ext == "pdf":
        t = _pdf(path, ocr)
    elif ext in oldoffice.EXTS:
        t = oldoffice.read(path, TEXT_MAX)
    elif ext == "eml":
        t = _mail(path)
    elif ext == "rtf":
        t = re.sub(r"\\'[0-9a-f]{2}|\\[a-z]+-?\d* ?|[{}]", " ", _plain(path))
    elif ext in PICTURES and ocr and size > 8000:
        t = ocr.read(path)
    else:
        return ""
    return re.sub(r"[ \t\r\f\v\x00-\x08]+", " ", t)[:TEXT_MAX].strip()


def _has_text(ext):
    return ext in PLAIN or ext in ZIPPED or ext in oldoffice.EXTS or ext in ("pdf", "eml", "rtf")


# ---------- building the index (its own process) ----------
def walk(folders, kept, go=lambda: True):
    """Every file worth listing: (path, name, ext, size, time changed, its content is on this PC)."""
    todo = list(folders)
    while todo and go():
        d = todo.pop()
        try:
            it = os.scandir(d)
        except OSError:
            continue
        with it:
            for e in it:
                try:
                    st = e.stat(follow_symlinks=False)
                except OSError:
                    continue
                a, low = st.st_file_attributes, e.name.lower()
                isdir = stat.S_ISDIR(st.st_mode)
                if a & (HIDDEN | SYSTEM) or cleaner._never_name(e.name) or low.startswith(".") or low.startswith("~$"):
                    continue
                if kept and cleaner.is_kept(e.path, kept) and (not isdir or any(
                        tobin.inside(tobin.norm(e.path), tobin.norm(k)) for k in kept)):
                    continue
                if isdir:
                    if not (a & REPARSE and not a & CLOUD) and low not in SKIP_DIRS \
                            and not (len(tobin.norm(d)) < 3 and low in tobin.TOP_SYSTEM):
                        todo.append(e.path)
                    continue
                if a & REPARSE and not a & CLOUD and stat.S_ISLNK(st.st_mode):
                    continue
                ext = low.rpartition(".")[2] if "." in low else ""
                if ext in KEY_EXT or KEY_NAME.match(low):
                    continue
                yield e.path, e.name, ext, st.st_size, st.st_mtime, not a & CLOUD


def build(folders, kept=(), pictures=True, go=lambda: True, tell=lambda **k: None):
    """Bring the index up to date: names first, so search works early, then the words inside. go() is asked between
    files: it waits while paused and returns False to stop. Returns True when it finished."""
    c = _open(write=True)
    try:
        for path, tries in c.execute("SELECT path, tries FROM stuck").fetchall():
            if tries >= 2:
                c.execute("UPDATE files SET how='skip' WHERE path=? AND how='new'", (path,))
        c.commit()
        have = {p: (i, s, m, h) for i, p, s, m, h in c.execute("SELECT id, path, size, mtime, how FROM files")}
        seen, n, last = set(), 0, time.monotonic()
        for path, name, ext, size, mtime, here in walk(folders, kept, go):
            seen.add(path)
            n += 1
            old = have.get(path)
            if old and old[1] == size and old[2] == mtime and not (here and old[3] == "cloud"):
                pass
            else:
                how = "name" if not (_has_text(ext) or ext in PICTURES) else "new" if here else "cloud"  # cloud: read once it is on this PC
                if old:
                    c.execute("UPDATE files SET size=?, mtime=?, how=? WHERE id=?", (size, mtime, how, old[0]))
                    c.execute("DELETE FROM stuck WHERE path=?", (path,))
                    fid = old[0]
                    c.execute("DELETE FROM body WHERE rowid=?", (fid,))
                else:
                    fid = c.execute("INSERT INTO files (path, name, ext, size, mtime, how) VALUES (?,?,?,?,?,?)",
                                    (path, name, ext, size, mtime, how)).lastrowid
                c.execute("INSERT INTO body (rowid, text) VALUES (?, ?)", (fid, _spaced(name)))
            if time.monotonic() - last > 1:
                c.commit()
                last = time.monotonic()
                tell(phase="names", files=n, left=0, current=path)
        if not go():
            c.commit()
            return False
        gone_ok = [tobin.norm(r) for r in folders if not os.path.isdir(r)]  # an unplugged drive keeps its entries
        roots_now = [tobin.norm(r) for r in folders]
        for p, (i, *_) in have.items():
            if p in seen:
                continue
            q = tobin.norm(p)
            if any(tobin.inside(q, r) for r in gone_ok) and any(tobin.inside(q, r) for r in roots_now):
                continue
            c.execute("DELETE FROM files WHERE id=?", (i,))
            c.execute("DELETE FROM body WHERE rowid=?", (i,))
        c.commit()
        was = c.execute("SELECT value FROM meta WHERE key='reads'").fetchone()
        if not was or was[0] != str(READS):
            c.execute(f"UPDATE files SET how='new' WHERE how='name' AND size>0 AND ext IN ('pdf',{','.join('?' * len(oldoffice.EXTS))})", oldoffice.EXTS)
            c.execute("INSERT OR REPLACE INTO meta VALUES ('reads', ?)", (str(READS),))
        if pictures:
            c.execute("UPDATE files SET how='new' WHERE how='scan'")
        c.commit()
        if not pictures:
            marks = ",".join("?" * len(PICTURES))
            todo = c.execute(f"SELECT id, path, name, ext, size FROM files WHERE how='new' AND ext NOT IN ({marks}) ORDER BY mtime DESC",
                             sorted(PICTURES)).fetchall()
        else:
            todo = c.execute("SELECT id, path, name, ext, size FROM files WHERE how='new' "
                             "ORDER BY ext IN ('png','jpg','jpeg','bmp','tif','tiff'), mtime DESC").fetchall()
        ocr = Ocr(go)
        try:
            for k, (i, path, name, ext, size) in enumerate(todo):
                if not go():
                    c.commit()
                    return False
                tell(phase="words", files=n, left=len(todo) - k, current=path)
                heavy = ext not in PLAIN
                if heavy:  # noted before it is opened: if it brings this process down, the next one knows
                    c.execute("INSERT INTO stuck VALUES (?, 1) ON CONFLICT(path) DO UPDATE SET tries = tries + 1", (path,))
                    c.commit()
                how = "text"
                try:
                    t = text_of(path, ext, size, ocr if pictures else None)
                except Scan:  # read once reading pictures is switched on
                    t, how = "", "scan"
                except Exception:  # a damaged or locked document: listed by name
                    t, how = "", "skip"
                if not go():  # stopped halfway through a long scan: it stays on the list
                    c.execute("DELETE FROM stuck WHERE path=?", (path,))
                    c.commit()
                    return False
                if t:
                    c.execute("UPDATE body SET text=? WHERE rowid=?", (_spaced(name + "\n" + t), i))
                c.execute("UPDATE files SET how=? WHERE id=?", (how if t or how != "text" else "name", i))
                if heavy:
                    c.execute("DELETE FROM stuck WHERE path=?", (path,))
                if heavy or time.monotonic() - last > 1:
                    c.commit()
                    last = time.monotonic()
        finally:
            ocr.close()
        c.commit()
        return True
    finally:
        c.close()


def _pid_alive(pid):
    h = ctypes.windll.kernel32.OpenProcess(0x100000, False, pid)  # SYNCHRONIZE only
    if not h:
        return False
    try:
        return ctypes.windll.kernel32.WaitForSingleObject(h, 0) == 0x102
    finally:
        ctypes.windll.kernel32.CloseHandle(h)


def index_main(argv):
    """The indexing process: finder.py --index <Lanes' process id>. Reads "pause", "run" or "stop" lines."""
    parent = int(argv[0])
    k = ctypes.windll.kernel32
    k.GetCurrentProcess.restype, k.SetPriorityClass.argtypes = ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_uint32]
    k.SetPriorityClass(k.GetCurrentProcess(), 0x100000)  # background: gentle on the disk and processor
    now = {"cmd": "run", "beat": time.monotonic(), "out": 0.0}

    def listen():
        for line in sys.stdin:
            now["cmd"] = line.strip()
        now["cmd"] = "stop"  # Lanes closed

    def guard():
        while True:
            time.sleep(2)
            if not _pid_alive(parent):
                os._exit(0)
            if now["cmd"] == "stop" and time.monotonic() - now["beat"] > 5 or time.monotonic() - now["beat"] > STUCK_S:
                os._exit(3)  # one document took too long; the next process counts it as stuck

    def go():
        now["beat"] = time.monotonic()
        while now["cmd"] == "pause":
            time.sleep(0.3)
            now["beat"] = time.monotonic()
        return now["cmd"] != "stop"

    def tell(**what):
        now["beat"] = time.monotonic()  # a folder with very many files is progress, not a stuck document
        if time.monotonic() - now["out"] > 0.4:
            now["out"] = time.monotonic()
            print(json.dumps(what), flush=True)

    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    threading.Thread(target=listen, daemon=True).start()
    threading.Thread(target=guard, daemon=True).start()
    ok = build(roots(), tobin.keep_list(), store.get("search_pictures", True) is not False, go, tell)
    print(json.dumps({"phase": "done" if ok else "stopped"}), flush=True)


# ---------- the indexer, from Lanes' side ----------
EVERY_S = 30 * 60
_LOCK = threading.Lock()
_S = {"proc": None, "running": False, "phase": "", "files": 0, "left": 0, "current": "", "done": None, "error": None,
      "paused": False, "again": False, "closing": False}
busy = [lambda: False]  # set by lanes_app: a game is on


def _cmd(*args):
    if getattr(sys, "frozen", False):
        return [sys.executable, "--find-index", *args]
    return [sys.executable, "-B", os.path.abspath(__file__), "--index", *args]


def _say(word):
    p = _S["proc"]
    if p:
        try:
            p.stdin.write(word + "\n")
            p.stdin.flush()
        except (OSError, ValueError):
            pass


def _follow():
    """Runs the indexing process, starts it again after a document brought it down, and pauses it during a game."""
    try:
        for _ in range(200):
            if _S["closing"]:
                return
            _S.update(again=False, phase="names")
            p = _S["proc"] = subprocess.Popen(_cmd(str(os.getpid())), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                              stderr=subprocess.DEVNULL, encoding="utf-8", creationflags=NOWIN)
            if _S["closing"]:
                worker.end(p)
                return
            over = threading.Event()

            def pauser():
                while not over.wait(2):
                    want = bool(busy[0]())
                    if want != _S["paused"]:
                        _S["paused"] = want
                        _say("pause" if want else "run")
            _S["paused"] = False
            threading.Thread(target=pauser, daemon=True).start()
            for line in p.stdout:
                try:
                    _S.update({k: v for k, v in json.loads(line).items() if k in ("phase", "files", "left", "current")})
                except ValueError:
                    pass
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                worker.end(p)
            finally:
                over.set()
            if _S["phase"] == "done" and not _S["again"]:
                _S.update(done=time.time(), error=None)
                return
            if _S["phase"] == "stopped" and not _S["again"]:
                return
            if p.returncode not in (0, 3) and _S["phase"] != "stopped":
                _S["fails"] = _S.get("fails", 0) + 1
                if _S["fails"] > 20:
                    _S["error"] = "Indexing stopped after several problems. Try again later."
                    return
    except OSError:
        _S["error"] = "Windows didn't let Lanes start the indexer."
    finally:
        _S.update(running=False, proc=None, paused=False, current="")


def update(force=False):
    """Start bringing the index up to date in the background, unless that just happened."""
    with _LOCK:
        if not roots() and not db_path().exists():
            return
        if _S["running"]:
            if force:
                _S["again"] = True
                _say("stop")
            return
        if not force and _S["done"] and time.time() - _S["done"] < EVERY_S:
            return
        _S.update(running=True, phase="names", files=0, left=0, error=None, fails=0)
    threading.Thread(target=_follow, daemon=True, name="search index").start()


def stop():
    _S["closing"] = True
    _say("stop")
    p = _S["proc"]
    if p:
        try:
            p.wait(3)
        except subprocess.TimeoutExpired:
            worker.end(p)


def state():
    n = words = size = 0
    c = _open()
    if c:
        try:
            n = c.execute("SELECT count(*) FROM files").fetchone()[0]
            words = c.execute("SELECT count(*) FROM files WHERE how='text'").fetchone()[0]
            size = sum(os.path.getsize(f) for f in (db_path(), Path(str(db_path()) + "-wal")) if os.path.exists(f))
        except (sqlite3.Error, OSError):
            pass
        finally:
            c.close()
    return {k: _S[k] for k in ("running", "phase", "left", "current", "done", "error", "paused")} | {
        "files": n, "read": words, "bytes": size, "roots": roots(), "suggested": suggested(),
        "pictures": store.get("search_pictures", True) is not False}


def set_pictures(on):
    store.put("search_pictures", bool(on))
    if on:
        update(force=True)


def clear():
    """Delete the index (never a user's file). The folders stay chosen."""
    if _S["running"]:
        return "Lanes is still indexing. Try again when it has stopped."
    for end in ("", "-wal", "-shm"):
        try:
            os.unlink(str(db_path()) + end)
        except FileNotFoundError:
            pass
        except OSError:
            return "The index is in use. Try again in a moment."
    _S.update(done=None, files=0)
    return ""


# ---------- asking ----------
def _when(s):
    """Earliest time meant by "7d", "today", "week" and similar, or None."""
    s = s.lower()
    m = re.fullmatch(r"(\d{1,4})(h|d|w|m|y)", s)
    if m:
        return time.time() - int(m[1]) * {"h": 3600, "d": 86400, "w": 7 * 86400, "m": 30 * 86400, "y": 365 * 86400}[m[2]]
    t = time.localtime()
    day = time.mktime((t.tm_year, t.tm_mon, t.tm_mday, 0, 0, 0, 0, 0, -1))
    return {"today": day, "yesterday": day - 86400, "week": day - 7 * 86400, "month": day - 30 * 86400,
            "year": day - 365 * 86400}.get(s)


def parse(q):
    """The query as {terms, names, content, minus, exts, folder, since, sizes}."""
    out = {"terms": [], "names": [], "content": [], "minus": [], "exts": set(), "folder": [], "since": None, "sizes": []}

    def said(m):
        out["since"] = _when(m[2].split()[-1])
        return " "
    q = re.sub(r"(?i)\b((?:from|since|in|of) )?((?:the )?(?:last|this|past) (?:week|month|year))\b", said, str(q)[:400])
    q = re.sub(r"(?i)\b((?:from|since) )(today|yesterday)\b", said, q)
    for minus, key, val in re.findall(r'(-?)(?:([A-Za-z]+):)?("[^"]*"?|\S+)', q):
        key, v = key.lower(), val.strip('"').strip()
        if not v:
            continue
        if key in ("type", "kind"):
            out["exts"] |= set(TYPES.get(ALIAS.get(v.lower(), v.lower()), [v.lower()]))
        elif key == "ext":
            out["exts"] |= {x.lstrip(".").lower() for x in v.split(",") if x}
        elif key in ("in", "path", "folder"):
            out["folder"].append(v)
        elif key == "modified" and _when(v):
            out["since"] = _when(v)
        elif key == "size" and (m := re.fullmatch(r"(>=?|<=?)?(\d+(?:\.\d+)?)(b|kb|mb|gb)?", v.lower())):
            n = float(m[2]) * {"b": 1, "kb": 1 << 10, "mb": 1 << 20, "gb": 1 << 30}[m[3] or "b"]
            out["sizes"].append(("<=" if (m[1] or ">")[0] == "<" else ">=", int(n)))
        elif key == "name":
            out["names"].append(v)
        elif key == "content":
            out["content"].append(v)
        elif minus and not key:
            out["minus"].append(v)
        else:
            out["terms"].append(f"{minus}{key}:{v}" if key else v)
    return out


def _fts(words):
    """An FTS5 phrase per term, the last one open-ended so results come while typing."""
    out = []
    for w in words:
        parts = re.findall(r"\w+", _spaced(w))
        if parts:
            out.append('"' + " ".join(parts) + '"')
    return " ".join(out[:-1] + [out[-1] + "*"]) if out else ""


def _like(s):
    return "%" + re.sub(r"([\\%_])", r"\\\1", s) + "%"


def _look(c, p, limit):
    where, args = [], []
    if p["exts"]:
        where.append(f"f.ext IN ({','.join('?' * len(p['exts']))})")
        args += sorted(p["exts"])
    for v in p["folder"]:
        where.append("f.path LIKE ? ESCAPE '\\'")
        args.append(_like(v.replace("/", "\\")))
    for v in p["names"]:
        where.append("f.name LIKE ? ESCAPE '\\'")
        args.append(_like(v))
    for v in p["minus"]:
        where.append("f.name NOT LIKE ? ESCAPE '\\'")
        args.append(_like(v))
    if p["since"]:
        where.append("f.mtime >= ?")
        args.append(p["since"])
    for op, n in p["sizes"]:
        where.append(f"f.size {op} ?")
        args.append(n)
    minus = _fts(p["minus"]).replace('" "', '" OR "')
    if minus:
        where.append("f.id NOT IN (SELECT rowid FROM body WHERE body MATCH ?)")
        args.append(minus.rstrip("*"))
    rule = " AND ".join(where) or "1"
    cols = "f.id, f.path, f.name, f.ext, f.size, f.mtime"
    hits = {}
    terms, content = p["terms"], p["content"]
    if not terms and not content:
        if not where:
            return []
        for r in c.execute(f"SELECT {cols} FROM files f WHERE {rule} ORDER BY f.mtime DESC LIMIT ?", (*args, limit)):
            hits[r[0]] = (0, r, "")
        return [(r, s) for _, r, s in hits.values()]
    now = time.time()
    fresh = lambda t: 2 / (1 + max(0, now - t) / (90 * 86400))  # newer files win between equals
    if terms and not content:
        like = " AND ".join(["f.name LIKE ? ESCAPE '\\'"] * len(terms))
        for r in c.execute(f"SELECT {cols} FROM files f WHERE {like} AND {rule} ORDER BY f.mtime DESC LIMIT 400",
                           (*map(_like, terms), *args)):
            low, first = r[2].lower(), terms[0].lower()
            hits[r[0]] = (40 + 15 * low.startswith(first) + 25 * (low.rpartition(".")[0] == " ".join(terms).lower())
                          + fresh(r[5]), r, "")
    match = _fts(terms + content)
    if match:
        for *r, rank, snip in c.execute(
                f"SELECT {cols}, bm25(body), snippet(body, 0, char(2), char(3), '…', 18) FROM body JOIN files f ON f.id = body.rowid "
                f"WHERE body MATCH ? AND {rule} ORDER BY bm25(body) LIMIT 300", (match, *args)):
            had = hits.get(r[0])
            score = (had[0] if had else 0) + min(20, -rank) + fresh(r[5])
            hits[r[0]] = (score, tuple(r), snip)
    best = sorted(hits.values(), key=lambda h: -h[0])[:limit]
    return [(r, s) for _, r, s in best]


def _near(c, word):
    """The indexed word closest to a misspelt one, or None."""
    w = word.lower()
    if len(w) < 4 or not w.isalpha():
        return None
    if c.execute("SELECT 1 FROM words WHERE term = ?", (w,)).fetchone():
        return None
    near = [t for t, in c.execute("SELECT term FROM words WHERE term >= ? AND term < ? AND length(term) BETWEEN ? AND ? "
                                  "ORDER BY doc DESC LIMIT 20000", (w[0], chr(ord(w[0]) + 1), len(w) - 2, len(w) + 2))]
    got = difflib.get_close_matches(w, near, 1, 0.75)
    return got[0] if got else None


def search(q, limit=PAGE):
    """{"items": [{path, name, folder, ext, size, mtime, snippet}], "meant": corrected query or "", "more": bool}.
    In a snippet the matching words sit between characters 2 and 3."""
    c = _open()
    if not c or not str(q).strip():
        if c:
            c.close()
        return {"items": [], "meant": "", "more": False}
    try:
        p, meant = parse(q), ""
        got = _look(c, p, limit + 1)
        if not got and p["terms"]:
            fixed = [_near(c, t) or t for t in p["terms"]]
            if fixed != p["terms"]:
                p["terms"] = fixed
                got = _look(c, p, limit + 1)
                meant = " ".join(fixed) if got else ""
    except sqlite3.Error:
        return {"items": [], "meant": "", "more": False, "error": "The index couldn't be read. Try again in a moment."}
    finally:
        c.close()
    items = []
    for (_i, path, name, ext, size, mtime), snip in got[:limit]:
        first, _, rest = snip.partition("\n")  # the text starts with the file's name, which the page already shows
        if _spaced(name).strip().endswith(first.replace("\x02", "").replace("\x03", "").strip("… ")):
            snip = rest
        snip = _unspaced(re.sub(r"\s+", " ", snip)).strip()
        items.append({"path": path, "name": name, "folder": os.path.dirname(path), "ext": ext, "size": size, "mtime": mtime,
                      "snippet": snip if "\x02" in snip else ""})
    return {"items": items, "meant": meant, "more": len(got) > limit}


def _known_file(path):
    """A path straight from the index, still there: the page can't open anything else."""
    c = _open()
    if not c:
        return None
    try:
        row = c.execute("SELECT path FROM files WHERE path = ?", (str(path),)).fetchone()
    finally:
        c.close()
    return row[0] if row and os.path.isfile(row[0]) else None


RUNS = set("exe msi msix com scr pif bat cmd ps1 psm1 vbs vbe js jse wsf wsh hta lnk url reg cpl msc jar py pyw sh appref-ms "
           "jnlp msp mst cpl scf settingcontent-ms library-ms search-ms application chm gadget inf ws iso vhd vhdx".split())


def runs(path):
    """Opening it would run it, not show it."""
    return str(path).lower().rpartition(".")[2] in RUNS


def reveal(path):
    p = _known_file(path)
    if p:
        subprocess.Popen(f'explorer.exe /select,"{p}"')
    return bool(p)


def open_file(path):
    """"" when opened, else why not. Programs and scripts are shown in their folder instead of run."""
    p = _known_file(path)
    if not p:
        return "That file isn't there any more."
    if runs(p):
        reveal(p)
        return "That one would run if opened, so Lanes shows it in its folder."
    try:
        os.startfile(p)
        return ""
    except OSError:
        return "Windows has no app set to open that file."


if __name__ == "__main__" and sys.argv[1:2] == ["--index"]:
    index_main(sys.argv[2:])
