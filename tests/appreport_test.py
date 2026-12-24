"""App report: finding an app's files, licence, signature, what runs and what can drive it, winget's table, and the commands.
Stand-in apps, a stand-in winget and stand-in registry lists; nothing installed is read. Usage: py appreport_test.py <lanes source folder> <scratch folder>"""
import json, os, subprocess, sys, time
from pathlib import Path

SRC, WORK = Path(sys.argv[1]), Path(sys.argv[2])
sys.path[:0] = [str(SRC), str(SRC / "build")]
WORK.mkdir(parents=True, exist_ok=True)
WORK = Path(os.path.realpath(WORK))
import appreport as A, cli, installed, make_bundle, netuse, startup, storeapps, system_tools  # noqa: E402

fails = 0


def check(name, ok, info=""):
    global fails
    fails += not ok
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info != "" and not ok else ""))


def build(target, kind="exe"):
    """A tiny real program that listens on this PC only and waits."""
    src = WORK / "p.cs"
    src.write_text('using System;using System.Net;using System.Net.Sockets;class P{static void Main(){var l=new TcpListener(IPAddress.Loopback,0);l.Start();System.Threading.Thread.Sleep(60000);}}')
    target.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([str(make_bundle.CSC), "/nologo", f"/target:{kind}", f"/out:{target}", str(src)], check=True, capture_output=True, creationflags=0x08000000)


# ---------- winget's table ----------
table = "\r\n".join(["Name                Id                 Version   Available", "-" * 60,
                     "Paint 2.0 Pro       Maker.Paint.Pro    2.0       2.1", "微信 app            Tencent.WeChat     < 3.9     4.0", "Python 3.14.5       Python.Python.3.14 3.14.5"])
rows = A.parse_list(table.replace("\r", ""))
check("winget's table is read, wide letters too", rows == [("Paint 2.0 Pro", "Maker.Paint.Pro", "2.0", "2.1"), ("微信 app", "Tencent.WeChat", "<3.9", "4.0"),
      ("Python 3.14.5", "Python.Python.3.14", "3.14.5", "")], rows)
check("and in any language", A.parse_list(table.replace("\r", "").replace("Name                Id                 Version   Available", "Nom                 ID                 Version   Disponible")) == rows)
check("an error text isn't a table", A.parse_list("No installed package found.") == [] and A.parse_list("") == [])
for text, kind in {"MIT": "open", "GPL-3.0-or-later": "open", "Apache-2.0 or MIT": "open", "Proprietary": "closed", "Proprietary (Freeware)": "free", "Freeware": "free",
                   "Commercial": "paid", "Shareware": "paid", "Free for personal use": "free", "Something": "", "Limited": ""}.items():
    check(f"licence “{text}” is {kind or 'left as it is'}", A.kind_of(text) == kind, A.kind_of(text))
check("the licence line in German and Japanese", A.LICENCE.search("Name: x\nLizenz: MIT\n")[1] == "MIT" and A.LICENCE.search("ライセンス: MIT")[1] == "MIT")

# ---------- stand-in apps ----------
P = WORK / "apps"
paint = P / "Paint" / "2.0.1"
build(P / "Paint" / "paint.exe", "winexe")
build(paint / "bin" / "paintcli.exe")
build(paint / "bin" / "crashdump.exe")
(paint / "plugins").mkdir(); (paint / "scripts").mkdir()
(paint / "scripts" / "a.py").write_text("x")
(P / "Paint" / "LICENSE.txt").write_text("MIT License\n\nPermission is hereby granted, free of charge")
build(P / "Tool" / "other.exe"); build(P / "Tool" / "another.exe")
(P / "Tool" / "LICENSE").write_text("Copyright (c) Electron contributors\nPermission is hereby granted, free of charge")
(P / "Tool" / "plugins" / "platforms").mkdir(parents=True)
(P / "Guard" / "EasyAntiCheat").mkdir(parents=True)
build(P / "Guard" / "EasyAntiCheat" / "eac.exe")
build(P / "Guard" / "guard.exe")
store = WORK / "WindowsApps" / "Maker.Notes_2.0.0.0_x64__abc123"
build(store / "notes.exe", "winexe")
(store / "AppxManifest.xml").write_text('<Package><Properties><PublisherDisplayName>Note Maker</PublisherDisplayName></Properties><Application Id="App" Executable="notes.exe">'
    '<uap:Protocol Name="mynotes"/><uap3:ExecutionAlias Alias="notes.exe"/></Application></Package>')


def entry(i, name, folder="", **k):
    return {"id": f"HKCU|{i}", "name": name, "publisher": "Maker", "version": "2.0", "date": "", "est": 1000, "folder": str(folder), "icon_raw": "", "uninstall": "", "noremove": False, "user": True, **k}


ES = [entry("paint", "Paint 2.0 Pro", paint), entry("tool", "Zed Thing", P / "Tool"), entry("none", "Nowhere"), entry("riot", "Riot Client", P / "Guard", publisher="Riot Games"),
      entry("shared", "Shared", os.environ["ProgramFiles"]), entry("guard", "Guard Game", P / "Guard"), entry("win", "Winny", os.environ["SystemRoot"])]
installed.read_entries = lambda: [dict(e) for e in ES]
storeapps.rows = lambda: ([{"id": "STORE|" + store.name, "name": "Notes", "version": "2.0.0.0", "folder": str(store), "can_uninstall": True}], False)
asked = []


def winget(*a, **k):
    asked.append(a)
    return table.replace("\r", "") if a[0] == "list" else "Found Paint\nVersion: 2.1\nLicense: Commercial\nLicense Url: https://x\n"


A._winget = winget
A._registered = lambda: {"com": [(A._norm(f'"{P}\\Paint\\paint.exe" /automation'), "Paint.Application")], "links": [(A._norm(f'"{P}\\Paint\\paint.exe" "%1"'), "paintapp"), ("c:\\else\\b.exe", "other")]}
startup.apps = lambda: [{"name": "Paint Helper", "command": f'"{P}\\Paint\\paint.exe" -tray', "on": False}, {"name": "Not mine", "command": f"{P}\\Paint 2\\paint.exe", "on": True}]
netuse._read = lambda start: [{"id": str(P / "Paint" / "paint.exe"), "name": "Paint", "down": 500, "up": 20}, {"id": "Maker.Notes_abc123", "name": "Notes", "down": 7, "up": 1}]
real_ps, sign = system_tools.ps, {"status": "Valid", "signer": "Maker Ltd", "tasks": "Paint Update"}
system_tools.ps = lambda s, **k: dict(sign)

run = [subprocess.Popen([str(P / "Paint" / "paint.exe")], creationflags=0x08000000), subprocess.Popen([str(store / "notes.exe")], creationflags=0x08000000)]
try:
    time.sleep(0.8)
    first = A.report("HKCU|paint")
    check("the report opens at once, the slower parts follow", first["loading"] and first["name"] == "Paint 2.0 Pro", first)
    r = A.full("HKCU|paint")
    check("a version folder belongs to the app above it", r["folder"] == str(P / "Paint") and r["exe"].endswith("paint.exe"), (r["folder"], r["exe"]))
    check("its command-line program, not its crash helper or window", [c["name"] for c in r["commands"]] == ["paintcli.exe"], r["commands"])
    check("automation, links, scripts and plug-ins", r["automation"] == ["Paint.Application"] and r["links"] == ["paintapp"] and r["scripts"] == [r"2.0.1\scripts"] and r["plugins"] == [r"2.0.1\plugins"], r)
    check("what runs by itself", r["startup"] == [{"name": "Paint Helper", "on": False}] and r["tasks"] == ["Paint Update"], (r["startup"], r["tasks"]))
    check("signature, licence and update", r["signed"] == {"state": "yes", "by": "Maker Ltd"} and r["licence"] == {"name": "Commercial", "kind": "paid", "from": "winget's catalogue"} and r["update"] == "2.1", r)
    check("running now, and the port it listens on", r["running"]["n"] == 1 and r["running"]["ram"] > 0 and len(r["ports"]) == 1, (r["running"], r["ports"]))
    n = len(asked)
    A.full("HKCU|paint")
    check("asked again soon, nothing is read twice", len(asked) == n)
    check("winget is asked about this app only", [a for a in asked if a[0] == "show"] == [("show", "--id", "Maker.Paint.Pro", "--exact")], asked)
    A._winget, A._WINGET["rows"] = (lambda *a, **k: ""), None
    A._REP.clear()
    r = A.full("HKCU|paint")
    check("without winget its licence file is used", r["licence"] == {"name": "MIT", "kind": "open", "from": "its licence file"} and r["update"] == "", r["licence"])
    sign.update(status="HashMismatch")
    r = A.full("HKCU|tool")
    check("no guess at the main program, and a part's licence isn't the app's", r["exe"] == "" and r["licence"]["name"] == "" and r["plugins"] == [], r)
    check("a changed file is told", r["signed"]["state"] == "bad")
    r = A.full("HKCU|none")
    check("no folder: not known, not zero", r["folder"] == "" and "running" in r and "Runs by itself" not in A.words(r) and "What can drive it: not known" in A.words(r), A.words(r))
    check("a shared folder or Windows' own isn't one app's", A.full("HKCU|shared")["folder"] == "" and A.full("HKCU|win")["folder"] == "")
    check("Riot has no report", "alone" in A.report("HKCU|riot")["error"] and "HKCU|riot" not in A._REP and not A.find("riot"))
    r = A.full("HKCU|guard")
    check("anti-cheat inside a game's folder isn't looked at", "eac" not in json.dumps(r).lower() and [c["name"] for c in r["commands"]] == ["guard.exe"], r["commands"])
    check("an app that left has none", "list" in A.report("HKCU|gone")["error"])
    r = A.full("STORE|" + store.name)
    check("a Store app: maker, command, link, use", r["publisher"] == "Note Maker" and r["commands"] == [{"name": "notes.exe", "path": True}] and r["links"] == ["mynotes"] and r["running"]["n"] == 1
          and r["signed"]["state"] == "package", r)
    old = dict(r, folder=str(store).replace("2.0.0.0", "3.0.0.0"))
    check("still found when it runs from its last version", A._running(old)["running"]["n"] == 1)
    netuse._CACHE.clear()
    netuse._blocked = lambda *a: False
    netuse.usage("30d", True)
    check("internet use is its own", A._internet({"folder": "", "family": "Maker.Notes_abc123"})["net"] == {"down": 7, "up": 1}, netuse.ALL)

    def broken(*a, **k):
        raise RuntimeError("no")
    system_tools.ps = broken
    A._REP.clear()
    r = A.full("HKCU|paint")
    check("a part Windows won't answer leaves the rest", not r["loading"] and "signed" not in r and r["running"]["n"] == 1 and "Signature: not known" in A.words(r), r)

    # ---------- the commands ----------
    S = cli.Serve(None, lambda: False, lambda q: None, "9")
    r = S.run(["apps", "paint"])
    check("lanes apps", r["ok"] and r["data"]["apps"] == [{"name": "Paint 2.0 Pro", "version": "2.0", "publisher": "Maker"}] and "Riot" not in S.run(["apps"])["text"], r)
    r = S.run(["app", "paint", "2.0", "pro"])
    check("lanes app", r["ok"] and "paintcli.exe" in r["text"] and json.dumps(r) and r["data"]["automation"] == ["Paint.Application"], r)
    check("which one, none, and how", "Which one" in S.run(["app", "n"])["text"] and not S.run(["app", "zzz"])["ok"] and S.run(["app"])["code"] == 2 and not S.run(["app", "riot client"])["ok"])
    game = cli.Serve(None, lambda: True, lambda q: None, "9")
    check("not while a game's mode is on", not game.run(["app", "paint"])["ok"] and not game.run(["apps"])["ok"])
    system_tools.ps = real_ps
    got = A._signed({"exe": os.path.join(os.environ["SystemRoot"], "explorer.exe"), "folder": str(P / "Paint"), "store": False})
    check("Windows' own answer on a signature", got["signed"]["state"] == "yes" and "Microsoft" in got["signed"]["by"] and got["tasks"] == [], got)
    mods = WORK / "ps7" / "Microsoft.PowerShell.Security"
    mods.mkdir(parents=True)
    (mods / "Microsoft.PowerShell.Security.psd1").write_text("@{ModuleVersion='7.0.0.0';PowerShellVersion='3.0';NestedModules='Nope.dll';CmdletsToExport=@('Get-AuthenticodeSignature')}")
    os.environ["PSModulePath"] = f"{mods.parent};{os.environ.get('PSModulePath', '')}"
    got = A._signed({"exe": os.path.join(os.environ["SystemRoot"], "explorer.exe"), "folder": str(P / "Paint"), "store": False})
    check("also when Lanes was started from PowerShell 7", got["signed"]["state"] == "yes", got)
    got = A._signed({"exe": str(P / "Paint" / "paint.exe"), "folder": str(P / "Paint"), "store": False})
    check("and on an unsigned file", got["signed"] == {"state": "no", "by": ""}, got)
finally:
    for p in run:
        p.kill()
print(f"{fails} failed")
sys.exit(bool(fails))
