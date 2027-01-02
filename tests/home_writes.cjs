"use strict";
// Simulate three consecutive 45-second Home windows. Count attempted DOM
// writes and locale formatting, not wall time, browser CPU or GPU paints.
const assert = require("node:assert/strict"), vm = require("node:vm");
const fs = require("node:fs"), path = require("node:path");
function part(file, start, end) {
  const js = fs.readFileSync(path.join(__dirname, "../web", file+".js"),"utf8");
  const i = js.indexOf(start), j = js.indexOf(end,i);
  assert.ok(i>=0 && j>i);
  return js.slice(i,j);
}
let writes=0, formats=0, reads=0, now=0, offset=0;
function track(fields={}) {
  return new Proxy(fields, {set(obj,key,value){ writes++; obj[key]=value; return true; }});
}
const nodes = {};
function $(id, parent) {
  const key=(parent?.key||"")+id;
  if(nodes[key])return nodes[key];
  const props={}, attrs={}, label=track({textContent:""});
  return nodes[key]=track({key, dataset:track(), min:id==="#h-vib"?50:0, value:"0",
    parentNode:track({hidden:false,querySelector:()=>label}),
    style:{getPropertyValue:k=>props[k],setProperty(k,v){writes++;props[k]=String(v);}},
    classList:{toggle(){},contains:()=>false},querySelector:()=>label,
    getAttribute:k=>attrs[k],setAttribute(k,v){writes++;attrs[k]=String(v);}});
}
const device={volume:30,vib:60,dnd:{supported:true,enabled:false}};
const ctx={$,esc:String, tab:"overview",document:{hidden:false,activeElement:$("#h-sound")},
  api:{async home_controls(){reads++;return device;}},performance:{now:()=>now},clearTimeout(){},
  S:{version:"1",status:"off",running:true,kpi:{cpu:2}},L:{clock:true},weather:null,
  navigator:{language:"en-US"},Date:class extends Date{
    constructor(){super(now);}
    getTimezoneOffset(){return offset;}
    toLocaleTimeString(){formats++;return String(now/60000|0);}
    toLocaleDateString(){formats++;return "Friday";}
  }};
const code=[
  part("app","const setVal =", "const call ="),
  part("app","function renderHeader()", "function renderKpis()"),
  part("app","function showDashboard(", "const dashboardVisible"),
  part("dashboard","function pulse(", "function order("),
  'const Dashboard={pulse}, app=$(".app"), ctl=$("#h-ctl");',
  part("home","const say = (el,", "function render()"),
  part("home","const put = (id,", "const send = (id,"),
  part("look","function clock()", "let clkT ="),
  "({renderHeader,showDashboard,readControls,put,clock})"
];
const ui=vm.runInNewContext(code.join("\n"),ctx);
(async()=>{
  const radio={link:"Connected",bluetooth:"on"};
  async function step(){
    ui.clock(); ui.renderHeader();
    if(now%10000===0)await ui.readControls();
    if(now%15000===0)ui.showDashboard(radio);
  }
  await step();
  writes=formats=0;
  for(now=5000;now<=135000;now+=5000)await step();
  console.log("135 s synthetic Home after warmup:",{writes,formats,reads});
  assert.equal(reads,14);
  assert.equal(writes,4); // setVal updates dataset.v and innerHTML on two minute changes.
  assert.equal(formats,4);
  ctx.weather={temp:10};ui.clock();assert.match($("#h-clock").innerHTML,/50°/);
  offset=60;ui.clock();assert.equal(formats,8);
  ctx.document.hidden=true;ui.clock();await ui.readControls();assert.equal(reads,14);
  ctx.document.hidden=false;
  ctx.S.status="on";ctx.S.live=true;ctx.S.kpi.cpu=85;ctx.S.update={version:"2"};
  ui.renderHeader();
  assert.equal($("#pill").style.getPropertyValue("--period"),"1.8s");
  assert.equal($("#pill").className,"pill accent");
  assert.equal($("#upd-pill").hidden,false);
  ui.showDashboard({bluetooth:"off"});assert.equal($("#dash-bluetooth").dataset.state,"off");
  device.dnd.enabled=true;device.vib=null;device.mute=true;await ui.readControls();
  assert.equal($("#h-dnd").getAttribute("aria-pressed"),"true");
  assert.equal($("#h-vib").parentNode.hidden,true);
  const sound=$("#h-sound");
  assert.equal(sound.parentNode.querySelector("small").textContent,"Muted");
  sound.value="55";ui.put("sound",55,"55%");
  assert.equal(sound.style.getPropertyValue("--v"),"0.55");
  assert.equal(ctx.document.activeElement,sound);
})().catch(error=>{console.error(error);process.exitCode=1;});
