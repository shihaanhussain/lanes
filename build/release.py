"""Validate a complete Windows distribution. Publication requires --publish.
Run from a clean tagged checkout after packaging and local update signing.
"""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from build.release_assets import bundle_assets
import update_signature


def check_publisher(path):
    check = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
        "if ((Get-AuthenticodeSignature -LiteralPath $env:LANES_VERIFY).Status -ne 'Valid') { exit 1 }"],
        env={**os.environ, "LANES_VERIFY": str(path)})
    if check.returncode:
        sys.exit(f"Missing or invalid publisher signature for {path.name}. Nothing was released.")


def standalone(exe, version):
    check_publisher(exe)
    digest = update_signature.verify_artifact(version, exe)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        report = Path(tmp) / "selftest.json"
        result = subprocess.run([str(exe), "--selftest", str(report)],
            env={**os.environ, "LANES_HOME": str(Path(tmp)/"home"), "LANES_DB": str(Path(tmp)/"test.db")},
            timeout=1200)
        data = json.loads(report.read_text()) if report.exists() else {}
    failures = [c for c in data.get("checks", []) if not c.get("ok") and c.get("check") != "hotkeys free"]
    if result.returncode or not data.get("checks") or failures or data.get("version") != version:
        sys.exit("Standalone self-test failed. Nothing was released.")
    sha = exe.with_name("Lanes.exe.sha256")
    sha.write_text(f"{digest}  Lanes.exe\n", encoding="ascii")
    return [exe, sha, exe.with_name("Lanes.exe.sig")]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("notes", nargs="?")
    parser.add_argument("--dist", type=Path, default=HERE/"dist")
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    folder = args.dist.resolve()
    version = re.search(r'^VERSION = "([\d.]+)"', (ROOT/"lanes_app.pyw").read_text(encoding="utf8"), re.M)[1]
    files = bundle_assets(folder, version)
    print("Verified ZIP signature, version and checksums for", version)
    if not args.publish:
        print("Local check only. Windows publisher trust is checked separately before publication.")
        return
    check_publisher(files[0])
    exe = folder / "Lanes.exe"
    source = [*ROOT.glob("*.py"), *ROOT.glob("*.pyw"), *ROOT.glob("*.ps1"),
              *(ROOT/"web").rglob("*"), *(ROOT/"browser").rglob("*"), *HERE.glob("*.cs"), *HERE.glob("*.py")]
    built = [files[0], files[2]] + ([exe] if exe.exists() else [])
    if any(f.is_file() and f.stat().st_mtime > min(b.stat().st_mtime for b in built) for f in source):
        sys.exit("Build is older than the source. Rebuild and sign again.")
    if exe.exists():
        files += standalone(exe, version)
    subprocess.run(["gh", "release", "create", f"v{version}", "--verify-tag", *map(str, files),
                    "--repo", "shihaanhussain/lanes", "--title", f"Lanes {version}",
                    "--notes", args.notes or f"Lanes {version}"], check=True)


if __name__ == "__main__":
    main()
