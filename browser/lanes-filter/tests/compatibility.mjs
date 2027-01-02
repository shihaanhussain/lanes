import assert from "node:assert/strict";

// All names in the browser are mapped to 127.0.0.1 by browser.mjs.
// Request paths identify the resource independently of the page verdict.
import {readFileSync} from "node:fs";
const font=readFileSync(new URL("../LanesDots.ttf",import.meta.url));
const requests=[];
// 100 ms of silent mono PCM. Load metadata without starting playback.
const wav=Buffer.alloc(44+1600);
wav.write("RIFF");wav.writeUInt32LE(wav.length-8,4);wav.write("WAVEfmt ",8);
wav.writeUInt32LE(16,16);wav.writeUInt16LE(1,20);wav.writeUInt16LE(1,22);
wav.writeUInt32LE(8000,24);wav.writeUInt32LE(16000,28);wav.writeUInt16LE(2,32);
wav.writeUInt16LE(16,34);wav.write("data",36);wav.writeUInt32LE(wav.length-44,40);
export function fixture(req,res){
  if(!req.url.startsWith("/compat/"))return false;
  const port=req.socket.localPort;
  const path=req.url.slice(8);
  requests.push([req.headers.host,path]);
  function reply(type,body){
    res.writeHead(200,{"Content-Type":type,"Cache-Control":"no-store","Access-Control-Allow-Origin":"*"});
    res.end(body);
    return true;
  }
  const origin=host=>"http://"+host+":"+port+"/compat/";
  const ad=origin("ads.doubleclick.net"), cdn=origin("cdn.goods.test");
  if(path==="direct")return reply("text/html","<!doctype html><title>Direct visit</title>");
  if(path==="frame"||path==="object")return reply("text/html","<!doctype html><title>Embedded</title>");
  if(path==="media")return reply("audio/wav",wav);
  if(path==="ping"){
    assert.equal(req.method,"POST");
    req.resume();
    return reply("text/plain","ok");
  }
  if(path==="shop")return reply("text/html",[
    '<!doctype html><title>Shop</title><link rel="stylesheet" href="'+cdn+'style">',
    '<link rel="stylesheet" href="'+ad+'brand">',
    '<form id="cart"><input name="product" value="camera"><button>Add</button></form>',
    '<output id="summary"></output><img id="photo" src="'+cdn+'photo">',
    '<img id="sponsor" src="'+ad+'banner">',
    '<script src="'+cdn+'checkout"></script>',
    '<script src="'+ad+'script"></script>',
    '<iframe src="'+origin("partner.test")+'partner"></iframe>',
    ...[ad,cdn].map(base=>[
      '<iframe src="'+base+'frame"></iframe>',
      '<object data="'+base+'object" type="text/html"></object>',
      '<audio preload="auto" src="'+base+'media"></audio>'
    ].join("")),
    '<script>window.queued=["'+ad+'ping","'+cdn+'ping"].map(url=>navigator.sendBeacon(url,"test"))</script>'
  ].join(""));
  if(path==="checkout")return reply("application/javascript",[
    'window.sponsored=fetch("'+ad+'bid").then(r=>r.ok,()=>false);',
    'document.querySelector("#cart").onsubmit=async e=>{',
    'e.preventDefault();const body=new URLSearchParams(new FormData(e.target));',
    'const result=await fetch("/compat/order",{method:"POST",body});',
    'document.querySelector("#summary").textContent=await result.text();};'
  ].join(""));
  if(path==="order"){
    assert.equal(req.method,"POST");
    let data="";
    req.on("data",part=>{data+=part;});
    req.on("end",()=>reply("text/plain",data));
    return true;
  }
  if(path==="brand")return reply("text/css",'#summary{padding-left:13px}@font-face{font-family:Brand;src:url("'+ad+'font")}');
  if(path==="font")return reply("font/ttf",font);
  if(path==="style")return reply("text/css","#cart{padding-left:19px}");
  if(path==="photo"||path==="banner")
    return reply("image/svg+xml",'<svg xmlns="http://www.w3.org/2000/svg" width="22" height="18"/>');
  if(path==="partner")return reply("text/html",'<script src="'+ad+'nested"></script>');
  if(path==="script"||path==="nested")return reply("application/javascript","window.networkLoaded=true");
  if(path==="bid")return reply("text/plain","local");
  throw Error("Unknown compatibility resource "+path);
}

export async function compatibility({port,send,attach,evaluate,until}){
  async function visit(host,allow,allowNested=allow){
    requests.length=0;
    const {targetId}=await send("Target.createTarget",{url:"about:blank"});
    try{
      const session=await attach(targetId);
      const check=expr=>evaluate(session,expr);
      await send("Page.navigate",{url:"http://"+host+":"+port+"/compat/shop"},session);
      await until(()=>check('document.readyState==="complete"&&!!document.querySelector("#cart")'),"Missing local storefront");
      assert.equal(await check('getComputedStyle(document.querySelector("#cart")).paddingLeft'),"19px");
      assert.equal(await check('getComputedStyle(document.querySelector("#summary")).paddingLeft'),"13px");
      assert.equal(await check('document.fonts.load("18px Brand").then(f=>f.length)'),1);
      assert.equal(await check('document.querySelector("#photo").naturalWidth'),22);
      assert.equal(await check('!!document.querySelector("#sponsor").naturalWidth'),allow);
      assert.equal(await check("!!window.networkLoaded"),allow);
      assert.equal(await check("window.sponsored"),allow);
      assert.deepEqual(await check("window.queued"),[true,true]);
      await until(()=>check('Array.from(document.querySelectorAll("audio")).every(a=>a.readyState>=1||!!a.error)'),"Media pending");
      assert.deepEqual(await check('Array.from(document.querySelectorAll("audio"),a=>a.duration===0.1)'),[allow,true]);
      // Wait for the positive controls even on blocked pages. sendBeacon is asynchronous.
      await until(()=>check('performance.getEntriesByType("resource").filter(r=>r.initiatorType==="beacon").length===2'),"Missing beacon attempts");
      await check('document.querySelector("#cart button").click()');
      await until(()=>check('document.querySelector("#summary").textContent==="product=camera"'),"Checkout failed");
      const expected=["shop","style","brand","font","photo","checkout","partner","order"];
      if(allow)expected.push("banner","script","bid");
      if(allowNested)expected.push("nested");
      const servedBy={shop:host,order:host,style:"cdn.goods.test",checkout:"cdn.goods.test",
                      photo:"cdn.goods.test",partner:"partner.test"};
      const receipts=expected.map(path=>[(servedBy[path]||"ads.doubleclick.net")+":"+port,path]);
      for(const domain of allow?["ads.doubleclick.net","cdn.goods.test"]:["cdn.goods.test"]){
        for(const path of ["frame","object","media","ping"])receipts.push([domain+":"+port,path]);
      }
      assert.deepEqual(requests.slice().sort(),receipts.sort(),host+" server receipts");
      console.log("PASS offline shop",host,"including ping, media, object, subframe",allow,"nested",allowNested);
      if(host==="news.test"){
        // Top-level navigation from a non-exempt site must remain available.
        requests.length=0;
        await check('location.href="http://ads.doubleclick.net:'+port+'/compat/direct"');
        await until(()=>check('document.title==="Direct visit"'),"Direct navigation blocked");
        assert.deepEqual(requests,[["ads.doubleclick.net:"+port,"direct"]]);
        console.log("PASS direct top-level navigation to listed host");
      }
    }finally{
      await send("Target.closeTarget",{targetId});
    }
  }
  await visit("daily.test",true);
  await visit("shop.daily.test",true);
  await visit("daily.test.other.test",false);
  await visit("news.test",false);
  // The top page shares a registrable domain with the ad host. A third-party
  // partner iframe on this same page still has a distinct request initiator.
  await visit("shop.doubleclick.net",true,false);
}
