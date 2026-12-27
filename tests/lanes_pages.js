// Run the actual renderers, event handlers and read scheduler with a tiny DOM stand-in.
const assert = require("node:assert/strict"), fs = require("node:fs"), vm = require("node:vm");
const [arity, state] = JSON.parse(fs.readFileSync(0));
const read = file => fs.readFileSync(__dirname + "/../web/" + file, "utf8");
const app = read("app.js"), events = {}, els = {}, calls = [], timers = new Map();
let now = 0, serial = 0, last, focused, active = null;
function element(name) {
  return { name, dataset: {}, style: {}, contains: x => x === active && active != null,
    focus() { focused = this; }, addEventListener(type, f) { events[name + type] = f; } };
}
function $(name) {
  if (name === ".modal-bg" || name === ".px-wires") return null;
  return els[name] ||= element(name);
}
const document = { ...element("doc"), createElement: () => last = element("modal"), hidden: false, activeElement: {} };
const timer = (fn, delay) => { timers.set(++serial, {fn, delay}); return serial; };
const clear = id => timers.delete(id);
const hostile = '"><img src=x onerror=bad()>';
const ai = {...state, game: false, error: "", log: [{t: 99, app: hostile, did: hostile, end: hostile, sent: [hostile]}]};
ai.apps[0].name = hostile;
ai.setup = {editor: hostile};
const p = {id: "abc", name: hostile, host: hostile, user: hostile, kind: "http", port: 8080, locked: true, stuck: "", said: null};
const px = {proxies:[p], use:{apps:p.id, downloads:p.id, torrents:""}, lost:false, other:false};
const reply = {ai_state: () => ai, px_state: () => px, ai_answer: () => true};
const context = vm.createContext({document, window:{}, CSS:{escape: String}, performance:{now: () => now},
  $, $$: () => [], addEventListener(){}, ResizeObserver: class {observe(){}},
  setTimeout:timer, setInterval:timer, clearTimeout:clear, clearInterval:clear,
  icon: () => "", popMenu(){}, toast(){}, mountModal(){return () => {};},
  call: async (name, ...args) => {
    calls.push([name, ...args]);
    return reply[name] ? reply[name](...args) : "";
  }});
function run(s) { return vm.runInContext(s, context); }
run('let tab="ai";' + app.slice(app.indexOf("const esc ="), app.indexOf("const icon =")) +
  app.slice(app.indexOf("const pagePolls"), app.indexOf("function toast")) +
  app.slice(app.indexOf("const setVal ="), app.indexOf("const call =")) + read("ai.js") + read("proxies.js"));
const {AI, PX, AI_PAGE, PX_PAGE, Layouts, loadAi, loadProxies, pxWork, pxTest, pxUse, pxDo, aiMove, pageContent} =
  run("({AI, PX, AI_PAGE, PX_PAGE, Layouts, loadAi, loadProxies, pxWork, pxTest, pxUse, pxDo, aiMove, pageContent})");
const clean = html => assert(!html.includes("<img"), html.slice(0, 90));
const count = name => calls.filter(c => c[0] === name).length;
const next = () => new Promise(resolve => setImmediate(resolve));
const click = (act, id, trusted=true) => ({isTrusted:trusted, detail:1, target:{closest: s => s === "[data-do]" ? {dataset:{do:act,id}} : null}});
async function main() {
  await loadAi();
  AI.open.add("99");
  for (const draw of Object.values(AI_PAGE)) clean(draw());
  ai.game = true; assert.match(AI_PAGE.words(), /game is running/); ai.game = false;
  ai.on = false; await loadAi(); assert.match(AI_PAGE.lanes(), /Switched off/); assert.equal(timers.size, 0);
  ai.error = hostile; clean(AI_PAGE.first()); assert(!AI_PAGE.first().includes('data-do="other"'));
  ai.on = true; ai.error = "";
  Layouts.set("ai","diary");
  const ask = id => {
    ai.ask = {id, seconds: 10, yes:hostile, app:hostile, title:hostile, rows:[[hostile,hostile]]};
    context.window.aiAsk(ai.ask);
  };
  const answer = (id, trusted) => events["#v-aiclick"](click("yes",id,trusted));
  ask("a"); clean(AI_PAGE.diary()); answer("a"); assert.equal(count("ai_answer"), 0);
  ask("b"); now = 700; answer("a"); answer("b",false);
  assert.equal(count("ai_answer"), 1);
  assert.deepEqual(calls.find(c => c[0] === "ai_answer"), ["ai_answer","a",false]);
  answer("b"); answer("b"); await next();
  assert.equal(count("ai_answer"), 2); assert(!AI_PAGE.diary().includes("ai-wait"));
  run('tab="other"'); ask("c"); const old = AI.shut;
  clean(last.innerHTML); assert(last.innerHTML.includes('data-a="1" disabled'));
  ask("d"); now += 700; await old(true,{isTrusted:true}); assert.equal(count("ai_answer"),3);
  let blocked = false;
  events.dockeydown({repeat:true, key:"Enter",target:{closest:()=>true},preventDefault(){blocked=true;}});
  assert(blocked);
  now += 11000; await AI.shut(true,{isTrusted:true}); assert.equal(count("ai_answer"),3);
  await AI.shut(false); ai.ask = null;
  run('tab="ai"'); await loadAi();
  let finish;
  reply.ai_lane = () => new Promise(r => finish = r);
  const change = aiMove("search","no"); aiMove("search","yes"); assert.equal(count("ai_lane"),1);
  finish(""); await change; await aiMove("tidy","yes"); assert.equal(count("ai_lane"),1);
  reply.ai_switch = () => {throw Error("offline");};
  const sw = {dataset:{sw:"on"}, checked:false};
  events["#v-aichange"]({target:sw}); await next(); assert(sw.checked && !AI.saving);
  const apps = ai.apps; ai.apps = []; ai.on = false; await loadAi();
  assert.match($("#ai-body").innerHTML,/Pick your app/);
  ai.apps = apps; ai.on = true; await loadAi();
  reply.ai_connect = () => "";
  await run('pageWork(AI,loadAi,()=>aiDo.connect({dataset:{id:"editor"}}))');
  assert.equal(AI.work,"lines"); clean($("#ai-body").innerHTML);
  context.modal = async () => [];
  await run("aiDo.forget()"); assert.deepEqual(calls.at(-1), ["ai_forget","editor"]);
  loadAi.stop();
  run('tab="proxies"'); await loadProxies();
  PX.edit = p.id; p.said = {ok:true, ip:hostile, ms:hostile};
  for (const draw of Object.values(PX_PAGE)) clean(draw());
  p.id = hostile; clean(PX_PAGE.columns()); clean(PX_PAGE.wires()); p.id = "abc";
  px.lost = true;
  assert(!/Going through|In use|Your address stays/.test(PX_PAGE.route()));
  assert.match(PX_PAGE.wires(), /data-do="clear" data-id="apps">Leave it/);
  await pxDo.clear({dataset:{id:"apps"}}); assert.deepEqual(calls.at(-1),["px_use","apps",""]);
  px.lost = false; px.proxies = [];
  assert.match(PX_PAGE.form(), /Missing proxy/);
  px.proxies = [p]; p.said = null;
  px.other=true; assert(!PX_PAGE.route().includes("Going direct")); px.other=false;
  p.stuck=hostile; clean(PX_PAGE.route()); assert(!PX_PAGE.route().includes("Your address stays")); p.stuck="";
  await pxDo.remove({dataset:{id:"abc"}}); assert.deepEqual(calls.at(-1), ["px_remove","abc"]);
  assert(!run('pxFits("torrents","abc")'));
  run('pxPull={id:1,on:true,u:"apps",to:"abc"};pxDrop({pointerId:2,type:"pointerup"})');
  assert(run('pxPull.id===1')); run('pxPull=null');
  reply.px_use = () => new Promise(r => finish = r);
  const changePx = pxUse("apps",""); pxUse("apps",p.id); assert.equal(count("px_use"),2);
  finish("refused"); await changePx;
  reply.px_test = () => {throw Error("offline");};
  PX.work = "done"; PX.edit = p.id; await pxWork(() => pxTest(p.id));
  assert(!PX.busy.size && !PX.saving); assert.match(PX_PAGE.done(), /Test again/);
  PX.work = "form"; PX.edit = "abc";
  $("#px-word").value = ""; $("#px-at").value = "example.com:80";
  $("#px-name").value = "n"; $("#px-user").value = "u"; $("[name=px-kind]:checked").value = "http";
  const form = {reset(){}}, submit = () => events["#v-proxiessubmit"]({target:form,preventDefault(){}});
  reply.px_save = () => new Promise(r => finish = r);
  submit(); submit();
  assert.equal(count("px_save"),1);
  assert.deepEqual(calls.at(-1),["px_save","n","http","example.com:80","u",null,"abc"]);
  run('tab="other"'); finish({id:"new"}); await next();
  assert(!PX.busy.size && !PX.saving); assert.equal(count("px_test"),2);
  px.proxies = [{...p,id:"new"}]; run('tab="proxies"'); await loadProxies();
  assert.match($("#px-body").innerHTML,/Test again/);
  reply.px_state = () => {throw Error("offline");};
  await loadProxies(); assert([...timers.values()].some(t => t.delay >= 5000));
  reply.px_state = () => new Promise(r => finish = r);
  const late = loadProxies(); loadProxies.stop(); reply.px_state = () => px;
  await loadProxies(); finish({proxies:[],use:{}}); await late; assert.equal(PX.s,px);
  const el = element("body"), on = document.activeElement = element("old"), button = element("new");
  on.dataset = button.dataset = {do:"edit",id:hostile}; let inside=true;
  el.contains = () => inside; Object.defineProperty(el,"innerHTML",{set(){inside=false;}});
  context.$$ = () => [button]; pageContent(el,"new"); assert.equal(focused,button);
  assert(calls.every(([fn,...args])=>arity[fn] === args.length));
  for (const fn of ["ai_switch","ai_state","ai_answer","ai_lane","ai_forget","ai_connect",
                    "px_use","px_test","px_save","px_state","px_remove"]) assert(count(fn),fn);
  assert.match(read("proxies.js"), /setAttribute\("aria-label", b.textContent/);
  assert.match(read("ai.js"), /<dd tabindex="0">/);
  const css=read("style.css");
  assert.match(css, /max-width: 930px[^]*?\.px-cols aside/);
  assert.match(css, /prefers-reduced-motion: reduce\) \{ \.ai-lane, \.px-to, \.ai-left i/);
  console.log("Page checks passed");
}
main().catch(e=>{console.error(e);process.exitCode=1;});
