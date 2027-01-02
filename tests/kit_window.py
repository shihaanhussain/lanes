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
        assert page.send("Array.from(document.querySelectorAll('#kit-groups small')).reduce((n,b)=>n+Number(b.textContent),0)===251")
        page.send("document.querySelector('#kit-list [data-star]').click()")
        assert page.send("document.querySelectorAll('#kit-stars [data-open]').length===1")
        page.send("document.querySelector('#kit-stars [data-star]').click()")
        assert page.send("!document.querySelector('#kit-stars [data-open]')")
        page.send("document.querySelector('#kit-groups [data-group=Images]').click()")
        assert page.send("document.querySelectorAll('#kit-list [data-open]').length===19")
        def run(name,input,upload=None):
            import base64
            payload = None if upload is None else [upload[0],base64.b64encode(upload[1]).decode("ascii")]
            page.send('''(() => {
              const el=id=>document.getElementById("kit-"+id);
              el("clear").click();
              el("search").value='''+json.dumps(name)+''';
              el("search").dispatchEvent(new Event("input"));
              el("list").querySelector("[data-open]").click();
              el("input").value='''+json.dumps(input)+''';
              const upload='''+json.dumps(payload)+''';
              if(upload) {
                const transfer=new DataTransfer();
                transfer.items.add(new File([Uint8Array.from(atob(upload[1]), c=>c.charCodeAt(0))],upload[0]));
                el("file").files=transfer.files;
                el("file").dispatchEvent(new Event("change"));
              }
              el("run").click();
            })()''')
            until(lambda:page.send("document.getElementById('kit-cancel').hidden"))
            return page.send("document.getElementById('kit-output').value")
        assert run("Uppercase","hello")=="HELLO"
        assert run("Add or subtract days","2028-02-28 1")=="2028-02-29"
        assert "█" in run("CSV bar chart","x,y\\na,1")
        assert json.loads(run("JSON to JSON Schema","[1]"))["items"]["type"]=="number"
        assert run("Mask sensitive text","Ann\\n---\\nHi Ann")=="Hi ███"
        assert run("CSV timesheet summary","Date,Start,End,BreakMinutes\\n2026-06-01,09:00,17:30,30").endswith("Total,1,510,30,480")
        assert run("JSON to YAML",'{"project":"Lanes"}') == '"project": "Lanes"'
        import xml.etree.ElementTree as ET
        assert "Lanes" in "".join(ET.fromstring(run("JSON to XML",'{"project":"Lanes"}')).itertext())
        assert "USD 0.30" in run("Purchase order","P1,2026-06-01,USD,Oak,Elm\\nPen,3,0.10")
        sample_csv=b"Date,Start,End,BreakMinutes\\n2026-06-01,09:00,17:30,30"
        assert run("Import CSV timesheet","",("demo.csv",sample_csv)).endswith("Total,1,510,30,480")
        import io, wave, struct
        sound=io.BytesIO()
        with wave.open(sound,"wb") as wav:
            wav.setparams((1,2,8000,0,"NONE","not compressed"))
            wav.writeframes(struct.pack("<8h",0,0,0,0,0,0,0,32767))
        assert "·······█" in run("WAV waveform","8",("pulse.wav",sound.getvalue()))
        assert page.send("getComputedStyle(document.getElementById('kit-output')).whiteSpace==='pre'")
        assert run("Uppercase","next")=="NEXT"
        assert page.send("document.getElementById('kit-output').wrap==='soft'")
        print("PASS JSON to YAML and XML, purchase order, CSV import and WAV waveform",flush=True)
        page.send('''(() => {
          const el=id=>document.getElementById("kit-"+id);
          el("clear").click();
          el("search").value="JPEG photo metadata review";
          el("search").dispatchEvent(new Event("input"));
          el("list").querySelector("[data-open]").click();
          const canvas=document.createElement("canvas");
          canvas.width=canvas.height=8;
          const bytes=Uint8Array.from(atob(canvas.toDataURL("image/jpeg").split(",")[1]),c=>c.charCodeAt(0));
          const transfer=new DataTransfer();
          transfer.items.add(new File([bytes],"private-filename.jpg",{type:"image/jpeg"}));
          el("file").files=transfer.files;
          el("run").click();
        })()''')
        until(lambda:page.send("document.getElementById('kit-output').value.includes('Other private information may remain')"))
        assert not page.send("document.getElementById('kit-output').value.includes('private-filename')")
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
          el("search").value="Print a PDF booklet";
          el("search").dispatchEvent(new Event("input"));
          el("list").querySelector("[data-open]").click();
          el("file").files=files.files;
          el("input").value="Letter";
          el("run").click();
        })()''')
        until(lambda:page.send("!document.getElementById('kit-save').hidden"))
        assert page.send("document.getElementById('kit-status').textContent.includes('pages-booklet.pdf')")
        page.send("document.getElementById('kit-input').dispatchEvent(new Event('input'))")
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
        # The real bridge is used, but no Windows clipboard is opened.
        import clipboard_history
        from unittest.mock import patch
        with patch.object(clipboard_history,"copy_generated",return_value=True) as fake_copy:
            assert len(run("Random password","32"))==32
            page.send("document.getElementById('kit-copy').click()")
            until(lambda:page.send("document.getElementById('kit-status').textContent.includes('history')"))
            assert fake_copy.call_count==1
        print("PASS CSV, schema, Letter booklet, private copy bridge with synthetic writer",flush=True)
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
