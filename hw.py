"""Hardware readings for any PC, from Windows itself (no driver, no admin):

  gpus()   every graphics card Windows knows: name, maker, driver version, VRAM (from the display-adapter registry)
  gpu()    load and VRAM in use for the main card, any brand, from the same counters Task Manager uses;
           NVIDIA cards add temperature and throttle reasons through nvml.dll (gpu.py)
  heat()   the overheating picture: GPU temperature and whether it is slowing itself down, and whether Windows
           is holding the CPU below full speed (Processor Information "% Performance Limit": heat or power)
"""
import psutil
import ctypes, threading, time, urllib.parse, winreg
from ctypes import wintypes

_pdh = ctypes.WinDLL("pdh")
PDH_FMT_DOUBLE, PDH_MORE_DATA = 0x200, 0x800007D2
CLASS = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
VENDORS = {0x10DE: "NVIDIA", 0x1002: "AMD", 0x8086: "Intel"}
GPU_HOT_C = 83      # where most cards start lowering clocks to protect themselves
CPU_LIMIT_PCT = 90  # Windows reports the CPU held under 90% of its normal top speed


_cpu, _cpu_lock = {"t": 0.0, "times": None, "pct": 0.0}, threading.Lock()


def cpu():
    """How busy the processor was since the last look, in percent, right from any thread. psutil.cpu_percent(None) keeps its
    last sample per thread, and the page asks from a new one each time, so it answered 0."""
    with _cpu_lock:
        now = time.monotonic()
        if _cpu["times"] is None or now - _cpu["t"] >= 0.3:
            new, old = psutil.cpu_times(), _cpu["times"]
            if old is not None:
                total = sum(new) - sum(old)
                if total > 0:
                    _cpu["pct"] = round(min(100.0, max(0.0, 100 * (1 - (new.idle - old.idle) / total))), 1)
            _cpu.update(t=now, times=new)
        return _cpu["pct"]


class _Val(ctypes.Structure):
    _fields_ = [("status", wintypes.DWORD), ("value", ctypes.c_double)]


class _Item(ctypes.Structure):
    _fields_ = [("name", wintypes.LPWSTR), ("v", _Val)]


class _Counters:
    """One PDH query sampled at most once a second; rates (utilisation) need two samples, so the first read is empty."""
    PATHS = {"engine": r"\GPU Engine(*)\Utilization Percentage",
             "vram": r"\GPU Adapter Memory(*)\Dedicated Usage",
             "pvram": r"\GPU Process Memory(*)\Dedicated Usage",
             "cpu_limit": r"\Processor Information(_Total)\% Performance Limit",
             "zone": r"\Thermal Zone Information(*)\High Precision Temperature"}

    def __init__(self):
        self.lock, self.last, self.data = threading.Lock(), float("-inf"), {}
        self.q, self.c = wintypes.HANDLE(), {}
        if _pdh.PdhOpenQueryW(None, 0, ctypes.byref(self.q)):
            raise OSError("PDH query failed")
        for key, path in self.PATHS.items():
            h = wintypes.HANDLE()
            if _pdh.PdhAddEnglishCounterW(self.q, path, 0, ctypes.byref(h)) == 0:
                self.c[key] = h  # a counter this Windows doesn't have (no thermal zones) is simply left out
        _pdh.PdhCollectQueryData(self.q)

    def _array(self, h):
        size, count = wintypes.DWORD(0), wintypes.DWORD(0)
        r = _pdh.PdhGetFormattedCounterArrayW(h, PDH_FMT_DOUBLE, ctypes.byref(size), ctypes.byref(count), None)
        if r & 0xFFFFFFFF != PDH_MORE_DATA or not size.value:
            return {}
        buf = ctypes.create_string_buffer(size.value)
        if _pdh.PdhGetFormattedCounterArrayW(h, PDH_FMT_DOUBLE, ctypes.byref(size), ctypes.byref(count), buf):
            return {}
        items = ctypes.cast(buf, ctypes.POINTER(_Item))
        return {items[i].name: items[i].v.value for i in range(count.value) if items[i].v.status in (0, 1)}

    def read(self, *keys):
        keys = keys or self.PATHS
        with self.lock:
            now = time.monotonic()
            if now - self.last >= 1.0:
                _pdh.PdhCollectQueryData(self.q)
                self.last, self.data = time.monotonic(), {}
            for key in keys:
                if key not in self.data:
                    self.data[key] = self._array(self.c[key]) if key in self.c else {}
            return {key: self.data[key] for key in keys}


_counters = None


def _read(*keys):
    global _counters
    try:
        _counters = _counters or _Counters()
        return _counters.read(*keys)
    except OSError:
        return {}


def gpus():
    """[{name, vendor, driver, vram_gb}] for the display adapters in this PC (basic display drivers left out)."""
    out = []
    try:
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, CLASS)
    except OSError:
        return out
    with root:
        for i in range(winreg.QueryInfoKey(root)[0]):
            sub = winreg.EnumKey(root, i)
            if not sub.isdigit():
                continue
            try:
                with winreg.OpenKey(root, sub) as k:
                    val = lambda n, d=None: (winreg.QueryValueEx(k, n)[0] if _has(k, n) else d)
                    name, dev = val("DriverDesc", ""), str(val("MatchingDeviceId", "")).upper()
                    if not name or "BASIC" in name.upper() or "VIRTUAL" in name.upper():
                        continue
                    ven = int(dev.split("VEN_")[1][:4], 16) if "VEN_" in dev else 0
                    mem = val("HardwareInformation.qwMemorySize") or val("HardwareInformation.MemorySize") or 0
                    if isinstance(mem, bytes):
                        mem = int.from_bytes(mem[:8], "little")
                    out.append({"name": name, "vendor": VENDORS.get(ven, "Other"), "driver": val("DriverVersion", ""),
                                "vram_gb": round(int(mem) / 1024 ** 3, 1)})
            except OSError:
                continue
    out.sort(key=lambda g: -g["vram_gb"])  # the card with the most memory is the one games use
    return out


def _has(k, n):
    try:
        winreg.QueryValueEx(k, n)
        return True
    except OSError:
        return False


def gpu():
    """{"load": %, "vram_used": GB, "vram_total": GB, "temp": °C or None, "name", "vendor", "throttle": [...]}"""
    try:
        import gpu as nv
        s = nv.stats()
    except Exception:
        s = None
    if s:  # NVIDIA: the driver's own numbers, with temperature and throttle reasons
        return {**s, "vendor": "NVIDIA", "name": nv.name()}
    import graphics_cards
    cards=[card for card in graphics_cards.readings() if card["load"] is not None]
    if not cards:
        return None
    # Never attribute an engine sample to a different adapter based on memory size.
    card=max(cards,key=lambda c:c["load"])
    return {"load":card["load"],"vram_used":card["used"] or 0,
            "vram_total":card["total"] if card["used"] is not None else 0,
            "temp":None,"throttle":[],"vendor":card["vendor"],"name":card["name"],"luid":card["luid"]}


def gpu_by_pid():
    """{pid: GPU %} the way Task Manager counts it: each engine type added up per app, the busiest type is the app's
    load. Empty on the very first call (the counter needs two samples a second apart)."""
    per = {}
    for inst, v in _read("engine").get("engine", {}).items():
        try:
            pid = int(inst.split("_")[1])
            kind = inst.split("engtype_")[1]
        except (ValueError, IndexError):
            continue
        per.setdefault(pid, {})
        per[pid][kind] = per[pid].get(kind, 0.0) + v
    return {pid: min(100.0, max(k.values())) for pid, k in per.items()}


VRAM_FULL = 0.85  # graphics memory this full slows renders and games: the card starts borrowing slower system RAM
BROWSERS = ("chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "opera_gx.exe", "vivaldi.exe")
_vram_cache = [0.0, None]


def vram_pressure(g=None):
    """{used, total, app, app_gb, browser} when graphics memory is at least VRAM_FULL used, else None.
    app is the program holding the most of it, all its processes added up. Checked at most every 10 s."""
    if time.time() - _vram_cache[0] < 10:
        return _vram_cache[1]
    _vram_cache[0], out = time.time(), None
    g = g if g is not None else gpu()
    if g and g.get("vram_total") and g.get("vram_used", 0) >= g["vram_total"] * VRAM_FULL:
        per = {}
        for inst, v in _read("pvram").get("pvram", {}).items():
            try:
                pid = int(inst.split("_")[1])
            except (ValueError, IndexError):
                continue
            per[pid] = per.get(pid, 0.0) + v
        by = {}
        for pid, v in sorted(per.items(), key=lambda kv: -kv[1])[:60]:  # names only for the biggest holders
            try:
                name = psutil.Process(pid).name()
            except Exception:
                continue
            if name.lower() == "dwm.exe":
                continue  # Windows' own desktop: needed, nothing to do about it
            by[name] = by.get(name, 0.0) + v
        if by:
            app, b = max(by.items(), key=lambda kv: kv[1])
            out = {"used": round(g["vram_used"], 1), "total": round(g["vram_total"], 1), "app": app,
                   "app_gb": round(b / 1024 ** 3, 1), "browser": app.lower() in BROWSERS}
    _vram_cache[1] = out
    return out


def heat(g=None):
    """{"gpu_temp", "gpu_hot", "gpu_slowing", "cpu_limit", "cpu_slowing", "zone_temp"}; None where unknown."""
    g = g if g is not None else gpu()
    d = _read("cpu_limit", "zone")
    limit = next(iter(d.get("cpu_limit", {}).values()), None)
    zones = [v / 10 - 273.15 for v in d.get("zone", {}).values() if v > 0]  # tenths of a kelvin
    temp = g.get("temp") if g else None
    reasons = (g or {}).get("throttle") or []
    return {"gpu_temp": temp, "gpu_hot": bool(temp and temp >= GPU_HOT_C),
            "gpu_slowing": "heat" in reasons or "power brake" in reasons,
            "gpu_reasons": reasons, "cpu_limit": None if limit is None else round(limit),
            "cpu_slowing": limit is not None and limit < CPU_LIMIT_PCT,
            "zone_temp": round(max(zones)) if zones else None}


def latest_nvidia(card_name):
    """Newest Game Ready driver NVIDIA lists for this card: {"version", "date", "url"} or None (offline, unknown card).
    Uses NVIDIA's own public driver lookup, the one behind nvidia.com/drivers."""
    import json, urllib.request, xml.etree.ElementTree as ET
    get = lambda url: urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Lanes"}), timeout=15).read()
    want = card_name.replace("NVIDIA", "").strip().lower()
    root = ET.fromstring(get("https://www.nvidia.com/Download/API/lookupValueSearch.aspx?TypeID=3"))
    hit = next((v for v in root.iter("LookupValue") if (v.findtext("Name") or "").strip().lower() == want), None)
    if hit is None:
        return None
    url = ("https://gfwsl.geforce.com/services_toolkit/services/com/nvidia/services/AjaxDriverService.php"
           f"?func=DriverManualLookup&psid={hit.get('ParentID')}&pfid={hit.findtext('Value')}&osID=57"
           "&languageCode=1033&isWHQL=1&dch=1&upCRD=0&sort1=0&numberOfResults=1")
    info = json.loads(get(url))["IDS"][0]["downloadInfo"]
    return {"version": info["Version"], "date": info.get("ReleaseDateTime", ""),
            "url": urllib.parse.unquote(info.get("DetailsURL", "")) or "https://www.nvidia.com/en-us/drivers/"}


if __name__ == "__main__":
    print(gpus())
    gpu(); heat(); time.sleep(1.2)
    import json
    print(json.dumps({"gpu": gpu(), "heat": heat()}, indent=1, default=str))
