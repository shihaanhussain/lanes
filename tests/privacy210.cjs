"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

class Element {
  constructor(tag) {
    this.tag = tag;
    this.children = [];
    this.attrs = new Map();
    this.events = new Map();
    this.style = {};
    this.textContent = "";
  }
  set innerHTML(value) { assert.fail(`Unexpected HTML assignment: ${value}`); }
  setAttribute(key, value) { this.attrs.set(key, value); }
  removeAttribute(key) { this.attrs.delete(key); }
  addEventListener(key, action) { this.events.set(key, action); }
  get childElementCount() { return this.children.length; }
  get text() { return this.textContent + this.children.map(child => child.text).join(" "); }
  _adopt(child) { child.parent = this; return child; }
  append(...children) { this.children.push(...children.map(child => this._adopt(child))); }
  insertBefore(child, before) { this.children.splice(this.children.indexOf(before), 0, this._adopt(child)); }
  replaceChildren(...children) { this.children = []; this.append(...children); }
  remove() { this.parent.children = this.parent.children.filter(child => child !== this); }
  showModal() { this.open = true; }
  close() { this.open = false; this.events.get("close")(); }
  click() { return this.events.get("click")({ currentTarget: this }); }
}

function descendants(element) {
  return [element, ...element.children.flatMap(descendants)];
}

async function main() {
  const read = name => fs.readFileSync(path.join(__dirname, "..", "web", name), "utf8");
  assert.match(read("index.html"), /src="feature_privacy\.js"><\/script>[\s\S]*<script src="shell\.js"/);
  assert.match(read("shell.js"), /"Privacy Dashboard", "shield", "", window\.Lanes210_privacy\.open/);

  const body = new Element("body");
  const events = new Map();
  const window = {
    addEventListener: (name, callback) => events.set(name, callback),
    removeEventListener: (name, callback) => {
      assert.equal(events.get(name), callback);
      events.delete(name);
    }
  };
  vm.runInNewContext(read("feature_privacy.js"), { window, document: { body, createElement: tag => new Element(tag) } });
  const { open } = window.Lanes210_privacy;
  open();
  assert.match(body.text, /Open this dashboard in the Lanes desktop app/);
  assert.equal(descendants(body).filter(element => element.tag === "button").length, 1);


  const launched = [];
  let reads = 0;
  let resolveRead, rejectRead;
  window.pywebview = { api: {
    privacy210_snapshot() {
      reads++;
      return new Promise((resolve, reject) => { resolveRead = resolve; rejectRead = reject; });
    },
    async privacy210_open_settings(section) {
      launched.push(section);
      return section !== "diagnostics";
    },
  } };
  const report = {
    permissions: [{ key: "camera", label: "Camera", state: "Deny" }],
    startup: { entries: [{ name: "<img src=x onerror=bad()>\u202e", source: "Current user", state: "Disabled" }], incomplete: true },
  };
  const control = label => descendants(body).find(element => element.tag === "button" && element.text === label);
  events.get("pywebviewready")();
  open();
  assert.equal(body.childElementCount, 1);
  assert.equal(reads, 1);
  assert.ok(control("Open Startup settings"));
  assert.ok(control("Done").autofocus);
  assert.equal(body.children[0].attrs.get("aria-labelledby"), "privacy210-title");
  rejectRead(new Error("private details"));
  await new Promise(resolve => setImmediate(resolve));
  assert.match(body.text, /could not be read/);
  assert.doesNotMatch(body.text, /private details/);
  await control("General privacy").click();
  assert.deepEqual(launched, ["general"]);
  assert.match(body.text, /Refresh after making changes/);
  launched.length = 0;
  const retry = control("Refresh").click();
  const focused = control("Review Camera");
  resolveRead(report);
  await retry;
  assert.equal(control("Review Camera"), focused);
  assert.doesNotMatch(body.text, /Refresh after making changes/);
  assert.ok(descendants(body).some(element => element.tag === "bdi"));
  assert.doesNotMatch(body.text, /\u202e/);
  assert.match(body.text, /Current user .* Disabled/);
  await new Promise(resolve => setImmediate(resolve));
  assert.match(body.text, /<img src=x onerror=bad\(\)>/);
  assert.match(body.text, /Some startup entries could not be listed/);
  assert.deepEqual(launched, []);
  await control("Review Camera").click();
  await control("Open Startup settings").click();
  await control("Diagnostics & feedback").click();
  assert.deepEqual(launched, ["camera", "startup", "diagnostics"]);
  assert.match(body.text, /Windows Settings could not be opened/);

  const pending = control("Refresh").click();
  await control("Refresh").click();
  assert.equal(reads, 3);
  control("Done").click();
  resolveRead(report);
  await pending;
  assert.equal(body.childElementCount, 0);
  assert.equal(reads, 3);
  assert.equal(events.size, 0);
  open();
  assert.equal(reads, 4);
  resolveRead(report);
  await new Promise(resolve => setImmediate(resolve));
  const camera = control("Review Camera");
  const reading = control("Refresh").click();
  resolveRead(report);
  await reading;
  assert.equal(control("Review Camera"), camera);
  control("Done").click();
  console.log("PASS Privacy Dashboard UI, explicit native actions, and close during refresh");
}

main().catch(error => { console.error(error); process.exitCode = 1; });
