const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const web = (name) => readFileSync(join(__dirname, "../web", name), "utf8");

function panelFixture() {
  const calls = [];
  const opener = { focus: () => calls.push(["focus"]) };
  let dialog;
  class Element extends EventTarget {
    children = [];
    attributes = new Map();
    parts = new Map();
    append(child) { this.children.push(child); }
    replaceChildren() { this.children = []; }
    setAttribute(name, value) { this.attributes.set(name, value); }
    removeAttribute(name) { this.attributes.delete(name); }
    querySelector(selector) {
      assert.ok(this.innerHTML.includes(selector.slice(1, -1)));
      if (!this.parts.has(selector)) this.parts.set(selector, new Element());
      return this.parts.get(selector);
    }
    showModal() { this.open = true; }
    close() { this.open = false; this.dispatchEvent(new Event("close")); }
    remove() { this.removed = true; }
  }
  const window = new EventTarget();
  const document = {
    body: { append: (node) => { dialog = node; } },
    activeElement: opener,
    createElement: () => new Element(),
    querySelector: () => null
  };
  vm.runInNewContext(web("feature_health.js"), {
    window, document, AbortController,
    showHogs: (view) => calls.push(["apps", view]),
    shellGo: (page, section) => calls.push(["page", page, section])
  });
  return {
    window, calls,
    open() {
      window.Lanes210_health.open();
      return {
        dialog,
        check: dialog.querySelector("[data-check]"),
        results: dialog.querySelector("[data-results]"),
        status: dialog.querySelector("[data-status]"),
        close: dialog.querySelector("[data-close]")
      };
    }
  };
}

test("standalone script loads before the All tools registry", () => {
  const index = web("index.html");
  assert.match(index, /src="feature_health\.js"[\s\S]*src="shell\.js"/);
  assert.match(web("shell.js"), /"Lanes Health"[^\n]+Lanes210_health\.open\(\)/);
});

test("recommendations load their sections without starting unrelated checks", () => {
  const source = web("app.js");
  const showTab = source.slice(source.indexOf("function showTab("), source.indexOf("// ---------- actions ----------"));
  const calls = [];
  const context = {
    $: () => ({ disabled: true, hidden: true }),
    $$: () => [],
    tab: "overview",
    pagePolls: [],
    closeHogs: null,
    S: {},
    window: { shellTab: (...args) => calls.push(args) },
    pollDailyBackup: { stop() {} },
    loadStartup: () => calls.push("startup"),
    loadStorage: () => calls.push("storage"),
    clockTimer: 1,
    clearInterval: () => calls.push("stop clock")
  };
  vm.runInNewContext(showTab + '\nshowTab("settings", "Startup apps"); showTab("clean", "Disk space");', context);
  assert.deepEqual(calls, [
    ["settings", "Startup apps"], "startup", "stop clock",
    ["clean", "Disk space"], "storage", "stop clock"
  ]);
});

test("checks on demand, renders text, and navigates only by known action IDs", async () => {
  const fixture = panelFixture();
  const first = fixture.open();
  assert.equal(first.check.hidden, true);
  assert.equal(first.dialog.attributes.get("aria-labelledby"), "health210-title");
  let requests = 0;
  fixture.window.pywebview = { api: { health210_snapshot: async () => {
    requests++;
    return { status: "ok", rows: [
      { label: "Disk C:", state: "high", evidence: "<img src=x onerror=alert(1)>", action: "disk" },
      { label: "Startup", state: "context", evidence: "1 entry", action: "constructor" },
      { label: "Memory", state: "unavailable", evidence: "No reading" }
    ] };
  } } };
  fixture.window.dispatchEvent(new Event("pywebviewready"));
  assert.equal(first.check.hidden, false);
  assert.equal(requests, 0);
  assert.equal(fixture.open().dialog, first.dialog);
  await first.check.onclick();
  assert.equal(requests, 1);
  assert.match(first.status.textContent, /One possible slowdown.*unavailable/);
  const [disk, startup] = first.results.children;
  assert.equal(disk.children[1].textContent, "<img src=x onerror=alert(1)>");
  assert.equal(startup.children.length, 2);
  assert.equal(first.results.hidden, false);
  disk.children.at(-1).onclick();
  assert.equal(first.dialog.removed, true);
  assert.deepEqual(fixture.calls, [["page", "clean", "Disk space"]]);
});

test("duplicate clicks are ignored and closed panels discard pending responses", async () => {
  const fixture = panelFixture();
  let resolve, requests = 0;
  fixture.window.pywebview = { api: { health210_snapshot: () => {
    requests++;
    return new Promise(done => { resolve = done; });
  } } };
  const first = fixture.open();
  const pending = first.check.onclick();
  await first.check.onclick();
  assert.equal(requests, 1);
  assert.equal(first.check.attributes.get("aria-disabled"), "true");
  first.close.onclick();
  const second = fixture.open();
  resolve({ status: "ok", rows: [{ label: "CPU", state: "normal", evidence: "20%" }] });
  await pending;
  assert.equal(first.dialog.removed, true);
  assert.equal(first.results.children.length, 0);
  assert.equal(second.results.children.length, 0);
  assert.deepEqual(fixture.calls, [["focus"]]);
  fixture.window.pywebview.api.health210_snapshot = async () => ({ status: "busy" });
  await second.check.onclick();
  assert.match(second.status.textContent, /already running/);
  fixture.window.pywebview.api.health210_snapshot = async () => { throw new Error("private failure"); };
  await second.check.onclick();
  assert.equal(second.status.textContent, "The check could not finish. Try again.");
  assert.equal(second.check.attributes.has("aria-disabled"), false);
});
