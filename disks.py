"""Drive health, read-only: each physical drive's health as Windows judges it, plus its reliability readings
(temperature, wear, power-on hours, errors) where Windows shares them.

The health and drive list come from Get-PhysicalDisk, which any user may read. The reliability readings
(Get-StorageReliabilityCounter) need admin: Lanes asks its admin task for them (one read-only request), and keeps
the last reading of each drive with a short daily history, so wear can be shown over time."""
import json, subprocess, time

import store

NOWIN = 0x08000000
PS_LIST = ("$ErrorActionPreference='SilentlyContinue';"
           "$p=@{};Get-Partition|?{$_.DriveLetter}|%{$p[[string]$_.DiskNumber]+=@([string]$_.DriveLetter+':')};"
           "@(Get-PhysicalDisk|%{[pscustomobject]@{id=[string]$_.DeviceId;name=$_.FriendlyName;media=[string]$_.MediaType;"
           "bus=[string]$_.BusType;health=[string]$_.HealthStatus;status=@($_.OperationalStatus|%{[string]$_});size=$_.Size;"
           "identity=([string]$_.UniqueId+'|'+[string]$_.SerialNumber);"
           "firmware=$_.FirmwareVersion;letters=@($p[[string]$_.DeviceId])}})|ConvertTo-Json -Depth 3 -Compress")
PS_COUNTERS = ("$ErrorActionPreference='SilentlyContinue';"
               "@(Get-PhysicalDisk|%{$r=$_|Get-StorageReliabilityCounter;if($r){[pscustomobject]@{id=[string]$_.DeviceId;"
               "temp=$r.Temperature;temp_max=$r.TemperatureMax;wear=$r.Wear;hours=$r.PowerOnHours;"
               "read_err=$r.ReadErrorsUncorrected;write_err=$r.WriteErrorsUncorrected;starts=$r.StartStopCycleCount;"
               "read_lat=$r.ReadLatencyMax;write_lat=$r.WriteLatencyMax}}})|ConvertTo-Json -Compress")
HIST_MAX = 120  # daily points per drive
ALERT_INTERVAL = 30 * 60
ALERT_RETRY = 60
SEVERITY = {"Healthy": 0, "Warning": 1, "Unhealthy": 2}


class HealthAlerts:
    """Remember warnings sent during this run, based on current Windows health only."""

    def __init__(self):
        self._sent = {}

    def observe(self, drives, send):
        readings = {}
        present = set()
        for drive in drives:
            if not isinstance(drive, dict):
                continue
            disk_id = drive.get("id")
            if not isinstance(disk_id, str) or not 1 <= len(disk_id) <= 20 or not (disk_id.isascii() and disk_id.isdecimal()):
                continue
            present.add(disk_id)
            health = drive.get("health")
            if not isinstance(health, str) or health not in SEVERITY:
                continue
            if disk_id not in readings or SEVERITY[health] > SEVERITY[readings[disk_id][1]]:
                # DeviceId can be reused when replacing a drive. Fall back to model data if necessary.
                identity = drive.get("_identity")
                if identity is None:
                    identity = tuple(str(drive.get(k)) for k in ("name", "media", "bus", "size"))
                readings[disk_id] = (identity, health)

        # A missing slot breaks continuity when Windows gave us model data only.
        # Unknown health still means the device is present.
        for key in list(self._sent):
            if isinstance(key[1], tuple) and key[0] not in present:
                del self._sent[key]
        pending = {}
        for disk_id, (identity, health) in readings.items():
            key = (disk_id, identity)
            if health == "Healthy":
                self._sent.pop(key, None)
            elif key not in self._sent or SEVERITY[health] > SEVERITY[self._sent[key]]:
                pending[key] = health
        if not pending:
            return True
        critical = sum(health == "Unhealthy" for health in pending.values())
        warning = len(pending) - critical
        parts = []
        if critical:
            parts.append(f"Drive failures reported by Windows: {critical}. Back up those drives now.")
        if warning:
            parts.append(f"New drive warnings from Windows: {warning}.")
        if send(" ".join(parts) + " See Clean > Drive health."):
            self._sent.update(pending)
            return True
        return False


def start_probe(script=PS_LIST):
    """Dispatch only. The caller may serialize launch with a settings change."""
    return subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, creationflags=NOWIN)


def _ps(script, timeout=40, process=None):
    with process if process is not None else start_probe(script) as child:
        try:
            output, _ = child.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            child.kill()
            child.communicate()
            raise
        if child.returncode:
            raise OSError("Windows drive query failed")
    out = (output or "").strip()
    if not out:
        return []
    v = json.loads(out)
    return v if isinstance(v, list) else [v]


def drives(process=None):
    """Physical drives with Windows' health verdict and their drive letters. Any user can read this."""
    out = []
    rows = _ps(PS_LIST) if process is None else _ps(PS_LIST, process=process)
    for d in rows:
        if not isinstance(d, dict):
            continue

        def text(key):
            return d[key].strip() if isinstance(d.get(key), str) else ""

        def strings(key):
            return [s for s in d[key] if isinstance(s, str) and s] if isinstance(d.get(key), list) else []

        letters = {s for s in strings("letters") if len(s) == 2
                   and s[0] in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz" and s[1] == ":"}
        # Keep only a process-local fingerprint. Never send serial numbers to the page or store.
        identity = text("identity")
        out.append({"id": str(d.get("id")), "name": text("name") or "Drive", "media": text("media"),
                    "bus": text("bus"), "health": text("health") or "Unknown",
                    "status": strings("status"), "size": _num(d.get("size")) or 0,
                    "_identity": hash(identity) if identity and identity != "|" else None,
                    "firmware": text("firmware"), "letters": sorted(letters)})
    out.sort(key=lambda d: (d["letters"][0] if d["letters"] else "~", d["id"]))
    return out


def counters_here():
    """Reliability readings, read in this process: only works with admin rights. {id: {...}}"""
    return {str(c["id"]): {k: v for k, v in c.items() if k != "id"} for c in _ps(PS_COUNTERS) if c.get("id") is not None}


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def clean_counters(raw):
    """Only numbers, only the readings Lanes knows. The admin result file is user-writable, so nothing else passes."""
    keys = ("temp", "temp_max", "wear", "hours", "read_err", "write_err", "starts", "read_lat", "write_lat")
    out = {}
    for i, c in (raw or {}).items():
        if isinstance(c, dict) and str(i).isdigit():
            out[str(i)] = {k: _num(c.get(k)) for k in keys}
    return out


def remember(counters, now=None):
    """Keep the latest reading and one point a day per drive (wear, hours, temperature)."""
    now = now or time.time()
    last = store.get("disk_last") or {}
    hist = store.get("disk_hist") or {}
    for i, c in counters.items():
        last[i] = {**c, "t": now}
        h = hist.get(i) or []
        point = [round(now), c.get("wear"), c.get("hours"), c.get("temp")]
        if h and time.localtime(now)[:3] == time.localtime(h[-1][0])[:3]:
            h[-1] = point
        else:
            h.append(point)
        hist[i] = h[-HIST_MAX:]
    store.put("disk_last", last)
    store.put("disk_hist", hist)


def judge(d, c):
    """(level, notes): level "good" | "watch" | "bad"; notes are short plain reasons."""
    notes, level = [], "good"

    def worse(lv):
        nonlocal level
        order = {"good": 0, "watch": 1, "bad": 2}
        if order[lv] > order[level]:
            level = lv
    h = (d.get("health") or "").lower()
    if h == "unhealthy":
        worse("bad"); notes.append("Windows says this drive is failing. Back up what's on it now.")
    elif h == "warning":
        worse("watch"); notes.append("Windows flags a problem with this drive. Back up what matters.")
    bad_status = [s for s in d.get("status") or [] if s.lower() not in ("ok", "online")]
    if bad_status:
        worse("watch"); notes.append("Windows reports: " + ", ".join(bad_status) + ".")
    c = c or {}
    w = c.get("wear")
    if w is not None and d.get("media") == "SSD":
        if w >= 90:
            worse("bad"); notes.append(f"{100 - w}% of its write life is left. Plan to replace it.")
        elif w >= 70:
            worse("watch"); notes.append(f"{100 - w}% of its write life is left.")
    t, hot = c.get("temp"), (55 if d.get("media") == "HDD" else 70)
    if t and t >= hot:
        worse("watch"); notes.append(f"Running hot at {t} °C. Check airflow around it.")
    errs = (c.get("read_err") or 0) + (c.get("write_err") or 0)
    if errs:
        worse("bad" if errs > 10 else "watch"); notes.append(f"{errs} read or write errors it couldn't fix.")
    return level, notes


def report(counters=None, stamp=None):
    """Everything the page shows: [{drive..., c: readings or None, read_at, level, notes, hist}]."""
    last = store.get("disk_last") or {}
    hist = store.get("disk_hist") or {}
    out = []
    for d in drives():
        d.pop("_identity", None)
        c = (counters or {}).get(d["id"])
        at = stamp if c else None
        if c is None and d["id"] in last:
            c = {k: v for k, v in last[d["id"]].items() if k != "t"}
            at = last[d["id"]].get("t")
        level, notes = judge(d, c)
        out.append({**d, "c": c, "read_at": at, "level": level, "notes": notes, "hist": hist.get(d["id"], [])})
    return out


if __name__ == "__main__":
    print(json.dumps(drives(), indent=1))
    try:
        print(counters_here())
    except Exception as e:
        print("counters:", e)
