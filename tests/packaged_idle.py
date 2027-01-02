"""Isolated installed WebView smoke test for bundle_trial --idle-window.

Use the just-installed Python and application assets. Only the test harness
is supplied externally. No integration self-test, mode or hotkey changes.
"""
from pathlib import Path
import shutil
import subprocess


def installed_idle(app, base, env):
    probe = base / "idle-probe"
    probe.mkdir()
    for name in ("idle_laptop.py", "idle_layouts.py", "idle_metrics.py", "appearance_window.py", "tray_preference.py"):
        shutil.copyfile(Path(__file__).with_name(name), probe / name)
    # The embedded Python ._pth ignores the script directory. Explicitly
    # include only the new probe directory, never the developer checkout.
    bootstrap = ("import runpy,sys; path=sys.argv.pop(1); sys.path.insert(0,path); "
                 "from appearance_window import probe as appearance; from tray_preference import probe as release; "
                 "runpy.run_path(path+'/idle_laptop.py',run_name='__main__',"
                 "init_globals={'window_probe': lambda *args: (appearance(*args),release(*args))})")
    run = subprocess.run([app/"py"/"python.exe", "-B", "-s", "-X", "utf8", "-c", bootstrap,
                          probe, app, "--quick"], env=env, cwd=base,
                         capture_output=True, timeout=220)
    markers = (b"Home [False, 'overview', True", b"PASS Unicode draft survived tray deadline",
               b"PASS real tray preference persisted and restored", b"Tray asleep", b"Released {",
               b"Reopened ", b"Tools open animations", b"Tools closed animations []")
    found = -1
    for marker in markers:
        found = run.stdout.find(marker, found + 1)
        if found < 0 or run.returncode:
            print(ascii(run.stderr[-1600:]), ascii(run.stdout[-450:]))
            raise RuntimeError(f"Installed window exit {run.returncode}, checking {marker!r}")
    for layout in (b"sidebar", b"dock", b"compact"):
        if run.stdout.count(b"PASS header theme, accessibility and profile persistence " + layout) != 1:
            raise RuntimeError(f"Missing installed theme round trip in {layout!r}")
    print("PASS installed theme across three layouts, Unicode draft protection and 30-second preference")
    print("PASS installed WebView Home, sleep, release, reopen and tool animation checks")
