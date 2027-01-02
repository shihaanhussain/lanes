"""Windows acceptance test. Real timer and local marker programs, no real startup registrations."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main(base):
    if not __debug__:
        raise RuntimeError("Enable assertions")
    os.environ.update(LANES_HOME=str(base/"home"), LANES_DB=str(base/"home/lanes.db"),
                      LOCALAPPDATA=str(base/"local"), APPDATA=str(base/"roaming"))
    import startup_launch as sl
    from build.make_bundle import CSC
    from build.install_runtime import make_shortcut

    if not sl._allowed():
        raise RuntimeError("Needs a standard Windows desktop session")
    source = base / "Marker.cs"
    source.write_text('class Marker { static void Main() { System.IO.File.AppendAllText('
                      'System.Reflection.Assembly.GetExecutingAssembly().Location + ".ran", "1"); } }')
    first, second, third, fourth = [base / f"TestMarker{n}{base.name[-5:]}.exe" for n in range(4)]
    subprocess.run([str(CSC), "/nologo", "/target:winexe", f"/out:{first}", str(source)], check=True)
    for exe in (second, third, fourth):
        shutil.copyfile(first, exe)
    rows = [dict(id="HKCU|Run|" + exe.stem, name=exe.stem, command=f'"{exe}"',
                 where="You", admin=False, locked=False, on=False) for exe in (first, second, third, fourth)]
    shortcut = base / "Test.lnk"
    entry = Path(sl.__file__).resolve().with_name("lanes_app.pyw")
    make_shortcut(shortcut, Path(sys.executable).with_name("pythonw.exe"),
                  f'-B "{entry}" --min --sign-in', entry.parent, entry.with_name("lanes.ico"), "Test")
    def state(group, name):
        return "Enabled" if group == "StartupFolder" else "Disabled"

    with (patch.object(sl, "_sign_in", return_value=(1, 1000)),
          patch.object(sl, "_state", state), patch.object(sl.startup, "apps", return_value=rows),
          patch.object(sl.workspace210, "_start", wraps=sl.workspace210._start) as launched):
        assert sl.shortcut_ready(shortcut)
        for row in sl.listing():
            delay = 60 if row["name"] == fourth.stem else 30
            approval = sl.prepare(row["id"], delay, row["delay_token"])
            assert sl.configure(row["id"], delay, approval)
        start = time.monotonic()
        sl.boot(shortcut)
        sl.boot(shortcut)
        workers = [t for t in threading.enumerate() if t.name == "LanesStartupDelay"]
        assert len(workers) == 1
        removed = sl.listing()[1]
        assert sl.configure(removed["id"], 0, removed["delay_token"])
        third.write_bytes(third.read_bytes() + b"changed after review")
        marker = Path(str(first) + ".ran")
        try:
            while not marker.exists() and time.monotonic() - start < 55:
                time.sleep(0.05)
            elapsed = time.monotonic() - start
            deadline = time.monotonic() + 10
            while rows[2]["id"] not in sl._outcome and time.monotonic() < deadline:
                time.sleep(0.05)
            assert workers[0].is_alive() and time.monotonic() - start < 60
            sl.stop()
            workers[0].join(2)
            assert not workers[0].is_alive()
            assert elapsed >= 30 and marker.exists(), sl._outcome
            time.sleep(0.5)
            assert marker.read_text() == "1" and list(base.glob("*.ran")) == [marker]
            assert sl._outcome[rows[0]["id"]] == "Started"
            assert rows[1]["id"] not in sl._outcome
            assert sl._outcome[rows[2]["id"]] == "Skipped. Review the startup item again."
            assert rows[3]["id"] not in sl._outcome
            launched.assert_called_once_with(first)
            print(f"PASS marker once at {elapsed:.2f}s, removed rule cancelled, changed executable skipped, stop cancelled 60s rule")
        finally:
            sl.stop()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="timer-") as tmp:
        main(Path(tmp))
