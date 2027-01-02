// Exercise the first inline script without loading Lanes or any user profile.
"use strict";
const fs = require("node:fs"), vm = require("node:vm"), assert = require("node:assert/strict");
const path = require("node:path");
const html = fs.readFileSync(path.join(__dirname,"../web/index.html"),"utf8");
const script = /<script>([\s\S]*?)<\/script>/.exec(html);
assert(script && script.index < html.indexOf("<link"), "diagnostics must precede styles and scripts");
function boot(){
  const handlers = {};
  const w = {addEventListener(type,fn,capture){
    if(type==="error")assert.equal(capture,true);
    handlers[type]=fn;
  }};
  vm.runInNewContext(script[1], {window:w});
  assert.equal(w.lanesPageFault,false);
  return (type,tag,expected)=>{
    handlers[type]({target:tag?{tagName:tag,rel:"stylesheet"}:w,
                    message:"private exception",reason:"private rejection"});
    assert.equal(w.lanesPageFault,expected);
    assert(!JSON.stringify(w).includes("private"));
  };
}
for(const tag of ["SCRIPT","LINK",null]){
  const send=boot();
  send("error","IMG",false);
  send("error",tag,true);
  send("error","IMG",true);
}
boot()("unhandledrejection",null,true);
console.log("PASS startup script, stylesheet, runtime and promise failures, optional images and no error content retained");

// Verify actual browser event targets and event ordering, including rejected promises.
const os = require("node:os"), {spawnSync}=require("node:child_process");
const {pathToFileURL}=require("node:url");
const browser=[process.env.LANES_STUDIO_BROWSER,"C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
  "C:/Program Files/Google/Chrome/Application/chrome.exe"].find(file=>file&&fs.existsSync(file));
assert(browser,"The startup check needs Edge or Chrome.");
const base=fs.realpathSync(os.tmpdir());
const root=fs.realpathSync(fs.mkdtempSync(path.join(base,"lanes-early-errors-")));
assert.equal(path.dirname(root),base);
try{
  const cases = ["",'<img src="no-image.png">','<link rel="stylesheet" href="missing.css">',
    '<script src="missing.js"></script>','<script>throw Error("test")</script>',
    '<script>Promise.reject(Error("test"))</script>'];
  const page=path.join(root,"index.html");
  const fixtures=cases.map((body,i)=>{
    const name=i+".html";
    fs.writeFileSync(path.join(root,name),"<!doctype html>"+script[0]+body+
      '<script>addEventListener("load",()=>setTimeout(()=>parent.postMessage(['+i+',window.lanesPageFault],"*"),100))</script>');
    return '<iframe src="'+name+'"></iframe>';
  });
  fs.writeFileSync(page,'<!doctype html><body><script>const states=[]; addEventListener("message",e=>{states[e.data[0]]=e.data[1];document.body.dataset.results=JSON.stringify(states)})</script>'+fixtures.join(""));
  const result=spawnSync(browser,["--headless=new","--no-first-run","--no-default-browser-check",
    "--disable-background-networking","--disable-sync","--disable-component-update","--disable-gpu",
    "--virtual-time-budget=3500","--dump-dom","--user-data-dir="+path.join(root,"profile"),
    pathToFileURL(page).href],{timeout:30000,windowsHide:true,encoding:"utf8"});
  if(result.error)throw result.error;
  assert.equal(result.status,0);
  assert.equal(result.stdout.match(/data-results="([^"]*)"/)?.[1],"[false,false,true,true,true,true]");
  console.log("PASS six isolated browser startup cases");
}finally{
  fs.rmSync(root,{recursive:true,force:true,maxRetries:6,retryDelay:200});
}
