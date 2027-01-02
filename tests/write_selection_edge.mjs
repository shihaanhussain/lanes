/**
 * Windows, Node 24+. Run node tests/write_selection_edge.mjs for Edge.
 * Append --chrome to check installed Chrome in its own disposable profile.
 * No dependencies, existing profiles, external pages or user interaction.
 */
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
const prefix=chrome?"lanes-write-chrome-":"lanes-write-edge-";
const bin = ["ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"]
  .map(key => process.env[key] && join(process.env[key],executable))
  .find(file => file && existsSync(file));
assert(bin, "This opt-in check requires "+product+" on Windows.");
const source = join(import.meta.dirname,"../browser/lanes-write");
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
  mkdirSync(extension);
  for(const file of ["manifest.json","index.html","selection.js","review.js","write.js","write.css"])
    copyFileSync(join(file.startsWith("write.") ? join(import.meta.dirname,"../web") : source,file),join(extension,file));
  const browser=spawn(bin,[
    "--headless=new","--no-first-run","--no-default-browser-check","--disable-sync",
    "--disable-background-networking","--disable-component-update","--disable-gpu",
    "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1",
    "--user-data-dir="+profile,
    ...(chrome?[]:["--load-extension="+extension,"--disable-extensions-except="+extension]),
    "--remote-debugging-port=0","about:blank"
  ],{windowsHide:true,stdio:"ignore"});
  const closed=once(browser,"exit");
  let ws, id=0;
  try {
    const portFile=join(profile,"DevToolsActivePort");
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
    if (chrome) {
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


const fixture = [
  '<!doctype html><meta charset="utf-8"><p id="ordinary">teh first sample</p>',
  '<input id="password" type="password" value="dummy secret">',
  '<input id="field" value="dummy input"><textarea id="area">dummy textarea</textarea>',
  '<form><span id="formLabel">dummy label</span></form>',
  '<div contenteditable><span id="editor">dummy editor</span></div>',
  '<div role="textbox" id="textbox">dummy textbox</div>',
  '<div id="span"><b>begin</b><span data-private><i id="private">hidden</i></span><b>end</b></div>',
  '<div data-sensitive id="sensitive">dummy sensitive</div>',
  '<p id="limit">'+"🍏".repeat(18000)+'</p>',
  '<p id="oversize">'+"🍏".repeat(18000)+'x</p>'
].join("");
const server=createServer((request,response)=>{
  response.writeHead(200,{"Content-Type":"text/html; charset=utf-8","Content-Security-Policy":"default-src 'none'"});
  response.end(fixture);
});
try {
  server.listen(0,"127.0.0.1");
  await once(server,"listening");
  const url="http://127.0.0.1:"+server.address().port+"/";
  await session(async ({send,protocol,extId})=>{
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
    const original=await pageEval("document.body.innerHTML");
    const select=id=>pageEval([
      "document.activeElement.blur()",
      "getSelection().selectAllChildren(document.getElementById("+JSON.stringify(id)+"))",
      "getSelection().toString().length"
    ].join(";"));
    assert.equal(await select("ordinary"),16);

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
      await until(()=>ui('!!document.querySelector("#lw-selection")?.onclick'),"Selection button unavailable");
      assert.equal(await ui("chrome.runtime.id"),extId);
      return {ui,popupTarget};
    }
    const {ui,popupTarget}=await openAction(url);
    assert.deepEqual(await ui("chrome.runtime.getManifest().permissions"),["activeTab","scripting"]);
    assert.deepEqual(await ui("chrome.runtime.getManifest().host_permissions || []"),[]);
    assert.equal(await ui("chrome.tabs.query({active:true,currentWindow:true}).then(([tab])=>tab.url)"),url);
    const draft=()=>ui('document.querySelector("#lw-text").value');
    const importText=async()=>{
      await ui('document.querySelector("#lw-selection").onclick()');
      return draft();
    };
    assert.equal(await draft(),"","No automatic import on popup open");
    assert.equal(await importText(),"teh first sample");
    assert.equal(await ui('document.querySelectorAll(".lw-card").length'),1);
    await ui('document.querySelector(".lw-accept").click()');
    assert.equal(await draft(),"The first sample");
    await ui('document.querySelector("#lw-undo").click()');
    assert.equal(await draft(),"teh first sample");
    console.log("PASS native extension action, activeTab, explicit selection, review, accept and undo");

    const cards=()=>ui('document.querySelectorAll(".lw-card").length');
    await ui('document.querySelector("#lw-check").click()');
    assert.equal(await cards(),1);
    await pageEval("getSelection().removeAllRanges()");
    assert.equal(await importText(),"teh first sample");
    assert.equal(await cards(),1,"Rejected import must keep the current review");
    await ui('document.querySelector(".lw-accept").click()');
    assert.equal(await draft(),"The first sample");
    await ui('document.querySelector("#lw-undo").click()');
    const blockedPaste=extra=>ui(`(() => {
      const field=document.querySelector("#lw-text");
      field.select();
      const data=new DataTransfer();
      data.setData("text/plain","a".repeat(35998+${extra})+"\\r\\nb");
      const event=new ClipboardEvent("paste",{clipboardData:data,cancelable:true});
      field.dispatchEvent(event);
      return event.defaultPrevented;
    })()`);
    assert.equal(await blockedPaste(0),false,"36,000 units after newline normalization");
    assert.equal(await blockedPaste(1),true,"36,001 units after newline normalization");
    assert.equal(await select("ordinary"),16);
    await ui(`(async()=>{
      const pending=document.querySelector("#lw-selection").onclick();
      const field=document.querySelector("#lw-text");
      field.value="teh replacement";
      field.dispatchEvent(new Event("input"));
      await pending;
    })()`);
    assert.equal(await draft(),"teh replacement","Late import must leave a newer draft alone");
    await ui('document.querySelector("#lw-clear").click()');
    assert.equal(await importText(),"teh first sample");
    console.log("PASS rejected import retains actionable review, late replies are ignored and CRLF paste respects textarea limits");

    // Retain a nonempty draft across rejected imports. Exercise the real isolated world each time.
    const refused=async id=>{
      assert.equal(await importText(),"teh first sample",id+" unexpectedly imported");
      assert.match(await ui('document.querySelector("#lw-status").textContent'),/Select up to/);
    };
    for(const id of ["password","field","area"]){
      const selected=await pageEval("(()=>{const field=document.getElementById("+JSON.stringify(id)+");"+
        "field.focus();field.select();return document.activeElement===field && field.selectionEnd>0;})()");
      assert(selected,id+" could not be focused");
      await refused(id);
    }
    for(const role of ["textbox searchbox","TEXTBOX","searchbox textbox"]){
      await pageEval('document.getElementById("textbox").role='+JSON.stringify(role));
      assert(await select("textbox")>0);
      await refused(role);
    }
    await pageEval('document.getElementById("textbox").role="textbox"');
    for(const id of ["formLabel","editor","textbox","private","sensitive","span","oversize"]){
      assert(await select(id)>0,id+" had no selection");
      await refused(id);
    }
    await pageEval("getSelection().removeAllRanges()");
    await refused("empty");
    console.log("PASS password, text input, textarea, form, editable text, textbox, private and sensitive markup, spanning, oversize and empty selections");
    await ui('document.querySelector("#lw-clear").click()');
    assert.equal(await draft(),"");
    assert.equal(await select("limit"),36000);
    assert.equal((await importText()).length,36000,"The activeTab grant must still work after negative cases");
    assert.equal(await pageEval("document.body.innerHTML"),original);
    console.log("PASS 36,000 UTF-16 units and unchanged fixture markup");

    const example="Please cash the check and renew my fishing license. Check the tire pressure.";
    assert.equal(await ui("document.querySelector('#lw-region').value"),"keep");
    await ui("document.querySelector('#lw-clear').click()");
    await ui("document.querySelector('#lw-text').value="+JSON.stringify(example));
    await ui("document.querySelector('#lw-text').dispatchEvent(new Event('input'))");
    for(const [region,expected] of [["keep",[]],["ca",["cheque","licence"]],["gb",["cheque","licence","tyre"]]]) {
      await ui("document.querySelector('#lw-region').value="+JSON.stringify(region));
      await ui("document.querySelector('#lw-region').dispatchEvent(new Event('change'))");
      await ui("document.querySelector('#lw-check').click()");
      assert.deepEqual(await ui("Array.from(document.querySelectorAll('.lw-card strong'),s=>s.textContent)"),expected);
      assert.equal(await draft(),example);
    }
    console.log("PASS regional noun contexts, opt-in and unchanged draft");

    // Browser-owned pages must reject the ordinary import request. No page
    // access, permission change, content inspection or alternate path.
    await send("Target.closeTarget",{targetId:popupTarget.targetId});
    await until(async()=>!(await targets()).some(t=>t.targetId===popupTarget.targetId),"Popup stayed open");
    const restricted=chrome?"chrome://version/":"edge://version/";
    await send("Page.navigate",{url:restricted},page);
    const {ui:owned}=await openAction(restricted);
    const denied=await owned(`(async()=>{
      const execute=chrome.scripting.executeScript.bind(chrome.scripting);
      let refused=false;
      chrome.scripting.executeScript=async request=>{
        try{return await execute(request);}
        catch(error){refused=true;throw error;}
      };
      try{await document.querySelector("#lw-selection").onclick();}
      finally{chrome.scripting.executeScript=execute;}
      return refused;
    })()`);
    assert.equal(denied,true,"Browser must reject the extension request on its internal page");
    assert.equal(await owned('document.querySelector("#lw-text").value'),"");
    assert.match(await owned('document.querySelector("#lw-status").textContent'),/Select up to|unavailable/);
    console.log("PASS browser-owned page import returned no text");
  });
} finally {
  server.close();
  assert.equal(dirname(realpathSync(scratch)),temp);
  assert(basename(scratch).startsWith(prefix));
  rmSync(scratch,{recursive:true,force:true,maxRetries:8,retryDelay:150});
}
