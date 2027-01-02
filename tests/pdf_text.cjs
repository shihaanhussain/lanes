/* Exercise the real PDF comparison DOM with synthetic previews and text only. */
"use strict";
const assert=require("node:assert/strict");
const fs=require("node:fs"), os=require("node:os"), path=require("node:path");
const {spawnSync}=require("node:child_process");
const {pathToFileURL}=require("node:url");
const browser=[process.env.LANES_STUDIO_BROWSER,"C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
  "C:/Program Files/Google/Chrome/Application/chrome.exe"].find(file=>file&&fs.existsSync(file));
assert(browser,"Install Edge or Chrome for the PDF text UI test.");

async function exercise(){
  const el=id=>document.getElementById("pc-"+id);
  const check=(ok,why)=>{if(!ok)throw Error(why);};
  const canvas=document.createElement("canvas");
  canvas.width=canvas.height=160;
  const image=canvas.toDataURL();
  const panel=el("text-result"), button=el("text");
  const markup="<svg/onload=window.injected=true>";
  check(panel&&button,"missing Compare text controls");
  let reads=0, picks=0, replies=[{text:"Invoice 125"},{text:"Invoice "+markup}];
  window.pywebview={api:{
    pdf_compare_pick(){
      const data=picks++;
      return {data,name:data+".pdf",pages:Array(data+1).fill({width:160,height:160})};
    },
    pdf_editor(action,options,data){
      if(action==="preview")return {image};
      check(action==="text"&&options.page===0,"unexpected action or page");
      reads++;
      return replies[data];
    }
  }};
  await el("before").onclick();
  await el("after").onclick();
  check(el("stage").querySelectorAll("img").length===2,"preview failed");
  check(!reads&&panel.hidden&&!button.hidden&&!button.disabled,"text should be opt-in");
  const compare=async()=>{
    const n=reads;
    await button.onclick();
    check(reads>n&&!panel.hidden&&!button.disabled,"text comparison failed");
  };
  const hide=()=>{
    button.click();
    check(panel.hidden&&!panel.textContent,"text retained after hide");
  };
  await compare();
  for(const layout of ["facing","swipe","list"]){
    el("layout").value=layout;
    el("layout").dispatchEvent(new Event("change"));
    check(panel.querySelector("del")?.textContent==="125","missing deletion in "+layout);
    check(panel.querySelector("ins")?.textContent===markup,"missing literal insertion in "+layout);
    check(!panel.querySelector("svg")&&!window.injected,"markup interpreted");
  }
  check(reads===2,"layout redid extraction");
  hide();
  const changes=tag=>Array.from(panel.querySelectorAll(tag),n=>n.textContent).join("|");
  replies=[{text:"125 per unit due 31/03"},{text:"175 per unit due 30/04"}];
  await compare();
  check(changes("del")==="125|31/03"&&changes("ins")==="175|30/04","distinct changes merged or reordered");
  hide();
  for(const [a,b,removed,added] of [
    ["\u4eca\u5929\u5f88\u51b7","\u4eca\u5929\u5f88\u70ed","\u51b7","\u70ed"],
    ["A\u{1f1e8}\u{1f1e6}B","A\u{1f1ef}\u{1f1f5}B","\u{1f1e8}\u{1f1e6}","\u{1f1ef}\u{1f1f5}"],
    ["\uc624\ub298\uc740\ucda5\ub2e4","\uc624\ub298\uc740\ub365\ub2e4","\ucda5","\ub365"],
    ["ID1234567890qwerty","ID123X567890qweZty","4|r","X|Z"],
    ["cafe\u0301","cafe\u0300","e\u0301","e\u0300"],
    ["A\u{1F469}\u200d\u{1F4BB}B","A\u{1F468}\u200d\u{1F4BB}B","\u{1F469}\u200d\u{1F4BB}","\u{1F468}\u200d\u{1F4BB}"],
    ["a".repeat(11999),"a".repeat(6000)+"X"+"a".repeat(5999),"","X"],
    ["foo1234567890","foo1234567890"+markup,"",markup]
  ]){
    replies=[{text:a},{text:b}];
    await compare();
    check(changes("del")===removed&&changes("ins")===added,"incorrect grapheme change "+a.slice(0,15));
    check(panel.textContent.includes(a)&&panel.textContent.includes(b),"lost unchanged context");
    check(!panel.querySelector("svg")&&!window.injected,"unsafe inline markup");
    hide();
  }
  replies=[{text:"A"+"x".repeat(1100)+"C"},{text:"B"+"x".repeat(1100)+"D"}];
  await compare();
  check(panel.textContent.includes("grouped")&&panel.textContent.includes(replies[0].text),"missing nested grouping warning");
  hide();
  const segmenter = Intl.Segmenter;
  Intl.Segmenter = undefined;
  replies=[{text:"ABCD123456789"},{text:"ABCD123456780"}];
  await compare();
  check(changes("del")===replies[0].text&&changes("ins")===replies[1].text,"whole word fallback");
  hide();
  Intl.Segmenter = segmenter;
  replies=[{text:"Amount\n 125"},{text:"Amount 125"}];
  await compare();
  check(panel.textContent&&!panel.querySelector("del,ins"),"line break counted as a word edit");
  hide();
  replies=[{text:"Please pay now"},{text:"Please pay"}];
  await compare();
  check(changes("del")==="now"&&!panel.querySelector("ins"),"trailing removal");
  hide();
  replies=[{text:"a ".repeat(6000)},{text:"b ".repeat(6000)}];
  await compare();
  check(panel.querySelectorAll("del,ins").length===2&&panel.textContent.includes("a ".repeat(5999))
    &&panel.textContent.includes("b ".repeat(5999)),"large replacement was split or lost");
  check(panel.scrollWidth<=panel.clientWidth+1,"large comparison overflow");
  hide();
  replies=[{text:"a mid ".repeat(105)},{text:"b mid ".repeat(105)}];
  await compare();
  check(panel.querySelectorAll(".pc-text-row").length===100&&panel.textContent.includes("grouped"),"DOM cap");
  hide();
  replies=[{text:"\u{1F4A1}".repeat(12000)},{text:"Light"}];
  await compare();
  check(changes("del")===replies[0].text&&panel.scrollWidth<=panel.clientWidth+1,"Unicode boundary or wrapping");
  hide();
  replies=[{text:" "},{text:"Scan"}];
  await compare();
  check(/scan|no .*text/i.test(panel.textContent)&&!panel.querySelector("ins,del"),"scan reported as a change");
  hide();
  replies=[{text:"s".repeat(12001)},{text:"Short"}];
  await compare();
  check(panel.textContent.includes("12,000")&&!panel.querySelector("ins,del"),"overflow");
  hide();
  replies=[{text:"Original"},{error:"Cannot extract text."}];
  await compare();
  check(panel.textContent.includes("Could not read")&&!panel.querySelector("ins,del")&&el("stage").querySelector("img"),"failed extraction lost preview");
  hide();
  replies=[{text:"Amount due"},{text:"New Amount due"}];
  await compare();
  check(changes("ins")==="New"&&!panel.querySelector("del"),"leading insertion");
  const beforeNavigation=reads;
  await el("next").onclick();
  check(button.hidden&&panel.hidden&&!panel.textContent&&reads===beforeNavigation,"unpaired page allowed extraction");
  await el("prev").onclick();
  let resolve;
  replies=[new Promise(done=>{resolve=done;}),{text:"revision"}];
  const pending=button.onclick();
  check(button.disabled&&el("next").disabled&&reads===beforeNavigation+1,"missing busy protection");
  el("clear").click();
  resolve({text:"old document"});
  await pending;
  check(reads===beforeNavigation+1&&panel.hidden&&!panel.textContent&&!window.lanesPdfCompareBusy,"late reply survived clear");
}

const temp=fs.realpathSync(os.tmpdir());
const root=fs.realpathSync(fs.mkdtempSync(path.join(temp,"lanes-pdf-text-")));
assert.equal(path.dirname(root),temp);
try{
  const read=name=>fs.readFileSync(path.join(__dirname,"../web",name),"utf8");
  const page=path.join(root,"test.html");
  fs.writeFileSync(page,'<!doctype html><meta charset="utf-8"><style>'+read("pdf_compare.css")+
    '</style><div id="pc-root"></div><output></output><script>'+read("pdf_compare.js")+'</script><script>('+
    exercise.toString()+')().then(()=>document.body.dataset.result="pass",e=>document.querySelector("output").textContent=e.message)</script>');
  const result=spawnSync(browser,["--headless=new","--no-first-run","--no-default-browser-check",
    "--disable-background-networking","--disable-sync","--disable-component-update","--disable-gpu",
    "--window-size=600,760","--virtual-time-budget=3500","--dump-dom","--user-data-dir="+path.join(root,"profile"),
    pathToFileURL(page).href],{timeout:30000,windowsHide:true,encoding:"utf8"});
  if(result.error)throw result.error;
  assert.equal(result.status,0);
  assert.ok(result.stdout.includes('<body data-result="pass">'),result.stdout.match(/<output>([^<]*)<\/output>/)?.[1]||"Check did not finish");
  console.log("PASS PDF text opt-in, safe markup, layouts, fallback, blank pages, errors and late replies");
}finally{
  fs.rmSync(root,{recursive:true,force:true,maxRetries:5});
}
