"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

class Element {
  constructor() {
    this.parts = new Map();
    this.children = [];
    this.events = new Map();
    this.style = {};
    this.value = "";
  }
  querySelector(selector) {
    if (!this.parts.has(selector)) this.parts.set(selector, new Element());
    return this.parts.get(selector);
  }
  setAttribute() {}
  addEventListener(event, callback) { this.events.set(event, callback); }
  replaceChildren(...children) { this.children = children; }
  append(...children) { this.children.push(...children); }
  contains(element) { return this === element || [...this.parts.values(), ...this.children].some(child => child.contains(element)); }
  reportValidity() { return true; }
  add(option) {
    if (!this.children.length) this.value = option.value;
    this.append(option);
  }
  focus() { document.activeElement = this; }
  showModal() {
    this.open = true;
    this.querySelector("[data-close]").focus();
  }
  close() {
    this.open = false;
    this.events.get("close")();
  }
  remove() { document.body.replaceChildren(); }
  set innerHTML(markup) {
    if (!markup.includes("name=\"boost\"")) return;
    this.elements = Object.fromEntries([...markup.matchAll(/name="([^"]+)"/g)].map(([, name]) => [name, new Element()]));
    for (const element of Object.values(this.elements)) this.append(element);
    this.elements.namedItem = name => this.elements[name];
    this.querySelector("[type=submit]").hidden = true;
  }
}

class Option extends Element {
  constructor(label, value) {
    super();
    this.textContent = label;
    this.value = value;
  }
}

const opener = new Element();
const document = { body: new Element(), activeElement: opener, createElement: () => new Element() };
const window = {};
const mode = "Synthetic";
const calls = [];
const api = {
  async profiles220_state(name) {
    if (!name) return { modes: [mode] };
    assert.equal(name, mode);
    return {
      revision: "synthetic-revision", saved: { output: "", input: "", mouse: "", power_plan: "", look: "",
        volume: null, limit_net: false, boost: [] },
      choices: { output: { speaker: "<Synthetic speaker>" }, input: {}, mouse: {}, power_plan: {}, look: {} },
      active: false, notes: [], connected: []
    };
  },
  async profiles220_edit(name, revision, edits, approved = false) {
    calls.push([name, revision, JSON.parse(JSON.stringify(edits)), approved]);
    return approved ? { saved: true } : {
      active: false, changes: [{ label: "Audio output", before: "Keep current device", after: "<Synthetic speaker>" }]
    };
  }
};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../web/feature_profiles220.js"), "utf8"),
  { window, document, Option });

const tick = () => new Promise(resolve => setImmediate(resolve));
async function verify() {
  const feature = window.Lanes220_profiles;
  feature.open(mode);
  assert.equal(document.body.children.length, 0);
  window.pywebview = { api };
  feature.open(mode);
  feature.open(mode);
  await tick();
  assert.equal(document.body.children.length, 1);
  const [dialog] = document.body.children;
  const [form] = dialog.querySelector("[data-editor]").children;
  const preview = form.querySelector("[data-preview-button]");
  const save = form.querySelector("[type=submit]");
  assert.equal(save.hidden, true);
  assert.equal(form.elements.output.children[1].textContent, "<Synthetic speaker>");
  form.elements.output.value = "speaker";
  preview.onclick();
  await tick();
  assert.equal(save.hidden, false);
  assert.deepEqual(calls[0], [mode, "synthetic-revision", { output: "speaker" }, false]);
  form.elements.limit_net.checked = true;
  form.events.get("input")();
  assert.equal(save.hidden, true);
  form.onsubmit({ preventDefault() {} });
  assert.equal(calls.length, 1);
  preview.onclick();
  await tick();
  form.onsubmit({ preventDefault() {} });
  await tick();
  assert.deepEqual(calls[2], [mode, "synthetic-revision", { output: "speaker", limit_net: true }, true]);
  assert.equal(document.body.children.length, 0);
  assert.equal(document.activeElement, opener);
  console.log("PASS Smart Profiles preview, explicit save, and focus restoration");
}

verify().catch(error => { console.error(error); process.exitCode = 1; });
