const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const source = readFileSync(join(__dirname, "../web/feature_health.js"), "utf8");
const report = { status: "ok", rows: [{ label: "CPU", state: "high", evidence: "88%", action: "cpu" }] };

class Element extends EventTarget {
  children = [];
  parts = new Map();
  checked = false;
  value = "";
  append(child) { this.children.push(child); }
  replaceChildren(...children) { this.children = children; }
  setAttribute() {}
  removeAttribute() {}
  showModal() { this.open = true; }
  close() { this.open = false; this.dispatchEvent(new Event("close")); }
  remove() { this.removed = true; }
  querySelector(selector) {
    const name = selector.slice(1, -1);
    const tag = this.innerHTML.match(new RegExp(`<[^>]+\\b${name}(?=[\\s>])[^>]*>`));
    assert.ok(tag, selector);
    if (!this.parts.has(selector)) {
      const element = new Element();
      element.hidden = tag[0].includes(" hidden");
      this.parts.set(selector, element);
    }
    return this.parts.get(selector);
  }
}

function fixture() {
  let panel;
  let nextTimer = 0;
  const timers = new Map();
  const calls = [];
  const window = new EventTarget();
  const api = {
    async health220_snapshot(deviceId) { calls.push(deviceId); return report; }
  };
  window.pywebview = { api };
  const document = Object.assign(new EventTarget(), {
    hidden: false,
    body: { append: (element) => { panel = element; } },
    createElement: () => new Element(),
    querySelector: () => null
  });
  vm.runInNewContext(source, {
    window, document, AbortController,
    showHogs: view => calls.push(view),
    setTimeout(fn, delay) {
      assert.equal(delay, 30000);
      timers.set(++nextTimer, fn);
      return nextTimer;
    },
    clearTimeout(id) { timers.delete(id); }
  });
  return {
    api, calls, timers, document, window,
    open() { window.Lanes220_health.open(); return panel; },
    async tick() {
      assert.equal(timers.size, 1);
      const [[id, fn]] = timers;
      timers.delete(id);
      fn();
      await new Promise(setImmediate);
    }
  };
}

test("manual checks stay manual until opt-in, and opting out stops the timer", async () => {
  const f = fixture();
  const panel = f.open();
  const repeat = panel.querySelector("[data-repeat]");
  assert.equal(repeat.checked, false);
  assert.equal(f.timers.size, 0);
  assert.deepEqual(f.calls, []);
  await panel.querySelector("[data-check]").onclick();
  assert.deepEqual(f.calls, [""]);
  assert.equal(f.timers.size, 0);
  repeat.checked = true;
  repeat.onchange();
  await f.tick();
  assert.deepEqual(f.calls, ["", ""]);
  assert.equal(f.timers.size, 1);
  repeat.checked = false;
  repeat.onchange();
  assert.equal(f.timers.size, 0);
});

test("hiding or leaving the panel revokes repeat consent", async () => {
  const f = fixture();
  const panel = f.open();
  const repeat = panel.querySelector("[data-repeat]");
  repeat.checked = true;
  repeat.onchange();
  f.document.hidden = true;
  f.document.dispatchEvent(new Event("visibilitychange"));
  assert.equal(repeat.checked, false);
  assert.equal(f.timers.size, 0);
  f.document.hidden = false;
  await panel.querySelector("[data-check]").onclick();
  repeat.checked = true;
  repeat.onchange();
  panel.querySelector("[data-results]").children[0].children.at(-1).onclick();
  assert.deepEqual(f.calls, ["", "busy"]);
  assert.equal(panel.removed, true);
  assert.equal(f.timers.size, 0);
  assert.equal(f.open().querySelector("[data-repeat]").checked, false);
});

test("an in-flight repeat cannot restart after close", async () => {
  const f = fixture();
  let resolve;
  f.api.health220_snapshot = () => new Promise(done => { resolve = done; });
  const panel = f.open();
  const repeat = panel.querySelector("[data-repeat]");
  repeat.checked = true;
  repeat.onchange();
  await f.tick();
  assert.equal(f.timers.size, 0);
  panel.close();
  resolve(report);
  await new Promise(setImmediate);
  assert.equal(f.timers.size, 0);
  assert.equal(panel.querySelector("[data-results]").children.length, 0);
});

test("manual checks load optional choices as text and send only the native selection", async () => {
  const f = fixture();
  f.api.device_choices220 = async () => [{ id: "demo", label: "<b>Demo</b>" }];
  const panel = f.open();
  const check = panel.querySelector("[data-check]");
  const device = panel.querySelector("[data-device]");
  assert.equal(panel.querySelector("[data-device-group]").hidden, true);
  await check.onclick();
  await new Promise(setImmediate);
  assert.equal(device.children[1].textContent, "<b>Demo</b>");
  assert.deepEqual(f.calls, [""]);
  f.api.health220_snapshot = async id => {
    assert.equal(id, "demo");
    return { ...report, device: "absent" };
  };
  device.value = "demo";
  await check.onclick();
  assert.match(panel.querySelector("[data-device-status]").textContent, /missing from the current device list/);
  device.value = "";
  device.onchange();
  assert.equal(panel.querySelector("[data-device-status]").hidden, true);
});

test("busy resource checks still discover devices, including duplicate names and Unicode", async () => {
  const f = fixture();
  f.api.health220_snapshot = async () => ({status: "busy"});
  const label = "🎧".repeat(81);
  f.api.device_choices220 = async () => Array.from({length: 121}, (_, id) => ({id: "usb-" + id, label}));
  const panel = f.open();
  await panel.querySelector("[data-check]").onclick();
  const device = panel.querySelector("[data-device]");
  assert.equal(panel.querySelector("[data-device-group]").hidden, false);
  assert.match(panel.querySelector("[data-status]").textContent, /already running/);
  assert.equal(device.children.length, 122);
  assert.equal(device.children[1].textContent, label + " (usb-0)");
  assert.equal(device.children[2].textContent, label + " (usb-1)");
});

test("manual refresh discovers new devices and keeps a disconnected selection", async () => {
  const f = fixture();
  let options = [{id: "A", label: "Display A"}];
  let lookups = 0;
  f.api.device_choices220 = async () => { lookups++; return options; };
  const panel = f.open();
  const device = panel.querySelector("[data-device]");
  const check = panel.querySelector("[data-check]");
  await check.onclick();
  device.value = "A";
  options = [{id: "B", label: "Display B"}];
  f.api.health220_snapshot = async id => {
    assert.equal(id, "A");
    return {...report, device: "absent"};
  };
  await check.onclick();
  assert.equal(lookups, 2);
  assert.equal(device.value, "A");
  assert.ok(device.children.some(item => item.value === "B"));
  assert.ok(device.children.some(item => item.value === "A"));
  assert.match(panel.querySelector("[data-device-status]").textContent, /power or connection/);
  options = [];
  await check.onclick();
  assert.equal(device.children.length, 2);
  assert.equal(device.value, "A");
});
