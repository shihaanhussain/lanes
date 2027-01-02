"""Check runner verdicts without executing any child suites."""
from contextlib import redirect_stdout, redirect_stderr
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
from unittest.mock import patch

runner = Path(__file__).with_name("run_checks.py")
with tempfile.TemporaryDirectory() as folder:
    dest = Path(folder)/"result.json"

    def run(*args, out=b"", err=b"", code=0, timeout=False, name="sample"):
        with patch.object(sys, "argv", [str(runner), *args, name, "--report="+str(dest)]), \
                patch.dict(os.environ, LANES_STRICT_CHECKS="0", PYTHONOPTIMIZE="1"), \
                patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], code, out, err),
                             side_effect=subprocess.TimeoutExpired("sample", 1) if timeout else None) as child, \
                redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            try:
                runpy.run_path(str(runner))
                assert "PYTHONOPTIMIZE" not in child.call_args.kwargs["env"]
            except SystemExit as exc:
                return exc.code, child.called
            return 0, child.called

    assert run("--stric") == (2, False) and not dest.exists()
    for args, data, fail in [
        ([], dict(out=b"SKIP missing"), False),
        (["--strict"], dict(err=b" OK (skipped=2)"), True),
        (["--strict"], dict(out=b"  skip missing"), True),
        ([], dict(out=b"partial", err=b"  FAIL private data"), True),
        (["--strict"], dict(out=b"1 skipped, 8 passed"), True),
        ([], dict(out=b"failed 0 of 8"), False),
        ([], dict(out=b"failed 0 of 0"), True),
        ([], dict(out=b"failed 2 of 8"), True),
        ([], dict(err=b"failed check"), True),
        (["--strict", "--hosted"], dict(name="office", out=b"SKIP this PC has no Office"), False),
        (["--strict", "--hosted"], dict(name="office", out=b"SKIP unexpected"), True),
        (["--strict", "--hosted"], dict(out=b"SKIP this PC has no Office"), True),
        (["--strict"], dict(name="office", out=b"SKIP this PC has no Office"), True),
        ([], dict(code=4), True),
        ([], dict(timeout=True), True),
        (["--strict"], dict(out=b"success"), False),
    ]:
        result, called = run(*args, **data)
        assert called and bool(result) == fail
        report = json.loads(dest.read_text("utf8"))
        assert report["total"] == 1 and report["failed"] == int(fail)
        assert report["strict"] == bool(args) and report["scope"] == "selected"
        assert report["results"][0]["passed"] != fail and "private data" not in str(report)
        assert run() == (2, False) and json.loads(dest.read_text("utf8")) == report
        dest.unlink()
