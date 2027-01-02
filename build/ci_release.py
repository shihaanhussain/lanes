"""Check release identity before optional signing and stage only verified CI files."""
import argparse
import ast
import os
from pathlib import Path
import re
import shutil
import tempfile
import zipfile

from release import ROOT, check_publisher
from build.window_evidence import bundle_identity


def requested_version(event, ref, requested, source):
    if event == "push" and ref.startswith("refs/tags/v"):
        version = ref[len("refs/tags/v"):]
    elif event == "workflow_dispatch":
        version = requested
        if ref.startswith("refs/tags/") and ref != "refs/tags/v" + version:
            raise ValueError("Manual version differs from the selected tag")
    else:
        raise ValueError("Expected a manual run or release tag")
    if not re.fullmatch(r"\d+\.\d+\.\d+", version, re.ASCII):
        raise ValueError("Expected a numeric release version")
    # The installer reads the first such line while Python executes every assignment.
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise ValueError("Invalid application source") from exc
    writes = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load) and node.id == "VERSION":
            writes.append(node)
        elif isinstance(node, ast.alias) and (node.asname or node.name.split(".")[0]) == "VERSION":
            raise ValueError("Version imported under a reserved name")
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.ExceptHandler,
                               ast.MatchAs, ast.MatchStar)) and node.name == "VERSION":
            raise ValueError("Version name rebound")
        elif isinstance(node, ast.MatchMapping) and node.rest == "VERSION":
            raise ValueError("Version name rebound")
    lines = source.splitlines()[:60]
    declarations = [n for n, line in enumerate(lines, 1) if line.startswith("VERSION = ")]
    if (len(writes) != 1 or declarations != [writes[0].lineno]
            or lines[writes[0].lineno - 1] != f'VERSION = "{version}"'
            or not any(isinstance(node, ast.Assign) and node.targets == writes
                       and isinstance(node.value, ast.Constant) and node.value.value == version
                       for node in tree.body)):
        raise ValueError("Release version differs from the checkout")
    return version


def exact_files(directory, names):
    if directory.is_symlink() or directory.is_junction():
        raise ValueError("Unexpected linked directory")
    files = list(directory.iterdir())
    if {f.name for f in files} != set(names) or any(f.is_symlink() or not f.is_file() for f in files):
        raise ValueError("Missing or unexpected signing files")


def validate_archive(archive, version):
    with zipfile.ZipFile(archive) as z:
        key = archive.stem + "/app/lanes_app.pyw"
        if z.namelist().count(key) != 1 or z.testzip() is not None:
            raise ValueError("Invalid update ZIP")
        source = z.read(key).decode("utf8")
        requested_version("workflow_dispatch", "", version, source)


def stage(version, expected_zip, signed, updates, output):
    exe = f"Lanes-Setup-{version}.exe"
    name = f"Lanes-{version}-win64.zip"
    exact_files(signed, [exe])
    exact_files(updates, [name, name + ".sha256", exe + ".sha256"])
    if output.exists():
        raise FileExistsError(output)
    with tempfile.TemporaryDirectory(dir=output.parent) as scratch:
        ready = Path(scratch) / "payload"
        ready.mkdir()
        setup, archive = ready / exe, ready / name
        shutil.copyfile(signed / exe, setup)
        shutil.copyfile(updates / name, archive)
        hashes = bundle_identity(setup, archive)
        digest = hashes["zip_sha256"]
        if digest != expected_zip or (updates / (name + ".sha256")).read_text("ascii").split() != [digest, name]:
            raise ValueError("ZIP differs from the tested build")
        validate_archive(archive, version)
        check_publisher(setup)
        if hashes != bundle_identity(setup, archive):
            raise ValueError("Signing output changed during verification")
        # The unsigned Setup checksum belongs to the previous job only.
        for filename, value in [(name, digest), (exe, hashes["setup_sha256"])]:
            (ready / (filename + ".sha256")).write_text(
                f"{value}  {filename}\n", encoding="ascii", newline="\n")
        ready.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("step", choices=("version", "tested", "stage"))
    step = parser.parse_args().step
    version = requested_version(os.environ["GITHUB_EVENT_NAME"], os.environ["GITHUB_REF"],
                                os.environ.get("LANES_REQUESTED_VERSION", ""),
                                (ROOT / "lanes_app.pyw").read_text("utf8"))
    if step == "tested":
        path = Path("dist-out") / f"Lanes-{version}-win64.zip"
        setup = path.parent / f"Lanes-Setup-{version}.exe"
        exact_files(path.parent, [path.name, setup.name, path.name + ".sha256", setup.name + ".sha256"])
        validate_archive(path, version)
        hashes = bundle_identity(setup, path)
        digest = hashes["zip_sha256"]
        for file, sha in [(path, digest), (setup, hashes["setup_sha256"])]:
            if file.with_suffix(file.suffix + ".sha256").read_text("ascii").split() != [sha, file.name]:
                raise ValueError("Build checksum mismatch")
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf8") as out:
            print("zip-sha256=" + digest, file=out)
    elif step == "stage":
        stage(version, os.environ["LANES_TESTED_ZIP"], Path("signed-out"),
              Path("update-files"), Path("verified-release"))
    print("Verified", version, step)
