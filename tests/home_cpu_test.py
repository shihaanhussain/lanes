"""Exercise the Home memory bridge with synthetic Windows process tables only."""
import os
from pathlib import Path
import runpy
import sys
import tempfile
from unittest.mock import patch

src = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(src))

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    os.environ.update(LANES_HOME=tmp, LANES_DB=str(Path(tmp) / "lanes.db"))
    import lanes
    api = runpy.run_path(str(src / "lanes_app.pyw"))["API"]

    rows = {
        1: ("own.exe", 100), 2: ("valorant.exe", 88), 3: ("vgc.exe", 99),
        4: ("system", 4), 5: ("browser.exe", 2), 6: ("Browser.exe", 3),
        7: ("helper.exe", 4), 8: ("editor.exe", 4), 9: ("small.exe", 1),
        10: ("python.exe", 6), 11: ("tiny.exe", .001),
    }
    table = {pid: (name, 0, int(gb * lanes.GB)) for pid, (name, gb) in rows.items()}
    with patch.object(lanes, "_snapshot", return_value=table) as snapshot, \
            patch.object(lanes, "_windows_by_pid", return_value={8}), \
            patch.object(lanes, "_own_tree", return_value={1}), \
            patch.object(lanes, "riot_pids"), patch.object(lanes, "_RIOT", [None, set()]), \
            patch.object(lanes, "_closable", side_effect=lambda pid, name: pid not in {3, 4}), \
            patch.object(lanes, "_ico", return_value="icon") as icon, \
            patch.object(lanes.psutil, "Process"), patch.object(lanes.psutil, "cpu_count", return_value=8), \
            patch.object(lanes, "_script_id", return_value=("edit.py", "script", "")), \
            patch.object(lanes.time, "sleep") as sleep:
        full = api.apps()
        assert snapshot.call_count == 2 and icon.called and sleep.called
        snapshot.reset_mock()
        icon.reset_mock()
        sleep.reset_mock()
        summary = api.home_memory()
        snapshot.assert_called_once_with()
        icon.assert_not_called()
        sleep.assert_not_called()
        ranked = sorted(full["apps"] + full["system"], key=lambda r: -r["ram"])[:5]
        assert summary == [{k: r.get(k) for k in ("label", "kind", "ram", "n")} for r in ranked]
        assert [r["label"] for r in summary] == ["python: edit.py", "browser", "editor", "helper", "system"]
        assert summary[1]["n"] == 2 and summary[2]["kind"] == "window"
        snapshot.return_value = {11: table[11]}
        assert api.home_memory() == []
