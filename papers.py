"""Documents for Convert: Word, Excel, PowerPoint, OpenDocument, PDF, web pages and plain text.

Microsoft Office does the work when it is on the PC, LibreOffice (free, MPL-2.0) when that is. What neither is needed for works
everywhere: a PDF as a Word document, the words of a document or PDF as text, a PDF's pages as pictures, and text or a web page
as a PDF. Office gets a copy of the file, opened to read only with macros off, and nothing is sent anywhere."""
import html, io, os, re, shutil, subprocess, tempfile, threading, time, winreg
from pathlib import Path

import zipfile
import finder, oldoffice

NOWIN, GENTLE = 0x08000000, 0x4000
WAIT_S = 600
WORDY = set("docx doc docm dotx rtf odt txt md html htm epub".split())
SHEET = set("xlsx xls xlsm ods csv".split())
SLIDES = set("pptx ppt pptm ppsx odp".split())
OUT = {"doc": ["PDF", "DOCX", "DOC", "ODT", "RTF", "HTML", "TXT"], "sheet": ["PDF", "XLSX", "XLS", "ODS", "CSV"], "slides": ["PDF", "PPTX", "PPT", "ODP"], "pdf": ["DOCX", "TXT", "JPG", "PNG", "WebP"]}
WORD = {"PDF": 17, "DOCX": 16, "DOC": 0, "ODT": 23, "RTF": 6, "HTML": 10}
EXCEL = {"XLSX": 51, "XLS": 56, "ODS": 60, "CSV": 62}
POINT = {"PDF": 32, "PPTX": 24, "PPT": 1, "ODP": 35}
APPS = {"doc": "Word", "sheet": "Excel", "slides": "PowerPoint"}
DPI = {"high": 300, "medium": 200, "small": 110}
_SEEN = {"at": 0.0, "have": {}}


def kind_of(ext):
    return "pdf" if ext == "pdf" else "doc" if ext in WORDY else "sheet" if ext in SHEET else "slides" if ext in SLIDES else ""


# ---------- who can do it ----------
def _office(app):
    """Is this Office app really here? Its name is looked up, nothing is started."""
    try:
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, rf"{app}.Application\CLSID") as k:
            clsid = winreg.QueryValue(k, None)
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, rf"CLSID\{clsid}\LocalServer32") as k:
            exe = winreg.QueryValue(k, None)
    except OSError:
        return False
    m = re.match(r'"([^"]+)"|(.+?\.exe)', exe or "", re.I)
    return bool(m and os.path.isfile(m[1] or m[2]))


def libre():
    """LibreOffice's program, or ""."""
    found = []
    for where in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            found.append(winreg.QueryValue(where, r"SOFTWARE\LibreOffice\UNO\InstallPath"))
        except OSError:
            pass
    found += [os.path.join(os.environ.get(v, ""), "LibreOffice", "program") for v in ("ProgramFiles", "ProgramFiles(x86)")]
    return next((p for f in found if f and os.path.isfile(p := os.path.join(f, "soffice.com"))), "")


def edge():
    return next((p for v in ("ProgramFiles(x86)", "ProgramFiles") if os.path.isfile(p := os.path.join(os.environ.get(v, ""), r"Microsoft\Edge\Application\msedge.exe"))), "")


def have():
    """{"Word", "Excel", "PowerPoint", "libre", "edge"}, looked up again after a few seconds."""
    if time.monotonic() - _SEEN["at"] > 5 or not _SEEN["have"]:
        _SEEN.update(have={**{a: _office(a) for a in ("Word", "Excel", "PowerPoint")}, "libre": bool(libre()), "edge": bool(edge())}, at=time.monotonic())
    return _SEEN["have"]


def can(kind, ext):
    """What this file can become on this PC, and whether more would be possible with Office or LibreOffice."""
    h, own = have(), {"htm": "html"}.get(ext, ext)
    if kind == "pdf" or ext == "epub":
        return OUT["pdf"] if kind == "pdf" else ["TXT"], False
    full, every = h[APPS[kind]] or h["libre"], [t for t in OUT[kind] if t.lower() != own]
    plain = (["TXT"] + (["PDF"] if ext in ("txt", "md", "html", "htm") and h["edge"] else [])) if kind == "doc" else []
    return every if full else [t for t in every if t in plain] or every, not full


# ---------- doing it ----------
def _go(cmd, box, env=None, wait=WAIT_S):
    """Run a helper program until it ends; box["procs"] lets Convert's Stop end it."""
    p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=NOWIN | GENTLE, env=env)
    import worker
    box["procs"].add(p)
    try:
        if box.get("stop"):
            worker.end(p)
            return -1, "stopped"
        out = p.communicate(timeout=wait)[0]
        return p.returncode, out.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        worker.end(p)
        return -1, "slow"
    finally:
        box["procs"].discard(p)


def _powershell(script, box, **env):
    import system_tools
    ps = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    return _go([str(ps), "-NoProfile", "-NonInteractive", "-Command", script], box, {**system_tools.ps_env(), **env})


# A copy of the app of its own is started, and only that one is closed. PowerPoint only ever runs once: when it was open
# already it is left open. A wrong password makes a locked file fail instead of asking.
_HEAD = r"""$ErrorActionPreference='Stop';[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$b=@(Get-Process EXE -EA 0|% Id);$a=New-Object -ComObject APP.Application
$n=@(Get-Process EXE -EA 0|?{$b -notcontains $_.Id}|%{"$($_.Id):$($_.StartTime.ToFileTimeUtc())"});Set-Content -LiteralPath $env:LANES_PID -Value ($n -join ' ')
"""
WORD_PS = _HEAD + r"""try{$a.DisplayAlerts=0;$a.AutomationSecurity=3;$x=$a.Documents.Open($env:LANES_FROM,$false,$true,$false,'lanes no password')
$x.SaveAs2([ref]$env:LANES_TO,[ref][int]$env:LANES_AS);$x.Close([ref]0);'ok'}finally{$a.Quit([ref]0)}"""
EXCEL_PS = _HEAD + r"""try{$a.DisplayAlerts=$false;$a.AskToUpdateLinks=$false;$a.AutomationSecurity=3;$x=$a.Workbooks.Open($env:LANES_FROM,0,$true,5,'lanes no password')
if($env:LANES_AS -eq 'PDF'){$x.ExportAsFixedFormat(0,$env:LANES_TO)}else{$x.SaveAs($env:LANES_TO,[int]$env:LANES_AS)};$x.Close($false);'ok'}finally{$a.Quit()}"""
POINT_PS = _HEAD + r"""try{$a.AutomationSecurity=3;$x=$a.Presentations.Open($env:LANES_FROM+'::lanes no password',-1,0,0);$x.SaveAs($env:LANES_TO,[int]$env:LANES_AS);$x.Close();'ok'}finally{if($n.Count){$a.Quit()}}"""


def _close(note, exe, since, now):
    """End the app copy this job started, when it is still there: by its number, name and start time."""
    import psutil
    try:
        rows = Path(note).read_text(encoding="utf-8-sig").split()
    except OSError:
        return
    for row in rows:
        try:
            pid, ticks = row.split(":")
            born = (int(ticks) - 116444736000000000) / 10_000_000  # Windows FILETIME to Unix seconds
            p = psutil.Process(int(pid))
            if born < since or abs(p.create_time() - born) > .00001 or p.name().lower() != exe.lower() + ".exe":
                continue
            try:
                p.wait(0 if now else 8)
            except psutil.TimeoutExpired:
                p.kill()
                p.wait(3)
        except (ValueError, OverflowError, psutil.Error):
            continue


def _by_office(app, src, to, code, box):
    exe = {"Word": "WINWORD", "Excel": "EXCEL", "PowerPoint": "POWERPNT"}[app]
    script = {"Word": WORD_PS, "Excel": EXCEL_PS, "PowerPoint": POINT_PS}[app].replace("APP.", app + ".").replace("EXE", exe)
    since = time.time()
    with tempfile.TemporaryDirectory(prefix="lanes-doc-", ignore_cleanup_errors=True) as tmp:
        note = os.path.join(tmp, "pid")
        mine = shutil.copy2(src, os.path.join(tmp, f"{src.stem[:60]}{src.suffix}"))  # Office only ever sees a copy
        try:
            rc, said = _powershell(script, box, LANES_FROM=mine, LANES_TO=str(to), LANES_AS=str(code), LANES_PID=note)
        finally:
            _close(note, exe, since, box["stop"])
    if box["stop"]:
        return
    if said.strip().splitlines()[-1:] != ["ok"]:
        if "assword" in said:
            raise ValueError("That file is locked with a password.")
        raise ValueError(f"{app} took too long, so Lanes stopped." if said == "slow" else f"{app} couldn't convert that file, and nothing was saved.")


def _by_libre(src, to, box):
    """LibreOffice with a profile of its own, so the user's settings and open windows aren't touched."""
    ext = to.suffix[1:]
    with tempfile.TemporaryDirectory(prefix="lanes-doc-", ignore_cleanup_errors=True) as tmp:
        prof, out = Path(tmp, "profile"), Path(tmp, "out")
        out.mkdir()
        what = {"html": "html:HTML (StarWriter)", "csv": "csv:Text - txt - csv (StarCalc):44,34,76,1", "docx": "docx:MS Word 2007 XML"}.get(ext, ext)
        rc, said = _go([libre(), f"-env:UserInstallation={prof.as_uri()}", "--headless", "--norestore", "--nolockcheck", "--convert-to", what, "--outdir", str(out), str(src)], box)
        made = [p for p in out.iterdir() if p.suffix[1:].lower() == ext and p.stat().st_size]
        if box["stop"]:
            return
        if not made:
            raise ValueError("LibreOffice couldn't convert that file. It may be damaged or locked with a password.")
        shutil.copyfile(made[0], to)


def _by_edge(page, to, box):
    """A page of this PC as a PDF: no scripts, and nothing fetched from the internet."""
    if box["stop"]:
        return
    browser = edge()
    if not browser:
        raise ValueError("Microsoft Edge is unavailable for PDF conversion.")
    with tempfile.TemporaryDirectory(prefix="lanes-doc-", ignore_cleanup_errors=True) as tmp:
        cmd = [browser, "--headless=new", "--disable-gpu", "--no-first-run", "--disable-extensions",
               f"--user-data-dir={tmp}\\profile", "--host-resolver-rules=MAP * ~NOTFOUND", "--proxy-server=127.0.0.1:9",
               "--no-pdf-header-footer", f"--print-to-pdf={to}", Path(page).as_uri()]
        try:
            code, detail = _go(cmd, box, wait=120)
        except OSError:
            raise ValueError("Windows could not run Edge to create the PDF.") from None
        if box["stop"]:
            return
        # Never forward browser diagnostics, which may include document paths.
        if code == -1 and detail == "slow":
            raise ValueError("Edge timed out while creating the PDF.")
        if code:
            raise ValueError("Edge exited unsuccessfully while creating the PDF.")
        _wait_edge_pdf(to, box)


def _wait_edge_pdf(to, box):
    # Edge may return while a child still owns the output or has written only
    # its header. Wait for a trailer, then validate once on the same handle.
    end = time.monotonic() + 10
    failure = "Edge finished without producing a PDF."
    invalid = "Edge produced an incomplete or unreadable PDF."
    while not box["stop"]:
        try:
            with to.open("rb") as stream:
                size = stream.seek(0, os.SEEK_END)
                if size:
                    failure = invalid
                    stream.seek(max(0, size - 1024))
                    if stream.read(1024).rstrip().endswith(b"%%EOF"):
                        if not box["stop"]:
                            _validate_edge_pdf(stream, box)
                        return
        except FileNotFoundError:
            pass
        except OSError as exc:
            if not isinstance(exc, PermissionError) and getattr(exc, "winerror", None) not in (32, 33):
                raise ValueError(invalid) from None
            failure = "Edge finished but Windows could not open its PDF."
        if box["stop"]:
            return
        remaining = end - time.monotonic()
        if remaining <= 0:
            raise ValueError(failure)
        time.sleep(min(.2, remaining))


def _validate_edge_pdf(stream, box):
    from pypdf import PdfReader
    try:
        stream.seek(0)
        if stream.read(5) != b"%PDF-":
            raise ValueError
        stream.seek(0)
        if box["stop"]:
            return
        reader = PdfReader(stream, strict=True)
        if not box["stop"] and (reader.is_encrypted or not len(reader.pages)):
            raise ValueError
    except Exception:
        raise ValueError("Edge produced an incomplete or unreadable PDF.") from None


def _open_pdf(src):
    import logging
    import pypdf
    logging.getLogger("pypdf").setLevel(logging.CRITICAL)
    r = pypdf.PdfReader(str(src))
    if r.is_encrypted and not r.decrypt(""):
        raise ValueError("That file is locked with a password.")
    return r


_BREAKS = re.compile(r"</(w:p|a:p|text:p|text:h|p|h[1-6]|li|div|tr|title)>|<(w:br|w:cr|br|text:line-break)\b[^>]*>", re.I)


def _lines(xml):
    """Marked-up text as plain lines: one per paragraph."""
    t = re.sub(r"<(script|style)\b.*?</\1\s*>", " ", xml, flags=re.I | re.S)
    t = re.sub(r"<(w:tab|text:tab)\b[^>]*>", "\t", t)
    t = html.unescape(re.sub(r"<[^>]+>", "", _BREAKS.sub("\n", re.sub(r"\s+", " ", t))))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(x.strip(" ") for x in t.split("\n"))).strip()


def _zipped(src, pattern):
    out, room = [], 100_000_000
    with zipfile.ZipFile(src) as z:
        for i in sorted((i for i in z.infolist() if re.fullmatch(pattern, i.filename, re.I)), key=lambda i: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", i.filename)]):
            room -= i.file_size
            if room < 0:
                raise ValueError("That document is too big to read.")
            out.append(_lines(z.read(i).decode("utf-8", "replace")))
    return "\n\n".join(x for x in out if x)


def words(src, ext, box, tell=lambda pct: None):
    """All the words of a document. Pages that are only pictures are read by Windows' text recognition."""
    if ext != "pdf":
        if ext in finder.PLAIN:
            t = finder._plain(src, None)
            return _lines(t) if ext == "html" else t
        if ext == "htm":
            return _lines(finder._plain(src, None))
        if ext in oldoffice.EXTS:
            return oldoffice.read(src, 5_000_000).replace("\r\n", "\n")
        if ext == "rtf":
            return finder.text_of(str(src), ext, 1)
        return _zipped(src, r"content\.xml" if ext == "odt" else r".*\.x?html?" if ext == "epub" else r"word/document\.xml")
    out, eyes, r = [], finder.Ocr(lambda: not box["stop"], box.get("procs")), _open_pdf(src)
    try:
        for i, page in enumerate(r.pages):
            if box["stop"]:
                return ""
            t = page.extract_text() or ""
            if len("".join(t.split())) < 5:
                t = eyes.page(str(src), i)
            out.append(t)
            tell(int((i + 1) / len(r.pages) * 100))
    finally:
        eyes.close()
    return "\n\n".join(out)


PAGES_PS = r"""$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null=[Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime];$null=[Windows.Storage.StorageFolder,Windows.Storage,ContentType=WindowsRuntime];$null=[Windows.Data.Pdf.PdfDocument,Windows.Data.Pdf,ContentType=WindowsRuntime]
$x=[System.WindowsRuntimeSystemExtensions].GetMethods()|?{$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1}
$m=($x|?{$_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'})[0];$n=($x|?{$_.GetParameters()[0].ParameterType.Name -eq 'IAsyncAction'})[0]
function Await($o,$t){$k=$m.MakeGenericMethod($t).Invoke($null,@($o));$null=$k.Wait(-1);$k.Result}
$f=Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($env:LANES_FROM)) ([Windows.Storage.StorageFile]);$d=Await ([Windows.Data.Pdf.PdfDocument]::LoadFromFileAsync($f)) ([Windows.Data.Pdf.PdfDocument])
$to=Await ([Windows.Storage.StorageFolder]::GetFolderFromPathAsync($env:LANES_TO)) ([Windows.Storage.StorageFolder])
$fix=0.0;for($i=0;$i -lt $d.PageCount;$i++){$g=$d.GetPage($i);do{$o=[Windows.Data.Pdf.PdfPageRenderOptions]::new();$o.DestinationWidth=[uint32][Math]::Min(12000,[Math]::Max(1,$g.Size.Width*[int]$env:LANES_DPI/96));$ask=$o.DestinationWidth;if($fix){$o.DestinationWidth=[uint32][Math]::Max(1,[Math]::Round($ask/$fix))}
$q=Await ($to.CreateFileAsync(('{0:d5}.png' -f ($i+1)),[Windows.Storage.CreationCollisionOption]::ReplaceExisting)) ([Windows.Storage.StorageFile]);$s=Await ($q.OpenAsync([Windows.Storage.FileAccessMode]::ReadWrite)) ([Windows.Storage.Streams.IRandomAccessStream])
$null=$n.Invoke($null,@($g.RenderToStreamAsync($s,$o))).Wait(-1);$s.Dispose()
$again=$false;if(-not $fix){$h=[IO.File]::ReadAllBytes($q.Path);$fix=(($h[16]*16777216)+($h[17]*65536)+($h[18]*256)+$h[19])/$ask;$again=[Math]::Abs($fix-1) -gt .01}}while($again);$g.Dispose()}  # a scaled screen makes Windows draw bigger than asked
'ok'"""


def _pages(src, folder, to, quality, box, tell):
    """Every page of a PDF as a picture in a folder. Windows draws them."""
    from PIL import Image
    n = len(_open_pdf(src).pages)
    folder.mkdir()
    over = threading.Event()

    def watch():
        while not over.wait(.4):
            tell(min(90, int(sum(1 for _ in folder.glob("*.png")) / max(1, n) * 90)))
    threading.Thread(target=watch, daemon=True).start()
    try:
        rc, said = _powershell(PAGES_PS, box, LANES_FROM=str(src), LANES_TO=str(folder), LANES_DPI=str(DPI[quality]))
    finally:
        over.set()
    if box["stop"]:
        return
    if said.strip() != "ok":
        raise ValueError("Windows couldn't draw the pages of that PDF.")
    width = max(2, len(str(n)))
    for p in sorted(folder.glob("*.png")):
        name = folder / f"Page {int(p.stem):0{width}d}.{to.lower()}"
        if to == "PNG":
            p.rename(name)
        else:
            with Image.open(p) as im:
                im.convert("RGB").save(name, {"JPG": "JPEG", "WebP": "WEBP"}[to], quality={"high": 92, "medium": 84, "small": 70}[quality])
            p.unlink()


def _page_lines(page):
    """The lines of a PDF page: [y, left, right, [(text, size, bold, italic)]]."""
    lines = []

    def seen(text, cm, tm, font, size):
        text = "".join(c for c in text.replace("\n", " ") if c >= " " or c == "\t")
        if not text.strip() and not (lines and text):
            return
        a, b = tm[0] * cm[0] + tm[1] * cm[2], tm[0] * cm[1] + tm[1] * cm[3]
        x, y = tm[4] * cm[0] + tm[5] * cm[2] + cm[4], tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
        size = max(4, min(96, round(abs(size) * ((a * a + b * b) ** .5 or 1) * 2) / 2))
        name = str((font or {}).get("/BaseFont", "")).lower()
        run = (text, size, "bold" in name or "black" in name, "italic" in name or "oblique" in name)
        if lines and (not text.strip() or abs(lines[-1][0] - y) < size * .5):
            lines[-1][3].append(run if text.strip() else (text, *lines[-1][3][-1][1:]))
            lines[-1][2] = max(lines[-1][2], x + len(text) * size * .5)
        else:
            lines.append([y, x, x + len(text) * size * .5, [run]])
    page.extract_text(visitor_text=seen)
    return lines


def _paragraphs(lines):
    """Lines that belong together become one paragraph again, so Word can wrap them."""
    out, wide, last = [], max((l[2] for l in lines), default=0), None
    for l in lines:
        size = l[3][0][1]
        same = last and out and abs(last[3][-1][1] - size) < 1 and last[3][-1][2] == l[3][0][2] and 0 < last[0] - l[0] < size * 1.75 and last[2] > wide * .72 and abs(last[1] - l[1]) < size * 3 \
            and not re.match(r"\s*([\u2022\u25cf\u25aa\-\u2013*]|\d{1,3}[.)])\s", l[3][0][0])
        if same:
            t = out[-1][-1][0]
            if re.search(r"[a-z]-\s*$", t) and re.match(r"\s*[a-z]", l[3][0][0]):
                out[-1][-1] = (t.rstrip()[:-1], *out[-1][-1][1:])
            elif not t.endswith(" "):
                out[-1][-1] = (t + " ", *out[-1][-1][1:])
            out[-1] += l[3]
        else:
            out.append(list(l[3]))
        last = l
    return out


def _docx(src, to, box, tell):
    """A Word document from a PDF: its words with their sizes, bold and italic, its pictures, and a new page where it had one.
    Tables and columns become plain paragraphs. A page that is only a picture is read by Windows' text recognition."""
    from PIL import Image
    r, eyes = _open_pdf(src), finder.Ocr(lambda: not box["stop"], box.get("procs"))
    said = lambda t: html.escape("".join(c for c in t if c in "\t\n" or " " <= c < "\ud800" or "\ue000" <= c <= "\ufffd" or c > "\uffff"), quote=False)
    para = lambda runs: "<w:p>" + "".join(f'<w:r><w:rPr>{"<w:b/>" if b else ""}{"<w:i/>" if i else ""}<w:sz w:val="{int(s * 2)}"/></w:rPr><w:t xml:space="preserve">{said(t)}</w:t></w:r>' for t, s, b, i in runs) + "</w:p>"
    body, links, found = [], [], False
    try:
        with zipfile.ZipFile(to, "w", zipfile.ZIP_DEFLATED) as z:
            for n, page in enumerate(r.pages):
                if box["stop"]:
                    return
                if n:
                    body.append('<w:p><w:r><w:br w:type="page"/></w:r></w:p>')
                paras = _paragraphs(_page_lines(page))
                scan = sum(len(t.strip()) for p in paras for t, *_ in p) < 5
                if scan:
                    paras = [[(x, 11, False, False)] for x in eyes.page(str(src), n).split("\n") if x.strip()]
                found = found or bool(paras)
                body += map(para, paras)
                room = max(72, float(page.mediabox.width) - 144)
                for k in ([] if scan and paras else list(page.images.keys())[:200]):
                    try:
                        im = page.images[k].image
                        if im is None or min(im.size) < 24:
                            continue
                        im = im.convert("RGBA" if im.mode in ("RGBA", "LA", "PA") else "RGB")
                        im.thumbnail((2400, 2400))
                        kind = "png" if im.mode == "RGBA" else "jpeg"
                        b = io.BytesIO()
                        im.save(b, kind.upper(), **({"quality": 90} if kind == "jpeg" else {}))
                    except Exception:  # one odd picture doesn't cost the rest of the document
                        continue
                    i = len(links) + 1
                    links.append(f'<Relationship Id="p{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/p{i}.{kind}"/>')
                    z.writestr(f"word/media/p{i}.{kind}", b.getvalue(), zipfile.ZIP_STORED)
                    w = min(room, im.width * .75)
                    cx, cy = int(w * 12700), int(w * 12700 * im.height / im.width)
                    body.append(f'<w:p><w:r><w:drawing><wp:inline><wp:extent cx="{cx}" cy="{cy}"/><wp:docPr id="{i}" name="Picture {i}"/><a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic><pic:nvPicPr><pic:cNvPr id="{i}" name="Picture {i}"/><pic:cNvPicPr/></pic:nvPicPr>'
                                f'<pic:blipFill><a:blip r:embed="p{i}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>')
                tell(int((n + 1) / len(r.pages) * 100))
            if not found and not links:
                raise ValueError("Lanes found no words or pictures in that PDF.")
            m = r.pages[0].mediabox
            W, H = int(float(m.width) * 20), int(float(m.height) * 20)
            head, ns = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>', "http://schemas.openxmlformats.org/"
            z.writestr("[Content_Types].xml", f'{head}<Types xmlns="{ns}package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/><Default Extension="jpeg" ContentType="image/jpeg"/>'
                       '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
            z.writestr("_rels/.rels", f'{head}<Relationships xmlns="{ns}package/2006/relationships"><Relationship Id="r1" Type="{ns}officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
            z.writestr("word/_rels/document.xml.rels", f'{head}<Relationships xmlns="{ns}package/2006/relationships">{"".join(links)}</Relationships>')
            z.writestr("word/document.xml", f'{head}<w:document xmlns:w="{ns}wordprocessingml/2006/main" xmlns:r="{ns}officeDocument/2006/relationships" xmlns:wp="{ns}drawingml/2006/wordprocessingDrawing" xmlns:a="{ns}drawingml/2006/main" xmlns:pic="{ns}drawingml/2006/picture"><w:body>{"".join(body)}'
                       f'<w:sectPr><w:pgSz w:w="{W}" w:h="{H}"/><w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" w:header="720" w:footer="720" w:gutter="0"/></w:sectPr></w:body></w:document>')
    finally:
        eyes.close()


def convert(src, part, kind, to, quality, box, tell):
    """Make `part` (a file, or a folder of pages) out of a document. Raises ValueError with the reason in plain words."""
    ext, h = src.suffix[1:].lower(), have()
    if to == "TXT":
        t = words(src, ext, box, tell)
        if not t.strip() and not box["stop"]:
            raise ValueError("Lanes found no words in that file.")
        part.write_text(t, encoding="utf-8")
    elif kind == "pdf" and to == "DOCX":
        _docx(src, part, box, tell)
    elif kind == "pdf":
        _pages(src, part, to, quality, box, tell)
    elif to == "PDF" and ext in ("txt", "md", "html", "htm") and h["edge"]:
        with tempfile.TemporaryDirectory(prefix="lanes-doc-", ignore_cleanup_errors=True) as tmp:
            page = Path(tmp, "page.html")
            if ext in ("html", "htm"):  # a copy that may not run scripts, and still finds its pictures
                page.write_text(f"<!doctype html><meta charset=utf-8><meta http-equiv=Content-Security-Policy content=\"script-src 'none'; object-src 'none'; frame-src 'none'\"><base href=\"{html.escape(src.parent.as_uri())}/\">" + finder._plain(src, None), encoding="utf-8")
            else:
                page.write_text(f"<!doctype html><meta charset=utf-8><title>{html.escape(src.stem)}</title><style>@page{{margin:20mm}}pre{{font:11pt/1.5 'Segoe UI',sans-serif;white-space:pre-wrap;overflow-wrap:anywhere;margin:0}}</style><pre>{html.escape(finder._plain(src, None))}</pre>", encoding="utf-8")
            _by_edge(page, part, box)
    elif h[APPS[kind]]:
        code = "PDF" if kind == "sheet" and to == "PDF" else {"doc": WORD, "sheet": EXCEL, "slides": POINT}[kind][to]
        _by_office(APPS[kind], src, part, code, box)
    elif h["libre"]:
        _by_libre(src, part, box)
    else:
        raise ValueError("That needs Microsoft Office or LibreOffice. LibreOffice is free: get it on this page.")
