const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const web = name => readFileSync(join(__dirname, "../web", name), "utf8");

function fixture() {
  const calls = [];
  const opener = { focus: () => calls.push("opener") };
  let dialog;
  class Element extends EventTarget {
    children = [];
    attributes = new Map();
    parts = new Map();
    constructor(tag) { super(); this.tag = tag; }
    append(...children) { this.children.push(...children); }
    replaceChildren() { this.children = []; }
    setAttribute(name, value) { this.attributes.set(name, value); }
    removeAttribute(name) { this.attributes.delete(name); }
    querySelector(selector) {
      if (!this.parts.has(selector)) this.parts.set(selector, new Element(selector));
      return this.parts.get(selector);
    }
    showModal() { this.open = true; }
    close() { this.open = false; this.dispatchEvent(new Event("close")); }
    remove() { this.removed = true; }
    focus() { calls.push("focus"); }
  }
  const window = {};
  const document = {
    body: { append: node => { dialog = node; } },
    activeElement: opener,
    createElement: tag => new Element(tag),
    querySelector: selector => ({ focus: () => calls.push(selector) })
  };
  vm.runInNewContext(web("feature_alerts.js"), {
    window, document, shellGo: (...args) => calls.push(args)
  });
  return {
    window, calls,
    open() {
      window.Lanes220_alerts.open();
      return dialog;
    }
  };
}

const alert = {
  id: "1".repeat(32), kind: "alert", state: "unread", title: "<b>Drive warning</b>",
  detail: "Review drive health.", target: "drive"
};
function descendants(el) {
  return el.children.flatMap(child => [child, ...descendants(child)]);
}

test("checks only on request, renders text, and supports read, dismiss, restore and deep links", async () => {
  const f = fixture();
  assert.equal(f.open(), undefined);
  f.window.pywebview = { api: {
    alerts220_snapshot: async () => {
      f.calls.push("check");
      return { status: "ok", rows: [alert, { ...alert }, {
        ...alert, id: "2".repeat(32), target: "https:x.org", kind: "pending", title: "Pending item"
      }], unavailable: [] };
    },
    alerts220_set_state: async (id, state) => {
      f.calls.push([id, state]);
      return { status: "ok", state };
    }
  } };
  const dialog = f.open();
  const result = dialog.querySelector("[data-results]");
  const check = dialog.querySelector("[data-check]");
  const filter = dialog.querySelector("[data-dismissed]");
  const find = label => descendants(result).find(el => el.textContent === label);
  assert.deepEqual(f.calls, []);
  await check.onclick();
  assert.equal(descendants(result).filter(el => el.tag === "li").length, 2);
  assert.equal(find("<b>Drive warning</b>").tag, "h4");
  assert.equal(descendants(result).filter(el => el.textContent.startsWith("Open ")).length, 1);

  await find("Mark as read").onclick();
  assert.ok(find("Read"));
  await find("Dismiss").onclick();
  assert.equal(find("<b>Drive warning</b>"), undefined);
  assert.equal(dialog.querySelector("[data-filter]").hidden, false);
  filter.checked = true;
  filter.onchange();
  assert.ok(find("Dismissed"));
  await find("Restore to list").onclick();
  assert.equal(dialog.querySelector("[data-filter]").hidden, true);
  assert.ok(find("<b>Drive warning</b>"));
  assert.deepEqual(f.calls.filter(Array.isArray), [[alert.id, "read"], [alert.id, "dismissed"], [alert.id, "unread"]]);
  find("Open Drive health").onclick();
  assert.deepEqual(f.calls.slice(-2), [["clean", "Drive health"], "#place-back"]);
  assert.equal(dialog.removed, true);
  f.open().querySelector("[data-close]").onclick();
  assert.equal(f.calls.at(-1), "opener");
});

test("an unresolved check cannot repaint a closed panel", async () => {
  const f = fixture();
  let complete;
  let count = 0;
  f.window.pywebview = { api: { alerts220_snapshot: () => {
    count++;
    return new Promise(resolve => { complete = resolve; });
  } } };
  const dialog = f.open();
  const check = dialog.querySelector("[data-check]");
  const pending = check.onclick();
  await check.onclick();
  assert.equal(count, 1);
  dialog.close();
  complete({ status: "ok", rows: [alert], unavailable: [] });
  await pending;
  assert.equal(dialog.querySelector("[data-results]").children.length, 0);
});

test("All tools loads the feature before the shell", () => {
  const index = web("index.html");
  assert.ok(index.includes('href="feature_alerts.css"'));
  assert.match(index, /src="feature_alerts\.js"><\/script>[\s\S]*<script src="shell\.js"/);
  assert.match(web("shell.js"), /Notification Centre/);
});

test("device events beyond 128 do not discard the report", async () => {
  const f = fixture();
  const rows = Array.from({ length: 131 }, (_, i) => ({
    ...alert, id: i.toString(16).padStart(32, "0"), target: "devices"
  }));
  f.window.pywebview = { api: { alerts220_snapshot: async () => ({ status: "ok", rows, unavailable: [] }) } };
  const dialog = f.open();
  await dialog.querySelector("[data-check]").onclick();
  assert.equal(descendants(dialog.querySelector("[data-results]")).filter(el => el.tag === "li").length, 131);
});
