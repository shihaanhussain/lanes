"use strict";
// Each invocation uses the actual one-shot Toolbox worker loader.
const assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path"),vm=require("node:vm");
const calls=[];
let canvas,fail=false;
class SampleCanvas {
  constructor(w,h){this.width=w; this.height=h; canvas=this;}
  getContext(kind){
    assert.equal(kind,"2d");
    return {fillRect(){},fillText(text,x,y){calls.push({text,x,y,font:this.font});}};
  }
  async convertToBlob(options){
    if(fail)throw Error("encode failed");
    return new Blob(["fixture"],{type:options.type});
  }
}
async function run(text){
  let reply;
  const context=vm.createContext({
    onmessage:null,postMessage:value=>reply=value,OffscreenCanvas:SampleCanvas,Blob,
    importScripts(...files){
      for(const file of files){
        assert.ok(["kit_worker.js","kit_design.js"].includes(file));
        vm.runInContext(fs.readFileSync(path.join(__dirname,"../web",file),"utf8"),context);
      }
    }
  });
  context.importScripts("kit_worker.js");
  await context.onmessage({data:{group:"design",category:"Design",name:"Font pairing",text}});
  return reply;
}
(async()=>{
  const styles=["editorial","interface","technical","presentation","classic","typewriter"];
  const snippets=[];
  for(const style of styles){
    const {text}=await run(style.toUpperCase()+" ");
    assert.ok(text.includes(".pair-"+style+" {"));
    assert.ok(text.includes(".pair-"+style+" :is(h1, h2, h3)"));
    assert.match(text,/font: 400 1rem\/1\.5 .+, (sans-serif|serif);/);
    assert.match(text,/font: 700 2rem\/1\.2 .+, (sans-serif|serif|monospace);/);
    assert.doesNotMatch(text,/url\(|@import|https?:/i);
    snippets.push(text);
  }
  for(const bad of ["", "constructor", "__proto__", "classic;}", "x".repeat(65), "url(data:abc)", "preview extra"]){
    assert.ok((await run(bad)).error);
    assert.equal(canvas,undefined);
  }
  const {name,blob}=await run("preview");
  assert.equal(name,"font-pairings.png");
  assert.equal(blob.type,"image/png");
  assert.equal(calls.length,30);
  styles.forEach((style,i)=>{
    const [label,heading,body]=calls.slice(i*5);
    assert.equal(label.text,style.toUpperCase());
    assert.ok(snippets[i].includes(heading.font.slice("bold 48px ".length)));
    assert.ok(snippets[i].includes(body.font.slice("24px ".length)));
    assert.ok(label.x===heading.x && label.y<heading.y && heading.y<body.y);
  });
  assert.equal(canvas.width*canvas.height,1);
  fail=true;
  assert.ok((await run("preview")).error);
  assert.equal(canvas.width*canvas.height,1);
  console.log("PASS six local CSS pairings, invalid input, matching specimen stacks and cleanup");
})().catch(e=>{console.error(e);process.exitCode=1;});
