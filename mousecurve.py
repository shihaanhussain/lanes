"""Mouse curves for the Mouse tab: Raw Accel's formula curves (Linear, Classic, Jump, Natural, Motivity, Power) and
curves drawn point by point (sent as Raw Accel's own lookup-table curve).

Everything goes through Raw Accel's own signed driver and its own wrapper.dll, the way Raw Accel's app does it
(lanes.ra and rawaccel.ps1). Lanes never installs another mouse driver, never hooks the mouse and never touches a
game. The curve graph is drawn from Raw Accel's own maths, run in Lanes and not in the driver ("curve"), so what
you see is exactly what the driver will do.

While FACEIT's anti-cheat is running, Lanes changes nothing on the mouse (lanes.ra refuses "apply")."""
import json, math

import store

# The settings each kind of curve has: key -> (label, lowest, highest, default). Ranges are Raw Accel's sensible
# ones; Raw Accel itself checks every number again before the driver takes it.
P = {
    "acceleration": ("Acceleration", 0.0, 10.0, 0.005),
    "exponentClassic": ("Exponent", 1.0, 10.0, 2.0),
    "inputOffset": ("Input offset", 0.0, 200.0, 0.0),
    "outputOffset": ("Output offset", 0.0, 100.0, 0.0),
    "decayRate": ("Decay rate", 0.0, 10.0, 0.1),
    "limit": ("Limit", 1.0, 20.0, 1.5),
    "growthRate": ("Growth rate", 0.0, 10.0, 1.0),
    "motivity": ("Motivity", 1.0, 20.0, 1.5),
    "midpoint": ("Midpoint", 0.01, 200.0, 5.0),
    "scale": ("Scale", 0.0, 10.0, 1.0),
    "exponentPower": ("Exponent", 0.0, 10.0, 0.05),
    "smooth": ("Smoothness", 0.0, 1.0, 0.5),
    "jumpAt": ("Jump at (counts/ms)", 0.0, 200.0, 15.0),
    "jumpTo": ("Jump to (× sens)", 0.0, 20.0, 1.5),
}
MODES = {  # Lanes' name -> (label, Raw Accel mode, settings shown)
    "noaccel": ("Off", "noaccel", []),
    "linear": ("Linear", "classic", ["acceleration", "inputOffset"]),
    "classic": ("Classic", "classic", ["acceleration", "exponentClassic", "inputOffset"]),
    "jump": ("Jump", "jump", ["jumpAt", "jumpTo", "smooth"]),
    "natural": ("Natural", "natural", ["decayRate", "limit", "inputOffset"]),
    "motivity": ("Motivity", "motivity", ["growthRate", "motivity", "midpoint"]),
    "power": ("Power", "power", ["scale", "exponentPower", "outputOffset"]),
}
LUT_MAX = 257          # the most points Raw Accel takes in a drawn curve (AccelArgs.MaxLutPoints in 1.6.1)
X_MAX, Y_MAX = 500.0, 50.0
ACC = "Whole or horizontal accel parameters"


def _num(v, lo, hi):
    v = float(v)
    if math.isnan(v) or math.isinf(v):
        raise ValueError("not a number")
    return min(hi, max(lo, v))


def clean(spec):
    """A curve from the page, checked and held in range. Raises ValueError with words a person can read."""
    if not isinstance(spec, dict):
        raise ValueError("No curve given.")
    kind = spec.get("kind")
    try:
        sens = _num(spec.get("sens", 1.0), 0.01, 20.0)
    except (TypeError, ValueError):
        raise ValueError("Sensitivity has to be a number.")
    if kind == "drawn":
        pts = spec.get("points")
        if not isinstance(pts, list) or len(pts) < 2:
            raise ValueError("A drawn curve needs at least 2 points.")
        if len(pts) > LUT_MAX:
            raise ValueError(f"A drawn curve can have at most {LUT_MAX} points.")
        out = []
        try:
            for p in pts:
                out.append([round(_num(p[0], 0.0, X_MAX), 4), round(_num(p[1], 0.0, Y_MAX), 4)])
        except (TypeError, ValueError, IndexError, KeyError):
            raise ValueError("Every point needs a speed and a sensitivity.")
        out.sort(key=lambda p: p[0])
        if any(b[0] - a[0] < 1e-3 for a, b in zip(out, out[1:])):
            raise ValueError("Two points sit at the same speed: move one of them.")
        return {"kind": "drawn", "sens": sens, "points": out}
    mode = spec.get("mode")
    if kind != "formula" or mode not in MODES:
        raise ValueError("Unknown curve type.")
    vals = spec.get("params") if isinstance(spec.get("params"), dict) else {}
    params = {}
    for k in MODES[mode][2]:
        lab, lo, hi, d = P[k]
        try:
            params[k] = _num(vals.get(k, d), lo, hi)
        except (TypeError, ValueError):
            raise ValueError(f"{lab} has to be a number.")
    return {"kind": "formula", "mode": mode, "gain": bool(spec.get("gain", True)), "sens": sens, "params": params}


def to_cfg(base, spec):
    """Raw Accel settings: the driver's current ones with only the curve and sensitivity changed. Devices, DPI,
    the vertical curve, rotation and every other setting stay as the user set them in Raw Accel."""
    cfg = json.loads(json.dumps(base))
    p = cfg["profiles"][0]
    acc = p[ACC]
    p["Sensitivity multiplier"] = spec["sens"]
    if spec["kind"] == "drawn":
        acc["mode"] = "lut"
        acc["Gain / Velocity"] = False  # the points are sensitivity at each speed, as drawn
        acc["data"] = [v for pt in spec["points"] for v in pt]
        return cfg
    label, ra_mode, keys = MODES[spec["mode"]]
    acc["mode"] = ra_mode
    acc["Gain / Velocity"] = spec["gain"]
    acc["data"] = []
    pr = spec["params"]
    for k in keys:
        if k == "jumpAt":
            acc["Cap / Jump"] = {**acc.get("Cap / Jump", {}), "x": pr[k]}
        elif k == "jumpTo":
            acc["Cap / Jump"] = {**acc.get("Cap / Jump", {}), "y": pr[k]}
        else:
            acc[k] = pr[k]
    if spec["mode"] == "linear":
        acc["exponentClassic"] = 2.0
    return cfg


def from_cfg(cfg):
    """The driver's settings as a curve the page can show. A Raw Accel setup Lanes can't fully show (the
    horizontal and vertical axes curved apart) comes back with "partly" set."""
    p = cfg["profiles"][0]
    acc = p.get(ACC, {})
    sens = float(p.get("Sensitivity multiplier", 1.0))
    mode = acc.get("mode", "noaccel")
    partly = not p.get("Whole/combined accel (set false for 'by component' mode)", True)
    if mode == "lut":
        d = acc.get("data") or []
        pts = [[d[i], d[i + 1]] for i in range(0, len(d) - 1, 2)]
        return {"kind": "drawn", "sens": sens, "points": pts, "partly": partly or bool(acc.get("Gain / Velocity"))}
    name = "linear" if mode == "classic" and float(acc.get("exponentClassic", 2.0)) == 2.0 else mode
    if name not in MODES:
        name = "noaccel"
    params = {}
    for k in MODES[name][2]:
        cj = acc.get("Cap / Jump", {})
        params[k] = float(cj.get("x", P[k][3]) if k == "jumpAt" else cj.get("y", P[k][3]) if k == "jumpTo" else acc.get(k, P[k][3]))
    return {"kind": "formula", "mode": name, "gain": bool(acc.get("Gain / Velocity", True)), "sens": sens,
            "params": params, "partly": partly}


SPEEDS = [round(0.25 * 1.0757 ** i, 4) for i in range(100)]  # 0.25 to ~350 counts/ms, more of them where it matters


def speeds(top):
    top = _num(top, 5, X_MAX)
    return [s for s in SPEEDS if s <= top] + [top]


# ---- saved curves --------------------------------------------------------------------------------------------
def saved():
    c = store.get("mouse_curves")
    return c if isinstance(c, dict) else {}


def save(name, spec):
    name = " ".join(str(name or "").split())[:32]
    if not name:
        raise ValueError("Give the curve a name.")
    all_ = saved()
    if name not in all_ and len(all_) >= 50:
        raise ValueError("50 curves is the most Lanes keeps. Remove one first.")
    store.put("mouse_curves", {**all_, name: clean(spec)})
    return name


def delete(name):
    all_ = saved()
    if name not in all_:
        return False
    all_.pop(name)
    store.put("mouse_curves", all_)
    return True
