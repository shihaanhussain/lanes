import sys,os,runpy,tempfile,winreg
from pathlib import Path
from unittest.mock import patch
import tkinter as tk
from tkinter import ttk,messagebox
src=Path(sys.argv[1])
sys.path.insert(0,str(src))
with tempfile.TemporaryDirectory(dir=Path.cwd()) as d:
    base=Path(d)
    os.environ["LANES_HOME"]=str(base/"profile")
    app=runpy.run_path(str(src/"lanes_app.pyw"))
    g=app["install"].__globals__
    setup=base/"payload.exe"
    setup.write_bytes(b"fixture")
    links=[base/"Start"/"Lanes.lnk",base/"Desktop"/"Lanes.lnk"]
    g.update(INSTALL_DIR=base/"installed",LINKS=links,desktop_link=lambda:links[1])
    print("WebView available:",g["_webview2"]())
    g["_webview2"]=lambda:True
    root=tk.Tk()
    root.withdraw()
    errors=[]
    def click():
        try:
            buttons=[b for frame in root.winfo_children() for b in frame.winfo_children() if isinstance(b,ttk.Button)]
            with patch.object(g["subprocess"],"Popen") as scan:
                next(b for b in buttons if b.cget("text")=="Check this PC").invoke()
                assert scan.call_args.args[0]==[str(setup),"--pc-check"]
                assert not (base/"installed/Lanes.exe").exists()
            next(b for b in buttons if b.cget("text")=="Install").invoke()
            assert any(b.cget("text")=="Open Lanes" for b in buttons)
        except Exception as e:
            errors.append(str(e))
        finally:
            root.destroy()
    root.after(50,click)
    with patch("setup_files.verify_launch") as probe,patch.object(sys,"frozen",True,create=True),patch.object(sys,"executable",str(setup)),patch.object(tk,"Tk",return_value=root),patch.object(winreg,"CreateKey"),patch.object(winreg,"QueryValueEx",side_effect=FileNotFoundError),patch.object(winreg,"SetValueEx") as value,patch.object(messagebox,"showerror",side_effect=lambda *a:errors.append(str(a))):
        app["setup_wizard"]()
        assert not errors,errors
        probe.assert_called_once_with(base/"installed/Lanes.exe")
        assert (base/"installed/Lanes.exe").read_bytes()==b"fixture"
        assert all(p.exists() for p in links)
        assert any(c.args[1]=="UninstallString" and "--uninstall" in c.args[4] for c in value.call_args_list)
        setup.write_bytes(b"upgrade")
        app["install"](True)
        assert (base/"installed/Lanes.exe").read_bytes()==b"upgrade"
        assert all(p.exists() for p in links)
        setup.write_bytes(b"interrupted")
        import setup_files
        with patch.object(setup_files,"register",side_effect=OSError("simulated failure")):
            try:
                app["install"](True)
                raise AssertionError("Missing install failure")
            except OSError:
                pass
        assert (base/"installed/Lanes.exe").read_bytes()==b"upgrade"
        assert all(p.exists() for p in links)
        g["STARTUP_LNK"]=base/"Startup"/"Lanes.lnk"
        with patch.dict(g,{"msgbox":lambda *a,**k:True}), patch.object(g["tweaks"],"remove_admin"), patch.object(g["tweaks"],"admin_ready",return_value=False),patch.object(winreg,"DeleteKey") as deleted,patch.object(g["subprocess"],"Popen") as launch:
            app["uninstall"]()
            assert all(not p.exists() for p in links)
            deleted.assert_called_once_with(winreg.HKEY_CURRENT_USER,g["UNINSTALL_KEY"])
            assert launch.call_args.args[0]==g["_remove_cmd"]([str(base/"installed")])
        print("PASS failed-upgrade rollback, simulated uninstall, wizard, upgrade, temporary app copy, two shortcut files, simulated uninstall registration")
