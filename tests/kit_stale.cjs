"use strict";
const vm=require("node:vm"), fs=require("node:fs"), path=require("node:path"), assert=require("node:assert/strict");
const nodes=new Map();
const el=id=>{
  if(!nodes.has(id))nodes.set(id,{files:[],value:"",hidden:true,children:[],dataset:{},classList:{toggle(){}},
    addEventListener(){},scrollIntoView(){},focus(){}});
  return nodes.get(id);
};
let finish, worker;
const context={
  document:{getElementById:id=>el(id.slice(4))},window:{pendingTool:"PDF/Rotate"},
  icon:()=>"",esc:s=>s, setTimeout,clearTimeout, Blob,atob,
  Worker:class{constructor(){worker=this;}postMessage(){}terminate(){this.stopped=true;}},
  FileReader:class{readAsDataURL(){this.result="data:application/pdf;base64,YQ==";this.onload();}},
  api:{toolbox_pdf:()=>new Promise(resolve=>{finish=resolve;})}
};
vm.runInNewContext(fs.readFileSync(path.join(__dirname,"../web/kit.js"),"utf8"),context);
(async()=>{
  context.window.openToolbox();
  worker.onmessage({data:{list:[{id:0,group:"nativePdf",category:"PDF",name:"Rotate",operation:"rotate",accept:".pdf"}]}});
  el("file").files=[{name:"sample.pdf",size:1}];
  el("input").value="90";
  const pending=el("run").onclick();
  await new Promise(resolve=>setImmediate(resolve));
  el("input").value="180";
  el("input").oninput();
  finish({encoded:"YQ==",name:"rotation.pdf"});
  await pending;
  assert.equal(el("save").hidden,true);
  assert.equal(el("status").textContent,"");
  assert.equal(el("run").disabled,false);
  console.log("PASS changed PDF options discard a stale bridge reply");
  nodes.clear();
  const writes=[];
  context.window={pendingTool:"Security/Random password"};
  context.api.toolbox_copy_generated=async value=>{writes.push(value);return true;};
  context.navigator={clipboard:{writeText:()=>{throw Error("Unexpected browser clipboard");}}};
  vm.runInNewContext(fs.readFileSync(path.join(__dirname,"../web/kit.js"),"utf8"),context);
  context.window.openToolbox();
  worker.onmessage({data:{list:[{id:0,group:"core",category:"Security",name:"Random password"}]}});
  el("run").onclick();
  worker.onmessage({data:{text:"SYNTHETIC_ONLY_1"}});
  await el("copy").onclick();
  assert.match(el("status").textContent,/history/);
  el("output").selectionStart=1;
  el("output").selectionEnd=4;
  let prevented=false;
  el("output").oncopy({preventDefault(){prevented=true;}});
  assert.ok(prevented);
  assert.deepEqual(writes,["SYNTHETIC_ONLY_1","YNT"]);
  context.api.toolbox_copy_generated=async()=>{throw Error("busy");};
  await el("copy").onclick();
  assert.match(el("status").textContent,/failed/);
  console.log("PASS password copies use the private writer and fail closed");
})().catch(e=>{console.error(e);process.exitCode=1;});
