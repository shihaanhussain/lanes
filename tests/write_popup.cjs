/* Local popup DOM with a stand-in for the extension URL and page selection.
   No extension installation or access to a real tab or clipboard. */
"use strict";
const assert=require("node:assert/strict");
const fs=require("node:fs"), os=require("node:os"), path=require("node:path");
const {spawnSync}=require("node:child_process");
const {pathToFileURL}=require("node:url");
const browser=[process.env.LANES_STUDIO_BROWSER,"C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
  "C:/Program Files/Google/Chrome/Application/chrome.exe"].find(file=>file&&fs.existsSync(file));
assert(browser,"Edge or Chrome required");

async function exercise(){
  const el=id=>document.getElementById("lw-"+id);
  const check=(ok,why)=>{if(!ok)throw Error(why);};
  const input=el("text"), status=()=>el("status").textContent;
  const draft=text=>{input.value=text;input.dispatchEvent(new Event("input"));};
  check(input.maxLength===36000 && !el("mic") && el("selection"),"popup limit");
  const text="🍏".repeat(17998)+" teh";
  let selected=text;
  window.LanesSelection={selectedText:async()=>selected};
  await el("selection").onclick();
  check(input.value===text&&el("list").children.length===1,"full selection and final typo");
  el("layout").value="compare";el("layout").dispatchEvent(new Event("change"));
  check(el("preview").querySelector("p").textContent===text.slice(0,-3)+"the","long revision");
  selected="x";await el("selection").onclick();
  check(input.value===text&&status().includes("36,000"),"oversized append");
  el("list").querySelector(".lw-accept").click();
  check(input.value.endsWith(" the")&&input.value.length===36000,"end accept");
  el("undo").click();check(input.value===text,"undo");
  function blocked(content){
    const data=new DataTransfer();
    if(content!==null)data.setData("text/plain",content);
    return !input.dispatchEvent(new ClipboardEvent("paste",{clipboardData:data,cancelable:true}));
  }
  input.setSelectionRange(35997,36000);
  check(!blocked("a\r\nb"),"CRLF replacement fits");
  check(blocked("a\r\nbc")&&input.value===text,"overflow rejected");
  check(blocked(null)&&input.value===text,"empty clipboard");
  check(!input.dispatchEvent(new DragEvent("drop",{cancelable:true}))&&input.value===text,"drop blocked");
  draft("Check teh. ".repeat(501));
  await el("check").onclick();
  check(el("list").children.length===500&&status().includes("500")&&/again/i.test(status()),"visible limit");
  check(el("preview").querySelector("p").textContent==="Check the. ".repeat(500)+"Check teh. ","bounded preview");
  el("clear").click();
  check(!input.value&&!window.lanesWriteBusy&&el("undo").disabled,"cleared");
}
const temp=fs.realpathSync(os.tmpdir());
const root=fs.realpathSync(fs.mkdtempSync(path.join(temp,"lanes-write-popup-")));
assert.equal(path.dirname(root),temp);
try{
  const read=name=>fs.readFileSync(path.join(__dirname,"..",name),"utf8");
  const page=path.join(root,"test.html");
  fs.writeFileSync(page,'<!doctype html><meta charset="utf-8"><body class="lw-popup"><main id="lw-root"></main><output></output><script>'+
    read("browser/lanes-write/review.js")+'</script><script>(function(location){'+read("web/write.js")+
    '})({protocol:"chrome-extension:"});</script><script>('+exercise.toString()+
    ')().then(()=>document.body.dataset.result="pass",e=>document.querySelector("output").textContent=e.message)</script>');
  const result=spawnSync(browser,["--headless=new","--no-first-run","--no-default-browser-check",
    "--disable-background-networking","--disable-sync","--disable-component-update","--disable-gpu",
    "--virtual-time-budget=3500","--dump-dom","--user-data-dir="+path.join(root,"profile"),
    pathToFileURL(page).href],{timeout:30000,windowsHide:true,encoding:"utf8",maxBuffer:4*1024*1024});
  if(result.error)throw result.error;
  assert.equal(result.status,0);
  assert.ok(result.stdout.includes('<body class="lw-popup" data-result="pass">'),result.stdout.match(/<output>([^<]*)<\/output>/)?.[1]||"Check did not finish");
  console.log("PASS popup DOM, 36k, CRLF, oversized appends, drop, Undo and 500 edits");
}finally{
  fs.rmSync(root,{recursive:true,force:true,maxRetries:5});
}
