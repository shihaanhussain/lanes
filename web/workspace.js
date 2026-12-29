/* Global navigation is independent of the per-page layouts and Look's mode picker. */
window.Workspace = (() => {
  "use strict";
  const nav = $("#workspace-nav"), logo = $("#logo"), key = "lanes-ui-workspace";
  const choices = $$("[data-workspace-choice]");
  const groups = [
    ["", ["Home", "Modes", "This PC"]],
    ["Everyday", ["Toolbox", "Downloads", "Files", "Apps", "Queue"]],
    ["Network", ["VPN", "Proxies"]]
  ];
  const extra = {Home:"home", VPN:"shield", "All tools":"plus"};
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
    runTool(name);
  });
  for(const b of choices)b.onclick=()=>apply(b.dataset.workspaceChoice,true);

  const railSize=matchMedia("(max-width:1100px)");
  const expandRail=()=>{ if(railSize.matches)for(const section of $$("details",nav))section.open=true; };
  railSize.addEventListener("change",expandRail);
  const title=document.createElement("div");
  title.id="ws-title";
  title.innerHTML='<h1>Overview</h1><span class="pill" id="ws-status"></span>';
  $("#h").prepend(title);
  const vpn=document.createElement("button");
  vpn.innerHTML=icon("shield")+"<span><b>VPN</b><small>Manage</small></span>";
  vpn.id="ws-vpn";
  vpn.onclick=()=>window.openLanesVPN();
  $("#dash-wifi").after(vpn);
  const stats=document.createElement("section");
  stats.id="ws-stats";stats.setAttribute("aria-label","Recent performance");
  const meters=[["cpu","CPU","cpu"],["gpu","GPU","gpu"],["ram","Memory","ram"]];
  stats.innerHTML='<h2>Performance</h2>'+meters.map(([id,name,symbol])=>`<div data-reading="${id}"><span>${icon(symbol)}${name}</span><b>—</b><canvas width="320" height="44" aria-hidden="true"></canvas></div>`).join("");
  $("#h").append(stats);
  const links=document.createElement("div");
  links.id="ws-links";
  links.innerHTML=["Quick controls","Downloads","Queue"].map(item).join("");
  $("#h").append(links);
  links.onclick=e=>{
    const name=e.target.closest("[data-ws]")?.dataset.ws;
    if(name)runTool(name);
  };
  function readings(){
    if(document.hidden || tab!=="overview" || !S?.kpi || !frame.classList.contains("row"))return;
    const status=$("#ws-status"), engine=$("#engine-status").textContent;
    if(status.textContent!==engine)status.textContent=engine;
    status.classList.toggle("on",!!S.running);
    const jobs=S.jobs?.length || 0;
    const queue=$('[data-ws="Queue"] span',links), label=jobs?"Queue · "+jobs:"Queue";
    if(queue.textContent!==label)queue.textContent=label;
    if(!Look.L.read)return;
    const k=S.kpi, values={cpu:k.cpu,gpu:k.gpu?.load,ram:k.ram};
    for(const [id] of meters){
      const box=$('[data-reading="'+id+'"]',stats), value=values[id];
      const text=Number.isFinite(value)?Math.round(value)+"%":"—";
      if($("b",box).textContent!==text)$("b",box).textContent=text;
      const canvas=$("canvas",box), ctx=canvas.getContext("2d");
      if(!ctx)continue;
      ctx.clearRect(0,0,320,44);
      if(!Number.isFinite(value))continue;
      ctx.fillStyle=getComputedStyle(canvas).color;
      const points=HIST[id].slice(-40);
      points.forEach((v,i)=>{
        if(!Number.isFinite(v))return;
        const height=Math.max(1,Math.min(6,Math.ceil(v*6/100)));
        for(let y=0;y<height;y++)ctx.fillRect((40-points.length+i)*8+2,39-y*7,4,4);
      });
    }
  }
  let initial;
  try{initial=localStorage.getItem(key);}catch{}
  apply(initial);
  mark("Home");
  return {launcher,mark,readings};
})();
