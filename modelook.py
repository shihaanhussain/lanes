"""A monitor look per mode. When a mode with a look turns on, Lanes notes each screen's look and puts the mode's
look on every screen that has it; when the mode turns off (or switches to one without a look), each screen gets its
earlier look back, or, if it had none, the settings it had before Lanes changed it.

The note of the earlier looks is kept in lanes.db, so a crash or a restart mid-mode still puts the screens back."""
import threading

import monitors
import store

KEY, PREV = "mode_looks", "mode_look_prev"
LOCK = threading.Lock()


def all_():
    v = store.get(KEY)
    return v if isinstance(v, dict) else {}


def get(mode):
    return all_().get(mode) if mode else None


def put(mode, look):
    """look None or "" = the mode leaves the screens alone."""
    m = dict(all_())
    if look:
        m[str(mode)] = str(look)[:40]
    else:
        m.pop(str(mode), None)
    store.put(KEY, m)


def names():
    """Every look a mode can use: the ready-made ones, then the user's own, from all their screens."""
    out = list(monitors.LOOKS)
    for mid, per in (store.get("mon_looks") or {}).items():
        if mid == monitors.PROFILE_GROUP:
            continue
        for n, v in (per or {}).items():
            if isinstance(v, dict) and n not in out:
                out.append(n)
    return out


def switch(old, new):
    """Called as the running mode changes (old -> new, either None). Returns what happened, for the log."""
    with LOCK:
        look = get(new)
        prev = store.get(PREV)
        if look:
            ms = monitors.list_monitors()
            if not isinstance(prev, dict):  # the first mode with a look: note what each screen had
                on = store.get("mon_look_on") or {}
                store.put(PREV, {"ids": [m["id"] for m in ms], "on": {m["id"]: on[m["id"]] for m in ms if m["id"] in on}})
            elif new_ones := [m["id"] for m in ms if m["id"] not in prev.get("ids", [])]:  # plugged in since
                on = store.get("mon_look_on") or {}
                store.put(PREV, {**prev, "ids": [*prev.get("ids", []), *new_ones],
                                 "on": {**(prev.get("on") or {}), **{i: on[i] for i in new_ones if i in on}}})
            done = [m["id"] for m in ms if monitors.apply_look(m["id"], look).get("ok")]
            return {"look": look, "screens": done}
        if not isinstance(prev, dict):
            return None  # nothing of ours on the screens
        back = []
        for mid in prev.get("ids", []):
            name = (prev.get("on") or {}).get(mid)
            try:
                ok = monitors.apply_look(mid, name).get("ok") if name else monitors.restore(mid).get("ok")
            except Exception:
                ok = False
            if ok:
                back.append(mid)
        pending = [mid for mid in prev.get("ids", []) if mid not in back]
        store.put(PREV, {**prev, "ids": pending} if pending else None)
        return {"back": back}
