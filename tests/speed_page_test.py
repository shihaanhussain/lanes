"""Exercise the real speed fragment, style, pagePoll and keys in a disposable Edge profile."""
import base64, json, msvcrt, os, subprocess, sys, threading
from pathlib import Path

src, scratch = map(Path, sys.argv[1:3])
web = src / "web"
edge = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft/Edge/Application/msedge.exe"
shots = Path(os.environ.get("LANES_SPEED_SHOTS", scratch / "shots"))
shots.mkdir(parents=True, exist_ok=True)
scratch.mkdir(parents=True, exist_ok=True)
index = (web / "index.html").read_text(encoding="utf8")
app = (web / "app.js").read_text(encoding="utf8")
helpers = app[:app.index("function toast(")]
view = index[index.index('    <div class="view" id="v-speed"'):index.index('    <div class="view" id="v-search"')]
shell = index[:index.index('    <!-- home -->')].replace('data-view="overview"', 'data-view="speed"')
shell = shell.replace('id="place-title">Home', 'id="place-title">Internet speed')
shell = shell.replace('class="app frost row"', 'class="app frost row dock-shown"').replace('>—</div>', '>5%</div>',1).replace('>—</div>', '>4%</div>',1).replace('>—</div>', '>20 GB free</div>',1)
shell += view.replace('class="view"', 'class="view on"') + '</div></div><nav id="dock" style="--n:14">'
for name, icon in zip("Home Files Apps Convert Downloads Torrents Phone AI Proxies Search Screenshot Speed Disk Tools".split(),
                      "layers folder apps swap download magnet phone ai route search image net server plus".split()):
    active = 'class="s"' if name == "Speed" else ""
    shell += f'<button {active}><svg class="i"><use href="#{icon}"/></svg><span>{name}</span></button>'
shell += '</nav></main></div>'
assets = {"/"+k: (web/k).read_bytes() for k in ("style.css", "lanes.png", "speed.js")}
assets["/demo.js"] = (src / "tests/speed_demo.js").read_bytes()
check = r"""
const errors = [], assert = (ok,name) => { if(!ok) errors.push(name); };
const press = (key,target=document.body,mods={}) => {
  const e = new KeyboardEvent("keydown",{key,bubbles:true,cancelable:true,...mods});
  target.dispatchEvent(e);
  return e.defaultPrevented;
};
async function run() {
  const state=api.state, dlg=$('#sp-dialog'), close=()=>dlg.close();
  if (mode === "quiet") state.log.length=0;
  if (mode === "failed") state.error="The test server asked for a break. Try again in a few minutes.";
  if (mode === "running" || mode === "lag") {
    api.speed_start(8,mode === "lag",true,0);
    state.simulated=mode === "lag" ? 18 : 7.8;
  }
  await loadSpeed();
  if(mode==="details") press("Enter");
  if(mode==="checks") {
    const button=k=>$$('[data-sp]').find(b=>b.dataset.sp===k);
    const wait=async()=>{for(let i=0;i<12;i++) await Promise.resolve()};
    assert(!state.running && $('#sp-info').textContent.includes("PRIVATE"),"private by default");
    tab="overview"; assert(!press("r"),"other tab"); tab="speed";
    assert(!press("r",document.body,{ctrlKey:true}),"modified");
    press("/"); const box=$("#sp-filter"); assert(!press("r",box) && document.activeElement===box,"filter focus");
    box.value="xyz";box.dispatchEvent(new Event("input"));assert(!$("#sp-log table"),"filter");
    button("/").click();press("o");assert($("#sp-log").innerText.includes("2026"),"sort");
    press("ArrowDown");press("Enter");assert(dlg.open && dlg.textContent.includes("p95"),"details");close();
    press("t");assert(dlg.querySelectorAll(".spark i").length===12,"real trends");close();
    press("c");assert(dlg.querySelectorAll("#sp-body button").length===10,"colours");
    for (let i=0;i<10;i++) {
      if (!dlg.open) press("c");
      $$("#sp-body button")[i].click();
      const l = color => color.match(/\d+/g).map(x=>x/255).reduce((a,x,j)=>a+[.2126,.7152,.0722][j]*(x<.04?x/12.92:((x+.055)/1.055)**2.4),0);
      for (const c of [".b",".g",".y",".p",".d",".r"]) {
        const el=document.createElement("span");el.className=c.slice(1);$(".bp").appendChild(el);
        const a=l(getComputedStyle(el).color),b=l(getComputedStyle($(".bp")).backgroundColor);
        assert((Math.max(a,b)+.05)/(Math.min(a,b)+.05)>=4.5,"contrast "+i+c);el.remove();
      }
    }
    press("?");assert(dlg.textContent.includes("Blip")&&!press("r"),"help and modal");close();
    press("s");$("dialog select").value=4;$("dialog input").value=40;$("dialog form").requestSubmit();
    press("p");button("r").click();await wait();
    assert(state.running && state.limit===40 && state.seconds===4 && $("#sp-profile").innerText.includes("Example"),"run options");
    press("r");await wait();assert(!state.running && $("#sp-what").innerText.includes("Stopped"),"stop");
    press("p");assert(!$(".bp").textContent.includes("Example ISP"),"private again");
    state.game=true;press("r");await wait();assert($("#sp-what").innerText.includes("game"),"in game");
    state.game=false;press("b");await wait();assert(state.lag && state.seconds===12,"lag");press("r");await wait();
    press("e");$("#sp-body button").click();await wait();assert(state.exported==="csv","export");
    press("d");$("#sp-body button").click();await wait();assert(state.log.length===5,"delete one");
    localStorage.removeItem("speedColours");
    const base=state.log[0];
    state.log=Array.from({length:200},(_,i)=>({...base,t:base.t-i*86400,ping:350.4,jitter:125.4,down:12345.67,up:12345.67,down_mb:10000,up_mb:10000,hint:"Provider",loss:12.5}));
    state.error="Check your internet connection.";await loadSpeed();assert($("#sp-what").innerText.includes("internet"),"offline");
  }
  for (const el of $$(".bp, .bp fieldset, #sp-log, .bp .keys, .bp .hd0, .bp .three, .bp .two, .bp dialog[open]")) {
    assert(el.scrollWidth<=el.clientWidth+1,"overflow "+el.tagName+"."+el.className+"#"+el.id+" "+el.scrollWidth+"/"+el.clientWidth);
  }
  assert($$(".keys button").length===11,"key row");
}
window.ready=run().then(()=>errors).catch(e=>[e.stack]);
"""

# Chrome DevTools Protocol over inherited pipes. No debugging port.
read, child_write = os.pipe()
child_read, write = os.pipe()
handles = [msvcrt.get_osfhandle(fd) for fd in (child_read,child_write)]
for handle in handles:
    os.set_handle_inheritable(handle, True)
startup = subprocess.STARTUPINFO()
startup.lpAttributeList = {"handle_list": handles}
cmd = [str(edge), "--headless=new","--no-first-run","--disable-sync","--disable-extensions",
       "--disable-background-networking","--disable-component-update","--disable-default-apps",
       "--disable-breakpad","--disable-gpu","--no-default-browser-check","--disable-crash-reporter",
       "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1","--no-proxy-server",
       f"--user-data-dir={scratch/'edge'}","--remote-debugging-pipe",
       f"--remote-debugging-io-pipes={handles[0]},{handles[1]}","about:blank"]
seq = 0
pending = bytearray()


def rpc(method, params=None, sid=None):
    global seq
    seq += 1
    req = dict(id=seq, method=method, params=params or {})
    if sid:
        req["sessionId"] = sid
    os.write(write, json.dumps(req).encode()+b"\0")
    while True:
        while b"\0" not in pending:
            chunk = os.read(read,65536)
            if not chunk:
                raise RuntimeError("Edge closed its pipe")
            pending.extend(chunk)
        end = pending.index(0)
        msg = json.loads(pending[:end])
        del pending[:end+1]
        if msg.get("id")==seq:
            assert "error" not in msg, msg
            return msg["result"]


def capture():
    target = rpc("Target.createTarget",{"url":"about:blank"})["targetId"]
    sid = rpc("Target.attachToTarget", {"targetId":target,"flatten":True})["sessionId"]
    def js(expr):
        answer = rpc("Runtime.evaluate", {"expression":expr,"awaitPromise":True,"returnByValue":True},sid)
        assert "exceptionDetails" not in answer, str(answer)[:400]
        return answer["result"].get("value")

    for theme in ("dark", "light"):
        for mode in ("checks","quiet","running","done","lag","details","failed"):
            width = (900 if theme=="dark" else 2560) if mode=="checks" else 1240
            rpc("Emulation.setDeviceMetricsOverride", dict(width=width,height=960,deviceScaleFactor=1.5,mobile=False),sid)
            html = (shell + f'<script>document.documentElement.dataset.theme="{theme}";const mode="{mode}";'
                    + helpers + '</script><script src="demo.js"></script><script>tab="speed";api=demoSpeed();'
                    'const call=async(key,...args)=>api[key](...args),toast=()=>{};</script>'
                    '<script src="speed.js"></script><script>' + check + '</script></body></html>')
            (scratch/"index.html").write_text(html,encoding="utf8")
            rpc("Page.navigate", {"url":(scratch/"index.html").as_uri()+f"?{mode}-{theme}"},sid)
            errors = js("document.readyState === 'complete' ? window.ready : new Promise(resolve => window.addEventListener('load',()=>resolve(window.ready),{once:true}))")
            assert errors == [], (theme,mode,errors,js("document.title"))
            if mode=="checks":
                for size in (960, 1024, 1100, 1200, 1240, 1280, 1366, 1440, 1920):
                    rpc("Emulation.setDeviceMetricsOverride", dict(width=size,height=960,deviceScaleFactor=1,mobile=False),sid)
                    overflow = js("$('#sp-log').scrollWidth-$('#sp-log').clientWidth")
                    assert overflow <= 1, (theme,size,overflow)
            else:
                js("document.fonts.ready.then(()=>Promise.all(document.getAnimations().filter(a=>a.effect.getTiming().iterations===1).map(a=>a.finished))).then(()=>true)")
                data = rpc("Page.captureScreenshot",{"format":"png"},sid)
                (shots/f"{mode}-{theme}.png").write_bytes(base64.b64decode(data["data"]))
            print(theme,mode,flush=True)


for name,data in assets.items():
    (scratch/name[1:]).write_bytes(data)
with subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                      startupinfo=startup,creationflags=subprocess.CREATE_NO_WINDOW) as browser:
    os.close(child_read)
    os.close(child_write)
    guard = threading.Timer(80, browser.terminate)
    guard.start()
    try:
        capture()
    finally:
        if browser.poll() is None:
            rpc("Browser.close")
        guard.cancel()
        os.close(write)
        os.close(read)
        try:
            browser.wait(5)
        except subprocess.TimeoutExpired:
            browser.terminate()
