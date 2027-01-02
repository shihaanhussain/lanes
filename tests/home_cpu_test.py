"""Exercise Home sampling with synthetic Windows process tables and hardware readings."""
import ctypes
import os
from pathlib import Path
import runpy
import struct
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

src = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(src))

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    os.environ.update(LANES_HOME=tmp, LANES_DB=str(Path(tmp) / "lanes.db"))
    import lanes
    app = runpy.run_path(str(src / "lanes_app.pyw"))
    api = app["API"]

    rows = {
        1: ("own.exe", 100), 2: ("valorant.exe", 88), 3: ("vgc.exe", 99),
        4: ("system", 4), 5: ("browser.exe", 2), 6: ("Browser.exe", 3),
        7: ("helper.exe", 4), 8: ("editor.exe", 4), 9: ("small.exe", 1),
        10: ("python.exe", 6), 11: ("tiny.exe", .001),
    }
    table = {pid: (name, 0, int(gb * lanes.GB)) for pid, (name, gb) in rows.items()}
    with patch.object(lanes, "_snapshot", return_value=table) as snapshot, \
            patch.object(lanes, "_windows_by_pid", return_value={8}), \
            patch.object(lanes, "_own_tree", return_value={1}) as own, \
            patch.object(lanes.os, "getpid", return_value=1), \
            patch.object(lanes, "riot_pids"), patch.object(lanes, "_RIOT", [None, set()]), \
            patch.object(lanes, "_ordinary_image", side_effect=lambda pid, name: pid not in {3, 4}), \
            patch.object(lanes, "_session", return_value=7) as session, \
            patch.object(lanes, "_ico", return_value="icon") as icon, \
            patch.object(lanes.psutil, "Process"), patch.object(lanes.psutil, "cpu_count", return_value=8), \
            patch.object(lanes, "_script_id", return_value=("edit.py", "script", "")), \
            patch.object(lanes.time, "sleep") as sleep:
        full = api.apps()
        assert snapshot.call_count == 2 and icon.called and sleep.called
        snapshot.reset_mock()
        own.reset_mock()
        icon.reset_mock()
        sleep.reset_mock()
        assert session.called
        session.reset_mock()
        family = {pid: row + (0, 100, 7) for pid, row in table.items()}
        family[12] = ("webview.exe", 0, 10 * lanes.GB, 1, 110, 7)
        family[13] = ("renderer.exe", 0, 11 * lanes.GB, 12, 120, 7)
        family[8] = table[8] + (1, 90, 7)  # Older than its apparent parent after PID reuse.
        snapshot.return_value = family
        summary = api.home_memory()
        snapshot.assert_called_once_with(family=True, include_session=True)
        session.assert_not_called()
        own.assert_not_called()
        icon.assert_not_called()
        sleep.assert_not_called()
        ranked = sorted(full["apps"] + full["system"], key=lambda r: -r["ram"])[:5]
        assert summary == [{k: r.get(k) for k in ("label", "kind", "ram", "n")} for r in ranked]
        assert [r["label"] for r in summary] == ["python: edit.py", "browser", "editor", "helper", "system"]
        assert summary[1]["n"] == 2 and summary[2]["kind"] == "window"
        family[6] = family[6][:-1] + (8,)
        snapshot.return_value = {pid: family[pid] for pid in (1, 5, 6)}
        browsers = api.home_memory()
        assert [(row["ram"], row["kind"]) for row in browsers] == [(3, None), (2, "background")]
        session.assert_not_called()
        snapshot.return_value = {1: family[1], 11: family[11]}
        assert api.home_memory() == []
        snapshot.return_value = {}
        assert api.home_memory() == []
        own.assert_not_called()

    # A busy machine can exceed the initial buffer. Only the size carries over.
    scans = []

    def query(kind, buffer, size, required):
        assert kind == 5
        scans.append(size)
        ctypes.cast(required, ctypes.POINTER(ctypes.c_ulong))[0] = 2 << 20
        if size < 2 << 20:
            return 0xC0000004
        struct.pack_into("<Q", buffer, 80, 101)
        struct.pack_into("<I", buffer, 100, 37)
        struct.pack_into("<Q", buffer, 144, len(scans) * lanes.GB)
        return 0

    nt = SimpleNamespace(NtQuerySystemInformation=query)
    with patch.object(lanes.ctypes, "windll", SimpleNamespace(ntdll=nt)), \
            patch.object(lanes, "_snapshot_bytes", 1 << 20):
        assert lanes._snapshot()[101][2] == 2 * lanes.GB
        assert lanes._snapshot()[101][2] == 3 * lanes.GB
        assert len(scans) == 3 and scans[1] == scans[2]
        assert lanes._snapshot(family=True, include_session=True)[101][5] == 37
        nt.NtQuerySystemInformation = lambda *_: 1
        assert lanes._snapshot() == {}

    # The engine still follows the previous app through Lanes and its child windows.
    # A child older than our process belongs to the prior owner of the same PID.
    entries = [(80, 0, 100), (81, 80, 110), (82, 81, 120), (83, 80, 90)]

    def basic(kind, buffer, size, required):
        assert kind == 252
        ctypes.cast(required, ctypes.POINTER(ctypes.c_ulong))[0] = 48 * len(entries)
        for i, row in enumerate(entries):
            step = 48 if i + 1 < len(entries) else 0
            struct.pack_into("<I4xQQQ", buffer, i * 48, step, *row)
        return 0

    nt.NtQuerySystemInformation = basic
    with patch.object(lanes.ctypes, "windll", SimpleNamespace(ntdll=nt)), \
            patch.object(lanes, "_own_tree", return_value={80, 81, 82}) as fallback, \
            patch.object(lanes.os, "getpid", return_value=80), \
            patch.object(lanes, "foreground_pid", return_value=80) as front, \
            patch.object(lanes.psutil, "pid_exists", return_value=True) as exists, \
            patch.object(lanes.time, "monotonic", return_value=10) as clock, \
            patch.object(lanes, "_OWN", [0, set()]), patch.object(lanes, "_FRONT", [70]):
        assert lanes.front_pid() == 70 and lanes._OWN[0] == 0
        front.return_value = 82
        assert lanes.front_pid() == 70 and lanes._OWN[1] == {80, 81, 82}
        front.return_value = 83
        assert lanes.front_pid() == 83
        entries[3] = (83, 81, 130)
        front.return_value = 84
        assert lanes.front_pid() == 84
        front.return_value = 83
        clock.return_value += 6
        assert lanes.front_pid() == 84
        fallback.assert_not_called()
        exists.return_value = False
        assert lanes.front_pid() == 83
        entries.clear()  # Incomplete reply
        assert lanes._front_tree() == fallback.return_value
        nt.NtQuerySystemInformation = lambda *_: 0xC0000003  # Older Windows
        assert lanes._front_tree() == fallback.return_value and fallback.call_count == 2
        del nt.NtQuerySystemInformation
        assert lanes._front_tree() == fallback.return_value and fallback.call_count == 3

    # Each state response has one consistent RAM reading and one engine snapshot, even when stopped.
    readings = [SimpleNamespace(total=gb * lanes.GB, available=lanes.GB, percent=50) for gb in (8, 16)]
    with patch.object(lanes.psutil, "virtual_memory", side_effect=readings) as ram, \
            patch.object(lanes, "load", return_value={}) as load, patch.object(lanes, "profiles", return_value={}), \
            patch.object(app["tweaks"], "admin_ready", return_value=False), \
            patch.object(app["tweaks"], "can_admin", return_value=False), \
            patch.multiple(app["hw"], gpu=lambda: None, cpu=lambda: 0, heat=lambda _: {}, vram_pressure=lambda _: None):
        for gb in (8, 16):
            kpi = api.state()["kpi"]
            assert kpi["ram_total"] == gb and kpi["reserve"] == gb / 4
        assert ram.call_count == 2
        assert sum(call.args[0] == lanes.STATE for call in load.call_args_list) == 2
