"""Opt-in local desktop test. Use the existing isolated, idle WebView harness."""
from pathlib import Path
import sys
root=Path(__file__).resolve().parents[1]
sys.argv=[str(root/"tests/idle_laptop.py"),str(root),"--quick"]
harness=(root/"tests/idle_laptop.py").read_text()
probe="""
        assert page.send("!performance.getEntriesByType('resource').some(x=>x.name.includes('/kit'))")
        page.send("shellGo('toolbox')")
        until(lambda:page.send("document.querySelectorAll('#kit-groups button').length===12"))
        assert page.send("typeof showSaveFilePicker==='function'")
        assert page.send("Array.from(document.querySelectorAll('#kit-groups small')).reduce((n,b)=>n+Number(b.textContent),0)===240")
        page.send("document.querySelector('#kit-list [data-star]').click()")
        assert page.send("document.querySelectorAll('#kit-stars [data-open]').length===1")
        page.send("document.querySelector('#kit-stars [data-star]').click()")
        assert page.send("!document.querySelector('#kit-stars [data-open]')")
        page.send("document.querySelector('#kit-groups [data-group=Images]').click()")
        assert page.send("document.querySelectorAll('#kit-list [data-open]').length===19")
        def run(name,input):
            page.send('''(() => {
              const el=id=>document.getElementById("kit-"+id);
              el("clear").click();
              el("search").value='''+json.dumps(name)+''';
              el("search").dispatchEvent(new Event("input"));
              el("list").querySelector("[data-open]").click();
              el("input").value='''+json.dumps(input)+''';
              el("run").click();
            })()''')
            until(lambda:page.send("document.getElementById('kit-cancel').hidden"))
            return page.send("document.getElementById('kit-output').value")
        assert run("Uppercase","hello")=="HELLO"
        assert run("Add or subtract days","2028-02-28 1")=="2028-02-29"
        import io, base64, pypdf
        sample=io.BytesIO()
        w=pypdf.PdfWriter()
        w.add_blank_page(350, 540)
        w.write(sample)
        page.send('''(() => {
          const el=id=>document.getElementById("kit-"+id);
          el("clear").click();
          el("search").value="Inspect PDF metadata";
          el("search").dispatchEvent(new Event("input"));
          el("list").querySelector("[data-open]").click();
          const file=new File([Uint8Array.from(atob("'''+base64.b64encode(sample.getvalue()).decode()+'''"),c=>c.charCodeAt(0))],"check.pdf");
          const transfer=new DataTransfer();
          transfer.items.add(file);
          el("file").files=transfer.files;
          el("run").click();
        })()''')
        until(lambda:page.send("document.getElementById('kit-output').value.includes('350.0')"))
        page.send('''(() => {
          const el=id=>document.getElementById("kit-"+id);
          const files=new DataTransfer();
          files.items.add(el("file").files[0]);
          el("clear").click();
          el("search").value="Rotate PDF pages";
          el("search").dispatchEvent(new Event("input"));
          el("list").querySelector("[data-open]").click();
          el("file").files=files.files;
          el("input").value="90";
          el("run").click();
        })()''')
        until(lambda:page.send("!document.getElementById('kit-save').hidden"))
        page.send('''document.getElementById("kit-input").value="180";document.getElementById("kit-input").dispatchEvent(new Event("input"));true''')
        assert page.send("document.getElementById('kit-save').hidden")
        page.send("document.getElementById('kit-run').click()")
        until(lambda:page.send("!document.getElementById('kit-save').hidden"))
        page.send('''document.getElementById("kit-file").value="";document.getElementById("kit-file").dispatchEvent(new Event("change"));true''')
        assert page.send("document.getElementById('kit-save').hidden")
        print("PASS PDF inspection and invalidation on option or file change",flush=True)
        assert run("CONSTANT_CASE","Master Plan")=="MASTER_PLAN"
        assert run("Bump semantic version","1.2.3 patch")=="1.2.4"
        assert "rgb(255 0 0)" in run("Hex to RGB","#ff0000")
        assert run("Regional number format","de-DE\\n1234.50")=="1.234,50"
        assert run("ISO week number","2021-01-01")=="2020-W53"
        assert page.send("!window.lanesCanRest()")
        assert len(run("Random password","32"))==32
        assert not run("Format JSON","{bad")
        assert page.send("document.getElementById('kit-status').textContent.length>0")
        page.send("document.getElementById('kit-clear').click()")
        assert page.send("!window.lanesKitBusy")
        page.send('''(() => {
          const el=id=>document.getElementById("kit-"+id);
          const query=q=>{el("search").value=q;el("search").dispatchEvent(new Event("input"))};
          query("Compress to GZIP");
          el("list").querySelector("[data-open]").click();
          const transfer=new DataTransfer();
          transfer.items.add(new File(["local test"], "test.txt"));
          el("file").files=transfer.files;
          el("run").click();
          window.showSaveFilePicker=async()=>({
            name:"test.gz",
            createWritable:async()=>({
              async write(blob){
                window.testKitSaved=await new Response(blob.stream().pipeThrough(new DecompressionStream("gzip"))).text();
              },
              async close(){}
            })
          });
        })()''')
        until(lambda:page.send("!document.getElementById('kit-save').hidden"))
        page.send('''(() => {
          const search=document.getElementById("kit-search");
          search.value="word count";
          search.dispatchEvent(new Event("input"));
          document.getElementById("kit-save").click();
        })()''')
        until(lambda:page.send("window.testKitSaved==='local test' && document.getElementById('kit-save').hidden"))
        # Search now leaves the selected tool and its source file intact until Clear.
        assert page.send("window.lanesKitBusy && document.getElementById('kit-file').files[0].name==='test.txt'")
        page.send("document.getElementById('kit-clear').click()")
        assert page.send("!window.lanesKitBusy")
        print("PASS GZIP file round trip with simulated picker, result retained across search",flush=True)
        page.send("shellGo('overview')")
        print("PASS lazy loading, 12 categories, worker output, errors, tray guard, Clear",flush=True)
"""
marker='        measure("Home",8 if quick else 45)'
assert harness.count(marker)==1
exec(compile(harness.replace(marker,marker+'\n'+probe),sys.argv[0],"exec"))
