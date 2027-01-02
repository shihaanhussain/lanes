// Run with Node 24+ on Windows. Reuse the local Lanes Write disposable browser harness.
// All DNS names, including the real rule names, point to our own loopback fixture.
import {fixture,compatibility} from "./compatibility.mjs";
import assert from "node:assert/strict";
import {spawn} from "node:child_process";
import {createHash} from "node:crypto";
import {once} from "node:events";
import {copyFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync} from "node:fs";
import {createServer} from "node:http";
import {tmpdir} from "node:os";
import {basename, dirname, join} from "node:path";
import {setTimeout as sleep} from "node:timers/promises";

const args=process.argv.slice(2);
assert(args.length===0 || (args.length===1 && args[0]==="--chrome"),"Expected no arguments or --chrome.");
const chrome=args[0]==="--chrome";
const product=chrome?"Google Chrome":"Microsoft Edge";
const executable=chrome?"Google/Chrome/Application/chrome.exe":"Microsoft/Edge/Application/msedge.exe";
const prefix=chrome?"lanes-filter-chrome-":"lanes-filter-edge-";
const bin = ["ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"]
  .map(key => process.env[key] && join(process.env[key],executable))
  .find(file => file && existsSync(file));
assert(bin, "This opt-in check requires "+product+" on Windows.");
const source = join(import.meta.dirname,"..");
const temp = realpathSync(tmpdir());
const scratch = mkdtempSync(join(temp,prefix));

async function until(fn, message) {
  for (let i=0;i<100;i++) {
    const result=await fn();
    if (result) return result;
    await sleep(100);
  }
  throw new Error(message);
}

async function session(test) {
  const extension=join(scratch,"extension"), profile=join(scratch,"profile");
  const portFile=join(profile,"DevToolsActivePort");
  if(existsSync(portFile))rmSync(portFile);
  const firstLaunch=!existsSync(extension);
  if(firstLaunch){
    mkdirSync(extension);
    for(const file of ["manifest.json","index.html","filter.js","filter.css","LanesDots.ttf","lanes.png"])
      copyFileSync(join(source,file),join(extension,file));
  }
  const browser=spawn(bin,[
    "--headless=new","--no-first-run","--no-default-browser-check","--disable-sync",
    "--disable-background-networking","--disable-component-update","--disable-gpu",
    "--no-proxy-server", "--host-resolver-rules=MAP * 127.0.0.1",
    "--user-data-dir="+profile,
    ...(chrome?[]:["--load-extension="+extension,"--disable-extensions-except="+extension]),
    "--remote-debugging-port=0","about:blank"
  ],{windowsHide:true,stdio:"ignore"});
  const closed=once(browser,"exit");
  let ws, id=0;
  try {
    await until(()=>existsSync(portFile),product+" did not open a debugging port.");
    const [port,suffix]=readFileSync(portFile,"utf8").trim().split(/\r?\n/);
    const protocol=await (await fetch("http://127.0.0.1:"+port+"/json/protocol",{signal:AbortSignal.timeout(5000)})).json();
    ws=new WebSocket("ws://127.0.0.1:"+port+suffix);
    const pending=new Map();
    ws.onmessage=({data})=>{
      const msg=JSON.parse(data);
      if (!pending.has(msg.id)) return;
      const entry=pending.get(msg.id);
      pending.delete(msg.id);
      clearTimeout(entry.timer);
      if (msg.error) entry.reject(new Error(msg.error.message));
      else entry.resolve(msg.result);
    };
    await once(ws,"open",{signal:AbortSignal.timeout(5000)});
    function send(method,params={},sessionId) {
      return new Promise((resolve,reject)=>{
        const timer=setTimeout(()=>reject(new Error(method+" timed out")),8000);
        pending.set(++id,{resolve,reject,timer});
        ws.send(JSON.stringify({id,method,params,sessionId}));
      });
    }
    console.log((await send("Browser.getVersion")).product);
    // Unpacked extension IDs on Windows derive from the UTF-16LE absolute path.
    const extId=createHash("sha256").update(extension,"utf16le").digest("hex").slice(0,32)
      .replace(/./g,c=>String.fromCharCode(97+parseInt(c,16)));
    if (chrome && firstLaunch) {
      // Chrome does not reliably load unpacked builds from the startup flags.
      // Load only our temporary copy, on the new browser's own CDP connection.
      const loaded=await send("Extensions.loadUnpacked",{path:extension});
      assert.equal(loaded.id,extId,"Unexpected unpacked extension identity");
    }
    await test({send,protocol,extId});
  } finally {
    if (ws?.readyState===1) ws.send(JSON.stringify({id:++id,method:"Browser.close"}));
    await Promise.race([closed,sleep(2000,undefined,{ref:false})]);
    if (browser.exitCode===null && browser.signalCode===null) browser.kill();
    await closed;
    ws?.close();
  }
}



const hits=[];
const server=createServer((request,response)=>{
  if(fixture(request,response))return;
  if(request.url.startsWith('/probe')){
    hits.push(request.url);
    response.writeHead(200,{"Content-Type":"application/javascript","Cache-Control":"no-store"});
    response.end("void 0;");
  }else{
    response.writeHead(200,{"Content-Type":"text/html"});
    response.end('<!doctype html><p id="ordinary">Local test</p>');
  }
});
try{
  server.listen(0,"127.0.0.1");
  await once(server,"listening");
  const port=server.address().port;
  const url="http://daily.test:"+port+"/";
  // A DevTools-loaded Chrome extension is session-only. Loading it into
  // another process is a new installation, not a persistence test.
  for(const cycle of (chrome?["initial"]:["initial","enabled","disabled"]))await session(async ({send,protocol,extId})=>{
    const trigger=protocol.domains.find(d=>d.domain==="Extensions")?.commands.some(c=>c.name==="triggerAction");
    assert(trigger,product+" lacks Extensions.triggerAction.");
    const targets=async ()=>(await send("Target.getTargets")).targetInfos;
    const tab=(await targets()).find(t=>t.type==="page" && t.url==="about:blank");
    const attach=async targetId=>(await send("Target.attachToTarget",{targetId,flatten:true})).sessionId;
    const evaluate=async(id,expression)=>{
      const {result,exceptionDetails}=await send("Runtime.evaluate",{expression,returnByValue:true,awaitPromise:true},id);
      if(exceptionDetails)throw Error(exceptionDetails.exception?.description || exceptionDetails.text);
      return result.value;
    };
    const page=await attach(tab.targetId);
    await send("Page.navigate",{url},page);
    await until(()=>evaluate(page,'!!document.querySelector("#ordinary")'),"Fixture missing");
    const pageEval=expression=>evaluate(page,expression);
    // Trigger the browser toolbar action. CDP needs the browser tab ID, not the render target.
    async function openAction(address){
      const browserTab=await until(async()=>{
        const tabs=await send("Target.getTargets",{filter:[{type:"tab"}]});
        return tabs.targetInfos.find(t=>t.url===address);
      },"No matching test tab");
      await send("Extensions.triggerAction",{id:extId,targetId:browserTab.targetId});
      const popupTarget=await until(async()=>(await targets()).find(
        t=>t.url==="chrome-extension://"+extId+"/index.html"),product+" did not open the extension popup");
      const popup=await attach(popupTarget.targetId);
      const ui=expression=>evaluate(popup,expression);
      await until(()=>ui('!!document.querySelector("#toggle")?.onclick'),"Filter control unavailable");
      assert.equal(await ui("chrome.runtime.id"),extId);
      return {ui,popupTarget};
    }

    async function probe(host,shouldLoad){
      const key="/probe"+Date.now()+Math.random();
      const loaded=await pageEval(`new Promise(resolve=>{
        const tag=document.createElement("script");
        tag.src="http://${host}:${port}${key}";
        tag.onload=()=>resolve(true);
        tag.onerror=()=>resolve(false);
        document.head.append(tag);
      })`);
      assert.equal(loaded,shouldLoad,host);
      assert.equal(hits.includes(key),shouldLoad,host+" server hit");
    }
    const ad="ads.doubleclick.net";
    await probe(ad,true);
    const {ui,popupTarget}=await openAction(url);
    if(cycle!=="initial"){
      assert.equal(await ui("layout.value"),"c");
      assert.equal(await ui("snapshot.on"),cycle==="enabled");
      assert.deepEqual(await ui("snapshot.sites"),["daily.test"]);
      assert.equal(await ui("el('state').textContent"),cycle==="enabled"?"Exception":"Filtering off");
      if(cycle==="enabled"){
        await ui("toggle.click()");
        await until(()=>ui("!busy && !snapshot.on"),"Could not turn off after restart");
      }
      assert.deepEqual(await ui("dnr.getDynamicRules()"),[]);
      assert.equal(await ui("localStorage.getItem('exceptions')"),'["daily.test"]');
      console.log("PASS browser restart",cycle,"layout, rules and exceptions");
      return;
    }
    assert.equal(await ui("layout.value"),"b");
    assert.equal(await ui("host"),"daily.test");
    assert.equal(await ui("snapshot.on"),false);
    assert.deepEqual(await ui("chrome.runtime.getManifest().permissions"),["activeTab","declarativeNetRequest"]);
    assert.deepEqual(await ui("chrome.runtime.getManifest().host_permissions||[]"),[]);
    const click=async button=>{
      await ui('document.getElementById("'+button+'").click()');
      await until(()=>ui("!busy"),"Operation pending");
      assert.match(await ui('el("status").textContent'),/Saved/);
    };
    const design=async mode=>{
      await ui('layout.value="'+mode+'";layout.onchange()');
      assert.equal(await ui("localStorage.getItem('layout')"),mode);
      assert.equal(await ui("document.body.scrollWidth<=innerWidth"),true);
    };
    await click("toggle");
    assert.equal(await ui("snapshot.on"),true);
    await probe(ad,false);
    await probe("cdntest.test",true);
    await probe("fake-doubleclick.net",true);
    await probe("doubleclick.net.fake.test",true);
    await probe("outbrain.com",false);
    await probe("innovid.com",false);
    await ui("init()");
    assert.deepEqual(await ui("counts"),[1,1,1]);
    assert.equal(await ui("siteName('chrome://settings')"),"");
    assert.equal(await ui("siteName('file:///test.html')"),"");
    assert.equal(await ui("siteName('https://WWW.Example.org/path?a=3')"),"www.example.org");
    assert.equal(await ui("covering(['test.test','daily.test'])"),"daily.test");
    assert.equal(await ui("covering(['ily.test'])||null"),null);
    console.log("PASS opt-in and real network rules with distinct hosts mapped to loopback");
    await design("a");
    await click("except");
    await ui('(async()=>{const old=await dnr.getDynamicRules();for(const r of old)delete r.condition.resourceTypes;await dnr.updateDynamicRules({removeRuleIds:old.map(r=>r.id),addRules:old});await init()})()');
    const migrated=await ui("dnr.getDynamicRules()");
    assert.equal(migrated.length,3);
    for(const rule of migrated){
      assert.deepEqual(rule.condition.excludedTopDomains,["daily.test"]);
      assert(rule.condition.resourceTypes?.includes("script"));
      assert(!rule.condition.resourceTypes.includes("stylesheet"));
    }
    console.log("PASS migration of enabled rules with site exception");
    await probe(ad,true);
    await click("toggle");
    assert.equal(await ui('el("state").textContent'),"Filtering off");
    assert.equal(await ui('el("number").textContent'),"\u2013");
    await probe(ad,true);
    await click("toggle");
    await probe(ad,true);
    await design("c");
    await ui("document.querySelector('#list button').click()");
    await until(()=>ui("!busy"),"Removal pending");
    await probe(ad,false);
    await click("toggle");
    await probe(ad,true);
    assert.deepEqual(await ui("dnr.getDynamicRules()"),[]);
    assert.equal(await ui("localStorage.getItem('exceptions')"),"[]");
    await ui("localStorage.setItem('exceptions','malformed');init()");
    assert.equal(await ui("!el('reset').hidden && toggle.disabled && except.disabled"),true);
    assert.equal(await ui("localStorage.getItem('exceptions')"),"malformed");
    await ui("el('reset').click()");
    await until(()=>ui("!busy"),"Reset pending");
    assert.equal(await ui("el('reset').hidden && !toggle.disabled && !snapshot.on"),true);
    assert.equal(await ui("localStorage.getItem('exceptions')"),null);
    assert.deepEqual(await ui("dnr.getDynamicRules()"),[]);
    console.log("PASS explicit recovery of broken local settings");
    console.log("PASS site exception, all layouts, off/on retention, exception removal, disable");
    // Recreate a browser profile with different exceptions in each network.
    // A stale popup must never silently replace one list with another.
    await click("toggle");
    await ui(`(async()=>{
      const rules=rulesFor([]);
      rules[0].condition.excludedTopDomains=["daily.test"];
      rules[1].condition.excludedTopDomains=["extra.test"];
      localStorage.setItem("exceptions",JSON.stringify(["saved.test"]));
      await dnr.updateDynamicRules({removeRuleIds:[1,2,3],addRules:rules});
    })()`);
    await probe(ad,true);
    await probe("outbrain.com",false);
    await ui("el('except').click()");
    await until(()=>ui("!busy"),"Stale popup check pending");
    assert.match(await ui("el('status').textContent"),/changed elsewhere/);
    assert.equal(await ui("el('state').textContent"),"Rules incomplete");
    assert.equal(await ui("except.disabled && !toggle.disabled"),true);
    assert.deepEqual(await ui("snapshot.sites"),["daily.test","extra.test","saved.test"]);
    await probe("outbrain.com",false);
    await click("toggle");
    assert.deepEqual(await ui("JSON.parse(localStorage.getItem('exceptions'))"),["daily.test","extra.test","saved.test"]);
    await click("toggle");
    await probe("outbrain.com",true);
    assert.deepEqual(await ui("dnr.getDynamicRules().then(rs=>rs.map(r=>r.condition.excludedTopDomains.slice().sort()))"),
      Array(3).fill(["daily.test","extra.test","saved.test"]));
    for(const site of ["saved.test","extra.test","daily.test"]){
      await ui("document.querySelector('[aria-label=\"Remove exception for "+site+"\"]').click()");
      await until(()=>ui("!busy"),"Exception removal pending");
    }
    assert.deepEqual(await ui("snapshot.sites"),[]);
    await click("toggle");
    console.log("PASS incomplete rules, stale popup, distinct site preservation and recovery");
    const hosts=await ui("networks.flatMap(([,domains])=>domains)");
    assert.equal(new Set(hosts).size,21);
    assert(hosts.every(host=>/^[a-z0-9.-]+$/.test(host)));
    for(const domain of hosts)await probe("fixture."+domain,true);
    await click("toggle");
    for(const domain of hosts)await probe("fixture."+domain,false);
    console.log("PASS all 21 listed domains reachable when disabled and blocked when enabled");
    await click("except");
    // Chrome's test-only loadUnpacked session also ends on runtime.reload().
    // Exercise toolbar reopen there and a full extension reload in Edge.
    if(chrome)await send("Target.closeTarget",{targetId:popupTarget.targetId});
    else await ui("setTimeout(()=>chrome.runtime.reload(),100);true");
    await until(async()=>!(await targets()).some(t=>t.targetId===popupTarget.targetId),"Extension did not reload");
    const reopened=await until(async()=>{
      try{return await openAction(url);}
      catch(err){if(!err.message.includes("No action found"))throw err;return null;}
    },"Reloaded extension was unavailable");
    assert.equal(await reopened.ui("snapshot.on"),true);
    assert.deepEqual(await reopened.ui("snapshot.sites"),["daily.test"]);
    assert.equal(await reopened.ui("layout.value"),"c");
    console.log("PASS",chrome?"toolbar reopen":"extension reload","preserved enabled rules, exceptions and Dashboard");
    await send("Target.closeTarget",{targetId:reopened.popupTarget.targetId});
    await until(async()=>!(await targets()).some(t=>t.targetId===reopened.popupTarget.targetId),"Popup still active");
    await compatibility({port,send,attach,evaluate,until});
  });
} finally {
  server.close();
  assert.equal(dirname(realpathSync(scratch)),temp);
  assert(basename(scratch).startsWith(prefix));
  rmSync(scratch,{recursive:true,force:true,maxRetries:8,retryDelay:150});
}
