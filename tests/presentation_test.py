"""Deterministic fake shows only. No PowerPoint, devices, network or profile."""
import sys
import time
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, sys.argv[1])
import presentation as p


class Deck:
    count, slide, name = 4, 1, "Private.pptx"

    def __init__(self):
        self.reads = []
        self.moves = []

    def position(self):
        return self.slide

    def jump(self, dest, authorized):
        assert authorized()
        self.moves.append(dest)
        self.slide = dest

    def title(self, n):
        self.reads.append(("title", n))
        return f"Slide {n}"

    def notes(self, n):
        self.reads.append(("notes", n))
        return f"Private {n}"


def wait(slide):
    until = time.monotonic() + 3
    while time.monotonic() < until:
        value = remote.state("my-phone")
        if value and value["slide"] == slide and value["revision"]:
            return value
        time.sleep(.005)
    raise AssertionError("show never reached target")


def finished():
    remote.worker.join(2)
    assert not remote.worker.is_alive() and not remote.state()


for layout in p.LAYOUTS:
    clock, allowed, deck = 0, True, Deck()
    remote = p.Remote(lambda: allowed, lambda: nullcontext(deck), lambda: clock)
    assert remote.worker is None
    grant = remote.prepare("my-phone")["grant"]
    assert not remote.state() and not remote.approve("other", grant, layout)
    assert not remote.approve("my-phone", "stale", layout)
    assert not remote.approve("my-phone", grant, "keys")
    assert remote.approve("my-phone", grant, layout)
    assert not remote.approve("my-phone", grant, "grid")
    assert not remote.state("other")
    s = wait(1)
    if layout == "pad":
        assert not deck.reads and "Private" not in str(s)
    if layout == "cues":
        assert s["notes"] == "Private 1" and s["upcoming"] == "Slide 2" and "titles" not in s
    if layout == "grid":
        assert len(s["titles"]) == 4 and "Private" not in str(s)
    move = dict(grant=grant, revision=s["revision"], target=2)
    for bad in [True, 2.0, "2", 0, 1, 5, None, [], {}]:
        assert not remote.command("my-phone", dict(move, target=bad))
    if layout != "grid":
        assert not remote.command("my-phone", dict(move, target=4))
    else:
        move["target"] = 4
    clock = 110
    assert remote.command("my-phone", move)
    assert not remote.command("my-phone", move)
    s = wait(move["target"])
    assert deck.moves == [move["target"]] and not remote.command("my-phone", move)
    clock = 121
    assert remote.state("my-phone")
    if layout == "pad":
        clock = 230
    elif layout == "grid":
        allowed = False
    else:
        assert not remote.stop("other") and remote.stop("my-phone", grant)
    assert not remote.state("my-phone")
    finished()

allowed = True
grant = remote.prepare("my-phone")["grant"]
clock += 60
assert not remote.approve("my-phone", grant, "pad")
finished()

# PowerPoint adapter checks the retained COM identities at each navigation.
slide = SimpleNamespace(SlideID=42, SlideIndex=1, SlideShowTransition=SimpleNamespace(Hidden=0))
deck = SimpleNamespace(Name="Show", Saved=-1, ReadOnly=-1, Slides=SimpleNamespace(Count=1, Item=lambda i: slide),
                       SlideShowSettings=SimpleNamespace(RangeType=1))
window = SimpleNamespace(Presentation=deck, View=SimpleNamespace(State=1, Slide=slide))
windows = SimpleNamespace(Count=1, Item=lambda i: window)
with patch.object(p, "_identity", id):
    show = p.Show(SimpleNamespace(SlideShowWindows=windows))
    assert show.position() == 1
    for obj, attr, value in [(deck, "Saved", 0), (deck, "ReadOnly", 0),
                             (slide.SlideShowTransition, "Hidden", -1),
                             (slide, "SlideID", 999), (deck.SlideShowSettings, "RangeType", 2)]:
        old = getattr(obj, attr)
        setattr(obj, attr, value)
        for op in (show.position, lambda: show.title(1), lambda: show.notes(1), lambda: show.jump(1, lambda: True)):
            try:
                op()
            except ValueError:
                pass
            else:
                raise AssertionError("changed show accepted")
        setattr(obj, attr, old)
    window.Presentation = SimpleNamespace(**vars(deck))
    try:
        show.position()
    except ValueError:
        pass
    else:
        raise AssertionError("replacement presentation accepted")
# A blocked notes read must not leak a reply if the grant is revoked or the show changes.
import threading
for revoke in (False, True):
    entered, release = threading.Event(), threading.Event()
    deck = Deck()
    def read(i):
        entered.set()
        release.wait(4)
        return "Late reply"
    deck.notes = read
    remote = p.Remote(lambda: True, lambda: nullcontext(deck))
    grant = remote.prepare("my-phone")["grant"]
    assert remote.approve("my-phone", grant, "cues") and entered.wait(2)
    if revoke:
        remote.stop()
    else:
        deck.slide = 2
    release.set()
    finished()
    assert remote.state("my-phone") is None
print("PASS presentation grants, disclosure, expiry, navigation and identity")
