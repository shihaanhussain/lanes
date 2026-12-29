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
})().catch(e=>{console.error(e);process.exitCode=1;});
