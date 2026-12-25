"""Battery report, read-only: Windows' own battery report (powercfg /batteryreport, no admin needed) read into
numbers Lanes can show: capacity now against capacity when new, charge cycles, how capacity has changed week by week,
and how long a full charge lasts. A PC with no battery (a desktop) gets has=False and Lanes hides the card.

The report also holds the PC's name and the battery's serial number: Lanes never reads those out of it."""
import os, re, subprocess, tempfile, time

import psutil

NOWIN = 0x08000000
_CACHE = [0.0, None]
CACHE_S = 600


def _dur(s):
    """ISO 8601 duration (P2DT15H40M30S) in seconds; 0 when empty or odd."""
    m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:([\d.]+)S)?)?", (s or "").strip())
    if not m:
        return 0
    d, h, mi, se = m.groups()
    return int(d or 0) * 86400 + int(h or 0) * 3600 + int(mi or 0) * 60 + int(float(se or 0))


def _int(s):
    try:
        return int(float(s))
    except (TypeError, ValueError):
        return 0


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _kids(el):
    return {_local(k.tag): (k.text or "").strip() for k in el}


def parse(xml_text):
    """The parts of the report Lanes shows. Never the PC's name or a serial number."""
    import xml.etree.ElementTree as ET
    root = ET.fromstring(xml_text)
    find = lambda name: next((e for e in root.iter() if _local(e.tag) == name), None)
    bats = []
    b_el = find("Batteries")
    for b in (list(b_el) if b_el is not None else []):
        k = _kids(b)
        design, full = _int(k.get("DesignCapacity")), _int(k.get("FullChargeCapacity"))
        if not design and not full:
            continue
        name = " ".join(x for x in (k.get("Manufacturer"), k.get("Id")) if x).strip() or "Battery"
        bats.append({"name": name, "chemistry": k.get("Chemistry", ""), "design": design, "full": full,
                     "health": round(full / design * 100) if design else None, "cycles": _int(k.get("CycleCount")) or None})
    hist = []
    h_el = find("History")
    for e in (list(h_el) if h_el is not None else []):
        a = e.attrib
        design, full = _int(a.get("DesignCapacity")), _int(a.get("FullChargeCapacity"))
        if not design:
            continue
        hist.append({"start": a.get("LocalStartDate", "")[:10], "end": a.get("LocalEndDate", "")[:10],
                     "design": design, "full": full, "cycles": _int(a.get("CycleCount")) or None,
                     "on_battery": _dur(a.get("ActiveDcTime")), "est_full": _dur(a.get("EstimatedFullChargeActiveTime")),
                     "changed": a.get("BatteryChanged") == "1"})
    est = {}
    r_el = find("RuntimeEstimates")
    if r_el is not None:
        for part in r_el:
            k = _kids(part)
            est[_local(part.tag)] = _dur(k.get("ActiveRuntime"))
    role = find("PlatformRole")
    return {"batteries": bats, "history": hist, "runtime_full": est.get("FullChargeCapacity", 0),
            "runtime_new": est.get("DesignCapacity", 0), "role": (role.text or "").strip() if role is not None else ""}


def _run_report():
    fd, path = tempfile.mkstemp(prefix="lanes-battery-", suffix=".xml")
    os.close(fd)
    try:
        subprocess.run(["powercfg", "/batteryreport", "/xml", "/output", path], capture_output=True, timeout=60,
                       creationflags=NOWIN)
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def live():
    """Charge now. None when the PC has no battery."""
    try:
        b = psutil.sensors_battery()
    except Exception:
        return None
    if b is None:
        return None
    left = b.secsleft if isinstance(b.secsleft, int) and b.secsleft > 0 else None
    return {"pct": round(b.percent), "plugged": bool(b.power_plugged), "left": left}


def report(fresh=False):
    """{has, live, batteries, history, runtime_full, runtime_new, health, cycles}. Cached for 10 minutes."""
    now = live()
    if now is None:
        return {"has": False, "live": None}
    if fresh or not _CACHE[1] or time.time() - _CACHE[0] > CACHE_S:
        try:
            _CACHE[:] = [time.time(), parse(_run_report())]
        except Exception as e:
            return {"has": True, "live": now, "error": f"Windows didn't make its battery report ({e.__class__.__name__})."}
    r = _CACHE[1]
    design = sum(b["design"] for b in r["batteries"])
    full = sum(b["full"] for b in r["batteries"])
    cyc = [b["cycles"] for b in r["batteries"] if b["cycles"]]
    return {"has": True, "live": now, **r, "health": round(full / design * 100) if design else None,
            "cycles": max(cyc) if cyc else None, "read_at": _CACHE[0]}


if __name__ == "__main__":
    import json
    print(json.dumps(report(True), indent=1))
