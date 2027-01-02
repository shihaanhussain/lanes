const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const source = name => fs.readFileSync(path.join(__dirname, "../web", name + ".js"), "utf8");
const app = source("app");
const elements = {};
let input;
const context = vm.createContext({
  window: {pywebview: {_returnValuesCallbacks: {}}},
  document: {
    hidden: true, querySelector: key => elements[key],
    addEventListener(type, fn) { if (type === "input") input = fn; }
  },
  localStorage: {getItem() { return null; }, setItem() {}},
  Look: {apply() {}}, toast() {}, clearTimeout() {}
});
vm.runInContext(app.slice(0, app.indexOf("function pagePoll(")) + "\napi = {};", context);
const rest = context.window.lanesCanRest;
const field = type => ({tagName:"INPUT", type, isConnected:true, defaultValue:"", value:"",
  matches(selector) { return selector === ":disabled" && this.disabled; }});
function edit(target, value, isTrusted = true) {
  target.value = value;
  input({target, isTrusted});
}
for (const [type, value] of [["time","13:45"], ["date","2026-08-01"], ["datetime-local","2026-08-01T13:45"]]) {
  const f = field(type);
  edit(f, value, false);
  assert.ok(rest(), "synthetic input");
  edit(f, value);
  assert.ok(!rest(), type + " draft");
  edit(f, "");
  assert.ok(rest(), "cleared");
  f.defaultValue = value;
  edit(f, value);
  assert.ok(rest(), "reverted");
  f.defaultValue = "";
  for (const prop of ["readOnly", "disabled"]) {
    f[prop] = true;
    edit(f, value);
    f[prop] = false;
    assert.ok(rest(), prop);
  }
  edit(f, value);
  f.isConnected = false;
  assert.ok(rest(), "removed");
}
vm.runInContext(source("productivity"), context);
const light = elements["#pd-light"] = field("time");
const dark = elements["#pd-dark"] = field("time");
elements["#pd-daily"] = {checked:false};
elements["#pd-state"] = {};
vm.runInContext("Productivity.mountSchedule()", context);
elements["#pd-daily"].checked = true;
edit(light, dark.value);
light.onchange();
assert.ok(!rest(), "rejected schedule retains the edit");
edit(light, "08:00");
context.localStorage.setItem = () => { throw Error("full"); };
light.onchange();
assert.ok(!rest(), "failed save retains the edit");
context.localStorage.setItem = () => {};
light.onchange();
assert.ok(rest(), "saved schedule allows rest");
console.log("PASS tray date and time drafts, cleared and removed fields, and schedule saves");

async function downloadSchedule() {
  const time = elements["#dl-at"] = field("time");
  elements["#dl-add"] = {};
  let add;
  elements["#dl-got"] = {addEventListener(_, fn) { add = fn; }};
  Object.assign(context, {
    DL: {got: {}}, PICK: {when: "at", at: "11:00"}, dlMode: () => "file", dlPoll() {}
  });
  const find = source("find");
  const start = find.indexOf('$("#dl-got").addEventListener("click"');
  vm.runInContext(find.slice(start, find.indexOf('$("#dl-pick").onclick', start)), context);
  const submit = () => add({target: {closest: s => s === "#dl-add"}});
  edit(time, context.PICK.at);
  context.call = async () => "Could not queue";
  await submit();
  assert.ok(!rest(), "failed download keeps time draft");
  context.call = async () => {
    edit(time, context.PICK.at = "12:00");
    return "";
  };
  await submit();
  assert.ok(!rest(), "concurrent edit survives earlier submission");
  context.call = async () => "";
  await submit();
  assert.ok(rest(), "submitted time no longer blocks rest");
  console.log("PASS tray download scheduling, failed queue and concurrent edit");
}
downloadSchedule().catch(error => { console.error(error); process.exitCode = 1; });
