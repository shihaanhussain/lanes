"""Test the previous installed updater against a candidate ZIP via a private loopback feed.
Run with the signed previous ZIP, signed candidate ZIP and a new private report path.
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
if not __debug__:
    raise SystemExit("The updater trial requires Python assertions.")



def publish(base, name, text):
    pending = base/(name+".tmp")
    pending.write_text(text, encoding="ascii")
    os.replace(pending, base/name)


def wait_for_wizard(base):
    # The installed app has to exit before the separate wizard can finish.
    # Join only our child from the temporary runtime, never a reused PID.
    import psutil
    marker = base/"pid"
    if not marker.exists():
        return
    info = json.loads(marker.read_text(encoding="ascii"))
    try:
        proc = psutil.Process(info["pid"])
        if proc.create_time() != info["created"]:
            return
        if not Path(proc.exe()).resolve().is_relative_to(base):
            raise RuntimeError("Installer escaped the test profile")
        result = proc.wait(timeout=190)
        if result not in (None, 0):
            raise RuntimeError("Update wizard failed")
    except psutil.NoSuchProcess:
        pass


def setup(base, wizard, mode):
    sys.path[:0] = [str(wizard.parent), str(wizard.parent.parent)]
    import install_runtime as rt
    rt.UNINSTALL_KEY = os.environ["TRIAL_KEY"]
    rt.OLD_RUNTIME_KEY = rt.UNINSTALL_KEY + "Old"
    rt.desktop_dir = lambda: base / "desktop"
    rt.refresh_helper = lambda *a: "skipped"
    assert all(p.resolve().is_relative_to(base) for p in (rt.APP_DIR,rt.START_MENU_LNK,rt.STARTUP_LNK))
    # Limit process discovery to the disposable installed updater.
    import psutil
    def trial_processes(attrs):
        if mode == "wizard":
            try:
                process = psutil.Process(int(os.environ["TRIAL_PID"]))
                if Path(process.exe()).resolve() == (rt.APP_DIR/"py/python.exe").resolve():
                    process.info = process.as_dict(attrs=attrs)
                    yield process
            except psutil.NoSuchProcess:
                return
    psutil.process_iter = trial_processes
    if mode == "install":
        assert rt.install()["version"] == os.environ["TRIAL_PREVIOUS"]
        return
    import tkinter as tk
    import setup_window as sw
    sw.look.light = lambda: True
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
    assert Path(app["store"].DB).resolve() == base/"home/lanes.db"
    assert Path(app["lanes"].HOME).resolve() == base/"home"
    import updater
    assert updater.HOME.resolve() == base/"home" and updater.API.startswith("http://127.0.0.1:")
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
        env["TRIAL_PID"] = str(os.getpid())
        proc = launch([str(Path(args[0]).with_name("python.exe")), "-B","-s", str(script),
                       "wizard",str(base),str(wizard)], **kwargs)
        import psutil
        publish(base, "pid", json.dumps(dict(pid=proc.pid, created=psutil.Process(proc.pid).create_time())))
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
    served = set()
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
            served.add(self.path)
    key = "Software\\LanesUpdateTrial_" + uuid.uuid4().hex
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, http.server.ThreadingHTTPServer(("127.0.0.1",0),Feed) as server:
        url = "http://127.0.0.1:"+str(server.server_port)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        base = Path(tmp).resolve()
        app = base/"local/Programs/Lanes/app"
        for directory in ("local", "roaming", "home", "profile", "scratch", "desktop"):
            (base/directory).mkdir()
        system = Path(os.environ["SystemRoot"])
        env = {k:v for k,v in os.environ.items() if k.upper() in {
            "SYSTEMROOT", "WINDIR", "COMSPEC", "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS",
            "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMDATA", "SYSTEMDRIVE"}}
        env.update(PATH=os.pathsep.join(map(str,(system/"System32", system, system/"System32/WindowsPowerShell/v1.0"))),
                   USERPROFILE=str(base/"profile"), HOME=str(base/"profile"), HOMEDRIVE=base.drive,
                   HOMEPATH=str(base/"profile")[len(base.drive):], NO_PROXY="*", TRIAL_BASE=str(base),
                   TEMP=str(base/"scratch"), TMP=str(base/"scratch"), TMPDIR=str(base/"scratch"),
                   LOCALAPPDATA=str(base/"local"),APPDATA=str(base/"roaming"),
                   LANES_HOME=str(base/"home"),LANES_DB=str(base/"home/lanes.db"),TRIAL_KEY=key,TRIAL_VERSION=version,TRIAL_PREVIOUS=previous)
        def call(py,*args):
            subprocess.run([str(py),"-B","-s",*map(str,args)],cwd=base,env=env,check=True,timeout=210)
        try:
            call(old/"py/python.exe",script,"install",base,old/"app/build/setup_window.py")
            env["LANES_UPDATE_API"]=url+"/latest"
            try:
                call(app/"py/python.exe",script,"old",base,app/"lanes_app.pyw")
            finally:
                wait_for_wizard(base)
            assert (base/"wizard-result").read_text()=="ok"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,key) as k:
                assert winreg.QueryValueEx(k,"DisplayVersion")[0]==version
            env.pop("LANES_UPDATE_API")
            call(app/"py/python.exe","-c","import runpy,sys;sys.path.insert(0,sys.argv[1]);a=runpy.run_path(sys.argv[1]+'/lanes_app.pyw');assert a['VERSION']==sys.argv[2] and a['store'].get('trial-marker')==712",app,version)
            assert set(files).issubset(served) and "/latest" in served, "Incomplete loopback feed trial"
            print("PASS",previous,"installed updater to",version,"including setup, quit request, registration and retained data")
        finally:
            server.shutdown()
            try:winreg.DeleteKey(winreg.HKEY_CURRENT_USER,key)
            except FileNotFoundError:pass


def trial(old_archive, candidate, report):
    import zipfile
    sys.path.insert(0, str(script.parents[1]))
    from build import upgrade_evidence as proof
    if report.exists():
        raise FileExistsError("Use a new private report path")
    with tempfile.TemporaryDirectory() as workspace:
        root = Path(workspace)
        def snapshot(path, folder):
            folder.mkdir()
            for suffix in ("", ".sha256", ".sig"):
                shutil.copyfile(str(path) + suffix, folder / (path.name + suffix))
            return folder / path.name
        previous = snapshot(old_archive, root/"previous")
        archive = snapshot(candidate, root/"candidate")
        version = proof.version_of(archive)
        before = proof.identity(version, archive, proof.version_of(previous), proof.verify_input(previous))
        if proof.verify_input(archive) != before["zip_sha256"]:
            raise ValueError("Candidate changed")
        with zipfile.ZipFile(previous) as bundle:
            bundle.extractall(root/"installed-source")
        run(root/"installed-source"/previous.stem, archive)
        if proof.identity(version, candidate, proof.version_of(previous), before["previous_sha256"]) != before:
            raise ValueError("Candidate files changed during the trial")
    with report.open("x", encoding="utf8") as output:
        json.dump(dict(before, checks=proof.CHECKS), output, indent=2)


if __name__=="__main__":
    if len(sys.argv)!=4:
        sys.exit("Usage: live_update_trial.py previous.zip candidate.zip new-private-report.json")
    if sys.argv[1] not in ("install","old","wizard"):
        trial(Path(sys.argv[1]).resolve(strict=True),Path(sys.argv[2]).resolve(strict=True),Path(sys.argv[3]).resolve())
    else:
        mode,base,path=sys.argv[1],Path(sys.argv[2]),Path(sys.argv[3])
        if (str(base) != os.environ.get("TRIAL_BASE") or not base.is_absolute()
                or not Path.cwd().resolve().is_relative_to(base)
                or not os.environ.get("TRIAL_KEY","").startswith("Software\\LanesUpdateTrial_")):
            sys.exit("Missing isolated trial environment")
        if mode=="old":
            old_app(base,path)
        else:
            try:
                setup(base,path,mode)
            except BaseException:
                publish(base, "wizard-result", "failed")
                raise
            if mode=="wizard":
                publish(base, "wizard-result", "ok")
