"""Real Windows UI, simulated Instagram and no download. This never opens an account."""
from pathlib import Path
import sys


def check_post(page,until):
    fetch=g["fetch"]
    post="https://www.instagram.com/p/LanesTest01/"
    clip="https://media.cdninstagram.com/example.mp4?token=test"
    visits=[]
    queued=[]
    def choose(url):
        visits.append(url)
        return {"url":post,"postVideo":clip,"title":"Instagram video"}
    fetch.siteview.opener[0]=choose
    fetch._ask=lambda *args:{"error":"This content isn't available to everyone: It can't be seen by certain audiences."}
    fetch.proxied=lambda:False
    fetch.add=lambda *args,**kwargs:queued.append(args) or ""
    send=page.send
    send("shellGo('downloads');true")
    until(lambda:send("!!document.getElementById('dl-url')?.getClientRects().length && !!DL.s"))
    send("""(()=>{
      const input=document.getElementById('dl-url');
      input.value='https://www.instagram.com/p/LanesTest01/?igsh=example';
      input.dispatchEvent(new Event('input',{bubbles:true}));
      document.getElementById('dl-look').click();return true;
    })()""")
    until(lambda:send("document.getElementById('dl-watch')?.textContent==='Open Instagram'"))
    assert not visits and not queued
    print("PASS explicit Instagram choice after the reported lookup failure",flush=True)
    send("document.getElementById('dl-watch').click();true")
    until(lambda:send("!!document.getElementById('dl-add') && !document.getElementById('dl-add').disabled"))
    assert visits==[post] and not queued
    assert send("document.getElementById('dl-got').textContent.includes('Instagram post')")
    send("document.getElementById('dl-add').click();true")
    until(lambda:bool(queued))
    assert len(queued)==1 and queued[0][0]==clip and queued[0][-1]==post
    print("PASS one click-site request and one explicit queue action with clean permalink",flush=True)
    until(lambda:send("!DL.busy"))
    # An expired job can request a fresh lookup without reopening the site
    # or queuing another copy automatically.
    send("""(()=>{
      DL.s.jobs=[{id:'expired', title:'Instagram video', kind:'best', fmt:'mp4', state:'failed',
        error:'Link expired', url:'https://www.instagram.com/p/LanesTest01/', refresh_post:true}];
      renderDl();
      document.querySelector('[data-dl-post=expired]').click();return true;
    })()""")
    until(lambda:send("!DL.busy && document.getElementById('dl-watch')?.textContent==='Open Instagram'"))
    assert send("document.getElementById('dl-url').value")==post
    assert len(visits)==len(queued)==1
    print("PASS expired job refreshes the permalink without opening or queuing",flush=True)
    send("shellGo('overview');true")


if __name__=="__main__":
    root=Path(__file__).resolve().parents[1]
    harness=root/"tests/idle_laptop.py"
    sys.argv=[str(harness),str(root),"--quick"]
    script=harness.read_text(encoding="utf8")
    start=script.index("        time.sleep(15)")
    end=script.index('        g["hide_window"]()',start)
    script=script[:start]+"""        until(lambda:page.send("typeof S !== 'undefined' && !!S && !document.hidden"))
        check_post(page,until)
"""+script[end:]
    exec(compile(script,str(harness),"exec"))
