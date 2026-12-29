/* Loaded only when VPN is opened. Directory entries never imply live servers. */
(() => {
  "use strict";
  const places = window.VpnPlaces, countries = new Map(places.list.map(c=>[c.code,c]));
  const d = document.createElement("dialog");
  d.id = "vpn-panel";
  d.className = "modal";
  d.setAttribute("aria-labelledby","vpn-title");
  d.innerHTML = `
    <div class="card-head"><h2 id="vpn-title">VPN</h2><span class="spacer"></span><small class="muted" id="vpn-time"></small>
      <button class="btn sm" data-do="refresh">Refresh</button><button class="btn sm" data-do="done">Done</button></div>
    <div id="vpn-current"></div>
    <div class="toolrow" id="vpn-tabs">
      <button class="btn sm" data-tab="saved">Saved</button><button class="btn sm" data-tab="star">Favorites</button>
      <button class="btn sm" data-tab="free">Free relays</button><button class="btn sm" data-tab="all">All countries</button>
    </div>
    <div class="toolrow"><input type="search" class="field" id="vpn-query" placeholder="Search country, city or profile" aria-label="Search locations">
      <select class="field" aria-label="Region" id="vpn-region"><option value="">All regions</option></select></div>
    <div class="small muted" id="vpn-help"></div>
    <div id="vpn-list"></div><div id="vpn-note" class="small" role="status"></div>
    <div class="toolrow"><button class="link" data-do="settings">Windows VPN settings</button>
      <span class="spacer"></span><button class="link" data-do="guide">SSTP instructions</button></div>`;
  document.body.append(d);
  const get=id=>d.querySelector("#vpn-"+id);
  const q=get("query"), region=get("region"), list=get("list");
  for(const r of [...new Set(places.list.map(c=>c.region))].sort())region.add(new Option(r,r));
  let bridge, ask, tab="saved", saved=[], retry={}, preferred="", relays=[], editing="", busy=false, unavailable=false;
  const note=t=>get("note").textContent=t;
  const country=p=>p.label?.country ?? (/^VPN Gate ([A-Z]{2}) /.exec(p.name)?.[1] || places.guess(p.name));
  const label=p=>[p.label?.city,countries.get(country(p))?.name].filter(Boolean).join(", ");
  const button=(cmd,title,id="",style="")=>`<button class="btn sm ${style}" data-do="${cmd}" data-id="${esc(id)}">${esc(title)}</button>`;
  function row(name,desc,controls){
    return `<div class="vpn-row"><div><b>${esc(name)}</b><div class="small muted">${esc(desc)}</div></div>${controls}</div>`;
  }
  function render(){
    const active=saved.find(p=>p.connected);
    const first=active||saved.find(p=>p.id===preferred)||saved[0];
    const current=get("current");
    const action=p=>p.status==="busy"?"":!p.connected&&p.name.startsWith("VPN Gate ")?button("signin","Windows sign-in",p.id):button(p.connected?"disconnect":"connect",p.connected?"Disconnect":"Connect",p.id,"primary");
    current.innerHTML=first?row(first.name,[first.status==="busy"?"Check in Windows":first.connected?"Connected":"Disconnected",label(first)].filter(Boolean).join(" · "),action(first)):
      row(unavailable?"Profiles unavailable":"No saved VPN",unavailable?"Refresh to retry.":"Add a server or use your own profile.",button("browse","Find free relays","","primary"));
    if(retry.id || retry.message)current.innerHTML+=row(retry.message,"Session only",retry.id?button("stop","Stop retrying",retry.id):"");
    else if(active && !active.name.startsWith("VPN Gate "))current.innerHTML+=button("retry","Enable auto-reconnect",active.id);
    d.querySelectorAll("[data-tab]").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.tab===tab)));
    const text=q.value.trim().toLowerCase();
    const hits=places.search(text).filter(c=>!region.value||c.region===region.value);
    const codes=new Set(hits.map(c=>c.code));
    const match=(code,name)=>codes.has(code)||((!region.value||countries.get(code)?.region===region.value)&&name.toLowerCase().includes(text));
    let html="";
    if(tab==="all"){
      get("help").textContent="249 countries and territories. These are labels, not included servers.";
      const groups=new Map();
      for(const c of hits){
        if(!groups.has(c.region))groups.set(c.region,[]);
        groups.get(c.region).push(c);
      }
      for(const [r,cs] of groups){
        html+=`<details ${text||region.value?"open":""}><summary>${esc(r)} · ${cs.length}</summary>`;
        for(const c of cs){
          const n=saved.filter(p=>country(p)===c.code).length;
          const count=relays.filter(p=>p.code===c.code).length;
          html+=row(c.name,n?n+" saved":count?count+" listed":"No saved profile",button(n?"show":"find",n?"View":"Find relays",c.code));
        }
        html+="</details>";
      }
    }else if(tab==="free"){
      get("help").innerHTML=`VPN Gate volunteers operate these servers. Connections are logged. Avoid sensitive traffic. Only load the list if you agree to contact VPN Gate. ${button("policy","Logging policy","", "ghost")} ${button("load",relays.length?"Reload list":"Load free relays")}`;
      html=relays.filter(p=>match(p.code,p.name)).map(p=>row(countries.get(p.code)?.name||p.code,p.name,button("add","Add to Windows",p.id))).join("");
      if(!relays.length)html='<p class="small muted">Availability changes. Loading the list does not connect you.</p>';
    }else{
      get("help").textContent="Windows profiles only. Location labels are editable and do not verify the exit IP.";
      for(const p of saved){
        if((tab==="star"&&!p.label?.favorite)||!match(country(p),p.name+" "+label(p)))continue;
        html+=row(p.name,[label(p),p.scope==="all"?"Shared":"Personal",p.status].filter(Boolean).join(" · "),
          button("star",p.label?.favorite?"★":"☆",p.id,"ghost")+button("edit","Edit",p.id)+action(p));
        if(editing===p.id)html+=`<form id="vpn-edit" class="toolrow"><select class="field" aria-label="Country" name="country"><option value="">Unassigned</option>${places.list.map(c=>`<option value="${c.code}" ${country(p)===c.code?"selected":""}>${esc(c.name)}</option>`).join("")}</select>
          <input class="field" name="city" maxlength="64" placeholder="City" aria-label="City" value="${esc(p.label?.city||"")}"><label><input type="checkbox" name="preferred" ${preferred===p.id?"checked":""}> Quick pick</label><button class="btn sm" type="submit">Save</button></form>`;
      }
    }
    list.innerHTML=html||'<p class="small muted">No matches. Try another location or open Windows VPN settings.</p>';
    list.querySelectorAll('[data-do="star"]').forEach(b=>b.setAttribute("aria-label",b.textContent==="★"?"Remove from favorites":"Add to favorites"));
  }
  async function refresh(){
    try{
      const s=await bridge.vpn_snapshot();
      if(!Array.isArray(s?.profiles))throw Error("VPN profiles unavailable.");
      get("time").textContent="Checked "+new Date().toLocaleTimeString();saved=s.profiles;retry=s.retry||{};preferred=s.preferred;unavailable=false;
    }catch(e){get("time").textContent="";saved=[];retry={};unavailable=true;note(e.message||"VPN profiles unavailable.");}
    render();
  }
  async function run(fn){
    if(busy)return;
    busy=true; d.setAttribute("aria-busy","true");note("Working…");
    try{await fn();if(get("note").textContent==="Working…")note("");}
    catch(e){note(e.message||"VPN request failed. Refresh and try again.");}
    finally{busy=false;d.removeAttribute("aria-busy");}
  }
  function view(next,code=""){
    tab=next;q.value=countries.get(code)?.name||"";region.value="";editing="";render();list.scrollTop=0;
  }
  d.onsubmit=e=>{
    e.preventDefault();
    const p=saved.find(p=>p.id===editing), f=new FormData(e.target);
    if(p)run(async()=>{
      await bridge.vpn_label(p.id,f.get("country"),f.get("city"),!!p.label?.favorite,f.has("preferred"));
      editing=""; await refresh();
    });
  };
  d.onclick=e=>{
    const b=e.target.closest("button");
    if(!b||busy||b.type==="submit"&&b.form)return;
    if(b.dataset.tab){view(b.dataset.tab);note("");return;}
    const {do:cmd,id}=b.dataset,p=saved.find(x=>x.id===id);
    run(async()=>{
      if(cmd==="done")return d.close();
      if(cmd==="refresh")return refresh();
      if(cmd==="signin"){
        if(await ask("Open Windows VPN settings?","This volunteer server logs connections. Select "+p.name+" in Windows. Enter vpn in both public fields. Never use personal credentials or save the sign-in.","Open settings"))await bridge.quick_open("vpn");
        return;
      }
      if(cmd==="settings")return bridge.quick_open("vpn");
      if(cmd==="policy"||cmd==="guide")return bridge.vpn_site(cmd);
      if(cmd==="browse"||cmd==="find"||cmd==="show")return view(cmd==="show"?"saved":"free",id);
      if(cmd==="load"){
        relays=[];render();
        const result=await bridge.vpn_relays();
        if(!Array.isArray(result))throw Error("No list received.");
        relays=result;render();note(relays.length+" listed across "+new Set(relays.map(x=>x.code)).size+" countries. Availability can change.");return;
      }
      if(cmd==="add"){
        const r=relays.find(x=>x.id===id);
        if(!r||!await ask("Add this volunteer server?",r.name+" will be saved as a Windows VPN profile. VPN Gate records connections. Do not enter private credentials. Windows VPN settings will open. This does not connect you.","Add profile"))return;
        const result=await bridge.vpn_add(id);
        if(result.ok){view("saved");await refresh();}
        note(result.message);return;
      }
      if(cmd==="edit"){editing=editing===id?"":id;render();return;}
      if(cmd==="star"&&p){
        await bridge.vpn_label(id,country(p)||"",p.label?.city||"",!p.label?.favorite,preferred===id);
        return refresh();
      }
      if(cmd==="stop"||p){
        const warning=cmd==="retry"?"While the VPN is down, traffic may use your normal internet connection. Retries up to three times per drop, six per session. Turn this off before disconnecting outside Lanes.":cmd==="disconnect"?"Traffic may return to your regular internet connection.": "Windows will use this profile for network traffic. Only connect to a server you trust.";
        if(cmd!=="stop"&&!await ask((cmd==="retry"?"Retry automatically for ":cmd==="connect"?"Connect to ":"Disconnect from ")+p.name+"?",warning,"Continue"))return;
        let result;
        try{result=await bridge.vpn_action(id,cmd);}finally{await refresh();}
        note(result.message);
      }
    });
  };
  q.oninput=region.onchange=()=>{render();list.scrollTop=0;};
  d.oncancel=e=>{if(busy)e.preventDefault();};
  d.onclose=()=>{relays=[];saved=[];list.replaceChildren();get("current").replaceChildren();};
  window.LanesVPN={async open(api,confirm){
    if(d.open)return;
    get("time").textContent="";bridge=api;ask=confirm;retry={};unavailable=false;view("saved");d.showModal();await run(refresh);
  }};
})();
