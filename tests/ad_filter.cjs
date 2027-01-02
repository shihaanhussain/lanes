"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs"), path = require("node:path"), vm = require("node:vm");
const dir = path.join(__dirname, "../browser/lanes-filter");
const load = name => fs.readFileSync(path.join(dir,name), "utf8");
const manifest = JSON.parse(load("manifest.json"));
assert.deepEqual(manifest.permissions.sort(), ["activeTab", "declarativeNetRequest"]);
for (const key of ["background","host_permissions","content_scripts"]) assert(!(key in manifest));
const nodes={}, storage=new Map();
let rules=[], url="https://news.example/path?q=private", fail=false;
const node=()=>({append(){}, replaceChildren(){}, setAttribute(){}, focus(){}, dataset:{}});
const ctx=vm.createContext({URL, document:{body:node(),createElement:node,getElementById:id=>nodes[id]??=node()},
 navigator:{locks:{request:(_,cb)=>cb()}},
 chrome:{tabs:{query:async()=>[{id:5,url}]},declarativeNetRequest:{
   getDynamicRules:async()=>structuredClone(rules),
   getMatchedRules:async()=>({rulesMatchedInfo:[]}),
   async updateDynamicRules({addRules,removeRuleIds}){
     if(fail)throw Error();
     assert.deepEqual(Array.from(removeRuleIds),rules.map(r=>r.id));
     rules=structuredClone(addRules);
   }}},
 localStorage:{getItem:k=>storage.get(k)??null,setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)}});
(async()=>{
 await vm.runInContext(load("filter.js"),ctx);
 assert.equal(nodes.toggle.textContent,"Off");
 assert.equal(rules.length,0);
 url="https://other.example/";
 await nodes.except.onclick();
 assert.equal(storage.size,0);
 assert.match(nodes.status.textContent,/tab changed/);
 url="https://news.example/";
 await nodes.except.onclick();
 assert.equal(storage.get("exceptions"),'["news.example"]');
 await nodes.toggle.onclick();
 assert.equal(rules.length,3);
 assert.equal(new Set(rules.flatMap(r=>r.condition.requestDomains)).size,21);
 for(const rule of rules){
   assert.equal(rule.condition.domainType,"thirdParty");
   assert.equal(rule.action.type,"block");
   assert.deepEqual(rule.condition.resourceTypes,["script","image","sub_frame","media","xmlhttprequest","ping","object"]);
   assert.deepEqual(rule.condition.excludedTopDomains,["news.example"]);
 }
 url="https://changed.example/";
 await nodes.except.onclick();
 assert.match(nodes.status.textContent,/tab changed/);
 assert.deepEqual(rules[0].condition.excludedTopDomains,["news.example"]);
 url="https://news.example/";
 for(const rule of rules)delete rule.condition.resourceTypes;
 fail=true;
 await vm.runInContext("init()",ctx);
 assert.match(nodes.status.textContent,/Older rules/);
 assert.equal(nodes.toggle.disabled,false);
 assert.equal(rules[0].condition.resourceTypes,undefined);
 await nodes.toggle.onclick();
 assert.equal(nodes.toggle.textContent,"On");
 assert.equal(rules.length,3);
 fail=false;
 await nodes.toggle.onclick();
 assert.equal(nodes.state.textContent,"Filtering off");
 assert.equal(nodes.number.textContent,"\u2013");
 assert.equal(rules.length,0);
 assert.equal(storage.get("exceptions"),'["news.example"]');
 // Another popup changes the saved list. A stale toggle must not overwrite it.
 storage.set("exceptions",'["other.example"]');
 await nodes.toggle.onclick();
 assert.equal(rules.length,0);
 assert.match(nodes.status.textContent,/elsewhere/);
 assert.equal(storage.get("exceptions"),'["other.example"]');
 url="https://alpha.news.example/";
 storage.set("exceptions",'["alpha.news.example","news.example"]');
 await vm.runInContext("init()",ctx);
 assert.equal(nodes.except.hidden,true);
 assert.match(nodes.scope.textContent,/Inherited from news.example/);
 for(const bad of ["[bad", "null",JSON.stringify(Array(101).fill("example.test"))]){
   storage.set("exceptions",bad);
   await vm.runInContext("init()",ctx);
   assert.equal(nodes.reset.hidden,false);
   assert.equal(nodes.toggle.disabled,true);
   assert.equal(storage.get("exceptions"),bad);
   storage.set("exceptions",'["changed.example"]');
   await nodes.reset.onclick();
   assert.equal(storage.get("exceptions"),'["changed.example"]');
   storage.set("exceptions",bad);
   await vm.runInContext("init()",ctx);
   await nodes.reset.onclick();
   assert.equal(storage.has("exceptions"),false);
   assert.equal(nodes.reset.hidden,true);
   assert.equal(nodes.toggle.disabled,false);
   assert.equal(rules.length,0);
 }
 // A partially restored browser profile may retain only some rules.
 // The first rule alone is insufficient to reconstruct site exceptions.
 await nodes.toggle.onclick();
 assert.equal(rules.length,3);
 rules[1].condition.excludedTopDomains=["extra.example"];
 await nodes.except.onclick();
 assert.match(nodes.status.textContent,/changed elsewhere/);
 assert.equal(nodes.except.disabled,true);
 assert.deepEqual(rules[1].condition.excludedTopDomains,["extra.example"]);
 await vm.runInContext("init()",ctx);
 assert.match(nodes.state.textContent,/incomplete/i);
 assert.equal(nodes.toggle.disabled,false);
 await nodes.toggle.onclick();
 assert.equal(rules.length,0);
 assert.equal(storage.get("exceptions"),'["extra.example"]');
 await nodes.toggle.onclick();
 assert.ok(rules.every(r=>r.condition.excludedTopDomains[0]==="extra.example"));
 // Rule IDs alone cannot establish that the active conditions still match.
 rules[2].condition.resourceTypes=["image"];
 await vm.runInContext("init()",ctx);
 assert.match(nodes.state.textContent,/incomplete/i);
 rules.pop();
 await vm.runInContext("init()",ctx);
 assert.match(nodes.state.textContent,/incomplete/i);
 await nodes.toggle.onclick();
 assert.equal(rules.length,0);
 assert.equal(storage.get("exceptions"),'["extra.example"]');
 // Keep both sources when restoring after a partial update.
 await nodes.toggle.onclick();
 rules.pop();
 storage.set("exceptions",'["saved.test"]');
 await vm.runInContext("init()",ctx);
 await nodes.toggle.onclick();
 assert.deepEqual(JSON.parse(storage.get("exceptions")),["extra.example","saved.test"]);
 await nodes.toggle.onclick();
 rules.pop();
 rules[0].condition.excludedTopDomains=Array.from({length:100},(_,i)=>"s"+i+".test");
 rules[1].condition.excludedTopDomains=["outside.test"];
 await vm.runInContext("init()",ctx);
 assert.equal(nodes.toggle.disabled,false);
 await nodes.toggle.onclick();
 assert.equal(rules.length,0);
 assert.equal(vm.runInContext("snapshot.sites.length",ctx),101);
 assert.equal(nodes.toggle.disabled,true);
 await vm.runInContext("change('remove','outside.test')",ctx);
 assert.equal(nodes.toggle.disabled,false);
 await nodes.toggle.onclick();
 assert.equal(rules.length,3);
 assert.equal(rules[0].condition.excludedTopDomains.length,100);
 rules.pop();
 storage.set("exceptions","[bad");
 await vm.runInContext("init()",ctx);
 assert.equal(nodes.toggle.disabled,true);
 assert.equal(storage.get("exceptions"),"[bad");
 assert.equal(rules.length,2);
 console.log("PASS extension permissions, stale tabs, failed changes and concurrent updates");
})().catch(error=>{console.error(error); process.exitCode=1});
