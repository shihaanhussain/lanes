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
           "firmware=$_.FirmwareVersion;letters=@($p[[string]$_.DeviceId])}})|ConvertTo-Json -Depth 3 -Compress")
PS_COUNTERS = ("$ErrorActionPreference='SilentlyContinue';"
               "@(Get-PhysicalDisk|%{$r=$_|Get-StorageReliabilityCounter;if($r){[pscustomobject]@{id=[string]$_.DeviceId;"
               "temp=$r.Temperature;temp_max=$r.TemperatureMax;wear=$r.Wear;hours=$r.PowerOnHours;"
               "read_err=$r.ReadErrorsUncorrected;write_err=$r.WriteErrorsUncorrected;starts=$r.StartStopCycleCount;"
               "read_lat=$r.ReadLatencyMax;write_lat=$r.WriteLatencyMax}}})|ConvertTo-Json -Compress")
HIST_MAX = 120  # daily points per drive


def _ps(script, timeout=40):
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True,
                       text=True, timeout=timeout, creationflags=NOWIN)
    out = (r.stdout or "").strip()
    if not out:
        return []
    v = json.loads(out)
    return v if isinstance(v, list) else [v]


def drives():
    """Physical drives with Windows' health verdict and their drive letters. Any user can read this."""
    out = []
    for d in _ps(PS_LIST):
        out.append({"id": str(d.get("id")), "name": (d.get("name") or "Drive").strip(), "media": d.get("media") or "",
                    "bus": d.get("bus") or "", "health": d.get("health") or "Unknown",
                    "status": [s for s in (d.get("status") or []) if s], "size": d.get("size") or 0,
                    "firmware": (d.get("firmware") or "").strip(), "letters": sorted(set(d.get("letters") or []))})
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
