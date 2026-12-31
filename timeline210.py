"""Read and compare local Timeline evidence only after a user request."""
import json
import os
import stat
from fractions import Fraction
import sqlite3
import threading
import time
import unicodedata
from collections import defaultdict
from contextlib import ExitStack, closing
from pathlib import PureWindowsPath

import file_power
import store
import system_tools

DAY = 86400
PERIODS = {"7d": 7, "30d": 30}
EVENT_LIMIT = 200
SESSION_LIMIT = 1000
RECORD_LIMIT = 65536
SOURCES = ("boot", "apps", "updates", "settings")
_READ = threading.Lock()
POWER_NAMES = {
    "381b4222-f694-41f0-9685-ff5bb260df2e": "Balanced",
    "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c": "High performance",
    "a1841308-3541-4fab-bc81-f71556f20b4a": "Power saver",
}

SCRIPT = r"""
function Read-Events($kind, $log, $provider, [int[]]$ids) {
    $oldest = $null
    try {
        $channel = Get-WinEvent -ListLog $log -ErrorAction Stop
        if ($channel.RecordCount -gt 0) {
            $first = Get-WinEvent -LogName $log -Oldest -MaxEvents 1 -ErrorAction Stop
            $oldest = ([DateTimeOffset]$first.TimeCreated).ToUnixTimeSeconds()
        }
        try {
            $events = @(Get-WinEvent -FilterHashtable @{
                LogName=$log; ProviderName=$provider; Id=$ids; StartTime=$since
            } -MaxEvents __LIMIT__ -ErrorAction Stop)
        } catch {
            if ($_.FullyQualifiedErrorId -notlike 'NoMatchingEventsFound,*') { throw }
            $events = @()
        }
    } catch { return @{ status = 'unavailable'; rows = @() } }
    $rows = foreach ($e in $events) {
        try {
            $t = ([DateTimeOffset]$e.TimeCreated).ToUnixTimeSeconds()
            if ($kind -eq 'apps') {
                $p = $e.Properties
                if ($p.Count -lt 4) { @{ invalid=$true }; continue }
                $code = [string]$p[3].Value
                if ($code -notmatch '^[0-9]{1,10}$') { @{ invalid=$true }; continue }
                if ([uint32]$code -ne 0) { continue }
                $name = [string]$p[0].Value
                @{ record=$e.RecordId; t=$t; id=$e.Id; name=$name.Substring(0,[Math]::Min($name.Length,180)) }
                continue
            }
            $fields = @{}
            foreach ($d in ([xml]$e.ToXml()).Event.EventData.Data) {
                if ($d.Name -in @('BootStartTime','BootTime','updateTitle','OldSchemeGuid','NewSchemeGuid')) {
                    $value = [string]$d.'#text'
                    $fields[$d.Name] = $value.Substring(0,[Math]::Min($value.Length,180))
                }
            }
            switch ($kind) {
                'boot' {
                    if ($fields.BootStartTime -notmatch '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,7})?(?:Z|[+-][0-9]{2}:[0-9]{2})$' -or
                        $fields.BootTime -notmatch '^[0-9]{1,7}$') { throw 'Invalid boot measurement' }
                    $start = [DateTimeOffset]::Parse($fields.BootStartTime,[Globalization.CultureInfo]::InvariantCulture)
                    @{ t=$start.ToUnixTimeSeconds(); ms=[int64]$fields.BootTime }
                }
                'updates' { @{ record=$e.RecordId; t=$t; name=$fields.updateTitle } }
                'settings' {
                    $old = [guid]::Parse($fields.OldSchemeGuid)
                    $new = [guid]::Parse($fields.NewSchemeGuid)
                    if ($old -ne $new) { @{ record=$e.RecordId; t=$t; old=$old.ToString(); new=$new.ToString() } }
                }
            }
        } catch { @{ invalid=$true } }
    }
    @{ status='read'; disabled=($channel.IsEnabled -eq $false); oldest=$oldest; capped=($events.Count -eq __LIMIT__); rows=@($rows | Where-Object { $null -ne $_ }) }
}
$since = [DateTimeOffset]::FromUnixTimeSeconds(__SINCE__).LocalDateTime
@{
    boot = Read-Events 'boot' 'Microsoft-Windows-Diagnostics-Performance/Operational' 'Microsoft-Windows-Diagnostics-Performance' @(100)
    apps = Read-Events 'apps' 'Application' 'MsiInstaller' @(1033,1034)
    updates = Read-Events 'updates' 'System' 'Microsoft-Windows-WindowsUpdateClient' @(19)
    settings = Read-Events 'settings' 'System' 'Microsoft-Windows-UserModePowerService' @(12)
} | ConvertTo-Json -Depth 5 -Compress
"""


def _windows(since):
    script = SCRIPT.replace("__SINCE__", str(since)).replace("__LIMIT__", str(EVENT_LIMIT + 1))
    try:
        result = system_tools.ps(script, timeout=18)
    except (OSError, RuntimeError, ValueError):
        return {}
    return result if isinstance(result, dict) else {}


def _pin(stack, path, share):
    # Keep the checked entry in place through SQLite close. Never follow links.
    stream = stack.enter_context(file_power._file_stream(
        path, file_power._READ, share, file_power._OPEN_EXISTING, "rb"))
    info = os.fstat(stream.fileno())
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or store._recovery_reparse(path.lstat())):
        raise ValueError("Invalid history file")


def _history_uri(stack, path):
    for folder in reversed(path.parents):
        if folder != folder.parent:
            stack.enter_context(file_power._pin_folder(folder))
    wal = path.with_name(path.name + "-wal")
    shm = path.with_name(path.name + "-shm")
    journal = path.with_name(path.name + "-journal")
    try:
        wal.lstat()
    except FileNotFoundError:
        # A read-only WAL connection can still create sidecars. Only use
        # immutable mode while Windows excludes writers, with no pending log.
        _pin(stack, path, 1)
        for sidecar in (wal, journal):
            try:
                sidecar.lstat()
            except FileNotFoundError:
                continue
            raise ValueError("History is changing")
        return path.as_uri() + "?mode=ro&immutable=1"
    # A live DB must include committed WAL frames. Pin both existing sidecars
    # so SQLite cannot create replacements if the writer closes mid-read.
    for entry in (path, wal, shm):
        _pin(stack, entry, 3)
    return path.as_uri() + "?mode=ro"


def _sessions(since, now):
    """Bound each read separately so one bad row cannot suppress usable history."""
    try:
        path = store.DB.absolute()
        try:
            path.lstat()
        except FileNotFoundError:
            return [], {"status": "empty"}
        with ExitStack() as stack:
            uri = _history_uri(stack, path)
            con = stack.enter_context(closing(sqlite3.connect(uri, uri=True, timeout=2)))
            con.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, RECORD_LIMIT)
            con.execute("PRAGMA trusted_schema=OFF")
            con.text_factory = bytes
            deadline = time.monotonic() + 3
            con.set_progress_handler(lambda: time.monotonic() >= deadline, 1000)
            con.execute("BEGIN")
            if con.execute("SELECT type FROM sqlite_schema WHERE name='sessions'").fetchone() != (b"table",):
                raise ValueError("Expected a session history table")
            ids = con.execute(
                """SELECT id, start FROM sessions WHERE start BETWEEN ? AND ?
                   ORDER BY start DESC, id DESC LIMIT ?""",
                (since, now, SESSION_LIMIT + 1),
            ).fetchall()
            rows = []
            for key, start in ids[:SESSION_LIMIT]:
                if time.monotonic() >= deadline:
                    raise TimeoutError
                try:
                    result = con.execute("SELECT data FROM sessions WHERE id=?", (key,)).fetchone()
                    data = result[0] if result else None
                except sqlite3.DataError:
                    data = None
                rows.append((start, data))
    except (OSError, sqlite3.Error, ValueError):
        return [], {"status": "unavailable"}
    return rows, {"status": "read", "capped": len(ids) > SESSION_LIMIT}


def _number(value, low, high):
    return type(value) in (int, float) and low <= value <= high


def _label(value, fallback):
    if not isinstance(value, str):
        return fallback
    value = "".join(c for c in value[:180] if unicodedata.category(c)[0] != "C").strip()
    return value or fallback


def _changes(kind, row):
    if kind == "apps" and row.get("id") in (1033, 1034):
        action = "Installed" if row["id"] == 1033 else "Removed"
        return action + " · " + _label(row.get("name"), "Unnamed MSI app")
    if kind == "updates":
        return "Installed · " + _label(row.get("name"), "Unnamed Windows update")
    if kind == "settings":
        old, new = row.get("old"), row.get("new")
        if all(isinstance(v, str) and len(v) == 36 for v in (old, new)) and old != new:
            before, after = (POWER_NAMES.get(v, "Custom power plan") for v in (old, new))
            return f"{before} → {after}" if before != after else "Changed between custom power plans"
    return None


def _event_rows(raw, since, now):
    coverage, changes, boots = {}, [], []
    for kind in SOURCES:
        source = raw.get(kind)
        if not isinstance(source, dict) or source.get("status") != "read" or not isinstance(source.get("rows"), list):
            coverage[kind] = {"status": "unavailable"}
            continue
        oldest, rows = source.get("oldest"), source["rows"]
        coverage[kind] = info = {
            "status": "read",
            "disabled": source.get("disabled") is True,
            "oldest": oldest if _number(oldest, 0, now) else None,
            "capped": source.get("capped") is True or len(rows) > EVENT_LIMIT,
            "count": 0,
            "skipped": 0,
        }
        seen = set()
        for row in rows[:EVENT_LIMIT]:
            if not isinstance(row, dict) or not _number(row.get("t"), 0, now):
                info["skipped"] += 1
                continue
            t = row["t"]
            if t < since:
                continue
            value = row.get("ms") if kind == "boot" else _changes(kind, row)
            if (kind == "boot" and not _number(value, 1, 3600000)) or value is None:
                info["skipped"] += 1
                continue
            # A label may hide distinct plan IDs or truncated app names.
            identity = row.get("record")
            if type(identity) is not int:
                identity = json.dumps(row, sort_keys=True)
            if identity in seen:
                continue
            seen.add(identity)
            info["count"] += 1
            if kind == "boot":
                boots.append((t, Fraction(value) / 1000))
            else:
                changes.append({"kind": kind, "t": t, "label": value})
    changes.sort(key=lambda x: (-x["t"], x["kind"], x["label"]))
    return coverage, changes, boots


def _unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate session field")
        result[key] = value
    return result


def _games(rows, seconds_of, info):
    groups = defaultdict(list)
    info.update(count=0, skipped=0, unmeasured=0)
    for t, data in rows:
        try:
            if isinstance(data, bytes):
                data = data.decode("utf-8")
            row = json.loads(data, object_pairs_hook=_unique_fields)
        except (TypeError, ValueError, RecursionError):
            info["skipped"] += 1
            continue
        if not isinstance(row, dict) or not _number(t, 0, 4102444800):
            info["skipped"] += 1
            continue
        fp = row.get("fps")
        if fp is None:
            info["unmeasured"] += 1
            continue
        if not isinstance(fp, dict) or type(fp.get("frames")) is not int or not _number(fp["frames"], 1, 100000000):
            info["skipped"] += 1
            continue
        game, mode = fp.get("game"), row.get("profile")
        if not isinstance(game, str) or not 1 <= len(game) <= 260:
            info["skipped"] += 1
            continue
        if not isinstance(mode, str) or not 1 <= len(mode) <= 180:
            info["skipped"] += 1
            continue
        seconds = seconds_of(fp)
        if not _number(seconds, 30, 7 * DAY):
            info["skipped"] += 1
            continue
        path = PureWindowsPath(game)
        if not path.name.strip() or not mode.strip():
            info["skipped"] += 1
            continue
        name = _label(path.name, "Unnamed game")
        duration = Fraction(str(seconds))
        ms = fp.get("duration_ms")
        if _number(ms, 1, 7 * DAY * 1000) and seconds == ms / 1000:
            duration = Fraction(str(ms)) / 1000
        rate = fp["frames"] / duration
        groups[(path, mode)].append((t, rate, name, _label(mode, "Unnamed mode")))
        info["count"] += 1
    return groups


def _compare(boots, games):
    comparisons = []
    for samples in [boots, *games.values()]:
        # An ambiguous duplicate timestamp cannot establish a before/after order.
        ordered = sorted(set(samples), key=lambda sample: sample[0])
        counts = defaultdict(int)
        for sample in ordered:
            counts[sample[0]] += 1
        for before, after in zip(ordered, ordered[1:]):
            a, b = before[1], after[1]
            if counts[before[0]] != 1 or counts[after[0]] != 1:
                continue
            boot = len(after) == 2
            worse = b - a if boot else a - b
            if worse >= 5 and worse * 100 >= a * (20 if boot else 15):
                comparisons.append(dict(kind="boot" if boot else "fps", baseline=before[0], t=after[0],
                                        before=round(float(a), 1), after=round(float(b), 1),
                                        label="Windows startup" if boot else after[2] + " · " + after[3]))
    return sorted(comparisons, key=lambda x: (-x["t"], x["kind"], x["label"]))


def report(period, consent, seconds_of):
    if not isinstance(period, str) or len(period) > 3 or period not in PERIODS:
        return {"error": "Choose a listed Timeline period."}
    if consent is not True:
        return {"error": "Choose Read local history to run Timeline."}
    if not _READ.acquire(blocking=False):
        return {"error": "Timeline is already reading local history. Try again shortly."}
    try:
        now = int(time.time())
        since = now - PERIODS[period] * DAY
        coverage, changes, boots = _event_rows(_windows(since), since, now)
        rows, coverage["fps"] = _sessions(since, now)
        games = _games(rows, seconds_of, coverage["fps"])
        comparisons = _compare(boots, games)
        return {"since": since, "until": now, "coverage": coverage, "changes": changes,
                "comparisons": comparisons[:100], "comparisonCount": len(comparisons)}
    finally:
        _READ.release()
