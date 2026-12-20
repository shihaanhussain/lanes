"""Install Lanes as a signed-Python-runtime per-user application under %LOCALAPPDATA%\\Programs\\Lanes\\app.

Why: Windows 11 Smart App Control blocks newly compiled unsigned PyInstaller executables (error 4551).
Launching through the Python Software Foundation-signed pythonw.exe keeps Smart App Control enabled
and preserves the existing installed Lanes.exe (1.40.0) and Lanes.lnk completely untouched.
"""
import ctypes, hashlib, os, shutil, subprocess, sys, uuid, winreg
from pathlib import Path

NOWIN = 0x08000000
SRC = Path(__file__).resolve().parents[1]
INSTALL_ROOT = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Lanes"
APP_DIR = INSTALL_ROOT / "app"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Lanes"
OLD_RUNTIME_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\LanesRuntime"
START_MENU_LNK = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Lanes.lnk"
STARTUP_LNK = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "Lanes.lnk"
COPY_DIRS = ("web", "audio_vendor", "rawaccel", "tools")
COPY_EXTS = (".py", ".pyw", ".ico", ".png", ".ps1")


def desktop_dir():
    buf = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buf) == 0 and buf.value:
        return Path(buf.value)
    return Path.home() / "Desktop"


def sha256(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest().upper()


def read_version(app_pyw):
    for line in Path(app_pyw).read_text(encoding="utf-8", errors="replace").splitlines()[:60]:
        if line.startswith("VERSION = "):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return "1.47.0"


def make_shortcut(lnk, target_exe, args, workdir, icon, desc):
    lnk = Path(lnk)
    lnk.parent.mkdir(parents=True, exist_ok=True)
    q = lambda s: str(s).replace("'", "''")
    ps = (
        f"$w=New-Object -ComObject WScript.Shell;"
        f"$s=$w.CreateShortcut('{q(lnk)}');"
        f"$s.TargetPath='{q(target_exe)}';"
        f"$s.Arguments='{q(args)}';"
        f"$s.WorkingDirectory='{q(workdir)}';"
        f"$s.IconLocation='{q(icon)}';"
        f"$s.Description='{q(desc)}';"
        f"$s.Save()"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True, creationflags=NOWIN)


def _ignore(_dir, names):
    return [n for n in names if n == "__pycache__" or n.endswith((".pyc", ".pyo", ".db", ".log", ".bak"))]


def _rmtree(path):
    def _clear_ro(fn, p, _err):
        try:
            os.chmod(p, 0o700)
            fn(p)
        except OSError:
            pass
    try:
        shutil.rmtree(path, onexc=_clear_ro)
    except OSError:
        pass


def install():
    py = Path(sys.executable).resolve()
    pyw = py.with_name("pythonw.exe")
    if not pyw.is_file():
        raise FileNotFoundError(f"Signed pythonw.exe not found next to {py}")
    INSTALL_ROOT.mkdir(parents=True, exist_ok=True)

    # Preserve existing 1.40.0 Lanes.exe untouched and keep a verified backup alongside it.
    legacy = INSTALL_ROOT / "Lanes.exe"
    legacy_info = None
    if legacy.is_file():
        digest = sha256(legacy)
        backup = INSTALL_ROOT / "Lanes-1.40.0.backup.exe"
        if not backup.is_file():
            shutil.copy2(legacy, backup)
            if sha256(backup) != digest:
                backup.unlink(missing_ok=True)
                raise RuntimeError("Backup verification of Lanes.exe failed.")
        legacy_info = dict(exe=str(legacy), sha256=digest, backup=str(backup))

    # Stage clean runtime bundle outside OneDrive using a unique folder name.
    for stale in INSTALL_ROOT.glob(".app-stag*"):
        _rmtree(stale)
    stage = INSTALL_ROOT / f".app-stage-{uuid.uuid4().hex[:8]}"
    stage.mkdir(parents=True)
    for item in SRC.iterdir():
        if item.is_file() and item.suffix.lower() in COPY_EXTS:
            shutil.copy2(item, stage / item.name)
    for sub in COPY_DIRS:
        sdir = SRC / sub
        if sdir.is_dir():
            shutil.copytree(sdir, stage / sub, ignore=_ignore)
    # Keep a copy of this installer script inside the installed bundle for clean Settings > Apps uninstall.
    shutil.copy2(Path(__file__).resolve(), stage / "install_runtime.py")

    # Verify startup & imports under Smart App Control BEFORE swapping into place.
    probe = subprocess.run(
        [str(py), "-B", str(stage / "lanes_app.pyw"), "--verify-install"],
        cwd=stage, creationflags=NOWIN, timeout=45,
    )
    if probe.returncode != 42:
        _rmtree(stage)
        raise RuntimeError(f"Installed runtime startup check failed (exit {probe.returncode}).")

    # Swap staging -> app atomically with a unique rollback folder (never collides with locked stale folders).
    old = INSTALL_ROOT / f".app-prev-{uuid.uuid4().hex[:8]}"
    try:
        if APP_DIR.exists():
            APP_DIR.rename(old)
        stage.rename(APP_DIR)
    except Exception:
        if not APP_DIR.exists() and old.exists():
            old.rename(APP_DIR)
        raise
    finally:
        for stale in INSTALL_ROOT.glob(".app-prev*"):
            _rmtree(stale)

    app_pyw = APP_DIR / "lanes_app.pyw"
    icon = APP_DIR / "lanes.ico"
    version = read_version(app_pyw)
    args = f'-B "{app_pyw}"'
    desk_lnk = desktop_dir() / "Lanes.lnk"
    make_shortcut(desk_lnk, pyw, args, APP_DIR, icon, f"Lanes {version}")
    make_shortcut(START_MENU_LNK, pyw, args, APP_DIR, icon, f"Lanes {version}")
    if STARTUP_LNK.exists():
        make_shortcut(STARTUP_LNK, pyw, f'{args} --min', APP_DIR, icon, f"Lanes {version}")

    # Clean up temporary side-by-side shortcuts so Windows Search / Desktop only shows one Lanes.
    for extra in (
        desktop_dir() / "Lanes 1.47.lnk",
        desktop_dir() / "Lanes Dev.lnk",
        START_MENU_LNK.with_name("Lanes 1.47.lnk"),
    ):
        try:
            extra.unlink(missing_ok=True)
        except OSError:
            pass

    # Update the single canonical Settings > Apps entry (remove duplicate LanesRuntime entry if present).
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, OLD_RUNTIME_KEY)
    except OSError:
        pass
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as k:
        winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, "Lanes")
        winreg.SetValueEx(k, "DisplayVersion", 0, winreg.REG_SZ, version)
        winreg.SetValueEx(k, "Publisher", 0, winreg.REG_SZ, "Lanes")
        winreg.SetValueEx(k, "DisplayIcon", 0, winreg.REG_SZ, str(icon))
        winreg.SetValueEx(k, "InstallLocation", 0, winreg.REG_SZ, str(APP_DIR))
        winreg.SetValueEx(k, "UninstallString", 0, winreg.REG_SZ, f'"{pyw}" -B "{APP_DIR / "install_runtime.py"}" --uninstall')
        winreg.SetValueEx(k, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(k, "NoRepair", 0, winreg.REG_DWORD, 1)

    return dict(
        version=version,
        app_dir=str(APP_DIR),
        pythonw=str(pyw),
        desktop_shortcut=str(desk_lnk),
        start_menu_shortcut=str(START_MENU_LNK),
        legacy_preserved=legacy_info,
    )


def uninstall():
    for lnk in (desktop_dir() / "Lanes.lnk", START_MENU_LNK, STARTUP_LNK):
        try:
            lnk.unlink(missing_ok=True)
        except OSError:
            pass
    for key in (UNINSTALL_KEY, OLD_RUNTIME_KEY):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
        except OSError:
            pass
    if APP_DIR.exists():
        _rmtree(APP_DIR)
    return True


def rollback_140():
    """Restore primary shortcuts and uninstall key back to the preserved 1.40.0 Lanes.exe."""
    legacy = INSTALL_ROOT / "Lanes.exe"
    backup = INSTALL_ROOT / "Lanes-1.40.0.backup.exe"
    if not legacy.is_file() and backup.is_file():
        shutil.copy2(backup, legacy)
    if not legacy.is_file():
        raise FileNotFoundError("Preserved 1.40.0 Lanes.exe not found.")
    make_shortcut(desktop_dir() / "Lanes.lnk", legacy, "", INSTALL_ROOT, legacy, "Lanes 1.40.0")
    make_shortcut(START_MENU_LNK, legacy, "", INSTALL_ROOT, legacy, "Lanes 1.40.0")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as k:
        winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, "Lanes")
        winreg.SetValueEx(k, "DisplayVersion", 0, winreg.REG_SZ, "1.40.0")
        winreg.SetValueEx(k, "DisplayIcon", 0, winreg.REG_SZ, str(legacy))
        winreg.SetValueEx(k, "InstallLocation", 0, winreg.REG_SZ, str(INSTALL_ROOT))
        winreg.SetValueEx(k, "UninstallString", 0, winreg.REG_SZ, f'"{legacy}" --uninstall')
    return dict(restored=str(legacy), sha256=sha256(legacy))


if __name__ == "__main__":
    import json
    if "--uninstall" in sys.argv:
        uninstall()
        print("Uninstalled Lanes cleanly. ~/.lanes data left intact.")
    elif "--rollback-140" in sys.argv:
        print(json.dumps(rollback_140(), indent=2))
    else:
        print(json.dumps(install(), indent=2))
