"""Package only runtime assets and the project licence into a new ZIP."""

import argparse
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
FILES = ("manifest.json", "index.html", "filter.css", "filter.js", "LanesDots.ttf", "lanes.png")


class Popup(HTMLParser):
    def __init__(self):
        super().__init__()
        self.scripts = []
        self.styles = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "script":
            self.scripts.append(values.get("src"))
        elif tag == "link" and values.get("rel") == "stylesheet":
            self.styles.append(values.get("href"))


def unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate filter manifest field")
    return fields


def validate(content):
    if any(not data.strip() for data in content.values()):
        raise ValueError("Empty extension asset")
    manifest = json.loads(content["manifest.json"].decode("utf-8"), object_pairs_hook=unique_fields)
    expected = {"manifest_version", "minimum_chrome_version", "name", "description",
                "version", "permissions", "icons", "action", "content_security_policy"}
    # Review new manifest fields explicitly. This popup needs no host access,
    # background workers, injected scripts or additional optional permissions.
    if (not isinstance(manifest, dict) or set(manifest) != expected
            or manifest["name"] != "Lanes Ad Filter" or not isinstance(manifest["description"], str)
            or not manifest["description"].strip()
            or manifest["manifest_version"] != 3 or manifest["minimum_chrome_version"] != "145"
            or manifest["permissions"] != ["activeTab", "declarativeNetRequest"]
            or manifest["icons"] != {"128": "lanes.png"}
            or manifest["action"] != {"default_title": "Lanes Ad Filter", "default_popup": "index.html"}
            or manifest["content_security_policy"] != {"extension_pages":
                "default-src 'self'; connect-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'"}):
        raise ValueError("Unexpected filter manifest or permissions")
    version = manifest["version"]
    if (not isinstance(version, str) or not re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,5}){2}", version)
            or version == "0.0.0" or any(str(int(v)) != v or int(v) > 65535 for v in version.split("."))):
        raise ValueError("Invalid filter release version")
    popup = Popup()
    popup.feed(content["index.html"].decode("utf-8"))
    popup.close()
    if popup.scripts != ["filter.js"] or popup.styles != ["filter.css"]:
        raise ValueError("Unexpected filter popup dependencies")
    content["filter.js"].decode("utf-8")
    css = content["filter.css"].decode("utf-8")
    if re.findall(r"url\(\s*['\"]?([^'\")\s]+)", css, re.I) != ["LanesDots.ttf"]:
        raise ValueError("Unexpected filter stylesheet dependencies")
    if (not content["lanes.png"].startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + (128).to_bytes(4, "big") * 2)
            or not content["LanesDots.ttf"].startswith(b"\x00\x01\x00\x00")):
        raise ValueError("Unexpected filter icon or font")


def build(destination: Path) -> None:
    content = {name: (HERE / name).read_bytes() for name in FILES}
    content["LICENSE"] = (HERE.parents[1] / "LICENSE").read_bytes()
    validate(content)
    destination = Path(destination)
    # Exclusive creation must succeed before this run owns any output.
    output = destination.open("x+b")
    owned = None
    try:
        with output:
            owned = os.fstat(output.fileno())
            with ZipFile(output, "w") as bundle:
                for name, data in content.items():
                    item = ZipInfo(name)
                    item.create_system = 3
                    item.external_attr = 0o100644 << 16
                    bundle.writestr(item, data, compress_type=ZIP_DEFLATED)
            output.flush()
            with ZipFile(output) as bundle:
                if bundle.namelist() != list(content) or bundle.testzip() is not None:
                    raise ValueError("Unexpected ZIP contents")
                for name, data in content.items():
                    if bundle.read(name) != data:
                        raise ValueError(f"Incorrect bytes for {name}")
    except BaseException as failure:
        try:
            if owned is not None and os.path.samestat(owned, destination.lstat()):
                destination.unlink()
        except FileNotFoundError:
            pass
        except OSError as cleanup:
            failure.add_note(f"Could not remove incomplete ZIP: {cleanup}")
        raise
    print(f"Verified {len(content)} files in {destination}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    build(parser.parse_args().destination)
