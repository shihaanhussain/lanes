"""Windows' event log in plain words: the errors and warnings Windows wrote down (crashes, driver resets, failed
updates, drive problems, unexpected shutdowns), grouped, counted and explained, with how serious each one is.

Read from the System and Application logs through Windows PowerShell (Get-WinEvent). No admin, nothing changed.
The explanations use each event's fields, not its message text, so they work in any Windows language. Anything
naming Vanguard is left out."""
import base64, json, re, subprocess, threading, time

import system_tools

PERIODS = {"24h": 1, "7d": 7, "30d": 30}
MAX_EVENTS = 6000
_CACHE = {}
_LOCK = threading.Lock()

SCRIPT = r"""
$ErrorActionPreference = 'SilentlyContinue'
$e = Get-WinEvent -FilterHashtable @{LogName='System','Application'; Level=1,2,3; StartTime=(Get-Date).AddDays(-__DAYS__)} -MaxEvents __MAX__
$rows = foreach ($x in $e) {
  $m = "$($x.Message)"; if ($m.Length -gt 400) { $m = $m.Substring(0, 400) }
  $p = @($x.Properties | Select-Object -First 6 | ForEach-Object { $v = "$($_.Value)"; if ($v.Length -gt 200) { $v.Substring(0, 200) } else { $v } })
  [pscustomobject]@{ p = $x.ProviderName; i = $x.Id; l = [int]$x.Level; t = [int64]([DateTimeOffset]$x.TimeCreated).ToUnixTimeSeconds(); m = $m; d = $p }
}
ConvertTo-Json -Compress -Depth 3 -InputObject @($rows)
"""

SERIOUS, CHECK, HARMLESS = "serious", "check", "harmless"

# (provider lower-case, event ids) -> (key, severity, title, plain words, what to do). {app} is filled from a field.
RULES = [
    ("microsoft-windows-kernel-power", {41}, "power", SERIOUS, "The PC turned off without shutting down",
     "Windows was running and then wasn't: a crash, a freeze you held the power button through, or a power cut.",
     "If it happens more than once, check the PC's temperatures and power supply, and look for a blue screen below."),
    ("eventlog", {6008}, "power", SERIOUS, "The PC turned off without shutting down",
     "Windows noticed at start-up that it hadn't shut down properly last time.",
     "If it happens more than once, check the PC's temperatures and power supply."),
    ("microsoft-windows-wer-systemerrorreporting", {1001}, "bsod", SERIOUS, "Blue screen: Windows crashed",
     "Windows stopped with a blue screen and restarted.",
     "Update the graphics, chipset and storage drivers. Repeated blue screens can mean failing memory."),
    ("bugcheck", {1001}, "bsod", SERIOUS, "Blue screen: Windows crashed",
     "Windows stopped with a blue screen and restarted.",
     "Update the graphics, chipset and storage drivers. Repeated blue screens can mean failing memory."),
    ("microsoft-windows-whea-logger", {1, 18, 20, 46, 47}, "whea", SERIOUS, "Hardware reported an error",
     "The CPU, memory or a PCIe card told Windows something went wrong.",
     "Turn off overclocks and XMP/EXPO memory profiles to test. If it keeps happening, a part may be failing."),
    ("microsoft-windows-whea-logger", {17, 19}, "whea_fixed", CHECK, "Hardware fixed an error by itself",
     "A part (often PCIe or memory) corrected an error. A few are normal; thousands slow the PC down.",
     "If there are many, update the chipset driver and BIOS."),
    ("nvlddmkm", None, "gpu_nv", CHECK, "NVIDIA graphics driver error",
     "The NVIDIA driver hit an error. The screen may have flickered, gone black for a moment or a game crashed.",
     "Update or clean-install the NVIDIA driver. If it happens under load, check GPU temperatures."),
    ("display", {4101}, "gpu_reset", CHECK, "The graphics driver stopped and recovered",
     "The graphics driver stopped responding and Windows restarted it. The screen goes black for a moment.",
     "Update the graphics driver. If it happens in games, check GPU temperatures and any overclock."),
    ("amdkmdag", None, "gpu_amd", CHECK, "AMD graphics driver error",
     "The AMD driver hit an error. The screen may have flickered or a game crashed.",
     "Update the AMD driver."),
    ("application error", {1000}, "crash", CHECK, "{app} crashed",
     "The program closed suddenly because of an error.",
     "If it keeps happening, update or reinstall it."),
    ("application error", {1005}, "crash_file", CHECK, "A program couldn't open one of its files",
     "Windows couldn't read a file a program needed, so the program couldn't start or crashed.",
     "Reinstall the program. If the file was on a USB or network drive, check that drive."),
    ("application hang", {1002}, "hang", CHECK, "{app} stopped responding",
     "The program froze and was closed.", "If it keeps happening, update or reinstall it."),
    (".net runtime", {1026}, "crash_net", CHECK, "A .NET program crashed",
     "A program written in .NET closed because of an error.", "If it keeps happening, update or reinstall it."),
    ("service control manager", {7031, 7034}, "svc_crash", CHECK, "{app} stopped unexpectedly",
     "A Windows service closed by itself. Windows usually restarts it.",
     "Once is nothing. Many times a day can point to a broken driver or program."),
    ("service control manager", {7000, 7009, 7011, 7023, 7024, 7038, 7043}, "svc_fail", CHECK,
     "{app} didn't start or stopped with an error",
     "A Windows service couldn't start or stopped with an error.",
     "If it belongs to a program you removed, it's harmless. Otherwise reinstall that program."),
    ("disk", {7, 11, 51, 52, 153, 154}, "disk", SERIOUS, "A drive had a read or write problem",
     "Windows had trouble reading from or writing to a drive.",
     "Back up now, then check Drive health in the Clean tab. Also try another cable or port."),
    ("ntfs", {55, 98, 130, 137}, "ntfs", SERIOUS, "A drive's file system needs checking",
     "Windows found damage in how files are stored on a drive.",
     "Back up, then run Check (chkdsk) on that drive from its Properties > Tools."),
    ("stornvme", {11, 129}, "nvme", CHECK, "An NVMe drive was reset",
     "An NVMe drive stopped answering for a moment and Windows reset it.",
     "Update the drive's firmware and the chipset driver."),
    ("storahci", {129}, "ahci", CHECK, "A drive was reset",
     "A SATA drive stopped answering for a moment and Windows reset it.",
     "Try another SATA cable or port, and update the chipset driver."),
    ("microsoft-windows-windowsupdateclient", {20, 25, 31}, "wu", CHECK, "A Windows update failed to install",
     "Windows Update couldn't install an update. It usually tries again by itself.",
     "Run Windows Update again. If the same one keeps failing, use Settings > System > Troubleshoot."),
    ("volsnap", {25, 33, 36}, "restore", CHECK, "Restore points ran out of room",
     "Windows couldn't keep its restore points because the drive is short of space for them.",
     "Free some space on that drive."),
    ("microsoft-windows-kernel-processor-power", {37}, "cpu_slow", CHECK, "The firmware slowed the CPU down",
     "The PC's firmware held the CPU below full speed, usually because of heat or power limits.",
     "Clean the fans and check CPU cooling."),
    ("tcpip", {4227, 4231, 4266}, "ports", CHECK, "Ran out of network connections",
     "A program opened so many connections at once that Windows ran out of ports for a while.",
     "Usually one misbehaving program. Restarting the PC clears it."),
    ("microsoft-windows-winreagent", {4502, 4503}, "winre", CHECK, "Windows' recovery tools couldn't update",
     "The Windows Recovery Environment (used to repair a PC that won't start) couldn't install an update.",
     "Usually its partition is too small. Windows Update tries again; it doesn't affect everyday use."),
    ("nvidia opengl driver", None, "gpu_nv", CHECK, "NVIDIA graphics driver error",
     "The NVIDIA driver hit an error. The screen may have flickered, gone black for a moment or a game crashed.",
     "Update or clean-install the NVIDIA driver. If it happens under load, check GPU temperatures."),
    ("vss", {8193, 12, 13}, "vss", HARMLESS, "Backup snapshot note",
     "Windows' snapshot service (used for restore points and backups) logged a problem. Usually harmless.", ""),
    (".net runtime", {1022, 1023}, "net_prof", HARMLESS, ".NET note",
     "A .NET program's helper couldn't attach. Only a note.", ""),
    ("microsoft-windows-dns-client", {1014}, "dns", HARMLESS, "A website name couldn't be looked up",
     "A name lookup timed out. It happens on every network now and then.", ""),
    ("microsoft-windows-distributedcom", {10016, 10010}, "dcom", HARMLESS, "Windows permission note",
     "Windows parts asking each other for permission. Microsoft says these are safe to ignore.", ""),
    ("vbscriptdeprecationalert", None, "vbs", HARMLESS, "An old VBScript ran",
     "Something used VBScript, which Windows is phasing out. Only a note.", ""),
    ("microsoft-windows-kernel-boot", {124}, "vbs_boot", HARMLESS, "Virtualisation is off in the BIOS",
     "A Windows security feature that needs CPU virtualisation couldn't start. Gaming isn't affected.", ""),
    ("microsoft-windows-hyper-v-hypervisor", {41, 42}, "hyperv", HARMLESS, "Virtualisation is off in the BIOS",
     "Hyper-V couldn't start because CPU virtualisation is off. Gaming isn't affected.", ""),
    ("microsoft-windows-restartmanager", None, "restartmgr", HARMLESS, "An installer couldn't restart a program",
     "An installer wanted to close and reopen a program and couldn't. Only a note.", ""),
    ("microsoft-windows-security-spp", None, "spp", HARMLESS, "Windows licence check note",
     "A routine note from Windows' licence service.", ""),
    ("microsoft-windows-time-service", None, "time", HARMLESS, "The clock couldn't sync",
     "Windows couldn't reach the time server for a moment.", ""),
    ("microsoft-windows-bitlocker-driver", {24641}, "bitlocker", HARMLESS, "BitLocker note",
     "BitLocker couldn't read a key it looked for, usually on a drive that isn't encrypted.", ""),
    ("microsoft-windows-windows firewall with advanced security", {2042}, "fw", HARMLESS, "Firewall settings note",
     "The firewall couldn't read one setting. Only a note.", ""),
    ("microsoft-windows-user profiles service", {1530}, "profile", HARMLESS, "Windows closed a settings file",
     "Windows closed a settings file a program kept open at sign-out. Only a note.", ""),
]
_NET_DOWN = re.compile(r"^(e1[a-z0-9]*|e2f\w*|rt640x64|rtcx21\w*|netwtw\w*|netwbw\w*|rtwlan\w*|mrvlpcie8897|bcmwl\w*)$")
_HIDE = re.compile(r"\b(vgk|vgc|vgtray|vanguard)\b", re.I)


def _app(provider, d):
    """The program or service an event is about, from its fields (any language)."""
    d = d or []
    if provider in ("application error", "application hang") and d:
        return d[0]
    if provider == "service control manager" and d:
        return d[0]
    return ""


def explain(ev):
    """One event -> (group key, severity, title, plain words, what to do)."""
    prov, eid = str(ev.get("p") or "").lower(), int(ev.get("i") or 0)
    app = _app(prov, ev.get("d"))
    for p, ids, key, sev, title, what, fix in RULES:
        if p == prov and (ids is None or eid in ids):
            t = title.replace("{app}", app or ("A program" if "crash" in key or key == "hang" else "A Windows service"))
            return (f"{key}:{app.lower()}" if "{app}" in title else key), sev, t, what, fix
    if _NET_DOWN.match(prov) and eid in (27, 4202, 6062, 7021):
        return "netdown", HARMLESS, "The network cable or Wi-Fi disconnected", \
            "The network adapter lost its connection for a moment (a cable unplugged, a router restart or Wi-Fi drop).", ""
    lvl = int(ev.get("l") or 3)
    first = re.split(r"(?<=[.!?])\s|\r?\n", str(ev.get("m") or "").strip(), 1)[0][:160]
    return f"other:{prov}:{eid}", SERIOUS if lvl == 1 else CHECK if lvl == 2 else HARMLESS, \
        f"{ev.get('p') or 'Windows'} (event {eid})", first or "Windows didn't include a description.", ""


def group(events):
    """Events -> groups, most serious and most recent first."""
    out = {}
    crashes = [int(e.get("t") or 0) for e in events if str(e.get("p") or "").lower() == "microsoft-windows-kernel-power"
               and int(e.get("i") or 0) == 41]
    for ev in events:
        if str(ev.get("p") or "").lower() == "eventlog" and int(ev.get("i") or 0) == 6008 and \
                any(abs(c - int(ev.get("t") or 0)) < 900 for c in crashes):
            continue  # the same shutdown Kernel-Power already reported
        if _HIDE.search(str(ev.get("p") or "")) or _HIDE.search(str(ev.get("m") or "")) or \
                any(_HIDE.search(str(x)) for x in ev.get("d") or []):
            continue
        key, sev, title, what, fix = explain(ev)
        t = int(ev.get("t") or 0)
        g = out.get(key)
        if not g:
            g = out[key] = {"key": key, "sev": sev, "title": title, "what": what, "fix": fix, "n": 0, "last": t,
                            "first": t, "sample": str(ev.get("m") or "")[:300], "source": f"{ev.get('p')} {ev.get('i')}"}
        g["n"] += 1
        if t > g["last"]:
            g["last"], g["sample"] = t, str(ev.get("m") or "")[:300] or g["sample"]
        g["first"] = min(g["first"], t)
    rank = {SERIOUS: 0, CHECK: 1, HARMLESS: 2}
    return sorted(out.values(), key=lambda g: (rank[g["sev"]], -g["last"]))


def _read(days):
    code = SCRIPT.replace("__DAYS__", str(int(days))).replace("__MAX__", str(MAX_EVENTS))
    enc = base64.b64encode(code.encode("utf-16-le")).decode()
    r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                        "-EncodedCommand", enc], capture_output=True, timeout=120, env=system_tools.ps_env(),
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    text = r.stdout.decode("utf-8", "replace").strip()
    if not text:
        return []
    data = json.loads(text)
    return data if isinstance(data, list) else [data]


def report(period="7d", fresh=False):
    """{"groups": [...], "counts": {serious, check, harmless}, "period", "n"} or with "error". Cached 5 minutes."""
    if period not in PERIODS:
        period = "7d"
    with _LOCK:
        c = _CACHE.get(period)
        if c and not fresh and time.monotonic() - c[0] < 300:
            return c[1]
    try:
        evs = _read(PERIODS[period])
    except (OSError, ValueError, subprocess.SubprocessError):
        return {"groups": [], "counts": {}, "period": period, "n": 0,
                "error": "Windows didn't share its event log this time."}
    gs = group(evs)
    res = {"groups": gs, "period": period, "n": len(evs), "capped": len(evs) >= MAX_EVENTS,
           "counts": {s: sum(1 for g in gs if g["sev"] == s) for s in (SERIOUS, CHECK, HARMLESS)}}
    with _LOCK:
        _CACHE[period] = (time.monotonic(), res)
    return res
