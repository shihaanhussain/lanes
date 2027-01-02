"""Install, start and remove Lanes from the download that brings its own Python.

Run: python -B tests/bundle_trial.py Lanes-x.y.z-win64.zip (or Lanes-Setup-x.y.z.exe) [self-test report | --idle-window]
Release: python -B tests/bundle_trial.py --release-evidence <Setup.exe> <update.zip> <new-private-report.json>
Use a disposable interactive Windows environment for native reports. The test registers real shortcuts.
Install paths and registry entries are temporary and the admin helper is stubbed.
"""
import json, os, subprocess, sys, tempfile, time, uuid, winreg, zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build.window_evidence import bundle_identity, mandatory_checks, validate_window_report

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


def window_report(pythonw, app, base, env, version, destination):
    """Validate the final installed-window report before exporting any evidence."""
    # The window writes once before quitting and again after shutdown. A crash
    # can leave an otherwise passing interim report. The caller's output might
    # also contain a report from a previous build, so never use it as input.
    with tempfile.TemporaryDirectory(dir=base, prefix="window-check-") as folder:
        fresh = Path(folder) / "report.json"
        # The native child exits via os._exit, bypassing its own tempfile finalizers.
        scratch = fresh.parent / "scratch"
        scratch.mkdir()
        child_env = dict(env, TEMP=str(scratch), TMP=str(scratch), TMPDIR=str(scratch))
        run = subprocess.run([pythonw, "-B", str(app / "lanes_app.pyw"), "--selftest", str(fresh)],
                             cwd=base, env=child_env, timeout=240)
        run.check_returncode()
        raw = fresh.read_bytes()
        count = validate_window_report(raw, version)
        output = Path(destination)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(raw)
        print(f"PASS window self-test {count} of {count} from the installed copy")


def main(zip_path, report=None):
    if not __debug__:
        raise SystemExit("The installer trial requires Python assertions")
    key = "Software\\LanesBundleTrial_" + uuid.uuid4().hex
    with tempfile.TemporaryDirectory() as tmp:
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

        source_py = root / "py" / "python.exe"
        source_installer = root / "app" / "build" / "install_runtime.py"
        app = base / "Local" / "Programs" / "Lanes" / "app"
        desktop = base / "Desktop" / "Lanes.lnk"
        menu = base / "Roaming" / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Lanes.lnk"

        def uninstall(py, installer):
            run(py, "uninstall", installer)
            deadline = time.monotonic() + 30
            while app.exists() and time.monotonic() < deadline:
                time.sleep(1)
            assert not app.exists(), "the program folder is still there"
            assert not desktop.exists() and not menu.exists(), "an installed shortcut remains"
            for name in (key, key + "Old"):
                try:
                    winreg.OpenKey(winreg.HKEY_CURRENT_USER, name).Close()
                except FileNotFoundError:
                    continue
                raise AssertionError("the Settings > Apps entry is still there")

        installed = False
        failure = None
        try:
            for turn in ("install", "update", "repair"):
                if turn != "install":
                    desktop.unlink(missing_ok=True)
                    (app / "lanes.py").write_text("broken", encoding="utf-8")
                done = json.loads(run(source_py, turn, source_installer))
                for field, target in (("app_dir", app), ("desktop_shortcut", desktop),
                                      ("start_menu_shortcut", menu), ("pythonw", app / "py" / "pythonw.exe")):
                    if Path(done[field]) != target or target.resolve() != target:
                        raise RuntimeError("Installer returned an unexpected or redirected trial path")
                assert Path(done["pythonw"]).is_file()
                assert (app / "lanes.py").read_bytes() == (root / "app" / "lanes.py").read_bytes()
                assert Path(done["desktop_shortcut"]).is_file() == (turn != "update")  # a removed one stays removed
                assert Path(done["start_menu_shortcut"]).is_file() and (app / "setup_window.py").is_file()
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
                    assert str(app) in winreg.QueryValueEx(k, "UninstallString")[0]
                print(f"PASS {turn}: Lanes {done['version']} with its own Python")
            installed = True
            hook = ("import sys; sys.path.insert(0, sys.argv[1]); import cli, subprocess; cli._path = lambda add: None; "
                    "print(cli.hook()); r = subprocess.run([str(cli.BIN / ('lanes.exe' if (cli.BIN / 'lanes.exe').exists() else 'lanes.cmd')), 'status'], capture_output=True); "
                    "sys.exit(0 if r.returncode == 3 and b\"isn't open\" in r.stderr else 1)")
            r = subprocess.run([str(app / "py" / "python.exe"), "-B", "-s", "-c", hook, str(app)], env=env, cwd=base, capture_output=True, text=True, timeout=60)
            assert r.returncode == 0, r.stdout + r.stderr[-1500:]
            print(f"PASS the lanes command starts from the installed copy ({r.stdout.strip()})")
            r = subprocess.run([done["pythonw"], "-B", str(app / "lanes_app.pyw"), "--verify-install"], env=env, cwd=base,
                               timeout=60)
            assert r.returncode == 42, r.returncode
            print("PASS installed startup imports with no other Python on PATH")
            if report == "--idle-window":
                from packaged_idle import installed_idle
                installed_idle(app, base, env)
            elif report:
                window_report(done["pythonw"], app, base, env, done["version"], report)
            else:
                print("SKIP installed window self-test. Supply a report path to run it.")
        except BaseException as exc:
            failure = exc
            raise
        finally:
            errors = []
            try:
                if installed:
                    uninstall(app / "py" / "python.exe", app / "install_runtime.py")
                    print("PASS uninstall removed the program, its Python, the shortcuts and the Settings entry")
                else:
                    # Setup can fail after registration or leave a damaged app.
                    # Use the extracted installer, never a partially reported path.
                    uninstall(source_py, source_installer)
            except Exception as exc:
                errors.append(exc)
            # Registry entries survive deletion of the temporary directory.
            for name in (key, key + "Old"):
                try:
                    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, name)
                except FileNotFoundError:
                    pass
                except OSError as exc:
                    errors.append(exc)
            if errors:
                if failure is None:
                    raise ExceptionGroup("Trial cleanup failed", errors)
                failure.add_note(f"Trial cleanup also failed: {errors!r}")


def release_evidence(setup, archive, version, raw, identity):
    """Export check labels and verdicts only after the trial and uninstall passed."""
    validate_window_report(raw, version)
    if identity != bundle_identity(setup, archive):
        raise ValueError("The installer or ZIP changed during the trial")
    report = json.loads(raw)
    return dict(version=version, passed=report["passed"], total=report["total"],
                checks=[dict(check=row["check"], ok=row["ok"]) for row in report["checks"]],
                trial="setup-repair-window-uninstall-v1", **identity)


def release_trial(setup, archive, destination):
    import re
    match = re.fullmatch(r"Lanes-Setup-(\d+\.\d+\.\d+)\.exe", setup.name)
    if not match or archive.name != f"Lanes-{match[1]}-win64.zip":
        raise ValueError("Choose the matching versioned Setup and ZIP")
    if destination.exists():
        raise FileExistsError("Choose a new private evidence path")
    before = bundle_identity(setup, archive)
    with tempfile.TemporaryDirectory() as folder:
        fresh = Path(folder)/"checks.json"
        main(setup, fresh)
        evidence = release_evidence(setup, archive, match[1], fresh.read_bytes(), before)
    with destination.open("x", encoding="utf8") as output:
        json.dump(evidence, output, indent=2)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--release-evidence"]:
        if len(sys.argv) != 5:
            sys.exit("Use --release-evidence <Setup.exe> <update.zip> <new-private-report.json> in a disposable Windows environment")
        release_trial(*(Path(a).resolve() for a in sys.argv[2:]))
    else:
        if len(sys.argv) not in (2,3) or (len(sys.argv) == 3 and sys.argv[2].startswith("-") and sys.argv[2] != "--idle-window"):
            sys.exit("Choose a bundle and optional report path or --idle-window")
        report = sys.argv[2] if len(sys.argv) > 2 else None
        if report and report != "--idle-window":
            report = str(Path(report).resolve())
        main(str(Path(sys.argv[1]).resolve()), report)
