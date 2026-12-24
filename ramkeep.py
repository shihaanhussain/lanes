"""Free RAM on its own when it runs low, and the apps freeing leaves alone. Off until the user turns it on.

Freeing means asking background apps to give back memory they aren't using (lanes.free_ram). Doing that with plenty
of RAM free only makes apps load it again, so there is no "every X hours": it runs when RAM is really short, and
rests longer after a run that gained little. It never runs while a mode is on; modes free RAM themselves as they start."""
import re, time

import psutil

import lanes, store

LIMITS = (5, 10, 15, 20)  # percent of RAM still available
REST_S, LONG_REST_S, LITTLE_GB = 10 * 60, 60 * 60, 0.3
_next = [0.0]


def settings():
    s = store.get("ram_keep") or {}
    pct = s.get("pct")
    return {"on": s.get("on") is True, "pct": pct if pct in LIMITS else 10, "skip": sorted(lanes.ram_skip())}


def save(on=None, pct=None, skip=None):
    """"" when saved, else why not. skip: program names, separated by commas."""
    now = settings()
    if pct is not None and pct not in LIMITS:
        return "Pick one of the listed limits."
    if skip is not None:
        names = list(dict.fromkeys(n.strip().lower() for n in str(skip).split(",") if n.strip()))
        names = [n if n.endswith(".exe") else n + ".exe" for n in names]
        if len(names) > 60 or any(re.search(r'[\\/:*?"<>|]', n) or len(n) > 100 for n in names):
            return "Use program names, like blender.exe, separated by commas."
        store.put("ram_skip", names)
    store.put("ram_keep", {"on": now["on"] if on is None else bool(on), "pct": pct or now["pct"]})
    _next[0] = 0.0
    return ""


def free():
    """Free now. Returns a line saying what came of it."""
    gb = lanes.free_ram()
    return f"Freed {gb:.1f} GB of RAM." if gb >= 0.05 else "Background apps had no RAM to spare."


def tick(now=None):
    """One look at the RAM. Returns what to tell the user, or None."""
    now = time.monotonic() if now is None else now
    s = settings()
    if not s["on"] or lanes.ACTIVE or now < _next[0]:
        return None
    vm = psutil.virtual_memory()
    left = vm.available / vm.total * 100
    if left >= s["pct"]:
        return None
    gb = lanes.free_ram()
    _next[0] = now + (REST_S if gb >= LITTLE_GB else LONG_REST_S)
    return f"RAM was low ({left:.0f}% left). Lanes freed {gb:.1f} GB." if gb >= LITTLE_GB else None
