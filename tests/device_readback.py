"""Opt-in Windows hardware checks. Run python -B tests/device_readback.py.

Only system readings, counts and comparison outcomes are emitted. Never arm a
rule, request device access, change settings or start a capture stream.
Missing telemetry does not establish that a control is supported or safe.
"""
import ctypes as c
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time


def charger():
    import battery, device_events220, machine
    raw = machine._PowerStatus()
    if not c.windll.kernel32.GetSystemPowerStatus(c.byref(raw)) or raw.BatteryFlag == 255:
        raise RuntimeError
    present = not (raw.BatteryFlag & 128)
    assert machine.has_battery() == present
    connected = device_events220._charger_connected()
    assert connected == (present and raw.ACLineStatus == 1)
    info = battery.live()
    if present:
        assert info and info["plugged"] == connected
        if raw.BatteryLifePercent <= 100:
            assert abs(info["pct"] - raw.BatteryLifePercent) <= 1
    return dict(battery=present, ac={0: False, 1: True}.get(raw.ACLineStatus),
                charge=raw.BatteryLifePercent if present and raw.BatteryLifePercent <= 100 else None)


def displays():
    import monitors, gamescreen
    targets = monitors._display_config()
    screens = gamescreen.screens()
    # Cloned displays can share a single logical desktop.
    assert targets and sum(s["primary"] for s in screens) == 1
    assert {s["device"].casefold() for s in screens} == {s["gdi"].casefold() for s in targets.values()}
    modes = [gamescreen.current(s["device"]) for s in screens]
    assert all(m and m["w"] > 0 and m["h"] > 0 for m in modes)
    for screen, mode in zip(screens, modes):
        assert mode in gamescreen.modes(screen["device"])
    states = [s["hdr"] for s in targets.values()]
    known = [s for s in states if s is not None]
    return dict(logical=len(screens), physical=len(targets), modes=modes,
                advanced_color=dict(unknown=len(states)-len(known),
                                    supported=sum(s[0] for s in known), enabled=sum(s[1] for s in known)))


def devices():
    import device_events220 as triggers
    ids = triggers.snapshot()
    choices = triggers.choices()
    assert len(ids) == len(choices) and ids == {entry["id"] for entry in choices}
    assert len({entry["label"].casefold() for entry in choices}) == len(choices)
    return {kind: sum(key.startswith(kind+":") for key in ids)
            for kind in ("usb", "monitor", "headphones", "power")}


def endpoints():
    import sound_modes
    result = {}
    with sound_modes.audio() as audio:
        discovered = sound_modes.devices(audio)
        for kind, label in enumerate(("render", "capture")):
            ids = [d["id"] for d in discovered if d["kind"] == kind]
            if ids:
                assert sound_modes.default(audio, kind, 1) in ids
            result[label] = len(ids)
    return result


def graphics():
    import graphics_cards, gpu, local_tools, hardware_controls as hw
    cards = graphics_cards.enumerate_adapters()
    assert cards
    count = sum(card["vendor"] == "NVIDIA" for card in cards)
    result = dict(adapters=len(cards), nvidia=count, nvml=None)
    if not count:
        return result
    nv, device = gpu._init()  # The Lanes NVML implementation monitors adapter zero.
    stats = gpu.stats()
    assert stats and 0 <= stats["load"] <= 100
    assert 0 <= stats["vram_used"] <= stats["vram_total"] and stats["vram_total"] > 0
    temperature = hw._fan_read(nv, device, 0, "nvmlDeviceGetTemperature")
    slowdown = hw._fan_read(nv, device, 1, "nvmlDeviceGetTemperatureThreshold")
    assert temperature is None or 0 < temperature < 150
    assert slowdown is None or 5 < slowdown < 150
    fans = c.c_uint()
    read = getattr(nv, "nvmlDeviceGetNumFans", None)
    code = read(device, c.byref(fans)) if read else None
    values = dict(temperature_C=temperature, slowdown_C=slowdown,
                  vram_GiB=round(stats["vram_total"], 2), fan_count_status=code,
                  fans=fans.value if code == 0 else None)
    if code == 0:
        assert fans.value <= 32
        rpm = local_tools.nv_fans(nv, device)
        channels = []
        for i in range(fans.value):
            target = hw._fan_read(nv, device, i, "nvmlDeviceGetTargetFanSpeed")
            policy = hw._fan_read(nv, device, i, "nvmlDeviceGetFanControlPolicy_v2")
            assert target is None or 0 <= target <= 100
            channels.append(dict(target_pct=target, policy=policy,
                                 speed=rpm.get(f"GPU fan {i+1}")))
        values["channels"] = channels
    result["nvml"] = values
    return result


def main():
    # One bounded subprocess per provider. Never forward raw driver diagnostics,
    # unfiltered exceptions, device labels, registry IDs or profile paths.
    failed = False
    with tempfile.TemporaryDirectory(prefix="lanes-readback-") as tmp:
        env = dict(os.environ, LANES_HOME=tmp, LANES_DB=str(Path(tmp)/"unused.db"),
                   LOCALAPPDATA=tmp, APPDATA=tmp)
        for name in PROBES:
            start = time.monotonic()
            try:
                proc = subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).resolve()), name],
                                      env=env, cwd=tmp, capture_output=True, timeout=25)
                proc.check_returncode()
                verdict = json.loads(proc.stdout)
            except (subprocess.SubprocessError, ValueError, OSError):
                verdict = {"error": "unverified"}
            failed |= "error" in verdict
            print(name, json.dumps(verdict), round((time.monotonic()-start)*1000), "ms", flush=True)
        if any(Path(tmp).iterdir()):
            print("Unexpected data left in the isolated profile")
            failed = True
    return int(failed)


PROBES = {fn.__name__: fn for fn in (charger, displays, devices, endpoints, graphics)}

if __name__ == "__main__":
    if sys.platform != "win32" or not __debug__:
        sys.exit("Run on Windows with Python assertions enabled.")
    if len(sys.argv) == 1:
        sys.exit(main())
    if not (sys.flags.isolated and sys.flags.dont_write_bytecode
            and os.environ.get("LANES_HOME") == os.getcwd()):
        sys.exit("Run the diagnostic without arguments.")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    try:
        print(json.dumps(PROBES[sys.argv[1]]()))
    except Exception as error:
        print(json.dumps({"error": type(error).__name__}))
