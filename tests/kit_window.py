"""Opt-in local desktop test. Use the existing isolated, idle WebView harness."""
from pathlib import Path
import sys
root=Path(__file__).resolve().parents[1]
sys.argv=[str(root/"tests/idle_laptop.py"),str(root),"--quick"]
harness=(root/"tests/idle_laptop.py").read_text()
probe="""
        assert page.send("!performance.getEntriesByType('resource').some(x=>x.name.includes('/kit'))")
        page.send("shellGo('toolbox')")
        until(lambda:page.send("document.getElementById('kit-tool').options.length>0"))
        print('Catalog',page.send("[document.getElementById('kit-category').length-1,document.getElementById('kit-tool').length,typeof showSaveFilePicker]"),flush=True)
        assert page.send("document.getElementById('kit-category').length===13 && typeof showSaveFilePicker==='function'")
        def run(name,input):
            page.send('''(() => {
              const el=id=>document.getElementById("kit-"+id);
              el("search").value='''+json.dumps(name)+''';
              el("search").dispatchEvent(new Event("input"));
              el("input").value='''+json.dumps(input)+''';
              el("run").click();
            })()''')
            until(lambda:page.send("document.getElementById('kit-cancel').hidden"))
            return page.send("document.getElementById('kit-output').value")
        assert run("Uppercase","hello")=="HELLO"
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
        until(lambda:page.send("window.testKitSaved==='local test' && !window.lanesKitBusy"))
        page.send("document.getElementById('kit-clear').click()")
        print("PASS GZIP file round trip with simulated picker, result retained across search",flush=True)
        page.send("shellGo('overview')")
        print("PASS lazy loading, 12 categories, worker output, errors, tray guard, Clear",flush=True)
"""
marker='        measure("Home",8 if quick else 45)'
assert harness.count(marker)==1
exec(compile(harness.replace(marker,'        measure("Home",45)'+'\n'+probe),sys.argv[0],"exec"))
