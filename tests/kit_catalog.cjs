"use strict";
// Reproduce the per-request worker lifecycle and catch stale registrations.
const fs=require("node:fs"),path=require("node:path"),vm=require("node:vm"),assert=require("node:assert/strict");
async function send(data){
  let reply;
  const imports=[];
  const context=vm.createContext({postMessage:r=>reply=r,crypto:require("node:crypto").webcrypto,
    TextEncoder,TextDecoder,URL,URLSearchParams,Blob,File,atob,btoa,Response,CompressionStream,DecompressionStream,
    importScripts(...files){for(const name of files){
      imports.push(name);
      vm.runInContext(fs.readFileSync(path.join(__dirname,"../web",name),"utf8"),context,{filename:name});
    }}
  });
  context.onmessage=null;
  context.importScripts("kit_worker.js");
  await context.onmessage({data});
  return {reply,imports};
}
(async()=>{
  const {reply:{list}}=await send({list:true});
  const unique=new Set(list.map(t=>t.category+"/"+t.name));
  assert.equal(unique.size,list.length);
  assert.equal(new Set(list.map(t=>t.category)).size,12);
  for(const tool of list){
    const {reply,imports}=await send({...tool,text:""});
    assert.notEqual(reply.error,"Select a tool.",tool.name);
    assert.ok(imports.length<=3);
    if(tool.accept) assert.equal(reply.error,"Choose a file first.");
  }
  const run=(name,text)=>send({...list.find(t=>t.name===name),text});
  assert.equal((await run("Uppercase","hello")).reply.text,"HELLO");
  assert.equal((await run("Random password","32")).reply.text.length,32);
  assert.equal((await run("Random identifiers","3")).reply.text.split("\n").length,3);
  assert.ok((await run("Uppercase","x".repeat(262145))).reply.error);
  const chart = text=>run("CSV bar chart",text).then(r=>r.reply);
  const schema = text=>run("JSON to JSON Schema",text).then(r=>r.reply);
  assert.equal((await chart('City,Count\n"A,B",0\nC,10')).text,"City / Count\nA,B |  0\nC   | "+"█".repeat(32)+" 10");
  assert.ok((await chart("x,y\na,0")).text.endsWith(" 0"));
  for(const v of ["-1","Infinity","","1e999"])assert.ok((await chart("x,y\na,"+v)).error);
  const inferred=JSON.parse((await schema('[{"__proto__":1,"a":true},{"__proto__":null},[],3]')).text);
  assert.deepEqual(inferred.items.required,["__proto__"]);
  assert.deepEqual(inferred.items.properties.__proto__.type,["number","null"]);
  assert.deepEqual(inferred.items.type,["object","array","number"]);
  assert.equal(JSON.parse((await schema("[]")).text).items,undefined);
  for (const bad of ["{","[".repeat(26)+"1"+"]".repeat(26),JSON.stringify(Object.fromEntries(Array.from({length:1001},(_,i)=>[i,i])))])
    assert.ok((await schema(bad)).error);
  console.log("PASS",list.length,"unique tools in 12 categories. At most two family modules per job.");
  if(process.argv.includes("--list"))for(const c of [...new Set(list.map(t=>t.category))].sort()){
    const names=list.filter(t=>t.category===c).map(t=>t.name);
    console.log("## "+c+" ("+names.length+")\n\n"+names.join(" · ")+"\n");
  }
})().catch(e=>{console.error(e);process.exitCode=1});
