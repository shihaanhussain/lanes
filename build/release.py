"""Publish dist/Lanes.exe as GitHub release v<VERSION> on shihaanhussain/lanes, with its .sig and SHA-256 for the updater.
Usage: py release.py "One line of release notes"

Refuses unless the exe is newer than every source file, reports the same version as the source, and passes
its own self-test."""
import json, os, re, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).parent  # dist\ is made here by the build
ROOT = HERE.parent
SRC = ROOT / "lanes_app.pyw"
exe = HERE / "dist" / "Lanes.exe"
version = re.search(r'^VERSION = "([\d.]+)"', SRC.read_text(encoding="utf-8"), re.M).group(1)

if not exe.exists():
    sys.exit("No dist/Lanes.exe: build first.")
source = [f for f in [*ROOT.glob("*.py"), *ROOT.glob("*.pyw"), *ROOT.glob("*.ps1"), *(ROOT / "web").rglob("*"), *(ROOT / "browser").rglob("*")] if f.is_file()]
newer = [f.name for f in source if f.stat().st_mtime > exe.stat().st_mtime]
if newer:
    sys.exit("dist/Lanes.exe is older than: " + ", ".join(newer[:8]) + ". Build again, then release.")

# Do not ship a binary until Windows trusts its Authenticode signature.
check = subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",
                        "if ((Get-AuthenticodeSignature -LiteralPath $env:LANES_VERIFY).Status -ne 'Valid') { exit 1 }"],
                       env={**os.environ,"LANES_VERIFY":str(exe)})
if check.returncode:
    sys.exit("Missing or invalid publisher signature. Nothing was released.")

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    report = Path(tmp) / "selftest.json"
    r = subprocess.run([str(exe), "--selftest", str(report)], env={**os.environ, "LANES_HOME": str(Path(tmp) / "home")},
                       timeout=1200)
    data = json.loads(report.read_text()) if report.exists() else {}
# a running Lanes holds the hotkeys, which is not a fault of the new exe
failed = [c["check"] for c in data.get("checks", []) if not c.get("ok") and c.get("check") != "hotkeys free"]
if not data.get("checks") or failed:
    sys.exit("The exe's self-test did not pass: " + (", ".join(failed[:8]) or "no report") + ". Nothing was released.")
if data.get("version") != version:
    sys.exit(f"The exe says it is {data.get('version')}, the source says {version}. Build again, then release.")

sha = HERE / "dist" / "Lanes.exe.sha256"
sys.path.insert(0, str(ROOT))
import update_signature
try:
    digest = update_signature.verify_artifact(version, exe)
except (OSError, ValueError) as exc:
    sys.exit(f"Update signature check failed. Nothing was released. {exc}")
sha.write_text(f"{digest}  Lanes.exe\n")
notes = sys.argv[1] if len(sys.argv) > 1 else f"Lanes {version}"
import shutil
setup=exe.with_name(f"Lanes-Setup-{version}.exe")
shutil.copyfile(exe,setup)
subprocess.run(["gh", "release", "create", f"v{version}", str(exe), str(sha), str(exe) + ".sig", str(setup), "--repo", "shihaanhussain/lanes",
                "--title", f"Lanes {version}", "--notes", notes], check=True)
print("released", version)
