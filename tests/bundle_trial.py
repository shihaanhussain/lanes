"""Install, start and remove Lanes from the download that brings its own Python.

Run: python -B tests/bundle_trial.py Lanes-x.y.z-win64.zip (or Lanes-Setup-x.y.z.exe) [self-test report]
Everything goes to a temporary folder and a disposable registry key; the admin helper is never touched.
"""
import json, os, subprocess, sys, tempfile, time, uuid, winreg, zipfile
from pathlib import Path

INNER = r'''
import json, runpy, sys, winreg
from pathlib import Path
base, key, todo = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
here = Path(sys.argv[4]).parent
sys.path[:0] = [str(here), str(here.parent)]  # as setup_window.py does
import install_runtime as rt
# Never remove the real user's PATH entry or browser registration during a trial.
import cli, browserlink
cli._path = lambda add: None
browserlink.unhook = lambda: None
rt.UNINSTALL_KEY, rt.OLD_RUNTIME_KEY = key, key + "Old"
rt.desktop_dir = lambda: base / "Desktop"
rt.refresh_helper, rt.remove_helper = lambda py, repair=False: "current", lambda: True
assert all(p.is_relative_to(base) for p in (rt.APP_DIR, rt.START_MENU_LNK, rt.STARTUP_LNK)), "not isolated"
print(json.dumps(rt.install(todo)) if todo != "uninstall" else rt.uninstall())
'''


def main(zip_path, report=None):
    key = "Software\\LanesBundleTrial_" + uuid.uuid4().hex
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        base = Path(tmp).resolve() / "Zoë's PC"  # a name with a space, an accent and an apostrophe
        base.mkdir()
        if str(zip_path).lower().endswith(".exe"):
            subprocess.run([str(zip_path), "--unpack", str(base / "Lanes-setup")], check=True, timeout=120)
        else:
            with zipfile.ZipFile(zip_path) as z:
                z.extractall(base)
        root = next(base.glob("Lanes-*"))
        inner = base / "inner.py"
        inner.write_text(INNER, encoding="utf-8")
        windir = os.environ["SystemRoot"]
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PYTHON")}
        env.update(LOCALAPPDATA=str(base / "Local"), APPDATA=str(base / "Roaming"), LANES_HOME=str(base / "home"), LANES_DB=str(base / "home/lanes.db"),
                   PATH=f"{windir}\\System32;{windir};{windir}\\System32\\WindowsPowerShell\\v1.0")  # no Python here

        def run(py, todo, script):
            r = subprocess.run([str(py), "-B", "-s", str(inner), str(base), key, todo, str(script)], env=env, cwd=base,
                               capture_output=True, text=True, timeout=120)
            assert r.returncode == 0, r.stderr[-2000:]
            return r.stdout.strip().splitlines()[-1]

        try:
            for turn in ("install", "update", "repair"):
                if turn != "install":
                    Path(done["desktop_shortcut"]).unlink(missing_ok=True)
                    (app / "lanes.py").write_text("broken", encoding="utf-8")
                done = json.loads(run(root / "py" / "python.exe", turn, root / "app" / "build" / "install_runtime.py"))
                app = Path(done["app_dir"])
                assert Path(done["pythonw"]) == app / "py" / "pythonw.exe" and Path(done["pythonw"]).is_file()
                assert (app / "lanes.py").read_bytes() == (root / "app" / "lanes.py").read_bytes()
                assert Path(done["desktop_shortcut"]).is_file() == (turn != "update")  # a removed one stays removed
                assert Path(done["start_menu_shortcut"]).is_file() and (app / "setup_window.py").is_file()
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
                    assert str(app) in winreg.QueryValueEx(k, "UninstallString")[0]
                print(f"PASS {turn}: Lanes {done['version']} with its own Python")
            hook = ("import sys; sys.path.insert(0, sys.argv[1]); import cli, subprocess; cli._path = lambda add: None; "
                    "print(cli.hook()); r = subprocess.run([str(cli.BIN / ('lanes.exe' if (cli.BIN / 'lanes.exe').exists() else 'lanes.cmd')), 'status'], capture_output=True); "
                    "sys.exit(0 if r.returncode == 3 and b\"isn't open\" in r.stderr else 1)")
            r = subprocess.run([str(app / "py" / "pythonw.exe").replace("pythonw", "python"), "-B", "-s", "-c", hook, str(app)], env=env, cwd=base, capture_output=True, text=True, timeout=60)
            assert r.returncode == 0, r.stdout + r.stderr[-1500:]
            print(f"PASS the lanes command starts from the installed copy ({r.stdout.strip()})")
            r = subprocess.run([done["pythonw"], "-B", str(app / "lanes_app.pyw"), "--verify-install"], env=env, cwd=base,
                               timeout=60)
            assert r.returncode == 42, r.returncode
            print("PASS the installed copy starts with no other Python on PATH")
            if report:
                subprocess.run([done["pythonw"], "-B", str(app / "lanes_app.pyw"), "--selftest", report], env=env,
                               cwd=base, timeout=240)
                got = json.loads(Path(report).read_text(encoding="utf-8"))
                assert got["passed"] == got["total"], [c for c in got["checks"] if not c.get("ok")]
                print(f"PASS window self-test {got['passed']} of {got['total']} from the installed copy")
            run(app / "py" / "python.exe", "uninstall", app / "install_runtime.py")
            end = time.time() + 30
            while app.exists() and time.time() < end:
                time.sleep(1)
            assert not app.exists(), "the program folder is still there"
            assert not Path(done["desktop_shortcut"]).exists() and not Path(done["start_menu_shortcut"]).exists()
            try:
                winreg.OpenKey(winreg.HKEY_CURRENT_USER, key).Close()
                raise AssertionError("the Settings > Apps entry is still there")
            except FileNotFoundError:
                pass
            print("PASS uninstall removed the program, its Python, the shortcuts and the Settings entry")
        finally:
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
            except OSError:
                pass


if __name__ == "__main__":
    main(*(str(Path(a).resolve()) for a in sys.argv[1:3]))
