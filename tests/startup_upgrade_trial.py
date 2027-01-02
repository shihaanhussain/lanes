"""Installed delayed startup acceptance. Pass the signed Lanes-2.2.0-win64.zip
and a trusted local Lanes-2.3.0-win64.zip, with .sig and .sha256 respectively.
A single ZIP retains the synthetic 2.2.0 development bundle trial.

Keep Windows Startup, registry, integrations and user apps out of this trial.
Use the bundle's own installer and interpreter, scratch links and one marker.
"""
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
import zipfile


BASE = "2.2.0"
TARGET = "2.3.0"
BASE_DIGEST = "745c441357bfd9d7eab8f161f3f226f295a1512ccb0d2a182e778b90c78de0c7"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def installed_worker(root, link, phase, fingerprint):
    """Each call runs in a fresh process using the actual installed runtime."""
    sys.path.insert(0, str(Path(sys.executable).resolve().parents[1]))
    import startup_launch as sl
    assert Path(sl.__file__).resolve().parent == Path(sys.executable).parents[1]
    assert sl.store.DB == root/"home/test.db" and sl._allowed()
    marker = root/"StartupTrialMarker.exe"
    record = marker.with_suffix(".exe.ran")
    key = "HKCU|Run|" + marker.stem
    row = dict(id=key, name=marker.stem, command=f'"{marker}"', where="You",
               locked=False, admin=False, on=False)
    sl.startup.apps = lambda: [row]
    sl._state = lambda group, name: "Enabled" if group == "StartupFolder" and phase != "disabled" else "Disabled"
    sl._sign_in = lambda: (10, 1 if phase in ("initial", "repeat") else 2)
    start = sl.workspace210._start
    attempts = []

    def launch(exe):
        attempts.append(exe)
        assert phase == "next" and exe == marker and exe.resolve() == marker
        assert digest(exe) == fingerprint and time.monotonic() - began >= 30
        proc = start(exe)
        assert proc.wait(timeout=8) == 0
        return proc

    sl.workspace210._start = launch
    assert sl.shortcut_ready(link) == (phase != "disabled")
    if phase == "initial":
        token = sl.listing()[0]["delay_token"]
        assert sl.configure(key, 30, sl.prepare(key, 30, token))
    assert sl._saved()[key]["delay"] == 30 and sl._saved()[key]["stamp"][-1] == fingerprint
    began = time.monotonic()
    sl.boot(link)
    workers = [t for t in threading.enumerate() if t.name == "LanesStartupDelay"]
    try:
        if phase in ("initial", "next"):
            assert len(workers) == 1
            if phase == "next":
                workers[0].join(55)
                assert not workers[0].is_alive() and sl._outcome == {key: "Started"}, sl._outcome
                assert attempts == [marker] and record.read_text() == "1"
                print(f"PASS installed timer launched marker once after {time.monotonic()-began:.2f}s", flush=True)
        elif phase == "disabled":
            assert not workers and not sl._outcome
        else:
            assert not workers and sl._outcome == {key: "Skipped. Sign-in unavailable or already handled."}
    finally:
        sl.stop()
        for thread in workers:
            thread.join(5)
            assert not thread.is_alive()
    if phase != "next":
        assert not attempts


def trial(root, upgrade=False):
    source = Path(sys.executable).resolve().parents[1]/"app"
    assert source.parent.parent == root
    sys.path[:0] = [str(source/"build"), str(source)]
    import install_runtime as rt
    import setup_files
    import cli
    import browserlink
    app, link = rt.APP_DIR, rt.STARTUP_LNK
    rt.desktop_dir = lambda: root/"desktop"
    for path in [rt.INSTALL_ROOT, app, rt.START_MENU_LNK, link, rt.desktop_dir()]:
        assert path.resolve().is_relative_to(root) and path.resolve() != root
    marker = root/"StartupTrialMarker.exe"
    fingerprint = digest(marker)
    record = marker.with_suffix(".exe.ran")
    py = app/"py/python.exe"

    def worker(phase):
        subprocess.run([str(py), "-B", "-s", str(Path(__file__).resolve()), "--worker",
                        str(root), str(link), phase, fingerprint], cwd=app, check=True, timeout=75)

    with (patch.object(rt, "running", return_value=[]),
          patch.object(rt, "refresh_helper", return_value="skipped"),
          patch.object(rt, "remove_helper", return_value=True),
          patch.object(rt.winreg, "DeleteKey"), patch.object(cli, "unhook"),
          patch.object(browserlink, "unhook"), patch.object(setup_files, "register") as register):
        assert rt.SRC == source
        if upgrade:
            previous = root/f"Lanes-{BASE}-win64"
            assert rt.read_version(previous/"app/lanes_app.pyw") == BASE
            assert rt.read_version(source/"lanes_app.pyw") == TARGET
            shutil.copytree(previous/"app", app)
            shutil.copytree(previous/"py", app/"py")
            assert py.is_file() and rt.installed()["version"] == BASE
            target = TARGET
        else:
            assert rt.install()["version"] == BASE
            target = "2.2.1"
        assert not link.exists()
        args = f'-B "{app/"lanes_app.pyw"}" --min'
        rt.make_shortcut(link, py.with_name("pythonw.exe"), args if upgrade else args + " --sign-in",
                         app, app/"lanes.ico", "Temporary sign-in")
        original = link.read_bytes()
        if not upgrade:
            worker("initial")
            entry = source/"lanes_app.pyw"
            tag = f'VERSION = "{BASE}"'.encode()
            data = entry.read_bytes()
            assert data.count(tag) == 1
            entry.write_bytes(data.replace(tag, f'VERSION = "{target}"'.encode()))
        register.side_effect = OSError("synthetic registration failure")
        try:
            rt.install("update")
        except OSError as exc:
            assert "synthetic registration failure" in str(exc)
        else:
            raise AssertionError("update did not roll back")
        assert rt.installed()["version"] == BASE and link.read_bytes() == original
        if not upgrade:
            worker("repeat")
        print("PASS rollback preserved previous version and exact shortcut", flush=True)
        register.side_effect = None
        assert rt.install("update")["version"] == rt.installed()["version"] == target
        assert link.read_bytes() != original
        if upgrade:
            # Released 2.2.0 has no delayed startup scheduler or claim to migrate.
            worker("initial")
        worker("repeat")
        worker("disabled")
        assert not record.exists()
        approval = "created delay approval after upgrade" if upgrade else "preserved existing delay approval"
        print(f"PASS upgraded shortcut, {approval}, duplicate suppression and disabled link", flush=True)
        worker("next")
        assert rt.install("repair")["version"] == target
        worker("after-repair")
        assert rt.uninstall() == "removed"
        assert not app.exists() and not link.exists() and not rt.START_MENU_LNK.exists()
        assert record.read_text() == "1" and (root/"home/test.db").is_file()
        print("PASS repair suppressed duplicate and uninstall removed scheduler and shortcut", flush=True)


def extract(archive, root, expected):
    with archive.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError("ZIP digest mismatch")
        stream.seek(0)
        with zipfile.ZipFile(stream) as z:
            for item in z.namelist():
                member = Path(item)
                if (member.anchor or ".." in member.parts or not member.parts
                        or member.parts[0] != archive.stem
                        or not (root/member).resolve().is_relative_to(root/archive.stem)):
                    raise ValueError("Unsafe ZIP member")
            z.extractall(root)


def main(archive, previous=None):
    if previous is not None:
        if previous.name != f"Lanes-{BASE}-win64.zip" or archive.name != f"Lanes-{TARGET}-win64.zip":
            raise ValueError("Expected the signed 2.2.0 ZIP followed by the trusted 2.3.0 ZIP")
        with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]), *sys.path]):
            import update_signature
        if update_signature.verify_artifact(BASE, previous) != BASE_DIGEST:
            raise ValueError("Unexpected signed baseline digest")
    expected = Path(str(archive)+".sha256").read_text().split()[0]
    with tempfile.TemporaryDirectory(prefix="delay-install-qa-") as tmp:
        root = Path(tmp).resolve()
        env = {k:v for k,v in os.environ.items() if not k.upper().startswith("PYTHON")}
        env.update(LOCALAPPDATA=str(root/"local"), APPDATA=str(root/"roaming"),
                   LANES_HOME=str(root/"home"), LANES_DB=str(root/"home/test.db"))
        if previous is not None:
            extract(previous, root, BASE_DIGEST)
        extract(archive, root, expected)
        compiler = Path(os.environ["SystemRoot"])/"Microsoft.NET/Framework64/v4.0.30319/csc.exe"
        code = root/"marker.cs"
        code.write_text('class Marker { static void Main() { System.IO.File.AppendAllText('
                        'System.Reflection.Assembly.GetExecutingAssembly().Location + ".ran", "1"); } }')
        subprocess.run([str(compiler), "/nologo", "/target:winexe", "/out:StartupTrialMarker.exe", str(code)],
                       cwd=root, env=env, timeout=30, check=True)
        subprocess.run([str(root/archive.stem/"py/python.exe"), "-B", "-s", str(Path(__file__).resolve()),
                        "--upgrade" if previous is not None else "--trial", str(root)], cwd=root, env=env, timeout=420, check=True)
    assert not root.exists()
    print("PASS temporary runtime, links, data and marker removed")


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Run with assertions enabled")
    if len(sys.argv) == 2 and sys.argv[1].endswith(".zip"):
        main(Path(sys.argv[1]).resolve(strict=True))
    elif len(sys.argv) == 3 and all(arg.endswith(".zip") for arg in sys.argv[1:]):
        main(Path(sys.argv[2]).resolve(strict=True), Path(sys.argv[1]).resolve(strict=True))
    elif sys.argv[1:2] in (["--worker"], ["--trial"], ["--upgrade"]):
        base = Path(sys.argv[2]).resolve(strict=True)
        assert base.parent == Path(tempfile.gettempdir()).resolve() and base.name.startswith("delay-install-qa-")
        assert Path(sys.executable).resolve().is_relative_to(base)
        assert Path(os.environ["LANES_DB"]).resolve() == base/"home/test.db"
        if sys.argv[1] in ("--trial", "--upgrade"):
            trial(base, sys.argv[1] == "--upgrade")
        else:
            installed_worker(base, Path(sys.argv[3]), *sys.argv[4:])
    else:
        sys.exit("Pass the signed 2.2.0 ZIP and trusted 2.3.0 ZIP, or one legacy QA ZIP")
