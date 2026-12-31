"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = name => fs.readFileSync(path.join(__dirname, "..", "web", name), "utf8");
const html = source("index.html");
const shell = source("shell.js");
assert.match(html, /feature_timeline\.js"><\/script>[\s\S]*<script src="shell\.js"/);
const tools = shell.slice(shell.indexOf("const TOOLS"), shell.indexOf("// The dock runs"));
const app = source("app.js");
const escapeHelper = app.slice(app.indexOf("const esc"), app.indexOf("const icon"));

let mounted, active, reply;
const document = {
  get activeElement() { return active; },
  getElementById(id) { return mounted?.id === id ? mounted : null; },
  createElement() {
    const nodes = {};
    return {nodes, querySelector(selector) {
      return nodes[selector] ??= {
        disabled: false,
        focus() { active = this; },
        replaceChildren() { this.innerHTML = ""; }
      };
    }};
  }
};
const calls = [];
const events = new Map();
const window = {
  addEventListener(name, callback) { events.set(name, callback); },
  removeEventListener(name, callback) {
    assert.equal(events.get(name), callback);
    events.delete(name);
  },
  pywebview: {api: {
  timeline210_read(...args) {
    calls.push(args);
    return new Promise(resolve => { reply = resolve; });
  }
}}};
const mountModal = (bg, cancel, initial) => {
  mounted = bg;
  bg.cancel = cancel;
  bg.isConnected = true;
  initial.focus();
  return () => {
    bg.isConnected = false;
    mounted = null;
    active = "launcher";
  };
};
const context = vm.createContext({window, document, mountModal});
vm.runInContext(escapeHelper + source("feature_timeline.js") + "\n" + tools, context);
const entry = vm.runInContext('TOOLS.find(([group]) => group === "System")[1].find(([name]) => name === "Lanes Timeline")', context);
assert.equal(entry[3], window.Lanes210_timeline.open);

async function check() {
  entry[3]();
  const first = mounted;
  entry[3]();
  assert.equal(mounted, first);
  assert.match(first.innerHTML, /role="dialog" aria-label="Lanes Timeline"/);
  assert.equal(calls.length, 0);
  const {form, select} = first.nodes;
  select.value = "7d";
  const submit = first.nodes['[type="submit"]'];
  const pending = form.onsubmit({preventDefault() {}});
  assert.deepEqual(calls, [["7d", true]]);
  assert.equal(submit.disabled, true);
  await form.onsubmit({preventDefault() {}});
  assert.equal(calls.length, 1);
  const t = 1798502400;
  const change = (delta, label) => ({t: t + delta, kind: "apps", label});
  reply({
    since: t - 200000, until: t + 40000, comparisonCount: 1,
    coverage: {
      boot: {status: "unavailable"}, fps: {status: "read", count: 2, unmeasured: 100},
      apps: {status: "read", oldest: t - 150000, count: 3, capped: true, disabled: true},
      updates: {status: "read", oldest: null, count: 0}, settings: {status: "read", oldest: t - 200000, count: 0}
    },
    changes: [change(20, "<img src=x onerror=bad()>"), change(-10, "Earlier app"), change(-90000, "Outside window")],
    comparisons: [{kind: "fps", t, baseline: t - 150000, label: "Game <one>", before: 100, after: 80}]
  });
  await pending;
  const result = first.nodes["[data-results]"].innerHTML;
  const nearby = result.split('aria-labelledby="timeline210-coverage"')[0];
  assert.match(nearby, /100 → 80 FPS/);
  assert.match(nearby, /Earlier app/);
  assert.match(nearby, /&lt;img src=x onerror=bad\(\)&gt;/);
  assert.match(nearby, /Game &lt;one&gt;/);
  assert.doesNotMatch(nearby, /Outside window|<img /);
  assert.match(result, /Outside window/);
  assert.match(result, /Source unavailable/);
  assert.match(result, /100 sessions had no FPS measurement/);
  assert.match(result, /Logging is disabled/);
  assert.match(result, /earliest retained log entry/);
  assert.match(result, /Log coverage is unknown/);
  assert.match(nearby, /limited to the selected history period/);
  assert.equal(submit.disabled, false);
  assert.equal(active, submit);

  const closingRead = form.onsubmit({preventDefault() {}});
  first.cancel();
  assert.equal(mounted, null);
  assert.equal(active, "launcher");
  entry[3]();
  reply({error: "Late result"});
  await closingRead;
  assert.equal(mounted.nodes['[role="status"]'].textContent, "");
  mounted.nodes["[data-close]"].onclick();
  const bridge = window.pywebview;
  delete window.pywebview;
  entry[3]();
  assert.equal(mounted.nodes.form.hidden, true);
  const count = calls.length;
  window.pywebview = bridge;
  events.get("pywebviewready")();
  assert.equal(mounted.nodes.form.hidden, false);
  assert.equal(calls.length, count);
  mounted.cancel();
  assert.equal(events.size, 0);
  console.log("Timeline UI regression passed");
}

check().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
