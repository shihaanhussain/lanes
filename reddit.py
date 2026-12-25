"""Reddit posts for the Downloads tab.

Reddit turns away programs and checks that a visitor is a person. Lanes doesn't try to get past that: it opens the post in
a window where the user passes the check, or signs in if they like, and once the post shows, Lanes reads which videos and
pictures it holds. Reddit's file servers hand those to anyone. What the user types there stays between them and Reddit."""
import json, re, threading, time, urllib.error, urllib.request
from urllib.parse import urlsplit

AGENT = {"User-Agent": "Lanes (Windows download app)"}
opener = [None]  # set by lanes_app: opener(address, post) gives {"title", "href", "html"} of the post shown, or None
_ONE = threading.Lock()
NO = "Lanes didn't get to see that post. Paste the link again, and keep the Reddit window open until the post shows."
WAIT = 180  # seconds for the user to get past Reddit's check


def _host(url):
    return (urlsplit(url).hostname or "").lower()


def ours(url):
    """Is this a link to a Reddit post, or to a video on Reddit's own server?"""
    h, p = _host(url), urlsplit(url).path
    if h == "v.redd.it":
        return bool(re.match(r"/[a-z0-9]{8,20}/?$", p))
    return h == "redd.it" and bool(re.match(r"/[a-z0-9]{4,12}/?$", p)) or (
        (h == "reddit.com" or h.endswith(".reddit.com")) and bool(re.search(r"/comments/[a-z0-9]{4,12}(/|$)|^/(r|u|user)/[\w-]+/s/\w+/?$", p)))


def video(vid):
    return f"https://v.redd.it/{vid}/DASHPlaylist.mpd"


def video_id(url):
    m = re.fullmatch(r"https://v\.redd\.it/([a-z0-9]{8,20})/DASHPlaylist\.mpd", url)
    return m[1] if m else None


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):
        return None


def _sent_to(url):
    """Where a share link points, without going there."""
    try:
        urllib.request.build_opener(_Stay).open(urllib.request.Request(url, headers=AGENT), timeout=15).close()
    except urllib.error.HTTPError as e:
        return e.headers.get("Location") or ""
    except OSError:
        pass
    return ""


def media(page):
    """The post's own videos, else its pictures, in the page's order."""
    vids = re.findall(r"//v\.redd\.it/(?:link/\w+/asset/)?([a-z0-9]{8,20})/", page)
    if vids:
        return [video(v) for v in dict.fromkeys(vids)]
    pics = re.findall(r"//(?:i\.redd\.it/|preview\.redd\.it/(?:[\w%-]*-v0-)?)([a-z0-9]{8,20}\.(?:jpe?g|png|gif))", page)
    return [f"https://i.redd.it/{p}" for p in dict.fromkeys(pics)]


def find(url):
    """[(address, title)] for a Reddit link, or ValueError in plain words."""
    if _host(url) == "v.redd.it":
        v = urlsplit(url).path.strip("/")
        return [(video(v), f"Reddit video {v}")]
    if "/s/" in urlsplit(url).path and "/comments/" not in url:
        url = _sent_to(url)
    m = re.search(r"/comments/([a-z0-9]{4,12})(?:[/?#]|$)", url) or re.match(r"https?://redd\.it/([a-z0-9]{4,12})/?$", url)
    if not m:
        raise ValueError("That Reddit link doesn't lead to a post any more.")
    if not opener[0]:
        raise ValueError("Open Lanes' window first, then add the Reddit link there.")
    with _ONE:  # one window at a time
        post = opener[0](f"https://www.reddit.com/comments/{m[1]}/", m[1])
    if not post:
        raise ValueError(NO)
    title, href, found = str(post.get("title") or "Reddit post").strip()[:150], str(post.get("href") or ""), media(str(post.get("html") or ""))
    if not found:  # a post that links to another site: that link instead
        if not re.match(r"https?://", href) or _host(href).endswith(("reddit.com", "redd.it")):
            raise ValueError("That post has no video or picture of its own.")
        found = [href]
    return [(a, title if len(found) == 1 else f"{title} {n}") for n, a in enumerate(found, 1)]


SEEN = """(() => { const p = document.getElementById("t3_%s"); if (!p) return "";
  return JSON.stringify({ title: p.getAttribute("post-title") || "", href: p.getAttribute("content-href") || "", html: p.outerHTML }); })()"""


def window(create):
    """An opener that shows the post in a window made by create(address), and closes it once the post was read."""
    def go(address, post):
        w, last = create(address), None
        end = time.monotonic() + WAIT
        try:
            while time.monotonic() < end and not w.events.closed.is_set():
                time.sleep(0.7)
                try:
                    got = json.loads(w.evaluate_js(SEEN % post) or "null")
                except Exception:  # between two pages, or just closed
                    continue
                if got:
                    if media(got["html"]):
                        return got
                    end = end if last else min(end, time.monotonic() + 4)  # its player may still be on the way: a moment more
                    last = got
            return last
        finally:
            if not w.events.closed.is_set():
                w.destroy()
    return go
