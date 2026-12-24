"""Performance check: what holds this PC's frame rate back, what each fix is worth, and what to leave alone.

facts() reads Windows and the hardware and changes nothing. judge() turns that into rows. Only settings of this user that
Windows itself offers are changed, one at a time, with their old value kept for Undo. BIOS settings are explained, never
written. The gains quoted are from published tests (NOTES.md lists them) and are marked as other people's results.

Never done here: lowering security, because it exposes the PC and Vanguard and FACEIT can require it; editing boot
timers; switching off services in bulk."""
import ctypes, os, re, shutil, subprocess, threading, time, winreg
from ctypes import wintypes

import store, system_tools

NOWIN = 0x08000000
HKCU, HKLM = winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE
CDM = r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager"
DX = r"Software\Microsoft\DirectX\UserGpuPreferences"
FIXES = {  # row: [(key of this user, value, new number)]
    "recording": [(r"Software\Microsoft\Windows\CurrentVersion\GameDVR", "HistoricalCaptureEnabled", 0)],
    "gamemode": [(r"Software\Microsoft\GameBar", "AutoGameModeEnabled", 1)],
    "windowed": [(DX, "DirectXUserGlobalSettings", "SwapEffectUpgradeEnable=1")],
    "suggested": [(CDM, n, 0) for n in ("SilentInstalledAppsEnabled", "SoftLandingEnabled", "SubscribedContent-338388Enabled",
                                        "SubscribedContent-338389Enabled", "SubscribedContent-338393Enabled", "SubscribedContent-353694Enabled")],
}
OPEN = {"screen": "ms-settings:display-advanced", "graphics": "ms-settings:display-advancedgraphics", "startup": "ms-settings:startupapps",
        "power": "ms-settings:powersleep"}
SPEEDS = {4: (2400, 2666, 2800, 2933, 3000, 3200, 3333, 3466, 3600, 3733, 3800, 4000, 4133, 4266, 4400, 4600, 4800),
          5: (4800, 5200, 5600, 6000, 6200, 6400, 6600, 6800, 7000, 7200, 7600, 7800, 8000, 8200, 8400)}
SOLDERED = {27, 28, 29, 30, 35}  # LPDDR
SAVER = "a1841308-3541-4fab-bc81-f71556f20b4a"
_LOCK = threading.Lock()
_S = {"t": 0.0, "f": None}
FACTS = r"""
$m=@(Get-CimInstance Win32_PhysicalMemory | ForEach-Object { @{part="$($_.PartNumber)".Trim(); speed=[int]$_.Speed; now=[int]$_.ConfiguredClockSpeed; size=[int64]$_.Capacity; slot="$($_.DeviceLocator)"; bank="$($_.BankLabel)"; type=[int]$_.SMBIOSMemoryType} })
$d=''; try { $d="$((Get-Partition -DriveLetter $env:SystemDrive[0] | Get-Disk | Get-PhysicalDisk).MediaType)" } catch {}
$h=0; try { $h=[int][bool](@((Get-CimInstance -Namespace root/Microsoft/Windows/DeviceGuard Win32_DeviceGuard).SecurityServicesRunning) -contains 2) } catch {}
ConvertTo-Json -InputObject @{ram=$m; disk=$d; integrity=$h} -Depth 4 -Compress
"""


# ---------- reading ----------
def _reg(root, key, name):
    try:
        with winreg.OpenKey(root, key) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


class _DEVMODE(ctypes.Structure):
    _fields_ = [("name", wintypes.WCHAR * 32), ("spec", wintypes.WORD), ("drv", wintypes.WORD), ("size", wintypes.WORD), ("extra", wintypes.WORD),
                ("fields", wintypes.DWORD), ("pos", wintypes.DWORD * 4), ("color", ctypes.c_short * 5), ("form", wintypes.WCHAR * 32),
                ("log", wintypes.WORD), ("bpp", wintypes.DWORD), ("w", wintypes.DWORD), ("h", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("hz", wintypes.DWORD), ("rest", wintypes.DWORD * 8)]


class _DISPLAY(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("name", wintypes.WCHAR * 32), ("text", wintypes.WCHAR * 128), ("state", wintypes.DWORD),
                ("id", wintypes.WCHAR * 128), ("key", wintypes.WCHAR * 128)]


def screens():
    """[{adapter, w, h, hz, top}] for each screen in use. top: the fastest rate it offers at its present size."""
    u, out, i = ctypes.WinDLL("user32"), [], 0
    while True:
        d = _DISPLAY(cb=ctypes.sizeof(_DISPLAY))
        if not u.EnumDisplayDevicesW(None, i, ctypes.byref(d), 0):
            return out
        i += 1
        if not d.state & 1:  # part of the desktop
            continue
        m = _DEVMODE(size=ctypes.sizeof(_DEVMODE))
        if not u.EnumDisplaySettingsW(d.name, -1, ctypes.byref(m)):
            continue
        w, h, hz, top, k = m.w, m.h, m.hz, m.hz, 0
        while u.EnumDisplaySettingsW(d.name, k, ctypes.byref(m)):
            k += 1
            if (m.w, m.h) == (w, h):
                top = max(top, m.hz)
        out.append({"adapter": d.text, "w": w, "h": h, "hz": hz, "top": top})


def nvidia():
    """{name, vram, bar, width, width_max} in MB from NVIDIA's own tool, or None."""
    exe = shutil.which("nvidia-smi") or os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "nvidia-smi.exe")
    run = lambda *a: subprocess.run([exe, "-i", "0", *a], capture_output=True, text=True, timeout=15, creationflags=NOWIN).stdout
    try:
        name, vram, w, top = [x.strip() for x in run("--query-gpu=name,memory.total,pcie.link.width.current,pcie.link.width.max", "--format=csv,noheader,nounits").strip().splitlines()[0].split(",")]
        bar = re.search(r"BAR1 Memory Usage\s+Total\s*:\s*(\d+) MiB", run("-q", "-d", "MEMORY"))
        num = lambda s: int(s) if s.isdigit() else 0
        return {"name": name, "vram": num(vram), "bar": int(bar[1]) if bar else 0, "width": num(w), "width_max": num(top)}
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


def facts():
    import machine, startup, tweaks
    f = {"ram": [], "disk": "", "integrity": 0}
    try:
        f.update(system_tools.ps(FACTS, timeout=45))
    except (RuntimeError, OSError, ValueError):
        f["partial"] = True

    def safe(fn, other):
        try:
            return fn()
        except Exception:  # one part that can't be read hides its own row only
            return other
    kind = wintypes.DWORD()
    drive = os.environ.get("SystemDrive", "C:") + "\\"
    f.update(laptop=safe(machine.has_battery, False), screens=safe(screens, []), nv=nvidia(),
             uefi=safe(lambda: bool(ctypes.windll.kernel32.GetFirmwareType(ctypes.byref(kind))) and kind.value == 2, None),
             free=safe(lambda: shutil.disk_usage(drive).free / shutil.disk_usage(drive).total, 1.0),
             startup=safe(lambda: sum(bool(a.get("on")) for a in startup.apps()), 0), plan=str((safe(tweaks.power_get, None) or ("",))[0]).lower(),
             hags=_reg(HKLM, r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers", "HwSchMode"),
             win11=int(_reg(HKLM, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion", "CurrentBuildNumber") or 0) >= 22000,
             reg={i: [_reg(HKCU, k, n) for k, n, _ in rows] for i, rows in FIXES.items()})
    return f


# ---------- judging ----------
def rated(part, kind):
    """The speed a memory stick is sold at, read from its part number, or 0."""
    p = str(part or "").upper().strip()
    ddr = 5 if kind == 34 else 4 if kind == 26 else 0
    if not ddr:
        return 0
    m = re.match(r"KF[45](\d\d)C\d\d", p) or re.match(r"BL\d*[A-Z]*\d+G(\d\d)C\d\d", p)
    found = [int(m[1]) * 100] if m else [int(x) for x in re.findall(r"(?<!\d)(\d{4})(?!\d)", p)]
    return max((x for x in found if x in SPEEDS[ddr]), default=0)


def _channel(r):
    for text in (f"{r['slot']} {r['bank']}".upper(), str(r["slot"]).upper()):
        m = re.search(r"(?:CONTROLLER\s*(\d))?.*?CHANNEL[\s_]*([A-H])", text) or re.search(r"()DIMM[\s_]*([A-H])[\s_]*\d?\b", text)
        if m:
            return (m[1] or "", m[2])
    return None


BIOS = "Restart and press Delete or F2 as the PC starts, to open the BIOS."
KEY = "If the drive is encrypted with BitLocker, have your recovery key ready: Windows may ask for it once."


def judge(f):
    """[{id, title, now, why, gain, state, act, steps}]. state: do, ok or note. gain: big, some, small or none."""
    out = []

    def row(i, title, now, why="", gain="none", state="do", act="", steps=()):
        out.append({"id": i, "title": title, "now": now, "why": why, "gain": gain, "state": state, "act": act, "steps": list(steps)})

    ram = [r for r in f["ram"] if r.get("size")]
    socket = [r for r in ram if r.get("type") not in SOLDERED]
    if socket and not f["laptop"]:
        top = min((max(rated(r["part"], r["type"]), r["speed"]) for r in socket), default=0)  # all run at the slowest one's speed
        now = min(r["now"] for r in socket)
        if top and now and now < top * 0.93 and not 0.95 < now * 2 / top < 1.05:  # some boards report half
            row("ramspeed", "Memory runs below its rated speed", f"{now} of {top} MT/s", "Reviews measured 10 to 14% more frames and 20 to 24% better lows in two demanding games after turning this on. Most games gain less.", "big",
                steps=[BIOS, "Turn on XMP. AMD boards may call it EXPO, DOCP or A-XMP.", "Save and restart, then check here again.",
                       *(["You have four sticks" + (" from different kits" if len({r["part"] for r in socket}) > 1 else "") + ", which are harder to run fast. If the PC crashes, pick a lower speed, such as 3000."] if len(socket) >= 4 and top < 4800 else []),
                       "If it doesn't start, wait: most boards go back to safe settings by themselves after a few tries.", KEY])
        elif top and now:
            row("ramspeed", "Memory speed", f"{now} MT/s", state="ok")
    if socket:
        ch = [_channel(r) for r in socket]
        if len(socket) == len(ram) and (len(socket) == 1 or (all(ch) and len(set(ch)) == 1)):
            row("ramchannel", "Memory uses one channel instead of two", f"{len(socket)} stick" + ("s, all on one channel" if len(socket) > 1 else ""), "Depends on the game: some lose nothing, others lost up to a third of their lowest frame rates in tests.", "big",
                steps=["Add a second stick of the same kind." if len(socket) == 1 else "Move a stick to the other channel. The board's manual shows which slots to pair, often the 2nd and 4th from the processor.", "Turn the PC off at the wall first."])
        elif len(socket) > 1 and all(ch):
            row("ramchannel", "Memory channels", "Two or more in use", state="ok")
    total = sum(r["size"] for r in ram) / 2 ** 30
    if 0 < total < 15:
        row("ramsize", "Less memory than new games ask for", f"{total:.0f} GB", "Many new games ask for 16 GB. Too little shows up as stutter.", "some", steps=["Close browsers and launchers while you play, or let a Lanes mode pause them.", "Adding memory is the lasting fix."])
    slow = [s for s in f["screens"] if s["top"] >= s["hz"] * 1.15 + 5]
    if slow:
        s = max(slow, key=lambda s: s["top"])
        row("refresh", "A screen isn't at its fastest", f"{s['hz']} of {s['top']} Hz", "You only see as many frames as the screen shows.", "big", act="open:screen", steps=["Choose the screen, then pick the highest refresh rate."])
    elif f["screens"]:
        row("refresh", "Screen refresh rate", " and ".join(f"{s['hz']} Hz" for s in f["screens"]), state="ok")
    nv = f["nv"]
    if nv and not f["laptop"] and any(re.search(r"Intel|Radeon\(TM\) Graphics", s["adapter"]) for s in f["screens"]):
        row("port", "A screen is plugged into the motherboard", f"The {nv['name']} isn't driving it", "Games then run on, or pass through, the processor's own graphics.", "big", steps=["Move the cable to a port on the graphics card, lower down on the back of the PC."])
    if nv and re.search(r"RTX [345]0\d0", nv["name"]) and nv["bar"] and nv["vram"]:
        if nv["bar"] < 1024:
            row("rebar", "Resizable BAR is off", nv["name"], "Tests found 1 to 4% more frames on average, over 15% in a few games and slightly less in others.", "some",
                steps=[BIOS, "Turn on Above 4G Decoding and Resizable BAR, sometimes called Re-Size BAR or Smart Access Memory.",
                       "Leave CSM off: this Windows starts the modern way (UEFI)." if f["uefi"] else "It also needs CSM off, and this Windows may not start without CSM. Leave this one alone unless you plan to reinstall Windows.",
                       *(["Some early RTX 30 cards also need an update from the card's maker first."] if "RTX 30" in nv["name"] else []), KEY])
        else:
            row("rebar", "Resizable BAR", "On", state="ok")
    if nv and 0 < nv["width"] <= 4 and nv["width_max"] >= 16:
        row("pcie", "The graphics card has a slow connection", f"{nv['width']} of {nv['width_max']} lanes", "It may be in the wrong slot or not fully seated.", "some", steps=["Turn the PC off at the wall and seat the card firmly in the top long slot."])
    if f["disk"] == "HDD":
        row("disk", "Windows runs from a hard drive", "Hard drive", "Everything opens more slowly, and games can stutter while they load.", "big", steps=["Moving Windows and your games to an SSD is the best upgrade for this PC."])
    if f["free"] < 0.1:
        row("space", "The Windows drive is nearly full", f"{f['free'] * 100:.0f}% free", "Windows needs room for updates and memory it moves to the drive.", "some", act="go:clean")
    if f["plan"] == SAVER:
        row("plan", "Windows is saving power", "Power saver plan", "It holds the processor back. A Lanes mode switches plans for you while you play.", "some", act="open:power")
    n = f["startup"]
    if n > 8:
        row("startup", "Many apps start with Windows", f"{n} apps", "They use memory and processor time all day. This helps most on a PC with little of either.", "some", act="open:startup", steps=["Switch off what you don't need the moment Windows starts. You can still open it yourself."])
    elif n:
        row("startup", "Apps that start with Windows", str(n), state="ok")
    reg = f["reg"]
    if reg["recording"][0] == 1:
        row("recording", "Windows records games in the background", "On", "Microsoft warns that this may affect game performance. Recording when you ask still works.", "small", act="fix")
    else:
        row("recording", "Background game recording", "Off", state="ok")
    if reg["gamemode"][0] == 0:
        row("gamemode", "Game Mode is off", "Off", "It keeps updates and background work away from the game.", "small", act="fix")
    else:
        row("gamemode", "Game Mode", "On", state="ok")
    if f["win11"]:
        if "SwapEffectUpgradeEnable=1" in str(reg["windowed"][0] or ""):
            row("windowed", "Optimizations for windowed games", "On", state="ok")
        else:
            row("windowed", "Optimizations for windowed games aren't switched on", "Off" if "SwapEffectUpgradeEnable=0" in str(reg["windowed"][0] or "") else "Not set", "Less delay for DirectX 10 and 11 games in a window or borderless. Restart the game to see it.", "small", act="fix")
    if f["hags"] == 1:
        row("hags", "Graphics scheduling on the card is off", "Off", "NVIDIA's frame generation needs it. Otherwise the difference is small. Windows asks for a restart.", "small", act="open:graphics")
    if any(v != 0 for v in reg["suggested"][:1]):
        row("suggested", "Windows may add suggested apps by itself", "On", "Turning this off keeps them from coming back, and hides tips and suggestions. It doesn't change the frame rate.", "none", act="fix")
    else:
        row("suggested", "Suggested apps", "Off", state="ok")
    row("integrity", "Memory integrity", "On" if f["integrity"] else "Off",
        "Leave it on. It cost about 5% on average in one test, but it guards Windows, and Vanguard and FACEIT can refuse to start a game without it." if f["integrity"]
        else "Vanguard and FACEIT can ask for it. If one does, turn it on in Windows Security under Device security.", state="note")
    rank = {"big": 0, "some": 1, "small": 2, "none": 3}
    return sorted(out, key=lambda r: ({"do": 0, "note": 1, "ok": 2}[r["state"]], rank[r["gain"]]))


LEAVE = (
    ("Turning off security", "Defender, Memory integrity and Secure Boot guard the PC, and anti-cheats check them."),
    ("Boot timer commands", "Changing HPET or the platform clock with bcdedit shows no steady gain and can add delay."),
    ("Switching off services in bulk", "Windows' services sit idle most of the time. Lists like these break updates, the Store and Xbox sign-in."),
    ("Network 'throttling' and priority edits", "No solid test showed a gain we could find."),
    ("No page file, registry cleaners, cut-down Windows", "They cause crashes and failed updates rather than frames."),
)


def scan(fresh=False):
    with _LOCK:
        if fresh or not _S["f"] or time.monotonic() - _S["t"] > 600:
            _S.update(f=facts(), t=time.monotonic())
        f = _S["f"]
    undo = store.get("tune_undo") or {}
    return {"rows": judge(f), "undo": [i for i in FIXES if i in undo], "leave": LEAVE, "partial": bool(f.get("partial"))}


# ---------- changing ----------
def _new(old, value):
    """What to write. Windows keeps several switches in one text for windowed games: only ours is changed."""
    if isinstance(value, int):
        return value
    name = value.split("=")[0]
    return "".join(p + ";" for p in str(old or "").split(";") if p and p.split("=")[0] != name) + value + ";"


def fix(row):
    """Change one row's settings. "" when done, else why not."""
    if row not in FIXES:
        return "Lanes can't change that one."
    with _LOCK:
        undo = store.get("tune_undo") or {}
        old = [_reg(HKCU, k, n) for k, n, _ in FIXES[row]]
        want = [_new(o, v) for o, (_, _, v) in zip(old, FIXES[row])]
        if row not in undo:
            undo[row] = {"old": old, "new": want}
            store.put("tune_undo", undo)  # kept before the change, so it can always be put back
        try:
            for (k, n, _), v in zip(FIXES[row], want):
                with winreg.CreateKeyEx(HKCU, k, 0, winreg.KEY_SET_VALUE) as h:
                    winreg.SetValueEx(h, n, 0, winreg.REG_DWORD if isinstance(v, int) else winreg.REG_SZ, v)
        except OSError:
            return "Windows didn't allow that change."
        finally:
            _S["f"] = None
    return ""


def undo(row):
    """Put one row's settings back as they were. A setting changed since by someone else is left alone."""
    with _LOCK:
        saved = store.get("tune_undo") or {}
        u = saved.get(row) if row in FIXES else None
        if not u:
            return "There is nothing to put back."
        try:
            for (k, n, _), old, new in zip(FIXES[row], u["old"], u["new"]):
                if _reg(HKCU, k, n) != new:
                    continue
                with winreg.OpenKey(HKCU, k, 0, winreg.KEY_SET_VALUE) as h:
                    if old is None:
                        winreg.DeleteValue(h, n)
                    else:
                        winreg.SetValueEx(h, n, 0, winreg.REG_DWORD if isinstance(old, int) else winreg.REG_SZ, old)
        except OSError:
            return "Windows didn't allow that change."
        finally:
            _S["f"] = None
        del saved[row]
        store.put("tune_undo", saved)
    return ""


def show(page):
    if page not in OPEN:
        return False
    os.startfile(OPEN[page])
    return True
