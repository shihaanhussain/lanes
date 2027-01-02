"""One temporary PowerPoint grant. No keystrokes, focus changes, launches or shell."""
import secrets
import threading
import time
from contextlib import contextmanager

IDLE, CONSENT = 120, 60
LAYOUTS = ("pad", "cues", "grid")


@contextmanager
def _open_show():
    import sound_modes  # Register bundled comtypes.
    import comtypes
    from comtypes.client import GetActiveObject
    comtypes.CoInitialize()
    try:
        app = GetActiveObject("PowerPoint.Application", dynamic=True)
        show = Show(app)
        try:
            yield show
        finally:
            show.window = show.deck = show.app = None
            del app
    finally:
        comtypes.CoUninitialize()


def _identity(obj):
    from comtypes import IUnknown
    return obj.QueryInterface(IUnknown)


class Show:
    """Keep the actual window and presentation on the owning COM apartment."""
    def __init__(self, app):
        self.app = app
        windows = app.SlideShowWindows
        if windows.Count != 1:
            raise ValueError
        self.window = windows.Item(1)
        self.deck = self.window.Presentation
        self.name = str(self.deck.Name)
        self.count = int(self.deck.Slides.Count)
        if not 1 <= self.count <= 100:
            raise ValueError
        self._verify()
        self.ids = [self._visible(i).SlideID for i in range(1, self.count + 1)]

    def _verify(self):
        windows = self.app.SlideShowWindows
        if (windows.Count != 1 or _identity(windows.Item(1)) != _identity(self.window)
                or _identity(self.window.Presentation) != _identity(self.deck)
                or self.deck.Name != self.name or self.deck.Slides.Count != self.count
                or self.deck.SlideShowSettings.RangeType != 1
                or self.deck.ReadOnly != -1 or self.deck.Saved != -1
                or self.window.View.State != 1):
            raise ValueError

    def _visible(self, i):
        if not 1 <= i <= self.count:
            raise ValueError
        slide = self.deck.Slides.Item(i)
        if slide.SlideShowTransition.Hidden or (hasattr(self, "ids") and slide.SlideID != self.ids[i-1]):
            raise ValueError
        return slide

    def position(self):
        self._verify()
        index = int(self.window.View.Slide.SlideIndex)
        self._visible(index)
        return index

    def jump(self, slide, authorized):
        view = self.window.View
        self._verify()
        self._visible(slide)
        if not authorized():
            raise ValueError
        view.GotoSlide(slide)

    def title(self, i):
        self._verify()
        shapes = self._visible(i).Shapes
        value = str(shapes.Title.TextFrame.TextRange.Text)[:100] if shapes.HasTitle else ""
        self._visible(i)
        return value

    def notes(self, i):
        self._verify()
        shapes = self._visible(i).NotesPage.Shapes.Placeholders
        for n in range(1, min(32, shapes.Count) + 1):
            shape = shapes.Item(n)
            if shape.PlaceholderFormat.Type == 2 and shape.HasTextFrame:
                value = str(shape.TextFrame.TextRange.Text)[:800]
                self._visible(i)
                return value
        return ""


class Remote:
    """One owner and one pending move. Never wait on Office under a server lock."""
    def __init__(self, allowed, source=_open_show, clock=time.monotonic):
        self.allowed, self.source, self.clock = allowed, source, clock
        self.lock = threading.RLock()
        self.worker = self.owner = self.grant = self.layout = self.snapshot = self.move = None
        self.wake = threading.Event()
        self.ack = threading.Event()
        self.until = 0
        self.checked = None

    def stop(self, owner=None, grant=None):
        with self.lock:
            if (owner is not None and owner != self.owner) or (grant is not None and grant != self.grant):
                return False
            self.grant = self.owner = self.layout = self.snapshot = self.move = None
            self.checked = self.name = None
            self.ack.set()
            self.wake.set()
            return True

    def _valid(self, grant):
        if grant is None or self.grant != grant:
            return False
        if (self.clock() >= self.until or not self.allowed()
                or self.layout and self.checked is not None and time.monotonic() - self.checked > 10):
            self.stop()
            return False
        return True

    def prepare(self, owner):
        ready = threading.Event()
        with self.lock:
            if self.worker and self.worker.is_alive():
                return {"why": "Stop the current remote or wait for PowerPoint to finish."}
            if not owner or not self.allowed():
                return {"why": "Remote unavailable while in a game or offline."}
            self.owner, self.grant = owner, secrets.token_hex(16)
            self.until = self.clock() + CONSENT
            self.wake.clear()
            grant = self.grant
            self.worker = threading.Thread(target=self._run, args=(grant, ready), daemon=True, name="slides")
            self.worker.start()
        ready.wait(6)
        with self.lock:
            if self._valid(grant) and self.snapshot:
                return {"grant": grant, "name": self.name, "count": self.snapshot["count"]}
            self.stop(grant=grant)
            return {"why": "Open a saved PowerPoint file as read-only and start one standard show with all slides visible (up to 100)."}

    def approve(self, owner, grant, layout):
        with self.lock:
            if (not self._valid(grant) or self.owner != owner or self.layout
                    or layout not in LAYOUTS or not self.snapshot):
                return False
            self.layout = layout
            self.checked = time.monotonic()
            self.until = self.clock() + IDLE
            self.wake.set()
            return True

    def state(self, owner=None):
        with self.lock:
            if not self._valid(self.grant) or not self.layout or not self.snapshot:
                return None
            if owner is None:
                return {"owner": self.owner, "grant": self.grant, "name": self.name, "layout": self.layout}
            if owner != self.owner or self.snapshot.get("layout") != self.layout:
                return None
            return dict(self.snapshot, grant=self.grant, seconds=int(self.until - self.clock()))

    def command(self, owner, data):
        with self.lock:
            grant = data.get("grant")
            if not self._valid(grant) or self.owner != owner or not self.layout:
                return False
            if data == {"grant": grant, "stop": True} and data["stop"] is True:
                return self.stop(owner, grant)
            if (data.keys() != {"grant", "revision", "target"} or self.move
                    or self.snapshot.get("layout") != self.layout
                    or data["revision"] != self.snapshot["revision"]):
                return False
            dest, here = data["target"], self.snapshot["slide"]
            if (type(dest) is not int or dest == here or not 1 <= dest <= self.snapshot["count"]
                    or (self.layout != "grid" and abs(dest - here) != 1)):
                return False
            self.move = here, dest
            ack = self.ack = threading.Event()
            self.snapshot = dict(self.snapshot, revision=None)
            self.wake.set()
        # Wait briefly for the actual position so a phone need not wait for another poll.
        ack.wait(1)
        with self.lock:
            return self._valid(grant) and (self.move is not None or self.snapshot["slide"] == dest)

    def _authorized(self, grant):
        with self.lock:
            return self._valid(grant)

    def _run(self, grant, ready):
        try:
            with self.source() as show:
                titles, previous = None, None
                while True:
                    with self.lock:
                        if not self._valid(grant):
                            break
                        self.wake.clear()
                        layout, move = self.layout, self.move
                    slide = show.position()
                    if move and slide == move[0]:
                        with self.lock:
                            if not self._valid(grant):
                                break
                        show.jump(move[1], lambda: self._authorized(grant))
                        slide = show.position()
                        if slide != move[1]:
                            break
                    if not 1 <= slide <= show.count:
                        break
                    if move or previous != (layout, slide):
                        snap = dict(slide=slide, count=show.count, layout=layout, revision=secrets.token_hex(12))
                        if layout == "grid":
                            if titles is None:
                                titles = []
                                for i in range(1, show.count + 1):
                                    with self.lock:
                                        if not self._valid(grant):
                                            return
                                    titles.append(show.title(i))
                            snap["titles"] = titles
                        elif layout == "cues":
                            snap.update(title=show.title(slide), notes=show.notes(slide),
                                        upcoming=show.title(slide + 1) if slide < show.count else "")
                        # Never publish an Office reply after its show changed or its grant ended.
                        if show.position() != slide:
                            break
                        with self.lock:
                            if not self._valid(grant):
                                break
                            if previous and previous[1] != slide and layout:
                                self.until = self.clock() + IDLE
                            if self.move == move:
                                self.name, self.snapshot, self.move = show.name, snap, None
                                previous = layout, slide
                                if move:
                                    self.ack.set()
                            ready.set()
                    with self.lock:
                        if not self._valid(grant):
                            break
                        self.checked = time.monotonic()
                    self.wake.wait(3 if layout else max(0, self.until - self.clock()))
        except Exception:
            pass  # PowerPoint closed, rejected a call or disconnected. Never retry a move.
        finally:
            self.stop(grant=grant)
            ready.set()
