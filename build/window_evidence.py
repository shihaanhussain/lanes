"""Require a complete native self-test before accepting release evidence."""
import ast
import hashlib
from functools import lru_cache
import json
from pathlib import Path


@lru_cache(maxsize=1)
def mandatory_checks():
    """All unconditional literal checks in this checkout, in execution order."""
    # Keep variable-length loops and hardware-specific branches optional. A
    # minimum floor catches accidental deletion/restructuring of the driver.
    source = Path(__file__).resolve().parents[1] / "lanes_app.pyw"
    module = ast.parse(source.read_text(encoding="utf-8-sig"))
    def function(nodes, name):
        return next(n for n in nodes if isinstance(n, ast.FunctionDef) and n.name == name)

    driver = function(function(module.body, "selftest").body, "drive")
    body = next(n for n in driver.body if isinstance(n, ast.Try)).body
    names = tuple(n.value.args[0].value for n in body
                  if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call)
                  and isinstance(n.value.func, ast.Name) and n.value.func.id == "check"
                  and n.value.args and isinstance(n.value.args[0], ast.Constant)
                  and isinstance(n.value.args[0].value, str))
    if (len(names) < 127 or names[:2] != ("window and page load", "engine running")
            or "register and release shortcut" not in names or "hotkeys free" not in names
            or "tray icon" not in names or "hide to tray and show again" not in names
            or names[-1] != "no page errors"):
        raise ValueError("Review the installed-window test coverage before accepting reports")
    return names + ("tray Quit closed hidden window and engine",)


def validate_window_report(raw, version):
    """Validate the final report, allowing extra conditional checks."""
    got = json.loads(raw.decode("utf-8"))
    if not isinstance(got, dict) or not version or got.get("version") != version:
        raise ValueError("Window test did not report the installed version")
    required = mandatory_checks()
    checks = got.get("checks")
    if (not isinstance(checks, list) or len(checks) < len(required) or
            any(type(got.get(k)) is not int or got[k] != len(checks) for k in ("passed", "total"))):
        raise ValueError("Empty, failed or inconsistent window test report")
    if any(not isinstance(c, dict) or not isinstance(c.get("check"), str)
           or not c["check"].strip() or c.get("ok") is not True for c in checks):
        raise ValueError("Window test contains failed or invalid checks")
    if (checks[-2]["check"] != "no page errors" or
            checks[-1]["check"] != "tray Quit closed hidden window and engine"):
        raise ValueError("Window test did not finish the page and tray Quit checks")
    # Consume in order, allowing additional checks from loops or branches.
    names = iter(c["check"] for c in checks)
    for expected in required:
        if expected not in names:
            raise ValueError("Window report lacks an ordered check: " + expected)
    return len(checks)

def bundle_identity(setup, archive):
    """Tie the private native trial to the exact signed installer and embedded ZIP."""
    with archive.open("rb") as stream:
        blob = stream.read()
    with setup.open("rb") as stream:
        installer = stream.read()
    if not blob or blob not in installer:
        raise ValueError("Installer does not contain the trial ZIP")
    return {"setup_sha256": hashlib.sha256(installer).hexdigest(),
            "zip_sha256": hashlib.sha256(blob).hexdigest()}


def require_release_evidence(path, setup, archive, version):
    if not path:
        raise ValueError("Supply --window-report from a successful isolated installer trial")
    raw = path.read_bytes()
    validate_window_report(raw, version)
    report = json.loads(raw)
    if report.get("trial") != "setup-repair-window-uninstall-v1":
        raise ValueError("Window report lacks completed installer lifecycle evidence")
    for field, digest in bundle_identity(setup, archive).items():
        if report.get(field) != digest:
            raise ValueError("Installer or ZIP differs from the native trial")
