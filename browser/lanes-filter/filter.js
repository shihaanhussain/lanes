"use strict";
// Hand-selected ad-serving domains. Never inspect page bodies or retain visited URLs.
const networks = [
  ["Display networks", ["doubleclick.net", "googlesyndication.com", "googleadservices.com", "adnxs.com", "adform.net", "criteo.com", "criteo.net", "rubiconproject.com", "pubmatic.com", "openx.net", "adsrvr.org", "casalemedia.com", "smartadserver.com"]],
  ["Sponsored links", ["taboola.com", "outbrain.com", "mgid.com", "revcontent.com"]],
  ["Video networks", ["ads.stickyadstv.com", "spotxchange.com", "spotx.tv", "innovid.com"]]
];
const dnr=chrome.declarativeNetRequest, el=id=>document.getElementById(id);
const layout=el("layout"), toggle=el("toggle"), except=el("except");
let host="", tabId, counts=null, snapshot, busy=false;
const siteName=value=>{
  try{
    const url=new URL(value);
    const domain=url.hostname.toLowerCase().replace(/\.$/,"");
    if(!["https:","http:"].includes(url.protocol) || !valid(domain))return "";
    return domain;
  }catch{return "";}
};
function valid(s){
  return typeof s==="string" && s.length<=253 && s.includes(".") &&
    s.split(".").every(part=>/^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(part));
}
function sanitize(sites,limit=100){
  if(!Array.isArray(sites)||sites.length>limit||!sites.every(valid))throw Error();
  return [...new Set(sites)].sort();
}
function row(label,value){
  const node=document.createElement("div");
  node.className="row";
  const name=document.createElement("span");
  name.textContent=label;
  node.append(name,value);
  return node;
}
function covering(sites){
  return sites.filter(domain=>host===domain || host.endsWith("."+domain))
    .sort((a,b)=>a.length-b.length)[0];
}
function rulesFor(sites){
  return networks.map(([,domains],i)=>({
    id:i+1, priority:1, action:{type:"block"},
    condition:{domainType:"thirdParty", requestDomains:domains,
      resourceTypes:["script","image","sub_frame","media","xmlhttprequest","ping","object"],
      ...(sites.length?{excludedTopDomains:sites}:{})}
  }));
}
// Dynamic rules survive an extension update. Only narrow a complete, known
// 1.0.0 ruleset. Do this once on popup open, without a background worker.
function sameSet(actual,expected){
  return Array.isArray(actual) && JSON.stringify([...actual].sort())===JSON.stringify([...expected].sort());
}
function matches(rules,sites,legacy=false){
  if(rules.length!==networks.length)return false;
  return rulesFor(sites).every(expected=>{
    const rule=rules.find(r=>r.id===expected.id), c=rule?.condition;
    return rule?.priority===1 && rule.action?.type==="block" && c?.domainType==="thirdParty" &&
      Object.keys(c).every(k=>["domainType","requestDomains","resourceTypes","excludedTopDomains"].includes(k)) &&
      sameSet(c.requestDomains,expected.condition.requestDomains) &&
      sameSet(c.excludedTopDomains??[],sites) &&
      (legacy ? c.resourceTypes===undefined : sameSet(c.resourceTypes,expected.condition.resourceTypes));
  });
}
// An interrupted profile restore can combine three valid rule lists
// plus the saved list. Larger lists are recovery-only and never activated.
const recoveryLimit=100*(networks.length+1);
function savedSites(raw){
  const value=JSON.parse(raw??"[]");
  if(value?.format==="lanes-recovery-1")return sanitize(value.sites,recoveryLimit);
  return sanitize(value);
}
function encodeSites(sites){
  return JSON.stringify(sites.length>100?{format:"lanes-recovery-1",sites}:sites);
}
async function read(upgrade=false){
  const rules=await dnr.getDynamicRules();
  if(!rules.length){
    let raw;
    try{raw=localStorage.getItem("exceptions");}
    catch{return {on:false,unavailable:true};}
    try{return {on:false,sites:savedSites(raw),ids:[]};}
    catch{return {on:false,invalid:raw};}
  }
  const ids=rules.map(r=>r.id).sort((a,b)=>a-b);
  // Preserve every known exception if a browser restore left inconsistent
  // rules. Never silently broaden a partial rule set or discard a domain.
  let sites;
  try{
    sites=sanitize([...new Set(rules.flatMap(r=>sanitize(r.condition.excludedTopDomains??[])))],recoveryLimit);
  }catch{return {on:true,unavailable:true};}
  if(matches(rules,sites))return {on:true,sites,ids};
  if(matches(rules,sites,true)){
    if(upgrade){
      try{
        await dnr.updateDynamicRules({removeRuleIds:ids,addRules:rulesFor(sites)});
        return read();
      }catch{el("status").textContent="Older rules still active. Turn filtering off and on to update.";}
    }
    return {on:true,sites,ids,legacy:true};
  }
  try{
    const saved=savedSites(localStorage.getItem("exceptions"));
    sites=sanitize([...new Set([...sites,...saved])],recoveryLimit);
  }catch{return {on:true,unavailable:true};}
  return {on:true,sites,ids,incomplete:true};
}
function paint(){
  const mode=layout.value;
  document.body.dataset.layout=mode;
  el("exceptions").hidden=mode!=="c";
  el("breakdown").hidden=mode!=="b";
  const damaged=snapshot?.invalid!==undefined;
  el("reset").hidden=!damaged;
  el("reset").disabled=busy;
  if(!snapshot||damaged||snapshot.unavailable){
    const active=!!snapshot?.on;
    document.body.dataset.on=String(active);
    toggle.textContent=snapshot?(active?"On":"Off"):"–";
    toggle.setAttribute("aria-checked",String(active));
    el("number").textContent="–";
    el("label").textContent="Tab counts unavailable";
    el("breakdown").replaceChildren();
    el("host").textContent=host||"Open a website";
    el("state").textContent=!snapshot?"State unavailable":active?"Rules need review":"Filtering off";
    el("scope").textContent=snapshot?.unavailable?
      "Cannot read exceptions. Check browser storage or disable the add-on in Extensions.":"";
    except.hidden=true;
    toggle.disabled=except.disabled=true;
    el("list").replaceChildren();
    if(damaged){
      el("state").textContent="Filtering off";
      el("status").textContent="Saved exceptions are unreadable. Resetting removes the list and leaves filtering off.";
    }
    return;
  }
  const {on,sites}=snapshot, parent=covering(sites);
  document.body.dataset.on=String(on);
  const overflow=!on&&sites.length>100;
  toggle.disabled=busy||overflow;
  toggle.textContent=on?"On":"Off";
  toggle.setAttribute("aria-checked",String(on));
  el("host").textContent=host||"Open a website";
  el("state").textContent=!host?"No eligible site":!on?"Filtering off":parent?"Exception":"Filtering on";
  el("scope").textContent=!host?"Use the toolbar button on an HTTP or HTTPS website.":
    parent&&parent!==host?"Inherited from "+parent+". Manage it in Dashboard.":"Includes subdomains.";
  except.hidden=!host || !!parent && parent!==host;
  if(snapshot.incomplete){
    el("state").textContent="Rules incomplete";
    el("scope").textContent="Turn off to keep all "+sites.length+" exceptions from saved and active rules. Review them in Dashboard before enabling.";
    except.hidden=true;
  }else if(overflow){
    el("scope").textContent="Remove "+(sites.length-100)+" recovered exceptions in Dashboard to enable filtering. The limit is 100.";
    except.hidden=true;
  }
  except.disabled=busy||!!snapshot.incomplete||overflow;
  except.textContent=parent?"Remove exception":"Allow ads here";
  el("number").textContent=on&&counts?String(counts.reduce((a,b)=>a+b,0)):"–";
  el("label").textContent=!on?"Filtering off":counts?"Blocked requests in this tab":"Tab counts unavailable";
  el("breakdown").replaceChildren();
  if(on&&counts)networks.forEach(([name],i)=>{
    const total=document.createElement("b");
    total.textContent=counts[i];
    el("breakdown").append(row(name,total));
  });
  const list=el("list");
  list.replaceChildren();
  if(!sites.length)list.textContent="No exceptions";
  for(const domain of sites){
    const remove=document.createElement("button");
    remove.textContent="Remove";
    remove.type="button";
    remove.disabled=busy||!!snapshot.incomplete;
    remove.setAttribute("aria-label","Remove exception for "+domain);
    remove.onclick=()=>change("remove",domain);
    list.append(row(domain,remove));
  }
}
async function current(){
  const [tab]=await chrome.tabs.query({active:true,currentWindow:true});
  return {host:siteName(tab?.url),id:tab?.id};
}
async function change(action,domain){
  if(busy||!snapshot)return;
  busy=true;
  paint();
  try{
    await navigator.locks.request("filter",async()=>{
      const state=await read();
      if(JSON.stringify(state)!==JSON.stringify(snapshot)){
        snapshot=state; counts=null;
        el("status").textContent="Settings changed elsewhere. Check them and try again.";
        return;
      }
      if(state.unavailable || (state.incomplete && action!=="toggle"))return;
      if(state.invalid!==undefined){
        if(action!=="reset")return;
        localStorage.removeItem("exceptions");
        snapshot=await read();
        el("status").textContent="Exceptions reset. Filtering is off.";
        return;
      }
      if(action==="reset")return;
      let {on,sites}=state;
      if(action==="toggle")on=!on;
      if(on&&sites.length>100)return;
      if(action==="add"||action==="removeHere"){
        const actual=await current();
        if(!domain||actual.id!==tabId||actual.host!==domain){
          el("status").textContent="The tab changed. Reopen this panel on the intended site.";
          return;
        }
      }
      if(action==="add"){
        if(sites.length>=100){
          el("status").textContent="Remove an exception first. The limit is 100.";
          return;
        }
        sites=sanitize([...sites,domain]);
      }
      if(action==="remove"||action==="removeHere")sites=sites.filter(s=>s!==domain);
      // Save exceptions before removing the browser rules that contain them.
      if(!on){
        try{localStorage.setItem("exceptions",encodeSites(sites));}
        catch{
          // Full storage must not strand an enabled filter with no exceptions.
          // A failed edit while off must never masquerade as a successful save.
          if(!state.on || sites.length){
            el("status").textContent="Cannot save exceptions. Free browser storage and try again, or disable the add-on in Extensions.";
            return;
          }
          // The rule set is authoritative. Do not revive a stale exception list.
          try{localStorage.removeItem("exceptions");}catch{
            el("status").textContent="Browser storage unavailable. Disable the add-on in Extensions.";
            return;
          }
        }
      }
      if(on||state.on)await dnr.updateDynamicRules({removeRuleIds:state.ids,addRules:on?rulesFor(sites):[]});
      snapshot=await read();
      counts=null;
      if(on){
        try{localStorage.removeItem("exceptions");}catch{/* Active browser rules retain the current list. */}
      }
      el("status").textContent=state.incomplete?"Saved. Filtering off. Review recovered exceptions in Dashboard.":on||state.on?"Saved. Refresh the page to see the change.":"Saved. Filtering remains off.";
    });
  }catch{
    counts=null;
    try{snapshot=await read();}catch{snapshot=null;}
    el("status").textContent="Could not confirm the change. Reopen the add-on to check its state.";
  }finally{
    busy=false;
    paint();
    if(action==="toggle")toggle.focus();
    else if(!except.hidden&&domain===host)except.focus();
    else layout.focus();
  }
}
async function init(){
  let saved;
  try{saved=localStorage.getItem("layout");}catch{/* The rules remain readable independently. */}
  host=""; tabId=undefined;
  if(["a","b","c"].includes(saved))layout.value=saved;
  el("domains").replaceChildren();
  for(const [title,domains] of networks){
    const p=document.createElement("p");
    p.textContent=title+" · "+domains.join(", ");
    el("domains").append(p);
  }
  snapshot=await navigator.locks.request("filter",()=>read(true));
  counts=null;
  try{
    const tab=await current();
    host=tab.host;
    tabId=tab.id;
    if(snapshot.on&&host&&Number.isInteger(tabId)){
      const {rulesMatchedInfo}=await dnr.getMatchedRules({tabId});
      counts=networks.map((_,i)=>rulesMatchedInfo.filter(item=>item.rule.ruleId===i+1).length);
    }
  }catch{counts=null;}
  layout.onchange=()=>{
    paint();
    try{localStorage.setItem("layout",layout.value);}catch{el("status").textContent="Layout could not be saved.";}
  };
  el("reset").onclick=()=>change("reset");
  toggle.onclick=()=>change("toggle");
  except.onclick=()=>change(covering(snapshot.sites)?"removeHere":"add",host);
  paint();
}
init().catch(()=>{el("status").textContent="Could not read filter settings. Check browser support and reopen the add-on.";});
