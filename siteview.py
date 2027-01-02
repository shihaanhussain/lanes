"""For a page that can't be read from its link alone: the user opens it in a Lanes window, signs in if they like, and plays
the video. Lanes then lists the video and sound files that page itself loaded. It reads their addresses only, never what is
typed or the sign-in, which stay in that window. Copy-protected video stays protected."""
import json, re, time
from pathlib import PurePosixPath
from urllib.parse import parse_qsl, unquote, urlsplit

opener = [None]  # set by lanes_app: opener(address) shows the page until the user closes it: {"title", "url", "found"}
WAIT, MOST = 1800, 30
KINDS = {".m3u8": "stream", ".mpd": "stream", ".mp4": "video", ".m4v": "video", ".webm": "video", ".mov": "video", ".mp3": "sound", ".m4a": "sound"}
_PROBE = r"""((postOnly) => {
  // Timing entries include ads and speculative loads from other posts. Never
  // consult them on Instagram, even during sign-in or SPA navigation.
  if (postOnly || /(^|\.)instagram\.com\.?$/i.test(location.hostname)) {
    const post = href => {
      try {
        const u = new URL(href);
        if (u.protocol !== "https:" || u.username || u.password || u.port ||
            !/^(?:www\.|m\.)?instagram\.com$/.test(u.hostname)) return "";
        return u.pathname.match(/^\/(?:p|reel|tv)\/([A-Za-z0-9_-]{1,64})\/?$/)?.[1] || "";
      } catch { return ""; }
    };
    const id = post(location.href), url = id ? location.origin + location.pathname : "";
    const result = (media="") => JSON.stringify({title:"Instagram video", url, found:[], postVideo:media.length<=2000 ? media : ""});
    if (!id) return result();
    const all = (root,selector) => [...root.querySelectorAll(selector)];
    const pages = all(document,'meta[property="og:url"],link[rel="canonical"]');
    if (pages.some(p => post(p.content || p.href) !== id)) return result();
    const matches = all(document,"article").filter(article => {
      const ids = all(article,"a[href]").map(a=>post(a.href)).filter(Boolean);
      return ids.length && ids.every(key=>key===id);
    });
    if (matches.length > 1) return result();
    const article = matches[0];
    if (article && (article.matches("[data-ad],[data-sponsored]") ||
        article.querySelector('[data-ad],[data-sponsored],[aria-label="Sponsored" i]'))) return result();
    const videos = all(article || document, "video");
    if (videos.some(v=>v.mediaKeys) || (article && videos.length>1)) return result();
    if (article && videos.length===1) {
      const video = videos[0], src = video.currentSrc || video.src;
      if (src && !src.startsWith("blob:")) return result(src);
      if (!src) {
        const sources = [...new Set(all(video,"source[src]").map(s=>s.src))];
        if (sources.length>1) return result();
        if (sources.length===1) return result(sources[0]);
      }
    }
    // Metadata is page-scoped only when the page explicitly identifies itself.
    if (!pages.length) return result();
    const tags = all(document,'meta[property="og:video"],meta[property="og:video:url"],meta[property="og:video:secure_url"]');
    const unique = [...new Set(tags.map(t=>t.content))];
    return result(unique.length===1 ? unique[0] : "");
  }
  const u = performance.getEntriesByType("resource").map(e => e.name);
  document.querySelectorAll("video,audio,source").forEach(v => u.push(v.currentSrc || v.src || ""));
  performance.setResourceTimingBufferSize(5000);
  return JSON.stringify({ title: document.title, url: location.href, found: u.filter(x => /^https?:/.test(x) && /\.(m3u8|mpd|mp4|m4v|webm|mov|mp3|m4a)(\?|#|$|\/)/i.test(x)) }); })"""
SEEN = _PROBE + "(false)"
_POST_ONLY = _PROBE + "(true)"


def kind(url):
    """stream, video or sound; "" for anything else, such as one short piece of a stream."""
    path = PurePosixPath(unquote(urlsplit(url).path).rstrip("/"))
    if re.search(r"(?i)(^|[/_-])(seg(ment)?|frag(ment)?|chunk|init|range)[-_/]?\d*", "/".join(path.parts[-2:])):
        return ""
    return KINDS.get(path.suffix.lower(), "")


def _instagram(url):
    if not isinstance(url, str):
        return False
    try:
        host = (urlsplit(url).hostname or "").rstrip(".")
        return host == "instagram.com" or host.endswith(".instagram.com")
    except ValueError:
        return False


def _valid_url(url):
    return isinstance(url, str) and len(url) <= 2000 and not re.search(
        r"[\s\\\x00-\x1f\x7f]|%(?![0-9a-fA-F]{2})", url)


def instagram_post(url):
    """Public permalink without referral or sign-in parameters, or an empty string."""
    if not _valid_url(url):
        return ""
    try:
        parts = urlsplit(url)
    except ValueError:
        return ""
    match = re.fullmatch(r"/(p|reel|tv)/([A-Za-z0-9_-]{1,64})/?", parts.path)
    if parts.scheme == "https" and re.fullmatch(r"(?:www\.|m\.)?instagram\.com(?::443)?", parts.netloc, re.I) and match:
        return f"https://www.instagram.com/{match[1]}/{match[2]}/"
    return ""


def instagram_video(url):
    if not _valid_url(url):
        return False
    try:
        parts = urlsplit(url)
        if parts.scheme != "https" or not re.fullmatch(
                r"(?:[a-z0-9-]{1,63}\.)+(?:cdninstagram\.com|fbcdn\.net)(?::443)?", parts.netloc, re.I):
            return False
        # Never reconstruct a full file by stripping byte ranges or changing a signed URL.
        if any(k.lower() in {"bytestart", "byteend", "range", "startbyte", "endbyte", "cookie"}
               for k, _ in parse_qsl(parts.query, keep_blank_values=True)):
            return False
        return kind(url) == "video"
    except ValueError:
        return False


def pick(seen):
    """[{url, title, type}]: each address once, whole streams first."""
    if _instagram(seen.get("url", "")):
        video = seen.get("postVideo")
        if not instagram_post(seen["url"]) or not instagram_video(video):
            return []
        return [{"url": video, "type": "video", "title": "Instagram video"}]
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
        instagram = _instagram(address)
        requested = instagram_post(address)
        if instagram:
            got["url"] = ""  # No matching page has been observed yet.
        script = _POST_ONLY if instagram else SEEN
        # A navigation can start during the sleep or while evaluate_js is in
        # flight. Only the last successful sample of the current page may win.
        generation, sampled = object(), None

        def navigating():
            nonlocal generation
            generation = object()

        before_load = getattr(w.events, "before_load", None)
        if before_load is not None:
            before_load += navigating
        try:
            while time.monotonic() < end and not w.events.closed.is_set():
                time.sleep(0.8)
                if w.events.closed.is_set():
                    break
                token = generation
                try:
                    s = json.loads(w.evaluate_js(script) or "null")
                except Exception:  # between two pages, or just closed
                    s = None
                if not isinstance(s, dict) or not isinstance(s.get("url"), str):
                    if not w.events.closed.is_set():
                        got.pop("postVideo", None)
                    continue
                if instagram or _instagram(s["url"]):
                    # Replace, never accumulate. A new ambiguity, sign-in page or
                    # different post must invalidate the last accepted resource.
                    current = instagram_post(s["url"])
                    got = {"title": "Instagram video", "url": current, "found": []}
                    if current and (not instagram or requested and requested.split("/")[-2] == current.split("/")[-2]):
                        got["postVideo"] = s.get("postVideo")
                        sampled = token
                    continue
                if urlsplit(s["url"])[1:3] != urlsplit(got["url"])[1:3]:  # another page: what the last one played no longer counts
                    got = {"title": "", "url": s["url"], "found": []}
                got.update(title=s["title"] or got["title"], url=s["url"], found=list(dict.fromkeys(got["found"] + s["found"]))[-400:])
            # An automatic timeout is not an explicit close by the user.
            if sampled is not generation or not w.events.closed.is_set():
                got.pop("postVideo", None)
            return got
        finally:
            if not w.events.closed.is_set():
                w.destroy()
    return go
