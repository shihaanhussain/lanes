"""Build the optional offline extension without changing browser settings."""
from pathlib import Path
import sys
import zipfile
import json

root = Path(__file__).resolve().parents[1]
folder = root / "browser" / "lanes-write"

def build(dest):
    files = [folder / f for f in ("manifest.json", "index.html", "selection.js", "review.js")]
    files += [root / "web" / f for f in ("write.js", "write.css")]
    contents = {f.name: f.read_bytes() for f in files}
    if json.loads(contents["manifest.json"])["action"]["default_popup"] != "index.html":
        raise ValueError("Unexpected popup path")
    for name in contents.keys() - {"index.html", "manifest.json"}:
        if ('"' + name + '"').encode() not in contents["index.html"]:
            raise ValueError("Missing popup asset reference")
    with zipfile.ZipFile(dest, "x") as output:
        for name, data in contents.items():
            output.writestr(zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(dest) as check:
        if check.testzip() or set(check.namelist()) != set(contents):
            raise ValueError("Invalid extension archive")
    print("Verified extension assets", len(contents))

if __name__ == "__main__":
    build(Path(sys.argv[1]))
