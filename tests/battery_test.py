"""Battery report. This PC's own report is read for real (read-only); a laptop's is a stand-in report written here.
Usage: py battery_test.py <lanes dir> <work dir>"""
import importlib.machinery, importlib.util, os, shutil, sys
from pathlib import Path

WORK = Path(sys.argv[2]) / "batterytest"
shutil.rmtree(WORK, ignore_errors=True)
os.environ["LANES_HOME"] = str(WORK / "home")
SRC = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(SRC))
import battery, psutil
from collections import namedtuple
Bat = namedtuple("Bat", "percent secsleft power_plugged")

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))


LAPTOP = """<?xml version="1.0" encoding="utf-8"?>
<BatteryReport xmlns="http://schemas.microsoft.com/battery/2012">
  <SystemInformation><ComputerName>SECRET-PC</ComputerName><PlatformRole>Mobile</PlatformRole></SystemInformation>
  <Batteries>
    <Battery><Id>5B10W13930</Id><Manufacturer>SMP</Manufacturer><SerialNumber>SN-PRIVATE-123</SerialNumber>
      <Chemistry>LiP</Chemistry><DesignCapacity>57000</DesignCapacity><FullChargeCapacity>45600</FullChargeCapacity><CycleCount>412</CycleCount></Battery>
  </Batteries>
  <RuntimeEstimates>
    <FullChargeCapacity><Capacity>45600</Capacity><ActiveRuntime>PT4H50M12S</ActiveRuntime></FullChargeCapacity>
    <DesignCapacity><Capacity>57000</Capacity><ActiveRuntime>PT6H2M</ActiveRuntime></DesignCapacity>
  </RuntimeEstimates>
  <History>
    <HistoryEntry LocalStartDate="2026-01-01T00:00:00" LocalEndDate="2026-01-08T00:00:00" DesignCapacity="57000" FullChargeCapacity="56000" CycleCount="20" ActiveDcTime="P1DT2H" EstimatedFullChargeActiveTime="PT5H" BatteryChanged="0"/>
    <HistoryEntry LocalStartDate="2026-01-08T00:00:00" LocalEndDate="2026-01-15T00:00:00" DesignCapacity="0" FullChargeCapacity="0" CycleCount="0" ActiveDcTime="PT0S" BatteryChanged="0"/>
    <HistoryEntry LocalStartDate="2026-11-01T00:00:00" LocalEndDate="2026-11-08T00:00:00" DesignCapacity="57000" FullChargeCapacity="45600" CycleCount="412" ActiveDcTime="PT3H30M" EstimatedFullChargeActiveTime="PT4H50M" BatteryChanged="1"/>
  </History>
</BatteryReport>"""

r = battery.parse(LAPTOP)
b = r["batteries"][0]
check("capacity, health and cycles are read", (b["design"], b["full"], b["health"], b["cycles"]) == (57000, 45600, 80, 412), b)
check("the battery is named by maker and model", b["name"] == "SMP 5B10W13930", b["name"])
flat = repr(r)
check("the PC's name and serial number are never read", "SECRET-PC" not in flat and "SN-PRIVATE" not in flat)
check("weeks without a battery reading are skipped", len(r["history"]) == 2, r["history"])
check("weekly time on battery is read", r["history"][0]["on_battery"] == 26 * 3600 and r["history"][1]["on_battery"] == 3.5 * 3600)
check("a battery swap is marked", r["history"][1]["changed"] and not r["history"][0]["changed"])
check("full charge time now and when new", (r["runtime_full"], r["runtime_new"]) == (4 * 3600 + 50 * 60 + 12, 6 * 3600 + 120))
check("the PC's role is read", r["role"] == "Mobile")
check("durations: odd text is 0", battery._dur("junk") == 0 and battery._dur("") == 0 and battery._dur("PT1.5S") == 1)

# whole report on a stand-in laptop
sb = psutil.sensors_battery
battery._run_report = lambda: LAPTOP
psutil.sensors_battery = lambda: Bat(64, 11400, False)
full = battery.report(True)
check("a laptop gets its report", full["has"] and full["health"] == 80 and full["cycles"] == 412, full.get("error"))
check("charge now is shown", full["live"] == {"pct": 64, "plugged": False, "left": 11400})
psutil.sensors_battery = lambda: Bat(100, psutil.POWER_TIME_UNLIMITED, True)
check("plugged in: no time left is made up", battery.live() == {"pct": 100, "plugged": True, "left": None})
calls = []
battery._run_report = lambda: (calls.append(1), LAPTOP)[1]
battery.report()
check("the report is reused for 10 minutes", calls == [])
battery.report(True)
check("Read again makes a new report", calls == [1])
battery._run_report = lambda: "<not xml"
check("a broken report says so", "error" in battery.report(True))

# a desktop: no battery, nothing shown
psutil.sensors_battery = lambda: None
check("no battery: the card is hidden", battery.report(True) == {"has": False, "live": None})
psutil.sensors_battery = sb

spec = importlib.util.spec_from_loader("lanes_app", importlib.machinery.SourceFileLoader("lanes_app", str(SRC / "lanes_app.pyw")))
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)
real = app.Api().battery()
check("this PC's real answer is well formed", real["has"] in (True, False) and ("health" in real or not real["has"]), real)
n = app.Api().now()
check("the chips get disk space, uptime and network", n["disk"] and n["disk"]["free"] > 0 and n["up"] > 0 and n["net"]["down"] >= 0, n)

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
