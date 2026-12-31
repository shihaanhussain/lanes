"""Window placement math plus an optional hidden real pywebview round trip."""
import sys
from pathlib import Path
import tempfile

sys.path.insert(0,sys.argv[1])
import window_placement as place

saved = dict(screen="DISPLAY1", dpi=96, width=1000, height=700, x=50, y=60)
assert place.valid(saved)
for bad in [None, [], {}, dict(saved, width=True), dict(saved, dpi=0), dict(saved, x=10**15)]:
    assert not place.valid(bad)
    place.restore(None, bad)
assert place.fit(saved, (-2560,32,2560,1408),144,True)==(-2485,122,1500,1050)
assert place.fit(saved, (0,0,1920,1080),96,False)==(460,190,1000,700)
assert place.fit(saved, (0,0,900,580),144,True)==(0,0,900,580)
assert place.fit(dict(saved,x=-90,y=999), (10,0,1200,800),96,True)==(10,100,1000,700)
print("PASS DPI, negative origins, missing displays, small work areas and invalid bounds")

if "--native" in sys.argv:
    import webview
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        errors, writes, checks = [], [], []
        w=webview.create_window("Lanes placement test", html="<p>Test</p>", hidden=True)
        def load(path, default):
            original=place.capture(w.native)
            return dict(original, x=15, y=13, width=1000, height=650, maximized="--max" in sys.argv)
        place.attach(w, None, load, lambda path,data:writes.append(data), lambda *err:errors.append(err))
        def check():
            checks.append(place.capture(w.native))
        w.events.before_show += check
        def finish():
            if not w.events.loaded.wait(8):
                errors.append("WebView did not load")
            w.destroy()
        webview.start(finish, storage_path=tmp, private_mode=False)
        print(checks,writes,errors)
        assert checks and writes and not errors and checks==writes
        assert checks[0]["maximized"] == ("--max" in sys.argv)
        assert checks[0]["x"]<=15 and checks[0]["y"]<=13
        print("PASS hidden native form startup and shutdown")
