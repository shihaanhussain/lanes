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

# Detached test signatures only. Verify each embedded trust anchor independently.
primary = sig.message("1.71.0", "Lanes-1.71.0-win64.zip", 47200803, "fe4575ab60d50aa05f85d035b9f003785027bdfffc250dbd4d639600c4b61bac")
primary_sig = base64.b64decode("XtnHESA2kkpbC4NLwZC7ufpsHK9/q3lm0TMNS5XP57VXMvNsSAPqgQcChIgCcUdDHx8CHwA7/RB3kphHY87uRhtckWirMFbEgTLW625StCWnQ97LLW0MtaUi66FkFbjSQpYZz9Ypi7+Xl2DGUML0/j/zzokY5TJjxpADjDwPEzv164+mWE0Sd04+G54vOe6tPKJuaKvsApz+VX9lAcQpWVZ++RM7HuJ2ZubE5k1In5uj8f5FggnF0B9iUb+5SFnbNljG6uHhfJk477/5r4oF7KQ9/VMb4P0hqRyiSD3CS5pQqUlO+6lcHQ+5I2Sc6dKrahk+nvaxwnv0ol8MoDHyENvkszDt41kLIL+itci2b8Pc+n4j3zszCNDre8Uekuj/xcGZGzBnZ4kBfba9ND1tCAh1G+tfPB87CnCibBPCj/a+3eY16AYOQ7xDgL5jS83ojb5CzWRxpPghhY61f/8B0x7lGlqP9Bsy1GRubEewF+VWgAJNSx4WIaazsrb8c70j")
recovery_payload = b"Lanes recovery key test fixture"
recovery = sig.message("9.0.1", name, len(recovery_payload), hashlib.sha256(recovery_payload).hexdigest())
recovery_sig = base64.b64decode("Rt8/mn+xhQSCN+xSHi0X8QrKMi1lEBPaog9mQVjYQYhqoXR+Z3SNYQf7jT/ZM0LrsZAkmskq4arwz7Z5TERstxvZJZ7AIypRcB+XDGjbWP4LyVN/0LFh2uBbTQYiJnZWYeez70/Al6zmo95n45Y1r8CI+gKVKuOpjccw4Hy70+KfKRSrCBwvfIBob6G+piyOfTSutoeUlXtCkoQa3/p8ocNmsQ9tHjG+ZlRuahnKpNBaQlpj8l9tDRMm7pSIw03XH1n2j5cxH+GxzSW6cCtqv+8GWTr7rcc7mtIrfQqJckdeItv3U6T3iN84y5p3kbQ+Uzg4kcPoMYIhA4YpKZ3dRI+JWb0F0Yfi4kWALyJyOIv+NQCue71X5JUOj/74+HBcsXGzzyTmUynft9Jb/c1Oyr+4JT9NLI0L3D6xU5A/1c+3IxbFl4fzCfBCY2qVFqr6M/Ihzavop/UvKd4DHciUJhF2kW28aoUn2c8Q2Hs2odb/OR5FH7zqlpJvetepazZj")
assert sig.PUBLIC_MODULUS != sig.RECOVERY_MODULUS
for data, signature in ((primary, primary_sig), (recovery, recovery_sig)):
    sig.verify(data, signature)
    refused(lambda: sig.verify(data + b"!", signature))
    refused(lambda: sig.verify(data, signed))
    refused(lambda: sig.verify(data, b""))
with patch.object(sig, "RECOVERY_MODULUS", sig.PUBLIC_MODULUS):
    refused(lambda: sig.verify(recovery, recovery_sig))
with patch.object(sig, "PUBLIC_MODULUS", sig.RECOVERY_MODULUS):
    refused(lambda: sig.verify(primary, primary_sig))
print("Both release identities accepted independently, unrelated key refused.")
