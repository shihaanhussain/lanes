"""Apps, with a recorded-style winget stand-in. Usage: py apphub_test.py <lanes dir> <work dir>"""
import copy, json, subprocess, sys, threading, time
from pathlib import Path
from unittest.mock import patch

WORK = Path(sys.argv[2]) / "apps"
WORK.mkdir(parents=True)
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import apphub as hub, store

versions = {"Example.Tool": "1.0", "Example.Held": "1.0", "Example.Game": "1.0"}
results, calls, changes = [], [], []
entered, resume = threading.Event(), threading.Event()
resume.set()


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))


def finish():
    end = time.monotonic() + 5
    while hub.job()["running"] and time.monotonic() < end:
        time.sleep(.01)
    return hub.job()["results"]


def export(ids):
    return {"Sources": [{"SourceDetails": {"Name": "winget", "Identifier": "Microsoft.Winget.Source_8wekyb3d8bbwe"},
                         "Packages": [{"PackageIdentifier": i, "Version": versions.get(i, "1.0")} for i in ids]}]}


table = """名称            ID                  バージョン  利用可能    ソース
------------------------------------------------------------------
日本語 ツール   Example.Tool        1.0         2.0         winget
Held            Example.Held        1.0         3.0         winget
Game            Example.Game        1.0                     winget
Short           Example.Lo…         1.0                     winget
"""
pins = """Nombre          Id                  Versión     Origen      Bloqueo
--------------------------------------------------------------------
Held            Example.Held        1.0         winget      Blocking
"""


def fake(args, **options):
    assert isinstance(args, list) and args[0] == "fake.exe" and not options.get("shell")
    assert not any(a.startswith(("--accept", "--ignore", "--force", "--silent")) for a in args)
    calls.append(args)
    verb, code, text = args[1], 0, ""
    if verb == "--version":
        text = "v1.12.0\r\n"
    elif verb in ("search", "list"):
        assert int(options["env"]["COLUMNS"]) >= 200
        text = table
    elif verb == "export":
        path = Path(args[args.index("--output") + 1])
        path.write_text(json.dumps(export(versions)), encoding="utf-8-sig")
    elif args[1:3] == ["pin", "list"]:
        text = pins
    else:
        assert "--exact" in args and "--disable-interactivity" in args
        ident = args[args.index("--id") + 1]
        if verb == "show":
            if ident == "Missing.App":
                code = 0x8A150014
            maker = "Riot Games" if ident == "Example.Game" else "Example & Co."
            text = f"""Found Tool [{ident}]
Version: 2.0
Publisher: {maker}
Homepage: https://example.org
Lizenz: MIT
Installer:
  Installer Type: msi
  Installer URL: https://example.org/tool.msi
"""
        else:
            assert verb in ("install", "upgrade", "uninstall", "pin")
            changes.append(args)
            entered.set()
            assert resume.wait(5)
            if ident == "Example.Bad":
                code = 0x8A150011 - 2**32
            elif verb == "uninstall":
                versions.pop(ident, None)
            elif verb != "pin" and ident != "Example.Lie":
                versions[ident] = "2.0"
                code = {"Example.Reboot": 0x8A150109, "Example.Already": 0x8A150061}.get(ident, 0)
    return subprocess.CompletedProcess(args, code, text.encode(), b"")


entries = [dict(name=n, publisher=p, version="1", id="HKCU|" + n, uninstall="gone.exe", noremove=False, folder="", icon_raw="") for n, p in
           [("Local", "Maker"), ("VALORANT", ""), ("Client", "Riot Games"), ("Vanguard", "")]]
path = WORK / "my list.json"
with patch.object(hub.subprocess, "run", fake), patch.object(hub, "_exe", return_value=None) as exe, \
        patch.object(hub.programs, "read_entries", return_value=entries):
    missing = [hub.status(), hub.search("x"), hub.details("x"), hub.installed(), hub.plan("install", []),
               hub.run({}), hub.hold("x", True), hub.skip("x", ""), hub.save_list(path), hub.read_list(path),
               hub.job(), hub.stop()]
    check("missing winget", all(not r["ok"] and "not available" in r["error"] for r in missing) and not calls)
    exe.return_value = "fake.exe"
    check("version", hub.status()["version"] == "v1.12.0")
    rows = hub.search("a & b")["items"]
    check("wide columns and clipped ID", rows[0]["name"] == "日本語 ツール" and len(rows) == 3 and "a & b" in calls[-1], rows)
    info = hub.details("Example.Tool")
    check("show fields", info["maker"] == "Example & Co." and info["licence"] == "MIT" and info["admin"] == "unknown"
          and info["installer_type"] == "msi" and info["installer_url"].endswith(".msi") and info["home"].startswith("https"))
    before = len(calls)
    for bad in ["--all", "A.B /x", "A.B\n", "A.B&dir", "A…", None, 1]:
        assert not hub.plan("install", [bad])["ok"] and not hub.hold(bad, True)["ok"] and not hub.details(bad)["ok"]
    check("bad IDs never reach winget", len(calls) == before)
    busy, crashed = threading.Lock(), []
    def fragile(args, **options):  # the real winget can crash when several start together, or now and then alone
        assert busy.acquire(blocking=False), "two winget questions at once"
        try:
            time.sleep(.02)
            if args[1] == "list" and not crashed:
                crashed.append(1)
                return subprocess.CompletedProcess(args, 0x8A150001, b"", b"")
            return fake(args, **options)
        finally:
            busy.release()
    with patch.object(hub.subprocess, "run", fragile):
        rows = hub.installed()["items"]
    check("one question at a time, asked again after a crash", crashed == [1])
    check("matched, held and unmatched", [r["id"] for r in rows] == ["Example.Tool", "Example.Held", "Example.Game", ""]
          and rows[0]["available"] == "2.0" and rows[1]["held"], rows)
    check("what Windows' list knows comes along", rows[-1]["maker"] == "Maker" and rows[-1]["key"] == "HKCU|Local" and rows[-1]["ico"] == "" and rows[0]["key"] == "", rows)
    rows.clear()
    n = len(calls)
    snap = hub.installed(False)
    check("snapshot independent and instant", snap["age"] >= 0 and snap["cached"] and snap["items"] and len(calls) == n)
    check("protected by name, ID or maker", all(not hub.plan("remove", [i])["ok"] for i in
          ["RiotGames.Client", "Other.Vanguard", "Other.Valorant", "Example.Game", "Unknown.App"]))
    check("native export", hub.save_list(path)["count"] == 3 and "Sources" in json.loads(path.read_text("utf-8-sig")))
    review = hub.read_list(path)
    check("import only reviews", review["action"] == "install" and len(review["items"]) == 2 and review["rejected"][0]["id"] == "Example.Game" and not changes)
    path.write_text(json.dumps(export(["Example.Tool", "--all"])))
    partial = hub.read_list(path)
    check("import separates bad IDs", partial["ok"] and len(partial["items"]) == 1 and partial["rejected"][0]["id"] == "--all")
    for bad in [None, {}, export(["--all"]), {"Sources": "x"}, {"Sources": [{"SourceDetails": []}]}]:
        path.write_text(json.dumps(bad))
        assert not hub.read_list(path)["ok"]
    edited = copy.deepcopy(partial)
    edited["items"][0]["args"].append("--force")
    check("tampered and invented plans", not hub.run(edited)["ok"] and not hub.run({})["ok"] and not changes)
    batch = hub.plan("install", ["Example.Bad", "Example.Tool", "example.tool"])
    check("superseded review", not hub.run(review)["ok"])
    check("JSON round trip", hub.run(json.loads(json.dumps(batch)))["ok"])
    done = finish()
    check("signed hash error then success", len(done) == 2 and "hash" in done[0]["error"] and done[1]["ok"], done)
    check("exact preview and no replay", changes == [i["args"] for i in batch["items"]] and not hub.run(batch)["ok"])
    check("run drops snapshot", not hub.installed(False)["cached"])
    check("pin and unpin", hub.hold("Example.Tool", True)["held"] and "--blocking" in changes[-1]
          and not hub.hold("Example.Tool", False)["held"] and changes[-1][2] == "remove")
    check("pins drop snapshot", not hub.installed(False)["cached"])
    hub.skip("Example.Tool", "2.0")
    check("skip stored", store.get("apphub_skip")["example.tool"] == "2.0" and hub.installed()["items"][0]["skipped"])
    n = len(changes)
    hub.run(hub.plan("update", ["Example.Held", "Example.Tool"]))
    check("held and skipped stay untouched", [r["state"] for r in finish()] == ["skipped", "skipped"] and len(changes) == n)
    hub.skip("Example.Tool", "1.9")
    for action, verb in [("update", "upgrade"), ("remove", "uninstall")]:
        hub.run(hub.plan(action, ["Example.Tool"]))
        check(action, finish()[0]["ok"] and changes[-1][1] == verb)
    versions["Example.Slow"] = versions["Example.Stays"] = "1.0"
    slow = [2]

    def late(args, **options):  # many uninstallers hand over to a second program and return before it has finished
        if args[1] == "uninstall":
            return subprocess.CompletedProcess(args, 0, b"", b"")
        if args[1] == "export" and "Example.Slow" in versions:
            slow[0] -= 1
            if slow[0] < 0:
                versions.pop("Example.Slow")
        return fake(args, **options)

    row = dict(id="Example.Slow", name="Slow", source="winget", version="1.0", available="", held=False, skipped=False)
    with patch.object(hub.subprocess, "run", late), patch.object(hub, "_SETTLE", .05), \
            patch.object(hub, "installed", return_value=dict(ok=True, items=[row, row | dict(id="Example.Stays")])):
        hub.run(hub.plan("remove", ["Example.Slow"]))
        check("an uninstaller that finishes late still counts", [r["state"] for r in finish()] == ["finished"] and slow[0] < 0)
        hub.run(hub.plan("remove", ["Example.Stays"]))
        check("an app that stays isn't called removed", [r["state"] for r in finish()] == ["unverified"])
    versions.pop("Example.Stays")
    entered.clear()
    resume.clear()
    batch = hub.plan("install", ["Example.One", "Example.Two"])
    hub.run(batch)
    check("one job with progress", entered.wait(2) and hub.job()["total"] == 2 and not hub.run(batch)["ok"])
    hub.stop()
    resume.set()
    check("stop after current app", [r["state"] for r in finish()] == ["finished", "cancelled"])

    batch = hub.plan("install", ["--bad", "Missing.App", "Example.Lie", "Example.Reboot", "Example.Already"])
    check("partial review", len(batch["rejected"]) == 2 and all(r["reason"] for r in batch["rejected"]))
    hub.run(batch)
    check("checked outcomes", [r["state"] for r in finish()] == ["unverified", "restart_needed", "already_installed"])
    ready = threading.Event()
    gate = threading.Barrier(4, action=ready.set, timeout=4)
    original = hub.details
    reviewed = []
    def slow(i):
        if not reviewed:
            gate.wait()
            resume.wait(4)
        return original(i)
    with patch.object(hub, "details", slow):
        resume.clear()
        worker = threading.Thread(target=lambda: reviewed.append(hub.plan("install", [f"A.{n}" for n in range(50)])))
        worker.start()
        check("four concurrent lookups", ready.wait(4))
        check("progress and cancellation", hub.job()["total"] == 50 and hub.stop()["stopping"])
        resume.set()
        worker.join(6)
        check("no cancelled token", reviewed and not reviewed[0]["ok"] and hub.job()["done"] <= 4)
    check("catalogue", len(hub.GOOD_FREE) == 25 and all(hub._valid(i["id"]) for i in hub.GOOD_FREE))

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
