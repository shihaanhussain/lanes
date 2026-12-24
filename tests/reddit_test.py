"""Reddit links, with stand-in pages: nothing here talks to Reddit.
Usage: py reddit_test.py <lanes dir> <work dir>"""
import os, shutil, sys
from pathlib import Path

WORK = Path(sys.argv[2]) / "reddittest"
shutil.rmtree(WORK, ignore_errors=True)
WORK.mkdir(parents=True)
os.environ["LANES_HOME"] = str(WORK / "home")
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import fetch, reddit, store

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))


def refuses(url):
    try:
        reddit.find(url)
        return ""
    except ValueError as e:
        return str(e)


yes = ("https://www.reddit.com/r/a/comments/abc123/x_y/", "https://old.reddit.com/r/a/comments/abc123", "https://redd.it/abc123", "https://v.redd.it/abcdefgh12345",
       "https://www.reddit.com/r/a/s/AbC123xyz", "https://www.reddit.com/user/me/comments/abc123/t/", "https://reddit.com/comments/abc123?utm=1")
no = ("https://www.reddit.com/r/a/", "https://notreddit.com/r/a/comments/abc123/", "https://reddit.com.evil.example/r/a/comments/abc123/", "https://i.redd.it/abc.jpg", reddit.video("abcdefgh12345"))
check("Reddit post links are known", all(map(reddit.ours, yes)), [u for u in yes if not reddit.ours(u)])
check("other links are left alone", not any(map(reddit.ours, no)), [u for u in no if reddit.ours(u)])

link = ''
ONE = link + '<p src="https://v.redd.it/abcdefgh12345/HLSPlaylist.m3u8?a=1"><i src="https://preview.redd.it/x-v0-zzzzzzzzzz12.jpg">'
TWO = link + 'https://v.redd.it/link/abc123/asset/aaaaaaaaaa111/HLS https://v.redd.it/aaaaaaaaaa111/x https://v.redd.it/link/abc123/asset/bbbbbbbbbb222/HLS'
PICS = link + 'https://preview.redd.it/my-pic-v0-pppppppppp11.jpg?w=1 https://i.redd.it/pppppppppp11.jpg https://preview.redd.it/qqqqqqqqqq22.png?w=2 https://external-preview.redd.it/x-v0-eeeeeeeeee33.png'
check("a video wins over its picture", reddit.media(ONE) == [reddit.video("abcdefgh12345")], reddit.media(ONE))
check("two videos, each once", [reddit.video_id(u) for u in reddit.media(TWO)] == ["aaaaaaaaaa111", "bbbbbbbbbb222"], reddit.media(TWO))
check("a gallery's pictures in full size", reddit.media(PICS) == ["https://i.redd.it/pppppppppp11.jpg", "https://i.redd.it/qqqqqqqqqq22.png"], reddit.media(PICS))

check("without a window it says what to do", "window" in refuses(yes[0]))
asked, page = [], [ONE]
post = lambda h, href="": {"title": " My nice: clip 100% ", "href": href, "html": h}
reddit.opener[0] = lambda a, i: asked.append((a, i)) or (page[0] if page[0] is None or type(page[0]) is dict else post(page[0]))
check("one post gives its video and title", reddit.find(yes[0]) == [(reddit.video("abcdefgh12345"), "My nice: clip 100%")])
check("only that post is opened", asked == [("https://www.reddit.com/comments/abc123/", "abc123")], asked)
page[0] = post("", "https://www.youtube.com/watch?v=1")
check("a post that links to another site gives that link", reddit.find(yes[0])[0][0] == "https://www.youtube.com/watch?v=1")
page[0] = post("", "https://www.reddit.com/r/a/comments/abc123/x/")
check("a text post is said to have none", "no video or picture" in refuses(yes[0]))
page[0] = post("", "http://192.168.1.1/x")
check("a post can't send Lanes to the home network", "public" in fetch.probe(yes[0]).get("error", ""))
page[0] = None
check("a closed window or a no from Reddit is a no", refuses(yes[0]) == reddit.NO)
reddit._sent_to = lambda u: "https://www.reddit.com/r/a/"
check("a dead share link is said to be dead", "any more" in refuses(yes[4]))
reddit._sent_to = lambda u: yes[0] + "?share=1"
page[0] = TWO
check("a share link is followed", len(reddit.find(yes[4])) == 2)

store.put("dl_folder", str(WORK))
fetch._manage = lambda: None  # nothing starts here
r = fetch.probe(yes[0])
check("two videos come as a list to pick from", r["list"] and [x["title"][-2:] for x in r["items"]] == [" 1", " 2"], r)
check("adding a post queues what is in it", fetch.add(yes[0]) == "" and [reddit.video_id(j["url"]) for j in fetch.JOBS] == ["aaaaaaaaaa111", "bbbbbbbbbb222"], fetch.JOBS)
page[0] = PICS
check("pictures are saved as plain files", fetch.add(yes[1]) == "" and all(j["auto"] for j in fetch.JOBS[2:]) and len(fetch.JOBS) == 4)
page[0] = post('')
check("an empty post says why", "no video" in fetch.add(yes[2]) and len(fetch.JOBS) == 4)


import json


class Win:
    def __init__(self, shows, closes=1e9):
        self.shows, self.closes, self.gone = shows, closes, False
        self.events = type("E", (), {})()
        self.events.closed = type("C", (), {"is_set": lambda s: clock[0] >= closes})()

    def evaluate_js(self, js):
        assert "t3_abc123" in js
        return next((json.dumps(p) if p else "" for t, p in reversed(self.shows) if clock[0] >= t), "")

    def destroy(self):
        self.gone = True


clock = [0.0]
reddit.time = type("T", (), {"monotonic": staticmethod(lambda: clock[0]), "sleep": staticmethod(lambda s: clock.__setitem__(0, clock[0] + s))})
for name, w, want, most in (("the window closes once the post was read", Win([(0, post(ONE))]), post(ONE), 2), ("the user gets time for Reddit's check", Win([(90, post(ONE))]), post(ONE), 92),
                            ("a player that comes late is waited for", Win([(1, post("")), (3, post(ONE))]), post(ONE), 5), ("a text post isn't waited for long", Win([(1, post(""))]), post(""), 8),
                            ("the user can close it", Win([], 10), None, 11), ("it doesn't stay for ever", Win([]), None, 182)):
    clock[0] = 0.0
    got = reddit.window(lambda a: w)("x", "abc123")
    check(name, got == want and clock[0] <= most and w.gone == (w.closes > 1e8), (got, clock[0], w.gone))
print(f"\n{sum(results)}/{len(results)} passed")
sys.stdout.flush()
os._exit(0 if all(results) else 1)
