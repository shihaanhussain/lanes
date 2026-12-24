"""For a page that can't be read from its link alone: the user opens it in a Lanes window, signs in if they like, and plays
the video. Lanes then lists the video and sound files that page itself loaded. It reads their addresses only, never what is
typed or the sign-in, which stay in that window. Copy-protected video stays protected."""
import json, re, time
from pathlib import PurePosixPath
from urllib.parse import unquote, urlsplit

opener = [None]  # set by lanes_app: opener(address) shows the page until the user closes it: {"title", "url", "found"}
WAIT, MOST = 1800, 30
KINDS = {".m3u8": "stream", ".mpd": "stream", ".mp4": "video", ".m4v": "video", ".webm": "video", ".mov": "video", ".mp3": "sound", ".m4a": "sound"}
SEEN = """(() => { const u = performance.getEntriesByType("resource").map(e => e.name);
  document.querySelectorAll("video,audio,source").forEach(v => u.push(v.currentSrc || v.src || ""));
  performance.setResourceTimingBufferSize(5000);
  return JSON.stringify({ title: document.title, url: location.href, found: u.filter(x => /^https?:/.test(x) && /\\.(m3u8|mpd|mp4|m4v|webm|mov|mp3|m4a)(\\?|#|$|\\/)/i.test(x)) }); })()"""


def kind(url):
    """stream, video or sound; "" for anything else, such as one short piece of a stream."""
    path = PurePosixPath(unquote(urlsplit(url).path).rstrip("/"))
    if re.search(r"(?i)(^|[/_-])(seg(ment)?|frag(ment)?|chunk|init|range)[-_/]?\d*", "/".join(path.parts[-2:])):
        return ""
    return KINDS.get(path.suffix.lower(), "")


def pick(seen):
    """[{url, title, type}]: each address once, whole streams first."""
    title, out = str(seen.get("title") or "Video").strip()[:150] or "Video", {}
    for u in seen.get("found") or []:
        k = kind(u)
        if k and len(u) <= 2000:
            s = urlsplit(u)
            out.setdefault((s.netloc, s.path), (u, k))
    rows = sorted(out.values(), key=lambda x: ("stream", "video", "sound").index(x[1]))[:MOST]
    return [{"url": u, "type": k, "title": title if len(rows) == 1 else f"{title} · {n} · {unquote(urlsplit(u).path).rsplit('/', 1)[-1][:40]}"} for n, (u, k) in enumerate(rows, 1)]


def window(create):
    def go(address):
        w, end = create(address), time.monotonic() + WAIT
        got = {"title": "", "url": address, "found": []}
        try:
            while time.monotonic() < end and not w.events.closed.is_set():
                time.sleep(0.8)
                try:
                    s = json.loads(w.evaluate_js(SEEN) or "null")
                except Exception:  # between two pages, or just closed
                    continue
                if not s:
                    continue
                if urlsplit(s["url"])[1:3] != urlsplit(got["url"])[1:3]:  # another page: what the last one played no longer counts
                    got = {"title": "", "url": s["url"], "found": []}
                got.update(title=s["title"] or got["title"], url=s["url"], found=list(dict.fromkeys(got["found"] + s["found"]))[-400:])
            return got
        finally:
            if not w.events.closed.is_set():
                w.destroy()
    return go
