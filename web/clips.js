"use strict";
// No listeners or history requests until the user opens the panel.
window.openClips = async function openClips(){
  if(document.getElementById("clips-panel"))return;
  const d=document.createElement("dialog");
  d.id="clips-panel";
  d.setAttribute("aria-labelledby","clips-heading");
  let layout;
  try{layout=localStorage.getItem("lanes-clips-layout");}catch{}
  d.dataset.layout=["gallery","reading"].includes(layout)?layout:"list";
  d.innerHTML=`
    <div class="cl-head"><h2 id="clips-heading">Clipboard history</h2>
      <button class="btn sm" data-cl="toggle" role="switch" aria-checked="false" disabled>History off</button>
      <button class="btn sm" data-cl="clear" disabled>Clear history</button>
      <button class="btn ghost sm" data-cl="close" aria-label="Close clipboard history">${icon("x")}</button>
    </div>
    <div class="cl-confirm" hidden>
      <span>Clear all items, including pins? The Windows clipboard will stay as it is.</span>
      <button class="btn sm" data-cl="keep">Keep items</button><button class="btn sm" data-cl="erase">Clear all</button>
    </div>
    <section class="cl-off">
      ${icon("shield")}<h3>Only keep text for this session</h3>
      <p>History starts off. Turn it on to remember your next 50 text copies on this PC. Lanes skips items marked private and filters likely secrets, but it can miss unmarked passwords.</p>
      <p>Turning history off or quitting Lanes clears every item, including pins.</p>
      <button class="btn primary" data-cl="enable" disabled>Turn on for this session</button>
    </section>
    <div class="cl-active" hidden>
      <div class="cl-bar"><input class="field" type="search" aria-label="Search clipboard history" placeholder="Search copied text and links" spellcheck="false" autocomplete="off">
        <div class="cl-tabs" role="group" aria-label="Filter clipboard items">${["All","Pinned","Text","Links"].map((label,i)=>`<button class="btn sm ghost" data-cl="filter" data-value="${label}" aria-pressed="${!i}">${label}</button>`).join("")}</div>
      </div>
      <div class="cl-body"><div class="cl-results"></div><section class="cl-detail"></section></div>
    </div>
    <div class="cl-foot">${icon("shield")}<span>This PC only · Private markers respected</span>
      <button data-cl="privacy" class="btn sm ghost" aria-expanded="false">Privacy</button></div>
    <p class="cl-info" hidden>Text stays in Lanes memory until you turn history off or quit. Pinned text counts toward the 50-item limit. Lanes skips private formats and oversized copies. Avoid copying sensitive text while history is on. Windows and other apps have their own clipboard settings.</p>
    <div role="status" class="cl-status"></div>`;
  const find=sel=>d.querySelector(sel), button=key=>find('[data-cl="'+key+'"]');
  const search=find("input"),results=find(".cl-results"),detail=find(".cl-detail"),toggle=button("toggle");
  const status=find(".cl-status"),confirm=find(".cl-confirm");
  const reading=d.dataset.layout==="reading";
  let filter="All",selected=null,items=[],revision=-1,enabled=false,busy=false,timer,session=0;
  const link=item=>/^https?:\/\/\S+$/i.test(item.text.trim());
  const visible=()=>items.filter(item=>
    (filter==="All"||filter==="Pinned"&&item.pinned||filter==="Links"&&link(item)||filter==="Text"&&!link(item))
    && item.text.toLowerCase().includes(search.value.trim().toLowerCase())
  ).sort((a,b)=>Number(b.pinned)-Number(a.pinned));
  function draw(){
    const previous=d.contains(document.activeElement)?document.activeElement:null;
    const id=previous?.dataset.id,action=previous?.dataset.cl;
    const shown=visible();
    if(!shown.some(item=>item.id===selected))selected=shown[0]?.id;
    results.replaceChildren();
    detail.replaceChildren();
    if(!shown.length){
      const p=document.createElement("p");
      p.textContent=items.length?"No matching items.":"Copy some text to see it here.";
      results.append(p);
    }
    for(const pinned of [true,false]){
      const group=shown.filter(item=>item.pinned===pinned);
      if(!group.length)continue;
      const heading=document.createElement("h3");
      heading.textContent=pinned?"Pinned":"Recent";
      const grid=document.createElement("div");
      grid.className="cl-grid";
      results.append(heading,grid);
      for(const item of group){
        const key=esc(item.id), label=link(item)?"Link":"Text";
        const when=new Date(item.time*1000).toLocaleTimeString([],{hour:"2-digit",minute:"2-digit"});
        const row=document.createElement("div");
        row.className="cl-item";
        const pin=`<button data-cl="pin" data-id="${key}" aria-pressed="${item.pinned}" aria-label="Pin clipboard item" title="${item.pinned?"Unpin":"Pin"}"><svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M14 3l7 7m-2-2-6 6 1 4-8-8 4 1 6-6M10 14l-7 7" fill="none" stroke="currentColor" stroke-linecap="round" stroke-width="1.8"/></svg></button>`;
        const del=`<button data-cl="delete" data-id="${key}" title="Delete" aria-label="Delete clipboard item">${icon("x")}</button>`;
        const active=reading&&selected===item.id;
        row.classList.toggle("cl-selected",active);
        row.innerHTML=`<button data-cl="${reading?"select":"copy"}" data-id="${key}" title="${reading?"Preview":"Copy text"}">
            <span class="cl-kind">${icon(link(item)?"external":"file")}</span>
            <span class="cl-text"><bdi>${esc(item.text.slice(0,250))}</bdi><small>${label} · ${esc(when)}</small></span>
            ${reading?"":"<span class='cl-copy'>Copy</span>"}</button>${pin}${reading?"":del}`;
        grid.append(row);
        if(active){
          detail.innerHTML=`<div class="cl-head"><h3>${label} · ${esc(when)}</h3>${pin}</div>
            <pre dir="auto"></pre><div class="cl-head"><button class="btn primary" data-cl="copy" data-id="${key}">Copy text</button>${del}</div>`;
          detail.querySelector("pre").textContent=item.text;
        }
      }
    }
    if(id){
      const restore=Array.from(d.querySelectorAll("[data-id]")).find(b=>b.dataset.id===id&&b.dataset.cl===action);
      (restore||search).focus({preventScroll:true});
    }
  }
  function render(r){
    if(!d.open||r.revision<revision||!r.items)return;
    const was=enabled;
    enabled=r.enabled;
    revision=r.revision;
    items=r.items;
    toggle.disabled=button("enable").disabled=false;
    toggle.textContent=enabled?"History on":"History off";
    toggle.setAttribute("aria-checked",String(enabled));
    button("clear").disabled=!items.length;
    find(".cl-active").hidden=!enabled;
    find(".cl-off").hidden=enabled;
    if(!enabled||!items.length){
      confirm.hidden=true;
      search.value="";
      filter="All";
      d.querySelectorAll("[data-cl=filter]").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.value===filter)));
    }
    draw();
    if(enabled&&!was)search.focus();
  }
  async function refresh(){
    clearTimeout(timer);
    const own=session;
    if(!d.open||document.hidden)return;
    if(!busy){
      try{
        const r=await call("clips_state",revision);
        if(own===session)render(r);
      }catch{status.textContent="Could not read history. Reopen to retry.";return;}
    }
    if(d.open&&enabled&&!document.hidden&&own===session)timer=setTimeout(refresh,1000);
  }
  search.oninput=draw;
  search.onkeydown=e=>{
    if(e.isComposing)return;
    if(e.key==="ArrowDown"||e.key==="Enter"){
      e.preventDefault();
      const first=results.querySelector(".cl-item button");
      if(e.key==="Enter")first?.click();else first?.focus();
    }
  };
  d.onclick=async e=>{
    const b=e.target.closest("[data-cl]");
    if(!b)return;
    const op=b.dataset.cl,id=b.dataset.id;
    if(op==="close")return d.close();
    if(op==="privacy"){
      const info=find(".cl-info");
      info.hidden=!info.hidden;
      b.setAttribute("aria-expanded",String(!info.hidden));
      return;
    }
    if(busy)return;
    if(op==="clear"||op==="keep"){
      confirm.hidden=op==="keep";
      (confirm.hidden?button("clear"):button("keep")).focus();
      return;
    }
    if(op==="filter"){
      filter=b.dataset.value;
      d.querySelectorAll("[data-cl=filter]").forEach(btn=>btn.setAttribute("aria-pressed",String(btn===b)));
      draw();return;
    }
    if(op==="select"){selected=id;draw();return;}
    busy=true;
    session++;
    clearTimeout(timer);
    try{
      const r=op==="enable"||op==="toggle"?await call("clips_enable",!enabled):
        op==="erase"?await call("clips_clear"):await call("clips_"+op,id);
      if(!d.open)return;
      render(r);
      status.textContent=op==="copy"?"Copied.":op==="erase"?"History cleared.":"";
    }catch{status.textContent="Could not complete this action. Try again.";}
    finally{busy=false;if(d.open&&enabled&&!document.hidden)timer=setTimeout(refresh,1000);}
  };
  const visibility=()=>{clearTimeout(timer);if(!document.hidden)refresh();};
  document.addEventListener("visibilitychange",visibility);
  d.addEventListener("close",()=>{
    session++;clearTimeout(timer);
    document.removeEventListener("visibilitychange",visibility);
    items=[];search.value="";d.replaceChildren();d.remove();
  },{once:true});
  document.body.append(d);
  d.showModal();
  await refresh();
};
