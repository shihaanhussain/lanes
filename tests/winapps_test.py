"""Apps that came with Windows, on a stand-in for Windows' package list. Nothing is removed or installed.
Usage: py winapps_test.py <lanes dir> <work dir>"""
import os, sys
from pathlib import Path

WORK = Path(sys.argv[2]) / "winappstest"
os.environ["LANES_HOME"] = str(WORK / "home")
os.environ["LANES_DB"] = str(WORK / "home" / "lanes.db")
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import store, storeapps, winapps

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))


H = "_8wekyb3d8bbwe"
PC = {n: f"{n}_1.0.0.0_x64_{H}" for n in ("Microsoft.BingNews", "Microsoft.Paint", "microsoft.todos", "Microsoft.WindowsStore", "Some.OtherApp", "Microsoft.ScreenSketch")}
staged, stuck, calls, opened, down = set(), {"Microsoft.Paint"}, [], [], [False]


def ps(script, timeout=25, env=None):
    if down[0]:
        raise RuntimeError("no")
    if "Remove-AppxPackage" in script:
        name = env["LANES_PKG"].split("_")[0]
        calls.append(name)
        if name in stuck:
            raise RuntimeError("in use")
        staged.add(name); del PC[name]
        return True
    if "RegisterByFamilyName" in script:
        name = env["LANES_PFN"].split("_")[0]
        if name in staged:
            PC[name] = f"{name}_1.0.0.0_x64_{H}"
        return name in PC
    return [{"name": n, "full": f, "pfn": n + H} for n, f in PC.items()]


winapps.system_tools = storeapps.system_tools = type("S", (), {"ps": staticmethod(ps)})
os.startfile = lambda u: opened.append(u)
ids = lambda: [a["id"] for a in winapps.listing()["apps"]]
r = winapps.listing()
check("only known apps are listed, safe ones first", ids() == ["Microsoft.BingNews", "Microsoft.Paint", "Microsoft.ScreenSketch", "Microsoft.Todos", "Microsoft.WindowsStore"], ids())
check("each says what it is", all(a["what"].endswith(".") and a["advice"] in ("safe", "choice", "keep") for a in r["apps"]) and all(len(v) == 3 for v in winapps.APPS.values()))
check("what Windows and games lean on is kept", all(winapps.APPS[k][2] == "keep" for k in ("Microsoft.WindowsStore", "Microsoft.DesktopAppInstaller", "Microsoft.SecHealthUI", "Microsoft.XboxIdentityProvider", "Microsoft.StorePurchaseApp")))
got = winapps.remove(["Microsoft.WindowsStore", "Some.OtherApp", "Microsoft.Windows.ShellExperienceHost", "$(calc)", None])
check("kept, unknown and made-up names are refused", got == {"done": [], "failed": []} and not calls)
got = winapps.remove(["Microsoft.BingNews", "Microsoft.Paint", "Microsoft.Todos", "Microsoft.BingNews"])
check("several go at once, and a failure is told", got == {"done": ["News", "To Do"], "failed": ["Paint"]}, got)
r = winapps.listing()
check("removed ones can be seen", {x["name"] for x in r["removed"]} == {"News", "To Do"} and "Microsoft.BingNews" not in ids())
check("put back from Windows' own copy", winapps.restore("Microsoft.BingNews" + H) == "back" and "Microsoft.BingNews" in ids() and not opened)
staged.clear()
check("no copy left: the Store page opens", winapps.restore("microsoft.todos" + H) == "store" and opened == ["ms-windows-store://pdp/?PFN=microsoft.todos" + H] and winapps.removed())
check("only what Lanes removed can be put back", winapps.restore("Evil.App" + H) == "" and winapps.restore("a&b") == "" and len(opened) == 1)
PC["microsoft.todos"] = f"microsoft.todos_2.0.0.0_x64_{H}"
check("one that came back by itself leaves the list", winapps.listing()["removed"] == [])
store.put("store_removed", [{"pfn": "x' ; calc", "name": "n", "t": 1}, "junk", None])
check("damaged notes are skipped", winapps.removed() == [])
down[0] = True
check("Windows not answering is told", "error" in winapps.listing() and winapps.remove(["Microsoft.Paint"]) == {"done": [], "failed": ["Paint"]})
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
