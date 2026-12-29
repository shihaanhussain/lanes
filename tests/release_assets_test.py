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
workflow = (root/".github/workflows/build-and-sign.yml").read_text()
for name in ("dist-out/Lanes-*-win64.zip.sha256", "dist-out/Lanes-*-win64.zip\n", "Copy-Item update-files/*.zip* signed-out/"):
    assert name in workflow
assert "bundle_assets(" in (root/"build/release.py").read_text()
