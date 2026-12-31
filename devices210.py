"""On-demand Device Centre readings from the existing Windows and Lanes providers."""
from itertools import chain, islice
from threading import Lock

import battery
import hardware_controls
import input_panel
import mouse_guard
import mousedpi
import quick
import sound_modes
import store
import thermal_panel

LIMIT = 120
CLASSES = {
    "Bluetooth": "Bluetooth", "Mouse": "Mice", "Keyboard": "Keyboards",
    "Monitor": "Displays", "AudioEndpoint": "Audio", "Printer": "Printers",
    "PrintQueue": "Print queues", "Camera": "Cameras", "Image": "Imaging",
    "WPD": "Portable devices", "DiskDrive": "Drives",
}
# Windows also returns infrastructure such as one row per logical processor.
INTERNAL_CLASSES = {"system", "processor", "computer", "softwarecomponent", "softwaredevice",
                    "firmware", "volume", "volumesnapshot", "securitydevices", "extension"}
CHARGE_MODES = {"normal": "Normal", "rapid": "Rapid charge", "conservation": "Conservation"}


def label(value, default=""):
    if type(value) is not str:
        return default
    return " ".join(value[:160].split()) or default


def integer(value, low, high):
    return value if type(value) is int and low <= value <= high else None


def reading(provider, *args):
    try:
        return provider(*args)
    except Exception:
        # Drivers, optional modules and disconnected devices can fail independently.
        return None


def inventory(connected_devices):
    rows = connected_devices()
    devices = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        category = label(row.get("PNPClass"), "Other devices")
        if category.casefold() in INTERNAL_CLASSES:
            continue
        kind = CLASSES.get(category, category)
        if name := label(row.get("Name")):
            if len(devices) == LIMIT:
                return dict(rows=devices, limited=True)
            code = integer(row.get("ConfigManagerErrorCode"), 1, 65535)
            status = f"Windows error {code}" if code else label(row.get("Status"), "Status unknown")
            devices.append(dict(kind=kind, name=name, status=status))
    return dict(rows=devices, limited=False)


def portable_battery():
    row = battery.live()
    if row is None:
        return None
    return dict(level=integer(row.get("pct"), 0, 100), plugged=row.get("plugged") is True)


def paired_bluetooth():
    rows = quick.run(quick.paired())
    devices = []
    for row in islice(rows, LIMIT):
        connected = row.get("connected")
        devices.append(dict(name=label(row.get("name"), "Bluetooth device"),
                            connected=connected if type(connected) is bool else None,
                            level=integer(row.get("battery"), 0, 100)))
    return dict(rows=devices, limited=len(rows) > LIMIT)


def batteries():
    return dict(pc=reading(portable_battery), bluetooth=reading(paired_bluetooth))


def mouse_profile():
    if mouse_guard.blocked():
        return None
    with mousedpi._LOCK:
        profile = input_panel.inspect(mousedpi._mouse(fresh=True))
    if not profile:
        return {}
    return dict(name=label(profile["device"][2], "Mouse"),
                desktop=profile["mode"] == 2, slot=profile["slot"], enabled=profile["enabled"])


def endpoint_names():
    with sound_modes.audio() as api:
        return {(row["kind"], row["id"]): label(row["name"], "Audio device")
                for row in sound_modes.devices(api)}


def saved_profiles():
    with store.one():
        mouse = store.get("slot_rules") or {}
        audio = store.get("sound_profiles") or {}
    mouse = mouse if isinstance(mouse, dict) else {}
    audio = audio if isinstance(audio, dict) else {}
    names = (reading(endpoint_names) or {}) if audio else {}
    activities = chain(mouse, (key for key in audio if key not in mouse))
    profiles = []
    for activity in activities:
        parts = []
        rule = mouse.get(activity)
        if isinstance(rule, dict):
            if rule.get("desktop") is True:
                dpi = integer(rule.get("dpi"), 1, 64000)
                hz = integer(rule.get("hz"), 1, 10000)
                if dpi is not None and hz is not None:
                    parts.append(f"Mouse · {dpi} DPI, {hz} Hz")
            elif (slot := integer(rule.get("slot"), 1, 5)) is not None:
                parts.append(f"Mouse · onboard slot {slot}")
        cfg = audio.get(activity)
        if isinstance(cfg, dict) and cfg:
            for kind, key, title in ((0, "output", "Playback"), (1, "input", "Microphone")):
                endpoint = cfg.get(key)
                if type(endpoint) is str and 0 < len(endpoint) <= 4096:
                    parts.append(f"{title} · {names.get((kind, endpoint), 'Saved device unavailable')}")
            if (volume := integer(cfg.get("volume"), 0, 100)) is not None:
                parts.append(f"Playback volume · {volume}%")
            if (gain := integer(cfg.get("gain"), 0, 100)) is not None:
                parts.append(f"Microphone gain · {gain}%")
            if type(cfg.get("mic_mute")) is bool:
                parts.append("Microphone · " + ("muted" if cfg["mic_mute"] else "unmuted"))
            if (ceiling := integer(cfg.get("ceiling"), 0, 100)) is not None:
                parts.append(f"Other apps · {ceiling}% maximum")
            if cfg.get("calls") is True:
                parts.append("Use selected devices for calls")
        if parts and (name := label(activity)):
            if len(profiles) == LIMIT:
                return dict(rows=profiles, limited=True)
            profiles.append(dict(name=name, settings=parts))
    return dict(rows=profiles, limited=False)


def profiles():
    return dict(mouse=reading(mouse_profile), activities=reading(saved_profiles))


def firmware():
    charge = reading(hardware_controls.charge_state) or {}
    keyboard = reading(hardware_controls.keyboard_lighting) or {}
    fan = reading(hardware_controls.fan_curve_state) or {}
    cooling = reading(thermal_panel.read_cooling)
    return dict(
        charge=CHARGE_MODES.get(charge.get("mode")) if charge.get("supported") else None,
        keyboard=integer(keyboard.get("level"), 0, 9) if keyboard.get("supported") else None,
        fan=label(fan.get("mode_label")) if fan.get("supported") else None,
        cooling=None if cooling is None else cooling == 1,
    )


READERS = {"inventory": inventory, "batteries": batteries, "profiles": profiles, "firmware": firmware}
LOCKS = {section: Lock() for section in READERS}


def read(section, connected_devices):
    if type(section) is not str or len(section) > 12 or section not in READERS:
        raise ValueError("Choose a Device Centre section.")
    lock = LOCKS[section]
    if not lock.acquire(blocking=False):
        return None
    try:
        args = (connected_devices,) if section == "inventory" else ()
        return reading(READERS[section], *args)
    finally:
        lock.release()
