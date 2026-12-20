"""Create a side-by-side Desktop shortcut launching Lanes source via signed pythonw.exe.

Leaves the installed Lanes.exe (1.40.0) and its Lanes.lnk shortcut completely untouched.
"""
import ctypes, subprocess, sys
from pathlib import Path

NOWIN = 0x08000000
SRC = Path(__file__).resolve().parents[1]
APP = SRC / "lanes_app.pyw"
ICON = SRC / "lanes.ico"


def desktop_dir():
    buf = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buf) == 0 and buf.value:
        return Path(buf.value)
    return Path.home() / "Desktop"


def create_shortcut(name="Lanes Dev.lnk", extra_args=""):
    if name.casefold() == "lanes.lnk":
        raise ValueError("Refusing to overwrite the primary Lanes.lnk shortcut.")
    pyw = Path(sys.executable).with_name("pythonw.exe")
    if not pyw.is_file():
        raise FileNotFoundError(f"pythonw.exe not found next to {sys.executable}")
    lnk = desktop_dir() / name
    args = f'-B "{APP}"' + (f" {extra_args}" if extra_args else "")
    q = lambda s: str(s).replace("'", "''")
    ps = (
        f"$w=New-Object -ComObject WScript.Shell;"
        f"$s=$w.CreateShortcut('{q(lnk)}');"
        f"$s.TargetPath='{q(pyw)}';"
        f"$s.Arguments='{q(args)}';"
        f"$s.WorkingDirectory='{q(SRC)}';"
        f"$s.IconLocation='{q(ICON)}';"
        f"$s.Description='Lanes development build (signed Python runtime)';"
        f"$s.Save();"
        f"$r=$w.CreateShortcut('{q(lnk)}');"
        f"Write-Output ($r.TargetPath + '|' + $r.Arguments + '|' + $r.WorkingDirectory)"
    )
    res = subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True,
                         capture_output=True, text=True, creationflags=NOWIN)
    return lnk, res.stdout.strip()


if __name__ == "__main__":
    lnk, info = create_shortcut()
    print(f"Created: {lnk}")
    print(f"Verified: {info}")
