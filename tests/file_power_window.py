"""Opt-in live WebView smoke test. Only uses files in an isolated profile."""
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
harness = root / "tests/idle_laptop.py"
sys.argv = [str(harness), str(root), "--quick"]
s = harness.read_text()
a = s.index('        if "--repeat-home" in sys.argv:')
b = s.index('    except Exception:', a)
probe = """
        source = Path(tmp) / "proof.bin"
        source.write_bytes(os.urandom(200000))
        dest = Path(tmp) / "backup"
        dest.mkdir()
        api.pick_folder = lambda: str(dest)
        page.send("shellGo('files');fxPower("+json.dumps(str(source))+");true")
        until(lambda:page.send("!!document.querySelector('[data-fp=folder]:enabled')"))
        page.send("document.querySelector('[data-fp=folder]').click();true")
        until(lambda:page.send("!!document.querySelector('[data-fp=run]:enabled')"))
        page.send("document.querySelector('[data-fp=run]').click();true")
        until(lambda:page.send("document.querySelector('#fp-progress').textContent.includes('Finished')"))
        assert (dest/source.name).read_bytes() == source.read_bytes()
        print("PASS copy and verify in Windows WebView", flush=True)
        page.send("document.querySelector('[data-fp=close]').click();true")
        until(lambda:page.send("!document.querySelector('#fx-power-panel')"))
        page.send("fxPower();true")
        until(lambda:page.send("!!document.querySelector('[data-fp=locks]:enabled')"))
        import subprocess
        holder = "import sys; f = open(sys.argv[1], 'rb'); print('ready', flush=True); sys.stdin.read()"
        with subprocess.Popen([sys.executable, "-I", "-S", "-c", holder, str(source)],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                              creationflags=subprocess.CREATE_NO_WINDOW) as child:
            try:
                assert child.stdout.readline().strip() == "ready"
                page.send("document.querySelector('[data-fp=locks]').click();true")
                def listed(pid):
                    return page.send(f"Array.from(document.querySelectorAll('#fx-lock-panel li')).some(row => row.textContent.endsWith('(PID {pid})'))")
                until(lambda: listed(child.pid))
                assert not listed(os.getpid()), "Lanes reported its own validation handle"
                print("PASS restored source and live Restart Manager in Windows WebView", flush=True)
            finally:
                child.stdin.close()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
        page.send("document.querySelector('[data-lock=close]').click();true")
        until(lambda:page.send("!document.querySelector('#fx-lock-panel')"))
        page.send("document.querySelector('[data-fp=close]').click();true")
"""
exec(compile(s[:a]+probe+s[b:], str(harness), "exec"))
