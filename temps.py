"""Temperature history: what the PC's own sensors said, once a minute, for the last 7 days.

The readings are the ones Lanes already takes (hw.py): the graphics card's temperature and load from its driver,
the CPU's load from Windows, whether Windows held the CPU below full speed (heat or power) and, where the PC's
firmware reports one, a thermal-zone temperature. A CPU core temperature needs a kernel driver, which Lanes never
installs, so it isn't shown. The history is kept in HOME/temps.json while Lanes runs. Nothing here changes anything."""
import json, os, threading, time

import psutil

import hw, store

STEP = 60                 # seconds between readings
KEEP = 7 * 86400          # how far back the history goes
SAVE_EVERY = 600          # written to disk every 10 minutes (and when Lanes quits)
HOT_GPU = hw.GPU_HOT_C
FILE = store.HOME / "temps.json"
_LOCK = threading.Lock()
_PTS = []                 # [t, cpu %, gpu °C, gpu %, cpu limit %, zone °C]; None where the PC has no such reading
_STATE = {"started": False, "saved": 0.0, "loaded": False}


def _load():
    if _STATE["loaded"]:
        return
    _STATE["loaded"] = True
    try:
        pts = json.loads(FILE.read_text(encoding="utf-8"))
        cut = time.time() - KEEP
        _PTS[:] = [p for p in pts if isinstance(p, list) and len(p) == 6 and p[0] >= cut]
    except (OSError, ValueError):
        pass


def sample():
    """One reading now."""
    g = hw.gpu() or {}
    h = hw.heat(g)
    return [round(time.time()), round(psutil.cpu_percent(None)), g.get("temp"), g.get("load"), h.get("cpu_limit"),
            h.get("zone_temp")]


def add(p):
    with _LOCK:
        _load()
        _PTS.append(p)
        cut = p[0] - KEEP
        while _PTS and _PTS[0][0] < cut:
            _PTS.pop(0)


def save():
    with _LOCK:
        if not _STATE["loaded"]:
            return
        data = json.dumps(_PTS, separators=(",", ":"))
    try:
        FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = FILE.with_suffix(".new")
        tmp.write_text(data, encoding="utf-8")
        os.replace(tmp, FILE)
        _STATE["saved"] = time.time()
    except OSError:
        pass


def start():
    """Take a reading every minute for as long as Lanes runs. Safe to call more than once."""
    if _STATE["started"]:
        return
    _STATE["started"] = True
    psutil.cpu_percent(None)  # the first call only starts the count

    def loop():
        time.sleep(5)
        while True:
            try:
                add(sample())
                if time.time() - _STATE["saved"] > SAVE_EVERY:
                    save()
            except Exception:
                pass
            time.sleep(STEP)
    threading.Thread(target=loop, daemon=True, name="temps").start()


def _avg(xs):
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 1) if xs else None


def history(hours=24, now=None, max_points=360):
    """The last `hours` of readings, averaged into at most max_points buckets, with the peaks of the whole window.
    {"points": [[t, cpu, gpu_t, gpu_load, cpu_limit, zone]], "has": {...}, "now": point, "peak_gpu": [°C, t],
     "hot_min": minutes the GPU was at or over HOT_GPU, "held_min": minutes Windows held the CPU back, "span": s}"""
    now = now or time.time()
    with _LOCK:
        _load()
        pts = [p for p in _PTS if p[0] >= now - hours * 3600]
    has = {k: any(p[i] is not None for p in pts) for k, i in (("gpu", 2), ("load", 3), ("limit", 4), ("zone", 5))}
    if not pts:
        return {"points": [], "has": has, "now": None, "peak_gpu": None, "hot_min": 0, "held_min": 0, "span": 0,
                "step": STEP, "hot": HOT_GPU}
    size = max(1, -(-len(pts) // max_points))
    out = []
    for i in range(0, len(pts), size):
        b = pts[i:i + size]
        out.append([b[-1][0], _avg(p[1] for p in b), max((p[2] for p in b if p[2] is not None), default=None),
                    _avg(p[3] for p in b), min((p[4] for p in b if p[4] is not None), default=None),
                    max((p[5] for p in b if p[5] is not None), default=None)])
    gpus = [(p[2], p[0]) for p in pts if p[2] is not None]
    peak = max(gpus) if gpus else None
    mins = STEP / 60
    return {"points": out, "has": has, "now": pts[-1], "peak_gpu": list(peak) if peak else None,
            "hot_min": round(sum(1 for p in pts if p[2] is not None and p[2] >= HOT_GPU) * mins),
            "held_min": round(sum(1 for p in pts if p[4] is not None and p[4] < hw.CPU_LIMIT_PCT) * mins),
            "span": pts[-1][0] - pts[0][0], "step": STEP, "hot": HOT_GPU, "gpu_name": (hw.gpu() or {}).get("name")}
