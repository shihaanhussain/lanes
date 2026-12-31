const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

class Element {
  constructor(tag) {
    this.tag = tag;
    this.children = [];
    this.value = "";
    this.hidden = false;
  }
  set innerHTML(_) { assert.fail("Recovery data must be rendered as text"); }
  get isConnected() { return this.tag === "body" || !!this.parent?.isConnected; }
  append(...nodes) {
    for (const node of nodes) {
      node.parent = this;
      this.children.push(node);
    }
  }
  replaceChildren() {
    for (const child of this.children) child.parent = null;
    this.children = [];
  }
  querySelector(selector) {
    if (selector === "input:checked") return find(this, node => node.tag === "input" && node.checked);
    if (selector === "ul") return find(this, node => node.tag === "ul");
    assert.fail("Unexpected selector");
  }
  setAttribute(name, value) { this[name] = value; }
  focus() { focused = this; }
}

const source = fs.readFileSync(path.join(__dirname, "../web/feature_recovery220.js"), "utf8");
const body = new Element("body");
const document = {
  createElement: tag => new Element(tag),
  createTextNode: text => Object.assign(new Element("#text"), { textContent: text })
};
let focused;
let opened = 0;
let restoreCalls = 0;
let validateCalls = 0;
const discarded = [];
const backup = "lanes-20261230-111111-fixture1.db";
const reviewResult = { token: "a".repeat(32), changes: [{ label: "<img>", before: "High", after: "Small" }] };
const receipt = { at: 100, safety: "before-restore-20261230-111112-fixture2.db" };
const api = {
  recovery220_status: async () => ({ last: null, devices: ["<img>"] }),
  recovery220_validate: async name => {
    assert.equal(name, backup);
    validateCalls++;
    return { valid: true };
  },
  recovery220_preview: async name => {
    assert.equal(name, backup);
    return reviewResult;
  },
  recovery220_discard: async token => { discarded.push(token); },
  recovery220_restore: async (token, confirmed) => {
    restoreCalls++;
    assert.equal(token, reviewResult.token);
    assert.equal(confirmed, true);
    return { verified: receipt };
  }
};
const saved = new Map();
const localStorage = {setItem: (key, value) => saved.set(key, value)};
let repaints = 0;
const window = { Look: {apply: () => repaints++}, Lanes210_recovery: { open: () => opened++ } };
vm.runInNewContext(source, { window, document, api, localStorage });
const find = (node, predicate) => predicate(node) ? node : node.children.map(child => find(child, predicate)).find(Boolean);
const tagged = tag => find(body, node => node.tag === tag);
const named = text => find(body, node => node.tag === "button" && node.textContent === text);
const status = () => find(body, node => node.role === "status").textContent;
const tick = () => new Promise(resolve => setImmediate(resolve));

async function verify() {
  window.Lanes220_recovery.open();
  assert.equal(opened, 1);
  let blocked = false;
  const close = window.Lanes220_recovery.mount(body, { backups: [{ name: backup }] }, value => { blocked = value; });
  await tick();
  assert.ok(find(body, node => node.textContent === "Connected devices · <img>"));
  const backups = tagged("fieldset");
  const radio = tagged("input");
  assert.equal(radio.type, "radio");
  assert.equal(radio.value, backup);
  const previewGroup = () => find(body, node => node.tag === "fieldset" && node !== backups);
  const validate = named("Validate backup");
  const preview = named("Preview settings changes");
  assert.equal(validate.hidden, true);
  assert.equal(preview.hidden, true);

  radio.checked = true;
  backups.onchange();
  validate.onclick();
  await tick();
  assert.equal(validateCalls, 1);
  assert.match(status(), /passed integrity/);
  assert.equal(restoreCalls, 0);
  api.recovery220_validate = async () => ({ valid: false });
  validate.onclick();
  await tick();
  assert.match(status(), /validation failed/);

  preview.onclick();
  await tick();
  assert.equal(tagged("li").textContent, "<img> · High → Small");
  assert.equal(focused, find(previewGroup(), node => node.tag === "input"));
  let confirm = named("Restore previous preferences");
  assert.equal(confirm.hidden, true);
  confirm.onclick();
  assert.equal(restoreCalls, 0);
  named("Cancel preview").onclick();
  assert.equal(previewGroup(), undefined);
  assert.deepEqual(discarded, [reviewResult.token]);
  assert.equal(focused, radio);

  preview.onclick();
  await tick();
  const check = find(previewGroup(), node => node.tag === "input");
  check.checked = true;
  check.onchange();
  confirm = named("Restore previous preferences");
  assert.equal(confirm.hidden, false);
  confirm.onclick();
  confirm.onclick();
  await tick();
  assert.equal(restoreCalls, 1);
  assert.equal(previewGroup(), undefined);
  assert.match(status(), /restored and verified/);
  assert.ok(find(body, node => node.textContent?.includes(receipt.safety)));

  for (const outcome of [{ verified: null }, { verified: { at: 1, safety: "wrong" } }, { verified: receipt, theme: "light" }]) {
    let finish;
    api.recovery220_restore = () => new Promise(resolve => { finish = resolve; });
    preview.onclick();
    await tick();
    const consent = find(previewGroup(), node => node.tag === "input");
    consent.checked = true;
    consent.onchange();
    named("Restore previous preferences").onclick();
    assert.equal(blocked, true);
    finish(outcome);
    await tick();
    assert.equal(blocked, false);
    if (!outcome.theme) assert.match(status(), /could not be verified/);
  }
  assert.equal(saved.get("lanes-theme"), "light");
  assert.equal(repaints, 1);
  preview.onclick();
  close();
  body.replaceChildren();
  await tick();
  assert.deepEqual(discarded, [reviewResult.token, reviewResult.token]);
  assert.equal(restoreCalls, 1);
  console.log("recovery220 UI passed");
}

verify().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
