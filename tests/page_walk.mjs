// node tests/page_walk.mjs  (Node 22+ and installed Edge, no driver)
import {spawn, execFileSync} from "node:child_process";
import {createServer} from "node:http";
import {existsSync, mkdtempSync, mkdirSync, readFileSync, cpSync, rmSync} from "node:fs";
import {join, resolve} from "node:path";
import {setTimeout as wait} from "node:timers/promises";

const root = resolve(import.meta.dirname, ".."), start = Date.now();
// Allow a longer diagnostic run on a busy laptop. Never skip unfinished routes.
const walkBudget = process.argv.includes("--extended") ? 600000 : 262000;
const scratch = mkdtempSync(join(root, ".walk-")), site = join(scratch, "site"), profile = join(scratch, "edge");
Object.assign(process.env, {TEMP:scratch, TMP:scratch, LANES_HOME:join(scratch,"home")});
mkdirSync(process.env.LANES_HOME);
const host = "127.0.0.1", builder = join(root,"demo","make_demo.py");
const problems = new Set(), errors = new Set();
const fail = msg => problems.add(msg);
let edge, socket, base, serial = 0, closed = false;
const server = createServer((req,res) => {
  const name = req.url.split("?")[0].slice(1) || "index.html";
  const type = {js:"text/javascript", css:"text/css", html:"text/html", png:"image/png",ttf:"font/ttf",woff2:"font/woff2"}[name.split(".").pop()];
  res.setHeader("Content-Security-Policy", "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; object-src 'none'; form-action 'none'");
  if (req.method === "POST") { res.writeHead(403); return res.end(); }
  if (type && (/^[a-z0-9_.-]+$/i.test(name) || /^fonts\/[a-z0-9_-]+\.(ttf|woff2)$/i.test(name))) {
    try {
      const data = readFileSync(join(site,name));
      res.setHeader("Content-Type",type);
      return res.end(data);
    } catch {}
  }
  res.writeHead(404); res.end();
});
const pending = new Map();
function send(method, params = {}) {
  return new Promise((done, reject) => {
    const id = ++serial;
    pending.set(id, {done,reject});
    socket.send(JSON.stringify({id, method, params}));
  });
}
async function js(expression) {
  const r = await send("Runtime.evaluate",{expression, awaitPromise:true, returnByValue:true});
  if (r.exceptionDetails) throw Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
  return r.result.value;
}
async function launch() {
  mkdirSync(site);
  if (existsSync(builder)) {
    execFileSync("py", ["-B",builder,site], {cwd:root,timeout:30000,stdio:"pipe"});
    if (!existsSync(join(site,"index.html"))) throw Error("No index.html in demo output");
  } else {
    console.log("Demo builder absent. Using web/ with fixture replies.");
    cpSync(join(root,"web"),site,{recursive:true});
  }
  await new Promise(done => server.listen(0,host,done));
  base = "http://" + host + ":" + server.address().port;
  const exe = ["ProgramFiles(x86)","ProgramFiles"].map(k => join(process.env[k] || "", "Microsoft/Edge/Application/msedge.exe")).find(existsSync);
  if (!exe) throw Error("Installed Edge not found");
  edge = spawn(exe, ["--headless=new","--user-data-dir="+profile,"--remote-debugging-port=0",
    "--remote-debugging-address="+host,"--no-first-run","--no-default-browser-check","--disable-extensions",
    "--disable-background-networking","--disable-component-update","--disable-sync","--disable-breakpad",
    "--disable-domain-reliability","--disable-features=msEdgeShoppingAssistant,msEdgeSidebarV2,OptimizationHints,MediaRouter",
    "--no-proxy-server","--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1","--disable-gpu","about:blank"],
    {windowsHide:true,stdio:"ignore"});
  let target;
  const portFile = join(profile,"DevToolsActivePort");
  for (let t = 0; t < 150 && !target; ++t) {
    await wait(100);
    if (!existsSync(portFile)) continue;
    const port = Number(readFileSync(portFile,"utf8").split("\n")[0]);
    if (!port) continue;
    const tabs = await fetch("http://"+host+":"+port+"/json/list").then(r=>r.json()).catch(()=>[]);
    target = tabs.find(x=>x.type === "page" && x.url === "about:blank");
  }
  if (!target || new URL(target.webSocketDebuggerUrl).hostname !== host) throw Error("Edge did not open a local test tab");
  socket = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((ok,no) => { socket.onopen=ok; socket.onerror=no; });
  socket.onmessage = e => {
    const {id,result,error,method,params} = JSON.parse(e.data);
    if (id && pending.has(id)) {
      const p = pending.get(id); pending.delete(id);
      error ? p.reject(Error(error.message)) : p.done(result);
    }
    if (method === "Runtime.exceptionThrown") {
      const x = params.exceptionDetails;
      errors.add((x.exception?.description || x.text).replaceAll(base+"/","").split("\n").slice(0,2).join(" "));
    }
    if (method === "Page.javascriptDialogOpening") send("Page.handleJavaScriptDialog",{accept:false}).catch(()=>{});
  };
  socket.onclose = () => { for (const p of pending.values()) p.reject(Error("Edge disconnected")); pending.clear(); };
  await send("Page.enable");
  await send("Page.setInterceptFileChooserDialog",{enabled:true});
  await send("Browser.setDownloadBehavior",{behavior:"deny"});
  await send("Runtime.enable");
  await send("Network.enable");
  await send("Network.setBlockedURLs",{urls:["https://*","file://*","ws://*","wss://*"]});
  await send("Page.addScriptToEvaluateOnNewDocument",{source:"("+setup+")("+instrument+","+examiner+")"});
  await visit("index.html");

}
async function visit(file) {
  if (await js("location.href !== 'about:blank'")) {
    for (const e of await js("[...walk.bugs]")) errors.add(e.replace(/^promise: /,"").replaceAll(base+"/",""));
  }
  await send("Page.navigate",{url:base+"/"+file});
  for(let i=0;i<100;i++) {
    await wait(50);
    if (await js('location.pathname === "/'+file+'" && document.readyState==="complete"').catch(()=>false)) return;
  }
  throw Error("Page did not load: "+file);
}
async function close() {
  if (closed) return;
  closed = true;
  server.close(); server.closeAllConnections();
  if (socket?.readyState === 1) send("Browser.close").catch(()=>{});
  if (edge && edge.exitCode === null) {
    await new Promise(done => { const t=setTimeout(done,12000); edge.once("exit",()=>{clearTimeout(t);done();}); });
    if (edge.exitCode === null && !edge.signalCode) edge.kill();
  }
  socket?.close();
  edge?.unref();
  // Edge can release profile files a little after browser exit.
  for(let i=1;i<=4;i++) {
    await wait(900*i);
    try { rmSync(scratch,{recursive:true,force:true}); return; }
    catch (e) { if(i===4) console.warn("Scratch remains:",e.message); }
  }
}

// A browser-only bridge. A missing Windows operation never reaches a native API.
function setup(instrument,examiner) {
  Object.defineProperty(navigator,"clipboard",{value:{writeText:async()=>{},readText:async()=>""}});
  window.open=()=>null;
  const w = window.walk = {calls:[], faults:{}, missing:new Set(), bugs:new Set()};
  const state = {prior_home:sessionStorage.getItem("upgrade")==="1",version:"demo", running:true, status:"off", armed:null, kpi:{cpu:5,ram:34,ram_free:8,ram_total:12}, jobs:[],
    modes:["Gaming","Work","Quiet"].map(name=>({name,icon:"gamepad",desc:name,auto:false})),
    optimized:{rows:[]}, pomo:{week:[]}, boot:false, focus:false};
  const fixtures = w.data = {
    state, mode_uses:{}, key_actions:{saved:{},bound:[],choices:{home:"Home"}}, ram_keep:{skip:[],pct:75}, now:null,
    net:{modes:{Gaming:true},pause:[],cap:[],mbps:5}, driver:{cards:[]},
    checkup:{board:{},chipset:{},windows:{},checked:true}, browser_state:{}, startup_apps:{apps:[{id:"a",name:"Example",on:true}]},
    smooth:{verdicts:[],rows:[]}, history:{}, games:[], vib_modes:{modes:[]}, vib_suggest:{played:[],running:[]},
    mon_profile_state:{screens:[],profiles:[],can_save:false}, mon_list:[], boxes:{list:[{id:"note1",kind:"note",title:"Note"}],screens:[]}, keep_list:[], storage_drives:{drives:[]}, battery:{}, win_apps:{apps:[],removed:[]},
    ai_state:{apps:[{id:"demo",name:"Demo",lanes:{search:"ask",pc:"yes",busy:"no"}}],actions:{search:"Search",pc:"PC",busy:"Busy"},log:[],setup:{},on:true},
    px_state:{proxies:[{id:"p",name:"Example",host:"127.0.0.1",port:8080,kind:"http"}],use:{apps:"",downloads:"",torrents:""}}, phone_state:{phones:[],on:false},
    speed_state:{log:[],points:[]}, shots_state:{options:{},recent:[]}, rec_state:{ready:true,helper:{},options:{kind:"mp4",fps:30}}, film_state:{saved:[]}, convert_state:{rows:[],helper:{},options:{quality:"high",side:0}},
    dl_state:{helper:{},limits:[0,5],jobs:[]}, cli_state:{}, dashboard_status:{}, home_controls:{volume:45,vib:50,dnd:{supported:true}},
    junk_state:{roots:[]}, installed_apps:{apps:[],total:0}, leftovers:{items:[]}, dupes_status:{}, files_job:{},
    mouse_who:{name:"Mouse",maker:"Demo"}, dpi:{found:true,dpi:800,presets:[400,800]}, mouse:{saved:[],spec:null,lut_max:30,modes:{natural:["Natural",[]]},curves:[]}, vib:{apps:[],desktop:55,desktop_mode:"normal",screens:"all"},
    clean_scan:{cats:[],left_out:[],groups:[],drives:[]}, disk_health:{drives:[]}, temps:{}, net_use:{error:"Unavailable"}, win_events:{error:"Unavailable"},
    machine:{}, maker_apps:{rows:[],summary:{}}, apps_good:[{group:"Tools",name:"Example",id:"example",line:"Demo"}], apps_job:{},
    torrents_state:{limits:{},ready:{engine:true,agreed:true},items:[]}, find_state:{roots:["Demo"]}, find:{items:[],total:0},
    files_places:{tabs:[],drives:[],folders:[{name:"Demo",path:"Demo"}],home:"Demo",pins:[],tags:[]}, files_look:{path:"Demo",items:[],rows:[]},
    apps_list:{ok:true,age:0,items:[]}, tidy_state:{job:{},roots:[],rules:[],log:[],mode:"off",kinds:[]},
    check_update:null, backup_export:"", pick_folder:"", startup_set:false, hogs:[], mode_looks:{looks:["Demo"]}, apps:{apps:[],system:[]}, procs:[], services:{list:[]}, shots_take:{error:"Unavailable"}, guide:true, weather:null, pick_program:"", add_game:"", free_ram:0
  };
  w.curve=()=>{ fixtures.mouse.spec={kind:"formula",mode:"natural",params:{},sens:1,gain:true}; fixtures.mouse_curve={pts:[[0,1],[40,1]]}; };
  Object.assign(fixtures,{
    home_display_count:1,dl_live:[],power_state:{},power_pick:"",power_lockers:{apps:[]},power_start:{},power_pause:{},archive_pick:"",archive_folder:"",archive_jobs:[],archive_discard:null,
    viewer_pick:"",clips_state:{enabled:false,revision:0,items:[]},
    layouts_state:{windows:[],screens:[{id:"main",primary:true,area:[0,0,1920,1040]}],modes:["Code"],layouts:[],undo:false}
  });
  fixtures.quick_apps=[{name:"Visual Studio Code",id:"sample-code"},{name:"Notepad",id:"sample-note"}];
  fixtures.quick_files=[];
  fixtures.quick_launch="";
  fixtures.quick_hotkey=true;
  fixtures.vpn_snapshot={profiles:[],retry:{},preferred:""};
  fixtures.vpn_relays=[{code:"JP",name:"vpn123.opengw.net:443",id:"a".repeat(64)}];
  fixtures.vpn_add={ok:true,message:"Added test profile"};
  fixtures.vpn_action={ok:true,message:"Simulated"};
  fixtures.vpn_label=true;
  Object.assign(fixtures,{quick_open:true,vpn_site:true,speed_start:"Demo test disabled",speed_stop:true,rec_start:"Demo recording disabled",rec_stop:true,ai_switch:null,ai_forget:null,ai_connect:"Demo only",ai_allow:null,open_link:true});
  Object.assign(fixtures,{lanes_macros:{},mouse_buttons:{supported:false,buttons:[]},device_lights:[],rgb_mode_profiles:{}});
  fixtures.ai_state.fixed=[];
  const bridge = new Proxy({}, {get:(_,name)=> (...args)=>{
    if (name === "log_error") { w.bugs.add(String(args[0]).split("\n").slice(0,2).join(" ")); return Promise.resolve(); }
    w.calls.push(name);
    if (w.faults[name]) return w.faults[name](...args);
    if (name === "set_boot" || name === "set_focus") return Promise.resolve(state[name.slice(4)]=args[0]);
    if (name === "toggle") return Promise.resolve(state.armed=state.armed?null:args[0]);
    if (name === "activate") return Promise.resolve(state.armed=args[0]);
    if (Object.hasOwn(fixtures,name)) return Promise.resolve(structuredClone(fixtures[name]));
    w.missing.add(name);
    return new Promise(()=>{});
  }});
  instrument(); examiner();
  if (location.pathname === "/index.html") {
    window.pywebview = {api:bridge};
    addEventListener("load",()=>window.dispatchEvent(new Event("pywebviewready")),{once:true});
  }
}


// Count live registrations on persistent targets, and outstanding timers, not total calls.
function instrument() {
  const handles = new Map(), listeners = new Map(), w = window.walk;
  for (const kind of ["Timeout","Interval"]) {
    const set = window["set"+kind], clear = window["clear"+kind];
    window["set"+kind] = (fn,ms,...args) => {
      const id = set(()=>{
        if (kind === "Timeout") handles.delete(id);
        fn(...args);
      },ms);
      handles.set(id,{kind,fn,ms});
      return id;
    };
    window["clear"+kind] = id => { handles.delete(id); clear(id); };
  }
  const {addEventListener:add,removeEventListener:remove} = EventTarget.prototype;
  const registrations = (el,type,options) => {
    const capture = typeof options === "boolean" ? options : !!options?.capture;
    const key = type+"/"+capture;
    if (!listeners.has(el)) listeners.set(el,new Map());
    const map = listeners.get(el);
    if (!map.has(key)) map.set(key,new Set());
    return map.get(key);
  };
  EventTarget.prototype.addEventListener = function(type,fn,options) {
    if (fn && !options?.once && !options?.signal && (this===window || this instanceof Node))
      registrations(this,type,options).add(fn);
    return add.call(this,type,fn,options);
  };
  EventTarget.prototype.removeEventListener = function(type,fn,options) {
    if (listeners.has(this)) registrations(this,type,options).delete(fn);
    return remove.call(this,type,fn,options);
  };
  w.count = () => {
    let n=0;
    for (const [el,map] of listeners) {
      if (el!==window && !el.isConnected) { listeners.delete(el); continue; }
      for (const set of map.values()) n+=set.size;
    }
    return [n,handles.size];
  };
  w.deadlines = () => {
    for (const [id,t] of handles) if (t.kind==="Timeout" && t.ms>=10000) { clearTimeout(id); t.fn(); }
  };
}


function examiner() {
  const w = window.walk, all = (s,el=document)=>[...el.querySelectorAll(s)];
  const selector = "button,input,select,textarea,summary,a[href],[role=button],[tabindex]";
  const painted = el => el.closest(".switch") || el;
  const visible = el => !el.closest("[inert]") && painted(el).checkVisibility({visibilityProperty:true,opacityProperty:true});
  const controls = root => all(selector,root).filter(el=>visible(el) && !el.disabled);
  const name = el => el.getAttribute("aria-label") || el.innerText?.trim() || (getComputedStyle(el).contentVisibility==="auto" && el.textContent.trim()) || el.title || el.placeholder ||
    el.labels?.[0]?.innerText.trim() || el.getAttribute("aria-labelledby");
  const ident = el => el.id || (el.tagName+" "+(name(el) || el.outerHTML).slice(0,50));
  w.section = (v,sec) => {
    if (tab!==v) shellGo(v);
    if (shellSec!==sec) openSection(sec);
  };
  const canvas = document.createElement("canvas").getContext("2d",{willReadFrequently:true});
  canvas.canvas.width=canvas.canvas.height=1;
  const colors = new Map();
  const rgba = color => {
    if (colors.has(color)) return colors.get(color);
    canvas.clearRect(0,0,1,1); canvas.fillStyle=color; canvas.fillRect(0,0,1,1);
    const c=Array.from(canvas.getImageData(0,0,1,1).data,x=>x/255);
    colors.set(color,c); return c;
  };
  const mix = (a,b)=>a.map((x,i)=>i===3 ? 1 : x*a[3]+b[i]*(1-a[3]));
  const lum = c=>c.slice(0,3).reduce((s,x,i)=>s+[.2126,.7152,.0722][i]*(x<=.04045?x/12.92:((x+.055)/1.055)**2.4),.05);
  function contrast(el) {
    const layers=[];
    for(let p=el;p;p=p.parentElement) {
      const s=getComputedStyle(p);
      if(s.backgroundImage!=="none" || s.opacity!=="1" || s.filter!=="none") return;
      const c=rgba(s.backgroundColor);
      if(c[3]) layers.push(c);
      if(c[3]===1) break;
    }
    if(layers.at(-1)?.[3]!==1) return;
    const bg=layers.reverse().reduce((b,a)=>mix(a,b)), fg=mix(rgba(getComputedStyle(el).color),bg);
    const r=lum(fg)/lum(bg);
    return Math.max(r,1/r);
  }
  const layer = () => document.querySelector(".pop") || all(".modal-bg").at(-1) || all("dialog[open]").at(-1);
  const scope = () => layer() || document.querySelector(w.root);
  const candidates = () => controls(scope()).filter(el=>el.matches("button,input,select,textarea,summary,a[href],[role=button]") && !el.matches("[type=file]"));
  const sig = el => el.id || (el.dataset.pin && "pin:"+el.dataset.pin) || [el.localName,el.name,JSON.stringify(el.dataset),name(el)?.slice(0,48)].join("|");
  w.list = () => {
    const seen=new Map();
    return candidates().map(el=>{
      const k=sig(el), i=seen.get(k)||0; seen.set(k,i+1);
      return [k,i];
    });
  };
  const get = ([k,i]) => candidates().filter(el=>sig(el)===k)[i];
  const sample = el => [el.value,el.checked,el.getAttribute("aria-pressed"),el.getAttribute("aria-selected"),el.getAttribute("aria-checked"),document.querySelector(".app")?.className,document.querySelector("#toasts")?.childElementCount,
    el.parentElement?.open,el.className,el.innerText,scope()?.innerText?.slice(0,2500),w.calls.length].join("|");
  w.prepare = (target,keyboard) => {
    if(document.pointerLockElement) document.exitPointerLock();
    const el=get(target);
    if(!el) return;
    w.el=el;
    const box=painted(el);
    box.scrollIntoView({block:"center",inline:"nearest",behavior:"instant"});
    const r=box.getBoundingClientRect(), x=r.x+r.width/2,y=r.y+r.height/2;
    if(keyboard) el.focus({preventScroll:true});
    w.before=sample(el); w.layer=layer(); w.from=w.route();
    const field=el.matches("textarea,input:not([type=checkbox],[type=radio],[type=range],[type=color],[type=button],[type=submit])");
    const hit=document.elementFromPoint(x,y);
    return {x,y,field,kind:el.type,pad:el.id==="ra-pad",hit:!!hit && (box.contains(hit)||hit.contains(box)),focused:el===document.activeElement,
      label:ident(el),active:el.matches(".on,.s,.sel,[aria-pressed=true],[aria-selected=true],[aria-current]")};
  };
  w.route = () => document.querySelector(".app") ? [tab,shellSec,document.querySelector(".app").className].join("/") : "";
  w.after = () => {
    const el=w.el, top=layer(), opened=!!top && w.layer!==top;
    const unchanged=el.isConnected && !el.disabled && w.before===sample(el);
    return {opened,moved:w.route()!==w.from,unchanged,items:opened?w.list():[],audit:opened?w.audit(top):[]};
  };
  w.audit = root => {
    const issues = [], rects=[];
    for(const el of controls(root)) {
      const b=painted(el), r=b.getBoundingClientRect(), style=getComputedStyle(b);
      if(!name(el) && el.matches("input,button,select,textarea,[role=button]")) issues.push("unnamed "+ident(el));
      if (r.width<2 || r.height<2) continue;
      const x=r.x+r.width/2,y=r.y+r.height/2;
      const area = b.closest(".scroll")?.getBoundingClientRect();
      if ((!area || y>=area.top && y<=area.bottom) && x>=0 && x<innerWidth && y>0 && y<innerHeight && style.pointerEvents!=="none") {
        const hit=document.elementFromPoint(x,y);
        if(hit && !b.contains(hit) && !hit.contains(b) && !hit.closest(".switch")?.contains(el)
          && !hit.closest(".toast") && !hit.closest("#dock")) issues.push("covered "+ident(el)+" by "+(hit.id||hit.className));
      }
      if (el.matches("button,summary") && b.scrollWidth>b.clientWidth+3 && style.textOverflow!=="ellipsis" &&
          !b.querySelector("*") && !["auto","scroll"].includes(style.overflowX)) issues.push("clipped "+ident(el));
      for(const [other,q] of rects) if (other.parentElement===b.parentElement &&
        Math.min(q.bottom,r.bottom)-Math.max(q.top,r.top)>3 && Math.min(q.right,r.right)-Math.max(q.left,r.left)>3)
        issues.push("overlap "+ident(el)+" / "+ident(other));
      rects.push([b,r]);
    }
    for(const el of all("button,summary,label,small,h2,h3,p,span,b,div",root)) {
      if(!el.firstChild || el.childElementCount || !el.textContent.trim() || !visible(el) || el.matches(":disabled")) continue;
      const ratio=contrast(el);
      if(ratio && ratio<3) issues.push("contrast "+ratio.toFixed(2)+" "+ident(el));
    }
    return issues;
  };
}


const quote=JSON.stringify;
const key = (key,code=key,n=({Enter:13,Escape:27,Tab:9,Space:32,ArrowDown:40,ArrowRight:39,Backspace:8})[code])=>{
  const event={key,code,windowsVirtualKeyCode:n};
  return Promise.all(["rawKeyDown","keyUp"].map(type=>send("Input.dispatchKeyEvent",{...event,type:type==="rawKeyDown" && code==="Enter"?"keyDown":type,text:code==="Enter" && type!=="keyUp"?"\r":""})));
};
const mouse = (x,y,count=1)=>Promise.all(Array.from({length:count},(_,i)=>["mousePressed","mouseReleased"]
  .map(type=>send("Input.dispatchMouseEvent",{type,x,y,button:"left",clickCount:i+1}))).flat());
async function size(width,theme,scale=1) {
  await send("Emulation.setDeviceMetricsOverride",{width,height:width===900?720:1050,deviceScaleFactor:1,mobile:false});
  await send("Emulation.setEmulatedMedia",{features:[{name:"prefers-reduced-motion",value:width<2000?"reduce":"no-preference"},{name:"prefers-color-scheme",value:theme}]});
  await js('localStorage.setItem("lanes-theme",'+quote(theme)+'); Look.apply();document.documentElement.style.fontSize="'+scale*100+'%";void 0');
  await wait(170);
}
async function check(label,expression) { if(!await js(expression)) fail(label); }
async function focus(selector) {
  const ok=await js('(()=>{const el=$('+quote(selector)+');el.focus();return el===document.activeElement})()');
  if(!ok) throw Error("Cannot focus "+selector);
}
async function regression() {
  await size(1440,"light");
  await js('shellGo("settings")');
  await focus(".view.on [data-sec]");
  await js('loadNet({...walk.data.net,modes:{Gaming:true,Streaming:true}})');
  await check("Settings redraw lost focus",'document.activeElement.hasAttribute("data-sec")');
  await js('openSection("Backup")');
  for (const escape of [false,true]) {
    await focus("#bk-in"); await key("Enter");
    await check("Restore default is not Cancel",'document.activeElement.matches("[data-x]")');
    await key("Tab");await check("Dialog Tab left buttons",'document.activeElement.matches("[data-ok]")');
    await key("Tab");await check("Dialog Tab did not wrap",'document.activeElement.matches("[data-x]")');
    await key(escape?"Escape":"Enter");
    await check("Cancel called restore or hid Lanes",'!$(".modal-bg") && !walk.calls.some(n=>["backup_import","hide"].includes(n))');
    await check("Restore lost keyboard focus",'document.activeElement.id==="bk-in"');
  }
  await js('openSection("General")');
  for (const field of ["boot","focus"]) {
    const id="#s-"+field, fn="set_"+field;
    await js('walk.faults.'+fn+'=value=>new Promise((yes,no)=>walk.reply={yes,no,value})');
    await focus(id); await key(" ","Space");
    await js("walk.first=walk.reply");
    await key(" ","Space");
    await js("walk.reply.yes(false);walk.first.yes(true);walk.first.yes(true)");
    await check(field+" accepted an older reply",'!$("'+id+'").checked');
    await js('$("'+id+'").checked=false');
    await key(" ","Space");
    await js('walk.reply.no(Error("test refusal"))');
    await check(field+" kept rejected value",'!$("'+id+'").checked');
    await js('delete walk.faults.'+fn);
  }
  await js('openSection("Lanes updates")');
  await focus("#s-check"); await key("Enter");
  await check("Check now lost keyboard focus",'document.activeElement.id==="s-check"');
  await js('walk.faults.check_update=()=>new Promise(()=>{})');
  await focus("#s-check"); await key("Enter");
  await js("walk.deadlines()");
  await check("Check now stuck busy",'!$("#s-check").disabled');
  await js('walk.faults.check_update=()=>Promise.resolve({error:"Demo offline"})');
  await focus("#s-check"); await key("Enter");
  await check("Offline check reported success",'$("#toasts").lastElementChild?.textContent==="Demo offline"');
  await js('delete walk.faults.check_update');
  for (const id of ["no","escape"]) {
    await js('walk.faults.ai_answer=(id,answer)=>{walk.answers.push(answer);return Promise.resolve(true)}; walk.answers=[]; window.aiAsk({id:'+quote(id)+',app:"Demo",seconds:30,title:"Test",yes:"Allow",rows:[]})');
    if(id==="no") { await focus('[data-a="0"]'); await key("Enter"); } else await key("Escape");
    await check("AI "+id+" did not refuse once",'walk.answers.length===1 && walk.answers[0]===false && !$(".modal-bg")');
  }
  await js('shellGo("clean");openSection("Disk space")');
  await check("Scan enabled without a drive",'$("#st-scan").disabled');
  await js('shellGo("mouse");openSection("Curve")');
  await check("Curve commands enabled without a curve",'$$("#ra-kind button,#ra-gain button,#ra-save-curve,#ra-sens").every(b=>b.disabled)');
  await focus("#ra-hclear");await key("Enter");
  await js('walk.data.storage_drives.drives=[{root:"Demo",used:1,total:2,free:1}];loadStorage()');
  await check("Scan did not recover",'!$("#st-scan").disabled');
  await js("walk.curve();loadMouse()");
  await check("Curve did not recover",'!$("#ra-save-curve").disabled');
  await check("Queue jumped or lost focus",`(async()=>{
    const s=walk.data.state;
    s.jobs=Array.from({length:40},(_,i)=>({id:String(i),kind:"Demo",state:"Running",running:true,cmd:"task"}));
    shellGo("modes");await tick();
    const scroll=$(".scroll"),b=document.querySelectorAll("#jobs [data-job=pause]")[25];
    b.focus();b.scrollIntoView({block:"center",behavior:"instant"});
    const y=scroll.scrollTop;
    s.jobs[0].ram="3 GB";await tick();
    return y>0 && Math.abs(scroll.scrollTop-y)<2 && document.activeElement.closest("tr")?.dataset.id==="25";
  })()`);
  await visit("index.html");
}
// What 1.69 got wrong on its two new pages.
async function pagesOf169() {
  await size(1440,"light");
  await js('toolsOpen(false);shellGo("speed")'); await wait(100);
  await check("Speed page does not say who sees your address and that it can use GB",'(p=>!!p && p.checkVisibility() && /Cloudflare/.test(p.textContent) && /GB/.test(p.textContent))($("#sp-note"))');
  await js('$("#sp-dialog").showModal();shellGo("overview")');
  await check("A page that was left keeps its dialog open",'!$("dialog[open]")');
  await js('runTool("Memory")'); await wait(100);
  await check("Memory in the dock is not All apps",'tab==="memory" && $("#hog-view .s,#hog-view .on,#hog-view [aria-pressed=true]")?.dataset.v==="all"');
  await js('$("#hog-view [data-v=perf]").click();shellGo("overview");runTool("Memory")'); await wait(100);
  await check("Memory in the dock opens the last view, not All apps",'$("#hog-view .s,#hog-view .on,#hog-view [aria-pressed=true]")?.dataset.v==="all"');
  await check("Memory in the dock is not lit",'!!$("#dock [data-tool=Memory]")?.classList.contains("s") || !$("#dock [data-tool=Memory]")');
  await js('walk.calls.length=0;document.activeElement.blur()'); await key("Escape");
  await check("Esc on Memory hides Lanes instead of going back",'tab==="overview" && !walk.calls.includes("hide")');
  await js('walk.calls.length=0'); await key("Escape");
  await check("Esc on Home no longer hides Lanes",'walk.calls.includes("hide")');
  await check("Memory manager is not in the search",'searchItems().some(i=>/memory manager/i.test(i.label))');
  await js('walk.calls.length=0');
}
async function pages() {
  return js('(async()=>{const routes=[];for(const view of $$(".view")){const v=view.id.slice(2);shellGo(v);await Promise.resolve();routes.push([v,""],...$$(".view.on [data-sec]").map(b=>[v,b.dataset.sec]));}return routes})()');
}
async function layout(routes) {
  const found=new Set();
  for(const [width,theme,scale] of [[900,"light",1.25],[2560,"dark",1]]) {
    await size(width,theme,scale);
    // Scale explicit pixel fonts too, without changing the OS or the shipped stylesheet.
    if (scale!==1) await js('for(const sheet of document.styleSheets)for(const rule of sheet.cssRules){const s=rule.style;if(s?.fontSize.endsWith("px"))s.fontSize=parseFloat(s.fontSize)*'+scale+'+"px"}');
    for(const [v,sec] of routes) {
      const issues=await js('(async()=>{walk.section('+quote(v)+','+quote(sec)+');await new Promise(r=>setTimeout(r,0));document.getAnimations().filter(a=>a.effect.getTiming().iterations===1).forEach(a=>a.finish());return walk.audit($(".view.on"))})()');
      for(const issue of issues) found.add(v+" "+issue);
      if(v==="files") {
        await wait(60);
        const tree=await send("Accessibility.getFullAXTree");
        for(const name of ["Demo","New tag"]) if(!tree.nodes.some(n=>n.role?.value==="button" && n.name?.value===name)) fail("Files missing name "+name);
      }
    }
    if(scale!==1) await visit("index.html");
  }
  for(const issue of found)fail(issue);
}
async function endurance() {
  const counts=await js('(async()=>{const batch=async n=>{for(let i=0;i<n;i++){shellGo(["focus","settings","files","speed","overview"][i%5]);await Promise.resolve()}await new Promise(r=>setTimeout(r,250));return walk.count()};return [await batch(10),await batch(200)]})()');
  console.log("200 changes, listeners/timers",counts[0].join("/"),"to",counts[1].join("/"));
  for(const [i,label] of ["listeners","timers"].entries()) if(counts[1][i]>counts[0][i]+2) fail(label+" grew after 200 switches");
}



const stats={actions:0,fields:0,menus:0,unavailable:0,blocked:0}, quiet=new Set();
async function typeCases() {
  for (const text of ["","!?:<>","X".repeat(2048),"مرحبا بالعالم"]) {
    await js("walk.el.focus();walk.el.select()");
    if (text) await send("Input.insertText",{text}); else await key("Backspace");
  }
  stats.fields++;
}
async function press(item,keyboard,count) {
  const b=await js("walk.prepare("+quote(item)+","+keyboard+")");
  if (!b) { stats.unavailable++; return; }
  if (keyboard ? !b.focused : !b.hit) { stats.blocked++; return; }
  if (keyboard) {
    const code=["checkbox","radio"].includes(b.kind)?"Space":b.kind==="range"?"ArrowRight":b.kind?.startsWith("select")?"ArrowDown":"Enter";
    if (!b.field) await Promise.all(Array.from({length:count},()=>key(code==="Space"?" ":code,code)));
  } else await mouse(b.x,b.y,count);
  if(b.pad) { await wait(100); await js("document.exitPointerLock()"); await wait(70); }
  if(b.field && count===1) await typeCases();
  if(!keyboard && b.kind?.startsWith("select")) {await key("ArrowDown");await key("Enter");}
  if(b.kind==="color") await key("Escape");
  stats.actions++;
  const after=await js("walk.after()");
  if(!after.opened && after.unchanged && !b.active && b.kind==="submit" && count===1) quiet.add(b.label);
  return after;
}
async function dismiss() {
  for(let i=0;i<4 && await js('!!document.querySelector(".pop,.modal-bg,dialog[open]")');i++) await key("Escape");
}
async function sweep(v,sec,root,keyboard,count,setup="") {
  const restore='(async()=>{walk.root='+quote(root)+';'+(v?
    'toolsOpen(false);Look.open(false);walk.section('+quote(v)+','+quote(sec)+');'+setup:"")+
    ';await Promise.resolve();return walk.list()})()';
  const list=await js(restore);
  if(v && root===".view.on" && !setup) {
    const added=await js('document.querySelectorAll(".view.on details").forEach(d=>d.open=true);walk.list()');
    for(const id of added) if(!list.some(x=>x[0]===id[0]&&x[1]===id[1]))list.unshift(id);
  }
  for (const item of list) {
    if(Date.now()-start>walkBudget) throw Error("Coverage incomplete at "+v+" "+sec);
    const a=await press(item,keyboard,count);
    if(!a) continue;
    if(a.opened) {
      stats.menus++;
      for(const issue of a.audit) if(issue.startsWith("unnamed")) fail(v+" "+issue);
      for(const child of a.items) {
        if(!await js('!!document.querySelector(".pop,.modal-bg,dialog[open]")')) {
          await js(restore);
          if(!(await press(item,keyboard,1))?.opened) break;
        }
        const next=await press(child,keyboard,count);
        if(next?.opened) await key("Escape");
      }
      await dismiss();
    }
    if (!v) continue;
    if (setup || a.opened || a.moved) await js(restore);
  }
  await dismiss();
}
async function roadTest(){
  await size(2000,"light");
  await send("Emulation.setFocusEmulationEnabled",{enabled:true});
  await js("toolsOpen(false); Look.L.move=true; Look.L.mood='Road lights'; shellTab('overview'); window.framesSeen=0; const paintRoad=Home.paint; Home.paint=dt=>{if(dt>0)framesSeen++;paintRoad(dt)}; Look.arrive()");
  await wait(1200);
  await check("Road lights did not move at first","framesSeen>0");
  await wait(9600);
  const atRest=await js("framesSeen");
  await wait(1250);
  await check("Home kept animating beyond ten seconds","framesSeen==="+atRest);
  await js("Look.arrive()");
  await wait(600);
  await check("Mode change did not restart Road lights", "framesSeen>"+atRest);
  await js("shellTab('settings');shellTab('overview');framesSeen="+atRest);
  await wait(700);
  await check("Road lights did not restart","framesSeen>"+atRest);
  await js("pywebview._returnValuesCallbacks={}; window.draft=document.createElement('textarea');document.body.append(draft);draft.value='generated';draft.focus()");
  await check("Generated text kept Home awake","lanesCanRest()");
  await send("Input.insertText",{text:"user draft"});
  await check("Typed draft could be discarded","!lanesCanRest()");
  await js("draft.remove();pywebview._returnValuesCallbacks.save={id:()=>{}}");
  await check("Pending callback could be discarded","!lanesCanRest()");
  await js("pywebview._returnValuesCallbacks={};window.ask=document.createElement('dialog');document.body.append(ask);ask.showModal()");
  await check("Question could be discarded","!lanesCanRest()");
  await js("ask.close();ask.remove()");
  await check("Idle page never released","lanesCanRest()");
  await send("Emulation.setFocusEmulationEnabled",{enabled:false});
}
async function pacingTest(){
  await visit("index.html"); await size(1440,"light");
  const sample={t:1234567,mode:"Baseline",avg:100,low1:80,low01:60,mins:2,frames:10000,seconds:100,slow_s:0};
  const pacing={p50:6,p95:6.5,p99:9,long:3,met:{60:10000,90:9900,144:9700}};
  const history={"sample.exe":[{...sample,pacing},{...sample,mode:"Gaming",t:1234999,pacing:{...pacing,met:{...pacing.met,144:9600}}}],"old.exe":[sample]};
  await js('localStorage.removeItem("lanes-pace-target:sample.exe");walk.data.history='+JSON.stringify(history)+';shellGo("smooth");void 0');
  await wait(300);
  await check("Graphics Studio unavailable",'$("#pace").offsetWidth>0 && $("#pace-run").length===2 && $("#pace-result").textContent.includes("100.0%")');
  const choose=(id,v)=>js('var box=document.getElementById("'+id+'");box.value="'+v+'";box.dispatchEvent(new Event("change"));void 0');
  await choose("pace-rate","144"); await choose("pace-base","1");
  await check("Frame comparison failed",'$("#pace-delta").textContent.includes("-1.0 percentage points") && $("#pace-result").textContent.includes("400 of") && $("#pace-tip").textContent.includes("90 FPS")');
  await choose("pace-run","1");
  await check("Session change kept stale comparison",'$("#pace-delta").hidden && $("#pace-result").textContent.includes("300 of")');
  await choose("hi-game","old.exe");
  await check("Legacy history displayed stale frame data",'$("#pace-body").hidden && $("#pace-choices").hidden && $("#pace-result").textContent.includes("No frame timing")');
  await choose("hi-game","sample.exe"); await size(960,"dark");
  await check("Frame target lost or overflowing", '$("#pace-rate").value==="144" && $("#pace").scrollWidth<=$("#pace").clientWidth+1');
  await js('walk.data.history={};loadHistory()'); await wait(100);
  await check("Empty history retained previous game",'$("#pace").hidden');
}

async function productivityTest(){
  await visit("index.html");
  await js(`localStorage.removeItem("lanes-text-shortcuts");navigator.clipboard.writeText=async text=>walk.copied=text;runTool("Text shortcuts");void 0`);
  await js(`$(".pd-box [maxlength='48']").value="greet";$(".pd-box textarea").value="<b>Welcome</b>";$(".pd-box textarea").dispatchEvent(new Event("input",{bubbles:true}));$(".pd-box [data-save]").click();$(".pd-box .pd-list button:last-child").click();void 0`);
  await check("Expansion copied wrong text", 'walk.copied==="<b>Welcome</b>" && !$(".pd-box .pd-list b")');
  await js(`$(".pd-box .pd-list button").click();void 0`);
  await check("Shortcut editing missing", '$(".pd-box textarea").value==="<b>Welcome</b>"');
  await js(`$(".pd-box [data-new]").click();void 0`);
  await check("New shortcut failed to reset the editor or disturbed saved entries", 'document.activeElement===$(".pd-box input[maxlength]") && !$(".pd-box textarea").value && $(".pd-box .pd-list button").textContent==="greet"');
  await js(`$(".pd-box [data-close]").click();walk.data.shots_take={words:"<b>sample</b>"};runTool("Read screen text");void 0`);
  await wait(250);
  await check("OCR preview should require explicit copy", 'walk.copied==="<b>Welcome</b>" && $(".pd-box textarea")?.value==="<b>sample</b>"');
  await js(`$(".pd-box [data-close]").click();walk.data.files_look.items=[{name:"sample.txt",path:"Demo/sample.txt",tags:[],kind:"doc",size:30,mtime:100}];walk.data.files_preview={name:"sample.txt",text:"<em>sample</em>",tags:[],kind:"doc",size:30,mtime:100};shellGo("files");void 0`);
  await wait(300);
  await js(`$(".fx-col .fx-r[data-p]").click();$(".fx-col").focus();void 0`);
  await key(" ","Space");await wait(180);
  await check("Space preview missing or unsafe",'$(".pd-preview pre")?.textContent==="<em>sample</em>" && !$(".pd-preview em")');
  await key(" ","Space"); await wait(100);
  await check("Space preview failed to close",'!$(".pd-preview")');
  await js(`shellGo("settings");openSection("Look");$("#pd-light").value="00:00";$("#pd-dark").value="12:00";$("#pd-daily").click();void 0`);
  await check("Scheduled theme did not follow local time",'document.documentElement.dataset.theme === (new Date().getHours()>=12?"dark":"light")');
  await js('$("#pd-daily").click();localStorage.clear()');
}
async function homeExtrasTest(){
  await visit("index.html");
  await js("localStorage.clear()");
  await visit("index.html");
  await size(1916,"light");
  await check("Home extras default", 'HomePrefs.mode()==="quick" && $("#home-extras").children.length===4 && !!$("#workspace-nav [data-ws=Torrents]") && !walk.calls.includes("home_display_count")');
  await js('$("#home-extras [data-action=Backups]").click();void 0');
  await check("Home backups panel", '!!$("#fx-power-panel")?.open');
  await js('$("#fx-power-panel").close();$("#home-extras [data-action=\'File locks\']").click();void 0');
  await check("Home lock panel", '!!$("#fx-lock-panel")?.open');
  await js('$("#fx-lock-panel").close();$("#home-extras [data-action=\'Text shortcuts\']").click();void 0');
  await check("Home shortcut dialog", '!!$("dialog.pd-box[open]")');
  await js('$("dialog.pd-box[open]").close();$("#home-extras [data-action=\'Read screen text\']").click();void 0');
  await wait(120);
  await check("Home OCR action", 'walk.calls.includes("shots_take")');
  await js('shellGo("overview");Object.assign(walk.data,{dl_live:[{},{}],home_display_count:2,power_state:{hourly:true}});walk.data.state.kpi.gpu=S.kpi.gpu={temp:51};$("[data-home-mode=status]").click();void 0');
  await wait(150);
  await check("Incorrect Home status results", '["2 transfers","Hourly","51 °C","2 displays"].every(t=>$("#home-extras").textContent.includes(t))');
  await js('for(let i=0;i<5;i++)Workspace.readings();void 0');
  await check("Status re-sampled too often", 'walk.calls.filter(t=>t==="home_display_count").length===1');
  await check("File tools outside System", '$("#workspace-nav [data-ws=Backups]").parentNode.querySelector("summary").textContent==="System"');
  await js('$("[data-home-mode=pins]").click();$("#home-extras button:last-child").click();void 0');
  await wait(200);
  await check("Edit pins focus", 'tab==="settings" && document.activeElement===$("#home-extras-choices select")');
  await js('const pin=$("#home-extras-choices select");pin.value="Text shortcuts";pin.dispatchEvent(new Event("change"));void 0');
  await visit("index.html");
  await check("Home pins lost", 'HomePrefs.mode()==="pins" && $("#home-extras button").dataset.action==="Text shortcuts" && $("#workspace-nav [data-ws=AI]").closest("details").querySelector("summary").textContent==="Workspace"');
  for(const mode of ["quick","status","pins"]){
    await js(`$("[data-home-mode=${mode}]").click();void 0`);
    for(const height of [740,768,850,901]){
      await send("Emulation.setDeviceMetricsOverride",{width:1366,height,deviceScaleFactor:1,mobile:false});
      await wait(120);
      await check(mode+" Home end spacing at "+height, 'Math.abs($("#v-overview").getBoundingClientRect().bottom-innerHeight)<2');
      await check(mode+" sidebar fit at "+height,'(()=>{const g=$(".ws-group");return g.scrollHeight<=g.clientHeight+1 && $$("#workspace-nav [data-ws]").every(b=>b.offsetHeight>=28)})()');
    }
    for(const width of [1916,1440,1200,960,780]){
      await size(width,width===960?"dark":"light");
      await check(mode+" extras overflow "+width, '(()=>{const r=$("#ws-links"), group=$("#home-extras");return group.children.length===4 && group.offsetWidth>0 && group.scrollWidth<=group.clientWidth+1 && r.scrollWidth<=r.clientWidth+1 && [...group.children].every(b=>b.offsetWidth>=32 && b.getAttribute("aria-label"))})()');
    }
  }
  await js('localStorage.clear()');
}
async function matrixTest(){
  await visit("index.html");
  await js("localStorage.clear()"); await visit("index.html");
  await js('document.fonts.ready.then(()=>true)');
  await check("Default Dot Matrix theme missing",`document.documentElement.dataset.theme==="light" && document.querySelector('[data-to="Dot Matrix"]').ariaPressed==="true" && document.fonts.check('22px "Lanes Dots"')`);
  for(const [width,height] of [[1680,960],[1200,900],[960,720]]){
    await send("Emulation.setDeviceMetricsOverride",{width,height,deviceScaleFactor:1,mobile:false});
    await wait(180);
    await check("Matrix tool row at "+width,`$("#matrix-tools").children.length===6 && Boolean($("#matrix-tools").offsetWidth)===${width>=1200} && $("#h").scrollWidth <= $("#h").clientWidth+1`);
  }
  await check("Collapsed sidebar lost its identity",`$("#workspace-nav #logo img").offsetWidth>0 && getComputedStyle($("#workspace-nav [data-ws][aria-current=page]")).backgroundColor!=="rgba(0, 0, 0, 0)"`);
  await js(`document.querySelector('[data-lk=style][data-to=Terminal]').click()`);
  await wait(300);
  await js(`$("#lv-dl").classList.add("on");$("#lv-now").classList.add("on");document.querySelector('[data-lk=style][data-to=Matrix]').click()`);
  await wait(300);
  await check("Matrix retained obsolete download readings",'!$("#lv-dl.on, #lv-now.on")');
  for(const theme of ["Dot Cobalt","Dot Sage","Dot Rose","Dot Sand","Dot Midnight","Lanes"]){
    await js(`document.querySelector('[data-to="${theme}"][data-lk=theme]').click()`);
    await wait(300);
    await check("Theme selection "+theme,`document.querySelector('[data-to="${theme}"][data-lk=theme]').ariaPressed==="true"`);
  }
  await visit("index.html");
  await check("Existing Lanes appearance replaced",'Styles.P.style==="Normal" && !$("#matrix-tools").offsetWidth');
  await js("localStorage.clear()");
}
async function typewriterTest(){
  await visit("index.html");
  for (const [style, font] of [["Classic","Courier New"],["Modern","Consolas"],["Compact","Lucida Console"]]){
    await js(`document.querySelector('[data-lk="font"][data-to="Typewriter ${style}"]').click()`);
    await wait(450);
    await check("Wrong typewriter "+style,`getComputedStyle(document.body).fontFamily.includes("${font}") && !$("#lk-sample").hidden && $("#lk-sample").textContent.includes("${font}") && JSON.parse(localStorage.getItem("lanes-style")).font==="Typewriter ${style}"`);
  }
  await visit("index.html");
  await check("Typewriter lost on reload",'getComputedStyle(document.body).fontFamily.includes("Lucida Console")');
  await js(`document.querySelector('[data-lk="font"][data-to="Own"]').click()`);
  await wait(450);
  await check("Font reset failed",'!document.documentElement.hasAttribute("data-font") && $("#lk-sample").hidden');
  await js('localStorage.removeItem("lanes-style")');
}
async function quickSearchTest(){
  const query=async q=>js(`$(".srch-in input").value=${JSON.stringify(q)};$(".srch-in input").dispatchEvent(new Event("input"));void 0`);
  const open=async()=>{
    await js('walk.data.quick_files=[{name:"Code notes.md",folder:"Documents",path:"Documents/Code notes.md",reveal:false}];window.requestQuickSearch();void 0');
    await query("code");await wait(420);
  };
  await visit("index.html");
  await check("Search started without a request",'!walk.calls.includes("quick_apps")&&!walk.calls.includes("quick_files")');
  await check("Default layout must be B",'$("[data-search-layout=filters]").ariaPressed==="true"');
  for(const layout of ["compact","preview","filters"]){
    await js(`shellGo("settings");openSection("Page layouts");$("[data-search-layout=${layout}]").click();void 0`);
    await visit("index.html");
    await size(1440,"dark");
    await open();
    await check(layout+" not restored",`$(".srch-box").dataset.layout==="${layout}"`);
    await check(layout+" lost apps or files",'$(".srch-list").innerText.includes("Visual Studio Code") && $(".srch-list").innerText.includes("Code notes.md")');
    await check(layout+" overflow",'$(".srch-box").scrollWidth<=$(".srch-box").clientWidth+1');
    if(layout==="preview")await check("Missing actions",'!!$(".qs-preview button")?.offsetWidth');
    await key("ArrowDown");
    await check("Keyboard selection",'$(".srch-in input").getAttribute("aria-activedescendant")==="srch-opt-1"');
    await key("Escape");
    await check("Escape leaked search",'!$(".srch-bg")');
  }
  await open();
  await js('$$(".qs-filters button")[1].click()');
  await check("App filter leaked other results",'$$(".srch-list button").length===1');
  await key("Enter");
  await check("App not launched",'walk.calls.includes("quick_launch")');
  await open();
  await js('walk.faults.quick_files=q=>q==="slow"?new Promise(r=>window.respondSlow=r):Promise.resolve([{name:"fresh.txt",path:"fresh.txt",folder:"Docs"}]);$$(".qs-filters button")[2].click()');
  await query("slow");await wait(280);await query("fresh");await wait(280);
  await js('respondSlow([{name:"stale.txt",path:"stale.txt"}]);delete walk.faults.quick_files;void 0');
  await check("Late response overwrote newer matches",'$(".srch-list").innerText.includes("fresh.txt")&&!$(".srch-list").innerText.includes("stale")');
  await js('$$(".qs-filters button")[5].click()');
  await query("Format JSON");await wait(280);
  await key("Enter");
  for(let i=0;i<75&&!await js('$("#kit-editor").open');i++)await wait(60);
  await check("Toolbox deep link failed",'$("#kit-editor").open && $("#kit-name").textContent==="Format JSON"');
  await js('localStorage.removeItem("lanes-search-layout");void 0');
}
async function toolboxTest(){
  async function load(){
    await visit("index.html");
    await size(1440,"dark");
    await js('shellGo("toolbox");void 0');
    for(let i=0;i<100&&!await js('!!$("#kit-list button")');i++)await wait(50);
    await check("Missing toolbox groups",'$$("#kit-groups button").length===12');
  }
  await load();
  for(const name of ["Format JSON","Resize image","Word count","CSV to JSON"]){
    await js(`$("#kit-search").value=${JSON.stringify(name)};$("#kit-search").dispatchEvent(new Event("input"));$("#kit-list [data-star]").click()`);
  }
  await load();
  await check("Category browser is not default",'$("#kit-controls").dataset.layout==="browser"');
  for(const layout of ["catalogue","workspace","browser"]){
    await js(`shellGo("settings");openSection("Page layouts");$("[data-kit-layout=${layout}]").click();void 0`);
    await load();
    await check("Toolbox setting or favourites lost "+layout,`$("#kit-controls").dataset.layout==="${layout}" && $$("#kit-stars [data-open]").length===4`);
    if(layout==="catalogue"){
      await check("Group previews hidden",'$("#kit-groups span").offsetWidth && !$("#kit-results").offsetWidth');
      await js('$("#kit-groups [data-group=Data]").click()');
      await check("Catalogue did not open Data",'$("#kit-list").offsetWidth && $$("#kit-list [data-open]").length===32');
      await js('$("#kit-back").click()');
    }
    if(layout==="workspace"){
      await js('$("#kit-stars [data-open]").click();$("#kit-input").value=JSON.stringify({mode:"Focus",active:true});$("#kit-run").click()');
      for(let i=0;i<80&&!await js('$("#kit-output").value.length>0');i++)await wait(50);
      await check("Workspace search and lists misaligned",'$("#kit-search").getBoundingClientRect().bottom<=$("#kit-pins").getBoundingClientRect().top && $("#kit-results").getBoundingClientRect().top<innerHeight');
      await check("Editor not beside list",'$("#kit-editor").getBoundingClientRect().left>=$("#kit-list").getBoundingClientRect().right');
    }
    await wait(220);
    await size(960,"light");
    await check("Narrow Toolbox overflow "+layout,'$("#kit-box").scrollWidth<=$("#kit-box").clientWidth+1');
    if(layout==="workspace"){
      await js('shellGo("settings");$("[data-kit-layout=browser]").click();shellGo("toolbox");void 0');
      await check("Layout switch lost work",'JSON.parse($("#kit-output").value).mode==="Focus"');
      await js('$("#kit-clear").click()');
    }
  }
  await check("Stale loading message",'!$("#kit-status").textContent');
  await check("Favourites lost on reload",'$$("#kit-stars [data-open]").map(b=>b.textContent).join("|")==="Format JSON|Resize image|Word count|CSV to JSON"');
  for(const [width,theme] of [[1440,"dark"],[960,"light"]]){
    await size(width,theme);
    await wait(300);
    await check("Toolbox overflow "+width,'["#kit-browser","#kit-box","#v-toolbox"].every(id=>$(id).scrollWidth<=$(id).clientWidth+1)');
  }
  await js('$("#kit-stars [data-open]").click();$("#kit-input").value=JSON.stringify({mode:"Gaming"});$("#kit-run").click()');
  for(let i=0;i<80&&!await js('$("#kit-output").value.length>0');i++)await wait(50);
  await check("Favourite failed to run",'JSON.parse($("#kit-output").value).mode==="Gaming"');
  await js('$("#kit-search").value="zzzzqq";$("#kit-search").dispatchEvent(new Event("input"))');
  await check("Search cleared output or stale results",'!$("#kit-list button") && !!$("#kit-output").value');
  await js('$("#kit-clear").click();$("#kit-search").value="Word count";$("#kit-search").dispatchEvent(new Event("input"));$("#kit-search").focus()');
  await key("Enter");
  await check("Enter failed to open first match",'$("#kit-name").textContent==="Word count"');
  await js('localStorage.removeItem("lanes-toolbox-favourites");localStorage.removeItem("lanes-toolbox-layout")');
}
async function vpnTest(){
  await visit("index.html");
  await size(960,"light");
  await check("VPN started on Home",'!window.LanesVPN && !walk.calls.includes("vpn_snapshot")');
  await js('openQuick();document.querySelector("#q-vpn").click()');
  for(let i=0;i<80 && !await js('!!document.querySelector("#vpn-panel[open]:not([aria-busy])")');i++)await wait(60);
  await check("No VPN quick panel",'!!document.querySelector("#vpn-panel[open]")');
  await check("Relay lookup was not opt-in",'!walk.calls.includes("vpn_relays")');
  await js('document.querySelector("#vpn-tabs [data-tab=all]").click()');
  await check("Missing country labels",'document.querySelectorAll("#vpn-list .vpn-row").length===249');
  await js('$("#vpn-query").value="Japan";$("#vpn-query").dispatchEvent(new Event("input"));$("#vpn-list [data-do=find]").click()');
  await js('$("#vpn-help [data-do=load]").click()');
  await wait(100);
  await check("Missing relay",'$("#vpn-list").innerText.includes("vpn123.opengw.net")');
  await js('$("#vpn-list [data-do=add]").click();$("#q-confirm").close("cancel")');
  await wait(100);
  await check("Decline changed profiles",'!walk.calls.includes("vpn_add")');
  await js('$("#vpn-list [data-do=add]").click();$("#q-confirm").close("ok")');
  await wait(100);
  await check("Add dialed automatically or did not run",'walk.calls.filter(n=>n==="vpn_add").length===1 && !walk.calls.includes("vpn_action")');
  await js('walk.data.vpn_snapshot.profiles=[{id:"a".repeat(64),name:"Example <strong>JP</strong>",scope:"user",status:"disconnected",connected:false,label:{country:"JP",city:"Tokyo",favorite:true}}];$("#vpn-panel [data-do=refresh]").click()');
  await wait(100);
  await js('$("#vpn-tabs [data-tab=star]").click()');
  await check("Saved profile escaped or filtered incorrectly",'!$("#vpn-list strong") && $("#vpn-list").innerText.includes("Tokyo")');
  await js('$("#vpn-current [data-do=connect]").click();$("#q-confirm").close("cancel")');
  await wait(100);
  await check("Cancel dialed VPN",'!walk.calls.includes("vpn_action")');
  await js('Object.assign(walk.data.vpn_snapshot.profiles[0],{connected:true,status:"connected"});$("#vpn-panel [data-do=refresh]").click()')
  await wait(100);
  await js('$("#vpn-current [data-do=retry]").click()');
  await check("Reconnect omits normal routing warning",'$("#q-confirm").innerText.includes("traffic may use your normal internet connection")');
  await js('$("#q-confirm").close("cancel")');
  await wait(100);
  await check("Cancel enabled retries",'!walk.calls.includes("vpn_action")');
  await js('$("#vpn-panel").close();$("#quick").close()');
}

async function workspaceTest(){
  await visit("index.html");
  await size(1920,"dark");
  await js('shellGo("overview");walk.calls.length=0;$("#h-alt .ws-all").click()');
  await check("Mode chooser incomplete",'$("#ws-dialog").open && $$("#ws-dialog [data-choice]").length===S.modes.length');
  await js('$$("#ws-dialog [data-choice]")[1].click()');
  await check("Preview activated a mode or lost focus",'Home.current===S.modes[1].name && !walk.calls.includes("activate") && document.activeElement===$("#h-alt .go")');
  await js('$("#h-alt .ws-detail").click()');
  await check("Wrong details", '$("#ws-dialog-title").textContent===Home.current');
  await key("Escape");
  await js('$("#ws-stats [data-reading=ram]").click()');
  await check("Memory chart selection failed",'$("#ws-stats [data-reading=ram]").ariaPressed==="true" && $("#ws-stats canvas").offsetHeight>0');
  await js('$("#ws-search").click()');
  await check("Header search did not open",'!!$(".srch-bg input")');
  await key("Escape");
  await js('$("#ws-memory button").click()');
  await check("Memory link did not navigate",'tab==="memory"');
  await js('shellGo("overview");void 0');
  await check("First launch needs Sidebar", 'frame.dataset.workspace==="sidebar"');
  await js('localStorage.setItem("lanes-ui-workspace","unknown");Look.L.pins=["Settings","Downloads"];Look.save();void 0');
  await visit("index.html");
  await check("Invalid layout needs Sidebar", 'frame.dataset.workspace==="sidebar"');
  for(const layout of ["dock","compact","sidebar"]){
    await js('shellGo("settings");openSection("Page layouts");void 0');
    await js(`document.querySelector("[data-workspace-choice=${layout}]").focus()`);
    await key("Enter");
    await check(layout+" keyboard selection", `frame.dataset.workspace==="${layout}" && $$('[data-workspace-choice][aria-pressed=true]').length===1`);
    await visit("index.html");
    await check(layout+" lost on reload", `frame.dataset.workspace==="${layout}" && $('[data-workspace-choice=${layout}]').getAttribute("aria-pressed")==="true"`);
    await check(layout+" changed pins", 'dockPicked().join(",")==="Settings,Downloads"');
    for(const [width,theme] of [[960,"dark"],[1440,"light"]]){
      await size(width,theme);
      await check(layout+" launcher hidden at "+width, '(()=>{const b=Workspace.launcher(),r=b.getBoundingClientRect();return r.width>0 && b.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))})()');
      await js("Workspace.launcher().click()");
      await check(layout+" tools unreachable",'frame.classList.contains("tools-on")');
      await js("toolsOpen(false);void 0");
      const root=layout==="dock"?"#dock":"#workspace-nav";
      await sweep("overview","",root,width===960,1,`document.querySelector("[data-workspace-choice=${layout}]").click()`);
    }
  }
  const reset='localStorage.removeItem("lanes-ui-look");localStorage.removeItem("lanes-ui-workspace");localStorage.removeItem("lanes-ui-classic-home")';
  await js(reset+';sessionStorage.setItem("upgrade","1")');
  await visit("index.html");
  await size(960,"dark");
  await check("Legacy Home or dock lost",'frame.dataset.workspace==="dock" && frame.classList.contains("classic-home") && !$("#ws-stats").offsetWidth && $("#h-alt .li").offsetWidth && $("#dock").offsetWidth');
  await check("Default dock truncated or reordered",'pins().join(",")==="Files,Apps,Convert,Downloads,Torrents,Phone,AI,Proxies,Search,Screenshots,Internet speed,Disk space"');
  await js(reset+';localStorage.setItem("lanes-ui-look",JSON.stringify({pins:["AI","Files"],dock:false}))');
  await visit("index.html");
  await check("Hidden dock or pins reset",'!Look.L.dock && !$("#dock").offsetWidth && pins().join(",")==="AI,Files"');
  await js('$("#classic-home").click();$("[data-workspace-choice=compact]").click()');
  await visit("index.html");
  await check("Explicit choices lost",'!frame.classList.contains("classic-home") && frame.dataset.workspace==="compact"');
  await js(reset+';sessionStorage.removeItem("upgrade")');
  await visit("index.html");
  await js('sessionStorage.setItem("upgrade","1")');
  await visit("index.html");
  await check("New user changed on second launch",'frame.dataset.workspace==="sidebar" && !frame.classList.contains("classic-home")');
  await js(reset+';sessionStorage.removeItem("upgrade")');
  await visit("index.html");
}

async function responseTest(){
  await visit('index.html');await size(1440,'light');
  await js(`Object.assign(walk.data,{vpn_site:true,quick_open:true,speed_start:"Demo",rec_start:"Demo",open_link:true,ai_switch:null});walk.data.ai_state.fixed=[];openQuick();document.querySelector("#q-vpn").click()`);
  await wait(350);
  const trigger=async(selector,test)=>{
    await js(`walk.calls.length=0;document.querySelector('${selector}').click();void 0`);await wait(130);
    await check("Control did not respond "+selector,test);
  };
  await trigger('[data-do=guide]','walk.calls.includes("vpn_site")');
  await js('$("#vpn-panel").close();$("#quick").close();shellGo("speed");void 0');await wait(200);
  for(const [key,test] of [["b",'walk.calls.includes("speed_start")'],["/",'!$("#sp-filter").hidden'],["c",'document.documentElement.style.getPropertyValue("--a")!==window.oldAccent'],["?",'$("#sp-dialog").open'],["s",'$("#sp-dialog").open']]){
    await js('window.oldAccent=document.documentElement.style.getPropertyValue("--a")');
    await trigger('[data-sp="'+key+'"]',test);
    if(key==='s')await trigger('#sp-dialog form button','!$("#sp-dialog").open');
    await js('$("#sp-dialog").close()');
  }
  await js('window.pickCount=0;$("#photo-file").onclick=e=>{e.preventDefault();window.pickCount++};void 0');await trigger("#own-photo","window.pickCount===1");
  await trigger('[data-native="ms-settings:personalization-lighting"]','walk.calls.includes("open_link")');
  await trigger('[data-rec=screen]','walk.calls.includes("rec_start")');
  for(const [cmd,test] of [['add','AI.work==="add"'],['lines','AI.work==="lines"'],['layout','!!document.querySelector(".pop")'],['forget','!!document.querySelector(".modal-bg,dialog[open]")'],['pc','!!document.querySelector(".pop")'],['busy','!!document.querySelector(".pop")'],['search','!!document.querySelector(".pop")']]){
    await visit("index.html");await js('walk.data.ai_state.fixed=[];shellGo("ai");void 0');await wait(250);
    let sel='#v-ai [data-'+(['pc','busy','search'].includes(cmd)?'may':'do')+'='+cmd+']';
    await trigger(sel,test);
  }
  await visit("onphone.html");await js('key="demo";window.fetch=async(url,o)=>{walk.calls.push(String(url));return new Response(JSON.stringify({pc:"Demo",rights:["sound","mode","jobs","modes"],modes:["Work","Play"],inbox:[],jobs:[],sound:{can:"play",volume:40}}))};show()');await wait(200);
  await js('window.pickCount=0;document.getElementById("files").onclick=e=>{e.preventDefault();window.pickCount++};void 0');await trigger("#send","window.pickCount===1");
  await trigger("#play","!!walk.calls.length");await js("window.confirm=()=>true;void 0");await trigger("#leave","!key");
}

async function hardwareReview(){
  await visit('index.html');
  const set = () => {
    const row={frames:10000,seconds:100,avg:100,low1:71,mode:'Gaming',t:1796071000,slow_s:0,
      pacing:{met:{"144":9700,"90":9900,"60":9950},long:3,p50:6,p95:6.5,p99:9.1}};
    Object.assign(walk.data,{hardware_summary:{},lanes_macros:{},device_lights:[],rgb_mode_profiles:{},
      history:{"Sample Game":[{...row,t:1796020000,mode:"Baseline",avg:94,low1:60},row],"Old title":[{...row,pacing:null}]}
    });
  };
  await js("("+set.toString()+")();void 0");
  for(const [width,theme] of [[960,"light"],[1440,"dark"]]){
    await size(width,theme);
    const bounds=async(label,sel)=>{await wait(200);await check(label+" unreachable or clipped at "+width,`(()=>{const el=document.querySelector("${sel}");return el?.offsetWidth>0 && el.getBoundingClientRect().right<=innerWidth+1 && el.getBoundingClientRect().left>=0})()`)};
    await js('shellGo("pc");openSection("Device controls");$("#hw-refresh").click();void 0');
    await bounds("hardware","#hw-refresh");
    await check("Unavailable writes enabled",'["hw-charge-rapid","hw-charge-cons","hw-gpu-apply","hw-fan-apply","hw-gpufan-apply"].every(k=>document.getElementById(k)?.disabled)');
    await js('shellGo("mouse");openSection("Buttons");$("#macro-new").click();$("#macro-add").click();$("#macro-wait").click();$("#rgb-refresh").click();void 0');
    await bounds("macro editor","#macro-add");await bounds("device selector","#rgb-mode-dev");
    await check("Missing device accepted",'$("#rgb-mode-save").disabled');
    await js('shellGo("smooth");void 0');
    await wait(240);
    await js('$("#hi-game").value="Sample Game";$("#hi-game").dispatchEvent(new Event("change"));void 0');
    await bounds("pacing","#pace-rate");
    await js('$("#pace-rate").value="144";$("#pace-rate").dispatchEvent(new Event("change"));void 0');
    await check("Target missed count incorrect",'$("#pace").innerText.includes("300")');
    await js('$("#hi-game").value="Old title";$("#hi-game").dispatchEvent(new Event("change"));void 0');
    await check("Old sessions fabricated metrics",'$("#pace-body").hidden && !$("#pace").hidden');
  }
}
async function peripheralTest(){
  await visit("index.html");
  await js(`
    walk.macros={};
    walk.fileRequests=0;
    $("#macro-file").addEventListener("click",e=>{e.preventDefault();walk.fileRequests++});
    $("#macro-import").click();
    walk.faults.lanes_macros=async(name,steps)=>{if(name)walk.macros[name]=steps;return walk.macros};
    walk.faults.device_lights=async()=>[{id:"lamp",name:"Keyboard"}];
    walk.faults.mouse_buttons=async(...args)=>{
      if(args.length)walk.undo=args;
      return {supported:true,device:"demo",buttons:[
        {label:"Left",cid:80,protected:true,remap:80,remap_label:"Left"},
        {label:"Back",cid:83,remappable:true,remap:84,remap_label:"Forward",undo:true},
        {label:"Forward",cid:84,remappable:true,remap:84,remap_label:"Forward"}
      ]};
    };
    $("#macro-name").value="Plan";$("#macro-add").click();$("#macro-wait").click();
    $("#rgb-refresh").click();$("#remap-read").click();
  `);
  await wait(100);
  await js('$("#macro-action").value="quick";$("#macro-add").click();$("#macro-save").click()');
  await wait(100);
  await check("Open macro file should request one picker",'walk.fileRequests===1');
  await check("Macro order", 'walk.macros.Plan?.map(s=>s.action||s.ms).join(",")==="show,100,quick"');
  await check("No automatic execution", '!walk.calls.includes("run_lanes_macro")');
  await check("Macro editor reset", '!window.lanesMacroDraft');
  await js(`
    walk.faults.preview_lanes_macro=async()=>({name:"Imported",steps:[{kind:"action",action:"quick"}]});
    const transfer=new DataTransfer();transfer.items.add(new File(["{}"],"test.json"));
    $("#macro-file").files=transfer.files;$("#macro-file").dispatchEvent(new Event("change"));
  `);
  await wait(100);
  await check("Import is an unsaved draft", 'window.lanesMacroDraft && !lanesCanRest() && $("#macro-name").value==="Imported" && !walk.macros.Imported && !walk.calls.includes("run_lanes_macro")');
  await check("Lighting discovery", '$("#rgb-mode-dev").options[1]?.value==="lamp" && $("#rgb-mode-save").disabled');
  await check("Protected controls", '$$("#remap-list select").length===2 && !$("#remap-list option[value=\\"80\\"]")');
  await js('$$("button",$("#remap-list")).find(b=>b.textContent==="Undo")?.click()');
  await wait(100);
  await check("Device and mapping required for undo", 'walk.undo?.[0]===83 && walk.undo[2]===true && walk.undo[3].device==="demo" && walk.undo[3].remap===84');
}
async function windowLayoutsTest(){
  const fallback='[data-layout-do="apply-main"]', refresh='[data-layout-do="refresh"]';
  await js(`(() => {
    const data=walk.data.layouts_state;
    data.screens.push({id:"dock",primary:false,area:[1920,0,3200,920]});
    data.windows=[{id:"original",app:"Editor",device:"main",box:[20,20,500,500]}];
    data.layouts=[{id:"saved",name:"Docked",mode:"",enabled:false,rules:[
      {window:"original",live:"original",app:"Editor",device:"dock",zone:"left"}
    ]}];
    walk.faults.layouts_apply=(...args)=>{walk.layoutApply=args;return "Used the main display for 1 window.";};
    return openUtility("windows");
  })()`);
  await check("Fallback hidden while docked",`!$(${quote(fallback)})`);
  await js(`walk.data.layouts_state.screens.pop();$(${quote(refresh)}).click()`);
  await focus(fallback);
  await key("Enter");
  await check("Keyboard fallback applies the saved layout",
    `walk.layoutApply?.[0]==="saved" && walk.layoutApply[1]===true && document.activeElement===$(${quote(fallback)})`);
  await check("Fallback announces its result",'$(".wl-feedback[role=status]").textContent.includes("main display")');
  await js(`
    walk.data.layouts_state.windows[0].id="replacement";
    walk.data.layouts_state.layouts[0].rules[0].live="replacement";
    $(${quote(refresh)}).click();
  `);
  await check("Fallback hidden for a replacement window",`!$(${quote(fallback)})`);
  await js('$("[data-layout-do=close]").click()');
}

async function run(){
  if (process.argv.includes("--peripherals")) return peripheralTest();
  if(process.argv.includes("--hardware-review"))return hardwareReview();
  if (process.argv.includes("--pacing")) return pacingTest();
  if (process.argv.includes("--responses")) return responseTest();
  if (process.argv.includes("--productivity")) return productivityTest();
  if (process.argv.includes("--home-extras")) return homeExtrasTest();
  if (process.argv.includes("--matrix")) return matrixTest();
  if (process.argv.includes("--quick-search")) return quickSearchTest();
  if (process.argv.includes("--toolbox")) return toolboxTest();
  if (process.argv.includes("--workspace")) return workspaceTest();
  if (process.argv.includes("--window-layouts")) return windowLayoutsTest();
  if (process.argv.includes("--vpn")) return vpnTest();
  if (process.argv.includes("--road")) return roadTest();
  await peripheralTest(); await responseTest(); await pacingTest(); await productivityTest(); await homeExtrasTest(); await matrixTest(); await typewriterTest(); await quickSearchTest(); await toolboxTest(); await workspaceTest(); await pagesOf169(); await regression();
  await roadTest(); await vpnTest(); await visit("index.html"); await windowLayoutsTest();
  for (const [width, theme] of [[960,"light"],[1440,"dark"]]) {
    await visit("index.html");
    await size(width,theme);
    await js('toolsOpen(false);walk.calls.length=0');
    await check("Quit unreachable at "+width, '(()=>{const b=$("#header-quit"), r=b.getBoundingClientRect();return b.innerText==="Quit" && r.right<=innerWidth && document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)===b})()');
    await js('$("#header-quit").click()');
    await check("Quit skipped confirmation", '!!$(".modal-bg [data-ok]") && !walk.calls.includes("quit")');
    await js('$(".modal-bg [data-x]").click()');
    await check("Quit cancelled incorrectly", '!$(".modal-bg") && !walk.calls.includes("quit")');
    await js('$("#header-quit").click();$(".modal-bg [data-ok]").click()');
    await check("Quit did not request exactly one clean exit", 'walk.calls.filter(n=>n==="quit").length===1 && !walk.calls.includes("hide")');
  }
  await visit("index.html");
  if (process.argv.includes("--quick")) return;
  await endurance();
  const routes=await pages();
  console.log(routes.length,"pages and sections");
  await layout(routes);
  for(const keyboard of [false,true]) for(const count of [1,2]) {
    await js("localStorage.clear()");await visit("index.html");
    await js("walk.curve()");
    await size(1600,keyboard?"dark":"light");
    for(const [v,sec] of routes) await sweep(v,sec,".view.on",keyboard,count);
    for(const [v,layout] of [["ai","words"],["ai","diary"],["proxies","columns"],["proxies","route"]])
      await sweep(v,"",".view.on",keyboard,count,'Layouts.set("'+(v==="ai"?"ai":"px")+'","'+layout+'")');
    await js('shellGo("overview")');
    await sweep("overview","","header",keyboard,count);
    await sweep("overview","","#dock",keyboard,count);
    await sweep("overview","","#tools",keyboard,count,"toolsOpen(true)");
    await sweep("overview","","#tools",keyboard,count,"toolsOpen(true,true)");
    for(let i=0;i<3;i++) await sweep("overview","","#look",keyboard,count,'Look.open(true);$$("#look [data-t]")['+i+']?.click()');
    await visit("onphone.html");
    await sweep("","","body",keyboard,count);
    await js('key="demo";window.fetch=async()=>new Response(JSON.stringify({pc:"Demo",rights:["sound","mode","jobs","modes"],modes:["Work","Play"],inbox:[],jobs:[],sound:{can:"play",volume:40}})); show()');
    await sweep("","","body",keyboard,count);
    console.log(keyboard?"keyboard":"mouse",count,stats.actions,"actions so far");
  }
  console.log(stats);
  if(quiet.size) console.log("Review for no response:",quiet.size,[...quiet].join(", ").replace(/\s+/g," "));
}

const watchdog = setTimeout(async()=>{ console.error("Walk exceeded time budget"); await close(); process.exit(1); },walkBudget+10000);
try {
  await launch();
  await run();
} catch(e) { fail(e.stack || String(e)); }
finally {
  await close();
  clearTimeout(watchdog);
}
for (const e of errors) fail(e);
console.log("Walk", Math.round((Date.now()-start)/1000)+"s",problems.size+" findings");
if (problems.size) console.log([...problems].slice(0,12).join("\n"));
process.exit(problems.size ? 1 : 0);
