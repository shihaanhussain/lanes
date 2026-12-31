"use strict";
process.env.TZ = "America/Toronto";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = file => fs.readFileSync(path.join(__dirname, "..", "web", file), "utf8");
const shell = source("shell.js");
const tools = shell.slice(shell.indexOf("const TOOLS"), shell.indexOf("// The dock runs"));
const app = source("app.js");
const escapeHelper = app.slice(app.indexOf("const esc"), app.indexOf("const icon"));
assert.match(source("index.html"), /feature_timeline220\.js"><\/script>[\s\S]*<script src="shell\.js"/);

let mounted, active;
const paint = [];
const context2d = Object.fromEntries(["clearRect", "fillText", "beginPath", "moveTo", "lineTo", "stroke",
  "fillRect", "setLineDash", "arc", "fill"].map(key => [key, (...args) => paint.push([key, ...args])]));
const defaults = {"[data-period]": "24h", "[data-device]": "", "[data-pivot]": "", "[data-minutes]": "60",
  "[data-metric]": "0"};
const document = {
  get activeElement() { return active; },
  getElementById(id) { return mounted?.id === id ? mounted : null; },
  createElement() {
    const nodes = {};
    return {nodes, querySelector(selector) {
      return nodes[selector] ??= {
        hidden: ["[data-history]", "[data-record]", "[data-clear]", "[data-chart]", "[data-device-row]"].includes(selector),
        value: defaults[selector], width: 780, height: 228, clientWidth: 780,
        focus() { active = this; },
        contains() { return false; },
        getContext() { return context2d; },
        setAttribute(name, value) { this[name] = value; },
        replaceChildren(...children) { this.innerHTML = ""; this.children = children; }
      };
    }};
  }
};
const events = new Map();
const window = {
  addEventListener(name, callback) { events.set(name, callback); },
  removeEventListener(name, callback) { if (events.get(name) === callback) events.delete(name); }
};
const mountModal = (bg, cancel, initial) => {
  mounted = bg;
  bg.isConnected = true;
  bg.cancel = cancel;
  initial.focus();
  return () => {
    bg.isConnected = false;
    mounted = null;
    active = "launcher";
  };
};
const context = vm.createContext({window, document, mountModal,
  Option: class { constructor(text, value) { this.text = text; this.value = value; } },
  getComputedStyle: () => ({color: "#fff", getPropertyValue: () => ""})});
vm.runInContext(escapeHelper + source("feature_timeline220.js") + "\n" + tools, context);
const entry = vm.runInContext('TOOLS.find(([group]) => group === "System")[1].find(([name]) => name === "Performance Timeline")', context);
assert.equal(entry[3], window.Lanes220_timeline.open);

const t = 1798502400;
const points = [[t, 20, null, 30, null, 31, "<img src=x>"], [t + 60, 60, null, 40, null, 34, "Example.exe"]];
const summary = (count, appName) => ({
  samples: count, appSamples: count, apps: [[appName, count]],
  metrics: Object.fromEntries(["cpu", "gpu", "ram", "gpuTemp", "zoneTemp"].map(
    key => [key, {count, average: key === "gpu" ? null : count * 10, peak: key === "gpu" ? null : count * 15}]))
});
const calls = [];
let saved = [], enabled = false, nextRead, allowClear = false;
const connect = () => {
  window.pywebview = {api: {
    async timeline220_status() { return {enabled, count: saved.length, capacity: 10080}; },
    async timeline220_read(...args) {
      calls.push(["read", ...args]);
      if (nextRead) return nextRead;
      return {enabled, active: enabled, count: saved.length, capacity: 10080, points: saved, step: 60,
        from: t - 60, until: t + 120, before: args[1] ? summary(1, "<img src=x>") : null,
        after: args[1] ? summary(2, "Example.exe") : null};
    },
    async timeline220_record(value) {
      calls.push(["record", value]);
      enabled = value;
      if (value) saved = points;
      return {ok: true};
    },
    async timeline220_clear(confirm) {
      calls.push(["clear", confirm]);
      if (!allowClear) return {error: "Cancelled."};
      saved = [];
      return {ok: true};
    },
    async device_choices220() { return [{id: "audio:example", label: "<Example headset>"}]; }
  }};
  events.get("pywebviewready")();
};
const tick = () => new Promise(resolve => setImmediate(resolve));
const submit = {preventDefault() {}};

async function check() {
  entry[3]();
  const bg = mounted;
  entry[3]();
  assert.equal(mounted, bg);
  const node = name => bg.nodes[`[data-${name}]`];
  assert.equal(node("history").hidden, true);
  assert.equal(node("record").hidden, true);
  assert.match(bg.nodes['[role="status"]'].textContent, /desktop app/);
  assert.match(bg.innerHTML, /type="range"/);
  assert.match(bg.innerHTML, /type="datetime-local"/);
  connect();
  await tick();
  assert.deepEqual(calls, [["read", "24h", null, 60, null]]);
  assert.equal(node("record").textContent, "Start recording");
  assert.equal(node("clear").hidden, true);

  await node("record").onclick();
  assert.equal(node("record").textContent, "Stop recording");
  assert.equal(node("chart").hidden, false);
  assert.equal(node("device-row").hidden, false);
  assert.equal(node("device").children[1].text, "<Example headset>");
  assert.match(node("detail").textContent, /60%.*Example\.exe/);
  assert.match(node("apps").innerHTML, /&lt;img src=x&gt;/);
  assert.doesNotMatch(node("apps").innerHTML, /<img/);
  assert.ok(paint.some(([method]) => method === "arc"));
  node("sample").value = 0;
  node("sample").oninput();
  assert.match(node("detail").textContent, /20%.*<img src=x>/);
  assert.match(node("sample")["aria-valuetext"], /20%/);
  node("metric").value = "1";
  node("metric").onchange();
  assert.match(node("gap").textContent, /No readings/);

  node("pivot").value = "2026-12-28T12:00";
  node("minutes").value = "15";
  node("device").value = "audio:example";
  await node("history").onsubmit(submit);
  assert.deepEqual(calls.at(-1), ["read", "24h", Date.parse("2026-12-28T12:00") / 1000, 15, "audio:example"]);
  assert.match(node("comparison").innerHTML, /\+10 pp/);
  assert.match(node("comparison").innerHTML, /&lt;img src=x&gt;/);
  assert.doesNotMatch(node("comparison").innerHTML, /<img/);

  window.pywebview.api.device_choices220 = async () => [];
  await node("history").onsubmit(submit);
  assert.equal(node("device").value, "audio:example");
  assert.equal(calls.at(-1).at(-1), "audio:example");
  node("pivot").value = "2026-03-08T02:30";
  const prior = calls.length;
  await node("history").onsubmit(submit);
  assert.equal(calls.length, prior);
  node("pivot").value = "2026-11-01T01:30";
  node("pivot").oninput();
  assert.equal(node("fold-row").hidden, false);
  node("fold").value = "last";
  await node("history").onsubmit(submit);
  assert.equal(calls.at(-1)[2], Date.parse("2026-11-01T06:30Z") / 1000);

  node("pivot").value = "1969-12-30T12:00";
  await node("record").onclick();
  assert.equal(enabled, false);
  await node("record").onclick();
  assert.equal(enabled, true);
  assert.equal(node("record").textContent, "Stop recording");
  node("pivot").value = "";
  nextRead = {error: "synthetic failure"};
  node("record").focus();
  const refresh = node("history").onsubmit(submit);
  node("metric").focus();
  await refresh;
  assert.equal(active, node("metric"));
  assert.equal(node("record").textContent, "Stop recording");
  nextRead = null;
  await node("record").onclick();
  assert.equal(node("clear").hidden, false);
  await node("clear").onclick();
  assert.match(bg.nodes['[role="status"]'].textContent, /Cancelled/);
  allowClear = true;
  await node("clear").onclick();
  assert.equal(node("chart").hidden, true);
  assert.equal(node("clear").hidden, true);

  let finish;
  nextRead = new Promise(resolve => { finish = resolve; });
  const pending = node("history").onsubmit(submit);
  await tick();
  bg.cancel();
  assert.equal(active, "launcher");
  assert.equal(events.size, 0);
  finish({points});
  await pending;
  assert.equal(mounted, null);
}

check().then(() => console.log("timeline220 UI passed")).catch(error => {
  console.error(error);
  process.exitCode = 1;
});
