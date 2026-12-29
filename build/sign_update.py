"""Local release operator tool. Only the public pin goes into the app."""
import argparse
import base64
import hashlib
import sys
from pathlib import Path

import clr
clr.AddReference("System.Core")
from System import Array, Byte, BitConverter, Int32
from System.Security.Cryptography import (
    CngAlgorithm, CngExportPolicies, CngKey, CngKeyCreationParameters,
    CngKeyUsages, CngProperty, CngPropertyOptions, HashAlgorithmName,
    RSACng, RSASignaturePadding,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import update_signature as sig

NAME = "Lanes.UpdateSigning.v1"


def public_pin(rsa):
    key = rsa.ExportParameters(False)
    if len(key.Modulus) != 384 or bytes(key.Exponent) != b"\x01\x00\x01":
        raise ValueError("Unexpected update key parameters.")
    return base64.b64encode(bytes(key.Modulus)).decode("ascii")


def sign(rsa, version, path):
    if public_pin(rsa) != sig.PUBLIC_MODULUS:
        raise ValueError("The local key does not match the public key in this build.")
    with path.open("rb") as src:
        digest = hashlib.file_digest(src, "sha256").hexdigest()
    data = sig.message(version, path.name, path.stat().st_size, digest)
    signature = bytes(rsa.SignData(Array[Byte](data), HashAlgorithmName.SHA256, RSASignaturePadding.Pss))
    sig.verify(data, signature)
    target = path.with_name(path.name + ".sig")
    with target.open("xb") as dest:
        dest.write(signature)
    try:
        sig.verify_artifact(version, path)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return target


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("create")
    commands.add_parser("public")
    release = commands.add_parser("sign")
    release.add_argument("version")
    release.add_argument("file", type=Path)
    args = parser.parse_args()
    if args.command == "create":
        if sig.PUBLIC_MODULUS or CngKey.Exists(NAME):
            sys.exit("Already configured. No replacement was made.")
        options = CngKeyCreationParameters()
        options.KeyUsage = CngKeyUsages.Signing
        options.ExportPolicy = CngExportPolicies(0)
        options.Parameters.Add(CngProperty("Length", BitConverter.GetBytes(Int32(3072)), CngPropertyOptions(0)))
        key = CngKey.Create(CngAlgorithm.Rsa, NAME, options)
    else:
        key = CngKey.Open(NAME)
    try:
        if key.ExportPolicy != CngExportPolicies(0) or key.IsMachineKey:
            raise ValueError("Expected a non-exportable current-user key.")
        rsa = RSACng(key)
        try:
            if args.command == "sign":
                print(sign(rsa, args.version, args.file))
            else:
                print(public_pin(rsa))
        finally:
            rsa.Dispose()
    finally:
        key.Dispose()


if __name__ == "__main__":
    main()
