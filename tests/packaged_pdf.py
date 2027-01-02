"""Run against a trusted local build only. Supply its ZIP and known SHA-256.

Each fixture runs independently. Exit nonzero if any result is missing or failed.
Append --native-dialogs to exercise all six file selections and Save As.
Append --include-tools to exercise Archives, Write and Crop with local FFmpeg.
No desktop installation, personal documents, global hotkeys or live capture.
"""
import hashlib
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

HERE = Path(__file__).resolve().parent
CHECKS = {
    "pdf_forms_test": ("OK",),
    "pdf_choice_render": ("PASS Windows choice pixels",),
    "pdf_multiselect_render": ("highlighted rows [0, 2, 4]", "highlighted rows [1, 3]",
                               "highlighted rows []", "PASS short list"),
    "pdf_multiline_render": ("PASS Windows multiline",),
    "pdf_radio_render": ("PASS Windows radio pixels",),
    "pdf_editor_test": ("PASS paired choice", "PASS multiline", "PASS multi-select",
                        "PASS radio group", "PASS Inspect", "PASS isolated preview timeout", "PASS invalid operations"),
    "pdf_compare_window": ("PASS extracted amount", "PASS inline Chinese", "PASS PDF WebView",
                           "Tray asleep", "Reopened ", "Tools closed animations []"),
    "file_tools_window": ("PASS over-limit", "PASS paired choice", "PASS multiline edit",
                          "PASS list selections", "PASS radio group changed", "PASS PDF native preview",
                          "Tray asleep", "Reopened ", "Tools closed animations []"),
}
TOOLS = {
    "archive_window": tuple("PASS real WebView archive extraction " + name
                            for name in ("review", "quick", "queue")),
    "write_window": ("PASS Canadian nouns", "PASS Write regional spelling", "PASS correspondence grammar",
                     "sequential approval and Undo", "PASS Write review", "PASS Write spoken cleanup",
                     "PASS Write layouts", "PASS synthetic dictation", "PASS Write draft survived",
                     "Tray asleep", "Reopened ", "Tools closed animations []"),
    "media_crop_window": ("PASS live WebView video and GIF crops, all layouts, keyboard, seek, save, original files preserved",
                          "Tray asleep", "Reopened ", "Tools closed animations []"),
}
TOOL_FILES = ("archive_jobs.py", "archive_policy.py", "archive_reader.py", "media_crop.py", "convert.py",
              "recorder.py", "writing_assistant.py", "writing_style.py", "web/archives.js", "web/archives.css",
              "web/media_crop.js", "web/media_crop.css", "web/write.js", "web/write.css")
HELPERS = ("recording_window", "idle_metrics", "idle_layouts", "idle_laptop", "pdf_compare_test")


def extract(archive, digest, target, extra=()):
    with archive.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError("ZIP digest mismatch")
        stream.seek(0)
        with zipfile.ZipFile(stream) as bundle:
            names = set()
            for name in bundle.namelist():
                parts = PurePosixPath(name).parts
                if (not parts or parts[0] != archive.stem or ".." in parts or ":" in name
                        or "\\" in name or name.casefold() in names):
                    raise ValueError("Unexpected ZIP path")
                names.add(name.casefold())
            if bundle.testzip():
                raise ValueError("ZIP integrity check failed")
            for name in ("lanes_app.pyw", "lanes.ico", "tray_page.py", "pdf_forms.py", "pdf_editor.py", "pdf_compare.py",
                         "web/pdf_forms.js", "web/pdf_forms.css", "web/pdf_compare.js", *extra):
                if (HERE.parent/name).read_bytes() != bundle.read(f"{archive.stem}/app/{name}"):
                    raise ValueError("Source mismatch for " + name)
            bundle.extractall(target)
    return target/archive.stem


SELECTED = ("Original.pdf", "Revised & reviewed.pdf", "First.pdf", "Second.pdf",
            "Original words.pdf", "Revised words.pdf")
CANCEL = {
    "pdf_compare_window": "PASS Windows Cancel retained both PDFs and comparison",
    "file_tools_window": "PASS Windows Save As Cancel retained draft and left destination untouched",
}
NATIVE = {
    "pdf_compare_window": ("--native-picker", "PASS Windows selected"),
    "file_tools_window": ("--native-save", "PASS actual Windows Save As and independent disk readback"),
}


def verdict(name, code, output):
    if code != 0 or re.search(r"\b(?:skip(?:ped)?|fail(?:ed)?|traceback)\b", output, re.I):
        return False
    if name == "pdf_forms_test":
        count = re.search(r"^Ran (\d+) tests in ", output, re.M)
        return bool(count and int(count[1]) >= 28 and re.search(r"^OK\r?$", output, re.M))
    return all(marker in output for marker in CHECKS[name])


def one(root, name):
    app = root/"app"
    with tempfile.TemporaryDirectory() as folder:
        env = {k:v for k,v in os.environ.items() if not k.upper().startswith("PYTHON")}
        env.update(APPDATA=folder, LOCALAPPDATA=folder, LANES_HOME=folder,
                   LANES_DB=str(Path(folder)/"qa.db"), TEMP=folder, TMP=folder, TMPDIR=folder)
        command = [root/"py/python.exe", "-s", "-B", "-u", "-X", "utf8", app/"tests"/(name+".py")]
        native = "--native-dialogs" in sys.argv and name in NATIVE
        if native:
            command.append(NATIVE[name][0])
        result = subprocess.run(command, cwd=app, env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, timeout=180)
        output = result.stdout.decode("utf8","replace")
        print(output, flush=True)
        if native:
            marker = NATIVE[name][1]
            actual = [line for line in output.splitlines()
                      if line.startswith(marker) or line == CANCEL[name]]
            if name == "pdf_compare_window":
                expected = [marker + " " + item for item in SELECTED]
                expected.insert(2, CANCEL[name])
            else:
                expected = [CANCEL[name], marker]
            if actual != expected:
                return False
        return verdict(name, result.returncode, output)


def run(root):
    failures = []
    for name in CHECKS:
        start = time.monotonic()
        print("START", name, flush=True)
        try:
            ok = one(root, name)
        except subprocess.TimeoutExpired as exc:
            print("Harness timeout", (exc.stdout or b"").decode("utf8","replace"), flush=True)
            ok = False
        except OSError as exc:
            print("Fixture error", exc, flush=True)
            ok = False
        if not ok:
            failures.append(name)
        print("PASS" if ok else "FAIL", name, round(time.monotonic()-start,2), flush=True)
    print("RESULT", len(CHECKS)-len(failures), "of", len(CHECKS), "failed", failures, flush=True)
    return int(bool(failures))


if __name__ == "__main__":
    flags = set(sys.argv[3:])
    if (len(sys.argv) < 3 or not flags <= {"--native-dialogs", "--include-tools"}
            or len(flags) != len(sys.argv[3:]) or not __debug__):
        sys.exit("Use Python with assertions, a trusted local build ZIP and its known SHA-256.")
    archive = Path(sys.argv[1]).resolve(strict=True)
    with tempfile.TemporaryDirectory() as temp:
        include = "--include-tools" in flags
        if include:
            CHECKS.update(TOOLS)
            HELPERS += ("media_crop_test",)
        root = extract(archive, sys.argv[2], Path(temp), TOOL_FILES if include else ())
        tests = root/"app"/"tests"
        tests.mkdir(exist_ok=True)
        for name in (*CHECKS, *HELPERS):
            shutil.copyfile(HERE/(name+".py"), tests/(name+".py"))
        sys.exit(run(root))
