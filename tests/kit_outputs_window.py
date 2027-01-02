"""Opt-in Windows check of Toolbox search, worker and Blob save flow. No personal files."""
from pathlib import Path
import sys


def check_tools(page, until):
    send = page.send
    send("shellGo('toolbox');true")
    until(lambda:send("!!document.querySelector('#kit-search:enabled')?.getClientRects().length"))
    send(r"""(() => {
      const el=id=>document.getElementById("kit-"+id);
      const check=(ok,reason)=>{if(!ok)throw Error(reason);};
      const wait=async fn=>{
        for(let i=0;i<500;i++){if(fn())return;await new Promise(f=>setTimeout(f,25));}
        throw Error("Worker timeout: "+el("status").textContent);
      };
      const picker=window.showSaveFilePicker;
      async function exercise(){
        let saved;
        window.showSaveFilePicker=async({suggestedName})=>({
          name:suggestedName, createWritable:async()=>({
            write:async blob=>{saved=blob;},close:async()=>{}
          })
        });
        async function run(name,text,source){
          el("search").value=name; el("search").dispatchEvent(new Event("input"));
          const match=Array.from(el("list").querySelectorAll("[data-open]")).find(n=>n.textContent.trim()===name);
          check(match,"Missing tool "+name);
          match.click();
          check(el("name").textContent===name,"Wrong tool "+name);
          el("input").value=text; el("input").dispatchEvent(new Event("input"));
          if(source){
            const list=new DataTransfer();
            list.items.add(new File([source],"original"+(source.startsWith("WEBVTT")?".vtt":".srt")));
            el("file").files=list.files;el("file").dispatchEvent(new Event("change"));
          }
          saved=null;
          el("run").click();
          await wait(()=>!el("run").disabled);
          check(!el("save").hidden && window.lanesKitBusy,name+" "+el("status").textContent);
          el("save").click();
          await wait(()=>!!saved && el("save").hidden);
          el("clear").click();
          check(!window.lanesKitBusy,"Draft guard stayed on after "+name);
          return saved;
        }
        const srt="1\n00:00:01,000 --> 00:00:02,500\nRain & snow\n\n";
        const vtt=await (await run("SRT to WebVTT","",srt)).text();
        check(vtt.includes("Rain &amp; snow"),"VTT escaped text");
        check((await (await run("WebVTT to SRT","",vtt)).text()).trim()===srt.trim(),"round trip");
        check((await (await run("Shift subtitle timing","+250",srt)).text()).includes("00:00:01,250"),"shift");
        for(const [name,text,w,h] of [["Font pairing","preview",1440,1000],["Code 128 barcode","ABC",352,224]]){
          const image=await createImageBitmap(await run(name,text));
          check(image.width===w && image.height===h,name+" "+image.width+"x"+image.height);
          image.close();
        }
        return "passed";
      }
      window.toolOutcome="";
      exercise().catch(e=>e.message).finally(()=>{window.showSaveFilePicker=picker;})
        .then(r=>{window.toolOutcome=r;});
      return true;
    })()""")
    until(lambda:send("!!window.toolOutcome"))
    result=send("window.toolOutcome")
    assert result=="passed",result
    print("PASS real Windows Toolbox search, workers and simulated saves for five new tools",flush=True)
    send("shellGo('overview');true")


if __name__=="__main__":
    root = Path(__file__).resolve().parents[1]
    harness = root/"tests/idle_laptop.py"
    sys.argv=[str(harness),str(root),"--quick"]
    script=harness.read_text(encoding="utf8")
    start=script.index("        time.sleep(15)")
    end=script.index('        g["hide_window"]()',start)
    script=script[:start]+"""        until(lambda:page.send("typeof S !== 'undefined' && !!S && !document.hidden"))
        check_tools(page,until)
"""+script[end:]
    exec(compile(script,str(harness),"exec"))
