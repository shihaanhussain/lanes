"""Local, opt-in app migration advice. Hardware evidence is read on demand and never saved."""

import os
from contextlib import ExitStack
from threading import Event, Lock, Thread, local

import hardware_controls
import installed
import lanes
import mousecurve
import mouse_guard
import mousedpi
import polling
import replace210
import store
import storeapps
import system_tools
import vibrance

try:
    import device_events220
except Exception:  # Optional Windows providers can fail during initialization.
    device_events220 = None

KEY = "replace220_local"
LOCK = Lock()
_CHECK = Lock()
_CANCEL = Event()
_WORKER = local()
_TIMEOUT = 35.0
_DEVICE_TIMEOUT = 2.0
_DEVICE_LOCK = Lock()
PRODUCTS = {
    "lghub": ("Logitech G HUB", ("logitech g hub",), ("logitech", "logitech inc.", "logitech europe s.a.")),
    "vantage": ("Lenovo Vantage", ("lenovo vantage", "lenovo commercial vantage"),
                ("lenovo", "lenovo group limited", "lenovo group ltd.")),
    "vibrancegui": ("vibranceGUI", ("vibrancegui",), ("vibrancegui",)),
    "rawaccel": ("Raw Accel", ("raw accel", "rawaccel"), ("raw accel", "rawaccel")),
}
GAPS = {
    "lghub": ("G HUB profiles, macros, lighting, firmware updates and headset controls are unverified.",
              "Keep Logitech drivers, receiver software and services."),
    "vantage": ("BIOS and driver updates, Lenovo diagnostics, warranty tools and other firmware controls are unverified.",
                "Keep Lenovo Energy Management, System Interface Foundation and other Lenovo drivers and services."),
    "vibrancegui": ("Per-game behavior and coverage of displays outside the responding driver are unverified.",
                   "Keep the graphics driver and its control panel."),
    "rawaccel": ("Profile import, per-device rules and custom wrappers are unverified.",
                 "Keep the Raw Accel kernel driver and service. Lanes Mouse curves depend on them."),
}
RECOVERY = {
    "lghub": "Keep G HUB available to reselect the original profile. Save its settings before a trial.",
    "vantage": "Record the original charge mode. Use Vantage to restore it if a trial changes it.",
    "vibrancegui": "Record each display's original saturation and game rules. Restore them in vibranceGUI or the GPU control panel.",
    "rawaccel": "Keep a copy of the original Raw Accel settings and the matching app and driver version. Reapply the saved settings in Raw Accel if needed.",
}
STEPS = ("backup", "tried")
ERROR = "Choose a valid App Replacement Advisor option."


def _state():
    raw = store.get(KEY)
    if type(raw) is not dict:
        raw = {}
    enabled = raw.get("enabled") is True
    saved = raw.get("progress")
    if type(saved) is not dict:
        saved = {}
    progress = {}
    for product in PRODUCTS:
        row = saved.get(product)
        if type(row) is dict:
            backup = row.get("backup") is True
            progress[product] = dict(backup=backup, tried=backup and row.get("tried") is True)
    return dict(enabled=enabled, progress=progress)


def state():
    return {**_state(), "products": [{"id": key, "label": row[0], "recovery": RECOVERY[key]}
                                    for key, row in PRODUCTS.items()]}


def enable(value):
    if type(value) is not bool:
        raise ValueError(ERROR)
    with LOCK:
        current = _state()
        if not value:
            _CANCEL.set()
        current["enabled"] = value
        store.put(KEY, current)
        return current


def _product(value):
    if type(value) is not str or len(value) > 12 or value not in PRODUCTS:
        raise ValueError(ERROR)
    return value


def checkpoint(product, step, value):
    product = _product(product)
    if type(step) is not str or len(step) > 6 or step not in STEPS or type(value) is not bool:
        raise ValueError(ERROR)
    with LOCK:
        current = _state()
        if not current["enabled"]:
            return {"error": "Enable live checks before saving migration progress."}
        row = current["progress"].setdefault(product, dict(backup=False, tried=False))
        if step == "tried" and value and not row["backup"]:
            return {"error": "Confirm your recovery copy before recording a trial."}
        row[step] = value
        if not row["backup"]:
            row["tried"] = False
        store.put(KEY, current)
        return current


def _cancelled():
    # A timed-out device worker may outlive the check that started it. Keep
    # its own event even after the user enables a new check.
    event = getattr(_WORKER, "cancel", None)
    return event is not None and event.is_set()


def _read(provider, *args, **kwargs):
    if _cancelled():
        return None
    try:
        return provider(*args, **kwargs)
    except Exception:
        # Optional drivers and inventories can fail independently. Never forward their errors.
        return None


def _inventory(product):
    _, names, publishers = PRODUCTS[product]
    recognized = protected = ambiguous = False
    sources = {}
    for source, read in (("desktop", installed.read_replacement_inventory),
                         ("store", storeapps.read_replacement_inventory)):
        result = _read(read)
        if type(result) is not tuple or len(result) != 2 or type(result[0]) is not list:
            sources[source] = "unavailable"
            continue
        entries, partial = result
        sources[source] = "partial" if partial or len(entries) > 8192 else "complete"
        for entry in entries[:8192]:
            if type(entry) is not dict:
                sources[source] = "partial"
                continue
            name = replace210._text(entry.get("name"), 240).casefold()
            publisher = replace210._text(entry.get("publisher"), 240).casefold()
            family = replace210._text(entry.get("family"), 240).casefold() if source == "store" else ""
            if name not in names:
                continue
            if entry.get("noremove") or replace210._COMPONENT.search(name) or family.startswith(replace210._STORE_KEEP):
                protected = True
            elif publisher in publishers or (product == "vantage" and
                    family == "e046963f.lenovocompanion_k1h2ywk1493x8"):
                recognized = True
            else:
                ambiguous = True
    if protected:
        status = "protected"
    elif ambiguous:
        status = "ambiguous"
    elif not all(result == "complete" for result in sources.values()):
        status = "unknown"
    elif recognized:
        status = "listed"
    else:
        status = "not_listed"
    return dict(status=status, sources=sources)


def _feature(name, answer, yes, unknown):
    return dict(name=name, status="verified" if answer else "unknown", evidence=yes if answer else unknown)


def _mouse():
    dpi = rate = None
    if _read(mouse_guard.blocked) is False and mousedpi._LOCK.acquire(blocking=False):
        try:
            mouse = _read(lambda: mousedpi._mouse(fresh=True))
            if mouse:
                dpi = _read(mouse.get_dpi)
                rate = _read(polling.query, mouse)
        finally:
            mousedpi._LOCK.release()
    return [
        _feature("Mouse DPI", type(dpi) is tuple and len(dpi) == 2 and
                 all(type(v) is int and mousedpi.DPI_MIN <= v <= mousedpi.DPI_MAX for v in dpi),
                 "The active Logitech mouse returned its sensor DPI through the Lanes Mouse reader.",
                 "No valid DPI reading. Wake the mouse and check whether another mouse utility or a guard is active."),
        _feature("Mouse polling rate", type(rate) is dict and type(rate.get("current")) is int and
                 125 <= rate["current"] <= 8000,
                 "The active Logitech mouse returned its report rate through the Lanes Mouse reader.",
                 "The active mouse did not confirm a supported report rate."),
    ]


def _charge():
    result = _read(hardware_controls.charge_state)
    mode = result.get("mode") if type(result) is dict else None
    return [_feature("Battery charge modes", type(result) is dict and result.get("supported") is True
                     and mode in ("normal", "rapid", "conservation"),
                     "The Lenovo Energy driver returned a recognized charge mode.",
                     "The Lenovo Energy driver did not confirm charge-mode support on this model.")]


def _color():
    displays = _read(vibrance.displays)
    total = len(displays) if type(displays) is list and len(displays) <= 16 else 0
    confirmed = 0
    if total:
        for display in displays:
            value = _read(vibrance.get, display)
            if type(value) is int and 0 <= value <= vibrance.MAX:
                confirmed += 1
    reading = f"The Lanes Vibrance reader returned a level on {confirmed} of {total} driver-listed displays."
    return [_feature("Display saturation", confirmed == total and total > 0, reading,
                     reading + " Check each display separately before a trial." if total else
                     "No complete display list was available.")]


_RAWACCEL_SERVICE = (
    "$d=Get-CimInstance Win32_SystemDriver -Filter \"Name='rawaccel'\" -OperationTimeoutSec 5;"
    "[bool]($d -and $d.State -eq 'Running') | ConvertTo-Json"
)


# Use the same bundled wrapper calls as rawaccel.ps1 read, without the Mouse tab's
# wrapper picker, migrations, or bundle copying.
_RAWACCEL_READ = r"""
[void][Reflection.Assembly]::LoadFrom((Join-Path $env:LANES_REPLACE220_BUNDLE 'Newtonsoft.Json.dll'))
[void][Reflection.Assembly]::LoadFrom((Join-Path $env:LANES_REPLACE220_BUNDLE 'wrapper.dll'))
[void][VersionHelper]::ValidOrThrow()
$r = [DriverConfig]::GetActive().ToJSON()
if ($r.Length -gt 65536) { throw 'Invalid curve read' }
$r
"""


def _active_curve():
    if _read(mouse_guard.blocked) is not False:
        return False
    import file_power
    bundle = lanes.RA_BUNDLE
    if not bundle.is_absolute() or len(bundle.drive) != 2:
        return False
    # Keep no-follow handles open through the read so the directory or DLLs
    # cannot be swapped between validation and the wrapper load.
    with ExitStack() as pins:
        try:
            for folder in [*reversed(bundle.parents), bundle]:
                if _cancelled():
                    return False
                pins.enter_context(file_power._pin_folder(folder))
            for name in ("wrapper.dll", "Newtonsoft.Json.dll"):
                if _cancelled():
                    return False
                handle = file_power._open_handle(bundle / name, file_power._READ, 1, file_power._OPEN_EXISTING)
                pins.callback(file_power._kernel.CloseHandle, handle)
                file_power._lock_identity(handle)
        except (OSError, ValueError):
            return False
        cfg = _read(system_tools.ps, _RAWACCEL_READ, timeout=12,
                    env={**os.environ, "LANES_REPLACE220_BUNDLE": str(bundle)})
    if type(cfg) is not dict:
        return False
    profiles = cfg["profiles"]
    if type(profiles) is not list or len(profiles) != 1:
        return False
    params = profiles[0][mousecurve.ACC]
    mode = params["mode"]
    if mode != "lut" and mode not in mousecurve.MODES:
        return False
    if mode == "lut":
        points = params.get("data")
        if type(points) is not list or not 4 <= len(points) <= 2 * mousecurve.LUT_MAX or len(points) % 2:
            return False
    curve = mousecurve.from_cfg(cfg)
    if curve["partly"]:
        return False
    mousecurve.clean(curve)
    return True


def _accel():
    running = _read(lambda: system_tools.ps(_RAWACCEL_SERVICE, timeout=10))
    return [
        _feature("Raw Accel driver prerequisite", running is True,
                 "Windows reports the Raw Accel driver service is running. Keep it installed.",
                 "Windows did not confirm a running Raw Accel driver service. Keep the driver and service."),
        _feature("Active curve read", running is True and _read(_active_curve) is True,
                 "The bundled wrapper read one active curve that Lanes Mouse can display.",
                 "The bundled wrapper did not verify a single displayable curve. Review it in Lanes Mouse."),
    ]


PROBES = {"lghub": _mouse, "vantage": _charge, "vibrancegui": _color, "rawaccel": _accel}
DEVICE_LIMIT = 4096


def _device_read(fn, *args):
    # An optional Device Centre call may still be inside a native driver.
    # Let independent probes proceed without queuing more device calls.
    if not _DEVICE_LOCK.acquire(blocking=False):
        return None
    result = None
    cancel = getattr(_WORKER, "cancel", None)

    def read():
        nonlocal result
        _WORKER.cancel = cancel
        try:
            result = _read(fn, *args)
        finally:
            _DEVICE_LOCK.release()

    try:
        worker = Thread(target=read, daemon=True)
        worker.start()
    except (OSError, RuntimeError):
        _DEVICE_LOCK.release()
        return None
    worker.join(_DEVICE_TIMEOUT)
    return None if worker.is_alive() else result


def _snapshot():
    result = _read(lambda: device_events220.snapshot()) if device_events220 is not None else None
    if type(result) is set and len(result) <= DEVICE_LIMIT and all(
            type(value) is str and 0 < len(value) <= 4096 for value in result):
        return result.copy()
    return None


def _choice_count(bridge):
    if bridge is None and device_events220 is not None:
        bridge = getattr(device_events220, "choices", None)
    rows = _read(bridge) if callable(bridge) else None
    if type(rows) is not list or len(rows) > DEVICE_LIMIT:
        return None
    ids = set()
    for row in rows:
        if type(row) is not dict or any(type(row.get(key)) is not str or not 0 < len(row[key]) <= limit
                                       or not row[key].strip() or not row[key].isprintable()
                                       for key, limit in (("id", 4096), ("label", 240))):
            return None
        ids.add(row["id"])
    return len(ids)


def _collect(product, device_choices, cancelled):
    before = _device_read(_snapshot)
    if cancelled.is_set():
        return
    inventory = _inventory(product)
    if cancelled.is_set():
        return
    features = PROBES[product]()
    if cancelled.is_set():
        return
    count = _device_read(_choice_count, device_choices)
    if cancelled.is_set():
        return
    after = _device_read(_snapshot)
    topology = "unknown" if before is None or after is None else "stable" if before == after else "changed"
    if before != after:
        reason = ("Connected devices changed during the check." if topology == "changed" else
                  "The device check was interrupted. Connections could not be confirmed.")
        for feature in features:
            if feature["status"] == "verified":
                feature.update(status="unknown", evidence=reason + " Check again.")
    testable = features[1:] if product == "rawaccel" else features
    trial = inventory["status"] == "listed" and any(feature["status"] == "verified" for feature in testable)
    return dict(inventory=inventory, features=features, gaps=GAPS[product], recovery=RECOVERY[product],
                topology=topology, choice_count=count, advice="trial" if trial else "keep")


def check(product, device_choices=None):
    global _CANCEL
    product = _product(product)
    with LOCK:
        if not _state()["enabled"]:
            return {"error": "Enable live checks to read installed apps and hardware."}
        if not _CHECK.acquire(blocking=False):
            return {"error": "The Advisor is busy. Try again when the current check finishes."}
        _CANCEL = cancelled = Event()

    # One outstanding worker at most. Settings never wait for hardware. Discard
    # cancelled or late results and stop before starting another probe.
    done = Event()
    report = None

    def run():
        nonlocal report
        _WORKER.cancel = cancelled
        try:
            report = _read(_collect, product, device_choices, cancelled)
        finally:
            _CHECK.release()
            done.set()

    try:
        worker = Thread(target=run, daemon=True)
        worker.start()
    except (OSError, RuntimeError):
        _CHECK.release()
        return {"error": "The Advisor could not start the check."}
    if not done.wait(_TIMEOUT):
        cancelled.set()
        return {"error": "A provider did not respond. Keep the original app and try again later."}
    if not report or cancelled.is_set():
        return {"error": "The check stopped before all results were available."}
    return report
