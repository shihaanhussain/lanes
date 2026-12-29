"""Detached update signatures. Only the public RSA modulus belongs in Lanes."""
import base64
import hashlib
import re

# Provision at release time from an independently held key. An absent pin fails closed.
PUBLIC_MODULUS = "vvf4YsdbCc8XgiQDu+Hi5RS6vVilnjp8bCLmU0YoVOF8HhxdeHwstgzG6B2rscm8CkO7pG2MUTTHNR/vfbrQEdDDO3b804KGZ6MGVxmNBDi6VfmYekq6y6lRc9MZ8OGkY39msIYlFJ4i2spYRw2LvFKbSeBVfI3pW7wYvHvdbizl1equE8GVQsGCjxLeFyXdKgQcVMVWFNGFuOxs6ib3Bu3nvMKSA4IMmczNwnOtk5B0P0pB6QPewYjhHPjEjxJwDyHFNOqxWy82FjFJdcTjWU6qFhhcZsS3SOwal0/glMQ1dcHgGt1x712WWCa57UDs3jJL4nBijLjPn6JZOGbDO4rzglW2QgazQdInm/Xb5OPp3ZYGneR/NiDj5TzGYWc24q6+HHMghwFPGYHCGuNYA2wOIs4EfuR/5H2Gsx5w2IzJLkIHaEle4tp9rxBcSlAGi4nDLKsSVdmR/jjPMtfJuZldTJ9H0wDvgUfUdjltZkQOhuT/bvE+jX7vrsqM6MoF"


def message(version, filename, length, digest):
    if (not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version) or
            filename not in ("Lanes.exe", f"Lanes-{version}-win64.zip") or
            type(length) is not int or length <= 0 or not re.fullmatch("[0-9a-f]{64}", digest)):
        raise ValueError("Invalid update metadata.")
    return f"Lanes update v1\n{version}\n{filename}\n{length}\n{digest}\n".encode("ascii")


def verify_artifact(version, path):
    """Check a local release and its detached signature before publishing."""
    with path.open("rb") as src:
        digest = hashlib.file_digest(src, "sha256").hexdigest()
    data = message(version, path.name, path.stat().st_size, digest)
    with path.with_name(path.name + ".sig").open("rb") as signature:
        verify(data, signature.read(385))
    return digest


def verify(data, signature):
    if not PUBLIC_MODULUS:
        raise ValueError("This development build has no update verification key. No update was installed.")
    try:
        modulus = base64.b64decode(PUBLIC_MODULUS, validate=True)
        if len(modulus) != 384 or len(signature) != 384:
            raise ValueError("Invalid signature or public key length.")
        import clr
        clr.AddReference("System.Core")
        from System import Array, Byte
        from System.Security.Cryptography import RSACng, RSAParameters, HashAlgorithmName, RSASignaturePadding
        key = RSAParameters()
        key.Modulus = Array[Byte](modulus)
        key.Exponent = Array[Byte]([1, 0, 1])
        rsa = RSACng()
        try:
            rsa.ImportParameters(key)
            ok = rsa.VerifyData(Array[Byte](data), Array[Byte](signature),
                                HashAlgorithmName.SHA256, RSASignaturePadding.Pss)
        finally:
            rsa.Dispose()
    except Exception as exc:
        raise ValueError("Could not verify the Lanes update signature.") from exc
    if not ok:
        raise ValueError("The update signature is invalid. No update was installed.")
