"""Private evidence for an isolated previous-updater trial. Never upload it."""
import hashlib
import json
from pathlib import Path
import re
import zipfile

import update_signature

# Move this pin only after verifying the next published release independently.
PREVIOUS = "2.2.0"
PREVIOUS_SHA256 = "745c441357bfd9d7eab8f161f3f226f295a1512ccb0d2a182e778b90c78de0c7"
CHECKS = ["old-install", "feed-selection", "upgrade-quit-request", "update-wizard",
          "registered-version", "installed-version", "retained-marker"]


def version_of(path):
    matched = re.fullmatch(r"Lanes-((?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2})-win64\.zip", path.name)
    if not matched:
        raise ValueError("Expected a versioned Lanes ZIP")
    return matched[1]


def verify_input(path):
    version = version_of(path)
    digest = update_signature.verify_artifact(version, path)
    checksum = Path(str(path) + ".sha256")
    if checksum.read_text(encoding="ascii").split() != [digest, path.name]:
        raise ValueError("Update trial checksum mismatch")
    with zipfile.ZipFile(path) as z:
        if z.testzip() is not None:
            raise ValueError("Damaged update ZIP")
        names = set()
        for name in z.namelist():
            if (not name.startswith(path.stem + "/") or ":" in name or "\\" in name
                    or ".." in name.split("/") or name.casefold() in names):
                raise ValueError("Unexpected update ZIP path")
            names.add(name.casefold())
        entry = z.read(path.stem + "/app/lanes_app.pyw").decode("utf8")
        if f'VERSION = "{version}"' not in entry.splitlines():
            raise ValueError("Trial version differs from embedded app")
    return digest


def identity(version, archive, previous=PREVIOUS, previous_digest=PREVIOUS_SHA256):
    if version_of(archive) != version or tuple(map(int, version.split("."))) <= tuple(map(int, previous.split("."))):
        raise ValueError("The trial requires an upgrade to a newer version")
    def digest(path):
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()
    return dict(trial="previous-updater-loopback-v1", previous=previous, version=version,
                previous_sha256=previous_digest, zip_sha256=digest(archive),
                signature_sha256=digest(Path(str(archive) + ".sig")),
                checksum_sha256=digest(Path(str(archive) + ".sha256")))


def require_upgrade_evidence(report, archive, version):
    if not report:
        raise ValueError("Supply --upgrade-report from live_update_trial.py")
    expected = dict(identity(version, archive), checks=CHECKS)
    if json.loads(report.read_text(encoding="utf8")) != expected:
        raise ValueError("Upgrade evidence does not match the previous release and signed update")
