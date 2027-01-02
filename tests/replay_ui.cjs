"use strict";
// Synthetic DOM and bridge. No real capture devices or native prompts.
const assert=require("node:assert/strict"), fs=require("node:fs"), path=require("node:path"), vm=require("node:vm");
const source=fs.readFileSync(path.join(__dirname,"../web/replay.js"),"utf8");
const nodes={}, storage=new Map(), timers=new Map(), calls=[];
let id=0, shown=true, visibility, release, cancel;
function element(){
  return {
    value:"",hidden:false,children:[],append(child){this.children.push(child);},
    getBoundingClientRect(){return {top:0,left:5,width:140,height:40};},
    setAttribute(k,v){this[k]=v;},contains(n){return this===n;},
    set innerHTML(markup){
      for(const [,key] of markup.matchAll(/ id="rp-([a-z]+)"/g))nodes[key]=element();
      if(nodes.seconds && !nodes.seconds.value)nodes.seconds.value="30";
      if(nodes.trim && !nodes.trim.value)nodes.trim.value="30";
    }
  };
}
const document={
  body:element(),hidden:false,
  getElementById(key){return nodes[key.slice(3)];},
  createElement:element,elementFromPoint:()=>shown?document.body.children[0]:null,
  addEventListener(name,fn){assert.equal(name,"visibilitychange");visibility=fn;}
};
const off={active:false,busy:false,buffered:0};
const on={active:true,busy:false,buffered:14};
const api={
  async replay_start(n,q){calls.push(["start",n,q]);return cancel?{...off,why:"Cancelled"}:on;},
  async replay_stop(){calls.push(["stop"]);return off;},
  async replay_status(v){calls.push(["status",v]);return on;},
  async replay_save(n){calls.push(["save",n]);return new Promise(r=>{release=r;});}
};
function mount(){
  nodes.root=element();document.body.children=[];
  vm.runInNewContext(source,{document,window:{pywebview:{api}},getComputedStyle:()=>({visibility:"visible"}),
    localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)},
    clearTimeout:n=>timers.delete(n),setTimeout:fn=>{timers.set(++id,fn);return id;}});
}
async function tick(){
  assert.equal(timers.size,1);
  const [k,fn]=[...timers][0];timers.delete(k);await fn();
}
(async()=>{
  mount();
  assert.equal(nodes.layout.value,"timeline");
  assert.equal(nodes.save.disabled,true);
  assert.equal(calls.length+timers.size,0);
  cancel=true;await nodes.toggle.onclick();
  assert.equal(nodes.status.textContent,"Cancelled");
  assert.equal(document.body.children[0].hidden,true);
  assert.equal(timers.size,0);
  cancel=false;
  assert(source.includes('<option value="120">120 seconds</option>'));
  nodes.seconds.value="120";nodes.seconds.onchange();
  on.buffered=120;
  for(const [q,cap] of [["low",32],["standard",48],["high",64]]){
    nodes.quality.value=q;nodes.quality.onchange();
    assert(nodes.cost.textContent.includes(cap+" MiB"));
  }
  await nodes.toggle.onclick();assert.deepEqual(calls.at(-1),["start",120,"high"]);
  for(const mode of ["quick","performance","timeline"]){
    nodes.layout.value=mode;nodes.layout.onchange();
    assert.equal(nodes.save.textContent,"Save last 120 s");
    assert.equal(nodes.strip.children.filter(el=>!el.hidden && el.className==="rp-kept").length,120);
    const full=nodes.save.onclick();
    assert.deepEqual(calls.at(-1),["save",120]);
    release({...on,path:"long.mp4"});await full;
  }
  nodes.trim.value="119";nodes.trim.oninput();
  assert.equal(nodes.strip.children.filter(el=>el.className==="rp-kept").length,119);
  await nodes.end.onclick();
  on.buffered=14;
  nodes.seconds.value="15";nodes.seconds.onchange();
  nodes.quality.value="high";nodes.quality.onchange();
  assert.match(nodes.mb.textContent,/7\.5 MB/);
  await nodes.toggle.onclick();assert.deepEqual(calls.at(-1),["start",15,"high"]);
  assert(nodes.quality.disabled);
  assert.equal(document.body.children[0].hidden,false);
  assert.equal(nodes.save.textContent,"Save last 14 s");
  nodes.trim.value="6";nodes.trim.oninput();
  const save=nodes.save.onclick();
  assert.deepEqual(calls.at(-1),["save",6]);
  assert.equal(nodes.save.disabled,true);
  await tick();assert.deepEqual(calls.at(-1),["status",true]);
  release({...on,path:"example.mp4"});await save;
  assert.match(nodes.status.textContent,/example.mp4/);
  nodes.layout.value="performance";nodes.layout.onchange();
  assert(!nodes.budget.hidden && nodes.timeline.hidden);
  nodes.layout.value="quick";nodes.layout.onchange();
  assert(nodes.budget.hidden && nodes.timeline.hidden);
  const pending=nodes.save.onclick();
  await nodes.end.onclick();
  release(on);await pending;
  assert(nodes.save.disabled && document.body.children[0].hidden && !timers.size);
  mount();assert.equal(nodes.layout.value,"quick");
  await nodes.toggle.onclick();shown=false;await tick();
  assert.deepEqual(calls.at(-1),["stop"]);
  assert.equal(timers.size,0);
  shown=true;await nodes.toggle.onclick();document.hidden=true;visibility();
  await new Promise(resolve=>setImmediate(resolve));
  assert.deepEqual(calls.at(-1),["stop"]);
  assert.equal(timers.size,0);
  console.log("PASS replay layouts, no autostart, consent cancellation, hidden stop, save races, heartbeat");
})().catch(e=>{console.error(e);process.exitCode=1;});
