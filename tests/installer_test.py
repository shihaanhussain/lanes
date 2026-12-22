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
rt.remove_helper()
check("uninstall removes the admin helper too", (rt.APP_DIR / "removed").exists())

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
