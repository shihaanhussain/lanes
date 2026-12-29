"""Test the previous installed updater against a candidate ZIP via a private loopback feed.
Run with the old extracted bundle root and the full path to the signed candidate ZIP.
Uses a real installed copy under a disposable account directory and registry entry.
"""
import http.server
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import threading
import uuid
import winreg

script = Path(__file__).resolve()


def setup(base, wizard, mode):
    sys.path[:0] = [str(wizard.parent), str(wizard.parent.parent)]
    import install_runtime as rt
    rt.UNINSTALL_KEY = os.environ["TRIAL_KEY"]
    rt.OLD_RUNTIME_KEY = rt.UNINSTALL_KEY + "Old"
    rt.desktop_dir = lambda: base / "desktop"
    rt.refresh_helper = lambda *a: "skipped"
    assert all(p.resolve().is_relative_to(base) for p in (rt.APP_DIR,rt.START_MENU_LNK,rt.STARTUP_LNK))
    if mode == "install":
        assert rt.install()["version"] == os.environ["TRIAL_PREVIOUS"]
        return
    import tkinter as tk
    import setup_window as sw
    window = tk.Tk()
    window.withdraw()
    dialog = sw.Setup(window)
    result = []
    def inspect():
        if "open" in dialog.buttons:
            result.append(True)
            window.destroy()
        elif "again" in dialog.buttons:
            print(dialog.body.cget("text"),flush=True)
            window.destroy()
        else:
            window.after(200, inspect)
    window.after(10,dialog.buttons["update"].invoke)
    window.after(200,inspect)
    window.after(160000,window.destroy)
    window.mainloop()
    assert result


def old_app(base, path):
    sys.path[:0] = [str(path.parent),str(path.parent/"audio_vendor")]
    app = runpy.run_path(str(path))
    assert app["VERSION"] == os.environ["TRIAL_PREVIOUS"] and app["HERE"] == app["INSTALL_DIR"] / "app"
    api = app["API"]
    app["store"].put("trial-marker", 712)
    selected = api.check_update(True)
    assert selected and selected["version"] == os.environ["TRIAL_VERSION"], selected
    print("Installed", os.environ["TRIAL_PREVIOUS"], "found",selected["version"],flush=True)
    import setup_files
    quit_requested = threading.Event()
    threading.Thread(target=setup_files.listen_for_upgrade,
                     args=(path,quit_requested.set,lambda:False),daemon=True).start()
    # Preserve the exact updater/download/verification code. Intercept the launch
    # only to isolate the wizard and click its real Update button automatically.
    launch = subprocess.Popen
    def isolated(args, **kwargs):
        wizard = Path(args[-1])
        assert wizard.name == "setup_window.py" and wizard.resolve().is_relative_to(base)
        assert Path(args[0]).resolve().is_relative_to(base)
        env = kwargs["env"]
        env.pop("LANES_UPDATE_API",None)
        proc = launch([str(Path(args[0]).with_name("python.exe")), "-B","-s", str(script),
                       "wizard",str(base),str(wizard)], **kwargs)
        (base/"pid").write_text(str(proc.pid))
        return proc
    subprocess.Popen = isolated
    result = api.install_update()
    assert result.startswith("Setup is open"), result
    assert quit_requested.wait(45), "the new installer did not request a clean exit"
    print(os.environ["TRIAL_PREVIOUS"],"received the upgrade quit request",flush=True)


def run(old, archive):
    import re
    previous = re.search(r'^VERSION = "([0-9.]+)"', (old/"app/lanes_app.pyw").read_text(encoding="utf8"),re.M)[1]
    version = archive.name.removeprefix("Lanes-").removesuffix("-win64.zip")
    files = {"/"+archive.name+suffix: Path(str(archive)+suffix) for suffix in ("",".sha256",".sig")}
    class Feed(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/latest":
                data=json.dumps(dict(tag_name="v"+version,assets=[dict(name=p.name,size=p.stat().st_size,
                    browser_download_url=url+k) for k,p in files.items()])).encode()
            elif self.path in files:
                data=files[self.path].read_bytes()
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Length",str(len(data)))
            self.end_headers()
            self.wfile.write(data)
    key = "Software\\LanesUpdateTrial_" + uuid.uuid4().hex
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, http.server.ThreadingHTTPServer(("127.0.0.1",0),Feed) as server:
        url = "http://127.0.0.1:"+str(server.server_port)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        base = Path(tmp).resolve()
        app = base/"local/Programs/Lanes/app"
        env = dict(os.environ,LOCALAPPDATA=str(base/"local"),APPDATA=str(base/"roaming"),
                   LANES_HOME=str(base/"home"),LANES_DB=str(base/"home/lanes.db"),TRIAL_KEY=key,TRIAL_VERSION=version,TRIAL_PREVIOUS=previous)
        def call(py,*args):
            subprocess.run([str(py),"-B","-s",*map(str,args)],cwd=base,env=env,check=True,timeout=210)
        try:
            call(old/"py/python.exe",script,"install",base,old/"app/build/setup_window.py")
            env["LANES_UPDATE_API"]=url+"/latest"
            call(app/"py/python.exe",script,"old",base,app/"lanes_app.pyw")
            import time
            end=time.monotonic()+180
            while not (base/"wizard-result").exists() and time.monotonic()<end:
                time.sleep(.25)
            assert (base/"wizard-result").read_text()=="ok"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,key) as k:
                assert winreg.QueryValueEx(k,"DisplayVersion")[0]==version
            env.pop("LANES_UPDATE_API")
            call(app/"py/python.exe","-c","import runpy,sys;sys.path.insert(0,sys.argv[1]);a=runpy.run_path(sys.argv[1]+'/lanes_app.pyw');assert a['VERSION']==sys.argv[2] and a['store'].get('trial-marker')==712",app,version)
            print("PASS",previous,"installed updater to",version,"including setup, clean close, registration and retained data")
        finally:
            server.shutdown()
            try:winreg.DeleteKey(winreg.HKEY_CURRENT_USER,key)
            except FileNotFoundError:pass


if __name__=="__main__":
    if len(sys.argv)==3:
        run(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve())
    else:
        mode,base,path=sys.argv[1],Path(sys.argv[2]),Path(sys.argv[3])
        if mode=="old":
            old_app(base,path)
        else:
            try:
                setup(base,path,mode)
            except BaseException:
                (base/"wizard-result").write_text("failed")
                raise
            if mode=="wizard":
                (base/"wizard-result").write_text("ok")
