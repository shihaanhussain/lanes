"""No live games or Windows settings. Feed known present intervals through storage and the API."""
import json
from pathlib import Path
import runpy
import sys
from unittest.mock import patch

sys.path.insert(0, sys.argv[1])
root=Path(sys.argv[1])
import tweaks
import store

def check():
    stats=tweaks.FrameStats("sample.exe")
    for v in [0,-1,5000,9999,float("nan"),float("inf")]:
        stats.add(v)
    assert stats.frames==0 and stats.summary() is None
    samples=[1000/144]*95+[1000/144+.0001, 1000/60, 1000/60+.001, 50, 4999]
    for ms in samples:
        stats.add(ms)
    s=stats.summary()
    bars=s["pacing"]["met"]
    for k in tweaks.FRAME_TARGETS:
        assert bars[str(k)] == sum(ms<=1000/k for ms in samples)
    assert bars["144"]==95 and bars["60"]==97 and s["pacing"]["long"]==2
    assert len(json.dumps(s))<1024
    assert abs(s["duration_ms"]-sum(samples))<.001
    assert s["pacing"]["p50"]<=s["pacing"]["p95"]<=s["pacing"]["p99"]
    # A comma in a quoted application name must not shift the timing column.
    lines=["Application,FrameTime,Other"]+['"demo, app",3.125,42']*100
    short=tweaks.summarize(lines,"fast.exe").summary()
    assert short["seconds"]==0 and short["duration_ms"]==312.5 and short["avg_fps"]==320
    assert short["pacing"]["met"]["360"]==0
    print("PASS exact boundaries, hitch and pause handling, quoted CSV, short capture")

    api=runpy.run_path(str(root/"lanes_app.pyw"))
    legacy=dict(game="fast.exe",frames=100,seconds=1,low1=88,low01=75)
    rows=[dict(start=i+1,end=i+2,profile="Gaming",fps=entry) for i,entry in enumerate((legacy,short))]
    with patch.object(store,"DB",Path(sys.argv[2])/"pacing.db"),patch.object(tweaks,"presentmon",return_value=None):
        for row in rows:
            store.add_session(row)
        result=api["Api"].history(None)["fast.exe"]
        assert result[0]["pacing"] is None and result[0]["avg"]==100
        assert result[1]["pacing"]==short["pacing"] and result[1]["avg"]==320
        assert api["smoothness"]()["rows"][0]["avg"]==200/1.3125
        for i in range(30):
            store.add_session(dict(rows[1],start=i+3,end=i+4))
        result=api["Api"].history(None)["fast.exe"]
        assert len(result)==32 and result[1]["pacing"] is None and all(r["pacing"] for r in result[2:])
        assert store.sessions()[1]["fps"]["pacing"]==short["pacing"]
    print("PASS historical compatibility, SQLite, bounded API detail and weighted frame rate")
check()
