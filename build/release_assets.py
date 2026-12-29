"""Release checks shared by the bundled and legacy distributions."""
import hashlib
from pathlib import Path
from zipfile import ZipFile

import update_signature


def bundle_assets(folder, version):
    folder = Path(folder)
    setup = folder / f"Lanes-Setup-{version}.exe"
    archive = folder / f"Lanes-{version}-win64.zip"
    files = []
    for file in (setup, archive):
        note = file.with_name(file.name + ".sha256")
        with file.open("rb") as source:
            digest = hashlib.file_digest(source, "sha256").hexdigest()
        if note.read_text(encoding="ascii").split() != [digest, file.name]:
            raise ValueError(f"Checksum mismatch for {file.name}")
        files.extend([file, note])
    update_signature.verify_artifact(version, archive)
    with ZipFile(archive) as bundle:
        entry = archive.stem + "/app/lanes_app.pyw"
        if f'VERSION = "{version}"' not in bundle.read(entry).decode("utf8").splitlines():
            raise ValueError("The ZIP has a different Lanes version")
        if bundle.testzip() is not None:
            raise ValueError("Invalid ZIP")
    # make_bundle embeds the exact ZIP as a .NET resource, including after signing.
    if archive.read_bytes() not in setup.read_bytes():
        raise ValueError("Setup does not contain the verified update ZIP")
    return files + [archive.with_name(archive.name + ".sig")]
