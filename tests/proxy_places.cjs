"use strict";
// Exercise the real proxy view with a memory-only bridge. Never open a browser,
// change Windows routing, contact a proxy or persist real profile details.
const assert = require("node:assert/strict"), fs = require("node:fs"), vm = require("node:vm"), path = require("node:path");
const read = name => fs.readFileSync(path.join(__dirname,"../web",name),"utf8");
const events = {}, dom = new Map(), calls = [], storage = new Map();
let requests = 0, menu;
const $ = selector => {
  if (selector === ".px-wires") return null;
  if (!dom.has(selector)) dom.set(selector, {
    dataset:{}, value:"", focus(){}, contains(){return false;}, setAttribute(){},
    addEventListener(name,fn){events[selector+name]=fn;}
  });
  return dom.get(selector);
};
const p = {id:"one",name:"Desk",host:"10.20.0.5",kind:"http",port:8080,user:"private-user",said:{ok:true,land:"DE",ms:1}};
const tor = {id:"two",name:"Tor",host:"127.0.0.1",port:9050,kind:"socks5"};
const sock = {id:"three",name:'<img src=x>',host:"10.0.0.2",port:1080,kind:"socks5",said:{ok:false,land:"BR"}};
const state = {proxies:[p,tor,sock],use:{apps:"",downloads:"",torrents:""}};
const context = vm.createContext({
  $, $$:()=>[], tab:"proxies", document:{activeElement:null,addEventListener(){}},window:{}, addEventListener(){},
  localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)},
  ResizeObserver:class{observe(){}}, icon:()=>"", popMenu:(_,items)=>{menu=items;},
  toast(){}, pagePoll:()=>Object.assign(async()=>{}, {stop(){}}), setVal:(el,html)=>{el.innerHTML=html;},
  call:async (...args)=>{calls.push(args);return "";}, state
});
const run = code => vm.runInContext(code,context);
const app = read("app.js");
run(app.slice(app.indexOf("const esc ="),app.indexOf("const icon ="))+read("ai.js")+read("proxies.js"));
run('PX.s=state');
context.window.loadVpnPlaces = async () => {requests++;run(read("vpn_places.js"));return context.window.VpnPlaces;};
const click = (act,id) => events["#v-proxiesclick"]({target:{closest:s=>s==="[data-do]"?{dataset:{do:act,id},setAttribute(){}}:null}});
const query = value => {
  $("#px-query").value=value;
  events["#v-proxiesinput"]({target:{id:"px-query"}});
  return $("#px-matches").innerHTML;
};
(async()=>{
  for(const layout of ["route","columns","wires"]){
    const html=run("PX_PAGE."+layout+"()");
    assert.match(html,/data-do="find"/);
    assert.match(html,/data-do="mesh"/);
  }
  assert.equal(requests,0);
  await click("mesh");
  assert($("#px-mesh").open);
  const form=$("#px-body").innerHTML;
  assert.match(form,/EasyTier/);
  assert.match(form,/10.20.0.5:1080/);
  assert.match(form,/Webshare/);
  assert.match(form,/Never use Tor for torrents/);
  assert.match(form,/Save and test/);
  assert.equal(calls.length,0);
  await click("webshare");
  assert.deepEqual(calls.pop(),["vpn_site","webshare"]);
  $("#px-user").value="existing";
  await click("tor");
  assert.equal($("#px-at").value,"");
  $("#px-user").value="";
  await click("tor");
  assert.equal($("#px-at").value,"127.0.0.1:9050");
  assert($('#px-body [name=px-kind][value="socks5"]').checked);
  assert.equal(requests,0);
  for (const port of [9050,9150]) {
    tor.port=port;
    assert(!run('pxFits("torrents","two")'));
    assert.equal(await run('pxRoute("torrents","two")'),false);
    assert(!run('PX.edit="two"; PX_PAGE.done()').includes('data-for="torrents"'));
  }
  assert(run('pxFits("torrents","three")'));
  assert(!run('pxFits("torrents","one")'));
  assert(!run('PX.edit="one";PX_PAGE.done()').includes(" checked"));
  assert.equal(calls.length,0);
  await click("find");
  assert.equal(requests,1);
  for(const q of ["desk","10.20","europe","de","Germany","Deutschland"]){
    const html=query(q);
    assert.match(html,/Desk/);
    assert(!html.includes("private-user"));
    assert(!html.includes("Tor"));
  }
  assert.match(query("Brazil"),/No saved proxies/);
  assert.match(query("Americas"),/No saved proxies/);
  assert(!query("").includes("<img"));
  await click("star","one");
  assert.deepEqual([...storage.values()],['["one"]']);
  await click("favorites");
  assert(!query("").includes("Tor"));
  assert.match(query(""),/★ Favorite/);
  await click("assign","two");
  assert(menu.at(-1).off);
  await click("assign","three");
  assert.equal(menu.at(-1).off,false);
  assert.equal(calls.length,0);
  await menu[2].run();
  assert.deepEqual(calls.pop(),["px_use","downloads","three"]);
  await click("star","one");
  assert.match(query(""),/No matching favorites/);
  assert.equal(requests,1);
  assert.equal(calls.length,0);
  console.log("PASS private mesh onboarding, Webshare link, local SOCKS5, country search, favorites and explicit routing");
})().catch(e=>{console.error(e);process.exitCode=1;});
