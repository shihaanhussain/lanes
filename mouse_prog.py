"""1.42 Mouse & keyboard programming: HID++ 2.0 onboard writes, button remapping, macros and per-mode RGB.

Safety guarantees:
- Onboard flash writes ALWAYS verify CRC-16-CCITT, save an immutable backup first, and verify byte-for-byte readback.
- Primary Left/Right mouse clicks (CID 0x0050 / 0x0051) can never be unmapped.
- Macro execution never injects into protected / anti-cheat games.
"""
import hashlib, json, struct, threading, time, uuid
import mouse_guard
from pathlib import Path
import input_panel as panel, mousedpi as hid, lanes, store, device_sessions

_LOCK = threading.RLock()

F_ONBOARD = 0x8100
F_REMAP = 0x1B04
F_DEVICE_INFO = 0x0003
PROTECTED_CIDS = frozenset({0x0050, 0x0051})  # Left Click, Right Click
# Onboard profile format 8, read from a real PRO X3 SUPERSTRIKE: byte 0 and byte 1 are polling-rate indexes (one per
# connection), byte 2 the default DPI stage, byte 3 the DPI-shift stage, then five stages of X, Y (little-endian
# 16-bit) and lift-off distance. Other formats are laid out differently and are never written.
WRITE_FORMAT = 8
SECTOR = 255
REPORT_RATES = {125: 0, 250: 1, 500: 2, 1000: 3}
STAGE_AT, STAGE_LEN, STAGES = 4, 5, 5
KNOWN_CIDS = {
    0x0050: "Left Click",
    0x0051: "Right Click",
    0x0052: "Middle Click",
    0x0053: "Back",
    0x0056: "Forward",
    0x00C3: "Gesture / Action",
    0x00D7: "DPI Switch",
    0x00FD: "DPI Cycle",
}


def crc16_ccitt(data):
    """Logitech HID++ 0x8100 CRC-16-CCITT (poly 0x1021, init 0xFFFF)."""
    crc = 0xFFFF
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if (crc & 0x8000) else (crc << 1) & 0xFFFF
    return crc


def verify_profile_crc(sector_bytes):
    if not isinstance(sector_bytes, (bytes, bytearray)) or len(sector_bytes) != 255:
        return False
    want = int.from_bytes(sector_bytes[253:255], "big")
    return crc16_ccitt(sector_bytes[:253]) == want


def read_slot_sector(mouse, idx, slot):
    """Read all 255 bytes of an onboard memory profile sector (16 bytes per HID++ read)."""
    buf = bytearray()
    for offset in range(0, SECTOR - 15, 16):
        buf.extend(panel.packet(mouse, idx, 5, struct.pack(">HH", slot, offset)))
    # The mouse refuses a read that runs past the sector, so the tail is an overlapping read of its last 16 bytes.
    tail = panel.packet(mouse, idx, 5, struct.pack(">HH", slot, SECTOR - 16))
    buf.extend(tail[len(buf) - (SECTOR - 16):])
    return bytes(buf)


def _write_slot_sector(mouse, idx, slot, payload):
    if len(payload) != 255 or not verify_profile_crc(payload):
        raise ValueError("Onboard profile payload failed checksum validation.")
    # fn6: memoryAddrWrite(sector, offset, length), fn7: memoryWrite(16 bytes), fn8: memoryWriteEnd
    # Never start a sector transaction while protected. Once begun it must
    # finish uninterrupted, otherwise the mouse may have a torn profile.
    mouse_guard.check()
    panel.packet(mouse, idx, 6, struct.pack(">HHH", slot, 0, 255))
    padded = payload + b"\x00"
    for offset in range(0, 256, 16):
        panel.packet(mouse, idx, 7, padded[offset:offset + 16])
    panel.packet(mouse, idx, 8)
    readback = read_slot_sector(mouse, idx, slot)
    if readback != payload:
        raise RuntimeError("Onboard memory readback did not match written bytes.")


def _known_layout(buf):
    """Does this sector really look like format 8? Every stage must be unused or a plausible DPI."""
    if max(buf[0], buf[1]) > 6 or buf[2] >= STAGES or buf[3] >= STAGES:
        return False
    stages = [struct.unpack_from("<HHB", buf, STAGE_AT + STAGE_LEN * i) for i in range(STAGES)]
    ok = lambda v: hid.DPI_MIN <= v <= hid.DPI_MAX
    return ok(stages[0][0]) and all((x == y == 0) or (ok(x) and ok(y) and lod <= 3) for x, y, lod in stages)


def patch_onboard_profile(sector_bytes, *, dpi_steps=None, active_dpi=None, hz=None):
    """Safely update DPI stages, active stage, and report rate inside a 255-byte format 8 profile."""
    if not verify_profile_crc(sector_bytes):
        raise ValueError("Existing onboard slot checksum is invalid; refusing to modify.")
    buf = bytearray(sector_bytes)
    if not _known_layout(buf):
        raise ValueError("This mouse stores its profile in a layout Lanes does not know; refusing to modify.")
    if hz is not None:
        if hz not in REPORT_RATES:
            raise ValueError("Choose a supported onboard polling rate: 125, 250, 500, or 1000 Hz.")
        buf[0] = buf[1] = REPORT_RATES[hz]
    if active_dpi is not None:
        if type(active_dpi) is not int or not 0 <= active_dpi <= 4:
            raise ValueError("Choose default DPI stage 0 through 4.")
        buf[2] = active_dpi
    if dpi_steps is not None:
        if not isinstance(dpi_steps, list) or not 1 <= len(dpi_steps) <= 5:
            raise ValueError("Provide 1 to 5 DPI steps.")
        for i, val in enumerate(dpi_steps):
            if type(val) is not int or not hid.DPI_MIN <= val <= hid.DPI_MAX:
                raise ValueError(f"DPI step {i + 1} must be between {hid.DPI_MIN} and {hid.DPI_MAX}.")
            struct.pack_into("<HH", buf, STAGE_AT + STAGE_LEN * i, val, val)  # lift-off distance is kept
    crc = crc16_ccitt(buf[:253])
    buf[253:255] = crc.to_bytes(2, "big")
    return bytes(buf)


def _keep_live(mouse, live):
    """Writing a sector makes the mouse reload its stored DPI (seen on a PRO X3). Under desktop control the live
    DPI and polling rate belong to the user, so put them back and confirm."""
    if not live:
        return
    import polling
    if list(mouse.get_dpi() or ()) != live["dpi"]:
        mouse_guard.check()
        mouse.set_dpi(*live["dpi"])
    q = polling.query(mouse)
    if live["hz"] and q and q["current"] != live["hz"] and live["hz"] in q["choices"]:
        mouse_guard.check()
        panel.packet(mouse, q["idx"], q["fn"], bytes([q["choices"][live["hz"]]]))
    if panel.runtime_values(mouse) != live:
        raise RuntimeError("Saved to the mouse, but its live DPI could not be put back. Set DPI again in Lanes.")


def _restore_live(mouse, profile, live):
    try:
        _keep_live(mouse, live)
    except mouse_guard.Blocked:
        # Flash completion may have reloaded the first slot DPI. Retry only
        # for this device and only if the user has not since changed it.
        inherited = panel.runtime_values(mouse)
        store.put("desktop_mouse_restore", dict(device=profile["device"], before=live,
                                                inherited=inherited, activity=True))
        import mode_devices
        mode_devices.waiting.set()
        raise


def write_onboard_slot(slot, expected_profile, *, dpi_steps=None, active_dpi=None, hz=None):
    """Backup-first, CRC-verified onboard profile write with byte-for-byte readback."""
    with _LOCK, hid._LOCK:
        mouse = hid._mouse(fresh=True)
        current = panel.inspect(mouse)
        if not current or current != expected_profile or slot not in current["enabled"]:
            raise ValueError("Read onboard profiles again before writing.")
        if current["format"] != WRITE_FORMAT:
            raise ValueError("Lanes cannot write this mouse's onboard profile format yet.")
        idx = current["index"]
        before = read_slot_sector(mouse, idx, slot)
        if not verify_profile_crc(before):
            raise ValueError("Refusing to overwrite an onboard slot whose checksum cannot be verified.")
        mouse_guard.check()
        if store.get("desktop_mouse_restore"):
            raise ValueError("Restore desktop settings before programming the mouse.")
        backup_dir = lanes.HOME / "mouse_backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        updated = patch_onboard_profile(before, dpi_steps=dpi_steps, active_dpi=active_dpi, hz=hz)
        live = panel.runtime_values(mouse) if current["mode"] == 2 else None
        backup = backup_dir / f"slot-{slot}-{uuid.uuid4().hex}.bin"
        with backup.open("xb") as f:
            f.write(before)
        if backup.read_bytes() != before:
            raise RuntimeError("Could not verify the mouse backup.")
        store.put("onboard_last_backup", dict(slot=slot, device=current["device"], path=str(backup)))
        try:
            _write_slot_sector(mouse, idx, slot, updated)
        finally:
            _restore_live(mouse, current, live)
        return dict(slot=slot, backup=str(backup), verified=True)


def restore_onboard_backup(expected_profile):
    """Restore the last saved onboard profile backup and verify byte-for-byte match."""
    with _LOCK, hid._LOCK:
        rec = store.get("onboard_last_backup")
        if not rec or not Path(rec["path"]).is_file():
            raise ValueError("No saved onboard backup found.")
        mouse = hid._mouse(fresh=True)
        current = panel.inspect(mouse)
        if not current or current != expected_profile or current["device"] != rec["device"]:
            raise ValueError("Reconnect the original mouse and refresh profiles before restoring.")
        mouse_guard.check()
        if store.get("desktop_mouse_restore"):
            raise ValueError("Restore desktop settings before programming the mouse.")
        raw = Path(rec["path"]).read_bytes()
        live = panel.runtime_values(mouse) if current["mode"] == 2 else None
        try:
            _write_slot_sector(mouse, current["index"], rec["slot"], raw)
        finally:
            _restore_live(mouse, current, live)
        return dict(slot=rec["slot"], restored=True)


def _controls(mouse, idx):
    """Return the advertised control IDs, refusing ambiguous device replies."""
    count = panel.packet(mouse, idx, 0)[0]
    if count > 32:
        raise ValueError("Unsupported mouse button table.")
    result = {}
    for i in range(count):
        cid, tid, flags = struct.unpack_from(">HHB", panel.packet(mouse, idx, 1, bytes([i])))
        if not cid or cid in result:
            raise ValueError("Invalid mouse button table.")
        result[cid] = (tid, flags)
    return result


def _binding(mouse):
    # A receiver slot can be paired again with another mouse of the same model.
    # HID++ DeviceInformation, getDeviceInfo, bytes 1 through 4 identify the unit.
    # Keep both the unit ID and the path out of the UI and settings.
    idx = mouse.index(F_DEVICE_INFO)
    unit = panel.packet(mouse, idx, 0)[1:5] if idx else None
    if not unit or unit in (bytes(4), b"\xff" * 4):
        raise ValueError("Mouse identity unavailable. Remapping and Undo are disabled.")
    identity = [mouse.pid, mouse.dev, getattr(mouse.ch, "path", ""), unit.hex()]
    return hashlib.sha256(repr(identity).encode()).hexdigest()


def _mapping(mouse, idx, cid):
    rep = panel.packet(mouse, idx, 2, struct.pack(">H", cid))
    if len(rep) < 5 or int.from_bytes(rep[:2], "big") != cid:
        raise ValueError("The mouse reported a different button. Read the buttons again.")
    return int.from_bytes(rep[3:5], "big") or cid


def _undo_target(record, current):
    if not record:
        return None
    if record["after"] == current:
        return record["before"]
    # A second write could have failed before reaching the mouse.
    if record["before"] == current:
        return record.get("previous")
    return None


def list_remappable_buttons():
    """Read HID++ 0x1B04 programmable mouse controls and current remappings."""
    with _LOCK, hid._LOCK:
        mouse = hid._mouse(fresh=True)
        if not mouse or not (idx := mouse.index(F_REMAP)):
            return dict(supported=False, buttons=[], undo=False)
        controls = _controls(mouse, idx)
        binding = _binding(mouse)
        saved = store.get("button_remap_undo") or {}
        buttons = []
        for cid, (tid, flags) in controls.items():
            remap_cid = _mapping(mouse, idx, cid)
            buttons.append(dict(
                cid=cid,
                task_id=tid,
                label=KNOWN_CIDS.get(cid, f"Button 0x{cid:04X}"),
                remap=remap_cid,
                remap_label=KNOWN_CIDS.get(remap_cid, f"Control 0x{remap_cid:04X}"),
                protected=cid in PROTECTED_CIDS,
                remappable=bool(flags & 0x10) and cid not in PROTECTED_CIDS,
            ))
        for b in buttons:
            rec = saved.get(f"{binding}:{b['cid']}") or {}
            target = _undo_target(rec, b["remap"])
            b["undo"] = b["remappable"] and target in controls and target not in PROTECTED_CIDS
        return dict(supported=True, device=binding, buttons=buttons, undo=any(b["undo"] for b in buttons))


def remap_button(cid, target_cid=None, undo=False, expected=None):
    """Only change controls reported by the connected mouse, with device-bound Undo."""
    with _LOCK, hid._LOCK:
        mouse = hid._mouse(fresh=True)
        if not mouse or not (idx := mouse.index(F_REMAP)):
            raise ValueError("Connected mouse does not expose HID++ button remapping.")
        if type(cid) is not int or cid in PROTECTED_CIDS:
            raise ValueError("Left and Right mouse clicks are protected and cannot be remapped.")
        mouse_guard.check()
        controls = _controls(mouse, idx)
        if cid not in controls or not controls[cid][1] & 0x10:
            raise ValueError("This button cannot be remapped on this mouse.")
        binding = _binding(mouse)
        key = f"{binding}:{cid}"
        saved = store.get("button_remap_undo") or {}
        before_target = _mapping(mouse, idx, cid)
        if expected is not None and expected != dict(device=binding, remap=before_target):
            raise ValueError("The mouse or its mapping changed. Read the buttons again.")
        if before_target not in controls or before_target in PROTECTED_CIDS:
            raise ValueError("This button has an unknown mapping that Lanes cannot restore.")
        previous = _undo_target(saved.get(key), before_target)
        if undo:
            if previous is None:
                raise ValueError("Button mapping changed outside Lanes. Refresh first.")
            target_cid = previous
        if type(target_cid) is not int or target_cid not in controls or target_cid in PROTECTED_CIDS:
            raise ValueError("Choose a valid target control ID.")
        if target_cid == before_target:
            raise ValueError("This assignment is already active.")
        # fn3: setCtrlIdReporting(cid, flags, remap). Flags 0 leaves diversion alone. A remap of 0 means "keep the
        # current mapping", so a button goes back to normal by being mapped to itself.
        payload = struct.pack(">HBH", cid, 0, target_cid)
        mouse_guard.check()
        if not undo:
            # Keep the recovery record even when a device accepts the write then disconnects.
            saved[key] = dict(before=before_target, after=target_cid, previous=previous)
            store.put("button_remap_undo", saved)
        if _binding(mouse) != binding:
            raise ValueError("Mouse changed before the write. Read the buttons again.")
        mouse_guard.check()
        panel.packet(mouse, idx, 3, payload)
        actual = _mapping(mouse, idx, cid)
        if _binding(mouse) != binding:
            raise RuntimeError("Mouse changed during verification. Reconnect the original mouse and refresh.")
        if actual != target_cid:
            raise RuntimeError("Mouse did not confirm the button remap. Read the buttons again.")
        if undo:
            saved.pop(key, None)
        else:
            saved[key].pop("previous", None)
        store.put("button_remap_undo", saved)
        return dict(cid=cid, remap=actual, undo=not undo)


# --- Safe timed multi-step macros (never inject into protected games) -------
ALLOWED_MACRO_KINDS = ("action", "delay")
MAX_MACRO_STEPS = 16
MAX_MACRO_DELAY_MS = 5000
PORTABLE_ACTIONS = ("show", "quick", "meter", "media", "previous", "next")
_RUN = threading.Lock()
_CANCEL = threading.Event()


def preview_macro(raw):
    """Decode one inert, bounded macro. No settings, device IDs, hotkeys or executable code."""
    def fields(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("Duplicate fields in macro file.")
        return result
    if not isinstance(raw, str) or len(raw) > 16384:
        raise ValueError("Choose a Lanes macro file up to 16 KiB.")
    try:
        if len(raw.encode("utf-8")) > 16384:
            raise ValueError("Macro file exceeds 16 KiB.")
        obj = json.loads(raw, object_pairs_hook=fields)
    except (RecursionError, json.JSONDecodeError, UnicodeError) as exc:
        raise ValueError("Invalid macro file.") from exc
    if (not isinstance(obj, dict) or set(obj) != {"format", "name", "steps"}
            or obj["format"] != "lanes-macro-v1"):
        raise ValueError("Choose a Lanes macro file.")
    name, steps = validate_macro(obj["name"], obj["steps"], PORTABLE_ACTIONS)
    if steps != obj["steps"]:
        raise ValueError("Unexpected macro fields.")
    return dict(name=name, steps=steps)


def cancel_macro():
    if _RUN.locked():
        _CANCEL.set()
        return True
    return False


def validate_macro(name, steps, allowed_actions):
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 40:
        raise ValueError("Enter a macro name up to 40 characters.")
    if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_MACRO_STEPS:
        raise ValueError(f"A macro needs 1 to {MAX_MACRO_STEPS} steps.")
    clean = []
    for step in steps:
        if not isinstance(step, dict) or not isinstance(step.get("kind"), str) or step["kind"] not in ALLOWED_MACRO_KINDS:
            raise ValueError("Invalid macro step.")
        if step["kind"] == "delay":
            ms = step.get("ms")
            if type(ms) is not int or not 10 <= ms <= MAX_MACRO_DELAY_MS:
                raise ValueError(f"Delay must be 10 to {MAX_MACRO_DELAY_MS} ms.")
            clean.append(dict(kind="delay", ms=ms))
        else:
            act = step.get("action")
            if not isinstance(act, str) or act not in allowed_actions:
                raise ValueError("Choose a valid Lanes action for each macro step.")
            clean.append(dict(kind="action", action=act))
    if any(not c.isprintable() for c in name) or not any(x["kind"] == "action" for x in clean):
        raise ValueError("Use a printable name and include an action.")
    return name.strip(), clean


def macros(name=None, steps=None, delete=False):
    """Read, save, or delete validated multi-step Lanes macros."""
    with _LOCK:
        saved = store.get("lanes_macros", {})
        if name is not None:
            if not isinstance(name, str):
                raise ValueError("Enter a macro name.")
            key = name.strip()
            if delete:
                saved.pop(key, None)
            else:
                key, clean = validate_macro(key, steps, PORTABLE_ACTIONS)
                saved[key] = clean
            store.put("lanes_macros", saved)
        return dict(saved)


def run_macro(name, runner, *, protected_active=None, sleep_fn=time.sleep):
    """Execute a saved Lanes macro unless a protected anti-cheat game is active."""
    if protected_active is None:
        protected_active = bool(lanes.ON_MODE[0] in ("Gaming", "Baseline"))
    if protected_active:
        raise RuntimeError("Macros are paused during Gaming/protected sessions for anti-cheat safety.")
    mouse_guard.check()
    saved = store.get("lanes_macros", {})
    steps = saved.get(name)
    if not steps:
        raise ValueError("Macro not found.")
    # Old mode macros remain usable. Imports can never name an activity or deactivate one.
    allowed = set(PORTABLE_ACTIONS) | {"off"}
    if any(isinstance(s, dict) and str(s.get("action", "")).startswith("mode:") for s in steps):
        allowed.update("mode:" + m for m in lanes.profiles())
    _, steps = validate_macro(name, steps, allowed)
    if not _RUN.acquire(blocking=False):
        raise RuntimeError("A macro is already running.")
    try:
        _CANCEL.clear()
        return _execute(steps, runner, sleep_fn)
    finally:
        _RUN.release()


def _execute(steps, runner, sleep_fn):
    executed = []
    for step in steps:
        if _CANCEL.is_set():
            raise RuntimeError("Macro stopped.")
        if step["kind"] == "delay":
            wait = step["ms"] / 1000.0
            if sleep_fn is time.sleep:
                if _CANCEL.wait(wait):
                    raise RuntimeError("Macro stopped.")
            else:
                sleep_fn(wait)
        else:
            mouse_guard.check()
            if lanes.ON_MODE[0] in ("Gaming", "Baseline"):
                raise RuntimeError("Macros are paused during Gaming/protected sessions for anti-cheat safety.")
            if _CANCEL.is_set():
                raise RuntimeError("Macro stopped.")
            runner(step["action"])
            executed.append(step["action"])
    return executed


# --- Per-mode Windows LampArray RGB profiles --------------------------------
def rgb_profiles(mode=None, device_key=None, color=None):
    """Save or clear per-mode RGB colors applied through Windows Dynamic Lighting (LampArray)."""
    import re
    with _LOCK:
        saved = store.get("rgb_mode_profiles", {})
        if mode is not None:
            if mode not in lanes.profiles() or mode == "Baseline":
                raise ValueError("Choose an activity other than Baseline.")
            if color is None:
                saved.pop(mode, None)
            else:
                if not isinstance(device_key, str) or not device_key:
                    raise ValueError("Select a Dynamic Lighting device.")
                if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
                    raise ValueError("Choose a valid #RRGGBB color.")
                saved[mode] = dict(key=device_key, color=color.upper())
            store.put("rgb_mode_profiles", saved)
        return dict(saved)


def apply_mode_rgb(old_mode, new_mode):
    """Apply saved LampArray RGB color for new_mode and release on exit."""
    with _LOCK:
        saved = store.get("rgb_mode_profiles", {})
        prev = saved.get(old_mode)
        nxt = saved.get(new_mode)
        if prev and (not nxt or nxt["key"] != prev["key"]):
            device_sessions.request(device_sessions.lighting, prev["key"], None)
        if nxt:
            mouse_guard.check()
            device_sessions.request(device_sessions.lighting, nxt["key"], nxt["color"])
