const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

// Exercise the complete Files script, including the real click handler, without an OS bridge.
const nodes = new Map(), clicks = {};
function $(selector) {
  if (!nodes.has(selector)) nodes.set(selector, {
    addEventListener(type, handler) { if (type === "click") clicks[selector] = handler; },
    removeAttribute() {}, focus() { this.focused = true; }
  });
  return nodes.get(selector);
}
const ctx = {
  $, $$: () => [], pagePoll: (tab, delay, read, paint) => { ctx.paint = paint; return () => {}; }, addEventListener() {}, document: {addEventListener() {}}, window: {},
  IntersectionObserver: class { disconnect() {} },
  esc: value => String(value).replaceAll("<", "&lt;"),
  setVal: (node, html) => { node.innerHTML = html; }, icon: () => ""
};
const code = fs.readFileSync(path.join(__dirname, "../web/files.js"), "utf8");
vm.runInNewContext(code + "\nthis.state = FX;", ctx);
const folder = "D:\\Example";
const rows = [
  {name: "file10", size: 0, mtime: 2300}, {name: "file2", size: 1350, mtime: 1000},
  {name: "folder", dir: true, size: 0}, {name: "missing<"}
].map(row => ({ ...row, path: folder + "\\" + row.name }));
const selected = rows[0].path;
Object.assign(ctx.state, {p: {folders: [], drives: [], tags: []}, tabs: [[folder]], cols: [{items: rows, path: folder}], sel: [selected]});
ctx.fxDraw();
const html = () => $("#fx-cols").innerHTML;
const order = () => rows.map(r => r.name);
assert.deepEqual(order(), ["folder", "file2", "file10", "missing<"]);
assert.match(html(), /1\.3 KB/);
assert.match(html(), />0 B</);
assert.match(html(), /missing&lt;/);
assert.match(html(), /class="fx-date">[^—<]+</);
assert.match(html(), /class="fx-date">—</);
assert.match(html(), /role="listbox" aria-multiselectable="true"/);
function click(key) {
  clicks["#v-files"]({target: {closest: () => ({dataset: {fxSort: key}})}});
  assert.ok($('#fx-cols [data-fx-sort="' + key + '"]').focused);
  assert.match(html(), /draggable="true" tabindex="-1" role="option" aria-selected="true"/);
  assert.deepEqual(ctx.state.sel, [selected]);
}
click("size");
assert.match(html(), /Sort by Size, descending/);
assert.deepEqual(order(), ["folder", "file2", "file10", "missing<"]);
click("size");
assert.match(html(), /Sort by Size, ascending/);
assert.deepEqual(order(), ["folder", "file10", "file2", "missing<"]);
click("mtime");
assert.match(html(), /Sort by Modified, descending/);
assert.deepEqual(order(), ["folder", "file10", "file2", "missing<"]);
click("mtime");
assert.deepEqual(order(), ["folder", "file2", "file10", "missing<"]);
console.log("PASS Files detail columns, sorting, missing values, focus and selection");
let opened = false, removed = false;
const parts = new Map();
const popup = {
  setAttribute() {}, addEventListener(event, cb) { this[event + "Handler"] = cb; },
  showModal() { opened = true; }, close() { this.closeHandler(); }, remove() { removed = true; },
  querySelector(selector) {
    if (!parts.has(selector)) parts.set(selector, {focus() { this.focused = true; }});
    return parts.get(selector);
  }
};
ctx.document.createElement = type => { assert.equal(type, "dialog"); return popup; };
ctx.document.body = {append(node) { assert.equal(node, popup); }};
ctx.call = () => Promise.resolve({});
ctx.tab = "home";
const trigger = {};
$("#fx-foot").querySelector = () => trigger;
const errors = Array.from({length: 41}, (_, i) => ["<img>" + i, "<script>"]);
ctx.state.follow = true;
ctx.paint({id: 23, errors, said: "Copied 1 item.", error: "<img>"});
assert.match($("#fx-foot").innerHTML, /View 41 errors/);
assert.doesNotMatch($("#fx-foot").innerHTML, /<img>/);
assert.equal(opened, false);
trigger.onclick();
assert.equal(opened, true);
const list = parts.get("ol"), next = parts.get("[data-next]"), prev = parts.get("[data-prev]");
assert.equal(list.innerHTML.match(/<li>/g).length, 20);
assert.doesNotMatch(list.innerHTML, /<img>|<script>/);
assert.match(list.innerHTML, /&lt;script>/);
assert.equal(prev.disabled, true);
next.onclick();
assert.equal(list.start, 21);
next.onclick();
assert.equal(list.start, 41);
assert.match(list.innerHTML, /&lt;img>40/);
assert.equal(next.disabled, true);
assert.equal(prev.focused, true);
prev.onclick(); prev.onclick();
assert.equal(list.start, 1);
parts.get("[autofocus]").onclick();
assert.equal(removed, true);
console.log("PASS Files error disclosure, escaping, paging and close");
