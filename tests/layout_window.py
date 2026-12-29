"""Opt-in local Windows test. Only move the temporary window started by this script."""
import ctypes, os, subprocess, sys, tempfile, time
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    os.environ.update(LANES_HOME=tmp,LANES_DB=str(Path(tmp)/"layout.db"))
    import window_layouts as wl
    child=subprocess.Popen([sys.executable,"-B","-c",
        'import tkinter as t;w=t.Tk();w.title("Lanes layout verification");w.geometry("405x220+88+120");w.after(18000,w.destroy);w.mainloop()'],
        creationflags=subprocess.CREATE_NO_WINDOW)
    def ours(win):
        pid=ctypes.c_ulong()
        ctypes.windll.user32.GetWindowThreadProcessId(ctypes.c_void_p(win["hwnd"]),ctypes.byref(pid))
        return child.poll() is None and pid.value==child.pid
    snapshot=wl._snapshot
    def isolated():
        screens,windows=snapshot()
        return screens,[w for w in windows if ours(w)]
    try:
        with patch.object(wl,"_snapshot",isolated):
            for attempt in range(25):
                time.sleep(.2)
                screens,windows=isolated()
                if windows:break
            assert len(windows)==1
            w=windows[0]
            ident=wl.save(dict(name="Verification",mode="",enabled=False,
                rules=[dict(window=w["id"],device=w["device"],zone="right")]))
            print(wl.apply(ident))
            assert not wl._near(w["box"],isolated()[1][0]["box"])
            print(wl.undo())
            assert wl._near(w["box"],isolated()[1][0]["box"])
            print("PASS disposable Windows window moved and restored")
    finally:
        if child.poll() is None:
            child.terminate()
            child.wait(timeout=5)
