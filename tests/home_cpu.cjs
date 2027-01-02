"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const source = name => fs.readFileSync(path.join(__dirname, "../web", name + ".js"), "utf8");

async function media() {
  const timers = new Map(), pending = [], keys = {dataset:{source:"player"}, addEventListener(type, fn){this[type]=fn;}};
  const elements = {".app":{dataset:{view:"overview"}}, "#np":{hidden:true}, ".np-b":keys, img:{removeAttribute(){}}};
  const document = {addEventListener(type, fn){this[type]=fn;}};
  let resolveAction, seq=0;
  const context = {
    document, window:{Look:{L:{top:true}}}, addEventListener(type, fn){document[type]=fn;},
    $:s=>elements[s] || {addEventListener(){}},
    setTimeout(fn,ms){timers.set(++seq,{fn,ms});return seq;},clearTimeout(id){timers.delete(id);},
    api:{playback(){return new Promise(resolve=>pending.push(resolve));}},
    busy(b,fn){context.action=fn();},
    call(...args){assert.deepEqual(args,["playback","pause","player"]);return new Promise(resolve=>resolveAction=resolve);}
  };
  const top = vm.runInNewContext(source("home").split("const Home =")[0]+"\nTop",context);
  const first=top.read();
  document.focus();
  document.visibilitychange();
  assert.equal(pending.length,1);
  document.hidden=true;
  document.visibilitychange();
  document.hidden=false;
  const second=document.visibilitychange();
  pending.shift()(null);
  await first;
  document.focus();
  assert.equal(pending.length,1,"old completion cannot clear current read");
  keys.click({target:{closest:()=>({dataset:{play:"pause"}})}});
  pending.shift()(null);
  await second;
  document.focus();
  assert.equal(pending.length,0);
  resolveAction();
  await context.action;
  assert.deepEqual([...timers.values()].map(t=>t.ms),[350]);
  const refresh=[...timers.values()][0].fn();
  pending.shift()(null);
  await refresh;
  assert.deepEqual([...timers.values()].map(t=>t.ms),[10000]);
}

async function memory(modern){
  const rows=[{label:"Example",ram:3,n:1}];
  let html="", now=0, calls=0, writes=0, removes=0, fail=false;
  function sample(){calls++;if(fail)throw Error("offline");return rows;}
  const api=modern?{async home_memory(){return sample();}}:{async apps(){return {apps:[],system:sample()};}};
  const ctx={api,window:{pywebview:{api}},performance:{now:()=>now},document:{},tab:"overview",
    memory:{offsetWidth:100,insertAdjacentHTML(pos,value){html=value;writes++;}},
    $$:()=>[{remove(){removes++;}}],icon:()=>"",esc:String,fmtMB:Math.round};
  const js=source("workspace");
  const body=js.slice(js.indexOf("async function memoryRows()"),js.indexOf("function chart("));
  const read=vm.runInNewContext("let pending=false,lastRead=-Infinity;"+body+";memoryRows",ctx);
  await read();
  assert.match(html,/Example.*3072/);
  rows[0].ram+=0.00001; // Still 3072 MB at the displayed precision.
  for(let n=0;n<4;n++){now+=15000;await read();}
  assert.equal(calls,5,"keep sampling visible memory every 15 seconds");
  assert.deepEqual([writes,removes],[1,1],"unchanged memory display keeps the original nodes");
  rows[0].n=2;now+=15000;await read();
  assert.match(html,/2 processes/);
  fail=true;now+=15000;await read();
  assert.match(html,/unavailable/);
  now+=15000;await read();
  assert.equal(writes,3,"same error does not rebuild the panel");
  fail=false;now+=15000;await read();
  assert.match(html,/Example.*2 processes/);
  assert.equal(writes,4,"restore previous rows after error");
}
{
  const sourceCode=source("workspace");
  const js=sourceCode.slice(sourceCode.indexOf("function chart("),sourceCode.indexOf("function place("));
  const HIST={cpu:[3,4,4],gpu:[],ram:[8,8,8]};
  let paints=0, presses=0, grid="grey";
  const ctx={clearRect(){paints++;},setLineDash(){},beginPath(){},moveTo(){},lineTo(){},stroke(){},fill(){},arc(){}};
  const css={color:"blue",getPropertyValue:()=>grid};
  const canvas={getContext:()=>ctx}, boxes={};
  function $(s){
    if(s==="canvas")return canvas;
    return boxes[s]??={
      getAttribute(){return this.pressed;},
      setAttribute(k,v){this.pressed=v;presses++;}
    };
  }
  const context={HIST,HMAX:3,metric:"cpu",stats:{},getComputedStyle:()=>css,Path2D:class{lineTo(){}},
    document:{},tab:"overview",frame:{matches:()=>true},strip:{dataset:{}},NOW:null,Look:{L:{read:true,top:true}},
    S:{kpi:{cpu:4,ram:8}},meters:[["cpu"],["gpu"],["ram"]],$,memoryRows(){},say(){}};
  const read=vm.runInNewContext(js+";readings",context);
  read();
  for(let n=0;n<12;n++)read();
  assert.equal(paints,1,"no repaint for twelve identical histories");
  assert.equal(presses,3,"no repeated metric selection writes");
  HIST.cpu.shift();HIST.cpu.push(4);read();
  assert.equal(paints,2,"same latest value, changed history");
  css.color="red";read();grid="black";read();
  assert.equal(paints,4,"theme and grid changes repaint");
  context.metric="gpu";read();read();
  assert.equal(paints,5,"missing GPU clears old graph once");
  assert.equal(presses,5,"only old and new selections change");
  HIST.gpu.push(0);context.S.kpi.gpu={load:0};read();
  assert.equal(paints,6,"zero GPU load is a reading");
}
async function chips() {
  const app = source("app");
  const sourceCode = app.slice(app.indexOf("async function loadNow()"), app.indexOf("function syncHomeControls()"));
  const calls = [];
  let open = false;
  const nodes = {
    ".app": {classList:{contains:name => name === "tools-on" && open}},
    "#tools": {inert:false}, "#now": {getClientRects:() => [{}]}
  };
  const ctx = {document:{hidden:false}, performance:{now:()=>1000}, $:s=>nodes[s],
    call:async (...args)=>{calls.push(args);return {};}, renderNow(){}};
  const load = vm.runInNewContext(sourceCode+";loadNow",ctx);
  await load();
  open=true;
  await load();
  const mouse = nodes['#now [data-now="mouse"]'] = {hidden:true,getClientRects:()=>[{}]};
  await load();
  mouse.hidden=false;
  await load();
  nodes["#tools"].inert=true;
  await load();
  nodes["#tools"].inert=false;
  ctx.document.hidden=true;
  await load();
  assert.deepEqual(calls, [["now",false,false],["now",true,true],["now",true,false],
    ["now",true,true],["now",false,false],["now",false,false]]);
  assert.match(source("shell"), /if \(on && api\) loadNow\(\)/);
}
Promise.all([media(),memory(true),memory(false),chips()]).then(()=>console.log("Home polling passed"));

// Exercise the real timer with a monotonic clock, active work and tray hiding.
{
  const app=source("app");
  const start=app.indexOf("const syncNowTimer =");
  const end=app.indexOf('document.addEventListener("visibilitychange"',start);
  assert.ok(start>=0 && end>start);
  let timer, calls=0, now=0;
  function loadNow(){loadNow.lastRead=now; calls++;}
  const ctx={loadNow,document:{hidden:false},performance:{now:()=>now},S:{status:"off",jobs:[]},tab:"overview",
    clearInterval(){timer=null;},setInterval(fn,ms){assert.equal(ms,4000);timer=fn;return 1;}};
  const sync=vm.runInNewContext("let nowTimer;"+app.slice(start,end)+";syncNowTimer",ctx);
  sync(); loadNow(); now=4000; timer(); assert.equal(calls,1);
  now=8000; timer(); assert.equal(calls,2);
  ctx.S.status="on"; now=12000; timer(); assert.equal(calls,3);
  ctx.S.status="off"; ctx.S.jobs=[{}]; now=16000; timer(); assert.equal(calls,4);
  ctx.document.hidden=true; sync(); assert.equal(timer,null);
}
