"use strict";
const Dashboard=(()=>{
  const pins=new Set();
  let metric=null,revision=0;
  const motion=matchMedia("(prefers-reduced-motion: reduce)");
  function remember(key,value){
    try{localStorage.setItem("lanes-ui-"+key,JSON.stringify(value));}
    catch{toast("This preference will last until Lanes closes.");}
  }
  function read(key,fallback){
    try{return JSON.parse(localStorage.getItem("lanes-ui-"+key))??fallback;}
    catch{return fallback;}
  }
  function density(compact){
    document.body.classList.toggle("dense",compact);
    $("#density").setAttribute("aria-pressed",String(compact));
    $("#density").textContent=compact?"Roomy layout":"Compact layout";
  }
  function pulse(state){
    const active=state.live?state.armed:"";
    const heat=state.heat||{};
    const pill=$("#pill");
    const tone=!state.running?"off":heat.gpu_hot?"heat":active==="Gaming"?"game":
      active==="Focus"?"focus":active==="3D & Rendering"?"render":state.live?"active":"idle";
    if(pill.dataset.tone!==tone)pill.dataset.tone=tone;
    const fast=state.running && Math.max(state.kpi.cpu,state.kpi.gpu?.load||0)>=80;
    pill.style.setProperty("--period",fast?"1.8s":state.live?"2.3s":"2.9s");
  }
  function syncMotion(){
    $("#pulse-enabled").disabled=motion.matches;
    document.body.classList.toggle("pulse-off",motion.matches||!$("#pulse-enabled").checked);
    $("#pulse-hint").textContent=motion.matches?"Windows reduced motion is enabled.":"The pulse speeds up at high CPU or GPU load. Its color follows your activity.";
  }
  function order(list){
    return list.slice().sort((a,b)=>Number(pins.has(b.name))-Number(pins.has(a.name)));
  }
  function modes(name){
    const pinned=pins.has(name);
    const b=$("#pin-mode");
    b.disabled=!name;
    b.textContent=pinned?"Unpin mode":"Pin mode";
    b.setAttribute("aria-pressed",String(pinned));
    b.title=pinned?"Return this mode to its usual position":"Show this mode first";
    for(const t of $$("#tiles .tile")){
      t.classList.toggle("pinned",pins.has(t.dataset.name));
      t.setAttribute("aria-pressed",String(t.dataset.name===name));
      t.dataset.icon=$("use",t).getAttribute("href").slice(1);
    }
  }
  function show(title){
    $("#inspector-title").textContent=title;
    $("#inspector-body").replaceChildren();
    if(!$("#inspector").open)$("#inspector").showModal();
  }
  async function review(){
    if(!picked)return;
    const name=picked,id=++revision;
    metric=null;
    show(name+" · Saved settings");
    const body=$("#inspector-body");
    body.textContent="Reading settings…";
    try{
      const data=await api.mode_summary(name);
      if(id!==revision)return;
      body.replaceChildren();
      for(const [key,value] of Object.entries(data)){
        const row=document.createElement("div"),keyLabel=document.createElement("span"),setting=document.createElement("strong");
        row.className="summary-row";
        keyLabel.textContent=key;
        setting.textContent=String(value);
        row.append(keyLabel,setting);body.append(row);
      }
      const note=document.createElement("p");
      note.className="small muted";
      note.textContent="These are saved preferences. Actual changes depend on the devices available when the mode starts.";
      body.append(note);
    }catch{if(id===revision)body.textContent="Could not read this mode. Close the panel and try again.";}
  }
  function chart(){
    if(!metric||!$("#inspector").open)return;
    const values=HIST[metric].filter(Number.isFinite),body=$("#inspector-body");
    if(!values.length){
      body.textContent=metric==="fps"?"Frame rate history appears during a measured game session.":"Waiting for hardware readings.";
      return;
    }
    const unit=metric==="fps"?" fps":"%", peak=Math.max(...values);
    const limit=metric==="fps"?Math.max(60,Math.ceil(peak/20)*20):100;
    const stats=[values.at(-1),values.reduce((a,b)=>a+b,0)/values.length,peak];
    const x=i=>38+476*i/Math.max(1,values.length-1);
    const y=n=>164-150*Math.min(1,Math.max(0,n/limit));
    const line=values.map((v,i)=>(i?"L":"M")+x(i).toFixed(2)+","+y(v).toFixed(2)).join(" ");
    const axis=[0,.25,.5,.75,1].map(n=>'<path stroke="var(--line-strong)" d="M38 '+y(n*limit)+'h476"/><text x="0" y="'+(y(n*limit)+4)+'">'+Math.round(n*limit)+'</text>').join("");
    body.innerHTML='<div class="stats">'+stats.map((n,i)=>'<div><span class="small muted">'+["Current","Average","Peak"][i]+'</span><strong>'+Math.round(n)+unit+'</strong></div>').join("")+'</div>'+
      '<svg id="history-chart" viewBox="0 0 526 179" aria-hidden="true">'+axis+'<path fill="var(--tone)" fill-opacity=".1" d="'+line+'V164H38Z"/><path stroke="var(--tone)" stroke-width="2" fill="none" d="'+line+'"/><circle fill="var(--tone)" cx="'+x(values.length-1)+'" cy="'+y(values.at(-1))+'" r="3"/></svg>'+
      '<div class="small muted">Last '+values.length+' samples · Oldest to newest</div>';
  }
  function init(){
    const saved=read("pins",[]);
    if(Array.isArray(saved))saved.filter(v=>typeof v==="string").forEach(v=>pins.add(v));
    density(read("compact",false)===true);
    $("#density").onclick=()=>{
      const compact=!document.body.classList.contains("dense");
      density(compact);remember("compact",compact);
    };
    $("#pin-mode").onclick=()=>{
      if(!picked||!S)return;
      if(pins.has(picked))pins.delete(picked);else pins.add(picked);
      remember("pins",[...pins]);renderTiles();
    };
    $("#pulse-enabled").checked=read("pulse",true)!==false;
    $("#pulse-enabled").onchange=()=>{syncMotion();remember("pulse",$("#pulse-enabled").checked)};
    motion.addEventListener("change",syncMotion);syncMotion();
    $("#review-mode").onclick=review;
    $("#inspector-close").onclick=()=>$("#inspector").close();
    $("#inspector").onclose=()=>{if(!$("#inspector").open){metric=null;revision++;}};
    for(const key of ["cpu","gpu","ram","fps"]){
      const card=$("#k-"+key),title=$(".top span",card).textContent+" history";
      card.setAttribute("role","button");card.setAttribute("aria-haspopup","dialog");
      card.tabIndex=0;card.title="View "+title;
      card.onclick=()=>{
        ++revision;metric=key;show(title);
        $("#inspector-body").style.setProperty("--tone",getComputedStyle(card).getPropertyValue("--tone"));
        chart();
      };
      card.onkeydown=e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();card.click();}};
    }
  }
  return {init,pulse,order,modes,chart};
})();
