"""Install Lanes as a signed-Python-runtime per-user application under %LOCALAPPDATA%\\Programs\\Lanes\\app.

Why: Windows 11 Smart App Control blocks newly compiled unsigned PyInstaller executables (error 4551).
Launching through the Python Software Foundation-signed pythonw.exe keeps Smart App Control enabled
and replaces the previous Lanes install only after the new copy has started successfully.
"""
import ctypes, os, shutil, subprocess, sys, uuid, winreg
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
RUNTIME_MARK = "lanes-runtime.txt"  # in the Python folder that make_bundle.py ships with Lanes


def desktop_dir():
    buf = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buf) == 0 and buf.value:
        return Path(buf.value)
    return Path.home() / "Desktop"


def read_version(app_pyw):
    for line in Path(app_pyw).read_text(encoding="utf-8", errors="replace").splitlines()[:60]:
        if line.startswith("VERSION = "):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return "unknown"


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


def copy_app(src, dest):
    dest.mkdir(parents=True, exist_ok=True)
    for item in src.iterdir():
        if item.is_file() and item.suffix.lower() in COPY_EXTS:
            shutil.copy2(item, dest / item.name)
    for sub in COPY_DIRS:
        if (src / sub).is_dir():
            shutil.copytree(src / sub, dest / sub, ignore=_ignore)


def refresh_helper(py):
    """The admin helper is a protected copy of Lanes' files, so a new Lanes needs a new copy: one Windows prompt.
    Only when the user already set the helper up. Declining it leaves Lanes installed and the helper as it was."""
    code = ("import tweaks\n"
            "if not (tweaks.admin_ready(fresh=True) and tweaks.admin_old() and tweaks.can_admin()): print('current')\n"
            "else:\n"
            "    print('Windows will ask for permission to update the admin helper.', flush=True)\n"
            "    print('updated' if tweaks.setup_admin() else 'waiting')\n")
    try:
        r = subprocess.run([str(py), "-B", "-c", code], cwd=APP_DIR, stdout=subprocess.PIPE, text=True,
                           encoding="utf-8", errors="replace", timeout=240)
        last = (r.stdout or "").strip().splitlines()[-1:]
        return last[0] if r.returncode == 0 and last else "waiting"
    except (OSError, subprocess.TimeoutExpired):
        return "waiting"


def remove_helper():
    """The elevated task must not outlive Lanes. One Windows prompt, only when the helper is set up."""
    if not (APP_DIR / "tweaks.py").is_file():
        return
    try:
        subprocess.run([sys.executable, "-B", "-c", "import tweaks; tweaks.remove_admin()"], cwd=APP_DIR,
                       creationflags=NOWIN, timeout=240)
    except (OSError, subprocess.TimeoutExpired):
        pass


def install():
    py = Path(sys.executable).resolve()
    pyw = py.with_name("pythonw.exe")
    if not pyw.is_file():
        raise FileNotFoundError(f"Signed pythonw.exe not found next to {py}")
    INSTALL_ROOT.mkdir(parents=True, exist_ok=True)

    # Stage clean runtime bundle outside OneDrive using a unique folder name.
    for stale in INSTALL_ROOT.glob(".app-stag*"):
        _rmtree(stale)
    stage = INSTALL_ROOT / f".app-stage-{uuid.uuid4().hex[:8]}"
    copy_app(SRC, stage)
    bundled = (py.parent / RUNTIME_MARK).is_file()  # started from the download that brings its own Python
    if bundled:
        shutil.copytree(py.parent, stage / "py", ignore=_ignore)
    # Keep a copy of this installer script inside the installed bundle for clean Settings > Apps uninstall.
    shutil.copy2(Path(__file__).resolve(), stage / "install_runtime.py")

    # Verify startup & imports under Smart App Control BEFORE swapping into place.
    probe = subprocess.run(
        [str(stage / "py" / "python.exe" if bundled else py), "-B", str(stage / "lanes_app.pyw"), "--verify-install"],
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

    if bundled:
        py, pyw = APP_DIR / "py" / "python.exe", APP_DIR / "py" / "pythonw.exe"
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
        admin_helper=refresh_helper(py),
    )


def uninstall():
    remove_helper()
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
        os.chdir(INSTALL_ROOT)
        _rmtree(APP_DIR)
    if APP_DIR.exists():  # Lanes' own Python is running this: Windows removes the rest once it has closed
        subprocess.Popen(f'cmd /d /c ping -n 4 127.0.0.1 >nul & rmdir /s /q "{APP_DIR}"',
                         cwd=INSTALL_ROOT, creationflags=NOWIN)
    return True


if __name__ == "__main__":
    import json
    if "--uninstall" in sys.argv:
        uninstall()
        if sys.stdout:  # Settings > Apps runs this through pythonw, which has no output
            print("Uninstalled Lanes cleanly. ~/.lanes data left intact.")
    else:
        done = install()
        print(f"Lanes {done['version']}" if "--quiet" in sys.argv else json.dumps(done, indent=2))
        if done["admin_helper"] == "waiting":
            print("The admin helper still needs updating: Lanes > Settings > Admin tweaks > Update.")
