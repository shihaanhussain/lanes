"""Downloads: save a video or its sound from a link, with yt-dlp (Unlicense, github.com/yt-dlp/yt-dlp).

yt-dlp runs in its own process per download (worker_main), at most three at once, and only ever writes to the folder the user
chose. It is given no browser cookies, no sign-in and no way to run other commands. Copy-protected video isn't
supported. A download is built in a hidden folder beside its destination and moved out when it is whole.

ffmpeg (joining the best picture and sound, making MP3) and Deno or Node (some YouTube videos) are used when the PC
has them; without them the simpler choices still work."""
import json, os, re, shutil, subprocess, sys, threading, time, uuid
from pathlib import Path
from urllib.parse import urlsplit

import store

NOWIN = 0x08000000
KEEP = 40
LIST_MAX = 50
QUALITY = {"best": 0, "2160": 2160, "1440": 1440, "1080": 1080, "720": 720, "480": 480}
KINDS = {*QUALITY, "sound"}
VIDEO = ("mp4", "mkv", "webm")
SOUND = ("mp3-320", "mp3-192", "mp3-128", "m4a", "opus", "flac", "wav")
SUBS = re.compile(r"[A-Za-z0-9-]{1,24}")  # a subtitle language, like en or pt-BR
AS_IS = "original"  # as the site has it: all there is without ffmpeg, and always offered for sound


def formats(kind, ffmpeg):
    """The file formats on offer for a kind; the first is the usual one."""
    if not ffmpeg:
        return (AS_IS,)
    return (*SOUND, AS_IS) if kind == "sound" else VIDEO
JOBS = []  # newest last: {id, url, title, kind, folder, state, pct, speed, eta, size, file, error, t}
_LOCK, _NAME = threading.Lock(), threading.Lock()
AT_ONCE = 3
_RUN = {"procs": {}, "threads": set()}  # job id: its yt-dlp process
busy = [lambda: False]  # set by lanes_app: a game is on


def check_url(url):
    """The link, tidied, or ValueError in plain words."""
    u = str(url or "").strip()
    if "://" not in u and re.match(r"^[\w-]+(\.[\w-]+)+/", u):
        u = "https://" + u
    try:
        host = (urlsplit(u).hostname or "").lower()
    except ValueError:
        host = ""
    if not re.match(r"(?i)^https?://", u) or "." not in host or len(u) > 2000 or re.search(r"\s", u):
        raise ValueError("Paste a full web link, like https://…")
    if host.endswith((".local", ".lan", ".internal")) or re.fullmatch(r"[\d.]+", host) or ":" in host:
        raise ValueError("Lanes only downloads from public websites.")
    return u


def folder():
    import junk
    f = store.get("dl_folder")
    return f if isinstance(f, str) and os.path.isdir(f) else str(junk.downloads())


def set_folder(path):
    if not os.path.isabs(str(path or "")) or not os.path.isdir(path):
        return "That folder isn't there."
    store.put("dl_folder", os.path.abspath(path))
    return ""


def tools():
    """{"ffmpeg": path or None, "js": {"deno"|"node": path}}: what this PC has."""
    js = {n: p for n in ("deno", "node") if (p := shutil.which(n))}
    ff = shutil.which("ffmpeg")
    return {"ffmpeg": ff if ff and shutil.which("ffprobe") else None, "js": js}


def version():
    try:
        from importlib.metadata import version as v
        return v("yt-dlp")
    except Exception:
        return ""


# ---------- the yt-dlp process ----------
def plain_error(msg):
    """yt-dlp's message in plain words."""
    m = re.sub(r"\x1b\[[0-9;]*m", "", str(msg)).strip()
    m = re.sub(r"^(ERROR:\s*)?(\[[^\]]+\]\s*)?([\w-]{6,20}:\s+)?", "", m)
    low = m.lower()
    for words, say in (
            (("subtitles",), "The subtitles couldn't be fetched. Try without them."),
            (("unsupported url",), "That site or page isn't supported."),
            (("drm",), "That video is copy-protected, so it can't be saved."),
            (("confirm you're not a bot", "confirm you’re not a bot", "login required", "sign in", "log in", "cookies", "members-only"),
             "The site wants a sign-in for that one. Lanes doesn't use your logins."),
            (("private video", "video is private"), "That video is private."),
            (("not available in your country", "geo restrict", "geo-restrict"), "The site blocks that video in your country."),
            (("video unavailable", "has been removed", "http error 404", "http error 410"), "That video isn't there any more."),
            (("requested format is not available",), "The site doesn't offer that quality or format. Pick another."),
            (("getaddrinfo", "timed out", "unable to connect", "connection", "resolve host"), "Couldn't reach the site. Check your connection."),
            (("no space left", "errno 28"), "The drive is full."),
            (("http error 403", "http error 429"), "The site refused the download. Try again later.")):
        if any(w in low for w in words):
            return say
    m = re.split(r";? (please report|confirm you are on|see  ?http)", m, maxsplit=1, flags=re.I)[0].strip()
    return (m[:200] or "The download didn't work.") + ("" if m.endswith((".", "!")) else ".")


def options(job, tell):
    """yt-dlp's settings for one job. No config files are read and nothing outside this list is turned on."""
    have, kind = job["tools"], job["kind"]
    o = {"quiet": True, "no_warnings": True, "noprogress": True, "color": "never", "noplaylist": True, "socket_timeout": 25,
         "retries": 5, "fragment_retries": 5, "windowsfilenames": True, "overwrites": False, "cachedir": False,
         "outtmpl": {"default": "%(title).150B [%(id).40B].%(ext)s"}, "js_runtimes": {n: {"path": p} for n, p in have["js"].items()},
         "paths": {"home": job["work"]}, "updatetime": False, "progress_hooks": [tell]}
    if have["ffmpeg"]:
        o["ffmpeg_location"] = have["ffmpeg"]
    top, fmt = QUALITY.get(kind, 0), job.get("fmt") or AS_IS
    res = [f"res:{top}"] if top else ["res"]
    if kind == "sound":
        o["format"] = "ba[acodec=opus]/ba/b" if fmt == "opus" else "ba[ext=m4a]/ba/b" if fmt in ("m4a", AS_IS) else "ba/b"
        if have["ffmpeg"]:  # "best": the sound taken out of the file as it is, for sites with no separate sound
            codec, _, rate = ("best" if fmt == AS_IS else fmt).partition("-")
            o["postprocessors"] = [{"key": "FFmpegExtractAudio", "preferredcodec": codec, "preferredquality": rate or "192"}]
    elif fmt in VIDEO:
        # nothing is encoded again, which would take longer than the video: the parts are put in the format asked for
        o["format"] = "bv*[ext=webm]+ba[ext=webm]/b[ext=webm]" if fmt == "webm" else "bv*+ba/b"
        o["format_sort"] = res + ["fps"] + (["vcodec:h264", "acodec:aac"] if fmt == "mp4" else [])  # what most players know
        o["merge_output_format"] = fmt
        o["postprocessors"] = [{"key": "FFmpegVideoRemuxer", "preferedformat": fmt}]
    else:
        o["format"] = "b"
        o["format_sort"] = res + ["ext:mp4:m4a"]
    if have["ffmpeg"]:
        after = o.setdefault("postprocessors", [])
        if job.get("subs") and kind != "sound":
            o.update(writesubtitles=True, writeautomaticsub=True, subtitleslangs=[job["subs"]], subtitlesformat="vtt/srt/best")
            after.append({"key": "FFmpegEmbedSubtitle"})
        if job.get("tags"):
            after.append({"key": "FFmpegMetadata", "add_chapters": True, "add_metadata": True})
            if fmt.partition("-")[0] in ("mp3", "m4a", "mp4", "mkv"):  # the formats ffmpeg can put a cover in
                o["writethumbnail"] = True
                after += [{"key": "FFmpegThumbnailsConvertor", "format": "jpg", "when": "before_dl"}, {"key": "EmbedThumbnail"}]
    return o


def _say(**k):
    print(json.dumps(k), flush=True)


def _probe(job):
    import yt_dlp
    o = options({**job, "work": "."}, lambda d: None)
    o.update(extract_flat="in_playlist", playlistend=LIST_MAX, skip_download=True, noplaylist=job.get("one", True))
    for k in ("format", "format_sort", "postprocessors", "merge_output_format"):
        o.pop(k, None)
    with yt_dlp.YoutubeDL(o) as y:
        i = y.sanitize_info(y.extract_info(job["url"], download=False, process=True)) or {}
    if i.get("_type") == "playlist":
        items = [{"url": e.get("url") or e.get("webpage_url"), "title": (e.get("title") or "Untitled")[:200], "secs": e.get("duration")}
                 for e in i.get("entries") or [] if e and (e.get("url") or e.get("webpage_url"))]
        return _say(ok=True, list=True, title=(i.get("title") or "Playlist")[:200], items=items, total=i.get("playlist_count") or len(items))
    if i.get("is_live"):
        return _say(ok=False, error="That's a live stream. Try again when it has ended.")
    fs = i.get("formats") or [i]
    heights = sorted({f["height"] for f in fs if f.get("height") and f.get("vcodec") != "none"
                      and (job["tools"]["ffmpeg"] or f.get("acodec") != "none")}, reverse=True)
    subs = [[k, (v[0].get("name") or k)[:60]] for k, v in (i.get("subtitles") or {}).items() if v and k != "live_chat"]
    subs += [[k, (v[0].get("name") or k)[:50] + ", automatic"] for k, v in (i.get("automatic_captions") or {}).items() if v and k.endswith("-orig")]
    _say(ok=True, list=False, subs=[s for s in subs if SUBS.fullmatch(s[0])][:60], title=(i.get("title") or "Untitled")[:200], by=(i.get("uploader") or i.get("channel") or "")[:100],
         secs=i.get("duration"), site=(i.get("extractor_key") or "")[:40], heights=heights[:12])


def _download(job):
    import yt_dlp
    last = [0.0]

    def tell(d):
        if d.get("status") != "downloading" or time.monotonic() - last[0] < 0.4:
            return
        last[0] = time.monotonic()
        total, got = d.get("total_bytes") or d.get("total_bytes_estimate") or 0, d.get("downloaded_bytes") or 0
        if total and total > shutil.disk_usage(job["work"]).free + got:
            raise yt_dlp.utils.DownloadError("No space left on the drive")
        _say(pct=round(min(99.0, got / total * 100), 1) if total else None, speed=d.get("speed"), eta=d.get("eta"), size=total or got)
    with yt_dlp.YoutubeDL(options(job, tell)) as y:
        i = y.extract_info(job["url"], download=True)
    if i.get("_type") == "playlist":
        i = next((e for e in i.get("entries") or [] if e), {})
    files = [d.get("filepath") for d in i.get("requested_downloads") or [] if d.get("filepath")]
    _say(done=True, title=(i.get("title") or "")[:200], file=files[-1] if files else None)


def worker_main():
    """The yt-dlp process: one job as JSON on its input, progress as JSON lines on its output."""
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    job = json.loads(sys.stdin.readline())

    def leave():  # Lanes closed or cancelled: its end of the pipe is gone
        sys.stdin.read()
        os._exit(1)
    threading.Thread(target=leave, daemon=True).start()
    try:
        (_probe if job["do"] == "probe" else _download)(job)
    except Exception as e:
        _say(ok=False, error=plain_error(e))
    sys.stdout.flush()
    os._exit(0)


# ---------- the queue, from Lanes' side ----------
def _start(job):
    cmd = [sys.executable, "--fetch"] if getattr(sys, "frozen", False) else [sys.executable, "-B", os.path.abspath(__file__), "--fetch"]
    env = {**os.environ, "YTDLP_NO_PLUGINS": "1"}
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8",
                         creationflags=NOWIN | 0x4000, env=env)
    p.stdin.write(json.dumps(job) + "\n")
    p.stdin.flush()
    return p


def _end(p):
    """End a worker and the ffmpeg it started."""
    import psutil
    try:
        kids = psutil.Process(p.pid).children(recursive=True)
    except psutil.Error:
        kids = []
    for x in [*kids, p]:
        try:
            x.kill()
        except (psutil.Error, OSError):
            pass


def probe(url):
    """What is behind a link: a video {title, by, secs, heights} or a list {title, items}. {"error"} if nothing."""
    try:
        u = check_url(url)
    except ValueError as e:
        return {"error": str(e)}
    p, out = _start({"do": "probe", "url": u, "tools": tools(), "kind": "best"}), {}
    t = threading.Timer(75, _end, [p])
    t.start()
    try:
        for line in p.stdout:
            try:
                out = json.loads(line)
            except ValueError:
                pass
    finally:
        t.cancel()
        p.wait()
        p.stdin.close()
    if not out.get("ok"):
        return {"error": out.get("error") or "The site took too long to answer. Try again."}
    return {**out, "url": u}


def add(url, kind="best", title="", fmt="", subs="", tags=True):
    """Queue one download. "" when added, else why not. fmt: one of formats(kind), or "" for the usual one."""
    try:
        u = check_url(url)
    except ValueError as e:
        return str(e)
    if kind not in KINDS:
        return "Pick a quality."
    offered = formats(kind, tools()["ffmpeg"])
    fmt = fmt or offered[0]
    if fmt not in offered:
        return "That format needs ffmpeg on this PC." if fmt in VIDEO + SOUND and offered == (AS_IS,) else "Pick a format."
    if subs and not SUBS.fullmatch(str(subs)):
        return "Pick a subtitle language."
    with _LOCK:
        if any(j["url"] == u and j["kind"] == kind and j["fmt"] == fmt and j["state"] in ("waiting", "running") for j in JOBS):
            return "It's already in the list."
        JOBS.append({"id": uuid.uuid4().hex[:12], "url": u, "title": str(title or u)[:200], "kind": kind, "fmt": fmt, "subs": str(subs or ""), "tags": bool(tags), "folder": folder(),
                     "state": "waiting", "pct": None, "speed": None, "eta": None, "size": 0, "file": None, "error": None, "t": time.time()})
        done = [j for j in JOBS if j["state"] not in ("waiting", "running")]
        for j in done[:max(0, len(done) - KEEP)]:
            JOBS.remove(j)
        if len(_RUN["threads"]) < AT_ONCE:
            t = threading.Thread(target=_loop, daemon=True, name="downloads")
            _RUN["threads"].add(t)
            t.start()
    return ""


def _loop():
    while True:
        with _LOCK:
            job = next((j for j in JOBS if j["state"] == "waiting"), None)
            if not job:
                _RUN["threads"].discard(threading.current_thread())
                return
            if not busy[0]():
                job["state"] = "running"
        if job["state"] != "running":  # a game is on: wait for it to end
            time.sleep(2)
            continue
        try:
            _one(job)
        except Exception as e:
            job.update(state="failed", error=plain_error(e))


def _free_name(dest):
    """A name that isn't taken: "name (2).mp4"."""
    p, n = Path(dest), 2
    while os.path.lexists(p):
        p = Path(dest).with_name(f"{Path(dest).stem} ({n}){Path(dest).suffix}")
        n += 1
    return p


def _one(job):
    work = os.path.join(job["folder"], f".lanes-{job['id']}")  # on the same drive, so finishing is only a rename
    for old in Path(job["folder"]).glob(".lanes-*"):  # part files left by a crash or a power cut
        if re.fullmatch(r"\.lanes-[0-9a-f]{12}", old.name) and time.time() - old.stat().st_mtime > 86400:
            shutil.rmtree(old, ignore_errors=True)
    os.makedirs(work)
    try:
        import ctypes
        ctypes.windll.kernel32.SetFileAttributesW(work, 0x2)
        p = _start({"do": "get", "url": job["url"], "kind": job["kind"], "fmt": job["fmt"], "subs": job["subs"], "tags": job["tags"], "work": work, "tools": tools()})
        with _LOCK:
            _RUN["procs"][job["id"]] = p
            gone = job["state"] != "running"  # cancelled in the moment before it started
        if gone:
            _end(p)
        end = {}
        for line in p.stdout:
            try:
                m = json.loads(line)
            except ValueError:
                continue
            if "pct" in m:
                job.update({k: m[k] for k in ("pct", "speed", "eta", "size")})
            else:
                end = m
        p.wait()
        p.stdin.close()
        if job["state"] == "cancelled":
            return
        src = end.get("file")
        if end.get("done") and src and os.path.isfile(src) and os.path.dirname(os.path.realpath(src)) == os.path.realpath(work):
            with _NAME:  # two downloads finishing together mustn't pick the same name
                dest = _free_name(os.path.join(job["folder"], os.path.basename(src)))
                os.rename(src, dest)
            job.update(state="done", pct=100, file=str(dest), size=os.path.getsize(dest), title=end.get("title") or job["title"])
        else:
            job.update(state="failed", error=end.get("error") or "The download stopped before it was finished.")
    finally:
        with _LOCK:
            _RUN["procs"].pop(job["id"], None)
        shutil.rmtree(work, ignore_errors=True)  # only this job's own part files


def cancel(job_id):
    with _LOCK:
        j = next((x for x in JOBS if x["id"] == job_id), None)
        if not j or j["state"] not in ("waiting", "running"):
            return False
        j["state"] = "cancelled"
        p = _RUN["procs"].get(job_id)
    if p:
        _end(p)
    return True


def forget(job_id):
    """Take a finished entry off the list. The file stays."""
    with _LOCK:
        JOBS[:] = [j for j in JOBS if j["id"] != job_id or j["state"] in ("waiting", "running")]


def stop():
    """Lanes is closing: end the download and clear its part files."""
    with _LOCK:
        for j in JOBS:
            if j["state"] in ("waiting", "running"):
                j["state"] = "cancelled"
        procs, threads = list(_RUN["procs"].values()), list(_RUN["threads"])
    for p in procs:
        _end(p)
    end = time.monotonic() + 4
    for t in threads:
        t.join(max(0, end - time.monotonic()))


def state():
    have = tools()
    with _LOCK:
        jobs = [dict(j) for j in reversed(JOBS)]
    for j in jobs:
        j["gone"] = j["state"] == "done" and not os.path.exists(j["file"] or "")
    return {"jobs": jobs, "folder": folder(), "ffmpeg": bool(have["ffmpeg"]), "js": bool(have["js"]), "version": version(),
            "formats": {"video": formats("best", have["ffmpeg"]), "sound": formats("sound", have["ffmpeg"])},
            "held": any(j["state"] == "waiting" for j in jobs) and bool(busy[0]())}


def reveal(job_id):
    j = next((x for x in JOBS if x["id"] == job_id), None)
    if not j or not j["file"] or not os.path.isfile(j["file"]):
        return False
    subprocess.Popen(f'explorer.exe /select,"{j["file"]}"')
    return True


if __name__ == "__main__" and sys.argv[1:2] == ["--fetch"]:
    worker_main()
