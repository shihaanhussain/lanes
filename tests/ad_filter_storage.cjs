"use strict";
// Each simulated popup gets its own DOM and shares only browser-owned state.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");
const script = new vm.Script(fs.readFileSync(
  path.join(__dirname, "../browser/lanes-filter/filter.js"), "utf8"
), { filename: "filter.js" });

function element() {
  return {
    children: [], dataset: {}, textContent: "",
    append(...items) { this.children.push(...items); },
    replaceChildren(...items) { this.children = items; },
    setAttribute(name, value) { this[name] = String(value); },
    focus() {}
  };
}

async function enabledBrowser() {
  const storage = new Map();
  const browser = { storage, rules: [], matches: 5, layoutDenied: false, full: false };
  const dnr = {
    async getDynamicRules() { return structuredClone(browser.rules); },
    async updateDynamicRules({ removeRuleIds = [], addRules = [] }) {
      browser.rules = browser.rules.filter(r => !removeRuleIds.includes(r.id))
        .concat(structuredClone(addRules));
    },
    async getMatchedRules() {
      return { rulesMatchedInfo: Array.from({ length: browser.matches },
        () => ({ rule: { ruleId: 1, rulesetId: "_dynamic" }, tabId: 8 })) };
    }
  };
  const localStorage = {
    getItem(key) {
      if (browser.layoutDenied && key === "layout") throw new DOMException("Denied", "SecurityError");
      return storage.get(key) ?? null;
    },
    setItem(key, value) {
      if (browser.full) throw new DOMException("Full", "QuotaExceededError");
      storage.set(key, String(value));
    },
    removeItem(key) { storage.delete(key); }
  };
  browser.open = async () => {
    const nodes = { layout: { ...element(), value: "b" }, toggle: { ...element(), disabled: true } };
    const document = {
      body: element(), createElement: element, getElementById: id => nodes[id] ??= element()
    };
    await script.runInNewContext({
      document, localStorage, URL, DOMException,
      navigator: { locks: { request: async (_, action) => action() } },
      chrome: {
        declarativeNetRequest: dnr,
        tabs: { query: async () => [{ id: 8, url: "https://example.test/" }] }
      }
    });
    return nodes;
  };
  const first = await browser.open();
  await first.toggle.onclick();
  assert.equal(browser.rules.length, 3);
  return browser;
}

test("layout read failure leaves active filtering accessible", async () => {
  const browser = await enabledBrowser();
  browser.layoutDenied = true;
  const ui = await browser.open();
  assert.equal(ui.toggle.disabled, false);
  assert.equal(ui.toggle["aria-checked"], "true");
  assert.equal(ui.layout.value, "b");
  await ui.toggle.onclick();
  assert.equal(browser.rules.length, 0);
});

test("full storage cannot trap an enabled filter with no exceptions", async () => {
  const browser = await enabledBrowser();
  const ui = await browser.open();
  browser.full = true;
  await ui.toggle.onclick();
  assert.equal(browser.rules.length, 0);
  assert.equal(ui.toggle["aria-checked"], "false");
  assert.equal((await browser.open()).toggle.textContent, "Off");
});

test("a stale popup clears enabled state and counts when saved exceptions are corrupt", async () => {
  const browser = await enabledBrowser();
  const ui = await browser.open();
  assert.equal(ui.number.textContent, "5");
  assert.ok(ui.breakdown.children.length);
  browser.rules = [];
  browser.storage.set("exceptions", "[bad");
  await ui.toggle.onclick();
  assert.equal(browser.rules.length, 0);
  assert.equal(browser.storage.get("exceptions"), "[bad");
  assert.equal(ui.reset.hidden, false);
  assert.equal(ui.toggle.disabled, true);
  assert.equal(ui.toggle.textContent, "Off");
  assert.equal(ui.toggle["aria-checked"], "false");
  assert.notEqual(ui.number.textContent, "5");
  assert.equal(ui.breakdown.children.length, 0);
});

test("switching off and on cannot replay an obsolete match count", async () => {
  const browser = await enabledBrowser();
  const ui = await browser.open();
  assert.equal(ui.number.textContent, "5");
  await ui.toggle.onclick();
  assert.equal(browser.rules.length, 0);
  browser.matches = 2;
  await ui.toggle.onclick();
  assert.equal(browser.rules.length, 3);
  assert.ok(["2", "–", "-", ""].includes(ui.number.textContent), "refresh or invalidate prior counts");
  assert.equal((await browser.open()).number.textContent, "2");
});
