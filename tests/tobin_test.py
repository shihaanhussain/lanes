"""Keep list, Recycle Bin guard, project junk, old installers, uninstall leftovers, Store apps and drive optimize,
all on stand-in folders. The Recycle Bin itself is a stand-in too: a folder in the scratch space.
Usage: py tobin_test.py <lanes source folder> <scratch folder>"""
import json, os, shutil, subprocess, sys, time
from pathlib import Path

SRC, WORK = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(SRC))
WORK.mkdir(parents=True, exist_ok=True)
WORK = Path(os.path.realpath(WORK))
import cleaner, dupes, installed, junk, leftovers, storage, store, storeapps, tobin, tweaks  # noqa: E402

fails = 0


def check(name, ok, info=""):
    global fails
    fails += not ok
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info != "" and not ok else ""))


def mk(p, data=b"x" * 1000, days=0):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    if days:
        os.utime(p, (time.time() - days * 86400,) * 2)
    return p


def wait(kind):
    end = time.time() + 60
    while junk.status(kind)["running"] and time.time() < end:
        time.sleep(0.05)
    return junk.status(kind)


BIN, moved = WORK / "bin", []
BIN.mkdir()


def fake_bin(path, ask_windows=False):
    moved.append((str(path), ask_windows))
    shutil.move(str(path), str(BIN / f"{len(moved)}-{Path(path).name}"))
    return True


dupes.to_recycle_bin = fake_bin
ENTRIES = []
installed.read_entries = lambda: list(ENTRIES)


def entry(id_, name, folder="", uninstall="", icon=""):
    return {"id": id_, "name": name, "publisher": "", "version": "1", "date": "", "est": 0, "folder": str(folder),
            "icon_raw": icon, "uninstall": uninstall, "noremove": False, "user": True}


# ---------- what must stay ----------
home = Path.home()
for p in ("C:\\", cleaner.WIN, cleaner.WIN / "System32", tweaks._program_files(), cleaner.PDATA, home, home.parent,
          home / "AppData", home / "AppData/Local", home / "AppData/Local/Temp", SRC, SRC / "web", SRC.parent, store.DB.parent):
    if Path(p).exists():
        check(f"stays: {Path(p).name or p}", tobin.refuse(p) and tobin.move(p) and Path(p).exists(), tobin.refuse(p))
for p in ("relative\\x", r"\\server\share\x", str(WORK / "a" / ".." / "b"), str(WORK / "nothing")):
    check(f"refused: {p[-14:]}", bool(tobin.refuse(p)))
riot = mk(WORK / "games" / "Riot Games" / "x.bin")
check("Riot folder stays", tobin.move(riot.parent) and riot.exists())
check("a folder holding a Riot folder stays", tobin.move(WORK / "games") and riot.exists())
real = mk(WORK / "real" / "keep.txt")
subprocess.run(["cmd", "/c", "mklink", "/J", str(WORK / "link"), str(real.parent)], capture_output=True)
check("a link stays", "link" in tobin.move(WORK / "link") and real.exists())
app = mk(WORK / "MyApp" / "bin" / "app.dll")
ENTRIES[:] = [entry("A", "My App", WORK / "MyApp"), entry("B", "Silly", "C:\\"), entry("C", "Silly2", home)]
check("an installed app's folder stays", "My App" in tobin.move(WORK / "MyApp") and "My App" in tobin.move(app) and app.exists())
free = mk(WORK / "free" / "a.bin")
check("an ordinary folder goes", tobin.move(WORK / "free") == "" and not free.exists())
ENTRIES.clear()

# ---------- keep list ----------
k = mk(WORK / "kept" / "sub" / "f.bin")
check("keep list: a drive is refused", bool(tobin.keep_add("C:\\")))
check("keep list: a missing folder is refused", bool(tobin.keep_add(str(WORK / "nope"))))
check("keep list: added once", tobin.keep_add(str(k.parent)) == "" and bool(tobin.keep_add(str(k.parent).upper())))
check("kept: itself, inside and around it all stay", all("keep list" in tobin.move(p) for p in (k.parent, k, WORK / "kept")) and k.exists())
check("a neighbour with a longer name isn't kept", not tobin.kept(str(k.parent) + "2"))
cache = WORK / "cache"
mk(cache / "a" / "1.bin"), mk(cache / "b" / "2.bin"), mk(cache / "3.bin")
cleaner.CATS.clear()
cleaner.CATS.update({"t": dict(name="T", group="Apps", paths=[str(cache)], note=""),
                     "adm": dict(name="A", group="Apps", paths=[str(cache)], note="", admin=True)})
cleaner.set_keep([str(cache / "a" / "1.bin"), 5, "relative"])
check("scan leaves out what is kept", cleaner.scan()["t"]["bytes"] == 2000)
cleaner.clean(["t"])
check("clean leaves the item holding a kept file, clears the rest",
      (cache / "a" / "1.bin").exists() and not (cache / "b").exists() and not (cache / "3.bin").exists())
job = WORK / "job"; job.mkdir()
mk(cache / "c.bin")
(job / "clean-00000000000000000000000000000001.json").write_text(json.dumps({"t": 1, "ids": ["adm"], "keep": [str(cache)]}))
cleaner.run_job(job, "clean-00000000000000000000000000000001.json")
check("the admin cleaner gets the keep list with its job", (cache / "c.bin").exists())
cleaner.set_keep([])
tobin.keep_remove(str(k.parent))
check("keep list: removed", tobin.keep_list() == [])

# ---------- Recycle Bin limits ----------
big = mk(WORK / "big.bin", b"x" * 5000)
lim = tobin.bin_limit
tobin.bin_limit = lambda p: (True, 4000)
check("too big for the Recycle Bin: left", "bigger" in tobin.move(big) and big.exists())
tobin.bin_limit = lambda p: (False, None)
check("no Recycle Bin on the drive: left", "no Recycle Bin" in tobin.move(big) and big.exists())
tobin.bin_limit = lim
check("this drive's own limit reads", isinstance(tobin.bin_limit(WORK)[0], bool), tobin.bin_limit(WORK))

# ---------- drive optimize ----------
check("optimize: only a fixed drive letter", cleaner.drive_of("optimize:C") == "C" and not any(
    cleaner.drive_of(x) for x in ("optimize:c", "optimize:CD", "optimize:C /X", "optimize:", "C", None, "optimize:C\n")))
ran, run0 = [], cleaner.subprocess.run
cleaner.subprocess.run = lambda cmd, **kw: ran.append(cmd) or subprocess.CompletedProcess(cmd, 0)
check("optimize without admin does nothing", cleaner.clean(["optimize:C"])["optimize:C"]["why"] == "admin" and not ran)
(job / "clean-00000000000000000000000000000001.json").write_text(json.dumps({"t": 2, "ids": ["optimize:C", "optimize:C & calc"]}))
cleaner.run_job(job, "clean-00000000000000000000000000000001.json")
cleaner.subprocess.run = run0
res = json.loads((job / "clean_result.json").read_text())["result"]
check("optimize runs Windows' defrag /O, once", len(ran) == 1 and ran[0][0].lower().endswith(r"system32\defrag.exe")
      and ran[0][1:] == ["C:", "/O"] and res == {"optimize:C": dict(freed=0, files=0, skipped=0, why=None)}, (ran, res))

# ---------- project junk ----------
P = WORK / "projects"
mk(P / "web" / "package.json"); mk(P / "web" / "node_modules" / "lib" / "i.js", days=30); mk(P / "web" / "node_modules" / "lib" / "test.pfx")
mk(P / "loose" / "node_modules" / "x.js")                      # no package.json beside it
mk(P / "py" / ".venv" / "pyvenv.cfg"); mk(P / "py" / "env" / "notes.txt")  # env without pyvenv.cfg is the user's own
mk(P / "py" / "__pycache__" / "a.pyc")
mk(P / "plain" / "build" / "thesis.docx")                      # build with no proof
mk(P / "own" / "package.json"); mk(P / "own" / "node_modules" / "fork" / ".git" / "HEAD")
have_git = bool(shutil.which("git"))
if have_git:
    g = P / "repo"
    git = lambda *a: subprocess.run(["git", "-C", str(g), "-c", "user.name=t", "-c", "user.email=t@example.com", *a], capture_output=True)
    mk(g / ".gitignore", b"dist/\ntarget/\nout/\n"); mk(g / "build" / "make.py"); mk(g / "dist" / "app.js"); mk(g / "out" / "kept.txt")
    mk(g / "target" / "deploy" / "prog-keypair.json"); mk(g / "package.json"); mk(g / "node_modules" / "vendored.js")
    git("init"); git("add", "."); git("add", "-f", "out/kept.txt"); git("commit", "-m", "t")
check("a search needs a folder first", junk.roots() == [])
try:
    junk.start("projects"); check("a search without folders is refused", False)
except ValueError:
    check("a search without folders is refused", True)
check("Windows can't be a project folder", bool(junk.add_root(str(cleaner.WIN))))
check("project folder added, a folder inside it isn't added twice", junk.add_root(str(P)) == "" and bool(junk.add_root(str(P / "web"))))
junk.start("projects")
s = wait("projects")
found = {os.path.relpath(x["path"], P) for x in s["items"]}
want = {r"web\node_modules", r"py\.venv", r"py\__pycache__"} | ({r"repo\dist"} if have_git else set())
check("only proven junk is listed", found == want and not s["error"], (found, s["error"]))
check("folders with a repository or keys are counted as left out", s["left"] == (2 if have_git else 1), s["left"])
check("fresh folders are marked", all(x["recent"] for x in s["items"]))
check("a path that wasn't found is refused", bool(junk.recycle("projects", str(P / "plain" / "build"))) and (P / "plain" / "build").exists())
mk(P / "py" / "__pycache__" / "new.pyc")
check("one that changed since the search stays", "changed" in junk.recycle("projects", str(P / "py" / "__pycache__")) and (P / "py" / "__pycache__").exists())
check("a picked one goes", junk.recycle("projects", str(P / "web" / "node_modules")) == "" and not (P / "web" / "node_modules").exists())
check("and leaves the list", r"web\node_modules" not in {os.path.relpath(x["path"], P) for x in junk.status("projects")["items"]})

# ---------- old installers ----------
D = WORK / "dl"
MSI = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"0" * 100
for n, b in {"tool.msi": MSI, "fake.msi": b"hello", "App Setup.exe": b"MZ" + b"0" * 50, "portable.exe": b"MZ00", "thesis.docx": b"PK00",
             "Install VALORANT.exe": b"MZ00", "FACEIT AC setup.exe": b"MZ00", "new.msi": MSI}.items():
    mk(D / n, b)
mk(D / "sub" / "deep.msi", MSI)
junk.downloads, dl0 = lambda: D, junk.downloads
age0 = cleaner._age_time
cleaner._age_time = lambda st: age0(st) - 20 * 86400
junk.start("installers")
s = wait("installers")
cleaner._age_time = age0
check("real installers only, never Riot or anti-cheat, not subfolders",
      {x["name"] for x in s["items"]} == {"tool.msi", "App Setup.exe", "new.msi"}, [x["name"] for x in s["items"]])
junk.start("installers")
check("nothing newer than 14 days is listed", wait("installers")["items"] == [])
check("Downloads is found", dl0().name != "" and dl0().is_absolute())

# ---------- storage map ----------
M = WORK / "map"
mk(M / "a" / "one.bin", b"x" * 3000); mk(M / "a" / "two.txt", b"x" * 1000); mk(M / "b.bin", b"x" * 500)
storage.start(str(M))
while storage.status(str(M))["running"]:
    time.sleep(0.05)
check("map: a path outside the scan is refused", bool(storage.recycle(str(big))) and big.exists())
check("map: a file goes", storage.recycle(str(M / "a" / "one.bin")) == "" and not (M / "a" / "one.bin").exists())
v = storage.view(str(M))
check("map: sizes, big files and types follow", v["size"] == 1500 and v["files"] == 2 and len(v["big"]) == 2
      and {t["ext"]: t["size"] for t in v["types"]}[".bin"] == 500, v)
check("map: a folder goes", storage.recycle(str(M / "a")) == "" and storage.view(str(M))["size"] == 500)
mk(M / "later.txt")
check("map: something newer than the scan is refused", bool(storage.recycle(str(M / "later.txt"))))

storage._SCANS["Q:\\"] = {**storage._SCANS[str(M)], "tree": ["Q:\\", 9, 3, {n: [n, 3, 1, {} if n != "pagefile.sys" else None, None]
                          for n in ("Windows", "Games", "pagefile.sys")}, None], "_big": [(3, "Q:\\Windows\\a.dll"), (3, "Q:\\Games\\b.pak")]}
v = storage.view("Q:\\")
check("map: no Recycle button on Windows' own", {i["name"]: i["stays"] for i in v["items"]} == {"Windows": True, "Games": False, "pagefile.sys": True}
      and {b["path"][3:]: b["stays"] for b in v["big"]} == {"Windows\\a.dll": True, "Games\\b.pak": False}, v)
del storage._SCANS["Q:\\"]

# ---------- uninstall leftovers ----------
L = WORK / "Vendor"
left = mk(L / "Cool Tool" / "settings.ini")
e = entry("X", "Cool Tool 5", L / "Cool Tool", "x.exe")
ENTRIES[:] = [e]
leftovers.note(e)
r = leftovers.listing()
check("still installed: nothing offered", r["items"] == [] and r["waiting"] == 1, r)
check("still installed: can't be recycled", bool(leftovers.recycle("X")) and left.exists())
ENTRIES.clear()
r = leftovers.listing()
check("just gone: waits for the uninstaller to finish", r["items"] == [] and r["waiting"] == 1, r)


def settle(i):
    d = store.get(leftovers.KEY); d[i]["gone"] -= 60; store.put(leftovers.KEY, d)


settle("X")
r = leftovers.listing()
check("then its folder is offered", [i["folder"] for i in r["items"]] == [str(L / "Cool Tool")], r)
ENTRIES[:] = [entry("Y", "Plugin", L / "Cool Tool" / "plugin")]
check("another app inside it: not offered", leftovers.listing()["items"] == [] and bool(leftovers.recycle("X")) and left.exists())
ENTRIES[:] = [entry("Y", "Plugin", "", f'"{L}\\Cool Tool\\p\\un.exe" /S')]
check("another app's uninstaller inside it: not offered", leftovers.listing()["items"] == [])
ENTRIES.clear()
check("recycled when asked, with Windows' own question allowed", leftovers.recycle("X") == "" and not left.exists() and moved[-1][1] is True)
check("and forgotten", leftovers.listing() == {"items": [], "waiting": 0})
for name, folder in (("Cool Tool", L), ("Chrome", mk(L / "Application" / "c.txt").parent), ("Common Files", mk(L / "Common Files" / "c").parent),
                     ("Users", home.parent), ("Windows", cleaner.WIN)):
    check(f"never offered: {name} in {folder.name}", bool(leftovers.why_not(name, str(folder), [])))
exe = L / "Busy App" / "ping.exe"
exe.parent.mkdir(parents=True)
shutil.copy(cleaner.WIN / "System32" / "ping.exe", exe)
pr = subprocess.Popen([str(exe), "-n", "30", "127.0.0.1"], stdout=subprocess.DEVNULL, creationflags=0x08000000)
time.sleep(0.5)
check("a folder something runs from isn't offered", leftovers.why_not("Busy App", str(exe.parent), []) == "in use")
pr.kill(); pr.wait()

# ---------- Store apps ----------
calls = []


def fake_ps(script, timeout=25, env=None):
    calls.append((script, (env or {}).get("LANES_PKG")))
    if "Get-AppxPackage" in script:
        return [{"name": "Notes", "full": "Acme.Notes_1.0_x64__abc", "version": "1.0", "folder": str(WORK)},
                {"name": "Store", "full": "Microsoft.WindowsStore_1_x64__8we", "version": "1", "folder": ""},
                {"name": "VALORANT", "full": "Riot.Valorant_1", "version": "1", "folder": ""}, {"name": None, "full": "x"}]
    return "true"


storeapps.system_tools.ps = fake_ps
storeapps.rows()
end = time.time() + 10
while storeapps._S["running"] and time.time() < end:
    time.sleep(0.02)
ls = installed.listing()
got = {a["name"]: a["can_uninstall"] for a in ls["apps"] if a.get("store")}
check("Store apps join the list; Windows' own stay, Riot isn't shown", got == {"Notes": True, "Store": False}, got)
check("removing asks Windows for that exact package", installed.uninstall("STORE|Acme.Notes_1.0_x64__abc") == ""
      and calls[-1][1] == "Acme.Notes_1.0_x64__abc" and "Acme" not in calls[-1][0])
n = len(calls)
check("an unknown or protected package is refused", all(installed.uninstall(i) for i in (
    "STORE|x; calc", "STORE|Microsoft.WindowsStore_1_x64__8we")) and not any("Remove" in c[0] for c in calls[n:]))
sys.exit(1 if fails else 0)
