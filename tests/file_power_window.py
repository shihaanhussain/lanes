"""Opt-in live WebView smoke test. Only uses files in an isolated profile."""
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
harness = root / "tests/idle_laptop.py"
sys.argv = [str(harness), str(root), "--quick"]
s = harness.read_text()
a = s.index('        measure("Home",')
b = s.index('    except Exception:', a)
probe = """
        source = Path(tmp) / "proof.bin"
        source.write_bytes(os.urandom(200000))
        dest = Path(tmp) / "backup"
        dest.mkdir()
        api.pick_folder = lambda: str(dest)
        page.send("shellGo('files');fxPower("+json.dumps(str(source))+",true);true")
        until(lambda:page.send("document.querySelector('#fp-result')?.innerText.length>0"))
        print("PASS querying Windows for open handles", flush=True)
        page.send("document.querySelector('[data-fp=folder]').click();true")
        until(lambda:page.send("!!document.querySelector('[data-fp=run]:enabled')"))
        page.send("document.querySelector('[data-fp=run]').click();true")
        until(lambda:page.send("document.querySelector('#fp-progress').textContent.includes('Finished')"))
        assert (dest/source.name).read_bytes() == source.read_bytes()
        print("PASS copy and verify in Windows WebView", flush=True)
        page.send("document.querySelector('[data-fp=close]').click();true")
        until(lambda:page.send("!document.querySelector('#fx-power-panel')"))
"""
exec(compile(s[:a]+probe+s[b:], str(harness), "exec"))
