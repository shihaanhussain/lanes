"""The per-user installer and the bundle builder, with stand-ins: no install, no prompt, no registry."""
import json, sys
from pathlib import Path
SRC, W = Path(sys.argv[1]), Path(sys.argv[2])
W.mkdir(parents=True, exist_ok=True)
sys.path[:0] = [str(SRC), str(SRC / "build")]
import install_runtime as rt, make_bundle as mb, updater

ok = []
def check(name, cond, info=""):
    ok.append(bool(cond)); print(("PASS " if cond else "FAIL ") + name + (f"  ({info})" if info and not cond else ""))

rt.APP_DIR = W / "app"; rt.APP_DIR.mkdir()
def helper(ready, old, can, setup):
    (rt.APP_DIR / "tweaks.py").write_text(
        f"import pathlib\ndef admin_ready(fresh=False): return {ready}\ndef admin_old(): return {old}\n"
        f"def can_admin(): return {can}\ndef setup_admin():\n    pathlib.Path('asked').touch()\n    {setup}\n"
        "def remove_admin(): pathlib.Path('removed').touch()\n", encoding="utf-8")
    (rt.APP_DIR / "asked").unlink(missing_ok=True)
    return rt.refresh_helper(sys.executable), (rt.APP_DIR / "asked").exists()
check("no helper set up: no Windows prompt", helper(False, False, True, "return True") == ("current", False))
check("helper already matches: no Windows prompt", helper(True, False, True, "return True") == ("current", False))
check("standard account: no Windows prompt", helper(True, True, False, "return True") == ("current", False))
check("old helper: updated with one prompt", helper(True, True, True, "return True") == ("updated", True))
check("declined prompt: Lanes stays, helper waits", helper(True, True, True, "return False") == ("waiting", True))
check("a helper error never fails the install", helper(True, True, True, "raise OSError('x')") == ("waiting", True))
helper(False, False, True, "return True")
source = rt.app_source
rt.app_source = lambda: rt.APP_DIR  # the stand-in tweaks: the real one would remove this PC's helper
if Path(rt.app_source()).resolve() != (W / "app").resolve():
    sys.exit("not isolated")
gone = rt.remove_helper()
check("uninstall removes the admin helper too", gone and (rt.APP_DIR / "removed").exists())
rt.app_source = source
rt.remove_helper = rt.refresh_helper = None  # nothing below may reach the real helper

# what setup offers
check("new PC: Install only", rt.choices(None, "1.50.0") == ["install"])
have = lambda v: {"version": v, "kind": "python"}
check("older Lanes: Update, Repair, Uninstall", rt.choices(have("1.9.0"), "1.50.0") == ["update", "repair", "uninstall"])
check("same Lanes: Repair and Uninstall", rt.choices(have("1.50.0"), "1.50.0") == ["repair", "uninstall"])
check("newer Lanes: never downgraded", rt.choices(have("1.51.0"), "1.50.0") == ["uninstall"])
check("unreadable version can be put right", rt.choices(have("unknown"), "1.50.0")[0] == "update")
rt.INSTALL_ROOT, rt.APP_DIR = W / "none", W / "none" / "app"
rt.UNINSTALL_KEY = "Software\\LanesNoSuchKey"
check("nothing installed is seen as nothing", rt.installed() is None)
rt.INSTALL_ROOT.mkdir(); (rt.INSTALL_ROOT / "Lanes.exe").touch()
check("the old single-file Lanes is found", rt.installed() == {"version": "unknown", "kind": "exe"})
rt.APP_DIR.mkdir(); (rt.APP_DIR / "lanes_app.pyw").write_text('VERSION = "1.49.1"\n')
check("the installed version is read", rt.installed() == have("1.49.1"))
check("another Lanes copy isn't mistaken for the installed one", rt.running() == [])

# the window, with stand-ins for the work itself
import time, tkinter as tk, setup_window as sw
def drive(found, press, only=None, busy=(), fail=None):
    asked, calls, left = [], [], list(busy)
    rt.installed, rt.running = (lambda: found), (lambda: left.pop(0) if left else [])
    rt.ask_to_quit = lambda pids: asked.append(pids) or True
    def do(name):
        calls.append(name)
        if fail:
            raise fail
        return {"version": "1.50.0", "pythonw": "x", "admin_helper": "current"}
    rt.install, rt.uninstall = do, (lambda wipe=False: calls.append(("uninstall", wipe)) or "removed")
    root = tk.Tk(); root.withdraw()
    s = sw.Setup(root, only)
    seen = [b for b in s.buttons if b != "close"]
    for name in press:
        s.buttons[name].invoke()
    end = time.time() + 8
    while calls == [] and press and time.time() < end or s.busy and time.time() < end:
        root.update(); time.sleep(.02)
    for _ in range(20):
        root.update(); time.sleep(.02)
    out = seen, calls, s.title.cget("text"), asked
    root.destroy()
    return out
new = rt.read_version(SRC / "lanes_app.pyw")
check("window on a new PC shows only Install", drive(None, [])[0] == ["install"])
check("window on a PC with Lanes shows Repair and Uninstall, not Install", drive(have(new), [])[0] == ["repair", "uninstall"])
check("window with an older Lanes leads with Update", drive(have("1.40.0"), [])[0] == ["update", "repair", "uninstall"])
check("Update runs and says so", drive(have("1.40.0"), ["update"])[1:3] == (["update"], "Lanes is updated"))
r = drive(have(new), ["repair"], busy=[[7], [7]])
check("an open Lanes is asked to quit first", r[1] == ["repair"] and r[3] == [[7]], r)
check("Uninstall asks once more and keeps settings", drive(have(new), ["uninstall", "uninstall"])[1:3] == ([("uninstall", False)], "Lanes is removed"))
check("Uninstall alone does nothing before the second click", drive(have(new), ["uninstall"], busy=[])[1] == [])
check("Settings > Apps opens straight on Uninstall", drive(have(new), [], only="uninstall")[0] == ["uninstall"])
check("a failure is explained, not hidden", drive(None, ["install"], fail=PermissionError(5, "x"))[2] == "Setup couldn't finish")

need = set(mb.packages())
check("the bundle carries what the window needs", {"psutil", "pillow", "pystray", "pywebview", "pythonnet", "clr-loader", "bottle"} <= need, need)
check("build tools stay out of the bundle", "pyinstaller" not in need, need)
rt.copy_app(SRC, W / "copy")
got = {p.name for p in (W / "copy").iterdir()}
check("the copy has the app, page and vendor files", {"lanes_app.pyw", "lanes.ico", "web", "audio_vendor", "rawaccel"} <= got, got)
check("the copy has no databases, notes or tests", not any(n.endswith((".db", ".md", ".log")) or n == "tests" for n in got), got)

base = updater.DOWNLOADS + "v9.0.0/"
asset = lambda n: {"name": n, "size": 1, "browser_download_url": base + n}
names = ["Lanes.exe", "Lanes.exe.sha256", "Lanes-9.0.0-win64.zip", "Lanes-9.0.0-win64.zip.sha256"]
def latest(n):
    updater._get = lambda url, timeout=15: json.dumps({"tag_name": "v9.0.0", "html_url": "x", "assets": [asset(a) for a in n]}).encode()
    return (updater.check("1.0.0", force=True) or {}).get("url")
updater.HOME, updater.CACHE = W, W / "update.json"
check("installed with Python: the update is the zip", latest(names) == base + names[2])
sys.frozen = True
check("Lanes.exe: the update is still the exe", latest(names) == base + names[0])
check("Lanes.exe ignores a release with only the zip", latest(names[2:]) is None)
del sys.frozen
print(f"{sum(ok)} of {len(ok)}")
sys.exit(0 if all(ok) else 1)
