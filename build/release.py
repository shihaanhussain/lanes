"""Validate a complete Windows distribution. Publication requires --publish.
Run from a clean tagged checkout after packaging and local update signing.
"""
import argparse
import hashlib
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
from build.upgrade_evidence import require_upgrade_evidence
import update_signature
from build.window_evidence import validate_window_report, require_release_evidence


def check_publisher(path):
    # PowerShell 7 module directories can shadow Windows PowerShell's signature cmdlet.
    env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    check = subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-Command",
        "$ErrorActionPreference='Stop'; if ((Get-AuthenticodeSignature -LiteralPath $env:LANES_VERIFY).Status -ne 'Valid') { exit 1 }"],
        env={**env, "LANES_VERIFY": str(path)})
    if check.returncode:
        sys.exit(f"Missing or invalid publisher signature for {path.name}. Nothing was released.")


def fingerprints(paths):
    hashes = []
    for path in paths:
        with path.open("rb") as stream:
            hashes.append(hashlib.file_digest(stream, "sha256").digest())
    return hashes


def standalone(exe, version):
    pair = (exe, exe.with_name("Lanes.exe.sig"))
    before = fingerprints(pair)
    check_publisher(exe)
    digest = update_signature.verify_artifact(version, exe)
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "selftest.json"
        scratch = report.parent / "scratch"
        scratch.mkdir()
        result = subprocess.run([str(exe), "--selftest", str(report)],
            env=dict(os.environ, LANES_HOME=str(Path(tmp)/"home"), LANES_DB=str(Path(tmp)/"test.db"),
                     TEMP=str(scratch), TMP=str(scratch), TMPDIR=str(scratch)),
            timeout=1200)
        try:
            result.check_returncode()
            validate_window_report(report.read_bytes(), version)
        except (OSError, ValueError, subprocess.CalledProcessError) as exc:
            raise SystemExit("Standalone self-test failed. Nothing was released.") from exc
    if before != fingerprints(pair):
        sys.exit("Standalone files changed during the trial. Nothing was released.")
    sha = exe.with_name("Lanes.exe.sha256")
    sha.write_text(f"{digest}  Lanes.exe\n", encoding="ascii")
    return [exe, sha, exe.with_name("Lanes.exe.sig")]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("notes", nargs="?")
    parser.add_argument("--dist", type=Path, default=HERE/"dist")
    parser.add_argument("--publish", action="store_true")
    parser.add_argument("--window-report", type=Path, help="Private evidence from bundle_trial.py --release-evidence")
    parser.add_argument("--upgrade-report", type=Path, help="Private evidence from live_update_trial.py")
    args = parser.parse_args()
    folder = args.dist.resolve()
    version = re.search(r'^VERSION = "([\d.]+)"', (ROOT/"lanes_app.pyw").read_text(encoding="utf8"), re.M)[1]
    files = bundle_assets(folder, version)
    print("Verified ZIP signature, version and checksums for", version)
    if not args.publish:
        print("Local check only. Windows publisher trust is checked separately before publication.")
        return
    before = fingerprints(files)
    check_publisher(files[0])
    exe = folder / "Lanes.exe"
    source = [*ROOT.glob("*.py"), *ROOT.glob("*.pyw"), *ROOT.glob("*.ps1"),
              *(ROOT/"web").rglob("*"), *(ROOT/"browser").rglob("*"), *HERE.glob("*.cs"), *HERE.glob("*.py")]
    built = [files[0], files[2]] + ([exe] if exe.exists() else [])
    if any(f.is_file() and f.stat().st_mtime > min(b.stat().st_mtime for b in built) for f in source):
        sys.exit("Build is older than the source. Rebuild and sign again.")
    try:
        require_release_evidence(args.window_report, files[0], files[2], version)
        require_upgrade_evidence(args.upgrade_report, files[2], version)
        if exe.exists():
            extra = standalone(exe, version)
            before.extend(fingerprints(extra))
            files = files + extra
            # The native test may run for minutes. Recheck the artifacts before upload.
            require_release_evidence(args.window_report, files[0], files[2], version)
            require_upgrade_evidence(args.upgrade_report, files[2], version)
        if before != fingerprints(files):
            sys.exit("Release files changed during verification. Nothing was released.")
    except (ValueError, OSError) as exc:
        raise SystemExit(f"Native trial evidence rejected: {exc}. Nothing was released.") from exc
    subprocess.run(["gh", "release", "create", f"v{version}", "--verify-tag", *map(str, files),
                    "--repo", "shihaanhussain/lanes", "--title", f"Lanes {version}",
                    "--notes", args.notes or f"Lanes {version}"], check=True)


if __name__ == "__main__":
    main()
