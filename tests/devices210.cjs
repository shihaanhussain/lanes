"use strict";
// Use the real dialog code with a stand-in DOM and desktop bridge.
const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {join} = require("node:path");
const vm = require("node:vm");
const source = readFileSync(join(__dirname, "../web/feature_devices.js"), "utf8");

class Node {
  constructor(tag) {
    this.tag = tag;
    this.children = [];
    this.attributes = new Map();
    this.events = new Map();
  }
  set innerHTML(value) { throw new Error("Unexpected HTML rendering"); }
  set textContent(value) { this.text = value; this.children = []; }
  get textContent() { return (this.text || "") + this.children.map(child => child.textContent).join(" "); }
  append(...children) {
    for (const child of children) child.parent = this;
    this.children.push(...children);
  }
  replaceChildren() { this.children = []; this.text = ""; }
  setAttribute(key, value) { this.attributes.set(key, value); }
  getAttribute(key) { return this.attributes.get(key); }
  removeAttribute(key) { this.attributes.delete(key); }
  addEventListener(key, callback) { this.events.set(key, callback); }
  removeEventListener(key) { this.events.delete(key); }
  showModal() { this.open = true; }
  close() { this.open = false; this.events.get("close")?.(); }
  remove() { this.parent.children = this.parent.children.filter(child => child !== this); }
  focus() { this.focused = true; }
  scrollIntoView() {}
  matches(tag) { return tag === this.tag; }
}

const nextTurn = () => new Promise(resolve => setImmediate(resolve));
const find = (node, predicate) => {
  if (predicate(node)) return node;
  for (const child of node.children) {
    const match = find(child, predicate);
    if (match) return match;
  }
};
const byText = (node, text) => find(node, child => child.tag === "button" && child.text === text);

async function test() {
  const launcher = new Node("button");
  launcher.isConnected = true;
  const mouseEditor = new Node("button");
  const hardware = new Node("details");
  hardware.querySelector = () => new Node("summary");
  const targets = {"#onboard-read": mouseEditor, "#slot-load": new Node("button"), "#hw-v2-card": hardware};
  const body = new Node("body");
  const document = {
    body, createElement: tag => new Node(tag), activeElement: launcher,
    querySelector: selector => targets[selector]
  };
  const window = new Node("window");
  const actions = [];
  const shellGo = page => actions.push(page);
  const openSection = section => actions.push(section);
  const timers = new Set();
  const setTimeout = cb => { timers.add(cb); return cb; };
  const clearTimeout = cb => timers.delete(cb);
  vm.runInNewContext(source, {window, document, shellGo, openSection, setTimeout, clearTimeout});

  window.Lanes210_devices.open();
  const dialog = body.children[0];
  assert.equal(dialog.getAttribute("aria-labelledby"), "devices210-title");
  assert.equal(byText(dialog, "Refresh").hidden, true);
  assert.equal(find(dialog, node => node.getAttribute("aria-labelledby") === "devices210-automation").hidden, true);
  assert.match(dialog.textContent, /require the Lanes desktop connection/);
  assert.equal(byText(dialog, "Bluetooth settings"), undefined);

  const readings = {
    inventory: {rows: [{kind: "Mice", name: "<img src=bad>", status: "OK"}]},
    batteries: {pc: {level: 0, plugged: true}, bluetooth: {rows: [
      {name: "Headset", level: null, connected: null}
    ]}},
    profiles: {mouse: {name: "Mouse", desktop: true, enabled: [1]},
      activities: {rows: [{name: "Code", settings: ["Mouse · onboard slot 1"]}]}},
    firmware: {charge: null, keyboard: 0, fan: null, cooling: false}
  };
  const calls = [];
  window.pywebview = {api: {
    devices210_read(section) {
      calls.push(section);
      return readings[section];
    },
    quick_open(key) { actions.push(key); },
    thermal_panel(value) { actions.push(value); }
  }};
  await window.events.get("pywebviewready")();
  assert.deepEqual(calls, ["inventory", "batteries", "profiles", "firmware"]);
  assert.match(dialog.textContent, /Mice \(1\).*<img src=bad>/);
  assert.match(dialog.textContent, /This PC · 0% · Plugged in/);
  assert.match(dialog.textContent, /Headset · Connection unknown · Charge unknown/);
  assert.match(dialog.textContent, /Level 0.*fan cooling · Off/);
  assert.equal(byText(dialog, "Refresh").hidden, false);
  assert.equal(actions.length, 0);
  await byText(dialog, "Windows device settings").onclick();
  await byText(dialog, "Legion cooling controls").onclick();
  byText(dialog, "Mouse profiles").onclick();
  assert.deepEqual(actions, ["devices", true, "mouse", "Mouse profiles"]);
  assert.equal(body.children.length, 0);
  assert.equal(mouseEditor.focused, true);
  assert.equal(launcher.focused, undefined);

  let finish;
  readings.inventory = new Promise(resolve => { finish = resolve; });
  readings.firmware = {charge: null, keyboard: null, fan: null, cooling: null};
  readings.profiles = {mouse: null, activities: {rows: []}};
  window.Lanes210_devices.open();
  const closing = body.children[0];
  await nextTurn();
  assert.ok(byText(closing, "Mouse profiles"));
  assert.ok(byText(closing, "Mouse activity rules"));
  assert.ok(byText(closing, "Direct hardware controls"));
  assert.equal(byText(closing, "Legion cooling controls"), undefined);
  assert.equal(timers.size, 1);
  const count = calls.length;
  readings.inventory = {rows: []};
  await byText(closing, "Refresh").onclick();
  assert.equal(calls.length, count + 4);
  assert.match(closing.textContent, /no matching connected devices/);
  finish({rows: [{kind: "Mice", name: "Stale", status: "OK"}]});
  await nextTurn();
  assert.doesNotMatch(closing.textContent, /Stale/);
  readings.inventory = new Promise(() => {});
  void byText(closing, "Refresh").onclick();
  await nextTurn();
  byText(closing, "Done").onclick();
  assert.equal(launcher.focused, true);
  readings.inventory = {rows: []};
  window.Lanes210_devices.open();
  const reopened = body.children[0];
  await nextTurn();
  assert.equal(timers.size, 0);
  assert.match(reopened.textContent, /no matching connected devices/);
  readings.inventory = new Promise(() => {});
  const load = byText(reopened, "Refresh").onclick();
  await nextTurn();
  for (const timeout of timers) timeout();
  await load;
  assert.match(reopened.textContent, /inventory is unavailable/);
  window.pywebview.api.quick_open = async () => { throw new Error("Denied"); };
  await byText(reopened, "Windows device settings").onclick();
  assert.ok(find(reopened, n => n.getAttribute("role") === "status" && /could not be opened/.test(n.text)));
  const css = readFileSync(join(__dirname, "../web/feature_devices.css"), "utf8");
  assert.doesNotMatch(css, /role="status"\]:empty\s*\{[^}]*display:\s*none/);
  byText(reopened, "Direct hardware controls").onclick();
  assert.equal(hardware.open, true);
  assert.deepEqual(actions.slice(-2), ["pc", "Device controls"]);
  assert.equal(body.children.length, 0);
  let choices = [];
  let scans = 0;
  window.pywebview.api.device_choices220 = () => {
    scans++;
    if (choices instanceof Error) throw choices;
    return choices;
  };
  readings.inventory = {rows: []};
  window.Lanes210_devices.open();
  const automationDialog = body.children[0];
  await nextTurn();
  const automation = find(automationDialog, node => node.getAttribute("aria-labelledby") === "devices210-automation");
  assert.equal(automation.hidden, false);
  assert.match(automation.textContent, /No connected devices are available as triggers/);
  assert.equal(byText(automation, "Open Automation Studio"), undefined);
  assert.equal(scans, 1);

  choices = new Error("Synthetic Windows failure");
  await byText(automationDialog, "Refresh").onclick();
  assert.match(automation.textContent, /Device triggers are unavailable/);
  choices = [{id: {}, label: "Invalid device"}];
  await byText(automationDialog, "Refresh").onclick();
  assert.match(automation.textContent, /Device triggers are unavailable/);
  const unicode = "Headphones · " + "🎧".repeat(90);
  choices = [{id: "headphones:unicode", label: unicode}, {id: "usb:dock", label: "USB · Dock"}];
  await byText(automationDialog, "Refresh").onclick();
  assert.ok(automation.textContent.includes(unicode));
  assert.ok(automation.textContent.includes("USB · Dock"));
  choices = [{id: "headphones:test", label: "<img src=synthetic>"}];
  window.Lanes220_studio = {open(...args) {
    assert.equal(args.length, 0);
    assert.equal(body.children.length, 0);
    actions.push("studio");
  }};
  await byText(automationDialog, "Refresh").onclick();
  assert.equal(find(automation, node => node.tag === "li").textContent, "<img src=synthetic>");
  assert.equal(scans, 5);
  byText(automation, "Open Automation Studio").onclick();
  assert.equal(actions.at(-1), "studio");
  assert.equal(timers.size, 0);
  console.log("Device Centre dialog passed");
}

test().catch(error => { console.error(error); process.exitCode = 1; });
