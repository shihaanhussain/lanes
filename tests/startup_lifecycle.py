"""Windows acceptance for delayed startup across restarts. No live Startup changes.

Run python -B tests/startup_lifecycle.py. Allow about three minutes.
Real timers, SQLite, scratch .lnk files and disposable C# marker executables.
Startup inventory and approval state are synthetic. Later logons are simulated.
"""
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def profile(base):
    home = base / "home"
    os.environ.update(LANES_HOME=str(home), LANES_DB=str(home / "test.db"),
                      LOCALAPPDATA=str(base / "local"), APPDATA=str(base / "roaming"))


@contextmanager
def scratch(sl, base, rows, state):
    # Validate only the scratch shortcut, never the user's real Startup item.
    with (patch.object(sl, "__file__", str(base / "startup_launch.py")),
          patch.object(sl, "_state", state),
          patch.object(sl.startup, "apps", return_value=rows)):
        yield


def worker():
    return [t for t in threading.enumerate() if t.name == "LanesStartupDelay"]


def restart(base, phase):
    """A fresh Python interpreter must honor the previous process's DB claim."""
    profile(base)
    import startup_launch as sl
    link = base / "Startup" / "Test.lnk"
    fallback = lambda group, name: "Enabled" if group == "StartupFolder" else "Disabled"
    with (scratch(sl, base, [], fallback),
          patch.object(sl.workspace210, "_start", side_effect=AssertionError("unexpected launch")) as start):
        assert sl._allowed()
        if phase == "removed":
            assert not sl.shortcut_ready(link)
            with patch.object(sl, "_claim_sign_in", side_effect=AssertionError("invalid shortcut took a claim")):
                sl.boot(link)
            assert not worker() and not sl._outcome
            start.assert_not_called()
            print("PASS removed scratch shortcut prevented scheduling in a fresh process", flush=True)
            return
        assert sl.shortcut_ready(link)
        assert sl._saved() and sl._sign_in()
        if phase != "same":
            with patch.object(sl, "_sign_in", return_value=(7, 1)):
                sl.boot(link)
        else:
            sl.boot(link)
        if phase == "quit":
            threads = worker()
            assert len(threads) == 1
            sl.stop()
            threads[0].join(3)
            assert not threads[0].is_alive()
        else:
            assert not worker()
            assert set(sl._outcome) == set(sl._saved())
            assert set(sl._outcome.values()) == {"Skipped. Sign-in unavailable or already handled."}
        start.assert_not_called()
        print("PASS separate process", phase, flush=True)


def main(base):
    profile(base)
    import startup_launch as sl
    from build.make_bundle import CSC
    from build.install_runtime import make_shortcut

    assert sl._allowed() and sl._sign_in(), "Needs a standard active Windows session"
    assert sl.store.DB == base / "home" / "test.db"
    # The .lnk itself is never executed. Its target arguments reference only a dummy script.
    script = base / "lanes_app.pyw"
    script.write_text("raise SystemExit(1)\n")
    link = base / "Startup" / "Test.lnk"
    pythonw = Path(sys.executable).with_name("pythonw.exe")

    def shortcut(args):
        make_shortcut(link, pythonw, f'-B "{script}" {args}', base, pythonw, "Test")

    code = base / "Marker.cs"
    code.write_text('class Marker { static void Main() { System.IO.File.AppendAllText('
                    'System.Reflection.Assembly.GetExecutingAssembly().Location + ".ran", "1"); } }')
    paths = [base / f"Marker{i}{os.getpid()}.exe" for i in range(6)]
    subprocess.run([str(CSC), "/nologo", "/target:winexe", f"/out:{paths[0]}", str(code)],
                   cwd=base, timeout=30, check=True)
    for path in paths[1:]:
        shutil.copyfile(paths[0], path)
    original = hashlib.sha256(paths[0].read_bytes()).digest()
    rows = [dict(id="HKCU|Run|" + path.stem, name=path.stem, command=f'"{path}"',
                 where="You", admin=False, locked=False, on=False) for path in paths]
    enabled = set()
    launches = {}
    attempts = []
    real_start = sl.workspace210._start

    def state(group, name):
        return "Enabled" if group == "StartupFolder" or name in enabled else "Disabled"

    def guarded_start(path):
        attempts.append(path)
        assert path in paths[:3] and path not in launches
        assert path.resolve() == path and hashlib.sha256(path.read_bytes()).digest() == original
        elapsed = time.monotonic() - started
        child = real_start(path)
        launches[path] = elapsed
        assert child.wait(timeout=8) == 0
        print(f"PASS generated marker {paths.index(path)} at {elapsed:.2f}s", flush=True)
        return child

    def configure(index, delay):
        key = rows[index]["id"]
        item = next(r for r in sl.listing() if r["id"] == key)
        token = item["delay_token"]
        if delay:
            token = sl.prepare(key, delay, token)
        assert sl.configure(key, delay, token)

    def child(phase):
        subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()), phase],
                       cwd=base, check=True, timeout=30)

    with scratch(sl, base, rows, state), patch.object(sl.workspace210, "_start", guarded_start):
        shortcut("--min")
        assert not sl.shortcut_ready(link)
        shortcut("--min --sign-in")
        assert sl.shortcut_ready(link)
        for i, delay in enumerate((30, 60, 120, 30, 30, 60)):
            configure(i, delay)
        started = time.monotonic()
        sl.boot(link)
        threads = worker()
        assert len(threads) == 1
        try:
            configure(3, 0)
            paths[4].write_bytes(paths[4].read_bytes() + b"updated")
            enabled.add(paths[5].stem)
            rows[5]["on"] = True
            child("same")
            threads[0].join(145)
            assert not threads[0].is_alive()
            assert attempts == paths[:3] and set(launches) == set(paths[:3]), sl._outcome
            for path, delay in zip(paths[:3], (30, 60, 120)):
                assert delay <= launches[path] < delay + 21
                assert Path(str(path) + ".ran").read_text() == "1"
            assert rows[3]["id"] not in sl._saved()
            assert rows[3]["id"] not in sl._outcome
            assert sl._outcome[rows[4]["id"]].startswith("Skipped")
            assert sl._outcome[rows[5]["id"]].startswith("Skipped")
            assert len(list(base.glob("*.ran"))) == 3
            child("same")
            stale = sl._saved()[rows[4]["id"]]["stamp"]
            configure(4, 30)
            assert sl._saved()[rows[4]["id"]]["stamp"] != stale
            child("quit")
            child("after-quit")
            link.unlink()
            child("removed")
            assert not sl.shortcut_ready(link)
            assert len(launches) == 3
            print("PASS delayed removal, re-enabled entry, changed identity, new review and missing shortcut")
        finally:
            sl.stop()
            threads[0].join(3)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run with assertions enabled")
    if len(sys.argv) == 2 and sys.argv[1] in ("same", "quit", "after-quit", "removed"):
        folder = Path.cwd()
        assert folder.name.startswith("delay-trial-") and (folder/"home/test.db").is_file()
        restart(folder, sys.argv[1])
    elif len(sys.argv) == 1:
        with tempfile.TemporaryDirectory(prefix="delay-trial-") as tmp:
            main(Path(tmp).resolve())
        assert not Path(tmp).exists()
        print("PASS disposable shortcuts, profile and executables removed")
    else:
        raise SystemExit("Unexpected arguments")
