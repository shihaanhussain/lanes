"""The per-user installer and the bundle builder, with stand-ins: no install, no prompt, no registry."""
import hashlib, io, json, os, subprocess, sys, zipfile
from contextlib import ExitStack
from unittest.mock import MagicMock, patch
from pathlib import Path
SRC, W = Path(sys.argv[1]), Path(sys.argv[2])
W.mkdir(parents=True, exist_ok=True)
sys.path[:0] = [str(SRC), str(SRC / "build")]
import install_runtime as rt, make_bundle as mb, updater

ok, failures = [], []
def check(name, cond, info=""):
    if not cond:
        failures.append(name)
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
with patch.object(rt.winreg, "OpenKey", side_effect=FileNotFoundError):
    check("the old single-file Lanes is found", rt.installed() == {"version": "unknown", "kind": "exe"})
rt.APP_DIR.mkdir(); (rt.APP_DIR / "lanes_app.pyw").write_text('VERSION = "1.49.1"\n')
check("the installed version is read", rt.installed() == have("1.49.1"))
other = MagicMock(info={"name": "pythonw.exe"}, pid=123)
other.exe.return_value = "pythonw.exe"
other.cmdline.return_value = ["pythonw.exe", str(W / "other" / "lanes_app.pyw")]
with patch("psutil.process_iter", return_value=[other]):
    check("another Lanes copy isn't mistaken for the installed one", rt.running() == [])

    other.cmdline.return_value = ["pythonw.exe", "-B", str(rt.APP_DIR) + "/LANES_APP.pyw"]
    check("mixed Windows separators still identify the installed app", rt.running() == [123])

# Real staging and swaps, with the Windows integration confined to stand-ins.
import setup_files

def trial():
    import winreg
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\FileSystem") as k:
        try: far = winreg.QueryValueEx(k, "LongPathsEnabled")[0]
        except OSError: far = 0  # off unless someone turned it on
    root = W / "Zoë 林" / ("long folder " * (16 if far else 2) + "x")
    src, py, home = W / "source", W / "runtime", W / "data"
    for folder in (src, py, home):
        folder.mkdir()
    for name in ("python.exe", "pythonw.exe", rt.RUNTIME_MARK):
        (py / name).touch()
    app, desk, menu, startup = root / "app", W / "Lanes.lnk", W / "menu.lnk", W / "startup.lnk"
    main = app / "lanes_app.pyw"
    def version(folder, v):
        (folder / main.name).write_text(f'VERSION = "{v}"')
    arguments = []
    def shortcut(path, *args):
        if len(args) >= 2: arguments.append(args[1])
        path.write_text(args[-1])
    def failed(call):
        try:
            call()
        except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired):
            return True
        return False
    with ExitStack() as stack:
        reg = MagicMock()
        stack.enter_context(patch.multiple(rt, INSTALL_ROOT=root, APP_DIR=app, START_MENU_LNK=menu,
            STARTUP_LNK=startup, SRC=src, running=lambda: [], desktop_dir=lambda: W, make_shortcut=shortcut,
            remove_helper=lambda: True, refresh_helper=lambda *a: "current", winreg=reg))
        stack.enter_context(patch.object(setup_files, "winreg", reg))
        stack.enter_context(patch.dict(sys.modules, cli=MagicMock(), browserlink=MagicMock()))
        stack.enter_context(patch.dict(os.environ, LANES_HOME=str(home)))
        stack.enter_context(patch.object(sys, "executable", str(py / "python.exe")))
        probe = stack.enter_context(patch.object(subprocess, "run", return_value=MagicMock(returncode=42)))
        stack.enter_context(patch.object(subprocess, "Popen"))
        version(src, "1.0.0")
        (home / "prefs").touch()
        (py / "pythonw.exe").unlink()
        check("missing Python explains recovery", failed(rt.install) and not app.exists())
        (py / "pythonw.exe").touch()
        rt.install()
        check("bundled install in a long Unicode path", (len(str(main)) > 260 or not far) and
              (app / "py" / "pythonw.exe").exists() and desk.exists() and menu.exists())
        check("fresh install adds no sign-in launch", not startup.exists() and
              all("--sign-in" not in a and "--min" not in a for a in arguments))
        arguments.clear()
        desk.unlink()
        startup.touch()
        version(src, "2.0.0")
        with patch("db_safety.before_upgrade",side_effect=OSError("disk full")):
            check("failed backup prevents upgrade",failed(lambda:rt.install("update")) and rt.read_version(main)=="1.0.0")
        with patch("db_safety.before_upgrade") as snapshot:
            rt.install("update")
            snapshot.assert_called_once_with()
        check("update respects desktop and startup", not desk.exists() and startup.read_text() == "Lanes 2.0.0")
        check("only existing startup shortcut gets both sign-in arguments", len(arguments) == 2
              and "--sign-in" not in arguments[0] and "--min" not in arguments[0]
              and arguments[1].endswith(" --min --sign-in"))
        main.unlink()
        check("missing entry point still offers repair", "repair" in rt.choices(rt.installed(), "2.0.0"))
        rt.install("repair")
        main.write_bytes(b"damaged")
        rt.install("repair")
        check("repair restores files and links", rt.read_version(main) == "2.0.0" and desk.exists())
        with patch.object(rt, "running", return_value=[123]):
            check("reopened app prevents repair", failed(lambda: rt.install("repair")) and main.exists())
            check("reopened app prevents uninstall", failed(rt.uninstall) and main.exists())
        if not main.exists():
            rt.install()
        version(src, "1.0.0")
        check("stale setup cannot downgrade", failed(lambda: rt.install("repair")) and rt.read_version(main) == "2.0.0")
        version(app, "2.0.0")
        shortcut(desk, "Lanes 2.0.0")
        version(src, "3.0.0")
        def unchanged():
            return main.exists() and rt.read_version(main) == "2.0.0" and desk.read_text() == "Lanes 2.0.0"
        probe.return_value.returncode = 1
        check("failed startup preserves prior version", failed(rt.install) and unchanged())
        probe.return_value.returncode = 42
        for error in (PermissionError("blocked"), subprocess.TimeoutExpired("probe", 45)):
            probe.side_effect = error
            check("blocked probe cleans stage", failed(rt.install) and unchanged() and not list(root.glob(".app-stage-*")))
        probe.side_effect = None
        with patch.object(rt.shutil, "copy2", side_effect=OSError(28, "full")):
            check("full disk cleans stage", failed(rt.install) and unchanged() and not list(root.glob(".app-stage-*")))
        with patch.object(rt, "make_shortcut", side_effect=PermissionError("locked")):
            check("shortcut failure restores app", failed(rt.install) and unchanged())
        version(app, "2.0.0")
        reg.SetValueEx.side_effect = PermissionError("denied")
        check("registration failure restores app and links", failed(rt.install) and unchanged())
        reg.SetValueEx.side_effect = None
        version(app, "2.0.0")
        shortcut(desk, "Lanes 2.0.0")
        # Simulate power loss between renames, then a retry without enough disk space.
        prev = root / ".app-prev-12345678"
        app.rename(prev)
        with patch.object(rt.shutil, "copy2", side_effect=OSError(28, "full")):
            check("retry recovers interrupted swap first", failed(rt.install) and unchanged())
        if prev.exists():
            prev.rename(app)
        rename = Path.rename
        def lock(path, dest):
            if dest == app:
                raise PermissionError("locked")
            return rename(path, dest)
        with patch.object(Path, "rename", lock):
            check("failed rollback keeps the good copy", failed(rt.install) and
                  any((p / main.name).exists() for p in root.glob(".app-prev-*")))
        rt.install()
        # Retry after losing power during copy, after the swap, or during Windows registration.
        (root / ".app-stage-12345678").mkdir()
        prev.mkdir(exist_ok=True)
        version(prev, "2.0.0")
        menu.write_text("stale")
        rt.install("repair")
        check("repair completes interrupted registration", not prev.exists() and not list(root.glob(".app-stage-*"))
              and menu.read_text() == "Lanes 3.0.0")
        for wipe in (False, True):
            startup.touch()
            rt.uninstall(wipe)
            check("remove and keep or wipe data", not any(p.exists() for p in (app, desk, menu, startup))
                  and (home / "prefs").exists() != wipe)
            rt.install()
            check("reinstall after removal leaves startup off", rt.read_version(main) == "3.0.0"
                  and desk.exists() and not startup.exists())
        home.mkdir(exist_ok=True)
        prefs = home / "prefs"
        prefs.touch()
        with prefs.open("rb"):
            check("locked settings reported", failed(lambda: rt.uninstall(True)) and prefs.exists())
        rt.install()
        startup.write_text("Lanes 3.0.0 --min --sign-in")
        prefs.write_text("keep preferences")
        originals = {p: p.read_bytes() for p in (main, menu, desk, startup, prefs)}
        for locked in (main, startup):
            with locked.open("rb"), patch.object(rt, "remove_helper") as helper:
                check(f"locked {locked.name} preserves app, shortcuts and settings",
                      failed(lambda: rt.uninstall(True)) and not helper.called
                      and all(p.is_file() and p.read_bytes() == value for p, value in originals.items())
                      and not list(app.glob(".lanes-remove-*")))

        # A concurrent writer must not be overwritten by shortcut failure rollback.
        unlink = Path.unlink
        def blocked(path, *args, **kwargs):
            if path == startup:
                assert not main.exists()
                main.write_text("replacement")
                raise PermissionError("shortcut is locked")
            return unlink(path, *args, **kwargs)
        with patch.object(Path, "unlink", blocked), patch.object(rt, "remove_helper") as helper:
            check("rollback leaves a replacement entry point intact",
                  failed(lambda: rt.uninstall(True)) and not helper.called
                  and main.read_text() == "replacement" and prefs.read_bytes() == originals[prefs]
                  and startup.read_bytes() == originals[startup]
                  and [p.read_bytes() for p in app.glob(".lanes-remove-*")] == [originals[main]])

trial()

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
    with patch.object(sw.look, "light", return_value=True):
        s = sw.Setup(root, only)
    seen = [b for b in s.buttons if b != "close"]
    for name in press:
        s.buttons[name].invoke()
    end = time.time() + 8
    while calls == [] and press and time.time() < end or s.busy and time.time() < end:
        root.update(); time.sleep(.02)
    for _ in range(20):
        root.update(); time.sleep(.02)
    out = seen, calls, s.title.cget("text"), asked, s.body.cget("text")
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

blocked = OSError("blocked")
blocked.winerror = 4551
check("Windows block explained", "Smart App Control" in drive(None, ["install"], fail=blocked)[4])
check("disk full suggests recovery", "Free" in drive(None, ["install"], fail=OSError(28, "full"))[4])
check("open app before uninstall", drive(have(new), ["uninstall", "uninstall"], busy=[[7]])[3] == [[7]])

need = set(mb.packages())
check("the bundle carries what the window needs", {"psutil", "pillow", "pystray", "pywebview", "pythonnet", "clr-loader", "bottle"} <= need, need)
check("build tools stay out of the bundle", "pyinstaller" not in need, need)
rt.copy_app(SRC, W / "copy")
got = {p.name for p in (W / "copy").iterdir()}
check("the copy has the app, page and vendor files", {"lanes_app.pyw", "lanes.ico", "web", "audio_vendor", "rawaccel"} <= got, got)
check("the copy has no databases, notes or tests", not any(n.endswith((".db", ".md", ".log")) or n == "tests" for n in got), got)

# Build both wrappers with a tiny local runtime and a compiler stand-in.
def bundle_trial():
    def runtime(folder):
        folder.mkdir(parents=True)
        for name in ("python.exe", "pythonw.exe", rt.RUNTIME_MARK):
            (folder / name).touch()
    def compiler(args, **kw):
        if "--verify-install" in args:
            return MagicMock(returncode=42)
        target = Path(next(v[5:] for v in args if v.startswith("/out:")))
        target.write_bytes(b"compiler stand-in")
        return MagicMock(returncode=0)
    with patch.object(mb, "copy_python", runtime), patch.object(mb, "torrent_engine", runtime), \
         patch.object(subprocess, "run", compiler):
        pack, wrapper = mb.build(W / "out")
    with zipfile.ZipFile(pack) as z:
        root = pack.stem + "/"
        check("bundle includes setup and its runtime", all(root + f in z.namelist() for f in
              ("app/setup_files.py", "app/build/setup_window.py", "py/pythonw.exe", "Lanes Setup.cmd")))
    for item in (pack, wrapper):
        check("bundle checksum " + item.suffix, Path(str(item)+".sha256").read_text().split()[0]
              == hashlib.sha256(item.read_bytes()).hexdigest())

bundle_trial()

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


@patch.object(updater, "_authenticate", lambda *args: None)  # signatures have a separate end-to-end suite
def update_trial():
    url = base + names[2]
    rel = dict(version="9.0.0", url=url, sha_url=url + ".sha256")
    def archive(version="9.0.0", setup=True):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            root = "Lanes-9.0.0-win64/"
            z.writestr(root + "py/pythonw.exe", b"fixture")
            z.writestr(root + "app/lanes_app.pyw", f'VERSION = "{version}"')
            if setup:
                z.writestr(root + "app/build/setup_window.py", b"fixture")
        return buf.getvalue()
    original = archive()
    def attempt(payload=original, digest=None, size=None, address=url, target=url, tamper=False):
        meta = dict(rel, url=address, sha_url=address+".sha256", size=size or len(payload))
        response = io.BytesIO(payload)
        response.geturl = lambda: target
        replace = os.replace
        def move(src, dst):
            replace(src, dst)
            if tamper:
                Path(dst).write_bytes(archive("9.0.0" if tamper == "same" else "1.0.0") + b"changed")
        with patch.object(updater, "_get", return_value=(digest or hashlib.sha256(payload).hexdigest()).encode()), \
             patch("urllib.request.urlopen", return_value=response), patch("os.replace", move), \
             patch("urllib.request.build_opener", return_value=MagicMock(open=lambda *a, **k: response)), \
             patch("subprocess.Popen") as start:
            try:
                updater.open_setup(meta, W / "update")
            except ValueError:
                return not start.called
            except zipfile.BadZipFile:
                return False  # the caller handles ValueError and OSError
            return not start.called
    check("valid zip starts", not attempt())
    check("wrong hash", attempt(digest="0"*64))
    check("cut short", attempt(size=len(original)+1))
    check("wrong release path", attempt(address=url.replace("v9.", "v1.")))
    check("redirect off GitHub", attempt(target="https://example.invalid/file"))
    if hasattr(updater, "_Redirect"):
        handler = updater._Redirect()
        for target in ("https://example.invalid/file", "http://github.com/example"):
            try:
                handler.redirect_request(updater.urllib.request.Request(url), None, 302, "", {}, target)
                refused = False
            except ValueError:
                refused = True
            check("stop unsafe redirect before following it", refused)
    check("wrong version inside zip", attempt(archive("1.0.0")))
    check("missing setup script", attempt(archive(setup=False)))
    check("changed zip after download", attempt(tamper=True))
    check("changed zip with same version", attempt(tamper="same"))
    check("unreadable archive explains failure", attempt(b"not a zip"))
    with patch.object(updater, "_get", side_effect=OSError):
        updater.CACHE.write_text('{"t":"bad"}')
        try:
            offline = updater.check("1.0.0") is None and updater.ERROR[0] == "offline"
        except ValueError:
            offline = False
        check("bad cache still checks offline", offline)
    with patch.object(updater, "_get", return_value=b'{"tag_name":"v9.0.0","assets":[null]}'):
        try:
            ignored = updater.check("1.0.0", True) is None and updater.ERROR[0] == "offline"
        except (KeyError, TypeError):
            ignored = False
        check("malformed release is not up to date", ignored)
    check("older release ignored", latest(names) and updater.check("10.0.0") is None)
    sys.frozen = True
    check("exe never reuses cached zip", (updater.check("1.0.0") or {}).get("url") == base + names[0])
    del sys.frozen
    check("Python selects zip after exe check", (updater.check("1.0.0") or {}).get("url") == url)
    exe = W / "Lanes.new.exe"
    data = b"release"
    meta = dict(rel, url=base+names[0], sha_url=base+names[1], size=len(data))
    response = io.BytesIO(data)
    response.geturl = lambda: meta["url"]
    with patch.object(updater, "_get", return_value=hashlib.sha256(data).hexdigest().encode()), \
         patch("urllib.request.urlopen", return_value=response), \
         patch("urllib.request.build_opener", return_value=MagicMock(open=lambda *a, **k: response)), \
         patch("psutil.Process"), patch("subprocess.Popen") as start:
        updater.download(meta, exe)
        exe.write_bytes(b"changed")
        try:
            updater.install(exe, W / "Lanes.exe")
        except ValueError:
            pass
        check("changed exe is not handed off", not start.called)

update_trial()

print(f"{sum(ok)} of {len(ok)}")
if failures:
    print(failures)
sys.exit(0 if all(ok) else 1)
