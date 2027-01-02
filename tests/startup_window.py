"""Exercise delayed startup with a real WebView and simulated Windows entries only."""
from pathlib import Path
import sys
root = Path(__file__).resolve().parents[1]
harness = root / "tests/idle_laptop.py"
sys.argv = [str(harness), str(root), "--quick"]
source = harness.read_text(encoding="utf8")
a = source.index('        if "--repeat-home" in sys.argv:')
b = source.index("    except Exception:", a)
probe = r"""
        import startup_launch as sl
        from unittest.mock import patch
        from contextlib import contextmanager
        @contextmanager
        def checked(path):
            yield Path(path), [22, 0, 1, 100, 1000, "e" * 64]
        key = "HKCU|Run|Notes"
        rows = [dict(id=key, name="Notes", command=r"C:\Apps\Notes.exe", where="You",
                     admin=False, locked=False, on=False)]
        with patch.object(sl, "_state", return_value="Disabled"), patch.object(sl.startup, "apps", return_value=rows), patch.object(sl, "shortcut_ready", return_value=True), patch.object(sl, "_binary", return_value=True), patch.object(sl.workspace210, "_checked_exe", checked), patch.object(sl.workspace210, "_start") as launch, patch.object(sl.startup, "set_enabled") as toggle:
            page.send("showTab('settings','Startup apps');true")
            until(lambda:page.send("!!document.querySelector('#su [data-su-delay]')"))
            assert page.send("document.querySelector('[data-startup-layout=timeline]').getAttribute('aria-pressed')==='true'")
            for layout in ["list","inspector","timeline"]:
                page.send("document.querySelector('[data-startup-layout="+layout+"]').click();true")
                assert page.send("localStorage.getItem('lanes-startup-layout')==='"+layout+"' && document.querySelectorAll('#su [data-su-delay]').length===1")
            def change(seconds):
                page.send("(()=>{const s=document.querySelector('#su [data-su-delay]');s.value='"+str(seconds)+"';s.dispatchEvent(new Event('change',{bubbles:true}));return true})()")
                until(lambda:page.send("!!document.querySelector('.modal-bg [data-ok]')"))
            def answer(selector):
                page.send("document.querySelector('.modal-bg ["+selector+"]').click();true")
                until(lambda:page.send("!document.querySelector('.modal-bg') && !document.querySelector('#su').inert"))
            change(30)
            until(lambda:page.send("document.activeElement.matches('[data-x]')"))
            answer("data-x")
            assert not sl._saved()
            change(60)
            answer("data-ok")
            until(lambda:sl._saved().get(key,{}).get("delay")==60)
            until(lambda:page.send("document.querySelector('#su [data-su-delay]').value==='60'"))
            change(0)
            answer("data-ok")
            until(lambda:not sl._saved())
            launch.assert_not_called()
            toggle.assert_not_called()
            print("PASS startup timeline default, three layouts, review, cancel, approve, remove, no launches or Windows toggles", flush=True)
"""
exec(compile(source[:a]+probe+source[b:], str(harness), "exec"))
