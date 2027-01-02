/* Recording import through the actual Write DOM. No microphone, picker or recording. */
"use strict";
const assert=require("node:assert/strict");
const fs=require("node:fs"), os=require("node:os"), path=require("node:path");
const {spawnSync}=require("node:child_process");
const {pathToFileURL}=require("node:url");
const browser=[process.env.LANES_STUDIO_BROWSER,"C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
  "C:/Program Files/Google/Chrome/Application/chrome.exe"].find(file=>file&&fs.existsSync(file));
assert(browser,"Install Edge or Chrome for the Write recording UI test.");

async function exercise(){
  const el=id=>document.getElementById("lw-"+id);
  const check=(ok,why)=>{if(!ok)throw Error(why);};
  const flush=()=>new Promise(resolve=>setTimeout(resolve,0));
  const input=text=>{el("text").value=text;el("text").dispatchEvent(new Event("input"));};
  const draft=()=>el("text").value;
  const cards=()=>el("list").children.length;
  const prepared=new Map(), stopped=new Set();
  let id, answer, heard=0, files=0, checked=0;
  window.pywebview={api:{
    write_prepare(key,type){prepared.set(key,type);return true;},
    write_transcribe(key,region){
      check(region===el("region").value,"recording language");
      check(prepared.get(key)==="recording","missing file-only ticket");
      files++;id=key;return answer;
    },
    write_listen(key,region){
      check(region==="ca","dictation language");
      check(prepared.has(key)&&prepared.get(key)===undefined,"unexpected microphone ticket");
      heard++;return {ok:true,text:"Dictated",recognizer:"en-US"};
    },
    write_cancel(key){stopped.add(key);return true;},
    write_review(text,spoken){
      checked++;
      check(spoken,"spoken text not selected");
      const start=text.indexOf("teh");
      return {ok:true,items:start<0?[]:[{original:"teh",start,end:start+3,replacement:"the",reason:"Typo",category:"Spelling"}]};
    }
  }};
  el("region").value="gb";
  check(el("layout").value==="review","default layout");
  for(const layout of ["review","inline","compare"]){
    el("layout").value=layout;el("layout").dispatchEvent(new Event("change"));
    input("My draft.");
    answer={ok:true,text:"Send teh file."};
    await el("audio").onclick();await flush();
    check(draft()==="My draft. Send teh file."&&cards()===1,layout+" append and review");
    check(el("root").dataset.layout===layout,"layout changed");
    if(layout==="compare")check(el("preview").textContent.includes("Send the file."),"comparison");
    if(layout==="inline")check(el("inline").querySelector("button")?.textContent==="teh","inline suggestion");
    check(el("root").scrollWidth<=el("root").clientWidth+1,"toolbar overflow");
    answer={ok:false,error:"Transcription cancelled."};
    await el("audio").onclick();
    check(cards()===1&&draft()==="My draft. Send teh file."&&el("status").textContent===answer.error,"chooser cancellation");
    el("undo").click();
    check(draft()==="My draft.","undo import");
  }
  check(heard===0&&files===6&&checked===3,"unexpected microphone or duplicate call");
  for(const action of ["cancel","hide","edit","clear"]){
    let complete;
    answer=new Promise(resolve=>{complete=resolve;});
    const pending=el("audio").onclick();await flush();
    check(el("mic").disabled&&el("audio").textContent==="Cancel transcription"&&window.lanesWriteBusy,"in-flight UI");
    const key=id;
    if(action==="cancel")el("audio").click();
    if(action==="hide")window.dispatchEvent(new Event("lanes-media-hide"));
    if(action==="edit")input("Revised");
    if(action==="clear")el("clear").click();
    await flush();check(stopped.has(key),"did not stop "+action);
    complete({ok:true,text:"Stale"});await pending;
    check(!draft().includes("Stale")&&!el("mic").disabled&&!el("audio").disabled,"late result after "+action);
  }
  check(!window.lanesWriteBusy,"clear must release tray guard");
  const help=el("help").textContent;
  check(help.includes("60 minutes")&&help.includes("64 MiB"),"recording duration or file size limit missing");
  input("");
  const editor=el("text");
  check(editor.maxLength===36000,"desktop textarea limit");
  const paste=text=>{
    let blocked=false;
    editor.onpaste({clipboardData:{getData:()=>text},preventDefault:()=>{blocked=true;}});
    return blocked;
  };
  input("x".repeat(35997));
  check(!paste("\r\n🚀")&&paste("\r\n🚀x"),"normalized paste and emoji boundary");
  editor.setSelectionRange(0,1);
  check(!paste("\r\n🚀x"),"selected text was double counted");
  input("");
  const normalReview=window.pywebview.api.write_review;
  window.pywebview.api.write_review=()=>({ok:true,items:[{original:"a",start:0,end:1,replacement:"an",reason:"Article",category:"Grammar"}]});
  answer={ok:true,text:"a".repeat(36000)};
  await el("audio").onclick();await flush();
  el("list").querySelector(".lw-accept").click();
  check(draft()===answer.text&&cards()===1&&el("status").textContent.includes("36,000"),"accept overflow");
  el("clear").click();
  window.pywebview.api.write_review=normalReview;
  const longText="word ".repeat(7199)+"today";
  answer={ok:true,text:longText};await el("audio").onclick();await flush();
  check(el("status").textContent.includes("missing or misheard"),"speech review warning");
  check(draft()===longText && draft().length===36000,"long import truncated");
  el("undo").click();
  check(!draft(),"undo long import");
  input("x".repeat(35999));
  answer={ok:true,text:"extra"};await el("audio").onclick();
  check(draft().length===35999&&el("status").textContent.includes("36,000"),"overflow");
  el("clear").click();
  el("region").value="ca";
  await el("mic").onclick();await flush();
  check(el("status").textContent.includes("en-US"),"actual fallback engine not shown");
  check(draft()==="Dictated"&&heard===1,"microphone regression");
  el("clear").click();
  let release;
  window.pywebview.api.write_prepare=()=>new Promise(resolve=>{release=resolve;});
  const before=files, pending=el("audio").onclick();
  el("audio").click();release(true);await pending;await flush();
  check(files===before&&!draft()&&!window.lanesWriteBusy,"late prepare launched a picker");
}

const temp=fs.realpathSync(os.tmpdir());
const root=fs.realpathSync(fs.mkdtempSync(path.join(temp,"lanes-recording-ui-")));
assert.equal(path.dirname(root),temp);
try{
  const read=name=>fs.readFileSync(path.join(__dirname,"../web",name),"utf8");
  const page=path.join(root,"test.html");
  fs.writeFileSync(page,'<!doctype html><meta charset="utf-8"><style>'+read("write.css")+
    '</style><div id="lw-root"></div><output></output><script>'+read("write.js")+'</script><script>('+
    exercise.toString()+')().then(()=>document.body.dataset.result="pass",e=>document.querySelector("output").textContent=e.message)</script>');
  const result=spawnSync(browser,["--headless=new","--no-first-run","--no-default-browser-check",
    "--disable-background-networking","--disable-sync","--disable-component-update","--disable-gpu",
    "--window-size=600,760","--virtual-time-budget=3500","--dump-dom","--user-data-dir="+path.join(root,"profile"),
    pathToFileURL(page).href],{timeout:30000,windowsHide:true,encoding:"utf8"});
  if(result.error)throw result.error;
  assert.equal(result.status,0);
  assert.ok(result.stdout.includes('<body data-result="pass">'),result.stdout.match(/<output>([^<]*)<\/output>/)?.[1]||"Check did not finish");
  console.log("PASS recording tickets, three Write layouts, review, undo, cancel, hide, edits, limit and late replies");
}finally{
  fs.rmSync(root,{recursive:true,force:true,maxRetries:5});
}
