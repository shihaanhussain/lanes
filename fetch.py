"""Downloads: any file from a link (filedl), or a video or its sound with yt-dlp (Unlicense, github.com/yt-dlp/yt-dlp).

Each download has its own process (worker_main), at most three at once, and only ever writes to the folder the user
chose. yt-dlp is given no browser cookies, no sign-in and no way to run other commands. Copy-protected video isn't
supported. A download is built in a hidden folder beside its destination and moved out when it is whole. The list and
the part files stay when Lanes closes, so downloads carry on the next time it opens.

ffmpeg (joining the best picture and sound, making MP3) and Deno or Node (some YouTube videos) are used when the PC
has them; without them the simpler choices still work."""
import contextlib, hashlib, ipaddress, json, mimetypes, os, re, shutil, socket, subprocess, sys, threading, time, urllib.error, uuid
from pathlib import Path
from urllib.parse import urlsplit

import dltools, filedl, store, reddit, siteview, worker

NOWIN = 0x08000000
KEEP = 40
LIST_MAX = 50
QUALITY = {"best": 0, "2160": 2160, "1440": 1440, "1080": 1080, "720": 720, "480": 480}
KINDS = {*QUALITY, "sound", "file"}  # file: whatever the link itself is
VIDEO = ("mp4", "mkv", "webm")
SOUND = ("mp3-320", "mp3-192", "mp3-128", "m4a", "opus", "flac", "wav")
SUBS = re.compile(r"[A-Za-z0-9-]{1,24}")  # a subtitle language, like en or pt-BR
AS_IS = "original"  # as the site has it: all there is without ffmpeg, and always offered for sound


def formats(kind, ffmpeg):
    """The file formats on offer for a kind; the first is the usual one."""
    if not ffmpeg or kind == "file":
        return (AS_IS,)
    return (*SOUND, AS_IS) if kind == "sound" else VIDEO


JOBS = []  # newest last: {id, url, title, kind, fmt, subs, tags, auto, at, folder, state, pct, speed, eta, size, resume, file, error, t}
STATES = ("waiting", "running", "paused", "done", "failed", "cancelled")
LIVE = ("waiting", "running", "paused")
_LOCK, _NAME, _SAVE = threading.RLock(), threading.Lock(), threading.Lock()
AT_ONCE = 3
LIMITS = (0, 1, 2, 5, 10, 20, 50)  # MB a second, 0 for none
GAME = ("slow", "pause", "off")  # while a game is on: at most 1 MB a second, stopped, or no change
_RUN = {"procs": {}, "threads": {}, "sent": {}, "share": 0, "manager": None, "closing": False, "loaded": False, "after": "", "power": None}
_WAKE = threading.Event()
_TOOLS = {"t": -99.0, "v": None}
busy = [lambda: False]  # set by lanes_app: a game is on
power = [lambda what: ""]  # set by lanes_app: sleep or shut down, "" or why not
warn = [lambda: None]  # set by lanes_app: show the window, as the countdown has begun
AFTER = ("", "sleep", "off")  # once everything has finished
GRACE = 60  # seconds to say no
SUMS = {32: "md5", 40: "sha1", 64: "sha256", 96: "sha384", 128: "sha512"}  # by how many digits a checksum has
SUM_TEXT_MAX = 65536


def check_url(url):
    """The link, tidied, or ValueError in plain words."""
    u = str(url or "").strip()
    if "://" not in u and re.match(r"^[\w-]+(\.[\w-]+)+/", u):
        u = "https://" + u
    bad = "Paste a full web link, like https://…"
    if len(u) > 2000 or re.search(r"[\s\\\x00-\x1f\x7f]|%(?![0-9a-fA-F]{2})", u):
        raise ValueError(bad)
    try:
        parts = urlsplit(u)
        host = (parts.hostname or "").encode("idna").decode("ascii").lower().removesuffix(".")
        port = parts.port
    except (UnicodeError, ValueError):
        raise ValueError(bad) from None
    if (parts.scheme not in ("http", "https") or parts.username is not None or port == 0
            or parts.netloc.endswith(":") or "." not in host or len(host) > 253
            or not all(re.fullmatch(r"[a-z0-9_-]{1,63}", label) for label in host.split("."))):
        raise ValueError(bad)
    if (host.endswith((".local", ".lan", ".internal", ".localhost", ".home.arpa"))
            or re.fullmatch(r"(?:0x[a-f0-9]+|\d+)(?:\.(?:0x[a-f0-9]+|\d+))*", host)):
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
    """{"ffmpeg": path or None, "js": {"deno"|"node": path}, "blocked": ffmpeg is there but Windows won't run it}."""
    if time.monotonic() - _TOOLS["t"] > 5:
        ff = dltools.find("ffmpeg")
        ok = bool(ff and dltools.find("ffprobe") and dltools.runs(ff))
        js = {n: p for n in ("deno", "node") if (p := dltools.find(n) if n == "deno" else shutil.which(n))}
        _TOOLS.update(t=time.monotonic(), v={"ffmpeg": ff if ok else None, "js": js, "blocked": bool(ff) and not dltools.runs(ff)})
    return _TOOLS["v"]


def prefs():
    n, g = store.get("dl_limit"), store.get("dl_game")
    return {"limit": n if n in LIMITS else 0, "game": g if g in GAME else "slow"}


def set_prefs(limit, game):
    if limit not in LIMITS or game not in GAME:
        return False
    store.put("dl_limit", limit)
    store.put("dl_game", game)
    _WAKE.set()
    return True


def version():
    return dltools.newer()[0] or dltools.bundled()


# ---------- a download's own process ----------
def plain_error(msg, *, instagram=False):
    """yt-dlp's message in plain words."""
    m = re.sub(r"\x1b\[[0-9;]*m", "", str(msg)).strip()
    m = re.sub(r"^(ERROR:\s*)?(\[[^\]]+\]\s*)?([\w-]{6,20}:\s+)?", "", m)
    if re.search(r"(?i)https?://[^/\s]+@|proxy-authorization", m) or os.environ.get("LANES_PROXY") and "proxy" in m.lower():
        return "Check the download proxy."
    low = m.lower()
    # Keep providers' normal login guidance, except where an Instagram denial
    # must not offer the interactive window as a remedy.
    if instagram:
        if "private video" in low or "video is private" in low:
            return "That video is private."
        if "has been removed" in low or "http error 404" in low or "http error 410" in low:
            return "That isn't there any more."
        if "not available in your country" in low or "geo restrict" in low or "geo-restrict" in low:
            return "The site blocks that video in your country."
    for words, say in (
            (("certificate",), "The site's security certificate isn't valid, so Lanes didn't download from it."),
            (("cannot find the path", "device is not ready", "no such file"), "The folder it saves to isn't there. Reconnect the drive or pick another folder."),
            (("subtitles",), "The subtitles couldn't be fetched. Try without them."),
            (("unsupported url",), "That site or page isn't supported."),
            (("drm",), "That video is copy-protected, so it can't be saved."),
            (("confirm you're not a bot", "confirm you’re not a bot", "http error 401", "login required", "sign in", "log in", "cookies", "members-only"),
             "The site wants a sign-in for that one. Lanes doesn't use your logins."),
            (("private video", "video is private"), "That video is private."),
            (("not available in your country", "geo restrict", "geo-restrict"), "The site blocks that video in your country."),
            (("video unavailable", "has been removed", "http error 404", "http error 410"), "That isn't there any more."),
            (("requested format is not available",), "The site doesn't offer that quality or format. Pick another."),
            (("getaddrinfo", "timed out", "unable to connect", "connection", "resolve host"), "Couldn't reach the site. Check your connection."),
            (("no space left", "errno 28"), "The drive is full."),
            (("http error 403", "http error 429"), "The site refused the download. Try again later."),
            (("http error 5",), "The site has a problem right now. Try again later.")):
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
    if proxy := os.environ.get("LANES_PROXY"):
        o.update(proxy=proxy, hls_prefer_native=True)
    if job.get("ref"):
        o["http_headers"] = {"Referer": job["ref"]}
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


def _sniff(url):
    """What the link itself is, or None when it can't be told and yt-dlp should look."""
    try:
        f = filedl.sniff(url)
    except UnicodeError:
        return None
    except ValueError:  # sent on to an address Lanes doesn't download from
        raise
    except Exception:
        return None
    if f["page"]:
        return None
    kind = f["type"] if f["type"].startswith(("video/", "audio/")) else mimetypes.guess_type(f["name"])[0] or ""
    return {**f, "media": kind.startswith(("video/", "audio/"))}


def _probe(job):
    f = _sniff(job["url"])
    if f:
        return _say(ok=True, list=False, file=True, media=f["media"], title=f["name"], size=f["total"], resume=bool(f["ranges"] and f["same"]),
                    by="", secs=None, site=(urlsplit(f["url"]).hostname or "")[:60], heights=[], subs=[])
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


def _download(job, pace):
    if job["kind"] == "file" or job.get("auto") and (
            Path(job["work"], "data.part").is_file() or (f := _sniff(job["url"])) and not (f["media"] and job["kind"] == "sound")):
        try:
            part, name = filedl.run(job["url"], job["work"], _say, pace)
        except filedl.RecoveryBlocked:
            _say(title=job["title"], resume=False)
            raise
        return _say(done=True, title=name, file=part, name=name)
    import yt_dlp
    last, had = [0.0], [None]

    def tell(d):
        got = d.get("downloaded_bytes") or 0
        if d.get("status") == "downloading":  # the speed limit: wait here, between two blocks
            if had[0] is not None and got > had[0]:
                pace.take(min(got - had[0], 8 << 20))
            had[0] = got
        if d.get("status") != "downloading" or time.monotonic() - last[0] < 0.4:
            return
        last[0] = time.monotonic()
        total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
        if total and total > shutil.disk_usage(job["work"]).free + got:
            raise yt_dlp.utils.DownloadError("No space left on the drive")
        _say(pct=round(min(99.0, got / total * 100), 1) if total else None, speed=d.get("speed"), eta=d.get("eta"), size=total or got)
    with yt_dlp.YoutubeDL(options(job, tell)) as y:
        vid = reddit.video_id(job["url"]) or job.get("ref") and hashlib.sha1(job["url"].encode()).hexdigest()[:8]
        if vid:  # the file server knows the video's address only, not its name
            media = {**y.extract_info(job["url"], download=False, process=False),
                     "id": vid, "title": job.get("title") or vid}
            if (post := siteview.instagram_post(job.get("ref"))) and siteview.instagram_video(job["url"]):
                # FFmpegMetadata writes webpage_url to purl and comment. Keep
                # signed transport addresses out of the user's exported file.
                media.update(webpage_url=post, original_url=post, title=_post_label(job.get("title")))
            i = y.process_ie_result(media, download=True)
        else:
            i = y.extract_info(job["url"], download=True)
    if i.get("_type") == "playlist":
        i = next((e for e in i.get("entries") or [] if e), {})
    files = [d.get("filepath") for d in i.get("requested_downloads") or [] if d.get("filepath")]
    _say(done=True, title=(i.get("title") or "")[:200], file=files[-1] if files else None)


def _public_address(address):
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast and not ip.is_reserved


def _only_public():
    """Install only in the disposable direct worker. Check all DNS results, then the actual endpoint."""
    resolve = socket.getaddrinfo
    denied = "Lanes only downloads from public websites."

    def checked(*args, **kwargs):
        rows = resolve(*args, **kwargs)
        if not rows or not all(_public_address(row[4][0]) for row in rows):
            raise OSError(denied)
        return rows

    def check(event, args):
        if event == "socket.connect" and isinstance(args[1], tuple) and not _public_address(args[1][0]):
            raise OSError(denied)

    socket.getaddrinfo = checked
    sys.addaudithook(check)


def _only_relay(proxy):
    """In this worker only, refuse direct Python lookups and connections, even on retries."""
    port = urlsplit(proxy).port

    def check(event, args):
        if event in ("socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr"):
            if args[0] != "127.0.0.1":
                raise OSError("Use the download proxy.")
        elif event in ("socket.connect", "socket.sendto"):
            if args[1] != ("127.0.0.1", port):
                raise OSError("Use the download proxy.")
        elif event == "subprocess.Popen":
            # A media helper may ignore HTTP_PROXY. Only let it work on local files.
            if re.search(r"(?i)\b(?:https?|ftp|rt[msp]p?s?|udp|tcp|srt)://", str(args[1])):
                raise OSError("That stream needs a direct connection.")

    sys.addaudithook(check)


def worker_main():
    """A download's process: one job as JSON on its input, then speed limits; progress as JSON lines on its output."""
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    if proxy := os.environ.get("LANES_PROXY"):
        _only_relay(proxy)
    else:
        _only_public()
    job = json.loads(sys.stdin.readline())
    pace = filedl.Pace(job.get("limit") or 0)

    def listen():
        for line in sys.stdin:
            pace.set(json.loads(line)["limit"])
        os._exit(1)  # Lanes closed or cancelled: its end of the pipe is gone
    threading.Thread(target=listen, daemon=True).start()
    if job.get("lib"):  # a newer yt-dlp than the one inside Lanes
        sys.path.insert(0, job["lib"])
    try:
        if job["do"] == "trial":
            import compileall, yt_dlp, yt_dlp.version
            compileall.compile_dir(job["lib"], quiet=2)
            _say(ok=os.path.realpath(yt_dlp.__file__).startswith(os.path.realpath(job["lib"])), version=yt_dlp.version.__version__)
        elif job["do"] == "probe":
            _probe(job)
        elif job["do"] == "page":
            _say(ok=True, **filedl.page_files(job["url"]))
        elif job["do"] == "same":
            _say(ok=True, same=filedl.continues(job["url"], job["work"]))
        else:
            _download(job, pace)
    except Exception as e:
        if isinstance(e, urllib.error.HTTPError):
            e.close()
            e = f"HTTP Error {e.code}"
        _say(ok=False, error=plain_error(e, instagram=bool(siteview.instagram_post(job.get("url")))))
    sys.stdout.flush()
    os._exit(0)


# ---------- the queue, from Lanes' side ----------
road = [dict]  # Lanes puts proxies.env here: which way a download's process goes to the internet


def _start(job):
    cmd = [sys.executable, "--fetch"] if getattr(sys, "frozen", False) else [sys.executable, "-B", os.path.abspath(__file__), "--fetch"]
    env = {**os.environ, "YTDLP_NO_PLUGINS": "1"}
    env.pop("LANES_PROXY", None)
    env.update(road[0]())
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8",
                         creationflags=NOWIN | 0x4000, env=env)
    return worker.send_first(p, job)


def _end(p):
    """End a worker and the ffmpeg it started."""
    import psutil
    try:
        if p.poll() is not None:
            return
        me = psutil.Process(p.pid)
        if p.poll() is not None:
            return  # its number was reused during the lookup
        me.suspend()  # so it can't start another one between the count and the end
        kids = me.children(recursive=True)
    except psutil.Error:
        kids = []
    for x in [*kids, p]:
        try:
            x.kill()
        except (psutil.Error, OSError):
            pass


def _finish(p):
    try:
        p.wait(5)  # the output pipe has closed
    except subprocess.TimeoutExpired:
        _end(p)
        p.wait(3)


_checking = 0
DIRECT_ONLY = "This check needs a direct connection. Paste the file link instead."


@contextlib.contextmanager
def checking():
    global _checking
    with _LOCK:
        _checking += 1
    try:
        yield
    finally:
        with _LOCK:
            _checking -= 1


def proxied():
    try:
        return bool(road[0]().get("HTTPS_PROXY"))
    except OSError:
        return True


def outside(host):
    """Is this name out on the internet, and not a device at home behind a public-looking name?"""
    try:
        ips = [r[4][0] for r in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)]
    except (OSError, ValueError):
        return False
    return bool(ips) and all(_public_address(ip) for ip in ips)


@checking()
def _ask(job, limit):
    """One short question to a worker: its last answer, or {}."""
    try:
        p, out = _start(job), {}
    except OSError:
        return {"error": "Couldn't start the download. Check the proxy."}
    t = threading.Timer(limit, _end, [p])
    t.start()
    try:
        for line in p.stdout:
            try:
                out = json.loads(line)
            except ValueError:
                pass
    finally:
        try:
            _finish(p)
        finally:
            t.cancel()
            p.stdin.close()
    return out


def trial(lib):
    """The version of the yt-dlp in this folder if it works here, else ""."""
    out = _ask({"do": "trial", "lib": lib}, 240)
    v = str(out.get("version") or "")
    return ".".join(str(int(x)) for x in v.split(".")) if out.get("ok") and re.fullmatch(r"\d+(\.\d+)+", v) else ""


@checking()
def _post(url):
    if proxied():
        raise ValueError(DIRECT_ONLY)
    return reddit.find(url)


def _instagram_problem(message):
    """Explain the anonymous lookup boundary. Never open a sign-in window automatically."""
    error = str(message or "")
    low = error.casefold()
    if any(tag in low for tag in ("copy-protected", "drm", "private video", "video is private",
                                   "removed", "there any more", "in your country", "certificate", "public websites")):
        return {"error": error, "instagram": True, "canWatch": False}
    if not any(tag in low for tag in ("certain audiences", "available to everyone", "sign-in",
                                      "sign in", "login", "log in", "empty media response",
                                      "no video", "no formats", "registered users")):
        return {"error":error or "Instagram did not respond. Try again later.", "instagram":True, "canWatch":False}
    if proxied():
        return {"error":"Instagram did not offer this post to the downloader. " + DIRECT_ONLY,
                "instagram":True, "canWatch":False}
    if not opener_ready():
        return {"error":"Instagram did not provide a video for this link. Open the Lanes window to check the post.",
                "instagram":True, "canWatch":False}
    return {"error":"Instagram didn't offer this video to Lanes. "
                    "If you can view this post, play its video in Instagram here and close the window to list it. "
                    "Instagram may require sign-in. Lanes won't use your login for downloads.",
            "instagram":True, "canWatch":True}


def probe(url):
    """What is behind a link: a file {file, title, size}, a video {title, by, secs, heights} or a list {title, items}.
    {"error"} if nothing."""
    try:
        u = check_url(url)
    except ValueError as e:
        return {"error": str(e)}
    post = siteview.instagram_post(u)
    u = post or u
    title = ""
    if reddit.ours(u):
        try:
            found = [(check_url(a), t) for a, t in _post(u)]
        except ValueError as e:
            return {"error": str(e)}
        if len(found) > 1:
            return {"ok": True, "list": True, "title": found[0][1][:-2], "items": [{"url": a, "title": t, "secs": None} for a, t in found], "total": len(found), "url": u}
        u, title = found[0]
    out = _ask({"do": "probe", "url": u, "tools": tools(), "kind": "best", "lib": dltools.newer()[1]}, 90)
    if post and out.get("ok") and out.get("list"):
        # A public carousel can mix post links and signed media addresses.
        # Only direct media entries need the post as a Referer and redaction key.
        entries = []
        for item in out.get("items") or ():
            if not isinstance(item, dict):
                continue
            address = item.get("url")
            direct = siteview.instagram_video(address)
            url = address if direct else siteview.instagram_post(address)
            if not url:
                continue
            entry = {"url": url, "title": f"Instagram video {len(entries) + 1}", "secs": item.get("secs")}
            if direct:
                entry["ref"] = post
            entries.append(entry)
        if entries:
            return {"ok": True, "list": True, "instagram": True, "title": "Instagram post",
                    "url": post, "items": entries, "total": len(entries)}
        out = {"error":"No video in this Instagram post."}
    if not out.get("ok"):
        if post and (problem := _instagram_problem(out.get("error"))):
            return problem
        return {"error": out.get("error") or "The site took too long to answer. Try again."}
    if title:
        out.update(title=title, site="Reddit")
    return {**out, "url": u}


@checking()
def watch(url):
    """Show a page until the user closes it, then what it played: {url, title, items: [{url, title, type}], total}, or {"error"}."""
    try:
        u = check_url(url)
    except ValueError as e:
        return {"error": str(e)}
    if proxied():
        return {"error": DIRECT_ONLY}
    if not opener_ready():
        return {"error": "Open Lanes' window first."}
    post = siteview.instagram_post(u)
    seen, items = siteview.opener[0](post or u), []
    if post:
        final = siteview.instagram_post(seen.get("url", ""))
        if not final or final.split("/")[-2] != post.split("/")[-2]:
            return {"error":"Instagram did not leave the requested post open. Return to that post before closing the window.",
                    "instagram":True, "canWatch":True}
    for x in siteview.pick(seen):
        if post and not siteview.instagram_video(x.get("url", "")):
            continue
        try:
            items.append({**x, "url": check_url(x["url"]), "secs": None})
        except ValueError:
            pass
    if post:
        if not items:
            return {"error":"No complete video was available for this post. Photo-only posts, protected videos and "
                            "streams split into parts can't be saved here.",
                    "instagram":True, "canWatch":True}
        return {"ok":True, "list":True, "watched":True, "instagram":True,
                "title":str(seen.get("title") or "Instagram video")[:200], "url":post, "ref":post,
                "items":items, "total":len(items)}
    if not items:
        return {"error": "Lanes saw no video on that page. Open it again, play the video for a few seconds, then close the window. Copy-protected video can't be saved."}
    return {"ok": True, "list": True, "watched": True, "title": str(seen["title"] or "Video")[:200], "url": u, "ref": seen["url"], "items": items, "total": len(items)}


def opener_ready():
    return siteview.opener[0] is not None


def page(url):
    """The files a page links to: {url, title, items: [{url, title, type}], total}, or {"error"}."""
    try:
        u = check_url(url)
    except ValueError as e:
        return {"error": str(e)}
    out = _ask({"do": "page", "url": u}, 60)
    if not out.get("ok"):
        return {"error": out.get("error") or "The site took too long to answer. Try again."}
    return out if out["items"] else {"error": "That page doesn't link to any files Lanes can see. Pages that build their list with scripts show none."}


KEPT = ("id", "url", "title", "kind", "fmt", "subs", "tags", "auto", "at", "folder", "state", "pct", "size", "resume", "file", "error", "t", "ref")


def _post_label(title):
    # Only the generated carousel ordinal may survive in titles or metadata.
    if isinstance(title, str) and re.fullmatch(r"Instagram video [1-9][0-9]?", title):
        return title
    return "Instagram video"


def _redact_post(row):
    """Sanitize a copy, leaving the worker's transport address untouched."""
    post = siteview.instagram_post(row.get("ref", ""))
    if not post or not siteview.instagram_video(row["url"]):
        return
    direct = row["url"]
    row.update(url=post, ref=post, title=_post_label(row.get("title")))
    if row.get("error") and ("http" in row["error"].lower() or "?" in row["error"]):
        row["error"] = "This Instagram video could not be saved. Look up the post again."
    return direct


def _post_history(row):
    """Keep expiring Instagram media addresses out of plaintext download history."""
    direct = _redact_post(row)
    if direct and row["state"] not in ("done","cancelled"):
        try:
            from phone import _seal
            row["post_source"] = _seal(direct.encode("utf8")).hex()
        except (ImportError, OSError, ValueError):
            pass  # The post link remains useful even without a resumable address.


def _post_restore(row):
    post = siteview.instagram_post(row.get("ref", ""))
    if not post or row["url"] != post or row["state"] == "done":
        return
    try:
        from phone import _seal
        blob = row.get("post_source")
        if isinstance(blob,str) and 0 < len(blob) <= 32768:
            direct = _seal(bytes.fromhex(blob), True).decode("utf8")
            if siteview.instagram_video(direct):
                row["url"] = check_url(direct)
                return
    except (ImportError, OSError, ValueError):
        pass
    if row["state"] != "cancelled":
        row.update(state="failed", resume=False, error="Look up the Instagram post again to get a new video link.")


def _save():
    with _SAVE:  # one at a time, so an older list never lands on top of a newer one
        with _LOCK:
            rows = [{**{k: j[k] for k in KEPT}, **({"renewed": j["renewed"]} if j.get("renewed") else {})} for j in JOBS]
        for row in rows:
            _post_history(row)
        store.put("dl_jobs", rows)


def _load():
    """The list from last time, once. What was running carries on."""
    with _LOCK:
        if _RUN["loaded"]:
            return
        _RUN["loaded"] = True
        for r in store.get("dl_jobs") or []:
            try:
                assert re.fullmatch(r"[0-9a-f]{12}", r["id"]) and r["state"] in STATES and r["kind"] in KINDS and os.path.isabs(r["folder"])
                assert r["fmt"] in (*VIDEO, *SOUND, AS_IS) and (not r["subs"] or SUBS.fullmatch(r["subs"])) and check_url(r["url"])
                r = dict(r)
                _post_restore(r)
                JOBS.append({**{k: r[k] for k in KEPT if k != "ref"}, "ref": check_url(r["ref"]) if r.get("ref") else "", "renewed": check_url(r["renewed"]) if r.get("renewed") else "", "at": float(r["at"]), "state": "waiting" if r["state"] == "running" else r["state"], "speed": None, "eta": None})
            except (AssertionError, KeyError, TypeError, ValueError, AttributeError):
                pass


def _work(job):
    return os.path.join(job["folder"], f".lanes-{job['id']}")  # on the same drive, so finishing is only a rename


def _clear(job):
    shutil.rmtree(_work(job), ignore_errors=True)  # only this job's own part files


def _saved(job):
    """A failed file download whose bytes can still be carried on. Only Remove clears it."""
    return (job["kind"] == "file" and job["state"] == "failed"
            and (os.path.isfile(os.path.join(_work(job), "data.json")) or not os.path.isdir(job["folder"])))  # or its drive is away


def _manage():
    """See that the manager runs while anything is left to do. Call with _LOCK held."""
    if not _RUN["manager"] and not _RUN["closing"] and any(j["state"] == "waiting" for j in JOBS):
        _RUN["manager"] = threading.Thread(target=_loop, daemon=True, name="downloads")
        _RUN["manager"].start()
    _WAKE.set()


def start():
    """Lanes has opened: carry on with what was left."""
    _load()
    with _LOCK:
        _RUN["closing"] = False
        _manage()


def add(url, kind="best", title="", fmt="", subs="", tags=True, at=0, auto=False, ref="", *, approved=None, destination=None):
    """Queue one download. "" when added, else why not. fmt: one of formats(kind), or "" for the usual one.
    at: when to start, in seconds since 1970, 0 for now. auto: if the link is a plain file, save that file."""
    _load()
    try:
        u, ref = check_url(url), check_url(ref) if ref else ""  # ref: the page it was played on, which some sites ask for
    except ValueError as e:
        return str(e)
    if (post := siteview.instagram_post(ref)) and siteview.instagram_video(u):
        ref = post
        title = _post_label(title)
    if kind not in KINDS:
        return "Pick a quality."
    offered = formats(kind, tools()["ffmpeg"])
    fmt = fmt or offered[0]
    if fmt not in offered:
        return "That format needs ffmpeg on this PC." if fmt in VIDEO + SOUND and offered == (AS_IS,) else "Pick a format."
    if subs and not SUBS.fullmatch(str(subs)):
        return "Pick a subtitle language."
    if at and not time.time() - 60 < at < time.time() + 8 * 86400:
        return "Pick a time within the next week."
    if reddit.ours(u):  # a post added without a look at it first, as with a list of links
        if approved:
            return "That link is not available."
        try:
            why = [add(a, kind, t, fmt, subs, tags, at, auto) for a, t in _post(u)]
        except ValueError as e:
            return str(e)
        return "" if "" in why else why[0]
    auto = auto or u.startswith("https://i.redd.it/")  # a picture is a plain file
    with _LOCK:
        if approved and not approved():
            return "That request changed."
        if any(j["url"] == u and j["kind"] == kind and j["fmt"] == fmt and j["state"] in LIVE for j in JOBS):
            return "It's already in the list."
        JOBS.append({"id": uuid.uuid4().hex[:12], "url": u, "title": str(title or u)[:200], "kind": kind, "fmt": fmt, "subs": str(subs or ""), "tags": bool(tags),
                     "auto": bool(auto), "ref": ref, "at": float(at or 0), "folder": destination or folder(), "state": "waiting", "pct": None, "speed": None, "eta": None, "size": 0,
                     "resume": True, "file": None, "error": None, "t": time.time()})
        old = [j for j in JOBS if j["state"] not in LIVE and not _saved(j)]
        for j in old[:max(0, len(old) - KEEP)]:
            JOBS.remove(j)
            _clear(j)
        _manage()
    _save()
    return ""


def _loop():
    while True:
        _WAKE.wait(1.5)
        _WAKE.clear()
        try:
            _round()
        except Exception:  # a hiccup in one round: the next one tries again
            pass
        with _LOCK:
            if _RUN["closing"] or not (_RUN["threads"] or any(j["state"] in ("waiting", "running") for j in JOBS)):
                _RUN["manager"] = None
                return


def _round():
    """Stop or slow downloads for a game, start the ones that are due, and share out the speed limit."""
    game, want, halt = bool(busy[0]()), prefs(), []
    with _LOCK:
        if _RUN["closing"]:
            return
        if game and want["game"] == "pause":
            for j in JOBS:
                if j["state"] == "running":
                    j["state"] = "waiting"
                    halt.append(_RUN["procs"].get(j["id"]))
        new = []
        if not game or want["game"] == "off":
            due = [j for j in JOBS if j["state"] == "waiting" and j["at"] <= time.time() and j["id"] not in _RUN["threads"]]
            new = due[:max(0, AT_ONCE - len(_RUN["threads"]))]
        rate = want["limit"] * 1_000_000
        if game and want["game"] == "slow":
            rate = min(rate or 1_000_000, 1_000_000)
        _RUN["share"] = share = rate // max(1, len(_RUN["threads"]) + len(new))
        for j in new:
            j.update(state="running", error=None, speed=None, eta=None)
            _RUN["threads"][j["id"]] = t = threading.Thread(target=_guard, args=(j,), daemon=True)
            try:
                t.start()
            except (RuntimeError, OSError):
                _RUN["threads"].pop(j["id"])
                j.update(state="failed", error="The download couldn't start. Try again.")
        for i, p in _RUN["procs"].items():
            if _RUN["sent"].get(i) != share:
                _RUN["sent"][i] = share
                try:
                    p.stdin.write(json.dumps({"limit": share}) + "\n")
                    p.stdin.flush()
                except (OSError, ValueError):  # it has just ended
                    pass
    for p in halt:
        if p:
            _end(p)
    if new or halt:
        _save()


def _guard(job):
    try:
        _one(job)
    except Exception as e:
        with _LOCK:
            if job["state"] == "running":
                job.update(state="failed", error=plain_error(e))
    finally:
        with _LOCK:
            _RUN["threads"].pop(job["id"], None)
            ended = job["state"] in ("done", "failed")
            if job["state"] in ("done", "cancelled"):
                _clear(job)
            elif job["state"] == "failed":
                try:
                    os.rmdir(_work(job))  # only when nothing came down; else it is kept to carry on from
                except OSError:
                    pass
        _save()
        _WAKE.set()
        if ended:
            _all_done()


def _busy_jobs():
    return any(j["state"] in ("waiting", "running") for j in JOBS)


def set_after(what):
    """What the PC does once nothing is left to download. Asked for each time: it is off again when Lanes opens."""
    if what not in AFTER or what == "sleep" and not can_sleep():
        return False
    with _LOCK:
        _RUN["after"] = what
    return True


def can_sleep():
    """False on PCs without ordinary sleep, such as laptops that only have Modern Standby."""
    import ctypes
    try:
        return bool(ctypes.WinDLL("powrprof").IsPwrSuspendAllowed())
    except OSError:
        return False


def _all_done():
    """The last download has ended: start the countdown if one was asked for."""
    game = bool(busy[0]())
    with _LOCK:
        what = _RUN["after"]
        if not what or _RUN["closing"] or _busy_jobs():
            return
        _RUN["after"] = ""
        if game:
            return
        _RUN["power"] = p = {"what": what, "at": time.time() + GRACE, "no": threading.Event()}
    threading.Thread(target=_countdown, args=(p,), daemon=True, name="after downloads").start()


def _countdown(p):
    warn[0]()
    said = p["no"].wait(max(0, p["at"] - time.time()))
    game = bool(busy[0]())
    with _LOCK:
        _RUN["power"] = None
        if said or game or _RUN["closing"] or _busy_jobs():  # told not to, or there is something to stay on for
            return
    _RUN["why"] = power[0](p["what"]) or ""


def stay_on():
    """No to the countdown."""
    with _LOCK:
        if _RUN["power"]:
            _RUN["power"]["no"].set()


def _expected_sum(text, filename):
    invalid = "That isn't a checksum. Paste one digest or a list with a checksum and filename on each line."
    if not isinstance(text, str):
        raise ValueError(invalid)
    if len(text) > SUM_TEXT_MAX:
        raise ValueError("The checksum text is too long. Paste up to 65,536 characters.")

    # Only CR and LF separate rows. Other Unicode separators can be part of a filename.
    lines = [line.lstrip(" \t") for line in re.split(r"[\r\n]", text) if line.strip(" \t")]
    if len(lines) == 1:
        digest = lines[0].rstrip(" \t")
        if len(digest) in SUMS and re.fullmatch(r"[0-9A-Fa-f]+", digest):
            return digest.lower()

    # Even a single named row must match the selected download exactly.
    found = None
    for line in lines:
        row = re.fullmatch(r"([0-9A-Fa-f]{32,128}) [ *](.+)", line)
        if not row or len(row[1]) not in SUMS:
            raise ValueError(invalid)
        # The name is only compared as text. The selected download supplies the path to read.
        if row[2] == filename:
            if found is not None:
                raise ValueError("The checksum list has more than one entry for this filename.")
            found = row[1].lower()
    if found is None:
        raise ValueError("The checksum list has no entry for this filename." if lines else invalid)
    return found


def verify(job_id, text):
    """Does a finished file match the checksum its site gives? {"ok", "said"}"""
    if not isinstance(job_id, str) or not re.fullmatch(r"[0-9a-f]{12}", job_id):
        return {"ok": False, "said": "That file isn't there any more."}
    with _LOCK:
        path = next((x["file"] for x in JOBS if x["id"] == job_id and x["state"] == "done"), None)
    if not path or not os.path.isfile(path):
        return {"ok": False, "said": "That file isn't there any more."}
    try:
        want = _expected_sum(text, os.path.basename(path))
    except ValueError as err:
        return {"ok": False, "said": str(err)}
    try:
        with open(path, "rb") as f:
            got = hashlib.file_digest(f, SUMS[len(want)]).hexdigest()
    except OSError:
        return {"ok": False, "said": "Lanes couldn't read the file."}
    name = SUMS[len(want)].upper().replace("SHA", "SHA-")
    if got != want:
        return {"ok": False, "said": f"It does not match. The file is damaged, a different version, or not the one the site means. Its {name} is {got}."}
    return {"ok": True, "said": f"The file matches the supplied {name} checksum." + (" This kind of checksum finds damage, but can be faked." if len(want) < 64 else "")}


def relink(job_id, url):
    """Carry on with a stopped file download from a new link, when the old one has run out. "" or why not."""
    try:
        u = check_url(url)
    except ValueError as e:
        return str(e)
    def stopped(j):
        return (j and j["kind"] == "file" and j["state"] in ("paused", "failed")
                and j["id"] not in _RUN["threads"])

    with _LOCK:
        j = next((x for x in JOBS if x["id"] == job_id), None)
        if not stopped(j):
            return "Pause the download first."
        old_url, old_state = j["url"], j["state"]
        work = _work(j)
    out = _ask({"do": "same", "url": u, "work": work}, 60)
    if not out.get("ok"):
        return out.get("error") or "The site took too long to answer. Try again."
    if out["same"] is False:
        with _LOCK:
            if j in JOBS and stopped(j) and (j["url"], j["state"]) == (old_url, old_state):
                j["renewed"] = u  # what Start a fresh copy uses
        _save()
        return "That link doesn't confirm it is the same file, so the saved bytes can't be used with it. They are kept. Start a fresh copy downloads from the new link."
    with _LOCK:
        if j not in JOBS or not stopped(j) or (j["url"], j["state"]) != (old_url, old_state):
            return "That download changed. Try again."
        j.update(url=u, state="waiting", at=0.0, error=None, renewed="")
        _manage()
    _save()
    return ""


def _fresh_copy_available(job):
    return job["kind"] == "file" and (job["state"] in ("paused", "failed") and bool(job.get("renewed"))
                                      or job["state"] == "failed" and job["error"] == str(filedl.RecoveryBlocked()))


def fresh_copy(job_id):
    """Queue a separate copy without touching the stopped job or its partial files."""
    with _LOCK:
        j = next((x for x in JOBS if x["id"] == job_id), None)
        if not j or not _fresh_copy_available(j):
            return "That download isn't waiting for recovery."
        old_url, url, title, folder = j["url"], j.get("renewed") or j["url"], j["title"], j["folder"]
    return add(url, "file", title, destination=folder,
               approved=lambda: j in JOBS and _fresh_copy_available(j) and j["url"] == old_url)


def _free_name(dest):
    """A name that isn't taken: "name (2).mp4"."""
    p, n = Path(dest), 2
    while os.path.lexists(p):
        p = Path(dest).with_name(f"{Path(dest).stem} ({n}){Path(dest).suffix}")
        n += 1
    return p


def _one(job):
    work = _work(job)
    with _LOCK:
        known = {f".lanes-{j['id']}" for j in JOBS}
    for old in Path(job["folder"]).glob(".lanes-*"):  # part files of a download no longer on the list
        if re.fullmatch(r"\.lanes-[0-9a-f]{12}", old.name) and old.name not in known and time.time() - old.stat().st_mtime > 86400:
            shutil.rmtree(old, ignore_errors=True)
    if not os.path.isdir(work):
        os.mkdir(work)
    import ctypes
    ctypes.windll.kernel32.SetFileAttributesW(work, 0x2)
    p = _start({"do": "get", **{k: job[k] for k in ("url", "kind", "fmt", "subs", "tags", "auto", "ref")}, "title": job["title"], "work": work, "tools": tools(), "limit": _RUN["share"], "lib": dltools.newer()[1]})
    try:
        with _LOCK:
            _RUN["procs"][job["id"]] = p
            gone = job["state"] != "running"  # paused or cancelled in the moment before it started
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
            elif "resume" in m:
                job.update(title=str(m["title"])[:200], resume=bool(m["resume"]), kind="file", fmt=AS_IS)  # only a plain file says this
            else:
                end = m
        _finish(p)
    finally:
        with _LOCK:
            _RUN["procs"].pop(job["id"], None)
            _RUN["sent"].pop(job["id"], None)
        try:
            p.stdin.close()
        except OSError:
            pass
    with _LOCK:
        if job["state"] != "running":  # paused, cancelled, or Lanes is closing
            return
    src = end.get("file")
    if end.get("done") and src and os.path.isfile(src) and os.path.dirname(os.path.realpath(src)) == os.path.realpath(work):
        name = os.path.basename(src)
        if end.get("name"):
            name = filedl.clean(end["name"])
        try:  # Windows' own mark for a file from the internet, so it is checked before it is opened
            Path(src + ":Zone.Identifier").write_text("[ZoneTransfer]\nZoneId=3\n", encoding="ascii")
        except OSError:  # the drive's format can't keep it
            pass
        with _NAME:  # two downloads finishing together mustn't pick the same name
            dest = _free_name(os.path.join(job["folder"], name))
            os.rename(src, dest)
        with _LOCK:
            job.update(state="done", pct=100, file=str(dest), size=os.path.getsize(dest), title=end.get("title") or job["title"])
    else:
        with _LOCK:
            job.update(state="failed", error=end.get("error") or "The download stopped before it was finished.")


def _leave(job_id, state, frm, approved=None):
    """Move a job out of the queue. False when it isn't in one of the states in frm."""
    with _LOCK:
        j = next((x for x in JOBS if x["id"] == job_id), None)
        if not j or j["state"] not in frm or approved and not approved():
            return False
        j.update(state=state, speed=None, eta=None)
        p, going = _RUN["procs"].get(job_id), job_id in _RUN["threads"]
        if state == "cancelled" and not going:
            _clear(j)
    if p:
        _end(p)
    _save()
    return True


def pause(job_id, *, approved=None):
    return _leave(job_id, "paused", ("waiting", "running"), approved)


def cancel(job_id):
    return _leave(job_id, "cancelled", LIVE)


def resume(job_id, *, approved=None):
    """Carry on with a paused or failed download, start a cancelled one again, or start a later one now."""
    with _LOCK:
        j = next((x for x in JOBS if x["id"] == job_id), None)
        if not j or j["state"] not in ("paused", "failed", "cancelled", "waiting"):
            return False
        if approved and not approved():
            return False
        if j.get("ref")==j["url"] and siteview.instagram_post(j["url"]):
            j.update(error="Look up the Instagram post again to get a new video link.")
            return False
        j.update(state="waiting", at=0.0, error=None)
        _manage()
    _save()
    return True


def forget(job_id):
    """Take a finished entry off the list. The file stays."""
    with _LOCK:
        for j in [j for j in JOBS if j["id"] == job_id and j["state"] not in LIVE]:
            JOBS.remove(j)
            if j["state"] != "done":
                _clear(j)
    _save()


def stop():
    """Lanes is closing: end the downloads. Their part files stay, and they carry on next time."""
    with _LOCK:
        _RUN["closing"] = True
        for j in JOBS:
            if j["state"] == "running":
                j["state"] = "waiting"
        procs, threads = list(_RUN["procs"].values()), list(_RUN["threads"].values())
    for p in procs:
        _end(p)
    end = time.monotonic() + 4
    for t in threads:
        t.join(max(0, end - time.monotonic()))
    if _RUN["loaded"]:
        _save()


def ai_jobs():
    """Queue metadata only. Don't probe files, tools or power settings for AI."""
    _load()
    with _LOCK:
        return [dict(j) for j in reversed(JOBS)]


def state():
    _load()
    have, want = tools(), prefs()
    with _LOCK:
        jobs, p = [dict(j) for j in reversed(JOBS)], _RUN["power"]
    for j in jobs:
        if (j["state"] in ("failed", "cancelled") and j.get("ref") == j["url"]
                and siteview.instagram_post(j["url"])):
            j["lookup_post"] = True
        if _redact_post(j) and j["state"] in ("failed", "cancelled"):
            # An address can expire even when Windows can still decrypt it.
            j["refresh_post"] = True
        j["fresh_copy"] = _fresh_copy_available(j)
        j["gone"] = j["state"] == "done" and not os.path.exists(j["file"] or "")
    game = any(j["state"] in ("waiting", "running") for j in jobs) and want["game"] != "off" and bool(busy[0]())
    return {"jobs": jobs, "folder": folder(), "ffmpeg": bool(have["ffmpeg"]), "blocked": bool(have.get("blocked")), "js": bool(have["js"]), "version": version(),
            "formats": {"video": formats("best", have["ffmpeg"]), "sound": formats("sound", have["ffmpeg"]), "file": (AS_IS,)},
            "after": _RUN["after"], "sleep": can_sleep(), "power": p and {"what": p["what"], "left": max(0, round(p["at"] - time.time()))}, "why": _RUN.pop("why", ""),
            "held": game, "limits": LIMITS, **want, "helper": dict(dltools.STATE)}


def live():
    """The downloads running now, for the line above the dock. Reads nothing from disk."""
    with _LOCK:
        return [{k: j.get(k) for k in ("pct", "speed", "eta", "size")} for j in JOBS if j["state"] == "running"]


def moved(paths):
    """Finished files that Lanes moved itself, old place to new."""
    _load()
    paths, hit = {os.path.normcase(a): b for a, b in paths.items()}, False
    with _LOCK:
        for j in JOBS:
            new = j["state"] == "done" and paths.get(os.path.normcase(j["file"] or ""))
            if new:
                j["file"], j["folder"], hit = new, os.path.dirname(new), True
    if hit:
        _save()


def reveal(job_id):
    j = next((x for x in JOBS if x["id"] == job_id), None)
    if not j or not j["file"] or not os.path.isfile(j["file"]):
        return False
    subprocess.Popen(f'explorer.exe /select,"{j["file"]}"')
    return True


if __name__ == "__main__" and sys.argv[1:2] == ["--fetch"]:
    worker_main()
