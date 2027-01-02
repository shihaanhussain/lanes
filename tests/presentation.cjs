"use strict";
// Run both real clients without network access or PowerPoint.
const vm = require("node:vm"), fs = require("node:fs"), path = require("node:path"), assert = require("node:assert/strict");
const load = file => fs.readFileSync(path.join(__dirname, "../web", file), "utf8");
const el = () => ({ dataset:{}, children:[], addEventListener(){}, setAttribute(){},
  replaceChildren(...children){ this.children = children; }, click(){ this.onclick(); } });
const nodes = {}, get = id => nodes[id] ||= el(), events = {}, sent = [];
const mobile = vm.createContext({
  document:{ getElementById:get, createElement:el, addEventListener(k,f){ events[k] = f; } },
  location:{hash:""}, navigator:{userAgent:""}, setTimeout(){}, clearTimeout(){}, sent,
});
const run = s => vm.runInContext(s, mobile);
run(load("onphone.html").split("<script>")[1].split("</script>")[0]);
run('key="phone"; ask=async (name,args)=>{sent.push([name,args]);return {}}; look=()=>{}');
const desktop = vm.createContext({ $:get, pagePoll(){}, toast(){}, sent,
  modal: async o => [o.fields[0].options[desktop.pick]],
  call: async (...args) => {sent.push(args); return {grant:"token",name:"sample",count:3,ok:true};} });
vm.runInContext(load("phone.js"),desktop);
(async () => {
  for (const [i, layout] of ["pad","cues","grid"].entries()){
    desktop.pick = i;
    await vm.runInContext('PH.s={phones:[{id:"phone",name:"Paired"}]}; phDo.slides({dataset:{id:"phone"}})', desktop);
    assert.deepEqual([...sent.pop()],["phone_slides","approve","phone","token",layout]);
    sent.length = 0;
    const s = {grant:"token"+i,layout,revision:"rev",count:3,slide:1,seconds:120,expires:Date.now()+120000};
    if (i===1) Object.assign(s,{title:"Today",notes:"<b>Private</b>",upcoming:"Tomorrow"});
    if (i===2) s.titles=["Now","Later","End"];
    mobile.sample = s;
    run("now = {slides:{...sample}}; drawSlides(now.slides); now = {slides:{...sample}}; drawSlides(now.slides)");
    assert.equal(nodes.remote.hidden,false);
    assert.equal(nodes["slide-notes"].textContent, s.notes || "");
    assert.equal(nodes["slide-prev"].disabled,true);
    assert.equal(nodes["slide-grid"].children.length, i===2 ? 3 : 0);
    if (i===2) nodes["slide-grid"].children[2].click();
    else await nodes["slide-forward"].onclick();
    assert.deepEqual({...sent.pop()[1]},{grant:s.grant,revision:"rev",target:i===2 ? 3 : 2});
    events.keydown({key:"Escape"});
    assert.equal(nodes.remote.hidden,true);
    assert.equal(nodes["slide-notes"].textContent,"");
    assert.deepEqual({...sent.pop()[1]},{grant:s.grant,stop:true});
    run("now = {slides:{...sample}}; drawSlides(now.slides)");
    assert.equal(nodes.remote.hidden,true);
    run('now = {slides:{...sample,grant:"another",expires:Date.now()-1}}; drawSlides(now.slides)');
    assert.equal(nodes.remote.hidden,true);
  }
  console.log("PASS desktop consent and mobile controls in all three layouts");
})().catch(e=>{console.error(e);process.exitCode=1;});
