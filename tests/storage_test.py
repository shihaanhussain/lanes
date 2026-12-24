"""Storage map on a stand-in folder tree this test makes itself. Nothing outside it is read or changed.
Usage: py storage_test.py <lanes dir> <work dir>"""
import os, shutil, subprocess, sys, time
from pathlib import Path

WORK = Path(sys.argv[2]) / "storagetest"
shutil.rmtree(WORK, ignore_errors=True)
os.environ["LANES_HOME"] = str(WORK / "home")
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import storage

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))


T = WORK / "tree"
files = {"a/big.bin": 300_000, "a/b/c/deep.bin": 200_000, "a/b/one.txt": 1_000, "z/small.txt": 10, "top.dat": 50_000,
         "Riot Games/VALORANT/game.pak": 999_999, "c/Riot Client.exe": 5}
for rel, n in files.items():
    p = T / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"\0" * n)
for i in range(120):
    (T / "many").mkdir(exist_ok=True)
    (T / "many" / f"f{i}.log").write_bytes(b"x" * (i + 1))
# a junction back to the tree: must not be followed (no loop, nothing counted twice)
subprocess.run(["cmd", "/c", "mklink", "/J", str(T / "a" / "loop"), str(T)], capture_output=True)
has_junction = (T / "a" / "loop").exists()

check("drives are listed with their space", any(d["total"] > 0 and d["root"] for d in storage.drives()))
s = storage.start(str(T))
check("a scan starts in the background", s["running"] or s["done"])
for _ in range(200):
    if storage.status(str(T))["done"]:
        break
    time.sleep(0.05)
st = storage.status(str(T))
check("the scan finishes", st["done"] and not st["error"], st)
v = storage.view(str(T))
want = sum(n for rel, n in files.items() if "riot" not in rel.lower()) + sum(range(1, 121))
check("the total is every file once, Riot's not read", v["size"] == want, (v["size"], want))
check("junctions aren't followed", not has_junction or "loop" not in {i["name"] for i in storage.view(str(T), ["a"])["items"]})
names = [i["name"] for i in v["items"]]
check("biggest first", names[0] == "a", names)
riot = next(i for i in v["items"] if i["name"] == "Riot Games")
check("a Riot folder shows as not read", riot["flag"] == "riot" and riot["size"] == 0 and riot["files"] == 0, riot)
c = storage.view(str(T), ["c"])
check("a Riot file isn't counted", c["items"][0]["flag"] == "riot" and c["items"][0]["size"] == 0 and c["size"] == 0, c["items"])
ab = storage.view(str(T), ["a", "b"])
check("a folder's size counts everything under it", ab["size"] == 201_000 and ab["files"] == 2, ab["size"])
check("biggest files are listed", v["big"][0]["path"].endswith("big.bin") and not any("game.pak" in b["path"] for b in v["big"]))
check("biggest files inside a folder stay inside it", all("\\a\\b\\" in b["path"] for b in ab["big"]))
check("file types are added up", {"ext": ".bin", "size": 500_000} in v["types"], v["types"][:3])
check("a folder that isn't there gives nothing", storage.view(str(T), ["nope"]) is None)
check("a file isn't opened as a folder", storage.view(str(T), ["top.dat"]) is None)
m = storage.view(str(T), ["many"])
check("long folders are cut to the biggest, with the rest counted", len(m["items"]) == storage.VIEW_MAX
      and m["rest"]["n"] == 120 - storage.VIEW_MAX and m["items"][0]["name"] == "f119.log")

calls = []
real = subprocess.Popen
subprocess.Popen = lambda *a, **k: calls.append(a[0])
check("a scanned file can be shown in Explorer", storage.reveal(str(T / "a" / "big.bin")) and calls and calls[-1][0] == "explorer.exe")
n = len(calls)
check("a Riot path is never shown", not storage.reveal(str(T / "Riot Games" / "VALORANT" / "game.pak")) and len(calls) == n)
check("a path outside every scan is refused", not storage.reveal(r"C:\Windows\notepad.exe") and len(calls) == n)
subprocess.Popen = real

try:
    storage.start(str(T / "gone"))
    check("a missing folder is refused", False)
except ValueError:
    check("a missing folder is refused", True)

storage.start(str(T))
storage.cancel(str(T))
for _ in range(200):
    if storage.status(str(T))["done"]:
        break
    time.sleep(0.05)
check("a scan can be stopped", storage.status(str(T))["done"])
# what the map draws: kinds, folders inside folders, and what can be built again
P = WORK / "proj"
for rel, n in {"app/package.json": 2, "app/node_modules/x/index.js": 90_000, "app/film/a.mp4": 400_000, "app/film/b.mp4": 200_000, "loose/node_modules/y.js": 80_000}.items():
    (P / rel).parent.mkdir(parents=True, exist_ok=True)
    (P / rel).write_bytes(b"0" * n)
storage.start(str(P))
for _ in range(200):
    if storage.status(str(P))["done"]:
        break
    time.sleep(0.05)
top = {i["name"]: i for i in storage.view(str(P))["items"]}
app = {i["name"]: i for i in storage.view(str(P), ["app"])["items"]}
check("a folder's colour is what fills it", top["app"]["kind"] == "video" and app["film"]["kind"] == "video" and app["node_modules"]["kind"] == "code", top["app"])
check("blocks hold the folders inside them", {k["name"] for k in top["app"]["kids"]} >= {"film", "node_modules"} and sum(k["size"] for k in top["app"]["kids"]) <= top["app"]["size"])
check("rebuildable only beside its project file", app["node_modules"]["again"] and not storage.view(str(P), ["loose"])["items"][0]["again"])
check("sizes add up", storage.view(str(P))["size"] == 770_002, storage.view(str(P))["size"])

check("nothing in the tree changed", all((T / rel).stat().st_size == n for rel, n in files.items()))

if has_junction:
    os.rmdir(T / "a" / "loop")
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
