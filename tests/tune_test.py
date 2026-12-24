"""The performance check on made-up PCs, and its changes on a throwaway key. No real setting is changed.
Usage: py tune_test.py <lanes dir> <work dir>"""
import os, sys, winreg
from pathlib import Path

WORK = Path(sys.argv[2]) / "tunetest"
os.environ["LANES_HOME"] = str(WORK / "home")
os.environ["LANES_DB"] = str(WORK / "home" / "lanes.db")
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import store, tune

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))


for part, kind, want in (("CMW16GX4M1Z3200C16", 26, 3200), ("CMW32GX4M2E3200C16  ", 26, 3200), ("F4-3600C16-8GVK", 26, 3600), ("F5-6000J3038F16G", 34, 6000), ("KF3200C16D4/8GX", 26, 3200),
                         ("KF560C40-16", 34, 6000), ("KF432C16BB/8", 26, 3200), ("BL8G36C16U4B.M8FE1", 26, 3600), ("TEAMGROUP-UD4-3200", 26, 3200), ("CT16G4DFD832A.C16FE", 26, 0),
                         ("M471A1K43DB1-CTD", 26, 0), ("CMK32GX5M2B5600C36", 34, 5600), ("", 26, 0), (None, 26, 0), ("CMZ8GX3M2A1600C9", 24, 0), ("9905744-0", 26, 0)):
    check(f"rated speed of {part!r}", tune.rated(part, kind) == want, tune.rated(part, kind))


def stick(now=3200, part="F4-3200C16", slot="DIMM_A2", bank="BANK 1", kind=26, size=8, speed=None):
    return {"part": part, "speed": speed or now, "now": now, "size": size * 2 ** 30, "slot": slot, "bank": bank, "type": kind}


def pc(**k):
    f = {"ram": [stick(), stick(slot="DIMM_B2")], "disk": "SSD", "integrity": 0, "laptop": False, "screens": [{"adapter": "NVIDIA GeForce RTX 3070", "w": 1920, "h": 1080, "hz": 144, "top": 144}],
         "nv": {"name": "NVIDIA GeForce RTX 3070", "vram": 8192, "bar": 8192, "width": 16, "width_max": 16}, "uefi": True, "free": 0.4, "startup": 3, "plan": "x", "hags": 2, "win11": True,
         "reg": {"recording": [0], "gamemode": [1], "windowed": ["SwapEffectUpgradeEnable=1;"], "suggested": [0] * 6}}
    f.update(k)
    return f


todo = lambda **k: [r["id"] for r in tune.judge(pc(**k)) if r["state"] == "do"]
row = lambda i, **k: next((r for r in tune.judge(pc(**k)) if r["id"] == i), None)
check("a well set up PC has nothing to do", todo() == [], todo())
four = [stick(2133, "CMW16GX4M1Z3200C16", s) for s in ("DIMM_A1", "DIMM_A2")] + [stick(2133, "CMW32GX4M2E3200C16", s) for s in ("DIMM_B1", "DIMM_B2")]
check("memory below its rating is found", todo(ram=four) == ["ramspeed"] and row("ramspeed", ram=four)["now"] == "2133 of 3200 MT/s")
check("four mixed sticks come with a warning", any("different kits" in s for s in row("ramspeed", ram=four)["steps"]))
check("the slowest stick sets the target", todo(ram=[stick(3200), stick(3200, "F4-3600C16", "DIMM_B2")]) == [])
check("a board that reports half isn't blamed", todo(ram=[stick(1600), stick(1600, slot="DIMM_B2")]) == [])
check("a laptop isn't told to use XMP", "ramspeed" not in todo(ram=four, laptop=True))
check("unknown sticks aren't guessed at", todo(ram=[stick(2666, "ABC"), stick(2666, "ABC", "DIMM_B2")]) == [])
check("one stick is found", todo(ram=[stick(size=16)]) == ["ramchannel"])
check("two sticks on one channel are found", todo(ram=[stick(slot="DIMM_A1"), stick(slot="DIMM_A2")]) == ["ramchannel"])
new = [stick(6000, "F5-6000J3038F16G", f"Controller{c}-DIMM0", f"BANK {c}", 34, 16) for c in (0, 1)]
check("slots without a channel name aren't guessed at", todo(ram=new) == [])
ddr5 = [stick(6000, "F5-6000J3038F16G", f"Controller{c}-ChannelA-DIMM0", "BANK 0", 34, 16) for c in (0, 1)]
check("two controllers count as two channels", todo(ram=ddr5) == [])
check("memory soldered to the board is left out", todo(ram=[stick(6400, "", "", "", 35, 16)], laptop=True) == [])
check("little memory is told", "ramsize" in todo(ram=[stick(size=4), stick(size=4, slot="DIMM_B2")]))
s = lambda hz, top, a="NVIDIA GeForce RTX 3070": [{"adapter": a, "w": 1920, "h": 1080, "hz": hz, "top": top}]
check("a slow screen setting is found", todo(screens=s(60, 165)) == ["refresh"] and todo(screens=s(59, 60)) == [] and todo(screens=s(144, 165)) == [])
check("a cable in the motherboard is found, not on laptops", todo(screens=s(60, 60, "Intel(R) UHD Graphics 770")) == ["port"] and todo(screens=s(60, 60, "Intel(R) UHD Graphics 770"), laptop=True) == [])
nv = lambda **k: {**pc()["nv"], **k}
check("Resizable BAR off is found", todo(nv=nv(bar=256)) == ["rebar"])
check("an old install isn't told to turn CSM off", any("may not start" in x for x in row("rebar", nv=nv(bar=256), uefi=False)["steps"]))
check("cards without it aren't blamed", todo(nv=nv(name="NVIDIA GeForce GTX 1080", bar=256)) == [] and todo(nv=None) == [])
check("a badly seated card is found", todo(nv=nv(width=4)) == ["pcie"] and todo(nv=nv(width=8)) == [])
check("a hard drive, a full drive and Power saver are found", set(todo(disk="HDD", free=0.05, plan=tune.SAVER)) == {"disk", "space", "plan"})
check("many startup apps are found", todo(startup=12) == ["startup"])
check("Windows settings are found", set(todo(hags=1, reg={"recording": [1], "gamemode": [0], "windowed": [None], "suggested": [None] * 6})) == {"hags", "recording", "gamemode", "windowed", "suggested"})
for on in (0, 1):
    m = row("integrity", integrity=on)
    check(f"security is never offered as a fix ({on})", m["state"] == "note" and not m["act"] and not m["steps"])
check("the biggest gains come first", [r["gain"] for r in tune.judge(pc(ram=four, nv=nv(bar=256), reg={"recording": [1], "gamemode": [1], "windowed": [""], "suggested": [1] * 6})) if r["state"] == "do"] == ["big", "some", "small", "small", "none"])
check("nothing readable still answers", tune.judge(pc(ram=[], screens=[], nv=None, disk="", free=1.0, startup=0, plan="", hags=None, win11=False)))
check("only this user's settings, none of them security", all("Defender" not in k and "Policies" not in k and "DeviceGuard" not in k for v in tune.FIXES.values() for k, _, _ in v))

# changes, on a throwaway key
KEY = r"Software\LanesTest\tune"
tune.FIXES = {"recording": [(KEY, "Rec", 0)], "windowed": [(KEY, "Text", "SwapEffectUpgradeEnable=1")], "suggested": [(KEY, "A", 0), (KEY, "B", 0)]}
get = lambda n: tune._reg(tune.HKCU, KEY, n)


def put(n, v):
    with winreg.CreateKeyEx(tune.HKCU, KEY, 0, winreg.KEY_SET_VALUE) as h:
        winreg.SetValueEx(h, n, 0, winreg.REG_DWORD if isinstance(v, int) else winreg.REG_SZ, v)


try:
    put("Rec", 1); put("Text", "VRROptimizeEnable=0;SwapEffectUpgradeEnable=0;"); put("A", 1)
    check("a fix is made", tune.fix("recording") == "" and get("Rec") == 0)
    check("and undone", tune.undo("recording") == "" and get("Rec") == 1 and tune.undo("recording") != "")
    check("switches sharing one text are kept", tune.fix("windowed") == "" and get("Text") == "VRROptimizeEnable=0;SwapEffectUpgradeEnable=1;" and tune.undo("windowed") == "" and get("Text") == "VRROptimizeEnable=0;SwapEffectUpgradeEnable=0;")
    tune.fix("suggested"); tune.fix("suggested")
    check("a second fix keeps the first old values", get("B") == 0 and tune.undo("suggested") == "" and get("A") == 1 and get("B") is None, (get("A"), get("B")))
    tune.fix("recording"); put("Rec", 5)
    check("a setting changed since is left alone", tune.undo("recording") == "" and get("Rec") == 5)
    check("nothing else can be changed or opened", tune.fix("integrity") != "" and tune.undo("x") != "" and tune.show("calc") is False and store.get("tune_undo") == {})
finally:
    winreg.DeleteKey(tune.HKCU, KEY); winreg.DeleteKey(tune.HKCU, r"Software\LanesTest")

# removing an app for everyone, with stand-ins
import installed, tweaks, winapps
asked, reply = [], [None]
tweaks.admin = lambda cmd, wait=15, **k: asked.append((cmd, k["ids"])) or reply[0]
winapps._read = lambda: {"microsoft.bingnews": {"name": "Microsoft.BingNews", "full": "x", "pfn": "Microsoft.BingNews_8wekyb3d8bbwe"}}
check("without the admin helper it says so", "Admin tweaks" in winapps.remove_all(["Microsoft.BingNews"])["error"] and winapps.removed() == [])
reply[0] = {"ok": True, "done": ["Microsoft.BingNews"]}
got = winapps.remove_all(["Microsoft.BingNews", "Microsoft.WindowsStore", "calc", "Microsoft.Paint"])
check("kept and unknown apps never reach the helper", asked[1:] == [("store_remove", ["Microsoft.BingNews"]), ("store_remove", ["Microsoft.Paint"])] and got == {"done": ["News"], "failed": ["Paint"]}, got)
check("it is remembered", [r["name"] for r in winapps.removed()] == ["News"])
ran = []
winapps.system_tools = type("S", (), {"ps": staticmethod(lambda s, timeout=0, env=None: ran.append(env["LANES_NAME"]) or env["LANES_NAME"] != "MSTeams")})
check("the helper checks the names again", winapps.remove_all_here(["Microsoft.WindowsStore", "*", "Microsoft.*", None, "MSTeams", "Microsoft.BingNews"]) == ["Microsoft.BingNews"] and ran == ["MSTeams", "Microsoft.BingNews"], ran)
rows = [("McAfee LiveSafe", 1), ("Norton 360", 1), ("NortonCommander Tribute", 1), ("WildTangent Games", 1), ("HP Documentation", 0), ("HP Smart", 1), ("Dropbox", 1), ("Lenovo Vantage", 1), ("Steam", 1)]
installed.listing = lambda: {"apps": [{"id": n, "name": n, "can_uninstall": bool(u)} for n, u in rows] + [{"id": "s", "name": "McAfee", "store": True, "can_uninstall": True}]}
check("programs that come with new PCs are picked out", [a["name"] for a in winapps.programs()] == ["WildTangent Games", "McAfee LiveSafe", "Norton 360"], winapps.programs())
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
