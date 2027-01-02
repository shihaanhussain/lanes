"""Smart Profiles edits the settings consumed by the existing mode engine."""
import json
from hashlib import sha256
from contextlib import nullcontext
from time import time

import lanes
import modelook
import mouse_guard
import sound_modes
import store
import tweaks


APPROVAL = "profiles220_local_approval"
KEYS = ("profiles", "sound_profiles", "slot_rules", "mode_looks", APPROVAL)
GROUPS = {
    "power_plan": "profiles", "limit_net": "profiles", "boost": "profiles",
    "input": "sound_profiles", "output": "sound_profiles", "volume": "sound_profiles", "mouse": "slot_rules", "look": "mode_looks",
}
LABELS = {
    "output": "Audio output", "input": "Microphone", "volume": "Output volume",
    "mouse": "Mouse profile", "power_plan": "Power plan", "look": "Display look",
    "limit_net": "Network limiting", "boost": "Prioritize apps",
}
AUDIO = ("output", "input", "volume")
LIMIT = 128
MAX_ROW = 1024 * 1024
INVALID = "Choose supported Smart Profile settings."
STALE = "Saved settings changed. Reload this mode and try again."
UNAVAILABLE = "Unavailable on this PC"


class Problem(ValueError):
    pass


def _text(value, limit):
    return (type(value) is str and 0 < len(value) <= limit
            and all(c.isprintable() for c in value))


def _mode_name(name):
    return _text(name, 128) and name.casefold() not in {"off", "__proto__", "prototype", "constructor"}


def _read(con, keys=KEYS, *, recovering=False):
    rows = {key: {} for key in keys}
    revision = sha256()
    for key, raw, updated in con.execute(
        "SELECT key, CASE WHEN octet_length(value)<=? THEN value END, "
        "CASE WHEN typeof(updated) IN ('integer','real') THEN updated END "
        "FROM settings WHERE key IN (" + ",".join("?" for _ in keys) + ") ORDER BY key", (MAX_ROW, *keys)
    ):
        try:
            value = json.loads(raw)
            if type(value) is not dict:
                raise ValueError
        except (ValueError, TypeError, RecursionError):
            if key == APPROVAL or recovering:
                continue
            raise Problem("Saved Smart Profile settings could not be read.") from None
        rows[key] = value
        revision.update(json.dumps([key, updated, raw]).encode("utf8"))
    return rows, revision.hexdigest()


def _dict(value):
    return value if isinstance(value, dict) else {}


def _choices(rows):
    result = {}
    for key, label in rows:
        if _text(key, 512) and _text(label, 256):
            result.setdefault(key, label)
    return result


def _device_events():
    try:
        import device_events220
    except ImportError:
        return None
    return device_events220


def device_choices():
    try:
        rows = _device_events().choices()
        if type(rows) is not list:
            return []
        items = _choices((r.get("id"), r.get("label")) for r in rows[:LIMIT] if type(r) is dict)
        return [dict(id=key, label=label) for key, label in items.items()]
    except Exception:
        return []


def _connected_labels():
    try:
        found = _device_events().snapshot()
        if type(found) is set and len(found) <= 4096:
            return [row["label"] for row in device_choices() if row["id"] in found]
    except Exception:
        pass
    return []


def _catalog(fields):
    """Only read adapters needed for the requested fields."""
    choices, mouse_rules, notes = {}, {}, []
    if set(AUDIO[:2]).intersection(fields):
        try:
            with sound_modes.audio() as api:
                devices = sound_modes.devices(api)
            for kind, field in enumerate(AUDIO[:2]):
                choices[field] = _choices((d["id"], d["name"]) for d in devices if d["kind"] == kind)
        except Exception:
            notes.append("Audio devices could not be read.")
    if "power_plan" in fields:
        try:
            choices["power_plan"] = _choices(tweaks.power_plans().items())
        except Exception:
            notes.append("Power plans could not be read.")
    if "look" in fields:
        try:
            choices["look"] = _choices((name, name) for name in modelook.names() if _text(name, 40))
        except Exception:
            notes.append("Display looks could not be read.")
    if "mouse" in fields:
        import input_panel
        import mousedpi
        try:
            mouse_guard.check()
            with mousedpi._LOCK:
                current = input_panel.inspect(mousedpi._mouse(fresh=True))
            if current:
                for slot in current["enabled"]:
                    rule = dict(slot=slot, **input_panel.identity(current), format=current["format"])
                    mouse_rules[_mouse_value(rule)] = rule
                choices["mouse"] = {key: f"Onboard slot {rule['slot']}" for key, rule in mouse_rules.items()}
            else:
                notes.append("No supported onboard mouse profiles found.")
        except mouse_guard.Blocked as exc:
            notes.append(str(exc))
        except Exception:
            notes.append("Mouse profiles could not be read.")
    return choices, mouse_rules, notes


def _mouse_value(rule):
    identity = json.dumps([rule.get(k) for k in ("slot", "device", "format", "unit") if k in rule])
    return sha256(identity.encode("ascii")).hexdigest()


def _record(rows, mode):
    if not _mode_name(mode) or mode == "Baseline" or not isinstance(rows["profiles"].get(mode), dict):
        raise Problem("Choose an existing mode other than Baseline.")
    return rows["profiles"][mode]


def _saved(rows, mode):
    profile = lanes._valid_profiles({mode: _record(rows, mode)})[mode]
    sound = _dict(rows["sound_profiles"].get(mode))
    mouse = _dict(rows["slot_rules"].get(mode))
    level = sound.get("volume")
    boost = profile.get("boost")
    boost = [v for v in boost[:LIMIT] if _text(v, 128)] if isinstance(boost, list) else []
    boost = list(dict.fromkeys(boost))
    values = dict(volume=level if type(level) is int and 0 <= level <= 100 else None,
                  limit_net=bool(profile.get("limit_net")), boost=boost)
    for key, value in (("output", sound.get("output")), ("input", sound.get("input")),
                       ("power_plan", profile.get("power_plan")), ("look", rows["mode_looks"].get(mode))):
        values[key] = value if _text(value, 512) else ""
    if mouse.get("desktop"):
        values["mouse"] = "desktop"
    elif type(mouse.get("slot")) is int and isinstance(mouse.get("device"), list) and len(mouse["device"]) == 3:
        device = mouse["device"]
        values["mouse"] = (_mouse_value(mouse) if all(type(x) is int for x in device[:2])
                           and _text(device[2], 128) and type(mouse.get("format")) is int else "unavailable")
    else:
        values["mouse"] = "unavailable" if mouse else ""
    return values


def _description(field, value, choices):
    if field == "volume":
        return "Keep current level" if value is None else f"{value}%"
    if field == "boost":
        return ", ".join(value) or "No apps selected"
    if field == "limit_net":
        return "Limit background traffic" if value else "Off"
    if field == "mouse" and value == "desktop":
        return "Saved desktop DPI and polling rate"
    if not value:
        return {"power_plan": "Mode default", "mouse": "No rule", "look": "No look"}.get(field, "Keep current device")
    return choices.get(field, {}).get(value, UNAVAILABLE)


def _active(mode):
    return mode in (lanes.ACTIVE, lanes.ON_MODE[0])


def state(mode=None):
    # Honor the existing profile migrations and the advanced profiles.json editor.
    lanes.profiles()
    with store._db() as con:
        rows, revision = _read(con)
    modes = [name for name, profile in rows["profiles"].items()
             if name != "Baseline" and _mode_name(name) and isinstance(profile, dict)]
    if mode is None:
        return {"modes": modes}
    saved = _saved(rows, mode)
    choices, _, notes = _catalog(LABELS)
    if _dict(rows["sound_profiles"].get(mode)).get("review_devices220"):
        notes.append("Restored audio devices are inactive. Review and save them in the Audio panel to use them.")
    for field in ("output", "input", "mouse", "power_plan", "look"):
        options = choices.setdefault(field, {})
        if saved[field] and saved[field] not in options:
            options[saved[field]] = _description(field, saved[field], choices)
    return dict(modes=modes, revision=revision, saved=saved, choices=choices, notes=notes,
                active=_active(mode), connected=_connected_labels())


def _validated(patch, saved, choices):
    edits = {}
    for field, value in patch.items():
        if field == "boost":
            if type(value) is not list or len(value) > 32:
                raise Problem("Choose up to 32 executable names.")
            names = []
            for name in value:
                if not _text(name, 104) or not tweaks.GAME_EXE.fullmatch(name) or ".." in name or name != name.strip():
                    raise Problem("Use executable names such as app.exe.")
                name = name.lower()
                if name.startswith(lanes.NEVER_TOUCH + lanes.ANTICHEAT):
                    raise Problem("Protected apps cannot be prioritized.")
                if name not in names:
                    names.append(name)
            value = names
        elif field == "limit_net":
            if type(value) is not bool:
                raise Problem(INVALID)
        elif field == "volume":
            if value is not None and (type(value) is not int or not 0 <= value <= 100):
                raise Problem("Choose an output volume from 0 to 100.")
        elif type(value) is not str or len(value) > 512:
            raise Problem(INVALID)
        elif value != saved[field] and value and value not in choices.get(field, {}):
            raise Problem("A selected option is unavailable. Reload and try again.")
        if value != saved[field]:
            edits[field] = value
    return edits


def _apply(rows, mode, edits, mouse_rules):
    sound = {"output": None, "input": None, "volume": None, **_dict(rows["sound_profiles"].get(mode))}
    changed = set()
    for field, value in edits.items():
        changed.add(field)
        key = GROUPS[field]
        if field in AUDIO:
            pending = sound.get("review_devices220")
            if isinstance(pending, list) and field in pending:
                sound["review_devices220"] = [key for key in pending if key != field]
            if field == "input":
                sound.pop("gain", None)
                sound.pop("mic_mute", None)
            sound[field] = value if field == "volume" else value or None
        elif key == "profiles":
            rows[key][mode][field] = value
        elif value:
            rows[key][mode] = mouse_rules[value] if field == "mouse" else value
        else:
            rows[key].pop(mode, None)
    if changed.intersection(AUDIO):
        if not (sound.get("input") or sound.get("output")):
            sound["calls"] = False
        if any(sound.get(k) is not None for k in (*AUDIO, "ceiling")):
            rows["sound_profiles"][mode] = sound
        else:
            rows["sound_profiles"].pop(mode, None)
    rows[APPROVAL][mode] = sorted(changed | _groups(rows[APPROVAL].get(mode)))
    return {GROUPS[field] for field in changed} | {APPROVAL}


def edit(mode, revision, patch, *, save=False, activation_lock=None):
    if (not _mode_name(mode) or type(revision) is not str or len(revision) > 256
            or type(patch) is not dict or len(patch) > len(LABELS) or not patch.keys() <= LABELS.keys()):
        raise Problem(INVALID)
    lanes.profiles()
    choices, mouse_rules, _ = _catalog(patch)
    # The desktop uses this same lock for hotkeys and automatic mode transitions.
    guard = activation_lock if save and activation_lock is not None else nullcontext()
    with guard, store._db() as con:
        if save:
            con.execute("BEGIN IMMEDIATE")
        rows, current = _read(con)
        if revision != current:
            raise Problem(STALE)
        saved = _saved(rows, mode)
        edits = _validated(patch, saved, choices)
        changes = [dict(label=LABELS[field], before=_description(field, saved[field], choices),
                        after=_description(field, value, choices)) for field, value in edits.items()]
        if "input" in edits:
            audio = _dict(rows["sound_profiles"].get(mode))
            for field, label in (("gain", "Microphone gain"), ("mic_mute", "Microphone mute")):
                if audio.get(field) is not None:
                    changes.append(dict(label=label, before="Saved override", after="Keep current"))
        if edits.keys() & set(AUDIO) and _dict(rows["sound_profiles"].get(mode)).get("calls"):
            if not any(edits.get(field, saved[field]) for field in AUDIO[:2]):
                changes.append(dict(label="Call devices", before="Use selected devices", after="Keep current devices"))
        if not save:
            return dict(changes=changes, active=_active(mode))
        if not edits:
            raise Problem("There are no changes to save.")
        if _active(mode):
            raise Problem("Turn this mode off before saving.")
        keys = _apply(rows, mode, edits, mouse_rules)
        for key in keys:
            raw = json.dumps(rows[key])
            if len(raw) > MAX_ROW:
                raise Problem("Too many saved Smart Profile settings.")
            con.execute("INSERT OR REPLACE INTO settings VALUES (?,?,?)", (key, raw, time()))
    store.WRITES[0] += 1
    return {"saved": True}


def forget(mode):
    """Clear editor-owned records after custom mode removal, leaving undo intact."""
    from mode_devices import lock
    with lock, store._db() as con:
        con.execute("BEGIN IMMEDIATE")
        rows, _ = _read(con, ("profiles", "slot_rules", APPROVAL), recovering=True)
        if mode in rows["profiles"]:
            return
        changed = False
        for key in ("slot_rules", APPROVAL):
            if mode in rows[key]:
                del rows[key][mode]
                con.execute("INSERT OR REPLACE INTO settings VALUES (?,?,?)", (key, json.dumps(rows[key]), time()))
                changed = True
    if changed:
        store.WRITES[0] += 1


def _groups(value):
    if type(value) is not list or len(value) > len(GROUPS):
        return set()
    fields = {item for item in value if type(item) is str and item in GROUPS}
    if "audio" in value:  # Earlier previews tracked audio as a single unit.
        fields.update(AUDIO)
    return fields


def _restore_audio(prior, incoming, protected):
    # An imported routing flag, volume cap or mute setting can affect local
    # endpoints even while the imported device selection awaits review.
    audio = {key: incoming[key] for key in ("input", "output", "gain", "mic_mute") if key in incoming}
    audio["calls"] = prior.get("calls") is True
    for field in ("ceiling", "mute"):
        if field in prior:
            audio[field] = prior[field]
    pending = []
    for field in AUDIO:
        if field in protected or prior.get(field) is not None:
            audio[field] = prior.get(field)
            if field == "input":
                for key in ("gain", "mic_mute"):
                    if key in prior:
                        audio[key] = prior[key]
                    else:
                        audio.pop(key, None)
            if isinstance(prior.get("review_devices220"), list) and field in prior["review_devices220"] and field != "volume":
                pending.append(field)
        elif field == "volume":
            audio[field] = None
        elif audio.get(field):
            # Retain imported endpoint preferences for review, including the
            # microphone's associated gain, without switching devices on start.
            pending.append(field)
        else:
            audio[field] = None
    audio.pop("review_devices220", None)
    if pending:
        audio["review_devices220"] = pending
    if not audio.get("input"):
        audio.pop("gain", None)
        audio.pop("mic_mute", None)
    if any(audio.get(k) is not None for k in (*AUDIO, "ceiling")):
        return audio


def restore_rows(con, source, incoming):
    """Merge only settings for restored modes. Never trust an incoming approval."""
    original, _ = _read(con, recovering=True)
    restored, _ = _read(source, KEYS[:-1])
    # The engine can activate Baseline and hand-edited names that are not
    # eligible for the editor. Apply identical protections to every mode.
    modes = set(lanes._valid_profiles(restored["profiles"]))
    local = {name: _groups(fields) for name, fields in original[APPROVAL].items()
             if name in modes and isinstance(original["profiles"].get(name), dict) and _groups(fields)}
    con.execute("UPDATE settings SET value=?, updated=? WHERE key=?", (json.dumps(
        {name: sorted(fields) for name, fields in local.items()}), time(), APPROVAL))

    def merge(key):
        data = restored[key]
        if key != "profiles":
            data = {name: value for name, value in data.items() if name in modes}
        for mode in modes:
            fields = local.get(mode, set())
            prior = original[key].get(mode) if isinstance(original["profiles"].get(mode), dict) else None
            if key == "profiles":
                for field in ("boost", "limit_net", "power_plan"):
                    if field in _dict(prior):
                        data[mode][field] = prior[field]
                    else:
                        data[mode].pop(field, None)
            elif key == "sound_profiles":
                sound = _restore_audio(_dict(prior), _dict(data.pop(mode, None)), fields)
                if sound:
                    data[mode] = sound
            elif prior is not None:
                data[mode] = prior
            else:
                data.pop(mode, None)
        raw = json.dumps(data)
        if len(raw) > MAX_ROW:
            raise ValueError("Smart Profile settings are too large.")
        return raw

    def rows():
        missing = set(KEYS[1:-1])
        for key, value, when in incoming:
            if key in KEYS[:-1]:
                value = merge(key)
                when = time()
                missing.discard(key)
            yield key, value, when
        for key in missing:
            if original[key]:
                raw = merge(key)
                if raw != "{}":
                    yield key, raw, time()

    return rows()
