"""Read-only local privacy review and fixed Windows Settings destinations."""

import ctypes as ct
from ctypes import wintypes as wt
import os
import winreg

import local_tools
import startup


# Identifiers are bridge arguments. The shell sees only these fixed URIs.
_PERMISSIONS = (
    ("camera", "Camera", "webcam"),
    ("microphone", "Microphone", "microphone"),
    ("location", "Location", "location"),
    ("contacts", "Contacts", "contacts"),
    ("calendar", "Calendar", "calendar"),
    ("app-diagnostics", "App diagnostics", "appdiagnostics"),
)
_SETTINGS = {
    **{key: "ms-settings:privacy-" + page for key, _, page in _PERMISSIONS},
    "general": "ms-settings:privacy-general",
    "diagnostics": "ms-settings:privacy-feedback",
    "startup": "ms-settings:startupapps",
}
_SOURCE_LIMIT = 64


def _open_startup_key(hive, path):
    # SOURCES includes an explicit WOW6432Node path. Interpret both paths
    # from the native view even when Lanes is a 32-bit process.
    access = winreg.KEY_QUERY_VALUE
    if hive == winreg.HKEY_LOCAL_MACHINE:
        access |= winreg.KEY_WOW64_64KEY
    return winreg.OpenKey(hive, path, 0, access)


def _startup_name(key, index):
    # EnumValue allocates according to the largest payload in the whole key.
    # Request the name alone, then read just a bounded command by name.
    enum = ct.WinDLL("advapi32").RegEnumValueW
    enum.argtypes = [wt.HKEY, wt.DWORD, wt.LPWSTR, wt.LPDWORD, wt.LPVOID,
                     wt.LPDWORD, wt.LPVOID, wt.LPDWORD]
    enum.restype = wt.LONG
    name = ct.create_unicode_buffer(16384)
    length = wt.DWORD(len(name))
    error = enum(int(key), index, name, ct.byref(length), None, None, None, None)
    if error:
        raise ct.WinError(error)
    return name.value


def _startup_state(hive, approval, name):
    try:
        with _open_startup_key(hive, startup.APPROVED + "\\" + approval) as key:
            value, kind = local_tools._registry_value(key, name, 12)
    except FileNotFoundError:
        return "Enabled"
    except OSError:
        return "Unknown"
    if kind == winreg.REG_BINARY and isinstance(value, bytes) and len(value) == 12:
        state = int.from_bytes(value[:4], "little")
        if state in (2, 6):
            return "Enabled"
        if state in (3, 7):
            return "Disabled"
    return "Unknown"


def _startup_review():
    """Review the local Run keys used by the existing Startup apps tool."""
    rows = []
    incomplete = False
    for scope, path, approval in startup.SOURCES:
        hive = startup.HK[scope]
        try:
            handle = _open_startup_key(hive, path)
        except FileNotFoundError:
            continue
        except OSError:
            incomplete = True
            continue
        source = "Current user" if scope == "HKCU" else "All users"
        if approval == "Run32":
            source = "All users (32-bit)"
        try:
            with handle as key:
                count = winreg.QueryInfoKey(key)[1]
                incomplete |= count > _SOURCE_LIMIT
                for index in range(min(count, _SOURCE_LIMIT)):
                    try:
                        name = _startup_name(key, index)
                        if not name:
                            continue
                        raw, kind = local_tools._registry_value(key, name, 4096)
                        if kind not in (winreg.REG_SZ, winreg.REG_EXPAND_SZ):
                            incomplete = True
                            continue
                        command = raw.decode("utf-16-le").removesuffix("\0")
                        if not command.strip() or "\0" in command:
                            incomplete = True
                            continue
                    except (OSError, UnicodeError):
                        incomplete = True
                        continue
                    rows.append({"name": name, "source": source,
                                 "state": _startup_state(hive, approval, name)})
        except OSError:
            incomplete = True
    rows.sort(key=lambda row: (row["name"].casefold(), row["source"]))
    return {"entries": rows, "incomplete": incomplete}


def snapshot():
    consent = local_tools.privacy_report()
    return {
        "permissions": [{"key": key, "label": label, "state": consent[label]}
                        for key, label, _ in _PERMISSIONS],
        "startup": _startup_review(),
    }


def open_settings(section):
    if type(section) is not str or len(section) > 20 or section not in _SETTINGS:
        raise ValueError("Choose a Privacy Dashboard settings page.")
    try:
        os.startfile(_SETTINGS[section])
    except OSError:
        return False
    return True
