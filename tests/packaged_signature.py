"""Exercise the packaged updater offline with a real ZIP and either --release or a disposable test key."""
import hashlib
import os
import shutil
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

runtime_parent = Path(sys.executable).resolve().parents[1]
src = runtime_parent if (runtime_parent / "lanes_app.pyw").is_file() else runtime_parent / "app"
assert (src / "update_signature.py").is_file()
sys.path[:0] = [str(src), str(Path(__file__).resolve().parents[1] / "build")]
with tempfile.TemporaryDirectory(prefix="lanes-sig-") as tmp:
    folder = Path(tmp)
    os.environ.update(LANES_HOME=tmp, LANES_DB=str(folder / "test.db"))
    import updater
    import update_signature as sig
    assert Path(updater.__file__).parent == src
    source = Path(sys.argv[1]).resolve()
    archive = folder / source.name
    shutil.copyfile(source, archive)
    version = source.name.removeprefix("Lanes-").removesuffix("-win64.zip")
    url = updater.DOWNLOADS + "v" + version + "/" + archive.name
    rel = dict(version=version, url=url, sha_url=url+".sha256", size=archive.stat().st_size)
    if sys.argv[2:] == ["--release"]:
        assert Path(sig.__file__).parent == src and sig.PUBLIC_MODULUS
        signature = folder / (archive.name + ".sig")
        shutil.copyfile(str(source) + ".sig", signature)
        sig.verify_artifact(version, archive)
    else:
        assert len(sys.argv) == 2
        import sign_update
        key = sign_update.RSACng(3072)
        try:
            sig.PUBLIC_MODULUS = sign_update.public_pin(key)
            signature = sign_update.sign(key, version, archive)
        finally:
            key.Dispose()
    files = {url: archive, url+".sig": signature, url+".sha256": Path(str(source)+".sha256")}
    def fixture(req, timeout):
        return files[req.full_url].open("rb")
    with patch.object(updater, "_open", fixture), patch.object(updater.subprocess, "Popen") as launch:
        root = updater.open_setup(rel, folder / "pass")
        launch.assert_called_once()
        assert Path(launch.call_args.args[0][-1]) == root / "app/build/setup_window.py"
        launch.reset_mock()
        valid = signature.read_bytes()
        signature.write_bytes(bytes(384))
        try:
            updater.open_setup(rel, folder / "fail")
        except ValueError as exc:
            assert "signature" in str(exc)
        else:
            raise AssertionError("Invalid signature accepted")
        launch.assert_not_called()
        assert not (folder / "fail" / root.name).exists()
        signature.write_bytes(valid)
        with archive.open("r+b") as changed:
            first = changed.read(1)[0]
            changed.seek(0)
            changed.write(bytes([first ^ 1]))
        checksum = folder / "changed.sha256"
        with archive.open("rb") as changed:
            checksum.write_text(hashlib.file_digest(changed, "sha256").hexdigest())
        files[url+".sha256"] = checksum
        try:
            updater.open_setup(rel, folder / "changed")
        except ValueError as exc:
            assert "signature" in str(exc)
        else:
            raise AssertionError("Modified archive and substituted checksum accepted")
        launch.assert_not_called()
        assert not (folder / "changed" / root.name).exists()
    print("Signed ZIP accepted. Invalid signature and modified ZIP with new checksum both rejected.")
