"""Exercise the publisher asset list with fixture files, no network or signing operations."""
import hashlib, sys, zipfile
from pathlib import Path
from unittest.mock import patch

root, folder = map(Path, sys.argv[1:3])
sys.path[:0] = [str(root), str(root / "build")]
import release_assets as release
folder.mkdir(parents=True, exist_ok=True)
setup = folder / "Lanes-Setup-9.1.2.exe"
archive = folder / "Lanes-9.1.2-win64.zip"
with zipfile.ZipFile(archive, "w") as z:
    z.writestr(archive.stem + "/app/lanes_app.pyw", 'VERSION = "9.1.2"\n')
setup.write_bytes(b"test" + archive.read_bytes())
for f in (archive, setup):
    Path(str(f)+".sha256").write_text(hashlib.sha256(f.read_bytes()).hexdigest()+"  "+f.name)
signature = Path(str(archive)+".sig")
signature.write_bytes(b"fixture")
with patch.object(release.update_signature, "verify_artifact") as verify:
    assets = release.bundle_assets(folder, "9.1.2")
    verify.assert_called_once_with("9.1.2", archive)
    assert set(assets) == set(folder.iterdir()) and len(assets) == 5
    setup.write_bytes(b"another build")
    Path(str(setup)+".sha256").write_text(hashlib.sha256(setup.read_bytes()).hexdigest()+"  "+setup.name)
    try: release.bundle_assets(folder, "9.1.2")
    except ValueError as e: assert "Setup" in str(e)
    else: raise AssertionError("different installer")
    verify.side_effect = ValueError("invalid signature")
    try: release.bundle_assets(folder, "9.1.2")
    except ValueError as e: assert "signature" in str(e)
    else: raise AssertionError("invalid signature")
    archive.write_bytes(b"changed")
    try: release.bundle_assets(folder, "9.1.2")
    except ValueError as e: assert "Checksum" in str(e)
    else: raise AssertionError("stale digest")
import ci_release as ci

workflow = (root/".github/workflows/build-and-sign.yml").read_text()
for name in ("dist-out/Lanes-*-win64.zip.sha256", "dist-out/Lanes-*-win64.zip\n",
             "build/ci_release.py version","build/ci_release.py tested","build/ci_release.py stage",
             "needs.test-and-build.outputs.zip-sha256", "path: verified-release/*",
             "actions: read", "vars.SIGNPATH_ENABLED == 'true'"):
    assert name in workflow
assert "bundle_assets(" in (root/"build/release.py").read_text()
assert "&& startsWith(github.ref, 'refs/tags/v')" in workflow
assert "submit-signing-request@v1" not in workflow

def refused(call):
    try:
        call()
    except (ValueError, OSError, SystemExit, zipfile.BadZipFile):
        return
    raise AssertionError("Release preflight should have failed")

source = 'VERSION = "9.1.2"\n'
assert ci.requested_version("push","refs/tags/v9.1.2","",source)=="9.1.2"
assert ci.requested_version("workflow_dispatch","refs/heads/main","9.1.2",source)=="9.1.2"
assert ci.requested_version("push","refs/tags/v9.1.2","",source.replace("\n","\r\n"))=="9.1.2"
for bad in (source.strip() + ' + ".dev"', source + source,
            source + 'VERSION="9.1.3"', source + 'VERSION = "9.1.2" + ".dev"',
            source.strip() + ' # suffix', '\n' * 60 + source, '"""\n' + source + '"""'):
    refused(lambda: ci.requested_version("push","refs/tags/v9.1.2","",bad))
for conflict in ("del VERSION", "import os as VERSION", "def VERSION(): pass", "class VERSION: pass",
                 "try: pass\nexcept Exception as VERSION: pass", "match data:\n case VERSION: pass",
                 "match data:\n case {**VERSION}: pass"):
    refused(lambda: ci.requested_version("push","refs/tags/v9.1.2","",source + conflict))
for event,ref,value in (("push","refs/tags/v9.1.3",""), ("push","refs/heads/main","9.1.2"),
                         ("workflow_dispatch","refs/tags/v9.1.0","9.1.2"),
                         ("workflow_dispatch","refs/heads/main","9.1.2\n"),
                         ("pull_request","refs/tags/v9.1.2","9.1.2")):
    refused(lambda: ci.requested_version(event,ref,value,source))

signed,updates,out = [folder/x for x in ("signed","updates","staged")]
signed.mkdir()
updates.mkdir()
binary = signed/setup.name
payload = updates/archive.name
with zipfile.ZipFile(payload,"w") as z:
    z.writestr(archive.stem+"/app/lanes_app.pyw",source)
digest = hashlib.sha256(payload.read_bytes()).hexdigest()
note = updates/(archive.name+".sha256")
note.write_text(f"{digest}  {archive.name}")
(updates/(setup.name+".sha256")).write_text("unsigned digest")
def stage():
    ci.stage("9.1.2",digest,signed,updates,out)

with patch.object(ci, "check_publisher") as publisher:
    refused(stage)
    binary.write_bytes(b"other build")
    refused(stage)
    binary.write_bytes(b"fixture"+payload.read_bytes())
    extra = signed/"second.exe"
    extra.touch()
    refused(stage)
    extra.unlink()
    refused(lambda: ci.stage("9.1.2","0"*64,signed,updates,out))
    note.write_text(f"{digest}  wrong-name.zip")
    refused(stage)
    note.write_text(f"{digest}  {archive.name}")
    publisher.assert_not_called()
    publisher.side_effect = SystemExit("unsigned")
    refused(stage)
    publisher.side_effect = lambda path: path.write_bytes(b"changed"+payload.read_bytes())
    refused(stage)
    assert not out.exists()
    publisher.side_effect = None
    stage()
    refused(stage)
    assert {p.name for p in out.iterdir()}=={setup.name,archive.name,setup.name+".sha256",archive.name+".sha256"}
    for file in [payload,binary]:
        assert (out/file.name).read_bytes()==file.read_bytes()
        assert (out/(file.name+".sha256")).read_text().split()==[hashlib.sha256(file.read_bytes()).hexdigest(),file.name]
print("PASS release versions, missing, extra, changed and mismatched files, signature refusal and staging")

import release as publisher
with patch.dict(publisher.os.environ, {"PSModulePath":"incompatible", "SystemRoot":"C:/Windows"}):
    with patch.object(publisher.subprocess, "run") as call:
        call.return_value.returncode = 0
        publisher.check_publisher(setup)
        assert "PSMODULEPATH" not in {k.upper() for k in call.call_args.kwargs["env"]}
        assert call.call_args.kwargs["env"]["LANES_VERIFY"] == str(setup)
        call.return_value.returncode = 1
        refused(lambda: publisher.check_publisher(setup))
