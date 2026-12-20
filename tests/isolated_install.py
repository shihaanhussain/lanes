"""Run from a scratch directory with arguments source, prior EXE, new EXE.

Uses a disposable HKCU key, two temporary shortcut locations and real signed/unsigned payloads.
Skips elevated tasks and intercepts the delayed self-removal command.
"""
import os,runpy,sys,tempfile,uuid,winreg
from pathlib import Path
from unittest.mock import patch

src,prior,new=(Path(p).resolve(strict=True) for p in sys.argv[1:4])
sys.path.insert(0,str(src))
tmp_key="Software\\LanesInstallerTrial_"+uuid.uuid4().hex
with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
    base=Path(folder)
    os.environ.update(LANES_HOME=str(base/"data"),LANES_DB=str(base/"data"/"test.db"))
    app=runpy.run_path(str(src/"lanes_app.pyw"))
    g=app["install"].__globals__
    import system_tools,setup_files
    version=g["VERSION"]
    assert new!=prior and new.is_file() and prior.is_file()
    dest=base/"Programs"/"Lanes"
    links=[base/"Start Menu"/"Lanes.lnk",base/"Desktop"/"Lanes.lnk"]
    g.update(INSTALL_DIR=dest,LINKS=links,desktop_link=lambda:links[1],UNINSTALL_KEY=tmp_key,
             STARTUP_LNK=base/"Startup"/"Lanes.lnk",msgbox=lambda *a,**k:True)
    assert all(f.resolve().is_relative_to(base) for f in [*links,dest,g["STARTUP_LNK"],g["lanes"].HOME])
    def exists():
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,tmp_key):
                return True
        except FileNotFoundError:
            return False
    assert not exists()
    def verify(payload,expected_version):
        exe=dest/"Lanes.exe"
        assert setup_files.digest(exe)==setup_files.digest(payload)
        if (src/"tools"/"PresentMon.exe").exists():
            assert setup_files.digest(dest/"tools"/"PresentMon.exe")==setup_files.digest(src/"tools"/"PresentMon.exe")
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,tmp_key) as key:
            assert winreg.QueryValueEx(key,"UninstallString")[0]==f'"{exe}" --uninstall'
            assert winreg.QueryValueEx(key,"DisplayVersion")[0]==expected_version
            assert winreg.QueryValueEx(key,"InstallLocation")[0]==str(dest)
        for link in links:
            assert link.exists()
            where=system_tools.ps("""$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:LANES_TEST_LINK)
@{target=$s.TargetPath;cwd=$s.WorkingDirectory;args=$s.Arguments} | ConvertTo-Json""",env={**os.environ,"LANES_TEST_LINK":str(link)})
            assert Path(where["target"])==exe and Path(where["cwd"])==dest and not where["args"]
    try:
        with patch.object(sys,"executable",str(prior)),patch.dict(g,{"VERSION":"prior"}):
            app["install"](True)
        verify(prior,"prior")
        print("PASS prior payload, file copies, shell link resolution and disposable registry entry")
        with patch.object(sys,"executable",str(new)),patch.object(setup_files,"register",side_effect=OSError("trial")):
            try:
                app["install"](True)
                raise AssertionError("Rollback not reached")
            except OSError as err:
                assert str(err)=="trial"
        verify(prior,"prior")
        print("PASS forced registry failure restored prior app and shortcuts")
        with patch.object(sys,"executable",str(new)):
            app["install"](True)
        verify(new,version)
        print("PASS new payload verified after upgrade")
        with patch.object(g["tweaks"],"remove_admin"),patch.object(g["tweaks"],"admin_ready",return_value=False),patch.object(g["subprocess"],"Popen") as launch:
            app["uninstall"]()
            assert not exists() and not any(p.exists() for p in links)
            assert launch.call_args.args[0]==g["_remove_cmd"]([str(dest)])
        print("PASS real shortcut and registry cleanup, simulated helper and delayed deletion")
    finally:
        if exists():
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER,tmp_key)
