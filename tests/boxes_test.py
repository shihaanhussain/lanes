"""Desktop boxes: what is saved, where they go, the drawing (real windows for a moment, behind the others) and the process.
Usage: py boxes_test.py <lanes dir> <work dir>"""
import os, sys, time, types
from pathlib import Path

WORK = Path(sys.argv[2]) / f"boxtest{os.getpid()}"
os.environ["LANES_HOME"] = str(WORK / "home")
os.environ["LANES_DB"] = str(WORK / "home" / "lanes.db")
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import boxes, store

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info != "" and not ok else ""))


# places
A = {"all": (0, 0, 2560, 1440), "work": (0, 0, 2560, 1392), "scale": 1.0}
B = {"all": (2560, 0, 6400, 2160), "work": (2560, 0, 6400, 2112), "scale": 1.5}
ka, kab = boxes.layout_key([A]), boxes.layout_key([A, B])
check("a set of screens has one name in any order", kab == boxes.layout_key([B, A]) and ka != kab)
check("another text size is another set", boxes.layout_key([{**A, "scale": 1.25}]) != ka)
spots = [boxes.place({}, ka, [A], "folder", n) for n in range(20)]
check("new boxes land on the screen, not on each other", all(0 <= x and x + a <= 2560 and 0 <= y and y + b <= 1392 for x, y, a, b in spots) and len({tuple(s[:2]) for s in spots[:16]}) == 16, spots)
pos = {kab: [3000, 100, 400, 300], ka: [100, 100, 300, 200]}
check("each set of screens keeps its own place", boxes.place(pos, kab, [A, B], "note", 0) == [3000, 100, 400, 300] and boxes.place(pos, ka, [A], "note", 0) == [100, 100, 300, 200])
check("a box is never lost off the screens", boxes.place({ka: [9000, -500, 400, 300]}, ka, [A], "note", 0) == [2160, 0, 400, 300], boxes.place({ka: [9000, -500, 400, 300]}, ka, [A], "note", 0))
check("a screen left of the main one works", boxes.place({"k": [-1000, 50, 300, 200]}, "k", [{"all": (-1920, 0, 0, 1080), "work": (-1920, 0, 0, 1040), "scale": 1}, A], "note", 0)[0] == -1000)

# what is saved, with a stand-in process
real_spawn = boxes._spawn


class Fake:
    def __init__(self, first):
        self.sent, self.code, self.stdout = [first], None, []
        self.stdin = types.SimpleNamespace(write=lambda s: self.sent.append(s), flush=lambda: None, close=lambda: None)
        self.poll = lambda: self.code

    def wait(self, _t):
        self.code = 0


made = []
boxes._spawn = lambda first: made.append(Fake(first)) or made[-1]
folder = WORK / "stuff"
(folder / "inner").mkdir(parents=True)
check("a folder that isn't there is refused", boxes.add("folder", path=str(WORK / "no")) and boxes.add("folder", path="stuff") and boxes.add("folder", path="") and boxes.add("x"))
riot = WORK / "Riot Games" / "VALORANT"
riot.mkdir(parents=True)
check("Riot's folders are left alone", "Riot" in boxes.add("folder", path=str(riot)))
check("nothing was started for those", made == [] and boxes.status()["list"] == [])
check("a folder box is added and shown", boxes.add("folder", path=f'"{folder}"') == "" and len(made) == 1 and boxes.status()["on"] and boxes.status()["list"][0]["title"] == "stuff")
boxes.add("note", "Ideas"); boxes.add("todo"); boxes.add("clock")
check("more boxes use the same process", len(made) == 1 and len(made[0].sent) == 4)
ids = {b["kind"]: b["id"] for b in boxes.status()["list"]}
boxes.heard({"id": ids["note"], "text": "a" * 30000, "title": "hacked", "path": "C:\\"})
boxes.heard({"id": ids["todo"], "items": [{"t": "Milk", "done": 1}, 5], "text": "no"})
boxes.heard({"id": ids["clock"], "pos": {ka: [1, 2, 300, 200], "bad": [1, 2], "worse": ["x", 1, 2, 3]}})
boxes.heard({"id": "nobody", "text": "x"})
d = {b["id"]: b for b in store.get("boxes")["list"]}
check("typed text is saved, and only text", len(d[ids["note"]]["text"]) == boxes.TEXT and d[ids["note"]]["title"] == "Ideas" and "path" not in d[ids["note"]])
check("to-dos are saved", d[ids["todo"]]["items"] == [{"t": "Milk", "done": True}] and "text" not in d[ids["todo"]])
check("a place is saved, a wrong one isn't", d[ids["clock"]]["pos"] == {ka: [1, 2, 300, 200]})
for n in range(20):
    boxes.heard({"id": ids["clock"], "pos": {f"s{n}": [1, 2, 3, 4]}})
check("only the last dozen sets of screens are kept", len(store.get("boxes")["list"][3]["pos"]) == 12)
check("a box is renamed, not to nothing", boxes.rename(ids["note"], "Plans") == "" and boxes.rename(ids["note"], "  ") != "" and boxes.status()["list"][1]["title"] == "Plans")
boxes.tick(True)
check("they close while a game's mode is on", made[0].code == 0 and boxes._PROC[0] is None and boxes.status()["paused"])
boxes.rename(ids["note"], "Plans 2"); boxes.tick(True)
check("and nothing brings them back during it", len(made) == 1)
boxes.tick(False); boxes.tick(False)
check("they come back once after it", len(made) == 2)
for _ in range(6):
    made[-1].code = 1
    boxes.tick(False)
check("boxes that keep ending aren't started for ever", len(made) <= 4 and "keep closing" in boxes.status()["error"], len(made))
boxes.turn(True)
check("turning them on tries again", boxes.status()["error"] == "" and boxes._PROC[0].poll() is None)
boxes.turn(False)
check("off means off", boxes._PROC[0] is None and not boxes.status()["on"])
for n in range(30):
    boxes.add("note")
check("there is a limit", len(boxes.status()["list"]) == boxes.MOST)
boxes.stop()

# a folder's contents
(folder / "b.txt").write_text("hello"); (folder / "A.lnk").write_bytes(b"x"); (folder / "hidden.txt").write_text("x")
os.system(f'attrib +h "{folder / "hidden.txt"}"')
got = boxes.listing(str(folder))
check("folders come first, hidden files don't", [g[0] for g in got] == ["inner", "A", "b.txt"] and [g[3] for g in got] == ["/", str(folder / "A.lnk"), ".txt"], got)
check("Windows' logos are found", all(boxes.logo(k)[:4] == b"\x89PNG" for k in ("/", ".txt", ".")) and boxes.logo("/") != boxes.logo("."))
import lanes
asked, real_png = [], lanes._icon_png
lanes._icon_png = lambda p, kind=0: asked.append((p, kind)) or ""
(folder / "Play.lnk").write_bytes("C:\\Riot Games\\Riot Client".encode("utf-16-le"))
boxes.logo(str(folder / "Play.lnk"))
check("a shortcut to Riot gets a plain logo", asked == [("x.lnk", 0x80)], asked)
lanes._icon_png = real_png
(folder / "Play.lnk").unlink()

# Simulate ownership changes without activating any windows.
def restored(pid, final=202):
    seen = iter([202, final])
    calls = []

    def owner(hwnd, result):
        boxes.ctypes.cast(result, boxes.ctypes.POINTER(boxes.w.DWORD))[0] = pid
        return 1

    u = types.SimpleNamespace(GetForegroundWindow=lambda: next(seen),
                              GetWindowThreadProcessId=owner,
                              SetForegroundWindow=lambda hwnd: calls.append(hwnd.value))
    boxes._restore_focus(u, 101)
    return calls


check("restore after Tk takes focus", restored(os.getpid()) == [101])
check("leave another app in front", restored(os.getpid() + 1) == [])
check("leave a late switch alone", restored(os.getpid(), 303) == [])

# the drawing: real windows, behind every other one
import tkinter as tk
# Other applications can legitimately change focus during icon loading.
# Sample the owner throughout startup, checking for retained focus after Tk setup.
ctypes = boxes.ctypes
user32 = ctypes.WinDLL("user32")
user32.GetForegroundWindow.restype = ctypes.c_void_p
user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
owners = set()


def sample_focus():
    hwnd = user32.GetForegroundWindow()
    pid = ctypes.c_ulong()
    if hwnd and user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid)):
        owners.add(pid.value)


sample_focus()
root = boxes.hidden_root(tk)
sample_focus()
desk = boxes.Desk(root, tk)
said = []
desk.say = lambda **m: said.append(m)
os.startfile = lambda p: opened.append(p)
opened = []


def run(secs, until=lambda: False):
    end = time.monotonic() + secs
    while time.monotonic() < end and not until():
        root.update(); sample_focus(); time.sleep(0.01)


LIST = [{"id": "f", "kind": "folder", "title": "Stuff", "path": str(folder)}, {"id": "n", "kind": "note", "title": "Note", "text": "Hi"},
        {"id": "t", "kind": "todo", "title": "To-do", "items": [{"t": "Milk", "done": False}]}, {"id": "c", "kind": "clock", "title": "Clock"}]
desk.sync(LIST)
sample_focus()
desk.root.after(100, desk.tick)
f, n, t, c = (desk.boxes[i] for i in "fntc")
run(6, lambda: ".txt" in desk.pics)
run(0.5)
check("all four are drawn", len(desk.boxes) == 4 and all(b.win.winfo_viewable() for b in desk.boxes.values()))
check("without taking the keyboard from anyone", os.getpid() not in owners and (bool(owners) or os.environ.get("CI")), f"own foreground={os.getpid() in owners}, owners={len(owners)}")
check("the folder shows its files and logos", [i[0] for i in f.items] == ["inner", "A", "b.txt"] and desk.pic(".txt") is not None)
run(3, lambda: c.time["text"] == boxes.clock()[0])  # the minute may have just changed
check("the clock shows the time", c.time["text"] == boxes.clock()[0] and c.date["text"] != "")
f.open(f.items[2][1]); run(0.3)
check("a file opens the way Windows opens it", opened == [str(folder / "b.txt")])
(folder / "new.txt").write_text("x")
run(8, lambda: len(f.items) == 4)
check("a new file appears by itself", "new.txt" in [i[0] for i in f.items])
n.text.insert("end", " there"); run(1.2)
check("typing is saved after a moment", said and said[-1] == {"id": "n", "text": "Hi there"}, said)
n.text.insert("end", "!"); root.update(); n.flush()
check("and at once when Lanes quits", said[-1]["text"] == "Hi there!")
t.mark(0); check("a to-do is ticked", said[-1]["items"] == [{"t": "Milk", "done": True}])
t.mark(0, True); check("and removed", said[-1]["items"] == [])
ev = lambda x, y: types.SimpleNamespace(x_root=x, y_root=y)
before = n.win.winfo_x(), n.win.winfo_y()
n.grab(ev(500, 500)); n.drag(ev(420, 540)); n.drop(ev(420, 540)); run(0.2)
p = said[-1]["pos"][desk.key]
check("a moved box says where it is", abs(p[0] - before[0] + 80) <= 8 and abs(p[1] - before[1] - 40) <= 8, (before, p))
n.grab(ev(0, 0)); n.drop(ev(0, 0)); count = len(said)
check("a plain click on the name isn't a move", len(said) == count)
real = boxes.screens
boxes.screens = lambda: [{"all": (0, 0, 1280, 720), "work": (0, 0, 1280, 680), "scale": 1.0}]
run(4, lambda: "1280x720" in desk.key); run(0.3)
check("fewer pixels: every box is still on the screen", all(b.win.winfo_x() + b.win.winfo_width() <= 1280 and b.win.winfo_y() + b.win.winfo_height() <= 680 for b in desk.boxes.values()))
check("nothing about that is saved", len(said) == count)
boxes.screens = real
run(4, lambda: "1280x720" not in desk.key); run(0.3)
check("back on the old screens, back in its place", [n.win.winfo_x(), n.win.winfo_y()] == p[:2], (n.win.winfo_x(), p))
os.rename(folder, WORK / "gone"); run(8, lambda: "isn't here" in f.state)
check("a missing folder is told, not a crash", "isn't here" in f.state)
os.rename(WORK / "gone", folder); run(8, lambda: not f.state)
check("and it comes back", len(f.items) == 4)
desk.sync([{**LIST[1], "title": "Renamed"}]); root.update()
check("removed boxes close, a renamed one stays", list(desk.boxes) == ["n"] and n.title["text"] == "Renamed" and n.text.get("1.0", "end-1c") == "Hi there!")
desk.inbox.put(("lanes", {"quit": True}))
try:
    run(2)
except tk.TclError:
    pass

# the real process, start to end
boxes._spawn = real_spawn
store.put("boxes", {"on": True, "list": [{"id": "z", "kind": "clock", "title": "Clock", "pos": {}}]})
boxes._GAMING[0] = False; boxes._TRIES.clear(); boxes.push()
proc = boxes._PROC[0]
check("the real process runs", proc.ready.wait(30) and proc.poll() is None)
t0 = time.monotonic(); boxes.stop()
check("and ends when asked", proc.poll() == 0 and time.monotonic() - t0 < 3, proc.poll())
proc = real_spawn({"boxes": store.get("boxes")["list"]}); proc.stdout.readline(); proc.stdin.close()  # it says when it's ready
check("and by itself when Lanes is gone", proc.wait(15) == 0)
check("a trial shows nothing and passes", boxes.trial())
import re, lanelook
css = [dict(re.findall(r"--([\w-]+): (#\w+)", part)) for part in (Path(sys.argv[1]) / "web" / "style.css").read_text(encoding="utf8").split("--page:")[1:3]]
full = lambda c: "#" + "".join(x * 2 for x in c[1:]) if len(c) == 4 else c
same = {"bg": "card", "ink": "ink", "mut": "muted", "hover": "soft", "hover2": "soft-2", "accent": "accent", "fill": "fill", "fill2": "fill-2"}
check("boxes and Setup wear the app's own colours", all(full(css[i][b]) == look[a] for i, look in enumerate((lanelook.LIGHT, lanelook.DARK)) for a, b in same.items()), css)
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
