// A previous sign-in must not clear or repaint a newer session.
const vm = require("node:vm"), fs = require("node:fs"), assert = require("node:assert/strict");
const source = fs.readFileSync(process.argv[2],"utf8").split("<script>")[1].split("</script>")[0];
const dom = {}, pending = [];
const box = vm.createContext({
  document:{getElementById:id=>dom[id] ||= {dataset:{}},addEventListener(){}},
  location:{hash:""}, navigator:{userAgent:""}, setTimeout(){}, clearTimeout(){},
  fetch:()=>new Promise(done=>pending.push(done))
});
vm.runInContext(source,box);
(async () => {
  const old = vm.runInContext('key="first"; ask("now").catch(()=>{})',box);
  vm.runInContext('key="second"',box);
  pending.shift()({status:401});
  await old;
  assert.equal(vm.runInContext("key",box),"second");
  const a=vm.runInContext('draw=()=>{}; look()',box), b=vm.runInContext("look()",box);
  pending[1]({ok:true,json:()=>({pc:"current"})});
  await b;
  pending[0]({ok:true,json:()=>({pc:"stale"})});
  await a;
  assert.equal(vm.runInContext("now.pc",box),"current");
})().catch(e=>{console.error(e);process.exitCode=1;});
