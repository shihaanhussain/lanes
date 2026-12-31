/* Saved navigation only. Never record inputs, file paths, commands or mode changes. */
window.Worksets = (() => {
  "use strict";
  const key = "lanes-worksets-v1", last = "lanes-worksets-undo-v2";
  const pages = Object.entries(TAB_NAMES).filter(([id])=>document.getElementById("v-"+id));
  const known = new Set(pages.map(([id])=>id));
  const examples = [
    {name:"Download review", steps:["downloads","files","clean"]},
    {name:"Stream setup", steps:["monitors","record","focus"]},
    {name:"Game check", steps:["mouse","vibrance","smooth","modes"]}
  ];
  let sets=examples, raw=null, blocked=false, active=null, recent=[], history=[], cursor=-1, moving=false;
  function valid(list){
    return Array.isArray(list) && list.length<=20 && new Set(list.map(s=>s.name.toLowerCase())).size===list.length &&
      list.every(s=>typeof s.name==="string" && s.name.trim() && s.name.length<=36 &&
        Array.isArray(s.steps) && s.steps.length>=2 && s.steps.length<=8 &&
        new Set(s.steps).size===s.steps.length && s.steps.every(id=>known.has(id)));
  }
  try {
    raw=localStorage.getItem(key);
    if(raw!==null){
      if(raw.length>32000 || !valid(JSON.parse(raw))) throw Error();
      sets=JSON.parse(raw);
    }
  } catch { blocked=true; }
  const launch=document.createElement("button");
  launch.id="worksets-open";
  launch.className="hbtn";
  launch.type="button";
  launch.title="Worksets (Ctrl+Shift+K)";
  launch.setAttribute("aria-label",launch.title);
  launch.innerHTML=icon("layers")+"<span>Worksets</span>";
  $("#header-quit").before(launch);
  const bar=document.createElement("nav");
  bar.id="workset-bar";
  bar.hidden=true;
  bar.setAttribute("aria-label","Current workset");
  $("main>header").after(bar);
  const dlg=document.createElement("dialog");
  dlg.id="worksets";
  dlg.className="modal";
  dlg.setAttribute("aria-labelledby","workset-title");
  dlg.innerHTML=`<div class="card-head"><h2 id="workset-title">Worksets</h2><div class="spacer"></div><button class="btn ghost" data-close>Close</button></div>
    <p>Group the tools you use together. Press Alt+1 through Alt+8 to jump between them.</p>
    <div id="workset-list"></div>
    <form><label>Workset name<input class="field" maxlength="36" required placeholder="Weekend project"></label>
    <div class="acts"><button type="button" class="btn ghost" data-recent>Use recent pages</button><button type="button" class="btn ghost" data-clear>Clear draft</button></div>
    <div id="workset-grid"></div><output aria-live="polite"></output>
    <div class="acts"><button type="button" class="btn ghost" data-undo>Undo last change</button><button class="btn primary" type="submit">Save workset</button></div></form>
    <p role="status"></p>`;
  document.body.append(dlg);
  const q=s=>dlg.querySelector(s), input=q("input"), msg=q("[role=status]");
  let steps=[], editing=null;
  const draftKey=key+"-draft", activeKey=key+"-active";
  function changed(){
    return input.value!==(editing?.name||"") || steps.join()!==(editing?.steps||[]).join();
  }
  function persist(){
    if(blocked)return;
    try{
      if(!changed())localStorage.removeItem(draftKey);
      else localStorage.setItem(draftKey,JSON.stringify({base:raw,name:input.value,steps,editing:editing?.name}));
    }catch{msg.textContent="Draft could not be saved. Keep this window open and check local storage.";}
  }
  function guard(fn){
    if(!changed())return fn();
    msg.textContent="Save your draft or choose Clear draft before changing another workset.";
    input.focus();
  }
  input.oninput=persist;
  function button(parent,text,fn,label=text){
    const b=document.createElement("button");
    b.type="button"; b.className="btn ghost"; b.textContent=text;
    b.title=label; b.setAttribute("aria-label",label); b.onclick=fn;
    parent.append(b); return b;
  }
  function mark(){
    for(const b of bar.querySelectorAll("[data-step]")){
      if(b.dataset.step===tab)b.setAttribute("aria-current","page");
      else b.removeAttribute("aria-current");
    }
  }
  function show(set){
    active=set;
    if(!blocked)try{
      if(set)localStorage.setItem(activeKey,set.name);
      else localStorage.removeItem(activeKey);
    }catch{}
    bar.replaceChildren();
    bar.hidden=!active;
    if(set){
      button(bar,set.name,open,"Manage "+set.name);
      set.steps.forEach((id,i)=>{
        const b=button(bar,(i+1)+"  "+TAB_NAMES[id],()=>shellGo(id),TAB_NAMES[id]+" (Alt+"+(i+1)+")");
        b.dataset.step=id;
      });
      button(bar,"×",()=>{show(null);launch.focus();},"Close workset");
      mark();
    }
    window.dispatchEvent(new Event("resize"));
  }
  function start(set){
    dlg.close(); toolsOpen(false); Look.open(false);
    show(set); shellGo(set.steps[0]); mark();
    bar.querySelector("[data-step]")?.focus();
  }
  function select(next,save=true){
    steps=next.slice();
    if(save)persist();
    for(const b of q("#workset-grid").children){
      const i=steps.indexOf(b.dataset.page);
      b.setAttribute("aria-pressed",String(i>=0));
      b.textContent=(i>=0?(i+1)+" · ":"")+TAB_NAMES[b.dataset.page];
    }
    q("output").textContent=steps.length?steps.map(id=>TAB_NAMES[id]).join("  →  "):"Choose 2–8 pages in order.";
  }
  for(const [id,title] of pages){
    button(q("#workset-grid"),title,()=>{
      if(!steps.includes(id)&&steps.length===8){msg.textContent="Remove a page before adding another.";return;}
      select(steps.includes(id)?steps.filter(s=>s!==id):[...steps,id]);
    }).dataset.page=id;
  }
  function edit(s){
    editing=s; input.value=s?.name||""; select(s?.steps||[]);
    q("button[type=submit]").textContent=s?"Update workset":"Save workset";
    if(s)input.focus();
  }
  function write(next,undo=false){
    try{
      if(blocked || !valid(next) || localStorage.getItem(key)!==raw)throw Error();
      const before=sets;
      const text=JSON.stringify(next);
      localStorage.setItem(key,text);
      sets=next;raw=text;
      try{if(undo)localStorage.removeItem(last);else localStorage.setItem(last,JSON.stringify({before,after:text}));}catch{}
    }catch{msg.textContent="Could not save. Reopen Lanes and check local storage. Your current worksets are unchanged.";return;}
    if(active)show(sets.find(s=>s.name===active.name)||null);
    draw(); edit(null);
    msg.textContent=undo?"Change undone.":"Saved on this PC.";
  }
  function draw(){
    const list=q("#workset-list"); list.replaceChildren();
    for(const s of sets){
      const row=document.createElement("div");
      const run=button(row,s.name,()=>start(s),"Open "+s.name);
      const hint=document.createElement("small");
      hint.textContent=s.steps.map(id=>TAB_NAMES[id]).join(" → "); run.append(hint);
      button(row,"Edit",()=>guard(()=>edit(s)),"Edit "+s.name);
      button(row,"Remove",()=>guard(()=>write(sets.filter(x=>x!==s))),"Remove "+s.name);
      list.append(row);
    }
    q("[data-recent]").disabled=recent.length<2;
    try{q("[data-undo]").disabled=JSON.parse(localStorage.getItem(last))?.after!==raw;}catch{q("[data-undo]").disabled=true;}
    msg.textContent=blocked?"Unable to read worksets. Editing is disabled to preserve them.":"";
    for(const b of dlg.querySelectorAll("button"))if(blocked&&!b.hasAttribute("data-close"))b.disabled=true;
  }
  q("form").onsubmit=e=>{
    e.preventDefault();
    if(steps.length<2||!input.value.trim()){msg.textContent="Enter a name and choose at least two pages.";return;}
    if(!editing&&sets.length>=20){msg.textContent="Remove a workset first. You can save up to 20.";return;}
    const set={name:input.value.trim(),steps:steps.slice()};
    if(sets.some(s=>s!==editing&&s.name.toLowerCase()===set.name.toLowerCase())){msg.textContent="That name is already in use.";return;}
    write(editing?sets.map(s=>s===editing?set:s):[...sets,set]);
  };
  q("[data-recent]").onclick=()=>select(recent.slice(-8));
  q("[data-clear]").onclick=()=>edit(null);
  q("[data-close]").onclick=()=>dlg.close();
  q("[data-undo]").onclick=()=>guard(()=>{
    try{const saved=JSON.parse(localStorage.getItem(last));if(saved.after!==raw)throw Error();write(saved.before,true);}catch{msg.textContent="Undo is unavailable.";}
  });
  function open(){if(dlg.open)return; draw();dlg.showModal();if(changed()){msg.textContent="Continue your unsaved draft.";input.focus();}}
  launch.onclick=open;
  function visit(id){
    if(!known.has(id))return;
    if(!moving&&history[cursor]!==id){
      history.splice(cursor+1);history.push(id);
      if(history.length>50)history.shift();
      cursor=history.length-1;
    }
    recent=recent.filter(v=>v!==id).slice(-7);recent.push(id);mark();
  }
  visit(tab);
  try{
    const saved=localStorage.getItem(activeKey),d=JSON.parse(localStorage.getItem(draftKey));
    const current=sets.find(s=>s.name===saved);
    if(current&&!blocked)show(current);
    if(d&&!blocked&&d.base===raw&&typeof d.name==="string"&&d.name.length<=36&&
       Array.isArray(d.steps)&&d.steps.length<=8&&new Set(d.steps).size===d.steps.length&&d.steps.every(id=>known.has(id))){
      editing=sets.find(s=>s.name===d.editing)||null;
      input.value=d.name;select(d.steps,false);
      if(editing)q("button[type=submit]").textContent="Update workset";
    }
  }catch{}
  document.addEventListener("keydown",e=>{
    if(e.defaultPrevented||e.isComposing||e.repeat||$("dialog[open],.modal-bg,.pop")||frame.matches(".tools-on,.look-on"))return;
    if(e.ctrlKey&&e.shiftKey&&!e.altKey&&!e.metaKey&&e.key.toLowerCase()==="k"){
      e.preventDefault();e.stopImmediatePropagation();open();return;
    }
    if(!e.altKey||e.ctrlKey||e.metaKey||e.shiftKey||e.target.closest?.("input,textarea,select,[contenteditable]"))return;
    const id=active?.steps[Number(e.key)-1];
    if(id){e.preventDefault();shellGo(id);return;}
    if(!["ArrowLeft","ArrowRight"].includes(e.key)||shellSec)return;
    const next=cursor+(e.key==="ArrowLeft"?-1:1);
    if(history[next]){
      e.preventDefault();e.stopImmediatePropagation();moving=true;
      try{cursor=next;shellGo(history[cursor]);}finally{moving=false;}
    }
  },true);
  function commands(){
    return [{label:"Worksets",kind:"Action",run:open},...sets.map(s=>({label:"Workset · "+s.name,kind:"Action",run:()=>start(s)}))];
  }
  return {visit,commands,open};
})();
