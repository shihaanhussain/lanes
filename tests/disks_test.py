"""Drive health with stand-in Windows readings, admin replies and tray notifications.
Usage: py disks_test.py <lanes dir> <work dir>"""
import importlib.machinery, importlib.util, os, sys, tempfile, time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

scratch = tempfile.TemporaryDirectory(prefix="lanes-disks-")
os.environ["LANES_HOME"] = scratch.name
os.environ["LANES_DB"] = str(Path(scratch.name) / "lanes.db")
SRC = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(SRC))
import disks, store, tweaks, cleaner

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))


D = {"id": "1", "name": "SSD", "media": "SSD", "bus": "NVMe", "health": "Healthy", "status": ["OK"], "size": 1, "letters": ["C:"]}
H = {**D, "id": "0", "media": "HDD"}
real_ps = disks._ps
disks._ps = Mock(return_value=[D, {**H, "letters": ["E:", None, "E:", "invalid"]}, {**D, "id": "2", "letters": [None]}])
listed = disks.drives()
check("drive letters are normalized and unlettered drives still appear", [d["letters"] for d in listed] == [["C:"], ["E:"], []])
check("a healthy new drive is good", disks.judge(D, {"wear": 3, "temp": 40}) == ("good", []))
check("no readings: Windows' verdict alone", disks.judge(D, None)[0] == "good")
check("Windows' warning is passed on", disks.judge({**D, "health": "Warning"}, None)[0] == "watch")
check("a failing drive says back up now", disks.judge({**D, "health": "Unhealthy"}, None)[0] == "bad"
      and "Back up" in disks.judge({**D, "health": "Unhealthy"}, None)[1][0])
check("an odd status is shown", "Degraded" in " ".join(disks.judge({**D, "status": ["Degraded"]}, None)[1]))
check("a worn SSD is watched", disks.judge(D, {"wear": 75})[0] == "watch")
check("an SSD near the end is flagged", disks.judge(D, {"wear": 95})[0] == "bad")
check("wear means nothing for a hard drive", disks.judge(H, {"wear": 95})[0] == "good")
check("a hot SSD is watched at 70 °C", disks.judge(D, {"temp": 70})[0] == "watch" and disks.judge(D, {"temp": 60})[0] == "good")
check("a hard drive is hot sooner", disks.judge(H, {"temp": 56})[0] == "watch")
check("uncorrected errors are flagged", disks.judge(D, {"read_err": 1})[0] == "watch" and disks.judge(D, {"write_err": 11})[0] == "bad")

raw = {"1": {"temp": 40, "wear": 3, "hours": 100, "evil": "x", "read_err": "rm -rf"}, "../x": {"temp": 1}, "2": "nope"}
c = disks.clean_counters(raw)
check("only known number readings pass", c == {"1": {"temp": 40, "temp_max": None, "wear": 3, "hours": 100, "read_err": None,
                                                    "write_err": None, "starts": None, "read_lat": None, "write_lat": None}}, c)

t0 = time.mktime((2025, 1, 15, 12, 0, 0, 0, 0, -1))  # Both readings on one local date.
disks.remember({"1": {"wear": 3, "hours": 10, "temp": 40}}, now=t0)
disks.remember({"1": {"wear": 4, "hours": 80, "temp": 41}}, now=t0 + 3600)
disks.remember({"1": {"wear": 5, "hours": 90, "temp": 42}}, now=t0 + 2 * 86400)
h = store.get("disk_hist")["1"]
check("one history point a day", len(h) == 2 and h[0][1] == 4 and h[1][1] == 5, h)
check("the last reading is kept", store.get("disk_last")["1"]["wear"] == 5)
for i in range(disks.HIST_MAX + 10):
    disks.remember({"1": {"wear": 5}}, now=t0 + (3 + i) * 86400)
check("history stays short", len(store.get("disk_hist")["1"]) == disks.HIST_MAX)

# the Api: stand-in admin task, nothing sent
spec = importlib.util.spec_from_loader("lanes_app", importlib.machinery.SourceFileLoader("lanes_app", str(SRC / "lanes_app.pyw")))
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)
api = app.Api()
asked = []
cleaner.is_admin = lambda: False
tweaks.admin_ready = lambda fresh=False: True
tweaks.can_admin = lambda: True
first = D["id"]
tweaks.admin = lambda cmd, wait=15, **k: (asked.append(cmd), {"ok": True, "counters": {first: {"temp": 44, "wear": 2, "hours": 500}}})[1]
store.put("disk_last", {})
r = api.disk_health()
check("readings come from the admin task", asked == ["disk_health"] and next(d for d in r["drives"] if d["id"] == first)["c"]["temp"] == 44, r.get("why"))
api.disk_health()
check("not asked again within 6 hours", asked == ["disk_health"])
api.disk_health(True)
check("Read again asks again", asked == ["disk_health", "disk_health"])
tweaks.admin = lambda cmd, wait=15, **k: {"ok": False, "why": "unknown command"}
check("an old admin helper asks for an update", api.disk_health(True)["why"] == "update")
tweaks.admin = lambda cmd, wait=15, **k: None
check("no answer in time says so", api.disk_health(True)["why"] == "busy")
check("the last reading is still shown", next(d for d in api.disk_health(True)["drives"] if d["id"] == first)["c"]["temp"] == 44)
tweaks.admin_ready = lambda fresh=False: False
check("no admin tweaks: asks to turn them on", api.disk_health(True)["why"] == "admin")

# A Windows disk number is only a slot. Replacements, duplicates, and noisy providers.
alerts = disks.HealthAlerts()
send = Mock(return_value=True)
failed = {**D, "health": "Unhealthy"}
alerts.observe([D, failed, D], send)
check("a contradictory sample keeps the worst verdict", send.call_count == 1)
alerts.observe([{**D, "health": "Unknown"}], send)
alerts.observe([failed], send)
check("unknown health alone keeps a weak identity present", send.call_count == 1)
alerts.observe([], send)
alerts.observe([failed], send)
check("a same-model replacement without a serial warns after absence", send.call_count == 2)
alerts.observe([{**failed, "name": "Replacement"}], send)
check("a replacement in the same slot can warn", send.call_count == 3)
alerts = disks.HealthAlerts()
send.reset_mock()
failed["_identity"] = 123
alerts.observe([{**D, "id": str(i)} for i in range(256)] + [{**failed, "id": "256"}], send)
check("a warning after 256 rows is included", send.call_count == 1)
alerts.observe([{**failed, "id": str(i)} for i in range(256)], send)
alerts.observe([{**failed, "id": "256"}], send)
check("a warning is not evicted at 256 entries", send.call_count == 2)
alerts = disks.HealthAlerts()
send.reset_mock()
try:
    for serial in ("sample-A", "sample-B", "sample-B"):
        with patch.object(disks, "_ps", return_value=[{"letters": 1, "status": 5}, None,
                {**failed, "identity": serial}]):
            alerts.observe(disks.drives(), send)
            check("drive identity stays out of the page", serial not in str(disks.report()))
    check("identical replacement models warn separately despite malformed neighbors", send.call_count == 2)
except (AttributeError, TypeError):
    check("malformed neighbors leave the probe usable", False)

# The existing chip probe also feeds alerts. Hold its worker until the fixture releases it.
queued = []
tray = Mock()
clock = [100.0]
D["_identity"] = 123
warning, unhealthy = {**D, "health": "Warning"}, {**D, "health": "Unhealthy"}
disk_last, disk_hist = store.get("disk_last"), store.get("disk_hist")
store.put("ui", {"theme": "dark"})
api._load_drive_alerts()
restored = app.Api()
with patch.object(app, "threading", SimpleNamespace(Thread=lambda *, target, daemon:
        SimpleNamespace(start=lambda: queued.append(target)))), patch.object(app, "TRAY", [tray]), \
        patch.object(app.lanes, "ACTIVE", None), patch.object(app.time, "monotonic", lambda: clock[0]), \
        patch.object(disks, "start_probe") as launch, patch.object(disks, "drives", return_value=[warning]) as probe:
    def dispatch():
        check("PowerShell dispatch serialized against disable", api._drive_lock.locked())
        return object()

    launch.side_effect = dispatch
    api._drive_alert_tick()
    check("default off schedules no extra drive read", api.disk_alerts() is False and not queued)
    try:
        api.disk_alerts("true")
    except ValueError:
        refused = True
    else:
        refused = False
    check("non-boolean alert setting is refused", refused and api.disk_alerts() is False)
    api.disk_alerts(True)
    restored._load_drive_alerts()
    check("opt-in does not rewrite other UI preferences", restored.disk_alerts() is True
          and store.get("ui") == {"theme": "dark"})
    with patch.object(app.lanes, "ACTIVE", "Focus"):
        api._drive_alert_tick()
    with patch.object(app, "TRAY", []):
        api._drive_alert_tick()
    check("alerts wait for the tray and a quiet-mode exit", not queued)
    api._drive_alert_tick()
    api._drives_level()
    check("tray and chip share a single read", len(queued) == 1)
    queued.pop()()
    api._drive_alert_tick()
    check("initial warning goes to the tray and the read is throttled", not queued and probe.call_count == 1
          and tray.notify.call_count == 1 and "New drive warnings" in tray.notify.call_args.args[0]
          and api._drives_level()["level"] == "watch")

    def sample(rows=None, error=None):
        clock[0] += disks.ALERT_INTERVAL
        probe.return_value, probe.side_effect = rows, error
        api._drive_alert_tick()
        queued.pop()()

    sample(error=OSError("query failed"))
    clock[0] += disks.ALERT_RETRY - 1
    api._drive_alert_tick()
    check("failed query backs off instead of spinning", not queued)
    clock[0] += 1
    api._drive_alert_tick()
    check("failed query retried after one minute", len(queued) == 1)
    probe.side_effect = None
    probe.return_value = [warning]
    queued.pop()()
    sample([])
    sample([{**D, "health": "Unknown"}])
    sample([warning, warning])
    check("failed, absent and unknown readings keep the current warning deduplicated", tray.notify.call_count == 1)
    sample([unhealthy])
    check("an upgrade to failing alerts again", tray.notify.call_count == 2 and "Back up" in tray.notify.call_args.args[0])
    sample([warning])
    check("a lower severity does not repeat the alert", tray.notify.call_count == 2)
    # Healthy with a stale counter that would still flag this drive in the chip.
    store.put("disk_last", {D["id"]: {"wear": 99, "t": t0}})
    sample([D])
    check("cached SSD wear does not trigger a tray alert", tray.notify.call_count == 2)
    store.put("disk_last", disk_last)
    sample([warning])
    check("recovery rearms a later warning", tray.notify.call_count == 3)
    clock[0] += disks.ALERT_INTERVAL
    probe.return_value = [unhealthy]
    api._drive_alert_tick()
    with patch.object(app.lanes, "ACTIVE", "Gaming"):
        queued.pop()()
    check("a read finishing while a mode is active is silent", tray.notify.call_count == 3)
    api._drive_alert_tick()
    check("a read skipped by Gaming does not delay the next eligible tick", len(queued) == 1)
    if not queued:
        clock[0] += disks.ALERT_INTERVAL
        api._drive_alert_tick()
    def gaming_during_read(process):
        check("waiting for PowerShell does not block settings", not api._drive_lock.locked())
        app.lanes.ACTIVE = "Gaming"
        return [unhealthy]

    probe.side_effect = gaming_during_read
    queued.pop()()
    api._drives_level()
    check("an interrupted read refreshes the chip without a notification or extra chip read",
          not queued and tray.notify.call_count == 3)
    app.lanes.ACTIVE = None
    probe.side_effect = None
    api._drive_alert_tick()
    check("a mode that starts during the query leaves the alert due", len(queued) == 1)
    queued.pop()()
    check("the deferred failure reaches the tray", tray.notify.call_count == 4)
    sample([D])
    with patch.object(app, "notify", return_value=False):
        sample([warning])
    api._drive_alert_tick()
    check("a mode suppressing delivery at the last instant leaves the warning due", len(queued) == 1)
    queued.pop()()
    check("the suppressed warning is announced on the next eligible read", tray.notify.call_count == 5)
    clock[0] += disks.ALERT_INTERVAL
    api._drive_alert_tick()
    calls = probe.call_count
    launches = launch.call_count
    api.disk_alerts(False)
    queued.pop()()
    api._drive_alert_tick()
    check("queued alert probe cancelled before PowerShell starts", probe.call_count == calls and launch.call_count == launches)
    restored._load_drive_alerts()
    check("turning off persists and stops alert polling", not queued
          and tray.notify.call_count == 5 and restored.disk_alerts() is False)
    check("alert checks never refresh admin counters or change history", asked == ["disk_health", "disk_health"]
          and store.get("disk_last") == disk_last and store.get("disk_hist") == disk_hist)

# Exercise the actual spawn/communicate boundary without running a subprocess.
child = MagicMock(returncode=0)
child.__enter__.return_value = child
def spawn(*args, **kwargs):
    check("process creation itself holds the opt-in lock", api._drive_lock.locked())
    return child

def finish(timeout):
    if api._drive_lock.locked():
        check("query wait released the opt-in lock", False)
        return "[]", ""
    api.disk_alerts(False)
    return '[{"id":"1","health":"Unhealthy"}]', ""

child.communicate.side_effect = finish
with patch.object(app, "threading", SimpleNamespace(Thread=lambda *, target, daemon:
        SimpleNamespace(start=target))), patch.object(app, "TRAY", [tray]), patch.object(app.lanes, "ACTIVE", None), \
        patch.object(disks, "_ps", real_ps), patch.object(disks.subprocess, "Popen", side_effect=spawn):
    api.disk_alerts(True)
    api._drive_alert_tick()
    check("disable during process wait suppresses delivery", child.communicate.called
          and not api.disk_alerts() and tray.notify.call_count == 5)

backup = Path(scratch.name) / "snapshot.db"
store.put("ui", {"theme": "light"})
store.backup(backup)
store.put("ui", {"theme": "dark"})
api.disk_alerts(True)
store.restore(backup)
api._load_drive_alerts()
check("restoring UI preferences preserves this computer's opt-in",
      api.disk_alerts() is True and store.get("ui") == {"theme": "light"})
api.disk_alerts(False)
check("changing alerts preserves restored UI preferences", store.get("ui") == {"theme": "light"})

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
