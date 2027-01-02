"""Windows. Exercise an already extracted bundle on a disposable copy of an older app.
Run with the bundle's python.exe -B -s and a previous app directory as argument.
"""
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from unittest.mock import patch

bundle = Path(sys.executable).resolve().parents[1]
src = bundle / "app"
assert (bundle / "py/lanes-runtime.txt").is_file()
previous = Path(sys.argv[1]).resolve(strict=True)
sys.path[:0] = [str(src / "build"), str(src)]
with tempfile.TemporaryDirectory(prefix="lanes-upgrade-", ignore_cleanup_errors=True) as folder:
    root = Path(folder).resolve()
    profile = root / "profile"
    db = profile / "lanes.db"
    os.environ.update(LOCALAPPDATA=str(root/"local"), APPDATA=str(root/"roaming"),
                      LANES_HOME=str(profile), LANES_DB=str(db))
    import install_runtime as rt
    import setup_files
    assert rt.SRC == src
    assert all(p.resolve().is_relative_to(root) for p in
               (rt.INSTALL_ROOT, rt.APP_DIR, rt.START_MENU_LNK, rt.STARTUP_LNK))
    rt.desktop_dir = lambda: root / "desktop"
    assert (previous / "lanes_app.pyw").is_file()
    shutil.copytree(previous, rt.APP_DIR, ignore=shutil.ignore_patterns("__pycache__"))
    before = rt.installed()["version"]
    version = rt.read_version(src / "lanes_app.pyw")
    assert rt.choices(rt.installed(), version)[0] == "update"
    desk = rt.desktop_dir() / "Lanes.lnk"
    desk.parent.mkdir()
    desk.write_bytes(b"old shortcut")
    if (src / "startup_launch.py").is_file():
        rt.STARTUP_LNK.parent.mkdir(parents=True, exist_ok=True)
        rt.STARTUP_LNK.write_bytes(b"old sign-in link")
    old = rt.APP_DIR / "py/python.exe"
    subprocess.run([str(old) if old.exists() else sys.executable, "-B", "-s", "-c",
                    "import store; store.put('upgrade_test', 73)"], cwd=rt.APP_DIR, check=True)
    with closing(sqlite3.connect(db)) as con:
        con.execute("INSERT INTO sessions (profile,data) VALUES ('Focus','{}')")
        con.commit()
    with patch.object(rt.winreg, "DeleteKey"), patch.object(rt, "refresh_helper", return_value="skipped"), \
            patch.object(setup_files, "register") as register:
        real_run = subprocess.run
        def fail_final_probe(args, *a, **kw):
            if "--verify-install" in args and Path(args[0]) == old:
                return subprocess.CompletedProcess(args, 1)
            return real_run(args, *a, **kw)
        with patch.object(rt.subprocess, "run", fail_final_probe):
            try:
                rt.install("update")
            except RuntimeError as exc:
                assert "installed location" in str(exc)
            else:
                raise AssertionError("final probe rollback skipped")
        assert rt.installed()["version"] == before and desk.read_bytes() == b"old shortcut"
        if (src / "startup_launch.py").is_file():
            assert rt.STARTUP_LNK.read_bytes() == b"old sign-in link"
        register.assert_not_called()
        print("Failed installed-location probe restored previous version.", flush=True)
        register.side_effect = OSError("simulated registration error")
        try:
            rt.install("update")
        except OSError as exc:
            assert "simulated registration error" in str(exc)
        else:
            raise AssertionError("rollback skipped")
        assert rt.installed()["version"] == before and desk.read_bytes() == b"old shortcut"
        if (src / "startup_launch.py").is_file():
            assert rt.STARTUP_LNK.read_bytes() == b"old sign-in link"
        print("Rollback restored previous installation and shortcut.", flush=True)
        register.side_effect = None
        result = rt.install("update")
        assert register.call_args.args[1]["DisplayVersion"] == version
    assert rt.installed()["version"] == result["version"] == version
    assert rt.START_MENU_LNK.stat().st_size and desk.stat().st_size > 12
    assert not list(rt.INSTALL_ROOT.glob(".app-*-????????"))
    subprocess.run([str(old), "-B", "-s", "-c",
                    "import store; assert store.get('upgrade_test') == 73"], cwd=rt.APP_DIR, check=True)
    if (src / "startup_launch.py").is_file():
        check = ("import startup_launch as sl, sys; from pathlib import Path; "
                 "sl._state=lambda *_: 'Enabled'; assert sl.shortcut_ready(Path(sys.argv[1]))")
        subprocess.run([str(old), "-B", "-s", "-c", check, str(rt.STARTUP_LNK)],
                       cwd=rt.APP_DIR, check=True)
        print("PASS installed startup link accepted after rollback and update", flush=True)
    backups = list((profile/"backups").glob("*.db"))
    assert len(backups) == 3
    for path in [db, *backups]:
        with closing(sqlite3.connect(path)) as con:
            assert con.execute("PRAGMA integrity_check").fetchone() == ("ok",)
            assert con.execute("SELECT profile FROM sessions").fetchall() == [("Focus",)]
    print(before, "to", version, "passed. Shortcuts, startup probe, settings, history and three backups verified.")
