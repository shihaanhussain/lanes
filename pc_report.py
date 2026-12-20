"""Local PC diagnostics. Return selected information only, never the raw DxDiag report."""
from pathlib import Path
import os, subprocess, tempfile
import xml.etree.ElementTree as ET
import psutil


def suggestions(cpu, ram, disks, startup):
    actions = []
    if ram >= 85:
        actions.append([f"Memory is {ram:.0f}% in use.", "Review memory", "overview", "#free-ram"])
    if cpu >= 80:
        actions.append([f"CPU usage averaged {cpu:.0f}% during the sample.", "Review background apps", "overview", "#free-cpu"])
    for d in disks:
        if d["percent"] >= 90:
            actions.append([f"{d['drive']} is {d['percent']:.0f}% full.", "Find large files", "clean", "#st-card"])
    if startup:
        actions.append([f"{startup} startup entries enabled. Review any you rarely use.", "Review startup", "settings", "#su"])
    return actions


def quick():
    import startup, checkup
    mem = psutil.virtual_memory()
    disks = []
    for part in psutil.disk_partitions():
        if "fixed" not in part.opts:
            continue
        try:
            usage = psutil.disk_usage(part.mountpoint)
            disks.append(dict(drive=part.device, free=round(usage.free/2**30,1), size=round(usage.total/2**30,1), percent=usage.percent))
        except OSError:
            continue
    try:
        count = sum(1 for a in startup.apps() if a.get("on") and not a.get("locked"))
    except OSError:
        count = 0
    cpu = psutil.cpu_percent(interval=0.8)
    win = checkup.windows()
    return dict(windows=f"{win['name']} {win['release']} · {win['build']}", ram=round(mem.total/2**30,1),
                load=mem.percent, cpuLoad=cpu, disks=disks, threads=psutil.cpu_count(),
                actions=suggestions(cpu, mem.percent, disks, count))


def parse(root):
    sections = {}
    def collect(title, path, fields):
        rows = []
        for item in root.findall(path):
            row = " · ".join(dict.fromkeys(v for key in fields if (v := item.findtext(key,"").strip())))
            if row and row not in rows:
                rows.append(row)
        if rows:
            sections[title] = rows
    collect("System", "SystemInformation", ["OperatingSystem","FirmwareType","BIOS","DirectXVersion","Miracast"])
    collect("Graphics and displays", "DisplayDevices/*", ["CardName","MonitorModel","CurrentMode","HDRSupport","DriverVersion","DriverModel"])
    collect("Audio outputs", ".//SoundDevice", ["Description","DriverVersion"])
    collect("Microphones", ".//SoundCaptureDevice", ["Description","DriverVersion"])
    collect("Cameras", "VideoCaptureDevices/*", ["FriendlyName","Name","DriverVersion"])
    collect("Input devices", ".//InputDevice", ["DeviceName","Name"])
    collect("Drives", "LogicalDisks/*", ["DriveLetter","Model","FileSystem","FreeSpace","MaxSpace"])
    collect("System devices", "SystemDevices/*", ["Name"])
    return sections


def scan():
    with tempfile.TemporaryDirectory(prefix="lanes-dx-") as folder:
        report = Path(folder) / "dx.xml"
        exe = Path(os.environ["SystemRoot"]) / "System32" / "dxdiag.exe"
        try:
            subprocess.run([str(exe), "/whql:off", "/x", str(report)], timeout=120, check=True,
                           creationflags=subprocess.CREATE_NO_WINDOW)
            return parse(ET.parse(report).getroot())
        except (OSError, subprocess.SubprocessError, ET.ParseError):
            return {}
