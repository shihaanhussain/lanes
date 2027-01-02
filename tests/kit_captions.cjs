"use strict";
// Send real per-request files through the same on-demand worker as Toolbox.
const fs=require("node:fs"),path=require("node:path"),vm=require("node:vm"),assert=require("node:assert/strict");
const {spawnSync}=require("node:child_process");
async function run(name,source,text=""){
  let result;
  const context=vm.createContext({
    onmessage:null, Blob,TextDecoder,TextEncoder,
    postMessage:r=>result=r,
    importScripts(...names){
      for(const name of names){
        vm.runInContext(fs.readFileSync(path.join(__dirname,"../web",name),"utf8"),context,{filename:name});
      }
    }
  });
  context.importScripts("kit_worker.js");
  const file=source===null?null:new File([source],"private file");
  await context.onmessage({data:{category:"Media",group:"files",name,text,file}});
  assert.ok(result);
  if(file) assert.deepEqual(Buffer.from(await file.arrayBuffer()),Buffer.from(source));
  if(result.error) assert(!result.blob && !result.error.includes("private file"));
  else assert(result.blob instanceof Blob && !result.name.includes("private file"));
  return result;
}
const V="SRT to WebVTT", S="WebVTT to SRT", T="Shift subtitle timing";
const srt="1\n00:00:00,500 --> 00:00:01,100\nA & B\nΕλληνικά 👋\n\n2\n00:00:01,000 --> 00:00:02,000\nمرحبا\n\n";
const vtt="WEBVTT\n\n00:00:00.500 --> 00:00:01.100\nA &amp; B\nΕλληνικά 👋\n\n00:00:01.000 --> 00:00:02.000\nمرحبا\n\n";
(async()=>{
  const encoded=await run(V,"\uFEFF"+srt.replaceAll("\n","\r\n"));
  assert.equal(encoded.name,"captions.vtt");
  assert.equal(await encoded.blob.text(),vtt);
  const decoded=await run(S,vtt.replaceAll("00:00:","00:"));
  assert.equal(decoded.name,"captions.srt");
  assert.equal(await decoded.blob.text(),srt);
  const later=await run(T,vtt,"+3599500");
  assert.equal(later.name,"shifted.vtt");
  assert((await later.blob.text()).includes("01:00:00.000 --> 01:00:00.600"));
  const earlier=await run(T,srt,"-500");
  assert.equal(earlier.name,"shifted.srt");
  assert((await earlier.blob.text()).includes("00:00:00,000 --> 00:00:00,600"));
  const restored=await run(T,await later.blob.text(),"-3599500");
  assert.equal(await restored.blob.text(),vtt);
  const ids=vtt.replace("WEBVTT\n\n","WEBVTT\n\n15\n");
  assert.equal(await (await run(T,ids,"0")).blob.text(),ids);
  for(const [name,source,expected,input] of [
    [V,"00:00:01,000 --> 00:00:02,000\n"+"&".repeat(420000),/output.*2 MiB/],
    [V,"00:00:01,000 --> 00:00:02,000\n"+"line\n".repeat(99997),/output.*100,000/],
    [V,null,/Choose a file/],[V,Buffer.from([0xff,0x00]),/UTF-8/],[V,"",/caption/],
    [V,vtt,/SRT/],[S,srt,/WebVTT/],[V,srt,/empty/,"10"],
    [T,srt,/outside/,"-501"],[T,srt,/milliseconds/],[T,srt,/milliseconds/,"1.5"],
    [T,srt,/milliseconds/,"86400001"],[T,srt.replace("00:00:02","99:59:59"),/outside/,"1000"],
    [V,srt.replace(",500",",5"),/timestamp/],[V,srt.replace("01,100","00,100"),/ends/],
    [V,srt.replace("01,000","00,300"),/order/],[V,srt.replace("00:00","00:61"),/timestamp/],
    [V,srt.replace("👋","\0"),/control/],[V,srt.replace("مرحبا","<script>"),/tags/],
    [V,srt.replace("مرحبا","{\\an3}"),/tags/],[V,srt.replace("مرحبا",""),/text/],
    [V,srt.replace("\n\n2","\n2"),/tags/],[V,srt.replace(" --> "," ➜ "),/cue/],
    [S,vtt.replace("&amp;","&lt;"),/escapes/],[S,vtt.replace("01.100","01.100 line:90%"),/settings/],
    [S,vtt.replace("WEBVTT\n","WEBVTT"),/blank/],[S,vtt.replace("WEBVTT\n","WEBVTT\n\nSTYLE\n"),/settings/],
    [V," ".repeat(2097153),/2 MiB/],[V,"\n".repeat(100000),/100,000/],
    [V,"00:00:00,000 --> 00:00:00,001\nx\n\n".repeat(20001),/20,000/]
  ]) assert.match((await run(name,source,input)).error,expected);
  console.log("PASS worker round trips, overlapping multilingual captions, shifts, bounds and rejection");
  // Optional independent format parser. Supply only test bytes through stdin.
  for(const [format,output] of [["webvtt",encoded],["srt",decoded]]){
    const probe=spawnSync("ffprobe",["-v","error","-protocol_whitelist","pipe","-f",format,
      "-show_entries","packet=pts_time,duration_time","-of","json","pipe:0"],
      {input:Buffer.from(await output.blob.arrayBuffer()),windowsHide:true,timeout:10000});
    if(probe.error?.code==="ENOENT"){console.log("SKIP ffprobe unavailable");break;}
    assert.equal(probe.status,0,String(probe.stderr));
    const {packets}=JSON.parse(probe.stdout);
    assert.deepEqual(packets.map(p=>[Number(p.pts_time), Number(p.duration_time)]),[[.5,.6],[1,1]]);
    console.log("PASS independent ffprobe timestamp and duration readback",format);
  }
})().catch(error=>{console.error(error);process.exitCode=1;});
