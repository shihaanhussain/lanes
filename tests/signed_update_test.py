"""Exercise the actual verifier and download path with a disposable in-memory test identity."""
import base64, hashlib, io, sys
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,sys.argv[1])
import updater, update_signature as sig
from build import sign_update
import clr
clr.AddReference("System.Core")
from System import Array, Byte
from System.Security.Cryptography import RSACng, HashAlgorithmName, RSASignaturePadding

folder=Path(sys.argv[2])
folder.mkdir(parents=True,exist_ok=True)
dest=folder/"update.zip"
payload=b"release test fixture"
digest=hashlib.sha256(payload).hexdigest()
name="Lanes-9.0.1-win64.zip"
url=updater.DOWNLOADS+"v9.0.1/"+name
rel=dict(version="9.0.1",url=url,sha_url=url+".sha256",size=len(payload))
def refused(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("invalid update accepted")
key=RSACng(3072)
try:
    message=sig.message("9.0.1",name,len(payload),digest)
    pin=base64.b64encode(bytes(key.ExportParameters(False).Modulus)).decode("ascii")
    with patch.object(sig, "PUBLIC_MODULUS", pin):
        path = folder / "Lanes.exe"
        path.write_bytes(payload)
        assert sign_update.sign(key, "9.0.1", path).is_file()
        assert sig.verify_artifact("9.0.1", path) == digest
    with patch.object(sig, "PUBLIC_MODULUS", ""):
        refused(lambda: sign_update.sign(key, "9.0.1", path))
    signed=bytes(key.SignData(Array[Byte](message),HashAlgorithmName.SHA256,RSASignaturePadding.Pss))
finally:
    key.Dispose()

with patch.object(sig,"PUBLIC_MODULUS",""):
    refused(lambda:sig.verify(message,signed))
with patch.object(sig,"PUBLIC_MODULUS",pin):
    sig.verify(message,signed)
    artifact = folder / name
    artifact.write_bytes(payload)
    (folder / (name + ".sig")).write_bytes(signed)
    assert sig.verify_artifact("9.0.1", artifact) == digest
    artifact.write_bytes(b"X" + payload[1:])
    refused(lambda: sig.verify_artifact("9.0.1", artifact))
    for field in [b"9.0.1",b"win64",str(len(payload)).encode(),digest.encode()]:
        refused(lambda:sig.verify(message.replace(field,b"changed"),signed))
    for signature in [None,b"",signed[:-1],signed+b"x",bytes(384),signed]:
        def respond(req,timeout):
            if req.full_url==url: return io.BytesIO(payload)
            if req.full_url==url+".sha256":return io.BytesIO(digest.encode())
            assert req.full_url==url+".sig"
            if signature is None: raise OSError("missing signature")
            return io.BytesIO(signature)
        with patch.object(updater,"_open",respond):
            if signature!=signed:
                refused(lambda:updater.download(rel,dest))
                assert not dest.exists() and not Path(str(dest)+".part").exists()
            else:
                assert updater.download(rel,dest).read_bytes()==payload
                with dest.open("rb") as f: assert updater._verify(f)==digest
print("Valid signed download accepted. Missing, malformed, wrong and substituted signatures refused.")
