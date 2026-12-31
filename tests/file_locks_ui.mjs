// Node only. The dialog and bridge run against fixtures with no desktop or file picker.
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import vm from "node:vm";

class Element {
  constructor() {
    this.attributes = new Map();
    this.children = [];
    this.textContent = "";
  }
  setAttribute(name, value) { this.attributes.set(name, value); }
  removeAttribute(name) { this.attributes.delete(name); }
  append(child) { this.children.push(child); }
  replaceChildren() { this.children.length = 0; }
  addEventListener(name, handler) { this[name+"Handler"] = handler; }
}

let dialog;
const dialogs = [];
class Dialog extends Element {
  set innerHTML(html) {
    this.controls = new Map();
    if (this.id==="fx-power-panel") {
      for (const [, id] of html.matchAll(/id="(fp-[^"]+)"/g)) this.controls.set("#"+id, new Element());
      for (const [, name] of html.matchAll(/data-fp="([^"]+)"/g)) this.controls.set('[data-fp="'+name+'"]', new Element());
      this.controls.set("progress", new Element());
      return;
    }
    assert.match(html, /data-lock="check" aria-describedby="fx-lock-file fx-lock-help"/);
    for (const [selector, element] of [
      ["output", /<output[^>]*>/], ["ul", /<ul[^>]*>/], ['[role="status"]', /<p role="status"[^>]*>/],
      ['[data-lock="close"]', /<button[^>]*data-lock="close"[^>]*>/],
      ['[data-lock="pick"]', /<button[^>]*data-lock="pick"[^>]*>/],
      ['[data-lock="check"]', /<button[^>]*data-lock="check"[^>]*>/]
    ]) {
      const tag = html.match(element)?.[0];
      assert.ok(tag, selector);
      const node = new Element();
      node.hidden = tag.includes(" hidden");
      this.controls.set(selector, node);
    }
  }
  querySelector(selector) { return this.controls.get(selector); }
  showModal() { this.open = true; }
  close() { this.open = false; this.closeHandler(); }
  remove() {
    dialogs.splice(dialogs.indexOf(this), 1);
    dialog = dialogs.at(-1) || null;
  }
}

const calls = [];
const api = {power_pick:()=>{}, power_lockers:()=>{}};
const stub = new Element();
let respond;
const context = vm.createContext({
  api, $:selector=>selector.endsWith("-panel")?dialogs.find(node=>"#"+node.id===selector):stub,
  clearTimeout(){},
  setTimeout(){assert.fail("An idle file lock dialog started a timer");},
  window:{}, pagePoll:()=>{}, IntersectionObserver:class {}, addEventListener(){},
  document:{
    addEventListener(){},
    body:{append(node){dialogs.push(node); dialog=node;}},
    createElement(tag){return tag==="dialog"?new Dialog():new Element();}
  },
  async call(method, ...args) {
    calls.push([method, ...args]);
    return respond(method, ...args);
  }
});
vm.runInContext(readFileSync(new URL("../web/files.js", import.meta.url), "utf8"), context);
const run = source=>vm.runInContext(source, context);
const output = ()=>dialog.querySelector("output");
const status = ()=>dialog.querySelector('[role="status"]').textContent;
const list = ()=>dialog.querySelector("ul");
const button = name=>dialog.querySelector('[data-lock="'+name+'"]');
const fixture = "C:/fixture/<file>.txt";

run("FX.cols = [{items:[{path:'C:/document'},{path:'C:/folder', dir:true},{path:'C:/cloud', cloud:true}]}]");
for (const [selection, visible] of [[["C:/document"],true], [["C:/folder"],false],
                                     [["C:/cloud"],false], [["C:/document","C:/folder"],false]]) {
  context.selection = selection;
  assert.equal(run('FX.sel=selection;fxMenu().some(item=>item.label==="Who is using this file?")'), visible);
}

run("fxLocks()");
assert.equal(dialog.attributes.get("aria-labelledby"), "fx-lock-title");
assert.equal(button("pick").autofocus, true);
assert.equal(button("check").hidden, true);
assert.equal(calls.length, 0);

respond = ()=>fixture;
await button("pick").onclick();
assert.equal(output().value, fixture);
assert.equal(button("check").hidden, false);
assert.deepEqual(calls, [["power_pick"]]);

let finish;
respond = ()=>new Promise(resolve=>{finish=resolve;});
const check = button("check");
const pending = check.onclick();
assert.equal(check.attributes.get("aria-disabled"), "true");
assert.match(status(), /Checking/);
await check.onclick();
await button("pick").onclick();
assert.deepEqual(calls, [["power_pick"],["power_lockers",fixture]]);
finish({apps:[{name:"<App>",pid:4}]});
await pending;
assert.equal(check.attributes.has("aria-disabled"), false);
assert.equal(check.textContent, "Check again");
assert.equal(list().children[0].textContent, "<App> (PID 4)");
assert.match(status(), /1 application/);

respond = ()=>"";
await button("pick").onclick();
assert.equal(output().value, fixture);
assert.equal(list().hidden, false);
respond = ()=>({apps:[]});
await check.onclick();
assert.equal(list().hidden, true);
assert.equal(list().children.length, 0);
assert.match(status(), /no applications/);
respond = ()=>({error:"Windows denied access."});
await check.onclick();
assert.equal(status(), "Windows denied access.");

respond = ()=>"C:/another.txt";
await button("pick").onclick();
assert.equal(output().value, "C:/another.txt");
assert.equal(status(), "");
assert.equal(check.textContent, "Check file");
button("close").onclick();
assert.equal(dialog, null);

run("FX.sel=['C:/document']");
respond = ()=>new Promise(resolve=>{finish=resolve;});
run('fxMenu().find(item=>item.label==="Who is using this file?").run()');
assert.deepEqual(calls.at(-1), ["power_lockers","C:/document"]);
assert.equal(button("close").autofocus, true);
button("close").onclick();
run("fxLocks()");
finish({apps:[{name:"Old",pid:9}]});
await Promise.resolve();
await Promise.resolve();
assert.equal(status(), "");
assert.equal(list().children.length, 0);
button("close").onclick();
assert.ok(calls.every(([method])=>["power_pick","power_lockers"].includes(method)));

respond = method=>({
  power_state:{}, power_pick:fixture, pick_folder:"C:/folder", power_lockers:{apps:[]}
})[method];
await run("fxPower()");
const power = dialog;
const powerAct = fp=>power.clickHandler({target:{closest:()=>({dataset:{fp}})}});
assert.deepEqual(calls.at(-1), ["power_state"]);
await powerAct("locks");
assert.equal(output().value, "");
assert.equal(button("check").hidden, true);
assert.deepEqual(calls.at(-1), ["power_state"]);
button("close").onclick();

await powerAct("file");
await powerAct("locks");
assert.equal(output().value, fixture);
assert.deepEqual(calls.at(-1), ["power_lockers",fixture]);
button("close").onclick();

await powerAct("source");
await powerAct("locks");
assert.equal(output().value, "");
assert.deepEqual(calls.at(-1), ["pick_folder"]);
button("close").onclick();
await powerAct("close");
assert.equal(dialog, null);
// File Power must remember a restored single-file copy, including its running state.
context.setTimeout = (_, ms) => assert.equal(ms, 600);
for (const busy of [true, false]) {
  respond = method=>({
    power_state:{source:fixture,source_is_file:true,busy}, power_lockers:{apps:[]}
  })[method];
  await run("fxPower()");
  const reopened = dialog;
  await reopened.clickHandler({target:{closest:()=>({dataset:{fp:"locks"}})}});
  assert.equal(output().value, fixture);
  assert.deepEqual(calls.at(-1), ["power_lockers",fixture]);
  button("close").onclick();
  reopened.close();
}
console.log("PASS File lock dialog with mocked bridge");
