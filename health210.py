"""On-demand, read-only evidence for the Lanes Health panel."""
import ctypes
from string import ascii_uppercase
from threading import Lock, Thread

import psutil

import pc_report

_sample_lock = Lock()
_disk_lock = Lock()
_DISK_TIMEOUT = 2.0
_DRIVE_FIXED = 3
_FILE_READ_ONLY_VOLUME = 0x00080000
_GIB = 2**30


def _read(probe):
    try:
        return probe()
    except (OSError, RuntimeError, UnicodeError, psutil.Error):
        return None


def _pressure(label, value, threshold, evidence, advice, action):
    if value is None:
        return dict(label=label, state="unavailable", evidence="Reading unavailable.")
    row = dict(label=label, state="normal", evidence=evidence)
    if value >= threshold:
        row.update(state="high", advice=advice, action=action)
    return row


def _volume_name(api, root):
    name = ctypes.create_unicode_buffer(64)
    if not api.GetVolumeNameForVolumeMountPointW(root, name, len(name)):
        return None
    return name.value


def _capacity(api, root):
    # Drive letters can be reassigned. Check and query the same local volume GUID.
    volume = _volume_name(api, root)
    if not volume or api.GetDriveTypeW(volume) != _DRIVE_FIXED:
        return None
    flags = ctypes.c_ulong()
    if not api.GetVolumeInformationW(volume, None, 0, None, None, ctypes.byref(flags), None, 0):
        return None
    if flags.value & _FILE_READ_ONLY_VOLUME:
        return None
    free, total = ctypes.c_ulonglong(), ctypes.c_ulonglong()
    # Both outputs are scoped to this caller. The last output ignores quotas.
    if not api.GetDiskFreeSpaceExW(volume, ctypes.byref(free), ctypes.byref(total), None):
        return None
    if not total.value or free.value > total.value or _volume_name(api, root) != volume:
        return None
    return (total.value - free.value) * 100 / total.value, free.value


def _scan_drives():
    api = ctypes.WinDLL("kernel32")
    mask = api.GetLogicalDrives()
    rows = []
    for index, letter in enumerate(ascii_uppercase):
        root = letter + ":\\"
        if not mask & (1 << index) or api.GetDriveTypeW(root) != _DRIVE_FIXED:
            continue
        usage = _read(lambda: _capacity(api, root))
        rows.append(_pressure(
            f"Disk {root[:2]}", usage[0] if usage else None, pc_report.DISK_HIGH,
            f"{usage[0]:.1f}% of your space used, {usage[1] / _GIB:.1f} GiB free." if usage else "",
            "Low free space can slow work that needs temporary files. Select this drive in Disk space "
            "to review large files you recognize. Back up important files before making changes.",
            "disk",
        ))
    return rows


def _drive_rows():
    # A driver can block a native call indefinitely. Allow only one outstanding
    # scan and discard late results so a retry never presents a stale sample.
    unavailable = [dict(label="Disk space", state="unavailable", evidence="No fixed drive readings available.")]
    if not _disk_lock.acquire(blocking=False):
        return unavailable
    rows = []

    def collect():
        try:
            rows.extend(_read(_scan_drives) or [])
        finally:
            _disk_lock.release()

    try:
        worker = Thread(target=collect, daemon=True)
        worker.start()
    except (OSError, RuntimeError):
        _disk_lock.release()
        return unavailable
    worker.join(_DISK_TIMEOUT)
    return unavailable if worker.is_alive() or not rows else rows


def snapshot():
    """One bounded CPU sample per process at a time. No arguments, persistence or mutations."""
    if not _sample_lock.acquire(blocking=False):
        return {"status": "busy"}
    try:
        cpu = _read(lambda: psutil.cpu_percent(interval=pc_report.CPU_SAMPLE_SECONDS))
        memory = _read(psutil.virtual_memory)
        duration = pc_report.CPU_SAMPLE_SECONDS
        rows = [
            _pressure(
                "Processor", cpu, pc_report.CPU_HIGH,
                f"{cpu:g}% average CPU use over {duration:g} seconds." if cpu is not None else "",
                "High CPU use can make other apps slow to respond. Review busy apps, save your work, "
                "then close any app you recognize and can reopen later.", "cpu",
            ),
            _pressure(
                "Memory", memory.percent if memory else None, pc_report.MEMORY_HIGH,
                f"{memory.percent:g}% in use, {memory.available / _GIB:.1f} GiB available." if memory else "",
                "With little memory available, Windows may move some work to disk. Review open apps, "
                "save your work, then close apps you can reopen later.", "memory",
            ),
        ]
        rows.extend(_drive_rows())
        count = _read(pc_report.startup_review_count)
        if count is None:
            rows.append(dict(label="Startup apps", state="unavailable", evidence="Reading unavailable."))
        else:
            evidence = f"Enabled entries you can review: {count}. This can affect sign-in time."
            row = dict(label="Startup apps", state="context", evidence=evidence)
            if count:
                row.update(advice="If sign-in is slow, switch off only an app you recognize and rarely need "
                           "at startup. You can switch it back on in the same list.", action="startup")
            rows.append(row)
        return {"status": "ok", "rows": rows}
    finally:
        _sample_lock.release()
