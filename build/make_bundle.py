"""Build Lanes-<version>-win64.zip and Lanes-Setup-<version>.exe: Lanes plus its own copy of Python, for a PC with no
Python installed. The .exe is the same download in one file (setup_exe.cs) and opens the same setup window.

Nothing of Lanes is compiled. python.exe and pythonw.exe keep the Python Software Foundation's signature, so the installed
Lanes works with Smart App Control on. Usage: python -B build/make_bundle.py [output folder]
"""
import hashlib, importlib.metadata as md, os, re, shutil, subprocess, sys, tempfile, zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent
sys.path.insert(0, str(HERE))
import install_runtime as rt

NAMES = ("psutil", "pillow", "pystray", "pywebview", "pypdf", "yt-dlp", "yt-dlp-ejs")  # what Lanes imports; each one's own needs are added
SKIP = {"site-packages", "test", "tests", "doc", "include", "libs", "scripts", "idlelib", "turtledemo", "ensurepip",
        "__pycache__"}
README = """Lanes {version} for Windows 11 (64-bit)

1. Right-click the zip, choose Extract All, and open the extracted folder.
2. Double-click "Lanes Setup".
   New here: choose Install. It installs for you only and needs no administrator.
   Already have Lanes: choose Update, Repair or Uninstall.
3. Open Lanes from the Desktop or the Start menu.

Nothing else is needed: Lanes brings its own copy of Python, kept inside its own folder.
If Windows asks about an unknown publisher: this script is not signed yet. Lanes itself runs through Python's
signed program, so Smart App Control stays on.

Remove it: Settings > Apps > Installed apps > Lanes > Uninstall. Your settings stay in the .lanes folder.
"""
CMD = """@echo off
setlocal
set "PYTHONHOME="
set "PYTHONPATH="
if not exist "%~dp0py\\pythonw.exe" (
    echo Lanes Setup needs the whole folder. Right-click the zip, choose Extract All, then open Lanes Setup from there.
    pause
    exit /b 1
)
start "" "%~dp0py\\pythonw.exe" -B -s "%~dp0app\\build\\setup_window.py"
"""


def packages(names=NAMES):
    """These packages and everything they need on this Windows, by distribution name."""
    norm = lambda n: re.sub(r"[-_.]+", "-", n).lower()
    todo, found = list(names), {}
    while todo:
        name = norm(todo.pop())
        if name in found:
            continue
        dist = found[name] = md.distribution(name)
        for req in dist.requires or []:
            spec, _, marker = req.partition(";")
            if "extra" in marker:
                continue
            need = re.match(r"[A-Za-z0-9_.-]+", spec.strip()).group(0)
            try:
                md.distribution(need)
            except md.PackageNotFoundError:  # a need of another system or an older Python
                print(f"  not needed here: {need} ({marker.strip()})")
                continue
            todo.append(need)
    return found


def copy_python(dest):
    base = Path(sys.base_prefix)
    shutil.copytree(base, dest, ignore=lambda _d, names: [n for n in names if n.lower() in SKIP or n.endswith(".pyc")])
    site = dest / "Lib" / "site-packages"
    site.mkdir(parents=True)
    for dist in packages().values():
        for f in dist.files or []:
            if ".." in f.parts or "__pycache__" in f.parts:  # command-line launchers live outside; not needed
                continue
            here = Path(dist.locate_file(f))
            if here.is_file():
                (site / f).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(here, site / f)
    (dest / rt.RUNTIME_MARK).write_text(sys.version + "\n", encoding="utf-8")


MANIFEST = """<?xml version="1.0" encoding="utf-8"?>
<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0">
  <trustInfo xmlns="urn:schemas-microsoft-com:asm.v2"><security><requestedPrivileges>
    <requestedExecutionLevel level="asInvoker" uiAccess="false"/></requestedPrivileges></security></trustInfo>
  <application xmlns="urn:schemas-microsoft-com:asm.v3"><windowsSettings>
    <dpiAware xmlns="http://schemas.microsoft.com/SMI/2005/WindowsSettings">true</dpiAware></windowsSettings></application>
</assembly>
"""


def note_hash(target):
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    target.with_name(target.name + ".sha256").write_text(f"{digest}  {target.name}\n", encoding="ascii", newline="\n")


CSC = Path(os.environ["SystemRoot"], "Microsoft.NET", "Framework64", "v4.0.30319", "csc.exe")


def build_cli(target, version):
    """The small lanes.exe behind the "lanes" command. Lanes uses a plain script instead where Windows blocks it."""
    with tempfile.TemporaryDirectory() as tmp:
        code = Path(tmp, "cli.cs")
        code.write_text((HERE / "cli_exe.cs").read_text(encoding="utf-8").replace("@VERSION@", version), encoding="utf-8")
        r = subprocess.run([str(CSC), "/nologo", "/target:exe", "/platform:x64", "/optimize+", f"/out:{target}",
                            f"/win32icon:{SRC / 'lanes.ico'}", str(code)], capture_output=True, text=True, creationflags=rt.NOWIN, timeout=120)
    if r.returncode or not target.is_file():
        raise RuntimeError("lanes.exe was not built: " + (r.stdout + r.stderr)[-1500:])


def build_exe(bundle, version):
    """The zip inside one Lanes-Setup-<version>.exe, made with Windows' own C# compiler."""
    target = bundle.with_name(f"Lanes-Setup-{version}.exe")
    with tempfile.TemporaryDirectory() as tmp:
        code, manifest = Path(tmp, "setup.cs"), Path(tmp, "setup.manifest")
        code.write_text((HERE / "setup_exe.cs").read_text(encoding="utf-8").replace("@VERSION@", version), encoding="utf-8")
        manifest.write_text(MANIFEST, encoding="utf-8")
        r = subprocess.run([str(CSC), "/nologo", "/target:winexe", "/platform:x64", "/optimize+", f"/out:{target}",
                            f"/win32icon:{SRC / 'lanes.ico'}", f"/win32manifest:{manifest}", f"/resource:{bundle},lanes.zip",
                            "/r:System.IO.Compression.dll", "/r:System.IO.Compression.FileSystem.dll", str(code)],
                           capture_output=True, text=True, creationflags=rt.NOWIN, timeout=120)
    if r.returncode or not target.is_file():
        raise RuntimeError("The setup .exe was not built: " + (r.stdout + r.stderr)[-1500:])
    note_hash(target)
    return target


def torrent_engine(dest):
    """libtorrent and the small Python 3.13 it needs, from their makers, checked against the hashes in torrents.py."""
    sys.path.insert(0, str(SRC))
    import torrents
    kept = Path(tempfile.gettempdir()) / "lanes-torrent-engine"
    kept.mkdir(exist_ok=True)
    blobs = []
    for url, digest, _ in torrents.PARTS:
        f = kept / digest
        if not f.is_file() or hashlib.sha256(f.read_bytes()).hexdigest() != digest:
            f.write_bytes(torrents.dltools._get(url, 40 << 20))
        blobs.append(f.read_bytes())
    torrents.unpack(blobs, dest)
    shutil.copy2(HERE / "libtorrent-license.txt", dest)
    if not torrents.runs(str(dest / "python.exe")):
        raise RuntimeError("The torrent engine did not start.")


def build(out):
    version = rt.read_version(SRC / "lanes_app.pyw")
    name = f"Lanes-{version}-win64"
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / name
        copy_python(root / "py")
        torrent_engine(root / "py" / "torrents")
        rt.copy_app(SRC, root / "app")
        build_cli(root / "app" / "tools" / "lanes.exe", version)
        (root / "app" / "build").mkdir()
        for part in ("install_runtime.py", "setup_window.py"):
            shutil.copy2(HERE / part, root / "app" / "build")
        shutil.copy2(SRC / "LICENSE", root / "LICENSE.txt")
        (root / "Lanes Setup.cmd").write_text(CMD, encoding="ascii", newline="\r\n")
        (root / "Read me.txt").write_text(README.format(version=version), encoding="utf-8", newline="\r\n")
        probe = subprocess.run([str(root / "py" / "python.exe"), "-B", "-s", str(root / "app" / "lanes_app.pyw"),
                                "--verify-install"], cwd=root, creationflags=rt.NOWIN, timeout=60)
        if probe.returncode != 42:
            raise RuntimeError(f"The bundle's own Lanes did not start (exit {probe.returncode}).")
        target = out / f"{name}.zip"
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for f in sorted(root.rglob("*")):
                if f.is_file():
                    z.write(f, f.relative_to(root.parent))
    note_hash(target)
    return target, build_exe(target, version)


if __name__ == "__main__":
    for made in build(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "dist"):
        print(f"{made}  {made.stat().st_size / 2 ** 20:.0f} MB")
