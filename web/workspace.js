/* Global navigation is independent of the per-page layouts and Look's mode picker. */
window.Workspace = (() => {
  "use strict";
  const nav = $("#workspace-nav"), logo = $("#logo"), key = "lanes-ui-workspace";
  const choices = $$("[data-workspace-choice]");
  const groups = [
    ["", ["Home", "Modes", "This PC"]],
    ["Workspace", ["Toolbox", "Downloads", "Files", "Apps", "Queue"]],
    ["System", ["Optimizer","Mouse","Display","Clean up"]],
    ["Network", ["VPN", "Proxies"]]
  ];
  const extra = {Home:"home", VPN:"shield", "All tools":"plus", Backups:"folder", "File locks":"lock"};
  const sidebarExtras = {
    quick:["Network","Internet speed","Torrents"],
    status:["System","Backups","File locks"],
    pins:["Workspace","Phone","AI"]
  };
  function launchExtra(name) {
    if(name==="Edit pins")return HomePrefs.edit();
    if(name==="Backups"||name==="File locks"){
      toolsOpen(false);
      Look.open(false);
      if(name==="Backups")return fxPower();
      if(typeof api?.power_lockers!=="function")return toast("File checks are unavailable.");
      return fxLocks();
    }
    return runTool(name);
  }
  function item(name) {
    const symbol = extra[name] || ALL.find(t=>t[0]===name)[1];
    return `<button type="button" data-ws="${name}" title="${name}" aria-label="${name}">${icon(symbol)}<span>${name}</span></button>`;
  }
  function launcher(){
    return frame.dataset.workspace==="dock" ? (dock.offsetWidth ? $("[data-all]",dock) : $("#tools-open")) : $('[data-ws="All tools"]',nav);
  }
  function mark(name) {
    const all = frame.classList.contains("tools-on");
    for(const b of $$("[data-ws]",nav)){
      const tool = b.dataset.ws;
      if(tool==="All tools") b.setAttribute("aria-expanded",String(all));
      if(!all && tool===name) b.setAttribute("aria-current","page");
      else b.removeAttribute("aria-current");
    }
  }
  function apply(value, save=false) {
    const layout = choices.some(b=>b.dataset.workspaceChoice===value) ? value : "sidebar";
    frame.dataset.workspace=layout;
    $(".head-l").prepend(logo);
    nav.replaceChildren();
    if(layout==="compact") $("main>header").after(nav);
    else $("main").before(nav);
    if(layout==="dock" && save && !Look.L.dock){
      Look.L.dock=true;
      Look.save();
      Look.apply();
    }
    if(layout==="sidebar"){
      nav.innerHTML = '<div class="ws-group">'+groups.map(([title,names])=>{
        const buttons=names.map(item).join("");
        return title ? `<details open><summary>${title}</summary>${buttons}</details>` : buttons;
      }).join("")+'</div><div class="ws-end">'+item("All tools")+item("Settings")+'</div>';
      nav.prepend(logo);
      if(window.HomePrefs)sidebarItems();
    } else if(layout==="compact"){
      nav.innerHTML=["Home","Modes","Toolbox","Downloads","This PC","All tools","Settings"].map(item).join("");
    }
    for(const b of choices)b.setAttribute("aria-pressed",String(layout===b.dataset.workspaceChoice));
    if(save)try { localStorage.setItem(key,layout); } catch { toast("This layout will last until Lanes closes."); }
    dockMark();
    if(save)window.dispatchEvent(new Event("resize"));
    Home.layout();
    readings();
  }
  nav.addEventListener("click",e=>{
    const name=e.target.closest("[data-ws]")?.dataset.ws;
    if(!name)return;
    if(name==="All tools")return toolsOpen();
    if(name==="VPN"){ toolsOpen(false); Look.open(false); return window.openLanesVPN(); }
    launchExtra(name);
  });
  for(const b of choices)b.onclick=()=>apply(b.dataset.workspaceChoice,true);

  const railSize=matchMedia("(max-width:1100px)");
  const expandRail=()=>{ if(railSize.matches)for(const section of $$("details",nav))section.open=true; };
  railSize.addEventListener("change",expandRail);
  const vpn=document.createElement("button");
  vpn.innerHTML=icon("shield")+"<span><b>VPN</b><small>Manage</small></span>";
  vpn.id="ws-vpn";
  vpn.onclick=()=>window.openLanesVPN();
  $("#dash-bluetooth").after(vpn);
  const say=(e,t)=>{if(e.textContent!==t)e.textContent=t;};
  const heading=(title,action)=>`<div class="ws-heading"><h2>${title}</h2>${action?`<button>${action} ${icon("chev")}</button>`:'<small>Recent readings</small>'}</div>`;
  $("#top-l").insertAdjacentHTML("beforebegin",`<span id="ws-place">Home</span><button id="ws-search">${icon("search")}<span>Search apps, files and tools</span><kbd>Ctrl K</kbd></button>`);
  $("#ws-search").onclick=()=>$("#srch-btn").click();
  $("#header-quit").insertAdjacentHTML("afterbegin",icon("power"));
  $("#h-ctl").insertAdjacentHTML("afterbegin",heading("Quick controls","All controls"));
  $("#h-ctl .ws-heading button").onclick=()=>window.openQuick();
  const meters=[["cpu","CPU"],["gpu","GPU"],["ram","Memory"]];
  $("#h").insertAdjacentHTML("beforeend",`
    <section id="ws-stats">${heading("Performance")}
      <div class="ws-metrics">${meters.map(([id,n])=>`<button data-reading="${id}"><span>${n}</span><b>—</b><small></small></button>`).join("")}</div>
      <canvas width="1000" height="180" aria-hidden="true"></canvas>
      <div class="ws-axis"><span>Earlier</span><span>Now</span></div>
    </section>
    <section id="ws-memory">${heading("Memory by app","View all")}<div class="ws-app">Reading memory…</div></section>
    <div id="ws-links">
      <nav id="home-extras" aria-label="Home extras"></nav>
      <div class="ws-running"><span id="ws-power"></span><span id="ws-engine"></span></div>
    </div>`);
  $("#ws-memory button").onclick=()=>showHogs("all");
  const shortcuts = document.createElement("nav");
  shortcuts.id = "matrix-tools";
  shortcuts.setAttribute("aria-label","Home shortcuts");
  for(const name of ["Archives","Clipboard history","Window layouts","Image viewer","Downloads","Toolbox"]){
    const item=ALL.find(t=>t[0]===name);
    if(!item) continue;
    const button=document.createElement("button");
    button.type="button";
    button.innerHTML=icon(item[1])+"<span>"+esc(name)+"</span>";
    button.onclick=()=>runTool(name);
    shortcuts.append(button);
  }
  $("#ws-links").before(shortcuts);
  const strip=$("#home-extras");
  function sidebarItems(){
    if(frame.dataset.workspace!=="sidebar")return;
    for(const old of $$("[data-home-extra]",nav))old.remove();
    const [title,...names]=sidebarExtras[HomePrefs.mode()];
    const group=$$("details",nav).find(section=>$("summary",section).textContent===title);
    for(const name of names){
      group.insertAdjacentHTML("beforeend",item(name));
      group.lastElementChild.dataset.homeExtra="";
      if(name==="AI"){
        const b=group.lastElementChild;
        $("span",b).textContent=b.title="Local AI";
        b.setAttribute("aria-label",b.title);
      }
    }
  }
  function statusText(){
    if(strip.dataset.mode!=="status")return;
    HomeStatus.read().forEach((text,i)=>{
      const button=strip.children[i];
      say($("span",button),text);
      const label=button.dataset.action+" · "+text;
      if(button.title!==label){
        button.title=label;
        button.setAttribute("aria-label",label);
      }
    });
  }
  function setupExtras(){
    sidebarItems();
    dockMark();
    const mode=strip.dataset.mode=HomePrefs.mode();
    const entries=mode==="quick"
      ? [["Read screen text","crop"],["File locks","lock"],["Text shortcuts","code"],["Backups","folder"]]
      : mode==="status"
        ? [["Downloads","download"],["Backups","clock"],["Temperatures","thermo"],["Display","monitor"]]
        : [...HomePrefs.pins().map(name=>[name,ALL.find(t=>t[0]===name)[1]]),["Edit pins","sliders"]];
    strip.replaceChildren();
    for(const [name,symbol] of entries){
      const b=document.createElement("button");
      b.type="button";
      b.dataset.action=b.title=name;
      b.setAttribute("aria-label",name);
      b.innerHTML=icon(symbol)+"<span>"+esc(name)+"</span>";
      b.onclick=()=>launchExtra(name);
      strip.append(b);
    }
    if(mode==="status")statusText();
    readings();
  }
  window.addEventListener("DOMContentLoaded",setupExtras,{once:true});
  window.addEventListener("home-prefs-change",setupExtras);
  const dialog=document.createElement("dialog");
  dialog.id="ws-dialog";
  dialog.setAttribute("aria-labelledby","ws-dialog-title");
  document.body.append(dialog);
  function panel(picker,modes,current){
    const selected=modes.find(m=>m.name===current);
    const rows=S.optimized?.head?.profile===current && S.optimized.head.live ? S.optimized.rows||[] : [];
    const title=picker?"All modes":current;
    dialog.innerHTML=`<div class="ws-heading"><h2 id="ws-dialog-title">${esc(title)}</h2><button class="btn ghost" aria-label="Close">${icon("x")}</button></div>`+
      (picker?`<p>Choose a mode to review before turning it on.</p><div class="ws-picks">${modes.map((m,i)=>`<button class="btn" data-choice="${i}">${icon(m.icon)}${esc(m.name)}</button>`).join("")}</div>`:
      `<p>${esc(selected?.desc||"Custom mode")}</p>`+
      (rows.length?rows.map(r=>`<div class="ws-change"><b>${esc(r.app)}</b> · ${esc(r.change)}<span>${esc(r.before)} → ${esc(r.after)}</span></div>`).join(""):S.armed===current?"<p>No changes reported yet.</p>":""));
    dialog.onclick=e=>{
      const b=e.target.closest("button");
      if(!b)return;
      dialog.close();
      if(b.dataset.choice!=null){
        Home.selectMode(modes[Number(b.dataset.choice)].name);
        $("#h-alt .go").focus({preventScroll:true});
      }
    };
    dialog.showModal();
  }
  function mode(m,modes){
    const armed=S.armed===m.name, live=!!(armed&&S.live&&S.running);
    const status=$("#ws-status");
    say(status,live?"Mode active":armed?(S.running?(m.auto?"Waiting for a game":"Starting mode"):"Lanes paused"):S.armed?`Preview · ${S.armed} ${S.live?"active":"selected"}`:"No active mode");
    status.classList.toggle("live",live);
    $("#h-alt h2").classList.toggle("long",m.name.length>15);
    say($("#h-alt .ws-detail"),live?"View changes":"Mode details");
    const names=modes.map(x=>x.name);
    const first=Look.L.used?names:["Gaming","Code","Focus","Battery Saver","Music"];
    const fromRow=$("#h-alt .li").contains(document.activeElement);
    const pins=[...new Set([...(fromRow?[m.name]:[]),...first,...names])].filter(n=>(fromRow||n!==m.name)&&names.includes(n)).slice(0,4);
    $$("#h-alt .row-tile").forEach(b=>{
      const rank=pins.indexOf(b.dataset.name)+1;
      b.classList.toggle("ws-pin",rank>0);
      b.dataset.rank=rank;
      b.style.order=rank;
      b.title=b.dataset.name;
    });
    paint();
  }
  function paint(dt=0){
    if(frame.classList.contains("classic-home"))return;
    const alt=$("#h-alt");
    if(!alt.firstChild)return;
    let art=$(".ws-road",alt);
    const on=Look.mood()==="Road lights";
    if(!art&&on){
      const paths=[];
      for(let j=0;j<55;j++){
        const f=j/54;
        const d=`M${50+500*f} 400 C ${230+300*f} ${105+230*f} ${600+220*f} ${260+120*f} ${525+164*f} ${152+58*f} S ${507+45*f} ${54+15*f} 860 ${-15+58*f}`;
        const stroke=j%12===0?"#def3ff":j<19?"#92baff":j<38?"#5177ff":"#b29cff";
        paths.push(`<path d="${d}" stroke="${stroke}" opacity="${j%6===0?.94:.14+.24*Math.sin(j)**2}" stroke-width="${j%12===0?2.4:j%3===0?1.6:.8}"/>`);
      }
      alt.insertAdjacentHTML("afterbegin",`<svg class="ws-road" viewBox="0 0 800 340" preserveAspectRatio="none" fill="none" aria-hidden="true">${paths.join("")}</svg>`);
      art=$(".ws-road",alt);
    }
    if(!art)return;
    if(art.style.display!==(on?"":"none"))art.style.display=on?"":"none";
    // Composite the static artwork only during the existing motion window.
    if(dt>0&&on){
      paint.phase=((paint.phase||0)+dt*1.3)%(2*Math.PI);
      art.style.opacity=String(.88+.12*Math.sin(paint.phase));
    }else if(!dt)art.style.removeProperty("opacity");
  }
  let metric="cpu", lastRead=-Infinity, pending=false;
  const stats=$("#ws-stats"), memory=$("#ws-memory");
  for(const b of $$("[data-reading]",stats))b.onclick=()=>{metric=b.dataset.reading;readings();};
  $("canvas",stats).addEventListener("contextrestored",()=>{chart.key=null;readings();});
  // Reuse the existing Home refresh. Only query the process list while this panel is visible.
  async function memoryRows(){
    if(pending||performance.now()-lastRead<15000||!memory.offsetWidth||!window.pywebview?.api)return;
    pending=true;
    lastRead=performance.now();
    try{
      const result=typeof api.home_memory==="function"?{apps:await api.home_memory()}:await api.apps();
      if(document.hidden||tab!=="overview"||!memory.offsetWidth){lastRead=-Infinity;return;}
      const rows=[...(result.apps||[]),...(result.system||[])].filter(r=>Number.isFinite(r.ram)&&r.ram>0).sort((a,b)=>b.ram-a.ram).slice(0,5);
      const html=rows.map(r=>{
        const name=r.label||r.name||r.key||"Application";
        return `<div class="ws-app">${icon(r.kind==="window"?"apps":"layers")}<span>${esc(name)}</span>${r.n>1?`<small>${Number(r.n)} processes</small>`:""}<b>${fmtMB(r.ram*1024)}</b></div>`;
      }).join("");
      showMemory(html||'<div class="ws-app">No memory readings available</div>');
    }catch{
      showMemory('<div class="ws-app">Memory readings unavailable</div>');
    }finally{pending=false;}
  }
  function showMemory(html){
    if(showMemory.html===html)return;
    $$(".ws-app",memory).forEach(e=>e.remove());
    memory.insertAdjacentHTML("beforeend",html);
    showMemory.html=html;
  }
  function chart(value){
    const canvas=$("canvas",stats),ctx=canvas.getContext("2d");
    if(!ctx)return;
    // History advances in place even when the newest sample is unchanged.
    const pts=Number.isFinite(value)?HIST[metric]:null;
    const css=getComputedStyle(canvas),grid=css.getPropertyValue("--line-strong"),ink=css.color;
    const key=JSON.stringify([metric,grid,ink,pts]);
    if(chart.key===key)return;
    ctx.clearRect(0,0,1000,180);
    ctx.strokeStyle=grid;
    ctx.setLineDash([4,6]);
    for(let y=6;y<=174;y+=42){ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(990,y);ctx.stroke();}
    ctx.setLineDash([]);
    if(!pts){chart.key=key;return;}
    const path=new Path2D();
    let y=174;
    pts.forEach((v,i)=>{
      y=174-Math.min(100,Math.max(0,v))*1.68;
      path.lineTo(990-(pts.length-1-i)*990/(HMAX-1),y);
    });
    ctx.strokeStyle=ink;ctx.lineWidth=2.5;ctx.stroke(path);ctx.lineWidth=1;
    path.lineTo(990,174);path.lineTo(990-(pts.length-1)*990/(HMAX-1),174);
    ctx.fillStyle=ink;ctx.globalAlpha=.14;ctx.fill(path);ctx.globalAlpha=1;
    ctx.beginPath();ctx.arc(990,y,5,0,Math.PI*2);ctx.fill();
    chart.key=key;
  }
  function readings(){
    if(document.hidden||tab!=="overview"||!S?.kpi||!frame.matches(".row:not(.look-on):not(.classic-home)"))return;
    if(strip.dataset.mode==="status"&&strip.offsetWidth)HomeStatus.refresh().then(statusText);
    say($("#ws-engine"),$("#engine-status").textContent);
    const battery=NOW?.battery;
    say($("#ws-power"),battery&&Look.L.top?`${battery.pct}% · ${battery.plugged?"Plugged in":"On battery"}`:"");
    if(!Look.L.read)return;
    const k=S.kpi, values={cpu:k.cpu,gpu:k.gpu?.load,ram:k.ram};
    const hint={cpu:k.threads?k.threads+" threads":"",gpu:Number.isFinite(k.gpu?.temp)?k.gpu.temp+" °C":"",ram:k.ram_total&&Number.isFinite(k.ram_free)?(k.ram_total-k.ram_free).toFixed(1)+" of "+Math.round(k.ram_total)+" GB":""};
    for(const [id] of meters){
      const box=$('[data-reading="'+id+'"]',stats), value=values[id];
      const pressed=String(id===metric);
      if(box.getAttribute("aria-pressed")!==pressed)box.setAttribute("aria-pressed",pressed);
      say($("b",box),Number.isFinite(value)?Math.round(value)+"%":"—");
      say($("small",box),hint[id]);
    }
    chart(values[metric]);
    memoryRows();
  }
  function place(){
    const target=frame.matches(".row:not(.look-on):not(.classic-home)")?$("#ws-links"):$(".head-r");
    if($("#top-r").parentNode!==target)target.prepend($("#top-r"));
  }
  const classic=$("#classic-home"), classicKey="lanes-ui-classic-home";
  let started=false, savedClassic, legacyLook;
  function start(prior){
    if(started)return;
    started=true;
    // Migrate once. An automatic choice must never re-enable a hidden dock.
    const upgrade=initial===null && (prior ?? legacyLook);
    classic.checked=savedClassic==="1" || (savedClassic===null && !!upgrade);
    frame.classList.toggle("classic-home",classic.checked);
    if(upgrade)apply("dock");
    try{
      if(initial===null)localStorage.setItem(key,frame.dataset.workspace);
      if(savedClassic===null)localStorage.setItem(classicKey,classic.checked?"1":"0");
    }catch{}
  }
  classic.onchange=()=>{
    frame.classList.toggle("classic-home",classic.checked);
    try{localStorage.setItem(classicKey,classic.checked?"1":"0");}catch{toast("This choice will last until Lanes closes.");}
    Home.layout();
    Look.restartRoad();
  };
  const kitKey="lanes-toolbox-layout", kitButtons=$$("[data-kit-layout]");
  function toolboxLayout(name,save=false){
    const layout=kitButtons.some(b=>b.dataset.kitLayout===name)?name:"browser";
    $("#kit-controls").dataset.layout=layout;
    for(const b of kitButtons)b.setAttribute("aria-pressed",String(b.dataset.kitLayout===layout));
    if(save){
      try{localStorage.setItem(kitKey,layout);}catch{toast("This choice will last until Lanes closes.");}
      $("#kit-controls").dispatchEvent(new Event("layoutchange"));
    }
  }
  let savedKit;
  try{savedKit=localStorage.getItem(kitKey);}catch{}
  toolboxLayout(savedKit);
  for(const b of kitButtons)b.onclick=()=>toolboxLayout(b.dataset.kitLayout,true);
  const qsKey="lanes-search-layout", searchButtons=$$("[data-search-layout]");
  function searchLayout(name){
    const picked=searchButtons.some(b=>b.dataset.searchLayout===name)?name:"filters";
    for(const b of searchButtons)b.setAttribute("aria-pressed",String(b.dataset.searchLayout===picked));
  }
  let savedSearch;
  try{savedSearch=localStorage.getItem(qsKey);}catch{}
  searchLayout(savedSearch);
  for(const b of searchButtons)b.onclick=()=>{
    searchLayout(b.dataset.searchLayout);
    try{localStorage.setItem(qsKey,b.dataset.searchLayout);}catch{toast("This choice will last until Lanes closes.");}
  };
  $("#qs-global").onchange=async e=>{
    const box=e.target,enabled=box.checked;
    box.disabled=true;
    try{S.quick_bound=box.checked=await call("quick_hotkey",enabled);}
    catch{box.checked=!enabled;}
    finally{box.disabled=false;}
  };
  const archiveKey="lanes-archive-layout", archiveButtons=$$("[data-archive-layout]");
  function archiveLayout(name){
    const selected=archiveButtons.some(b=>b.dataset.archiveLayout===name)?name:"review";
    for(const b of archiveButtons)b.setAttribute("aria-pressed",String(b.dataset.archiveLayout===selected));
  }
  let savedArchive;
  try{savedArchive=localStorage.getItem(archiveKey);}catch{}
  archiveLayout(savedArchive);
  for(const b of archiveButtons)b.onclick=()=>{
    try{localStorage.setItem(archiveKey,b.dataset.archiveLayout);archiveLayout(b.dataset.archiveLayout);}
    catch{toast("Could not save this layout.");}
  };
  let initial;
  try{initial=localStorage.getItem(key);savedClassic=localStorage.getItem(classicKey);legacyLook=localStorage.getItem("lanes-ui-look")!==null;}catch{}
  apply(initial);
  place();
  mark("Home");
  if(S?.modes?.length){
    const current=S.modes.find(m=>m.name===Home.current);
    if(current)mode(current,S.modes);
  }
  return {start,launcher,mark,readings,mode,panel,paint,place};
})();

const utilities={
  clips:["Clipboard history","clips","openClips","list",[["list","Quick list"],["gallery","Card gallery"],["reading","Reading pane"]]],
  windows:["Window layouts","window_layouts","openLayouts","editor",[["saved","Saved layouts"],["editor","Visual editor"],["rules","Mode rules"]]],
  viewer:["Image viewer","image_viewer","openImageViewer","filmstrip",[["focus","Focus"],["filmstrip","Filmstrip"],["inspect","Inspect"]]]
};
const utilityLoads=new Map();
async function openUtility(id, path){
  const [,file,entry]=utilities[id];
  try{
    if(id==="viewer"&&!path){
      path=await call("viewer_pick");
      if(!path)return;
    }
    if(!window[entry]){
      if(!utilityLoads.has(id))utilityLoads.set(id,new Promise((resolve,reject)=>{
        const script=document.createElement("script");
        script.src=file+".js";
        script.onload=()=>window[entry]?resolve():reject(new Error("Tool unavailable."));
        script.onerror=()=>{script.remove();reject(new Error("Could not open "+utilities[id][0]+"."));};
        document.head.append(script);
      }));
      await utilityLoads.get(id);
    }
    await window[entry](path);
  }catch(error){
    utilityLoads.delete(id);
    toast(error.message||"Unable to open this tool.");
  }
}
for(const [id,[title,,,fallback,choices]] of Object.entries(utilities)){
  const key="lanes-"+id+"-layout";
  let value;
  try{value=localStorage.getItem(key);}catch{}
  if(!choices.some(([k])=>k===value))value=fallback;
  const field=document.createElement("fieldset");
  field.className="utility-choices";
  field.innerHTML=`<legend>${title}</legend>`+choices.map(([k,label],i)=>
    `<button type="button" data-choice="${k}" aria-pressed="${value===k}"><b>${"ABC"[i]} · ${label}</b>${k===fallback?"<small>Default</small>":""}</button>`).join("");
  field.onclick=e=>{
    const button=e.target.closest("button");
    if(!button)return;
    try{localStorage.setItem(key,button.dataset.choice);}
    catch{toast("Could not save the layout.");return;}
    for(const b of field.querySelectorAll("button"))b.setAttribute("aria-pressed",String(b===button));
  };
  $("#utility-layouts").append(field);
}
