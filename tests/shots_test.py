"""Screenshots on a stand-in screen: a drawn picture 480 pixels wide. The real screen, pointer and Pictures folder are never used.
Usage: py shots_test.py <lanes dir> <work dir>"""
import base64, ctypes, io, os, random, shutil, sys, types
from pathlib import Path
import tkinter as tk
from unittest.mock import patch

WORK = Path(sys.argv[2]) / "shotstest"
shutil.rmtree(WORK, ignore_errors=True)
WORK.mkdir(parents=True)
os.environ["LANES_HOME"] = str(WORK / "home")
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import shots
from PIL import Image, ImageDraw

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info != "" and not ok else ""))


# ---------- names and files ----------
check("the Pictures folder is Windows' own", shots.folder().name == "Lanes" and shots.folder().parent.is_dir(), shots.folder())
shots.folder = lambda: WORK / "Pictures" / "Lanes"
one = shots.fresh("Screenshot", ".png")
Image.new("RGB", (900, 500), "#3158dc").save(one)
two = shots.fresh("Screenshot", ".png")
check("two captures in one second get two names", one != two and shots.NAME.match(two.name), two.name)
(shots.folder() / "holiday.png").write_bytes(one.read_bytes())
check("only Lanes' own captures are listed", [x["name"] for x in shots.recent()] == [one.name], shots.recent())
check("no way out of the folder", not any(shots.path_of(n) for n in ("holiday.png", "..\\..\\secret.png", "Screenshot ..\\x.png", str(one), "", "Screenshot a/b.png")))
check("a small copy for the list", shots.thumb(one.name).startswith("data:image/jpeg;base64,") and len(shots.thumb(one.name)) < 20000)
check("the whole picture to mark up", shots.picture(one.name).startswith("data:image/png;base64,") and shots.picture("holiday.png") == "")
name, why = shots.save_marked(one.name, shots.picture(one.name))
check("a marked-up picture is a new file", not why and name != one.name and (shots.folder() / name).stat().st_size and one.exists(), why)
check("something that isn't a picture is refused", shots.save_marked(one.name, "data:image/png;base64," + base64.b64encode(b"MZ not a picture").decode())[1]
      and shots.save_marked(one.name, "file:///c:/x")[1])
gone = []
import tobin
tobin.move, real_move = (lambda p: (gone.append(p), "")[1]), tobin.move
check("removing sends it to the Recycle Bin", shots.remove(one.name) == "" and gone == [str(one)] and shots.remove("..\\x.png"), gone)
tobin.move = real_move
check("settings: copy on, opening off at first", shots.options() == {"copy": True, "open": False})
shots.set_option("open", True)
check("a setting is kept", shots.options()["open"] and shots.set_option("run", True))
shots.busy[0] = lambda: True
check("off while a game's mode is on", "game" in shots.pick("area")["error"] and "game" in shots.pin(one.name))
shots.busy[0] = lambda: False
check("only known captures", "error" in shots.pick("rm"))

# ---------- the picker, on a drawn screen ----------
random.seed(4)
screen = Image.new("RGB", (480, 300), "#20242e")
d = ImageDraw.Draw(screen)
d.rectangle((60, 40, 299, 199), fill="#e8eaf0")
d.rectangle((150, 90, 349, 259), fill="#c03020")
X, Y = 140, 120
wins = [(X + 60, Y + 40, X + 300, Y + 200, 11), (X + 150, Y + 90, X + 350, Y + 260, 22)]
spot = [X + 10, Y + 10]
shots.aware()
shots.pointer = lambda: tuple(spot)
shots.monitor = lambda x, y: (X, Y, X + 480, Y + 300, 0)
shots.front = lambda win: None


def picker(mode, *steps):
    out = str(WORK / "pick.png")
    if os.path.exists(out):
        os.remove(out)
    spot[:] = [X + 10, Y + 10]
    # A real click while Tk processes root.update() can become a synthetic
    # selection. Keep every fixture withdrawn. Drive handlers explicitly.
    with patch.object(tk.Toplevel, "deiconify"), patch.object(tk.Toplevel, "lift"):
        p = shots.Picker(mode, out, (screen.copy(), X, Y, wins))
    assert all(not win.winfo_ismapped() for win in p.root.winfo_children())
    assert p.base.bind("<ButtonPress-1>") and p.base.bind("<ButtonRelease-1>")
    assert p.from_ is None
    e, seen = types.SimpleNamespace(), []
    for what, x, y, *later in steps:
        e.x_root, e.y_root = X + x, Y + y
        spot[:] = [X + later[0], Y + later[1]] if later else [X + x, Y + y]
        seen.append(p.words.cget("text"))
        getattr(p, what)(*([] if what == "whole" else [e]))
        if what == "move":
            seen.append(p.words.cget("text"))
            seen.append(tuple(round(v) for v in p.cv.coords(p.edge)))
    if not p.answer and not hasattr(p, "words_image"):
        p.end({})
    return p.answer, seen, (Image.open(out).convert("RGB") if os.path.exists(out) else None)


a, seen, im = picker("words", ("down", 100, 60), ("move", 180, 130), ("up", 220, 160))
check("OCR selection does not save a screenshot", not a and im is None)
a, seen, im = picker("area", ("down", 100, 60), ("move", 180, 130), ("up", 220, 160))
check("a dragged area is exactly those pixels", im and im.size == (121, 101) and im.tobytes() == screen.crop((100, 60, 221, 161)).tobytes(), im and im.size)
check("its size shows while dragging", "81 × 71" in seen, seen)
a, seen, im = picker("area", ("move", 200, 100), ("down", 200, 100), ("up", 200, 100))
check("a click takes the window in front there", im and im.size == (240, 160) and im.tobytes() == screen.crop((60, 40, 300, 200)).tobytes(), im and im.size)
check("the window under the pointer is outlined first", (60, 40, 300, 200) in seen, seen)
a, _, im = picker("area", ("move", 340, 240), ("down", 340, 240), ("up", 340, 240))
check("and the one behind it where it shows", im and im.size == (200, 170))
a, _, im = picker("area", ("whole", 5, 5))
check("Enter takes the whole screen", im and im.size == (480, 300) and a["w"] == 480)
a, _, im = picker("area", ("down", 100, 100), ("up", 420, 20))
check("dragging up and right works too", im and im.size == (321, 81)
      and im.tobytes() == screen.crop((100, 20, 421, 101)).tobytes())
# The cursor may have moved again while Windows delivered a queued event.
a, _, im = picker("area", ("down",100,100,120,120), ("up",320,250,120,120))
check("delayed drag uses event coordinates", im and im.tobytes() == screen.crop((100,100,321,251)).tobytes())
a, _, im = picker("area", ("down",100,100), ("up",100,100,320,250))
check("delayed click remains a click", im and im.size == (240,160))
a, _, im = picker("area", ("down",60,60), ("up",59,60))
check("one pixel drift cannot turn a window click into a monitor capture", im and im.size == (240,160))
old_x, old_y = X, Y
X, Y = -1920, -200
a, _, im = picker("record", ("down",10,20,50,50), ("up",100,110,50,50))
check("negative desktop origin uses event coordinates", a == {"box":(X+10,Y+20,X+101,Y+111)}, a)
X, Y = old_x, old_y
a, _, im = picker("area")
check("cancelled: nothing saved", a == {} and im is None)
a, _, im = picker("record", ("down", 100, 60), ("move", 180, 130), ("up", 220, 160))
check("the recorder gets a place, not a picture", a == {"box": (X + 100, Y + 60, X + 221, Y + 161)} and im is None, a)
a, seen, _ = picker("color", ("move", 320, 240), ("up", 320, 240))
check("nothing is picked without a press", a == {})
a, seen, _ = picker("color", ("down", 320, 240), ("up", 320, 240))
check("the colour under the pointer", a == {"color": "#C03020"}, a)
a, seen, _ = picker("ruler", ("down", 10, 10), ("move", 40, 50))
check("the ruler", any(isinstance(s, str) and s.startswith("50 px") and "30 across, 40 down" in s for s in seen), seen)

# ---------- a long page, scrolled on paper ----------
tall = Image.new("RGB", (400, 2600), "#ffffff")
d = ImageDraw.Draw(tall)
for n in range(150):
    d.text((20 + random.randrange(30), 12 + n * 17), f"Line {n} " + "".join(random.choice("abcdefghij klmnop") for _ in range(40)), fill="#111111")
head, foot, H = 40, 24, 500


def view(at):
    im = Image.new("RGB", (400, H), "#ffffff")
    im.paste(tall.crop((0, at, 400, at + H - head - foot)), (0, head))
    dd = ImageDraw.Draw(im)
    dd.rectangle((0, 0, 400, head - 1), fill="#203060")
    dd.text((10, 12), "A header that stays", fill="#ffffff")
    dd.rectangle((0, H - foot, 400, H), fill="#606060")
    dd.rectangle((392, head + at // 6, 399, head + 40 + at // 6), fill="#888888")  # its scroll bar moves
    return im


pos, end = [0], 2600 - (H - head - foot)
shots.time = types.SimpleNamespace(sleep=lambda s: None)
real_user = ctypes.windll.user32


class User:
    def __getattr__(self, n):
        return getattr(real_user, n)

    class WindowFromPoint:
        def __new__(cls, p):
            return 1

    def PostMessageW(self, h, m, a, b):
        pos[0] = min(end, pos[0] + 90)


shots.ctypes = types.SimpleNamespace(**{n: getattr(ctypes, n) for n in ("c_void_p", "c_size_t", "c_ssize_t")}, windll=types.SimpleNamespace(user32=User()))
shots.grab = lambda box=None: view(pos[0])
im, parts = shots.long_page((0, 0, 400, H), 1)
want = Image.new("RGB", (400, head + 2600 + foot))
want.paste(view(0).crop((0, 0, 400, head)), (0, 0))
want.paste(tall, (0, head))
want.paste(view(0).crop((0, H - foot, 400, H)), (0, head + 2600))
same = im.size == want.size and im.crop((0, 0, 385, im.height)).tobytes() == want.crop((0, 0, 385, want.height)).tobytes()
check("a long page is put together to the pixel, header and footer once", same, (im.size, want.size, parts))
pos[0] = 0
im, parts = shots.long_page((0, 0, 400, H), 1, go=lambda: False)
check("Esc stops it and keeps what there is", im.size == (400, H), im.size)
pos[0] = end
im, parts = shots.long_page((0, 0, 400, H), 1)
check("a page that doesn't scroll is one picture", im.size == (400, H) and parts == 1, (im.size, parts))

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
