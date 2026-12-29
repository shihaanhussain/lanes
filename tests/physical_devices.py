"""Opt-in Windows device verification. Run with python -B tests/physical_devices.py.

Compares local Lanes discovery with Windows. Does not change device settings.
Device labels may be personal. Review console output before sharing it.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def windows(query):
    command = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; $ErrorActionPreference='Stop'; "
               "$rows=@(" + query + ");ConvertTo-Json -Compress -InputObject $rows")
    result = subprocess.check_output(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command], timeout=45)
    return json.loads(result)


def verify():
    import gamescreen, graphics_cards, local_tools, machine, monitors, sound_modes
    failures = []

    def check(label, ok):
        print("PASS" if ok else "FAIL", label, flush=True)
        if not ok:
            failures.append(label)

    pc = machine.identify()
    win = windows("Get-CimInstance Win32_ComputerSystem | Select-Object Manufacturer,Model")[0]
    check(win["Manufacturer"] + " " + win["Model"],
          bool(win["Model"] and pc["maker"]) and
          machine.maker_name(win["Manufacturer"]) == pc["maker"] and
          win["Model"].casefold() in (pc["product"] + " " + pc["model"]).casefold())

    gpus = windows("Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name")
    cards = graphics_cards.enumerate_adapters()
    check("DXGI graphics enumeration", bool(cards))
    for card in cards:
        check(card["name"], card["name"] in gpus)
    for missing in set(gpus) - {card["name"] for card in cards}:
        print("Unmatched Windows display adapter", missing)

    screens = monitors.list_monitors()
    check("Active screen count", len(screens) == len(gamescreen.screens()) > 0)
    for screen in screens:
        print("Display", screen["maker"], screen["model"], screen["size"], sorted(screen["controls"]))

    names = windows("""Get-CimInstance -Namespace root/wmi -ClassName WmiMonitorID |
        Where-Object Active | ForEach-Object { -join [char[]]($_.UserFriendlyName | Where-Object {$_}) }""")
    names = [name.strip() for name in names if isinstance(name, str) and name.strip()]
    check("Model name for every active screen", len(names) == len(screens) > 0)
    unmatched = list(screens)
    for name in sorted(names, key=len, reverse=True):
        match = next((s for s in unmatched
                      if name.casefold() in (s["model"] + " " + s["name"]).casefold()), None)
        check("Display model " + name, match is not None)
        if match is not None:
            unmatched.remove(match)

    audio = windows("Get-PnpDevice -Class AudioEndpoint -PresentOnly | Where-Object Status -eq OK "
                    "| Select-Object -ExpandProperty FriendlyName")
    with sound_modes.audio() as api:
        devices = sound_modes.devices(api)
        if audio:
            check("Audio enumeration", bool(devices))
        for row in devices:
            check(row["name"], row["name"] in audio)
        for kind, label in enumerate(("Output", "Microphone")):
            ids = [d["id"] for d in devices if d["kind"] == kind]
            if ids:
                check(label + " default", sound_modes.default(api, kind, 1) in ids)
            else:
                print("Unavailable", label)

    if any(d["kind"] == 0 for d in devices):
        full = sound_modes.status()
        check("Home output level and mute",
              sound_modes.output_levels() == (full.get("volume"), full.get("mute")))
    else:
        print("SKIP no active audio output")

    active = windows("Get-NetAdapter -Physical | Where-Object Status -eq Up "
                     "| Select-Object Name,InterfaceDescription")
    if active:
        rows = local_tools.adapters()
        for adapter in active:
            check(adapter["InterfaceDescription"], any(r["adapter"] == adapter["Name"] for r in rows))
    else:
        print("No active physical network adapter")

    products = windows(r"""Get-PnpDevice -PresentOnly -Class HIDClass | ForEach-Object {
        if ($_.InstanceId -match 'VID_([0-9A-F]{4})&PID_([0-9A-F]{4})') {
            ($Matches[1]+':'+$Matches[2]).ToUpperInvariant()
        }
    }""")
    peripherals = machine.peripherals()
    if products and not peripherals:
        print("UNVERIFIED no named accessories. Windows also includes built-in HID devices.")
        failures.append("HID discovery")
    for item in peripherals:
        pair = item["vid"] + ":" + item["pid"]
        check(item["maker"] + " " + item["name"] + " " + pair, pair in products)
    return bool(failures)


if __name__ == "__main__":
    root = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        os.environ.update(LANES_HOME=tmp, LANES_DB=str(Path(tmp) / "test.db"))
        sys.exit(verify())
