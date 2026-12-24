"""The "lanes" command: the private channel, each command, the question in Lanes, the starter and PATH.
Stand-in folders, a stand-in PATH key and a stand-in Lanes. Usage: py cli_test.py <lanes source folder> <scratch folder>"""
import json, os, subprocess, sys, threading, time, uuid, winreg
from pathlib import Path

SRC, WORK = Path(sys.argv[1]), Path(sys.argv[2])
sys.path[:0] = [str(SRC), str(SRC / "build")]
WORK.mkdir(parents=True, exist_ok=True)
WORK = Path(os.path.realpath(WORK))
import cli, fetch, finder, junk, lanes, ramkeep, store, tidy, tobin  # noqa: E402

fails = 0
cli.ENV = rf"Software\LanesTest-{uuid.uuid4().hex[:8]}"
NOWIN = 0x08000000


def check(name, ok, info=""):
    global fails
    fails += not ok
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info != "" and not ok else ""))


def path_now():
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, cli.ENV) as k:
        return winreg.QueryValueEx(k, "Path")


class Api:
    on = []

    def running(self):
        return True

    def activate(self, name):
        lanes.ACTIVE = name
        self.on.append(name)


D = WORK / "Downloads"
D.mkdir()
for n in ("a.png", "b.pdf", "c&d (1).zip"):
    (D / n).write_bytes(n.encode())
    os.utime(D / n, (1.7e9, 1.7e9))
junk.downloads = lambda: D
tidy._system = lambda p, real=tidy._system: real(p) if not tobin.inside(tobin.norm(p), tobin.norm(WORK)) else False
tidy.FRESH_S = -1
game, asked, reply = [False], [], [True]
fetch._manage = lambda: None  # nothing is really downloaded
ramkeep.free = lambda: "Freed 1.0 GB of RAM."


def show(q):
    asked.append(q)
    if reply[0] is not None:
        threading.Timer(0.05, lambda: S.answer(q["id"], reply[0])).start()


S = cli.Serve(Api(), lambda: game[0], show, "9.9.9")


def run(*a, exe=None, stdin=None):
    """The real client, in its own process."""
    r = subprocess.run([*(exe or [sys.executable, "-B", str(SRC / "cli.py")]), *a], capture_output=True, input=stdin, timeout=60, creationflags=NOWIN)
    return r.returncode, r.stdout.decode("utf-8"), r.stderr.decode("utf-8")


try:
    # ---------- the starter and PATH ----------
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, cli.ENV) as k:
        winreg.SetValueEx(k, "Path", 0, winreg.REG_EXPAND_SZ, r"%USERPROFILE%\bin;C:\Tools;")
    code, _, err = run("status")
    check("switched off, it says so", code == 3 and "isn't open" in err, (code, err))
    import make_bundle
    exe = WORK / "lanes-new.exe"
    make_bundle.build_cli(exe, "9.9.9")
    check("the small program is used where Windows allows it", cli.hook(exe) == "exe" and not (cli.BIN / "lanes.cmd").exists())
    p = path_now()
    check("PATH gains one folder and keeps the rest", p == (rf"%USERPROFILE%\bin;C:\Tools;{cli.BIN}", winreg.REG_EXPAND_SZ), p)
    cli.hook(exe)
    check("only once", path_now() == p)
    L = [str(cli.BIN / "lanes.exe")]
    code, _, err = run("status", exe=L)
    check("Lanes closed, it says so quickly", code == 3 and "isn't open" in err, (code, err))
    S.start()
    check("the channel opens", S.on and not S.error, S.error)

    # ---------- commands ----------
    t = time.perf_counter()
    code, out, err = run("status", "--json", exe=L)
    took = time.perf_counter() - t
    d = json.loads(out)
    check("status, for programs", code == 0 and d["ok"] and d["data"]["version"] == "9.9.9" and d["data"]["mode"] is None and 0 < d["data"]["ram_percent"] <= 100, out)
    print(f"     lanes status took {took:.2f} s")
    check("in a second or two", took < 3, took)
    check("status, for people", "Mode: off" in run("status")[1])
    check("help needs nothing", run("help")[0] == 0 and run()[0] == 0)
    check("unknown commands are refused", run("format", "c:")[0] == 2 and run("uninstall", "x")[0] == 2 and run("status", "x")[0] == 2)
    code, out, _ = run("mode", "gaming", exe=L)
    check("mode on, any case", code == 0 and Api.on == ["Gaming"] and "* Gaming" in run("mode")[1], out)
    check("an unknown mode is refused", run("mode", "nope")[0] == 1 and Api.on == ["Gaming"])
    game[0] = True
    check("while playing only status and mode off work", run("find", "x")[0] == run("mode", "Focus")[0] == run("tidy")[0] == run("ram")[0] == run("download", "https://e.com/a")[0] == 1
          and run("status")[0] == 0 and run("mode", "off")[0] == 0 and Api.on[-1] is None, Api.on)
    game[0] = False
    link = "https://example.com/a b?x=1&y=2%20&z=\"q\""
    code, out, err = run("download", "https://example.com/v?x=1&y=2&calc", exe=L)
    check("a link with & arrives whole", code == 0 and fetch.JOBS[-1]["url"] == "https://example.com/v?x=1&y=2&calc" and fetch.JOBS[-1]["auto"], (out, err))
    check("a link from input, sound only", run("download", "-", "--sound", stdin=b"https://example.com/s?a=1&b=2\r\n")[0] == 0 and fetch.JOBS[-1]["kind"] == "sound" and fetch.JOBS[-1]["url"].endswith("a=1&b=2"))
    check("bad links and options are refused", run("download", "file:///c:/x")[0] == 1 and run("download", "https://e.com/x", "--exec", "y")[0] == 2 and run("download", "https://e.com/x", "--quality", "7")[0] == 1
          and run("download")[0] == 2 and len(fetch.JOBS) == 2, len(fetch.JOBS))
    fetch.JOBS[-1]["title"] = "bad\x1b]0;x\x07 \u202egnp name"
    code, out, _ = run("downloads")
    check("names can't play tricks on the terminal", code == 0 and "\x1b" not in out and "\u202e" not in out and "gnp name" in out, repr(out))
    check("searching needs folders picked in Lanes", run("find", "x")[0] == 1)
    finder.roots = lambda: [str(D)]
    finder.search = lambda q, n: {"items": [{"path": "C:\\é\\日本.txt", "size": 1, "mtime": 2, "snippet": f"a \x02{q}\x03 b"}], "more": False, "meant": ""}
    code, out, _ = run("find", "two", "words", "--json", exe=L)
    f = json.loads(out)["data"]["items"][0]
    check("search keeps words and letters whole", f["path"] == "C:\\é\\日本.txt" and f["text"] == "a two words b", out)
    check("free RAM", "Freed 1.0 GB" in run("ram")[1])

    # ---------- moving files asks ----------
    code, out, _ = run("tidy", "--json")
    check("tidy only shows", code == 0 and len(json.loads(out)["data"]["files"]) == 3 and not asked and (D / "a.png").exists(), out)
    page = tidy.plan(str(D))
    run("tidy")
    check("and leaves a list open in the window alone", page["id"] in tidy._PLAN)
    check("only listed folders", run("tidy", "C:\\Windows")[0] == 1 and run("tidy", "x", "y")[0] == 2 and run("tidy", "--go", "--undo")[0] == 2)
    reply[0] = False
    code, _, err = run("tidy", "--go")
    check("a no moves nothing", code == 1 and "was no" in err and (D / "a.png").exists() and len(asked) == 1 and "3 files" in asked[0]["text"], (err, asked))
    reply[0] = True
    check("and it can't keep asking", run("tidy", "--go")[0] == 1 and len(asked) == 1)
    S.no_until = 0
    code, out, err = run("tidy", "downloads", "--go")
    check("a yes moves them", code == 0 and "Moved 3 files" in out and (D / "Documents/b.pdf").exists(), (out, err))
    code, out, err = run("tidy", "--undo")
    check("undo asks too", code == 0 and "Put back 3 files" in out and (D / "b.pdf").exists() and len(asked) == 3, (out, err))
    cli.ASK_S, reply[0] = 0.3, None
    code, _, err = run("tidy", "--go")
    check("no answer means no", code == 1 and "Nobody answered" in err and (D / "b.pdf").exists() and not S.answer(asked[-1]["id"], True), err)
    S.no_until, cli.ASK_S = 0, 20
    got = []
    t1 = threading.Thread(target=lambda: got.append(run("tidy", "--go")))
    t1.start()
    while len(asked) < 5 and t1.is_alive():
        time.sleep(0.02)
    check("one question at a time", "already asking" in run("tidy", "--go")[2])
    game[0] = True
    S.answer(asked[-1]["id"], True)
    t1.join()
    check("a game that starts meanwhile stops it", got[0][0] == 1 and (D / "b.pdf").exists(), got)
    game[0] = False
    check("recent commands are listed", S.recent[0]["line"].startswith("lanes tidy") and any(not r["ok"] for r in S.recent))

    # ---------- the channel is private ----------
    good = cli.KEY.read_bytes()
    n = len(S.recent)
    cli.KEY.write_bytes(b"0" * 64)
    code, _, _ = run("mode", "Focus")
    check("a wrong key gets nothing", code == 3 and len(S.recent) == n and Api.on[-1] is None, code)
    cli.KEY.write_bytes(good)
    for junk_ in (b"\n", b"{}\n", b'{"b":"[\\"status\\"]","c":"x","m":"x"}\n', b"x" * 200000):
        try:
            with cli._connect() as f:
                cli._line(f)
                f.write(junk_)
                f.read(10)
        except (OSError, ValueError):
            pass
    idle = [cli._connect() for _ in range(3)]
    check("rubbish and idle callers don't stop it", run("status")[0] == 0 and len(S.recent) == n + 1)
    [f.close() for f in idle]
    r = subprocess.run(["powershell", "-NoProfile", "-Command", "$p=New-Object IO.Pipes.NamedPipeClientStream('.',$args0,'InOut'); $p.Connect(3000); ($p.GetAccessControl().Access | % { $_.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value }) -join ','; [Security.Principal.WindowsIdentity]::GetCurrent().User.Value".replace("$args0", "'" + cli.pipe_name()[9:] + "'")],
                       capture_output=True, text=True, timeout=60, creationflags=NOWIN)
    who = r.stdout.split()
    check("only this Windows user may open it", len(who) == 2 and who[0] == who[1], (r.stdout, r.stderr[-300:]))
    two = cli.Serve(Api(), lambda: False, show)
    two.start()
    check("a second program can't take its place", not two.on and "Another program" in two.error)
    many = [threading.Thread(target=lambda: got.append(run("mode"))) for _ in range(12)]
    got.clear()
    [t.start() for t in many], [t.join() for t in many]
    check("many at once are all answered", [g[0] for g in got] == [0] * 12, got)

    # ---------- off again, and the script where the program is blocked ----------
    t = time.perf_counter()
    S.stop()
    check("it closes at once", time.perf_counter() - t < 3 and run("status", exe=L)[0] == 3)
    S.start()
    check("and opens again", run("status", exe=L)[0] == 0)
    bad = WORK / "blocked.exe"
    bad.write_bytes(b"not a program")
    check("where Windows blocks it, a script is used", cli.hook(bad) == "script" and not (cli.BIN / "lanes.exe").exists())
    code, out, err = run("find", "two words", "--json", exe=["cmd", "/c", str(cli.BIN / "lanes.cmd")])
    check("the script works the same", code == 0 and "two words" in out, (code, out, err))
    code, out, err = run("status", "x", exe=["cmd", "/c", str(cli.BIN / "lanes.cmd")])
    check("with the same exit codes", code == 2, code)
    S.stop()
    cli.unhook()
    p = path_now()
    check("off: PATH, key and starter are gone, the rest stays", p == (r"%USERPROFILE%\bin;C:\Tools", winreg.REG_EXPAND_SZ) or p == (r"%USERPROFILE%\bin;C:\Tools;", winreg.REG_EXPAND_SZ), p)
    check("nothing left behind", not cli.BIN.exists() and not cli.KEY.exists())
    cli.unhook()
    check("a settings backup can't switch it on", "cli" in store.KEEP_ON_RESTORE)
finally:
    S.stop()
    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, cli.ENV)
print(f"{fails} failed")
sys.exit(bool(fails))
