"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

class Element {
  constructor() {
    this.style = {};
    this.parts = new Map();
    this.children = [];
  }
  setAttribute() {}
  addEventListener(event, handler) { this[event] = handler; }
  append(element) { this.children.push(element); }
  replaceChildren(...elements) { this.children = elements; }
  get lastElementChild() { return this.children.at(-1); }
  querySelector(selector) {
    if (!this.parts.has(selector)) this.parts.set(selector, new Element());
    return this.parts.get(selector);
  }
  showModal() {
    this.open = true;
    this.querySelector("[data-close]").focus();
  }
  focus() { document.activeElement = this; }
}

const document = { body: new Element(), createElement: () => new Element() };
let attempts = 0;
const api = {
  async rules210_state() {
    if (++attempts <= 3) throw new Error("private details");
    return { rules: [], modes: ["Work (quiet)"], running: true, limit: 32 };
  },
  rules210_save() { assert.fail(); },
  rules210_remove() { assert.fail(); }
};
const window = { pywebview: { api } };
vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../web/feature_rules.js"), "utf8"), { window, document });

async function verify() {
  window.Lanes210_rules.open();
  await new Promise(resolve => setImmediate(resolve));
  const dialog = document.body.lastElementChild;
  const actions = dialog.querySelector("[data-actions]");
  const retry = actions.lastElementChild;
  assert.equal(retry.textContent, "Retry");
  retry.focus();
  for (let i = 0; i < 2; i++) {
    await retry.click();
    assert.equal(document.activeElement, actions.lastElementChild);
    assert.equal(actions.children.length, 1);
    assert.equal(dialog.querySelector("[data-controls]").inert, false);
  }
  await retry.click();
  assert.equal(actions.lastElementChild.textContent, "Add rule");
  assert.equal(document.activeElement, actions.lastElementChild);
  console.log("PASS automation retry focus and recovery");
}
verify().catch(error => { console.error(error); process.exitCode = 1; });
