"""Monitors on stand-in screens: what is offered, what is written, the picture layer, looks, put back.
Usage: py monitors_test.py <lanes dir> <work dir>

No real screen is changed: the module's BACKEND is replaced by stand-ins that record every write."""
import os, shutil, sys
from pathlib import Path
from unittest.mock import Mock

SRC = Path(sys.argv[1]).resolve()
WORK = Path(sys.argv[2]) / "montest"
shutil.rmtree(WORK, ignore_errors=True)
WORK.mkdir(parents=True, exist_ok=True)
os.environ["LANES_HOME"] = str(WORK / "home")
sys.path.insert(0, str(SRC))
import store, monitors
monitors.time.sleep = lambda s: None
monitors._wmi_brightness = lambda fresh=False: {}

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))


AW = ("(prot(monitor)type(LCD)model(AW2521HFL)cmds(01 02 03 07 0C E3 F3)vcp(02 04 05 08 10 12 14(05 08 0B 0C) 16 18 1A "
      "52 60(0F 11 12 ) 62 AC AE B2 B6 C6 C8 C9 CA CC(02 0A 03 04 08 09 0D 06 ) D6(01 04 05) DC(00 05 ) DF E0 E1 "
      "E2(00 20 21 22 2F 04 1E 1F 1D 0E 12 14 ) E3 F0(0D 0E 0C 0F 10 11 13 ) F1 F2 FD)mswhql(1)asset_eep(40)mccs_ver(2.1))")
FULL = "(vcp(10 12 14(01 04 05 08 0B) 16 18 1A 87 DC(00 03 05 07))mccs_ver(2.2))"
ID = list(monitors.IDENTITY)
CAL = [min(65535, int(v * 0.93)) for v in ID]  # a calibrated screen: its own curve, loaded by Windows


class Fake:
    def __init__(self, mid, name, caps, vals, answers=True, refuse=(), ramp=None, limit=None):
        self.id, self.name, self._caps, self.v, self.answers, self.refuse = mid, name, caps, dict(vals), answers, refuse
        self.writes, self.asked, self.primary, self.size, self.wmi, self.inst = [], 0, False, (1920, 1080), None, ""
        self.ramp, self.limit, self.ramps = list(ramp or ID) if ramp is not False else None, limit, 0

    def caps(self):
        self.asked += 1
        return self._caps if self.answers else ""

    def get(self, code):
        if not self.answers or code not in self.v:
            return None
        return self.v[code], (255 if code in (0x14, 0xDC) else 100)

    def set(self, code, value):
        self.writes.append((code, value))
        if code in self.refuse or not self.answers:
            return False
        self.v[code] = value
        return True

    def ramp_get(self):
        return None if self.ramp is None else list(self.ramp)

    def ramp_set(self, r):
        if self.ramp is None or len(r) != 768 or any(b < a for c in range(3) for a, b in zip(r[c * 256:c * 256 + 255], r[c * 256 + 1:c * 256 + 256])):
            return False
        if self.limit is not None and max(abs(x - y) for x, y in zip(r, ID)) > self.limit:
            return False  # Windows refuses a curve too far from plain
        self.ramp, self.ramps = list(r), self.ramps + 1
        return True


def fresh():
    a = Fake("DELA17C-1", "AW2521HFL", AW, {0x10: 70, 0x12: 75, 0x14: 8, 0x16: 100, 0x18: 100, 0x1A: 100, 0x62: 50,
                                            0xDC: 0, 0x87: 50, 0x60: 0x0F, 0x04: 0})
    b = Fake("XYZ0001-2", "Full", FULL, {0x10: 50, 0x12: 50, 0x14: 5, 0x16: 90, 0x18: 90, 0x1A: 90, 0x87: 5, 0xDC: 0})
    c = Fake("DELA246-3", "AW3225QF", "", {}, answers=False, ramp=CAL)
    monitors.BACKEND = lambda: [a, b, c]
    monitors._STRENGTH.clear()
    for k in ("mon_before", "mon_looks", "mon_look_on", "mon_caps", "mon_layer", "mon_ramp_before"):
        store.put(k, {})
    return a, b, c


def by(name):
    return {m["name"]: m for m in monitors.list_monitors()}[name]


# ---- reading
caps = monitors.parse_caps(AW)
check("capabilities are read: ranges and listed values", caps[0x10] == [] and caps[0x14] == [5, 8, 0x0B, 0x0C] and
      caps[0xDC] == [0, 5] and 0x87 not in caps, caps)
check("a broken capabilities string gives nothing", monitors.parse_caps("garbage") == {} and monitors.parse_caps(None) == {})
edid = bytearray(128)
edid[:8] = b"\x00\xff\xff\xff\xff\xff\xff\x00"
edid[8:10] = bytes([0x10, 0xAC]); edid[10:12] = bytes([0x7C, 0xA1]); edid[12:16] = (0x3037364C).to_bytes(4, "little")
edid[54:72] = b"\x00\x00\x00\xfc\x00AW2521HFL\n   "
check("a monitor's id and name come from its own EDID", monitors.parse_edid(bytes(edid)) == ("DELA17C-3037364C", "AW2521HFL"),
      monitors.parse_edid(bytes(edid)))
check("no EDID, no guess", monitors.parse_edid(b"") == (None, None))
check("makers are named from the EDID code", monitors.MAKERS["DEL"] == "Dell" and monitors.MAKERS["GSM"] == "LG"
      and monitors.MAKERS["SAM"] == "Samsung")

a, b, c = fresh()
ms = {m["name"]: m for m in monitors.list_monitors()}
A, B, C = ms["AW2521HFL"], ms["Full"], ms["AW3225QF"]
check("three screens found", len(ms) == 3)
check("only what the monitor lists is offered", set(A["controls"]) == {"brightness", "contrast", "red", "green", "blue", "volume"}
      and "sharpness" in B["controls"], sorted(A["controls"]))
check("picks show the monitor's own options by name", [o["name"] for o in A["choices"]["preset"]["options"]] ==
      ["6500K", "9300K", "Custom 1", "Custom 2"] and [o["name"] for o in A["choices"]["mode"]["options"]] == ["Standard", "Games"])
check("a monitor that doesn't answer still gets the picture layer and looks", C["ok"] is False and C["why"] == "no_ddc"
      and C["layer"]["ok"] and len(C["looks"]) == 8, C)
check("reading writes nothing", not a.writes and not b.writes and not c.writes and a.ramps == b.ramps == c.ramps == 0)
monitors.list_monitors()
check("capabilities are asked once, then remembered", a.asked == 1 and c.asked == 2, (a.asked, c.asked))

# ---- one control on the monitor
r = monitors.set_value(a.id, "brightness", 40)
check("a slider reaches the monitor", r["ok"] and r["v"] == 40 and a.v[0x10] == 40 and a.writes == [(0x10, 40)], (r, a.writes))
check("the old value is saved first", store.get("mon_before") == {a.id: {"brightness": 70}}, store.get("mon_before"))
monitors.set_value(a.id, "brightness", 55)
check("a second change keeps the first 'before'", store.get("mon_before")[a.id]["brightness"] == 70)
check("out-of-range values are held to the monitor's range", monitors.set_value(a.id, "contrast", 900)["v"] == 100 and
      monitors.set_value(a.id, "contrast", -5)["v"] == 0)
n = len(a.writes)
bad = [monitors.set_value(a.id, "input", 0x11), monitors.set_value(a.id, "reset", 1), monitors.set_value(a.id, "sharpness", 3),
       monitors.set_value(a.id, "preset", 0x04), monitors.set_value(a.id, "brightness", "abc"), monitors.set_value("nope", "brightness", 1),
       monitors.set_value(c.id, "brightness", 10)]
check("input, reset, unlisted controls and unlisted values are refused", not any(x["ok"] for x in bad) and len(a.writes) == n
      and not c.writes, (bad, a.writes[n:]))
allowed = set(monitors.FEATURES.values()) | {v[0] for v in monitors.CHOICES.values()}
check("the write list holds no reset, power or input code", not allowed & {0x04, 0x05, 0x06, 0x08, 0x0A, 0x60, 0xD6})

a, b, c = fresh()
r = monitors.set_value(a.id, "blue", 70)
check("a colour slider first switches to a custom slot", a.writes[:2] == [(0x14, 0x0B), (0x1A, 70)] and r["also"].get("preset") == 0x0B,
      (a.writes, r))
check("both old values are saved", store.get("mon_before")[a.id] == {"preset": 8, "blue": 100}, store.get("mon_before"))
n = len(a.writes)
monitors.set_value(a.id, "red", 90)
check("already in a custom slot: no second switch", a.writes[n:] == [(0x16, 90)], a.writes[n:])

# ---- the picture layer: maths
check("plain settings give plain colours", monitors._close(monitors.build_ramp({}), ID, 2))
mono = lambda r: all(b >= a_ for ch in range(3) for a_, b in zip(r[ch * 256:ch * 256 + 255], r[ch * 256 + 1:ch * 256 + 256]))
extremes = [{"gamma": 1.8, "shadows": 100, "punch": 40}, {"gamma": 2.6, "punch": -40, "dim": 50, "warmth": 2700},
            {"warmth": 10000, "red": 40, "green": 40, "blue": 40}, {"shadows": 100, "punch": -40}]
check("every curve only rises and stays in range", all(mono(monitors.build_ramp(p)) and min(monitors.build_ramp(p)) >= 0 and
      max(monitors.build_ramp(p)) <= 65535 for p in extremes))
warm = monitors.build_ramp({"warmth": 3400})
check("warmer means less blue than red at full white", warm[255] == 65535 and warm[767] < 45000, (warm[255], warm[767]))
lift = monitors.build_ramp({"shadows": 50})
check("shadow detail lifts the darks, keeps black black and white white", lift[0] == 0 and lift[40] > ID[40] * 1.2 and lift[255] == 65535)
check("dimming lowers white", monitors.build_ramp({"dim": 30})[255] < 47000)
cl = monitors.clean_layer({"warmth": "nan", "gamma": 9, "punch": -99, "red": None, "junk": 5})
check("broken or wild settings are held in range", cl["warmth"] == 6500 and cl["gamma"] == 2.6 and cl["punch"] == -40 and cl["red"] == 100
      and "junk" not in cl, cl)
check("half strength sits halfway", abs(monitors.build_ramp({"dim": 40}, 0.5)[255] - 65535 * 0.8) < 200)

# ---- the picture layer on screens
a, b, c = fresh()
r = monitors.set_layer(c.id, "warmth", 4000)
check("a screen without DDC/CI takes the picture", r["ok"] and r["v"] == 4000 and r["strength"] == 1.0 and c.ramps == 1, r)
check("its own curve is saved before the first change", store.get("mon_ramp_before")[c.id] == CAL)
check("the picture goes on top of its calibration, not instead of it", max(c.ramp[:256]) <= CAL[255] and
      monitors._close(c.ramp, monitors._compose(monitors.build_ramp({"warmth": 4000}), CAL), 2))
check("the setting is saved", store.get("mon_layer")[c.id]["warmth"] == 4000 and by("AW3225QF")["changed"])
monitors.set_layer(c.id, "punch", 10)
check("a second slider keeps the first", store.get("mon_layer")[c.id]["warmth"] == 4000 and store.get("mon_layer")[c.id]["punch"] == 10
      and store.get("mon_ramp_before")[c.id] == CAL)
check("an unknown picture key is refused", monitors.set_layer(c.id, "evil", 1)["ok"] is False and monitors.set_layer("nope", "dim", 5)["ok"] is False)
check("Plain gives the screen its own curve back", monitors.reset_layer(c.id) and c.ramp == CAL and
      c.id not in store.get("mon_layer") and c.id not in store.get("mon_ramp_before"))
k = c.ramps
check("Plain on a screen Lanes never touched leaves its calibration alone", monitors.reset_layer(c.id) and c.ramps == k and c.ramp == CAL)
nolayer = Fake("NOL0001-9", "Projector", "", {}, answers=False, ramp=False)
monitors.BACKEND = lambda: [nolayer]
m = monitors.list_monitors()[0]
check("a screen that takes neither is shown, with nothing to press", not m["ok"] and not m["layer"]["ok"] and not m["looks"]
      and monitors.set_layer(nolayer.id, "dim", 10)["ok"] is False)

a, b, c = fresh()
c.limit = 14000  # its calibration already sits 4,600 below plain at white
r = monitors.set_layer(c.id, "dim", 50)
check("where Windows limits the curve, Lanes takes what it allows and says how much", r["ok"] and 0 < r["strength"] < 1 and
      by("AW3225QF")["layer"]["strength"] == r["strength"], r)

# ---- keeping it on, and letting go
a, b, c = fresh()
monitors.set_layer(b.id, "warmth", 5000)
mine = list(b.ramp)
b.ramp = list(ID)  # Windows reset the colours (sleep, a display change)
check("after a reset the picture goes back on", monitors.keep_layers() == 1 and b.ramp == mine)
other = [min(65535, int(v * 0.6)) for v in ID]
b.ramp = list(other)  # a game set its own brightness curve
check("a curve someone else set is left alone", monitors.keep_layers() == 0 and b.ramp == other)
check("but at Lanes' start the picture goes on", monitors.keep_layers(first=True) == 1 and b.ramp != other)
check("nothing to keep, nothing done", monitors.keep_layers() == 0)
monitors.set_layer(c.id, "shadows", 30)
check("quitting gives every screen its own colours back", monitors.release_layers() == 2 and b.ramp == ID and c.ramp == CAL
      and not store.get("mon_ramp_before"), (b.ramp[:3], c.ramp[:3]))
check("and keeps the picture settings for the next start", set(store.get("mon_layer")) == {b.id, c.id})
check("the next start puts them back on", monitors.keep_layers(first=True) == 2 and b.ramp != ID and store.get("mon_ramp_before")[b.id] == ID)
check("letting go twice is harmless", monitors.release_layers() == 2 and monitors.release_layers() == 0)

# ---- looks
a, b, c = fresh()
names = ["Standard", "Vivid", "Cinema", "Filmmaker", "Game", "Sports", "Reader", "Night"]
la, lb, lc = ({l["name"]: l["values"] for l in by(n)["looks"]} for n in ("AW2521HFL", "Full", "AW3225QF"))
check("eight TV-style looks on every screen", list(la) == names and list(lb) == names and list(lc) == names)
check("Game picks the monitor's game mode and lifts shadows", la["Game"]["mode"] == 5 and lb["Game"]["mode"] == 5 and
      la["Game"]["layer"]["shadows"] == 35)
check("Filmmaker prefers sRGB and the plainest mode", (lb["Filmmaker"]["preset"], lb["Filmmaker"]["mode"]) == (1, 7), lb["Filmmaker"])
check("Cinema uses the monitor's movie mode where it has one", lb["Cinema"]["mode"] == 3 and la["Cinema"]["mode"] == 0)
check("the monitor gets a plain 6500K base so a look matches across screens", la["Night"]["preset"] == 5 and lb["Night"]["preset"] == 5)
check("on a screen without its own brightness, the picture dims instead", lc["Night"]["layer"]["dim"] > 0 and "brightness" not in lc["Night"]
      and la["Night"]["layer"]["dim"] == 0, (lc["Night"], la["Night"]))
check("Standard is plain", monitors.is_neutral(la["Standard"]["layer"]))
r = monitors.apply_look(a.id, "Night")
check("a look sets mode and colour before brightness, then the picture", r["ok"] and a.writes == [(0xDC, 0), (0x14, 5), (0x10, 25)]
      and r["set"]["layer"]["warmth"] == 3400 and a.ramps == 1, (a.writes, r))
check("the look is shown as on", by("AW2521HFL")["look"] == "Night")
monitors.set_value(a.id, "brightness", 30)
check("moving a slider afterwards clears it", by("AW2521HFL")["look"] is None)
monitors.apply_look(a.id, "Night")
monitors.set_layer(a.id, "warmth", 4500)
check("so does a picture slider", by("AW2521HFL")["look"] is None)
r = monitors.apply_look(c.id, "Cinema")
check("a look on a screen without DDC/CI sets the picture only", r["ok"] and set(r["set"]) == {"layer"} and not c.writes and c.ramps == 1)
r = monitors.apply_look(c.id, "Standard")
check("Standard puts its own colours back", r["ok"] and c.ramp == CAL, r)
check("an unknown look does nothing", monitors.apply_look(a.id, "Nope")["ok"] is False)

a, b, c = fresh()
monitors.apply_look(a.id, "Night")
monitors.set_value(a.id, "brightness", 30)
check("the user's version of a look is kept", monitors.save_look(a.id, "Night") and
      next(l for l in by("AW2521HFL")["looks"] if l["name"] == "Night")["custom"] is True)
mine = store.get("mon_looks")[a.id]["Night"]
check("it holds the settings as they are, the picture too, without volume", mine["brightness"] == 30 and "volume" not in mine and
      mine["layer"]["warmth"] == 3400, mine)
check("a new look can be added", monitors.save_look(a.id, "  Evening   desk ") and "Evening desk" in store.get("mon_looks")[a.id])
check("looks are per screen", b.id not in (store.get("mon_looks") or {}))
monitors.set_value(b.id, "preset", 4)
monitors.save_look(b.id, "Warm")
check("outside a custom slot the colour mix is left out of a look", not {"red", "green", "blue"} & set(store.get("mon_looks")[b.id]["Warm"]))
monitors.set_layer(c.id, "warmth", 3000)
check("a screen without DDC/CI can save a look too", monitors.save_look(c.id, "Late") and store.get("mon_looks")[c.id]["Late"] == {
      "layer": monitors.clean_layer({"warmth": 3000})}, store.get("mon_looks").get(c.id))
check("no empty name", monitors.save_look(a.id, "   ") is False)
check("removing the user's version brings Lanes' own back", monitors.delete_look(a.id, "Night") and
      next(l for l in by("AW2521HFL")["looks"] if l["name"] == "Night")["custom"] is False)
check("removing an added look", monitors.delete_look(a.id, "Evening desk") and not monitors.delete_look(a.id, "Evening desk"))

# ---- put back
a, b, c = fresh()
monitors.apply_look(a.id, "Game")
monitors.set_value(a.id, "contrast", 60)
check("the monitor is marked as changed", by("AW2521HFL")["changed"] is True and by("Full")["changed"] is False)
r = monitors.restore(a.id)
check("Put back returns every control and the picture to what they were", r == {"ok": True, "left": []} and
      (a.v[0x10], a.v[0x12], a.v[0x14], a.v[0xDC]) == (70, 75, 8, 0) and a.ramp == ID, (r, a.v))
check("and forgets the record", a.id not in (store.get("mon_before") or {}) and by("AW2521HFL")["changed"] is False)
check("nothing to put back is fine", monitors.restore(a.id) == {"ok": True, "left": []} and monitors.restore("nope")["ok"])
monitors.apply_look(c.id, "Vivid")
check("Put back on a screen without DDC/CI", monitors.restore(c.id) == {"ok": True, "left": []} and c.ramp == CAL)
a.refuse = (0x12,)
monitors.set_value(a.id, "brightness", 10)
store.put("mon_before", {a.id: {"brightness": 70, "contrast": 20}})
r = monitors.restore(a.id)
check("what the monitor refuses is named and stays on record", r == {"ok": False, "left": ["contrast"]} and a.id in store.get("mon_before"), r)
a.answers = False
check("a monitor that stopped answering keeps its record", monitors.restore(a.id)["ok"] is False and a.id in store.get("mon_before"))

# ---- a laptop: its built-in screen and a second monitor together
d = Fake("BOE0812-0", "Built-in display", "", {}, answers=False)
d.inst = r"DISPLAY\BOE0812\4&ab&0&UID8388688"
level = {"v": 60}
monitors._wmi_brightness = lambda fresh=False: {r"display\boe0812\4&ab&0&uid8388688_0": level["v"]}
d.get = lambda code: (level["v"], 100) if d.wmi and code == 0x10 else None
d.set = lambda code, v: d.wmi is not None and code == 0x10 and (level.update(v=v) or True)
e = Fake("GSM5B7F-7", "LG ULTRAGEAR", FULL, {0x10: 50, 0x12: 50, 0x14: 5, 0x16: 90, 0x18: 90, 0x1A: 90, 0x87: 5, 0xDC: 0})
monitors.BACKEND = lambda: [d, e]
store.put("mon_caps", {})
ms = {m["name"]: m for m in monitors.list_monitors()}
m = ms["Built-in display"]
check("the laptop's screen is recognised: brightness from Windows, plus the picture", m["ok"] and m["internal"] and
      list(m["controls"]) == ["brightness"] and not m["choices"] and m["layer"]["ok"], m)
check("and the monitor beside it gets its full controls", ms["LG ULTRAGEAR"]["ok"] and "preset" in ms["LG ULTRAGEAR"]["choices"])
check("the laptop's brightness can be set", monitors.set_value(d.id, "brightness", 35)["v"] == 35 and level["v"] == 35)
r = monitors.apply_look(d.id, "Night")
check("a look sets its brightness and its picture", r["set"].get("brightness") == 25 and "layer" in r["set"] and level["v"] == 25)
check("the same look on both screens", monitors.apply_look(e.id, "Night")["set"]["layer"] == r["set"]["layer"])

a,b,c = fresh()
monitors.set_layer(c.id,"dim",20)
c.limit = 0
check("reset refused", not monitors.reset_layer(c.id))
c.limit = None
check("reset retries the original calibration", monitors.reset_layer(c.id) and c.ramp == CAL)

a,b,c = fresh()
monitors.set_value(a.id,"brightness",40)
monitors.set_value(a.id,"mode",5)
a.v[0x10] = 70
def load_mode(code,value):
    if code == 0xDC:
        a.v[0x10] = 40
    return Fake.set(a,code,value)
a.set = load_mode
check("mode loads its own brightness during restore", monitors.restore(a.id)["ok"] and a.v[0x10] == 70)

monitors.BACKEND = lambda: []
check("no screen at all is not an error", monitors.list_monitors() == [] and monitors.keep_layers(first=True) == 0)

# ---- monitor profiles
a, b, c = fresh()
monitors.save_look(a.id, "Own look")
monitors.set_layer(c.id, "warmth", 4200)
saved_curve = list(c.ramp)
old_looks = store.get("mon_looks")
old_undo = store.get("mon_ramp_before")
name = 'Evening <&"'
check("profile capture records separate screens without writing hardware or replacing existing looks and undo",
      monitors.save_profile(name) and not a.writes and not b.writes and c.ramps == 1 and
      store.get("mon_looks")[a.id] == old_looks[a.id] and store.get("mon_ramp_before") == old_undo)
check("duplicate and invalid names are refused", not any(monitors.save_profile(n) for n in
      (name.lower(), None, {}, "", "a\n", "x" * 25)))
check("the old remove-look entry point cannot delete a profile", not monitors.delete_look(monitors.PROFILE_GROUP, name))
monitors.set_value(a.id, "brightness", 20)
b.v[0x10] = 25  # the monitor's own menu changed brightness after capture
monitors.set_layer(c.id, "warmth", 5100)
a.v[0x62] = 12
a.writes.clear()
extra = Fake("NEW0000-0", "Unrelated", FULL, {0x10: 22})
monitors.BACKEND = lambda: [c, extra, a]
check("availability counts only matching targets", monitors.profile_state()["profiles"] ==
      [{"name": name, "connected": 2, "total": 3}])
check("profile applies different snapshots in a new enumeration order and skips missing or unrelated screens",
      monitors.apply_profile(name) == {"applied": 2, "partial": 0, "failed": 0, "missing": 1} and
      a.writes == [(0x10, 70)] and not extra.writes and not extra.ramps and a.v[0x62] == 12 and c.ramp == saved_curve)
monitors.BACKEND = lambda: [b, c, a]
check("reapplying after reconnect restores the missing screen's own saved values", monitors.apply_profile(name)["applied"] == 3
      and b.v[0x10] == 50 and store.get("mon_before")[b.id]["brightness"] == 25)
check("Put back on a screen first changed by a profile restores its prior brightness",
      monitors.restore(b.id)["ok"] and b.v[0x10] == 25)
check("Put back still restores the original calibration", monitors.restore(c.id)["ok"] and c.ramp == CAL)
c.limit = 0
a.v[0x10] = 20
a.refuse = (0x10,)
check("refused controls and curves report partial or failed and leave no deferred curve",
      monitors.apply_profile(name) == {"applied": 1, "partial": 1, "failed": 1, "missing": 0} and
      c.id not in store.get("mon_layer") and c.id not in store.get("mon_ramp_before"))
a.gdi = c.gdi = "DISPLAY1"
check("shared outputs do not receive individual picture curves", monitors.profile_state()["profiles"][0]["connected"] == 2)
a.profile_identity = c.profile_identity = "Ambiguous"
check("ambiguous monitors are skipped", monitors.apply_profile(name)["missing"] == 2)
saved = store.get("mon_looks")
profile = saved[monitors.PROFILE_GROUP][name]
next(iter(profile.values()))["volume"] = 70
store.put("mon_looks", saved)
monitors.BACKEND = Mock(side_effect=AssertionError("invalid profiles must not enumerate monitors"))
check("invalid stored controls are refused before enumerating", monitors.apply_profile(name) is None)
check("removing a profile leaves single-screen looks and existing undo intact", monitors.remove_profile(name) and
      store.get("mon_looks")[a.id] == old_looks[a.id] and store.get("mon_before")[a.id]["brightness"] == 70)


# The Windows device paths can be distinct even when EDID-based undo keys collide.
a, b, c = fresh()
a.profile_identity, b.profile_identity = "path-a", "path-b"
a.gdi, b.gdi = "DISPLAY1", "DISPLAY2"
monitors.BACKEND = lambda: [a, b]
assert monitors.save_profile("Pair")
a.v[0x10], b.v[0x10] = 10, 20
b.id = a.id
check("profiles skip displays sharing an undo ID despite separate instance paths",
      not monitors.profile_state()["can_save"] and not monitors.save_profile("Unsafe") and
      monitors.apply_profile("Pair")["missing"] == 2 and not a.writes and not b.writes and
      not store.get("mon_before"))
# Windows enumeration can append an order-dependent GDI suffix to a duplicate EDID.
a.profile_base_id = b.profile_base_id = a.id
b.id += "@DISPLAY2"
check("display suffixes do not turn duplicate EDIDs into stable undo keys",
      not monitors.profile_state()["can_save"] and monitors.apply_profile("Pair")["missing"] == 2)

a, b, c = fresh()
assert monitors.save_profile("Sample")
example = store.get("mon_looks")[monitors.PROFILE_GROUP]["Sample"]
many = {f"Desk {n}": example for n in range(20)}
store.put("mon_looks", {monitors.PROFILE_GROUP: {"Invalid": None, **many}})
status = monitors.profile_state()
check("an extra invalid entry does not hide the twenty usable profiles",
      len(status["profiles"]) == 20 and not status["can_save"] and not monitors.save_profile("Overflow"))
check("a valid profile can be removed and replaced without deleting malformed records",
      monitors.remove_profile("Desk 0") and monitors.save_profile("Replacement") and
      "Invalid" in store.get("mon_looks")[monitors.PROFILE_GROUP])

# Windows limits the ramp while HDR is active. Stored sliders still show the full request.
a, b, c = fresh()
assert monitors.set_layer(c.id, "dim", 50)["strength"] == 1
full = list(c.ramp)
assert monitors.save_profile("Contrast") and monitors.restore(c.id)["ok"]
c.hdr, c.limit = (True, True), 14000
limited = monitors.apply_profile("Contrast")
check("a limited HDR curve is reported as partial on first apply",
      limited["partial"] == 1 and c.ramp != full and 0 < by(c.name)["layer"]["strength"] < 1)
check("unchanged Picture sliders do not make a partial HDR curve a full success",
      monitors.apply_profile("Contrast")["partial"] == 1)
c.hdr, c.limit = (True, False), None
count = c.ramps
applied = monitors.apply_profile("Contrast")
check("explicit reapply after HDR switches off retries the full curve",
      applied["applied"] == 3 and c.ramps > count and c.ramp == full and by(c.name)["layer"]["strength"] == 1)
check("HDR retry keeps the original calibration for Put back", monitors.restore(c.id)["ok"] and c.ramp == CAL)

# Some drivers acknowledge a curve without applying it. Verify the actual result.
c.hdr = (True, True)
c.ramp_set = lambda curve: True
check("an ignored HDR write fails without scheduling the ignored curve",
      monitors.apply_profile("Contrast")["failed"] == 1 and c.ramp == CAL and
      c.id not in store.get("mon_layer") and c.id not in store.get("mon_ramp_before"))
c.ramp_set = lambda curve: True if curve == full else Fake.ramp_set(c, curve)
check("ignored full curve steps down to a verified partial curve",
      monitors.apply_profile("Contrast")["partial"] == 1 and c.ramp != CAL and c.ramp != full)
c.ramp_set = lambda curve: True
check("ignored Put back and shutdown writes retain the user's calibration",
      monitors.restore(c.id)["left"] == ["picture"] and monitors.release_layers() == 0 and
      store.get("mon_ramp_before")[c.id] == CAL)
del c.ramp_set
assert monitors.restore(c.id)["ok"] and c.ramp == CAL

count = c.ramps
c.ramp_get = lambda: Fake.ramp_get(c) if c.ramps == count else None
check("lost readback stops writes and keeps Put back without a deferred profile",
      monitors.apply_profile("Contrast")["failed"] == 1 and c.ramps == count + 1 and
      c.id not in store.get("mon_layer") and store.get("mon_ramp_before")[c.id] == CAL and
      by(c.name)["changed"])
del c.ramp_get
check("Put back after lost readback restores the original calibration",
      monitors.restore(c.id)["ok"] and c.ramp == CAL)

print(f"{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
