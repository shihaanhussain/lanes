"""Windows developer trial. Run with the signed 2.2.0 release ZIP as sole argument.

Build the unchanged 2.3.0 candidate from a clean index. No signing key is used.
"""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import update_signature

BASE = "2.2.0"
CANDIDATE = "2.3.0"
EXPECTED = "745c441357bfd9d7eab8f161f3f226f295a1512ccb0d2a182e778b90c78de0c7"


def extract(path, target, digest, version):
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError("Release ZIP changed")
        stream.seek(0)
        with zipfile.ZipFile(stream) as archive:
            names = set()
            for name in archive.namelist():
                if (not name.startswith(path.stem + "/") or ":" in name or "\\" in name
                        or ".." in name.split("/") or name.casefold() in names):
                    raise ValueError("Unexpected ZIP path")
                names.add(name.casefold())
            entry = archive.read(path.stem + "/app/lanes_app.pyw").decode("utf8")
            if f'VERSION = "{version}"' not in entry.splitlines():
                raise ValueError("Wrong embedded app version")
            archive.extractall(target)
    return target / path.stem


def main(path):
    if not __debug__ or path.name != f"Lanes-{BASE}-win64.zip":
        raise ValueError("Use normal Python and the original Lanes 2.2.0 ZIP")
    if update_signature.verify_artifact(BASE, path) != EXPECTED:
        raise ValueError("Unexpected release digest")
    print("PASS original 2.2.0 signature and digest", flush=True)
    with tempfile.TemporaryDirectory(prefix="lanes-version-check-") as folder:
        base = Path(folder)
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PYTHON")}
        env.update(LOCALAPPDATA=str(base/"local"), APPDATA=str(base/"roaming"),
                   LANES_HOME=str(base/"home"), LANES_DB=str(base/"home/lanes.db"))
        subprocess.run(["git", "diff", "--quiet", "HEAD", "--"], cwd=ROOT, check=True)
        previous = extract(path, base, EXPECTED, BASE)
        shutil.move(previous / "py", previous / "app/py")
        copy = base / "source"
        subprocess.run(["git", "checkout-index", "--all", "--prefix=" + copy.as_posix() + "/"],
                       cwd=ROOT, check=True)
        entry = copy / "lanes_app.pyw"
        if f'VERSION = "{CANDIDATE}"' not in entry.read_text(encoding="utf8").splitlines():
            raise ValueError(f"Expected the actual {CANDIDATE} source")
        subprocess.run([sys.executable, "-B", "build/make_bundle.py", str(base / "bundle")],
                       cwd=copy, env=env, check=True)
        candidate = base / "bundle" / f"Lanes-{CANDIDATE}-win64.zip"
        digest, name = Path(str(candidate) + ".sha256").read_text(encoding="ascii").split()
        if name != candidate.name:
            raise ValueError("Candidate checksum names a different ZIP")
        current = extract(candidate, base, digest, CANDIDATE)
        if (current / "app/lanes_app.pyw").read_bytes() != entry.read_bytes():
            raise ValueError("Packaged entry differs from source")
        subprocess.run([str(current / "py/python.exe"), "-B", "-s", str(copy / "tests/packaged_upgrade.py"),
                        str(previous / "app")], cwd=base, env=env, check=True, timeout=600)


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(strict=True))
