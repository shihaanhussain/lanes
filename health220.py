"""Read-only Lanes Health checks with optional Device Centre context."""

from threading import Lock, Thread

import health210


DEVICE_LIMIT = 3 * 1024 + 1  # USB, monitors, headphones and AC power.
DEVICE_ID_LIMIT = 256
_DEVICE_TIMEOUT = 2.0
_device_lock = Lock()


def _devices():
    try:
        import device_events220
    except ImportError:
        return None
    return device_events220


def _valid_id(value):
    return type(value) is str and 0 < len(value) <= DEVICE_ID_LIMIT and value.isprintable()


def _choices(provider):
    rows = provider.choices() if provider else []
    if type(rows) is not list:
        return []
    devices = {}
    for row in rows:
        if type(row) is not dict:
            continue
        device_id, label = row.get("id"), row.get("label")
        if _valid_id(device_id) and type(label) is str:
            label = " ".join(label[:160].split())
            if label and label.isprintable():
                devices.setdefault(device_id, label)
                if len(devices) >= DEVICE_LIMIT:
                    break
    return [{"id": device_id, "label": label} for device_id, label in devices.items()]


def _read_devices(read, fallback):
    # A stalled optional provider must not hold resource results or spawn more workers.
    if not _device_lock.acquire(blocking=False):
        return fallback
    result = fallback

    def collect():
        nonlocal result
        try:
            result = read()
        except Exception:
            pass
        finally:
            _device_lock.release()

    try:
        worker = Thread(target=collect, daemon=True)
        worker.start()
    except (OSError, RuntimeError):
        _device_lock.release()
        return fallback
    worker.join(_DEVICE_TIMEOUT)
    return fallback if worker.is_alive() else result


def device_choices():
    return _read_devices(lambda: _choices(_devices()), [])


def _device_state(device_id):
    provider = _devices()
    # The choices list only describes connected devices. A previously selected
    # ID may have disappeared since it was offered. Check the complete snapshot.
    if provider is None:
        return "unavailable"
    present = provider.snapshot()
    if type(present) is not set or not all(map(_valid_id, present)):
        return "unavailable"
    return "present" if device_id in present else "absent"


def snapshot(device_id=""):
    """Collect existing resource evidence and, when selected, one device presence reading."""
    if type(device_id) is not str or (device_id and not _valid_id(device_id)):
        return {"status": "invalid"}
    report = health210.snapshot()
    if report["status"] != "ok":
        return report
    # Use the same limits that classified the evidence in the resource sampler.
    limits = {"cpu": health210.pc_report.CPU_HIGH, "memory": health210.pc_report.MEMORY_HIGH,
              "disk": health210.pc_report.DISK_HIGH}
    for row in report["rows"]:
        limit = limits.get(row.get("action"))
        if row.get("state") == "high" and limit is not None:
            row["evidence"] += f" Review threshold: {limit}%."
    if device_id:
        report["device"] = _read_devices(lambda: _device_state(device_id), "unavailable")
    return report
