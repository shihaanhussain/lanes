"""Offline delayed-startup decisions. All snapshots and elapsed seconds come from the caller."""
from dataclasses import dataclass, field
import ntpath
from pathlib import PureWindowsPath
import re

from workspace210_data import MAX_APPS, _exe_path, _text
from workspace220_data import _SHELL_SUFFIX

MAX_SECONDS = 3600

# Keep this importable without the Windows startup and process modules.
# The fixture checks the exclusions against startup.LOCKED and lanes' process rules.
_LOCKED = ("easy-anti-cheat", "easy_anti_cheat", "easyanticheat", "easy anti-cheat",
           "faceit", "battleye", "beservice", "eaanticheat", "eac_launcher", "riot",
           "vanguard", "vgtray", "vgc", "valorant", "securityhealth", "windows defender")
_PROTECTED = ("vgk", "vgm", "eac", "punkbuster", "mhyprot", "xigncode", "nprotect", "gameguard",
              "csrss", "dwm", "winlogon", "lsass", "services", "smss", "wininit", "system",
              "explorer", "svchost", "msmpeng", "lanes")
_HOSTS = {"cmd", "powershell", "powershell_ise", "pwsh", "cscript", "wscript", "mshta",
          "rundll32", "regsvr32", "msiexec", "schtasks", "conhost", "wt", "bash", "wsl"}


def candidate(row):
    """Return a path for local verification, never a command to execute."""
    if (type(row) is not dict or row.get("admin") is not False or row.get("locked") is not False
            or row.get("on") is not False or not _text(row.get("name"), 240)
            or not _text(row.get("command"), 261)):
        raise ValueError("Choose an unlocked current-user entry with Windows startup off.")
    name, raw, key = row["name"], row["command"], row.get("id")
    if key == f"HKCU|Run|{name}":
        if raw.startswith('"') and raw.endswith('"'):
            raw = raw[1:-1]
        elif " " in raw:
            raise ValueError("An executable with spaces must be quoted in Run.")
    else:
        leaf = PureWindowsPath(raw)
        if key != f"HKCU|StartupFolder|{leaf.name}" or name != leaf.stem:
            raise ValueError("Choose a current-user Run or Startup folder entry.")

    path = PureWindowsPath(_exe_path(raw))
    if (str(path) != raw or ntpath.isreserved(raw) or "%" in raw
            or any(len(part) > 240 or _SHELL_SUFFIX.search(part) for part in path.parts)):
        raise ValueError("Choose a single local executable without arguments.")
    description = (name + " " + raw).casefold()
    if (any(token in description for token in _LOCKED)
            or any(part.casefold().startswith(_PROTECTED) for part in (name, *path.parts))
            or path.parts[1].casefold() in {"windows", "winnt"} or path.stem.casefold() in _HOSTS):
        raise ValueError("This entry is protected or unsupported.")
    return raw


@dataclass(frozen=True)
class _Choice:
    key: str
    name: str
    delay: int
    command: str = field(repr=False)
    stamp: tuple = field(repr=False)

    @property
    def image(self):
        return ntpath.basename(self.command.strip('"')).casefold()


def _review(key, rows, selected, verified):
    if not isinstance(rows, (list, tuple)) or type(selected) is not dict or len(selected) > MAX_APPS:
        raise ValueError("Refresh the current startup entries and selection.")
    delay = selected.get(key)
    if type(delay) is not int or not 1 <= delay <= MAX_SECONDS:
        raise ValueError("Choose a delay from 1 to 3600 whole seconds.")
    matches = [row for row in rows if type(row) is dict and type(row.get("id")) is str
               and row["id"].casefold() == key.casefold()]
    if len(matches) != 1 or matches[0]["id"] != key:
        raise ValueError("The startup entry is missing or ambiguous.")
    row = matches[0]
    path = candidate(row)
    # Only a trusted local verifier can supply workspace210._checked_exe stamps.
    stamp = verified.get(path) if type(verified) is dict else None
    if not (type(stamp) is list and len(stamp) == 6
            and all(type(v) is int and 0 <= v < 2**32 for v in stamp[:3])
            and any(stamp[1:3]) and type(stamp[3]) is int and 0 < stamp[3] < 2**64
            and type(stamp[4]) is int and stamp[4].bit_length() <= 64
            and type(stamp[5]) is str and re.fullmatch("[0-9a-f]{64}", stamp[5])):
        raise ValueError("The local executable could not be verified.")
    return _Choice(key, row["name"], delay, row["command"], tuple(stamp))


def _running_names(running):
    if not isinstance(running, (dict, list, tuple, set, frozenset)):
        return None
    names = set()
    for item in running:
        if type(item) is not str or not ntpath.basename(item):
            return None
        names.add(ntpath.basename(item).casefold())
    return names


class DelaySchedule:
    """One in-memory schedule for one sign-in, owned by a single caller."""

    def __init__(self, rows, selected, verified):
        if type(selected) is not dict or len(selected) > MAX_APPS or not all(
                type(key) is str for key in selected):
            raise ValueError("Select up to eight startup entries by ID.")
        pending, names, files = [], set(), set()
        for key in selected:
            choice = _review(key, rows, selected, verified)
            if choice.image in names or choice.stamp[:3] in files:
                raise ValueError("Choose each application only once.")
            names.add(choice.image)
            files.add(choice.stamp[:3])
            pending.append(choice)
        self._pending = sorted(pending, key=lambda item: (item.delay, item.key))

    def preview(self, elapsed=0):
        """Relative times in whole seconds. Reading even an overdue item never consumes it."""
        if type(elapsed) is not int or elapsed < 0:
            raise ValueError("Supply whole seconds since sign-in.")
        return [dict(id=item.key, name=item.name, delay_s=item.delay,
                     remaining_s=max(0, item.delay - elapsed)) for item in self._pending]

    def take_due(self, elapsed, *, rows, selected, verified, running):
        """Consume each due item once, including skips. Recheck every snapshot at its deadline."""
        results = [row for row in self.preview(elapsed) if row["remaining_s"] == 0]
        if not results:
            return []
        names = _running_names(running)
        for item, result in zip(self._pending, results):
            try:
                current = _review(item.key, rows, selected, verified)
            except ValueError:
                current = None
            if current != item:
                result["state"] = "stale"
            elif names is None:
                result["state"] = "unavailable"
            elif item.image in names:
                result["state"] = "already_running"
            else:
                result["state"] = "due"
        del self._pending[:len(results)]
        return results
