"""Startup apps: the same list and the same on/off switch as Task Manager's Startup apps page.

Windows keeps an app's on/off state apart from the entry itself (Explorer\\StartupApproved: first byte 2 = on,
3 = off), so switching one off never deletes anything and Task Manager shows the same state. Entries of this user
switch without admin; all-users entries go through Lanes' admin task.
"""
import os, struct, time, winreg
from pathlib import Path

RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN32 = r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run"
APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved"
HK = {"HKCU": winreg.HKEY_CURRENT_USER, "HKLM": winreg.HKEY_LOCAL_MACHINE}
# where each kind of entry lives, and the StartupApproved subkey Windows uses for it
LOCKED = ("easy-anti-cheat", "easy_anti_cheat", "easyanticheat", "faceit", "easy anti-cheat", "battleye", "beservice", "eaanticheat", "eac_launcher", "riot", "vanguard", "vgtray", "vgc", "valorant", "securityhealth")  # anti-cheat and Windows Security: hands off
SOURCES = [("HKCU", RUN, "Run"), ("HKLM", RUN, "Run"), ("HKLM", RUN32, "Run32")]


def _folders():
    return [("HKCU", Path(os.environ.get("APPDATA", "")) / r"Microsoft\Windows\Start Menu\Programs\Startup"),
            ("HKLM", Path(os.environ.get("PROGRAMDATA", "")) / r"Microsoft\Windows\Start Menu\Programs\StartUp")]


def _approved(hive, sub, name):
    try:
        with winreg.OpenKey(HK[hive], rf"{APPROVED}\{sub}") as k:
            v = winreg.QueryValueEx(k, name)[0]
            return not (isinstance(v, bytes) and v and v[0] & 1)  # 2/6 on, 3/7 off
    except OSError:
        return True  # no flag yet: Windows treats it as on


def _values(hive, path):
    try:
        with winreg.OpenKey(HK[hive], path) as k:
            return [winreg.EnumValue(k, i)[:2] for i in range(winreg.QueryInfoKey(k)[1])]
    except OSError:
        return []


def apps():
    """[{id, name, command, where, on, admin}]; id is 'hive|subkey|value name' and goes back into set_enabled."""
    out = []
    for hive, path, sub in SOURCES:
        for name, cmd in _values(hive, path):
            if name:
                out.append({"id": f"{hive}|{sub}|{name}", "name": name, "command": str(cmd),
                            "where": "You" if hive == "HKCU" else "All users", "on": _approved(hive, sub, name),
                            "admin": hive == "HKLM"})
    for hive, folder in _folders():
        try:
            files = sorted(f for f in folder.iterdir() if f.suffix.lower() in (".lnk", ".url", ".exe", ".bat", ".cmd"))
        except OSError:
            files = []
        for f in files:
            out.append({"id": f"{hive}|StartupFolder|{f.name}", "name": f.stem, "command": str(f),
                        "where": ("You" if hive == "HKCU" else "All users") + " · Startup folder",
                        "on": _approved(hive, "StartupFolder", f.name), "admin": hive == "HKLM"})
    for a in out:
        a["locked"] = any(w in (a["name"] + " " + a["command"]).lower() for w in LOCKED)
    out.sort(key=lambda a: a["name"].lower())
    return out


def set_enabled(id_, on, elevated=False):
    """Switch one entry on or off the way Task Manager does. All-users entries need elevated=True (admin task)."""
    try:
        hive, sub, name = id_.split("|", 2)
    except ValueError:
        return False
    if hive not in HK or sub not in ("Run", "Run32", "StartupFolder") or (hive == "HKLM" and not elevated):
        return False
    if not any(a["id"] == id_ and not a["locked"] for a in apps()):
        return False  # only entries that really exist, and never anti-cheat or Windows Security
    ft = int((time.time() + 11644473600) * 10_000_000)  # when it was switched off, as Windows records it
    data = struct.pack("<I", 2) + bytes(8) if on else struct.pack("<IQ", 3, ft)
    try:
        with winreg.CreateKeyEx(HK[hive], rf"{APPROVED}\{sub}", 0, winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE) as k:
            winreg.SetValueEx(k, name, 0, winreg.REG_BINARY, data)
            return winreg.QueryValueEx(k, name)[0] == data
    except OSError:
        return False


if __name__ == "__main__":
    for a in apps():
        print(("ON " if a["on"] else "off"), a["where"].ljust(28), a["name"], "|", a["command"][:70])
