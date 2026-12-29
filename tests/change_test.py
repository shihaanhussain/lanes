"""The shared careful change (change.py): every order of steps, a crash at every point, and odd values. A stand-in screen."""
import itertools, os, random, sys, threading, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
assert os.environ.get("LANES_HOME") and Path(os.environ["LANES_HOME"]) != Path.home() / ".lanes", "needs a scratch LANES_HOME"
import change, native_tray as nt, store

results = []
def check(name, ok, got=""):
    results.append(bool(ok))
    print("PASS" if ok else "FAIL", name, "" if ok else got)

KEY, RATES = "test_undo", (60, 120, 144)
class Killed(BaseException):
    """Lanes ends right here: nothing after this line runs."""

class Screen:
    """What Windows does: `now` is on screen, `saved` is what a restart brings back."""
    def __init__(self, hz=60):
        self.now = self.saved = hz
        self.id, self.refuse, self.deaf = "A", False, False
    def write(self, hz, save):
        if self.refuse:
            raise ValueError("refused")
        if not self.deaf:
            self.now = hz
            if save:
                self.saved = hz
    def lanes(self):
        return change.Change(KEY, lambda: self.now, self.write, lambda: self.id, wait=None, name="refresh rate")

real_put, real_delete = store.put, store.delete
def fresh(hz=60):
    real_delete(KEY)
    return Screen(hz)
def dying(screen, at):
    """A Lanes that is killed just before (even) or just after (odd) its `at`-th step that leaves a trace."""
    n = [0]
    def step(fn):
        def run(*a):
            if n[0] == at: raise Killed
            n[0] += 1
            fn(*a)
            if n[0] == at: raise Killed
            n[0] += 1
        return run
    c = screen.lanes()
    c.write = step(screen.write)
    store.put, store.delete = step(real_put), step(real_delete)
    return c
def alive():
    store.put, store.delete = real_put, real_delete

# --- each step, once and twice
s = fresh(); c = s.lanes()
c.start(144)
check("a try is not saved by Windows, and the way back is on disk", (s.now, s.saved) == (144, 60) and store.get(KEY)["back"] == 60)
c.start(144); c.keep(); c.keep()
check("yes keeps it, twice is the same as once", (s.now, s.saved) == (144, 144) and c.state()["undo"] and not c.state()["trying"])
c.start(120); c.keep(); c.undo(); c.undo()
check("undo after two changes goes to the first rate", (s.now, s.saved, store.get(KEY)) == (60, 60, None), (s.now, s.saved))
c.start(144); c.keep(); c.start(120); c.go_back(); c.go_back()
check("no goes back to the kept rate and its undo is still there", s.now == 144 and c.state() == dict(undo=True, trying=False, back=60, left=0), c.state())
c.start(60); c.keep()
check("choosing the first rate again leaves nothing to undo", s.now == s.saved == 60 and store.get(KEY) is None)

seen = []
s.write_real = s.write
c = change.Change(KEY, lambda: s.now, lambda v, save: (seen.append(store.get(KEY)), s.write_real(v, save)), lambda: s.id, wait=None)
c.start(144)
check("the way back is saved before the screen changes", seen and seen[0] and seen[0]["back"] == 60)
c.go_back()

for fault in ("refuse", "deaf"):
    s = fresh(); c = s.lanes(); setattr(s, fault, True)
    try: c.start(144); told = False
    except (ValueError, RuntimeError): told = True
    check(f"a screen that says no ({fault}) is told and left alone", told and s.now == s.saved == 60 and store.get(KEY) is None)

s = fresh(); c = s.lanes(); c.start(144); s.now = 120
c.go_back(); check("a rate changed outside Lanes meanwhile is left alone", s.now == 120 and store.get(KEY) is None)
s = fresh(); c = s.lanes(); c.start(144); c.keep(); s.id = "B"
try: c.undo(); told = False
except ValueError: told = True
check("another screen is never touched", told and s.now == 144 and not c.state()["undo"])
s.id = "A"; c.undo(); check("and undo is there again when the screen is back", s.now == s.saved == 60)
real_put(KEY, {"before": 60, "after": 144, "screen": "A"}); s.now = s.saved = 144
c.undo(); check("an undo saved by an older Lanes still works", s.now == s.saved == 60 and store.get(KEY) is None)
for bad in ([], "x", 7, {"before": 60}, {"after": 1}):
    real_put(KEY, bad); c.recover(); c.undo()
    check(f"a damaged record does nothing: {bad!r}", s.now == 60 and not c.state()["undo"])
real_delete(KEY)

# --- the time limit, by the engine itself
s = fresh(); c = s.lanes(); c.wait = 0.2; c.start(144); left = c.state()["left"]
end = time.monotonic() + 10
while c.state()["trying"] and time.monotonic() < end: time.sleep(0.02)
check("nobody answers: it goes back by itself", s.now == 60 and 0 < left <= 0.2 and store.get(KEY) is None, (s.now, left))
c.start(144); c.keep(); time.sleep(0.4); check("kept in time: it stays", s.now == s.saved == 144)

s = fresh(); c = s.lanes(); c.start(144); c.until = time.monotonic() - 1
try: c.keep(); told = False
except ValueError: told = True
check("a late Keep cannot beat a delayed timer", told and s.now == s.saved == 60)
s = fresh(); c = s.lanes(); c.start(144); s.id = "B"
c.go_back()
check("a disconnected trial keeps its recovery record", s.now == 144 and store.get(KEY)["back"] == 60)
s.id = "A"; c.recover()
check("a reconnected trial recovers", s.now == 60 and store.get(KEY) is None)
for unavailable, action in itertools.product(("disconnected", "unreadable"), ("refresh", "keep")):
    s = fresh(); c = s.lanes(); c.wait = 60; c.start(144)
    if unavailable == "disconnected": s.id = "B"
    else: c.read = lambda: None
    c._out_of_time(store.get(KEY))
    check(f"{unavailable} trial stops asking at timeout", not c.state()["trying"] and store.get(KEY)["back"] == 60)
    s.id = "A"; c.read = lambda: s.now
    if action == "keep":
        try: c.keep(); told = False
        except ValueError: told = True
        check(f"{unavailable} timeout refuses Keep", told)
    else:
        c.state()
    check(f"{unavailable} timeout + {action} restores without saving", s.now == s.saved == 60 and store.get(KEY) is None)
s = fresh(); c = s.lanes(); c.start(144)
new = s.lanes(); new.wait = 15
try: new.keep(); told = False
except ValueError: told = True
check("a new timed owner cannot keep an inherited trial", told and s.now == s.saved == 60)
s = fresh(); c = s.lanes(); c.start(144)
def fail_save(v, save):
    if save: raise ValueError("can't save")
    s.write(v, save)
c.write = fail_save
try: c.keep(); told = False
except ValueError: told = True
check("failed save rolls the trial back", told and s.now == s.saved == 60 and store.get(KEY) is None)

# --- every order of steps up to four long, against what should be true
def do(c, step):
    try:
        c.start(step) if isinstance(step, int) else getattr(c, step)()
    except (ValueError, RuntimeError):
        pass
STEPS = (*RATES, "keep", "go_back", "undo", "recover")
# Reuse the SQLite connection across cases, retaining the transaction boundary of every write.
with store.one():
    wrong, n = [], 0
    for order in itertools.chain.from_iterable(itertools.product(STEPS, repeat=k) for k in range(1, 5)):
        s = fresh(); c = s.lanes(); n += 1
        with store.one():
            for step in order:
                do(c, step)
                r, st = store.get(KEY), c.state()
                if not st["trying"] and s.now != s.saved: wrong.append((order, step, "shown but not saved"))
                if s.now != 60 and not st["undo"]: wrong.append((order, step, "no way back"))
            c.undo(); c.undo()  # a trial first goes back to the kept rate, then that one is undone
            if (s.now, s.saved, store.get(KEY)) != (60, 60, None): wrong.append((order, "end", s.now, s.saved))
    check(f"all {n} orders of steps: always a way back, and undo ends at the start", not wrong, wrong[:3])

    # --- killed at every point of every step, then a new Lanes tidies up
    wrong, n = [], 0
    for restart, order in itertools.product((False, True), itertools.product(STEPS, repeat=3)):
        for at in range(14):
            s = fresh(); alive()
            with store.one():
                c, died = dying(s, at), None
                for step in order:
                    try: do(c, step)
                    except Killed: died = step; break
                alive()
                if died is None: break
                n += 1
                if restart: s.now = s.saved  # the PC lost power instead
                new = s.lanes(); new.recover(); new.recover()
                if s.now != s.saved or new.state()["trying"]: wrong.append((order, at, restart, "left half done"))
                new.undo()
                if (s.now, s.saved, store.get(KEY)) != (60, 60, None): wrong.append((order, at, died, s.now, s.saved, store.get(KEY)))
    alive()
    check(f"killed at {n} points: always tidied up, and undo ends at the start", n > 500 and not wrong, (len(wrong), wrong[:3]))

# --- odd values through the real door
disp = {"width": 1920, "height": 1080, "current": 60, "rates": [60, 144]}
nt._display_query = lambda: dict(disp)
nt._display_set_hz = lambda hz, save=True: disp.update(current=hz)
nt.RATE.wait = None
rnd, bad = random.Random(169), []
odd = [True, False, 0, -1, 10**30, 60.0, float("nan"), "144", "", [], {}, [144], b"144", 143, 145]
odd += [rnd.choice([rnd.randint(-10**9, 10**9), rnd.random(), "".join(map(chr, rnd.choices(range(32, 9000), k=5)))]) for _ in range(2000)]
for v in odd:
    if v in (60, 144) and type(v) is int: continue
    try: nt.refresh_rate(v); bad.append(v)
    except ValueError: pass
    except Exception as e: bad.append((v, e))
check(f"{len(odd)} odd values are refused and change nothing", not bad and disp["current"] == 60 and store.get("native_hz_undo") is None, bad[:4])
r = nt.refresh_rate(144); check("the page is told what is being tried", r["trying"] and r["back"] == 60 and r["current"] == 144)
r = nt.refresh_rate(keep=False); check("and that it went back", not r["trying"] and r["current"] == 60)

disp["_panels"] = ["panel A"]
nt.refresh_rate(144)
nt.refresh_rate(keep=True)
disp["_panels"] = ["panel B"]
check("another panel with the same resolution and rates cannot undo", not nt.refresh_rate()["undo"])
disp["_panels"] = ["panel A"]
nt.refresh_rate(undo=True)
real_put("native_hz_undo", dict(before=144, after=60, screen=[1920,1080,[60,144]]))
check("a 1.71 screen record still undoes", nt.refresh_rate(undo=True)["current"] == 144)
for invalid in (dict(keep="false"), dict(undo="no"), dict(hz=60, keep=True)):
    try: nt.refresh_rate(**invalid); told = False
    except ValueError: told = True
    check("reject conflicting or invalid actions", told and disp["current"] == 144)
# --- lint: the rule must not come undone somewhere else
src = Path(sys.argv[1])
import ast
class Lint(ast.NodeVisitor):
    def __init__(self): self.f, self.hits = [], []
    def visit_FunctionDef(self, n): self.f.append(n.name); self.generic_visit(n); self.f.pop()
    def visit_Call(self, n):
        if getattr(n.func, "id", "") == "_display_set_hz" and "refresh_rate" in self.f: self.hits.append(n.lineno)
        self.generic_visit(n)
lint = Lint(); lint.visit(ast.parse((src / "native_tray.py").read_text(encoding="utf8")))
users = [p.name for p in src.glob("*.py*") if p.name != "native_tray.py" and "_display_set_hz" in p.read_text(encoding="utf8")]
check("the rate is only ever changed through change.py", not lint.hits and not users, (lint.hits, users))
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
