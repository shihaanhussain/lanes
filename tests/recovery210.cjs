const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const root = path.join(__dirname, "..");
const read = file => fs.readFileSync(path.join(root, file), "utf8");

class Element {
  constructor(tag) {
    this.tag = tag;
    this.children = [];
    this.attributes = new Map();
  }
  set innerHTML(markup) {
    assert.equal(this.tag, "dialog");
    assert.match(markup, /role="status"/);
    this.parts = new Map([
      ['[role="status"]', new Element("p")],
      ["[data-results]", new Element("div")],
      ["[data-refresh]", new Element("button")],
      ["[data-close]", new Element("button")]
    ]);
  }
  querySelector(selector) { return this.parts.get(selector); }
  setAttribute(key, value) { this.attributes.set(key, value); }
  hasAttribute(key) { return this.attributes.has(key); }
  removeAttribute(key) { this.attributes.delete(key); }
  append(...children) { this.children.push(...children); }
  replaceChildren() { this.children.length = 0; }
  addEventListener(event, handler) {
    assert.equal(event, "close");
    this.onclose = handler;
  }
  showModal() { this.open = true; }
  close() {
    this.open = false;
    this.onclose();
  }
  remove() { body.replaceChildren(); }
  focus() { this.focused = true; }
}

const body = new Element("body");
const mouse = new Element("button");
const backup = new Element("button");
const document = {
  body, createElement: tag => new Element(tag),
  getElementById: id => body.children.find(element => element.id === id),
  querySelector: selector => new Map([["#slot-retry", mouse], ["#bk-folder", backup]]).get(selector)
};
const wait = () => new Promise(resolve => setImmediate(resolve));
const screen = {
  interrupted_mode: true, interrupted_copy: "Paused", pending: ["mouse", "__proto__"],
  failures: [{ end: 20, count: 2 }],
  backups: [{ name: "<img src=x onerror=alert(1)>", kind: "safety" }],
  more_backups: true, unavailable: ["engine", "__proto__"]
};
let request, reads = 0, copies = 0, page;
const api = {
  recovery210_snapshot: () => { reads++; return request; },
  power_state() { throw new Error("The centre should not read copy details."); }
};
let setRecoveryBusy;
const window = { Lanes220_recovery: { mount(_card, _data, block) {
  setRecoveryBusy = block;
  return () => {};
} } };
vm.runInNewContext(read("web/feature_recovery.js"), {
  window, document, api, fxPower: () => copies++, shellGo: value => { page = value; }
});
const open = window.Lanes210_recovery.open;
const results = dialog => dialog.querySelector("[data-results]").children;
const status = dialog => dialog.querySelector('[role="status"]').textContent;

async function verify() {
  assert.match(read("web/index.html"), /feature_recovery\.js[\s\S]*shell\.js/);
  assert.match(read("web/shell.js"), /"Recovery Centre 2\.0", "shield", "", \(\) => window\.Lanes220_recovery\.open\(\)/);
  assert.equal(reads, 0);
  let resolve;
  request = new Promise(done => { resolve = done; });
  open();
  open();
  const dialog = document.getElementById("recovery210");
  assert.equal(dialog.attributes.get("aria-labelledby"), "recovery210-title");
  assert.equal(dialog.open, true);
  const refresh = dialog.querySelector("[data-refresh]");
  refresh.onclick();
  assert.equal(reads, 1);
  assert.match(status(dialog), /Checking/);
  resolve(screen);
  await wait();
  assert.equal(results(dialog).length, 4);
  setRecoveryBusy(true);
  assert.equal(refresh.disabled, true);
  refresh.onclick();
  assert.equal(reads, 1);
  assert.equal(results(dialog).length, 4);
  setRecoveryBusy(false);
  assert.equal(refresh.disabled, false);
  assert.match(status(dialog), /engine recovery records/);
  assert.equal(results(dialog)[2].children[1].children.length, 1);
  assert.match(results(dialog)[3].children[1].children[0].textContent, /<img src=x/);
  assert.equal(copies, 0);
  results(dialog)[0].children.find(item => item.tag === "button").onclick();
  assert.equal(copies, 1);
  assert.equal(body.children.length, 0);

  open();
  const next = document.getElementById("recovery210");
  await wait();
  results(next)[2].children.find(item => item.tag === "button").onclick();
  assert.equal(page, "mouse");
  assert.equal(mouse.focused, true);
  assert.equal(body.children.length, 0);

  api.recovery210_snapshot = async () => { throw new Error("private path"); };
  open();
  const failed = document.getElementById("recovery210");
  await wait();
  assert.match(status(failed), /Try refreshing/);
  assert.doesNotMatch(status(failed), /private/);
  api.recovery210_snapshot = async () => ({
    pending: [], failures: [], backups: [], unavailable: [], more_backups: false
  });
  failed.querySelector("[data-refresh]").onclick();
  await wait();
  assert.match(results(failed)[0].children[1].textContent, /No interrupted operations/);
  assert.match(results(failed)[3].children[1].textContent, /No local database backups/);
  assert.ok(results(failed)[3].children.some(item => item.textContent === "Open Backup settings"));
  api.recovery210_snapshot = async () => ({
    pending: [], failures: screen.failures, backups: [], unavailable: ["database", "backups"]
  });
  failed.querySelector("[data-refresh]").onclick();
  await wait();
  assert.match(status(failed), /Could not read activity and session records/);
  assert.match(results(failed)[2].children[1].textContent, /incomplete/);
  assert.match(results(failed)[3].children[1].textContent, /unavailable/);
  results(failed)[3].children.find(item => item.textContent === "Open Backup settings").onclick();
  assert.equal(page, "settings");
  assert.equal(backup.focused, true);
  assert.equal(body.children.length, 0);
  console.log("recovery210 UI passed");
}

verify().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
