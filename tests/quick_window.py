"""Opt-in WebView test. Register only the search shortcut in a disposable profile."""
from pathlib import Path
import sys
root=Path(__file__).resolve().parents[1]
harness=root/"tests/idle_laptop.py"
sys.argv=[str(harness),str(root),"--quick"]
s=harness.read_text()
s=s.replace('"hotkey_thread","tidy_install"', '"tidy_install"').replace('    api.guide(True)','    g["HOTKEYS"].clear()\n    api.guide(True)')
i=s.index('        if "--repeat-home" in sys.argv:')
j=s.index('    except Exception:',i)
probe="""
        keys=g["action_keys"]
        until(lambda:keys.THREAD)
        assert not keys.SEARCH_BOUND
        assert api.quick_hotkey(True)
        print("PASS registered Ctrl+Alt+K",flush=True)
        def trigger():
            assert g["ctypes"].windll.user32.PostThreadMessageW(keys.THREAD,0x0312,keys.SEARCH_ID,0)
            until(lambda:page.phase=="shown" and api._window.events.loaded.is_set())
            until(lambda:page.send("!!document.querySelector('.srch-bg input')"))
        trigger()
        page.send('''document.querySelector(".srch-in input").value="note";document.querySelector(".srch-in input").dispatchEvent(new Event("input"));true''')
        until(lambda:page.send('''document.querySelector(".srch-list").textContent.includes("Notepad")'''))
        print("PASS real Windows AppsFolder and WebView results",flush=True)
        page.send('''document.querySelector(".srch-bg").dispatchEvent(new PointerEvent("pointerdown"));true''')
        g["hide_window"]()
        until(lambda:page.closed)
        trigger()
        assert page.send("document.activeElement===document.querySelector('.srch-in input')")
        assert not api.quick_hotkey(False)
        print("PASS cold tray search focus and shortcut release",flush=True)
"""
exec(compile(s[:i]+probe+s[j:],str(harness),"exec"))
