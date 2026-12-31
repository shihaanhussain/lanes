const assert=require("node:assert/strict");
const src=require("fs").readFileSync(process.argv[2]||require("path").join(__dirname,"..","web","app.js"),"utf8");
const code=src.slice(src.indexOf("  let watchId=0"),src.indexOf('  add("#route-check"'));
const elements=new Map();
const events=new Map();
const document={createElement(){return {}},addEventListener(event,fn){events.set(event,fn);}};
const $=key=>{
  if(!elements.has(key))elements.set(key,{
    children:[],textContent:"",hidden:true,
    append(str){this.textContent+=str},
    prepend(el){this.children.unshift(el.textContent)},
    replaceChildren(){this.children=[]},
    focus(){document.activeElement=this},
    click(){this.onclick()},
  });
  return elements.get(key);
};
const results=[{online:true,name:"Ethernet",ms:12},{online:false},{online:true,name:"Wi-Fi",ms:20},{online:true,name:"Ethernet",ms:11}];
const requests=[],timers=new Map();
let clock=0,pagehide;
const schedule=(fn,ms)=>{timers.set(ms,fn);return ms;};
const clear=ms=>timers.delete(ms);
const click=ms=>{
  const callback=timers.get(ms);
  assert.ok(callback,"timer scheduled for "+ms+" ms");
  clear(ms);
  return callback();
};
const call=async method=>{
  requests.push(method);
  const result=results.shift();
  if(result instanceof Error)throw result;
  return result;
};
new Function("$","window","document","setTimeout","clearTimeout","api","performance",code)($,{
  addEventListener(event,fn){assert.equal(event,"pagehide");pagehide=fn;},
},document,schedule,clear,{
  observe_path:()=>call("observe_path"),observe_gateway:()=>call("observe_gateway"),
},{now:()=>clock});
const watch=$("#path-watch"),stop=$("#path-stop"),options=$("#path-watch-options");
const history=$("#path-history"),summary=$("#path-summary");
const flush=()=>new Promise(resolve=>setImmediate(resolve));
async function run(){
 assert.equal(watch.hidden,false);
 assert.equal(options.hidden,false);
 assert.equal(stop.hidden,true);
 assert.equal(requests.length,0);
 watch.click();
 assert.equal(options.disabled,true);
 assert.equal(document.activeElement,stop);
 await flush();
 for(let i=1;i<4;i++){
  clock+=4000;await click(4000);
 }
 const rows=history.children;
 assert.equal(rows.length,4);
 assert.match(rows[1],/Wi-Fi.*4 s/);
 assert.match(rows[0],/Ethernet/);
 assert.deepEqual(requests,Array(4).fill("observe_path"));
 click(90000);
 assert.equal(watch.disabled,false);
 assert.equal(options.disabled,false);
 assert.equal(stop.hidden,true);
 assert.equal(document.activeElement,watch);
 assert.match(summary.textContent,/3\/4 verified/);
 assert.equal(timers.size,0);

 $("#path-watch-local").checked=true;
 results.push({state:"unknown",name:"Ethernet"},{state:"reachable",name:"Ethernet"},
              {state:"unreachable",name:"Ethernet"},new Error(),{state:"reachable",name:"Wi-Fi <fixture>"});
 watch.click();
 await flush();
 for(let i=1;i<5;i++){
  clock+=4000;await click(4000);
 }
 assert.deepEqual(requests.slice(4),Array(5).fill("observe_gateway"));
 assert.match(history.children[0],/Wi-Fi <fixture> · Gateway reachable.*8 s/);
 assert.match(history.children[1],/Check unavailable/);
 assert.match(history.children[3],/Gateway reachable$/);
 assert.match(history.children[4],/Gateway state unknown$/);
 assert.match(summary.textContent,/2\/5 reported gateway reachable/);
 stop.click();
 assert.match(summary.textContent,/Stopped/);
 assert.equal(history.children.length,5);
 assert.equal(timers.size,0);

 let finish;
 results.push(new Promise(resolve=>{finish=resolve;}));
 watch.click();
 const start=src.indexOf("function showTab(");
 const end=src.indexOf("  tab = v;",start);
 assert.ok(start>=0 && end>start,"showTab cleanup must precede tab assignment");
 const onTab=src.slice(start,end);
 $("#noise-stop").disabled=true;
 new Function("$",onTab+"} showTab('overview');")($);
 finish({state:"reachable"});
 await flush();
 assert.match(summary.textContent,/Stopped/);
 assert.equal(history.children.length,0);
 assert.equal(timers.size,0);

 results.push({state:"unknown"});
 watch.click();
 await flush();
 document.hidden=true;
 events.get("visibilitychange")();
 assert.match(summary.textContent,/Stopped/);
 assert.equal(stop.hidden,true);
 assert.equal(timers.size,0);

 document.hidden=false;
 // A throttled WebView may deliver a scheduled sample before its overdue end timer.
 results.push({state:"unknown"});
 watch.click();
 await flush();
 const beforeDeadline=requests.length;
 clock+=91000;
 await click(4000);
 assert.equal(requests.length,beforeDeadline);
 assert.equal(timers.size,0);
 assert.match(summary.textContent,/Watch complete/);

 results.push(new Promise(resolve=>{finish=resolve;}));
 watch.click();
 clock+=91000;
 finish({state:"reachable"});
 await flush();
 assert.equal(history.children.length,0);
 assert.equal(timers.size,0);
 assert.match(summary.textContent,/No checks completed/);

 results.push({state:"unknown"});
 watch.click();
 await flush();
 pagehide();
 assert.match(summary.textContent,/Stopped/);
 assert.doesNotMatch(summary.textContent,/left|Reading/);
 assert.equal(stop.hidden,true);
 assert.equal(timers.size,0);
 results.push(new Promise(resolve=>{finish=resolve;}),{state:"busy"},{state:"busy"},{state:"reachable"});
 watch.click();
 stop.click();
 watch.click();
 await flush();
 await click(1000);
 assert.equal(history.children.length,0);
 assert.match(summary.textContent,/Waiting/);
 finish({state:"unreachable"});
 await flush();
 await click(1000);
 assert.equal(history.children.length,1);
 assert.match(summary.textContent,/1\/1 reported gateway reachable/);
 pagehide();
 assert.match(summary.textContent,/1\/1 reported gateway reachable.*Stopped/);
 assert.equal(timers.size,0);
 results.push(new Promise(resolve=>{finish=resolve;}));
 watch.click();
 pagehide();
 finish({state:"reachable"});
 await flush();
 assert.equal(summary.textContent,"Stopped");
 assert.equal(timers.size,0);
 console.log("PASS internet and local recovery, status order, focus, timeout, stop, navigation, visibility and late response");
}
run().catch(e=>{console.error(e);process.exitCode=1;});

