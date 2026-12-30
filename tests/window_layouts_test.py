"""Synthetic desktop only. No Windows inspection or movement is permitted in this suite."""
import copy
from pathlib import Path
import sys
from unittest.mock import patch
sys.path.insert(0, sys.argv[1])
import window_layouts as mod

screens = [dict(id="A", primary=True, area=[0,0,1600,860]),
           dict(id="B", primary=False, area=[-1920,20,0,1080])]
initial = [dict(id="w1", app="Editor", key="editor", device="A", box=[20,20,580,600]),
           dict(id="w2", app="Terminal", key="terminal", device="B", box=[-1200,40,-100,800])]
windows = copy.deepcopy(initial)
data, moves = {}, []


def put(k, v):
    data[k] = copy.deepcopy(v)


def snapshot():
    return copy.deepcopy(screens), copy.deepcopy(windows)


def move(win, target, screen):
    assert data.get(mod.UNDO), "No recovery record"
    item = next(w for w in windows if w["id"] == win["id"])
    assert win["box"] == item["box"]
    item.update(device=screen["id"], box=list(target))
    moves.append(item["id"])
    return list(target)


def rule(key, dev, zone):
    return {"window": key, "device": dev, "zone": zone}


def invalid(cfg):
    try:
        mod.save(cfg)
    except ValueError:
        return
    raise AssertionError("Invalid layout accepted")


with patch.object(mod, "_snapshot", snapshot), patch.object(mod, "_move", move), \
     patch.object(mod, "_modes", lambda: ["Code","Work"]), \
     patch.object(mod.store, "get", lambda k,d=None: copy.deepcopy(data.get(k,d))), \
     patch.object(mod.store, "put", put):
    mod.switch(None, "Code")
    assert not moves
    cfg = dict(name="Editor", mode="Code", enabled=False,
               rules=[rule("w1","B","wide"),rule("w2","A","right")])
    invalid(dict(cfg, rules=[rule("w1","C","wide")]))
    invalid(dict(cfg, rules=[rule("w1","A","invalid")]))
    invalid(dict(cfg, rules=[cfg["rules"][0]]*2))
    ident = mod.save(cfg)
    assert not mod.state()["undo"]
    mod.switch(None, "Code")
    assert not moves
    mod.apply(ident)
    assert windows[0]["box"] == [-1920,20,-768,1080]
    assert windows[1]["box"] == [800,0,1600,860]
    assert mod.state()["undo"]
    mod.undo()
    assert windows == initial
    cfg.update(id=ident,enabled=True)
    mod.save(cfg)
    invalid(dict(cfg, id="", name="Other"))
    mod.switch(None, "Code")
    assert windows != initial
    n=len(moves)
    mod.switch("Code","Code")
    assert len(moves)==n
    mod.switch("Code", None)
    assert windows==initial
    mod.switch(None, "Code")
    windows[0]["box"]=[-800,100,-300,500]
    mod.switch(None,None)  # watcher recovery
    assert windows[0]["box"]==[-800,100,-300,500] and windows[1]==initial[1]
    windows=copy.deepcopy(initial)
    # A minimized window disappears from eligible enumeration. Its undo must
    # outlive another mode applying to a different window and then stopping.
    work = mod.save(dict(name="Work", mode="Work", enabled=True,
                         rules=[rule("w1","A","right"),rule("w2","A","left")]))
    mod.switch(None, "Code")
    hidden = windows.pop(0)
    with patch.object(mod, "_still_open", return_value=True):
        mod.switch("Code", "Work")
        assert set(r["window"] for r in data[mod.UNDO]["rows"]) == {"w1","w2"}
        mod.switch("Work", None)
        assert mod.state()["undo"] and windows == [initial[1]]
    windows.insert(0, hidden)
    mod.undo()
    assert windows == initial and not mod.state()["undo"]

    # A disconnected original screen must never redirect Undo to the other one.
    mod.apply(ident)
    removed = screens.pop()
    mod.undo()
    assert data[mod.UNDO]["rows"][0]["window"] == "w2"
    assert windows[1]["device"] == "A"
    screens.append(removed)
    mod.undo()
    assert windows == initial and not mod.state()["undo"]

    mod.apply(ident)
    with patch.object(mod, "_move", side_effect=[None, OSError("denied")]):
        assert "2 still pending" in mod.undo()
        assert len(data[mod.UNDO]["rows"]) == 2
    mod.undo()
    assert windows == initial and not mod.state()["undo"]

    # A deliberate move wins even if the next mode mentions the same window.
    mod.switch(None, "Code")
    windows[0]["box"] = [-850,130,-260,510]
    mod.switch("Code", "Work")
    assert windows[0]["box"] == [-850,130,-260,510]
    mod.switch("Work", None)
    assert windows[0]["box"] == [-850,130,-260,510] and not mod.state()["undo"]
    windows = copy.deepcopy(initial)

    # Expired HWNDs do not leave a permanent undo queue.
    mod.apply(ident)
    windows.pop(0)
    with patch.object(mod, "_still_open", return_value=False):
        mod.undo()
    assert not mod.state()["undo"] and windows == [initial[1]]
    windows = copy.deepcopy(initial)
    mod.remove(work)
    windows[0]["id"]="relaunched"
    windows.append(dict(windows[0], id="duplicate"))
    n=len(moves)
    mod.apply(ident)
    assert moves[n:]==["w2"], "Ambiguous relaunched process moved"
    mod.undo()
    windows.pop()
    mod.apply(ident)
    assert windows[0]["device"]=="B"
    mod.undo()
    windows=copy.deepcopy(initial)
    capture = mod.save(dict(name="Current",rules=[rule("w1","A","capture")]))
    assert mod.state()["layouts"][-1]["rules"][0]["zone"]=="saved"
    windows[0]["box"]=[0,0,400,500]
    mod.apply(capture)
    assert windows[0]==initial[0]
    mod.undo()
    windows=copy.deepcopy(initial)
    screens.pop()
    windows.pop()
    n=len(moves)
    mod.apply(ident)
    assert len(moves)==n
    mod.remove(ident)
    assert len(mod.state()["layouts"])==1

    # Save an edge placement on the secondary display, then simulate Windows
    # placing that window on a smaller main display after disconnection.
    screens.append(removed)
    windows[0].update(device="B", box=[-480, -100, 160, 430])
    docked = mod.save(dict(name="Docked", rules=[rule("w1", "B", "capture")]))
    saved = copy.deepcopy(data[mod.SAVED])
    screens.pop()
    screens[0]["area"] = [-1200, -800, 0, 0]
    before = dict(windows[0], device="A", box=[-1100, -700, -600, -300])
    windows[:] = [copy.deepcopy(before), dict(before, id="unrelated")]
    n = len(moves)
    mod.apply(docked)
    assert len(moves) == n
    result = mod.apply(docked, True)
    assert "Used the main display for 1" in result
    assert moves[n:] == ["w1"]
    assert windows[0]["box"] == [-400, -800, 0, -400]
    assert windows[1]["box"] == before["box"] and data[mod.SAVED] == saved
    mod.undo()
    assert windows[0] == before

    # A sole same-app replacement is still unrelated to this explicit fallback.
    windows.pop(0)
    n = len(moves)
    mod.apply(docked, True)
    assert len(moves) == n
    windows.insert(0, copy.deepcopy(before))
    for invalid_flag in ("true", 1, [], None):
        try:
            mod.apply(docked, invalid_flag)
        except ValueError:
            continue
        raise AssertionError("Invalid fallback flag accepted")

    # Undo of a rescued window must keep it reachable even when its starting
    # position was wholly offscreen. The underlying saved rule stays the same.
    windows[0]["box"] = [100, -700, 500, -300]
    mod.apply(docked, True)
    mod.undo()
    assert windows[0]["box"] == [-400, -700, 0, -300]
    assert not mod.state()["undo"]

    # Reconnection at a changed work area uses the saved display again.
    screens.append(dict(removed, area=[0, -700, 960, 0]))
    mod.apply(docked)
    assert windows[0]["device"] == "B"
    assert windows[0]["box"] == [640, -700, 960, -350]
    assert data[mod.SAVED] == saved
    mod.undo()
    assert windows[0]["box"] == [-400, -700, 0, -300]

    # A different window of the same app never takes over a place that hung off the edge.
    edge = dict(window="gone", key=windows[0]["key"], app="Editor", device="A", zone="saved", unique=True)
    for rect, count in (([.95, .1, 1.25, .6], 0), ([.1, .1, .6, .6], 1), ([-.03, .1, .47, .6], 1)):
        n = len(moves)
        with patch.object(mod, "_snapshot", lambda: (copy.deepcopy(screens), copy.deepcopy(windows[:1]))):
            mod._apply(dict(rules=[dict(edge, rect=rect)]), "")
        assert len(moves) == n + count, (rect, moves[n:])
        if count:
            mod.undo()

    area = [0, 0, 1920, 1080]
    assert all(mod._shows(mod._coords([x, 100, x+160, 200], area), area) for x in range(1760))

    # A small window saved on a large display keeps a usable size on a smaller one.
    assert mod._target([.1, .1, .178, .193], [0, 0, 1920, 1080]) is None
    assert mod._target([.1, .1, .178, .193], [0, 0, 1920, 1080], grow=True) == [192, 108, 352, 208]
    assert mod._target([.5, .1, .5, .5], [0, 0, 1920, 1080], grow=True) is None
    # Undo fits a far away box to the display it returns to, whatever its old coordinates.
    assert mod._fit([4000, 100, 4400, 500], [-800, 0, 0, 600]) == [-400, 100, 0, 500]
    # Reachable means the title bar can be grabbed, not that any strip shows.
    screen = [0, 0, 1920, 1040]
    assert mod._reachable([-8, -8, 900, 700], screen) and mod._reachable([1860, 10, 2300, 500], screen)
    for box in ([100, -300, 500, 10], [1900, 10, 2300, 500], [100, 1035, 500, 1400]):
        assert not mod._reachable(box, screen)

    # Editing metadata must never promote a same-app replacement to the original.
    screens[0]["area"] = [0, 0, 3840, 1080]
    windows[:] = [dict(initial[0], box=[3648, 108, 4800, 648])]
    edge_id = mod.save(dict(name="Edge", rules=[rule("w1", "A", "capture")]))
    screens[0]["area"] = [0, 0, 1920, 1080]
    windows[0].update(id="other", box=[50, 50, 400, 500])
    n = len(moves)
    mod.apply(edge_id)
    assert len(moves) == n
    for changes in (dict(name="Renamed"), dict(mode="Work", enabled=True)):
        draft = next(l for l in mod.state()["layouts"] if l["id"] == edge_id)
        assert draft["rules"][0]["live"] == "other"
        invalid(dict(draft, rules=draft["rules"] + [rule("other", "A", "left")]))
        mod.save(dict(draft, **changes))
        mod.apply(edge_id)
        assert len(moves) == n, "Metadata edit moved another window"
        assert data[mod.SAVED][-1]["rules"][0]["window"] == "w1"
    mod.switch(None, "Work")
    assert len(moves) == n
print("PASS synthetic layout capture, display changes, safe fallback, automatic restore and undo")
