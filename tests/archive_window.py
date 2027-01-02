"""Exercise actual archive controls in an isolated Windows WebView and disposable local folder."""
import sys
from pathlib import Path
root=Path(__file__).resolve().parents[1]
harness=root/"tests/idle_laptop.py"
sys.argv=[str(harness),str(root),"--quick"]
s=harness.read_text()
a=s.index('        if "--repeat-home" in sys.argv:')
b=s.index('    except Exception:',a)
probe="""
        import subprocess
        folder=Path(tmp)/"test-files"
        folder.mkdir()
        payload=os.urandom(380000)
        (folder/"sample.bin").write_bytes(payload)
        (folder/"notes.txt").write_text("Example")
        tar=Path(os.environ["SystemRoot"])/"System32"/"tar.exe"
        subprocess.run([str(tar),"-caf","sample.7z","sample.bin","notes.txt"],cwd=folder,timeout=15,check=True)
        raw=(folder/"sample.7z").read_bytes()
        for i in range(0,len(raw),100000):
            (folder/("pack.7z.%03d"%(i//100000+1))).write_bytes(raw[i:i+100000])
        page.send("shellGo('files');true")
        for n,layout in enumerate(["review","quick","queue"]):
            path=folder/("sample.7z" if n==0 else "pack.7z.002")
            page.send("localStorage.setItem('lanes-archive-layout','"+layout+"');fxArchives("+json.dumps(str(path))+");true")
            until(lambda:page.send("!!document.querySelector('[data-ar=extract]:enabled')"))
            assert page.send("document.querySelector('.ar-bg').classList.contains('ar-quick')") == (layout=="quick")
            label=page.send("document.querySelector('[data-ar=extract]').textContent")
            assert label.startswith("Add to queue" if layout=="queue" else "Extract"), label
            if layout=="review":
                assert page.send("document.querySelectorAll('[data-row]').length===2")
                page.send("document.querySelector('[data-row]').click();true")
            page.send("document.querySelector('[data-ar=extract]').click();true")
            until(lambda:len(api.archive_jobs())>n and api.archive_jobs()[n]["status"] in ["done","failed"])
            job=api.archive_jobs()[n]
            assert job["status"]=="done",job
            out=Path(job["destination"])
            assert out.parent==folder and len(list(out.iterdir()))==(1 if n==0 else 2)
            if n:
                assert (out/"sample.bin").read_bytes()==payload
            page.send("document.querySelector('[data-ar=close]').click();true")
            until(lambda:page.send("!document.querySelector('.ar-bg')"))
            assert page.send("window.lanesPageFault === false")
            print("PASS real WebView archive extraction",layout,flush=True)
        assert (folder/"pack").is_dir() and (folder/"pack (2)").is_dir()
"""
exec(compile(s[:a]+probe+s[b:],str(harness),"exec"))
