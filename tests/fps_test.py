"""Frame-time pipeline with a stand-in PresentMon (a .bat printing a known CSV). Usage: py fps_test.py <lanes dir> <work dir>"""
import os, sys, threading, time
from pathlib import Path

LANES, WORK = Path(sys.argv[1]), Path(sys.argv[2])
import shutil; H = WORK / "fpshome"; shutil.rmtree(H, ignore_errors=True); H.mkdir(parents=True)
os.environ["LANES_HOME"] = str(H)
sys.path.insert(0, str(LANES))
import tweaks
tweaks.FPS_LIVE = H / "fps_live.json"
tweaks._run = lambda *a, **kw: None  # never stop a real trace

results = []
def check(name, ok):
    ok = bool(ok); results.append(ok); print(("PASS " if ok else "FAIL ") + name, flush=True)

# 9900 frames at 5 ms, 90 at 10 ms, 10 at 20 ms, plus a 9 s loading hitch that must be ignored
csv = WORK / "fake.csv"
rows = ["Application,ProcessID,SwapChainAddress,Runtime,SyncInterval,PresentFlags,Dropped,TimeInSeconds,MsBetweenPresents"]
ms = [5.0] * 9900 + [10.0] * 90 + [20.0] * 10 + [9000.0]
rows += [f"game.exe,1,0x0,DXGI,0,0,0,{i},{m}" for i, m in enumerate(ms)]
csv.write_text("\n".join(rows) + "\n")
bat = WORK / "fakepm.bat"
bat.write_text(f'@type "{csv}"\r\n@ping -n 3 127.0.0.1 >nul\r\n')
tweaks.presentmon = lambda: bat

s = tweaks.summarize(open(csv), "game.exe").summary()
check("average fps", abs(s["avg_fps"] - 197.6) < 0.2)
check("1% low = 99th percentile frame", abs(s["low1"] - 199.0) < 0.5)
check("0.1% low catches the 10 ms frames", abs(s["low01"] - 99.8) < 0.5)
check("9 s loading hitch ignored", s["frames"] == 10000)

check("stop with nothing running returns at once", tweaks.fps_stop(wait=3) is None)
tweaks._fps_write("test", "game.exe")
t = threading.Thread(target=tweaks.fps_capture, args=("game.exe","test"), daemon=True); t.start()
def live():
    for _ in range(20):
        if (tweaks.fps_live() or {}).get("frames"):
            return True
        time.sleep(0.5)
check("live numbers while playing", live())
time.sleep(1)
t0 = time.time()
final = tweaks.fps_stop(wait=10)
check("stop returns the final summary", final and final["frames"] == 10000 and final["done"])
check("stop is quick", time.time() - t0 < 8)
check("stop flag cleaned up", not tweaks.FPS_STOP.exists())
check("bad game names refused by the admin side", not tweaks.GAME_EXE.fullmatch('x.exe" & calc & ".exe')
      and tweaks.GAME_EXE.fullmatch("VALORANT-Win64-Shipping.exe"))
print(f"{sum(results)}/{len(results)} passed")
