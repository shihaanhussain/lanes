"use strict";
// Isolated Quick Search contract. No browser, desktop, file indexing or live bridge.
const assert=require("node:assert/strict");
const fs=require("node:fs"),vm=require("node:vm");
const src=fs.readFileSync(require("node:path").join(__dirname,"../web/app.js"),"utf8");
const code=src.match(/^const esc = .*$/m)[0]+"\n"+src.slice(src.indexOf("const TAB_NAMES ="),src.indexOf("let actionKeys;"));
function node(){
  return {attrs:{},classList:{add(){},remove(){}},focus(){this.focused=true;},
    setAttribute(k,v){this.attrs[k]=v;},removeAttribute(k){delete this.attrs[k];},scrollIntoView(){}};
}
const controls={},filters={},status={},preview={};
let workers=0,scans=0,unmounts=0,writes=0,input,list,cancel,bg,ran;
const timers=new Set();
const ctx={
  S:{modes:[]},NOW:null,window:{Worksets:{commands:()=>[{label:"Worksets",kind:"Action",run(){ran="worksets";}},
    {label:'Workset <img title="A&B">',kind:"Action",run(){ran="custom";}}]}},
  shellGo(){},openSection(){},fxPower(){ran="backups";},fxLocks(){ran="locks";},
  $$:()=>[],icon:()=>"",
  document:{createElement(){
    input=node();list={children:[],set innerHTML(v){
      ++writes;this.html=v;this.children=Array.from(v.matchAll(/data-i="/g),node);
    }};
    return {};
  }},
  $(s,owner){
    if(s.startsWith("#search-choices"))return {dataset:{searchLayout:"preview"}};
    if(s.startsWith("#bk-"))return controls[s]??=node();
    if(s===".srch-bg input")return bg?input:null;
    if(s===".on")return owner.children.find(c=>c.attrs["aria-selected"]==="true")||owner.children[0];
    return {"input":input,".srch-list":list,".qs-preview":preview,".qs-filters":filters,".qs-foot [role=status]":status}[s];
  },
  mountModal(element,finish,focus){bg=element;cancel=finish;focus.focus();return ()=>{bg=null;unmounts++;};},
  api:{quick_apps(){scans++;return Promise.resolve([]);}},
  Worker:class{constructor(){workers++;}postMessage(){this.onmessage({data:{list:[]}});}terminate(){}},
  setTimeout(fn){timers.add(fn);return fn;},clearTimeout(fn){timers.delete(fn);}
};
vm.createContext(ctx);
const orig=ctx.document.createElement;
ctx.document.createElement=()=>{const el=orig();input.value="";return el;};
vm.runInContext(code,ctx);
function press(key,extra={}){return input.onkeydown({key,preventDefault(){},...extra});}
function category(name){
  const b={...node(),textContent:name};
  b.parentNode={children:[b]};
  filters.onclick({target:{closest:()=>b}});
}
function query(text){input.value=text;input.oninput();}
for(let i=0;i<40;i++){
  ctx.window.requestQuickSearch();
  assert.equal(input.focused,true);
  const before=writes;
  for(let j=0;j<10;j++)press("ArrowDown");
  assert.equal(writes,before,"arrow keys rebuilt list");
  assert.equal(input.attrs["aria-activedescendant"],"srch-opt-10");
  assert.equal(list.children[10].attrs["aria-selected"],"true");
  press("Enter",{isComposing:true});assert.ok(bg);
  cancel();
}
assert.deepEqual([scans,workers,unmounts,timers.size],[0,0,40,0]);
ctx.window.requestQuickSearch();
assert.equal(input.attrs["aria-expanded"],"true");
list.onpointerdown({target:{closest:()=>({dataset:{i:"2"}})},button:0,pointerType:"mouse",preventDefault(){}});
assert.equal(input.attrs["aria-activedescendant"],"srch-opt-2");
assert.equal(list.children[2].attrs["aria-selected"],"true");
category("Files");query("x");
assert.equal(input.attrs["aria-expanded"],"false");
assert.equal(input.attrs["aria-activedescendant"],undefined);
assert.match(status.textContent,/two characters/);
category("Settings");query("img title");
assert.equal(status.textContent,"1 result");
for(const html of [list.html,preview.innerHTML]){
  assert.ok(!html.includes("<img"));
  assert.ok(html.includes("&lt;img title=&quot;A&amp;B&quot;&gt;"));
}
press("Enter");assert.equal(ran,"custom");
for(const [label,expected] of [["Daily backup","#bk-daily"],["Recover sessions","#bk-recover"],
  ["Restore","#bk-in"],["Backups","backups"],["File locks","locks"],["Worksets","worksets"]]){
  ctx.window.requestQuickSearch();category("Settings");query(label);press("Enter");
  assert.equal(bg,null);
  if(expected.startsWith("#"))assert.equal(controls[expected]?.focused,true,label);
  else assert.equal(ran,expected,label);
}
assert.deepEqual([scans,workers,timers.size],[0,0,0]);
for(let i=0;i<2;i++){
  ctx.window.requestQuickSearch();
  category("Toolbox");category("Apps");category("All");query("xyz");query("xyzz");
  assert.equal(timers.size,1);
  cancel();
  assert.equal(timers.size,0);
}
assert.deepEqual([scans,workers],[2,1],"scan once per search, load static tools once per page");
const panels = {
  studio:"Automation Studio", profiles:"Smart Profiles", timeline:"Performance Timeline",
  workspace:"Workspace Plus", alerts:"Notification Centre", recovery:"Recovery Centre 2.0",
  replace:"App Replacement Advisor"
};
for (const key of Object.keys(panels)) ctx.window["Lanes220_"+key] = {
  available: () => true, open: () => { ran = key; }
};
for (const [key,label] of Object.entries(panels)) {
  ran = null;
  ctx.window.requestQuickSearch();
  category("Toolbox"); query(label);
  assert.equal(ran,null,"Typing must not open "+label);
  press("Enter");
  assert.equal(ran,key,label);
  assert.equal(bg,null);
}
ctx.window.Lanes220_profiles.available = () => false;
assert.ok(!ctx.searchItems().some(h=>h.label==="Smart Profiles"));
console.log("Quick Search passed: 40 empty opens, 400 arrow presses, 13 destinations, lazy sources and cleanup");
