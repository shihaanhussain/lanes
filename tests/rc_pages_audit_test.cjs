"use strict";
/* Release-candidate page audit regression tests (Lanes 1.68.1).
   Run with LANES_HOME, TEMP, TMP pointing at a scratch folder:
   node tests/rc_pages_audit_test.cjs */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const util = require("node:util");

const ROOT = path.resolve(__dirname, "..");
const WEB = path.join(ROOT, "web");
const readWeb = name => fs.readFileSync(path.join(WEB, name), "utf8");

// --- Lightweight DOM & browser stand-ins (same pattern as review_pages_test.cjs) ---
class FakeClassList {
  constructor(el) { this.el = el; this.set = new Set(); }
  _syncFrom(str) { this.set = new Set(String(str || "").trim().split(/\s+/).filter(Boolean)); }
  _syncTo() { this.el._attrs.class = [...this.set].join(" "); }
  add(...cs) { cs.forEach(c => c && this.set.add(c)); this._syncTo(); }
  remove(...cs) { cs.forEach(c => this.set.delete(c)); this._syncTo(); }
  toggle(c, force) {
    const on = force === undefined ? !this.set.has(c) : !!force;
    on ? this.set.add(c) : this.set.delete(c);
    this._syncTo();
    return on;
  }
  contains(c) { return this.set.has(c); }
}

function parseAttrs(str) {
  const attrs = {};
  const re = /([a-zA-Z0-9_:-]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+)))?/g;
  let m;
  while ((m = re.exec(str))) attrs[m[1].toLowerCase()] = m[2] ?? m[3] ?? m[4] ?? "";
  return attrs;
}

const VOID_TAGS = new Set(["input", "img", "br", "hr", "meta", "link", "path", "rect", "circle", "line", "polyline", "use"]);

class FakeEl {
  [util.inspect.custom]() { return `<${this.tagName.toLowerCase()}${this.id ? "#" + this.id : ""}>`; }
  constructor(tag, doc) {
    this.tagName = tag.toUpperCase();
    const hidden = (k, v) => Object.defineProperty(this, k, { value: v, writable: true, enumerable: false, configurable: true });
    hidden("ownerDocument", doc);
    hidden("parentNode", null);
    hidden("children", []);
    this._attrs = {};
    this._text = "";
    hidden("_innerHTML", "");
    hidden("_listeners", {});
    hidden("classList", new FakeClassList(this));
    hidden("style", {
      _props: {},
      setProperty(k, v) { this._props[k] = String(v); },
      removeProperty(k) { delete this._props[k]; },
      getPropertyValue(k) { return this._props[k] || ""; },
    });
    hidden("dataset", new Proxy({}, {
      get: (_, k) => {
        const attr = "data-" + String(k).replace(/[A-Z]/g, c => "-" + c.toLowerCase());
        return attr in this._attrs ? this._attrs[attr] : undefined;
      },
      set: (_, k, v) => {
        const attr = "data-" + String(k).replace(/[A-Z]/g, c => "-" + c.toLowerCase());
        this._attrs[attr] = String(v);
        return true;
      },
      deleteProperty: (_, k) => {
        const attr = "data-" + String(k).replace(/[A-Z]/g, c => "-" + c.toLowerCase());
        delete this._attrs[attr];
        return true;
      },
      has: (_, k) => {
        const attr = "data-" + String(k).replace(/[A-Z]/g, c => "-" + c.toLowerCase());
        return attr in this._attrs;
      },
      ownKeys: () => Object.keys(this._attrs).filter(k => k.startsWith("data-")).map(k => k.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase())),
      getOwnPropertyDescriptor: (_, k) => {
        const attr = "data-" + String(k).replace(/[A-Z]/g, c => "-" + c.toLowerCase());
        return attr in this._attrs ? { enumerable: true, configurable: true, value: this._attrs[attr] } : undefined;
      },
    }));
    this._disabled = false;
    this.checked = false;
    this.hidden = false;
    this.open = false;
    this.inert = false;
    this.value = "";
    this.min = "0";
    this.max = "100";
    this.scrollTop = 0;
    this.scrollLeft = 0;
    this.scrollWidth = 100;
    this.clientWidth = 800;
    this.clientHeight = 600;
    this.offsetWidth = 800;
    this.offsetHeight = 600;
    this.offsetLeft = 0;
    this.offsetTop = 0;
    this.options = [];
    this.selectedIndex = 0;
    this.width = 0;
    this.height = 0;
  }
  get disabled() { return this._disabled; }
  set disabled(v) {
    this._disabled = !!v;
    if (this._disabled && this.ownerDocument.activeElement === this) {
      this.ownerDocument.activeElement = this.ownerDocument.body;
    }
  }
  get id() { return this._attrs.id || ""; }
  set id(v) { this._attrs.id = String(v); }
  get className() { return this._attrs.class || ""; }
  set className(v) { this._attrs.class = String(v); this.classList._syncFrom(v); }
  get tabIndex() { return "tabindex" in this._attrs ? Number(this._attrs.tabindex) : (["BUTTON", "INPUT", "SELECT", "TEXTAREA", "A"].includes(this.tagName) ? 0 : -1); }
  set tabIndex(v) { this._attrs.tabindex = String(v); }
  get isConnected() { let p = this; while (p) { if (p === this.ownerDocument.documentElement || p === this.ownerDocument.body) return true; p = p.parentNode; } return false; }
  get firstElementChild() { return this.children[0] || null; }
  get lastElementChild() { return this.children[this.children.length - 1] || null; }
  get lastChild() { return this.lastElementChild; }
  get childElementCount() { return this.children.length; }
  get parentElement() { return this.parentNode; }
  get textContent() { return this._text + this.children.map(c => c.textContent).join(""); }
  set textContent(v) {
    this._dropFocusIfInside();
    this.children.forEach(c => { c.parentNode = null; });
    this.children = [];
    this._innerHTML = "";
    this._text = String(v ?? "");
  }
  get innerHTML() { return this._innerHTML; }
  set innerHTML(html) {
    this._dropFocusIfInside();
    this.children.forEach(c => { c.parentNode = null; });
    this.children = [];
    this._text = "";
    this._innerHTML = String(html ?? "");
    parseHtmlInto(this._innerHTML, this, this.ownerDocument);
  }
  _dropFocusIfInside() {
    const ae = this.ownerDocument.activeElement;
    if (ae && ae !== this && this.contains(ae)) this.ownerDocument.activeElement = this.ownerDocument.body;
  }
  setAttribute(k, v) {
    k = k.toLowerCase();
    this._attrs[k] = String(v);
    if (k === "class") this.classList._syncFrom(v);
    if (k === "disabled") this.disabled = true;
    if (k === "hidden") this.hidden = true;
    if (k === "checked") this.checked = true;
    if (k === "open") this.open = true;
    if (k === "value") this.value = String(v);
  }
  getAttribute(k) { k = k.toLowerCase(); return k in this._attrs ? this._attrs[k] : null; }
  hasAttribute(k) { return k.toLowerCase() in this._attrs; }
  removeAttribute(k) {
    k = k.toLowerCase();
    delete this._attrs[k];
    if (k === "disabled") this.disabled = false;
    if (k === "hidden") this.hidden = false;
    if (k === "checked") this.checked = false;
    if (k === "open") this.open = false;
  }
  toggleAttribute(k, f) { const on = f === undefined ? !this.hasAttribute(k) : !!f; on ? this.setAttribute(k, "") : this.removeAttribute(k); return on; }
  append(...nodes) {
    for (const n of nodes) {
      if (typeof n === "string") { this._text += n; continue; }
      if (!n) continue;
      if (n.parentNode) n.remove();
      n.parentNode = this;
      this.children.push(n);
    }
  }
  appendChild(n) { this.append(n); return n; }
  prepend(...nodes) {
    for (const n of nodes.reverse()) {
      if (typeof n === "string") { this._text = n + this._text; continue; }
      if (!n) continue;
      if (n.parentNode) n.remove();
      n.parentNode = this;
      this.children.unshift(n);
    }
  }
  replaceChildren(...nodes) {
    this._dropFocusIfInside();
    this.children.forEach(c => { c.parentNode = null; });
    this.children = [];
    this._text = "";
    this.append(...nodes);
  }
  remove() {
    if (!this.parentNode) return;
    if (this.ownerDocument.activeElement && (this.ownerDocument.activeElement === this || this.contains(this.ownerDocument.activeElement))) {
      this.ownerDocument.activeElement = this.ownerDocument.body;
    }
    const i = this.parentNode.children.indexOf(this);
    if (i >= 0) this.parentNode.children.splice(i, 1);
    this.parentNode = null;
  }
  contains(node) {
    let cur = node;
    while (cur) { if (cur === this) return true; cur = cur.parentNode; }
    return false;
  }
  _isInert() {
    let cur = this;
    while (cur) { if (cur.inert) return true; cur = cur.parentNode; }
    const openDialogs = this.ownerDocument.querySelectorAll("dialog[open]");
    if (openDialogs.length) {
      const top = openDialogs[openDialogs.length - 1];
      if (!top.contains(this)) return true;
    }
    return false;
  }
  focus() { if (this.isConnected && !this.disabled && !this._isInert()) this.ownerDocument.activeElement = this; }
  blur() { if (this.ownerDocument.activeElement === this) this.ownerDocument.activeElement = this.ownerDocument.body; }
  scrollIntoView() {}
  scrollTo() {}
  reset() {}
  getContext() {
    const grad = () => ({ addColorStop() {} });
    return {
      setTransform() {}, clearRect() {}, fillRect() {}, beginPath() {}, moveTo() {}, lineTo() {},
      quadraticCurveTo() {}, bezierCurveTo() {}, arc() {}, ellipse() {}, closePath() {}, fill() {}, stroke() {},
      save() {}, restore() {}, translate() {}, rotate() {}, scale() {}, drawImage() {},
      createLinearGradient: grad, createRadialGradient: grad,
      getImageData: () => ({ data: new Uint8ClampedArray(16 * 16 * 4).fill(255) }),
    };
  }
  getBoundingClientRect() { return { left: 10, top: 10, right: 100, bottom: 40, width: 90, height: 30 }; }
  getClientRects() { return this.hidden ? [] : [this.getBoundingClientRect()]; }
  showModal() {
    this.open = true; this._attrs.open = "";
    const auto = this.querySelector("[autofocus]") || this.querySelector("button, input, select");
    if (auto) this.ownerDocument.activeElement = auto;
  }
  close() {
    this.open = false; delete this._attrs.open;
    this.ownerDocument.activeElement = this.ownerDocument.body;
    this.onclose?.();
    this.dispatchEvent({ type: "close" });
  }
  add(opt) { this.options.push(opt); this.children.push(opt); }
  insertAdjacentElement(pos, el) { if (pos === "afterbegin") this.prepend(el); else this.append(el); return el; }
  addEventListener(type, fn, opts) { (this._listeners[type] ??= []).push({ fn, capture: !!(opts === true || opts?.capture) }); }
  removeEventListener(type, fn) { const l = this._listeners[type]; if (l) { const i = l.findIndex(x => x.fn === fn); if (i >= 0) l.splice(i, 1); } }
  dispatchEvent(ev) {
    ev.target ??= this;
    ev.preventDefault ??= () => { ev.defaultPrevented = true; };
    ev.stopPropagation ??= () => { ev._stopped = true; };
    for (const item of [...(this.ownerDocument._listeners[ev.type] || [])]) {
      if (item.capture) item.fn(ev);
      if (ev._stopped) return !ev.defaultPrevented;
    }
    let cur = this;
    while (cur) {
      ev.currentTarget = cur;
      if (ev.type === "click" && cur.onclick) cur.onclick(ev);
      if (ev.type === "keydown" && cur.onkeydown) cur.onkeydown(ev);
      if (ev.type === "keyup" && cur.onkeyup) cur.onkeyup(ev);
      if (ev.type === "change" && cur.onchange) cur.onchange(ev);
      if (ev.type === "input" && cur.oninput) cur.oninput(ev);
      if (ev.type === "submit" && cur.onsubmit) cur.onsubmit(ev);
      for (const item of [...(cur._listeners[ev.type] || [])]) item.fn(ev);
      if (ev._stopped) break;
      cur = cur.parentNode;
    }
    if (!ev._stopped) {
      for (const item of [...(this.ownerDocument._listeners[ev.type] || [])]) {
        if (!item.capture) item.fn(ev);
      }
    }
    return !ev.defaultPrevented;
  }
  click(extra = {}) { if (!this.disabled && !this._isInert()) this.dispatchEvent({ type: "click", isTrusted: true, detail: 1, ...extra }); }
  matches(sel) {
    if (sel.includes(":is(")) {
      const m = sel.match(/^(.*):is\(([^)]+)\)(.*)$/);
      if (m) return m[2].split(",").some(x => this.matches(m[1] + x.trim() + m[3]));
    }
    return sel.split(",").map(s => s.trim()).filter(Boolean).some(part => matchSimpleSelector(this, part));
  }
  closest(sel) {
    let cur = this;
    while (cur && cur instanceof FakeEl) { if (cur.matches(sel)) return cur; cur = cur.parentNode; }
    return null;
  }
  querySelectorAll(sel) {
    const out = [];
    const walk = el => {
      for (const c of el.children) {
        if (matchDescSelector(c, sel, this)) out.push(c);
        walk(c);
      }
    };
    walk(this);
    return out;
  }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
}

function matchSimpleSelector(el, sel) {
  sel = sel.replace(/^:scope\s*>\s*/, "");
  if (sel.includes(":not(")) {
    const m = sel.match(/^(.*):not\(([^)]+)\)(.*)$/);
    if (m) return (!m[1] || matchSimpleSelector(el, m[1] + m[3])) && !matchSimpleSelector(el, m[2]);
  }
  if (sel === ":focus") return el.ownerDocument.activeElement === el;
  const parts = sel.match(/^[a-zA-Z0-9_-]+|#[a-zA-Z0-9_-]+|\.[a-zA-Z0-9_-]+|\[[^\]]+\]|:[a-zA-Z-]+/g) || [];
  if (!parts.length) return false;
  for (const p of parts) {
    if (p.startsWith("#")) { if (el.id !== p.slice(1)) return false; }
    else if (p.startsWith(".")) { if (!el.classList.contains(p.slice(1))) return false; }
    else if (p.startsWith("[")) {
      const m = p.match(/^\[([a-zA-Z0-9_-]+)(?:=["']?([^"'\]]*)["']?)?\]$/);
      if (!m) return false;
      if (!(m[1].toLowerCase() in el._attrs)) return false;
      if (m[2] !== undefined && el._attrs[m[1].toLowerCase()] !== m[2]) return false;
    } else if (p === ":enabled") { if (el.disabled) return false; }
    else if (p === ":checked") { if (!el.checked) return false; }
    else if (p === ":focus") { if (el.ownerDocument.activeElement !== el) return false; }
    else if (p.startsWith(":")) { /* ignore */ }
    else { if (el.tagName !== p.toUpperCase()) return false; }
  }
  return true;
}

function matchDescSelector(el, fullSel, root) {
  return fullSel.split(",").map(s => s.trim()).filter(Boolean).some(sel => {
    const tokens = sel.replace(/>\s*/g, "> ").trim().split(/\s+/);
    let idx = tokens.length - 1, cur = el;
    if (!matchSimpleSelector(cur, tokens[idx])) return false;
    idx--;
    while (idx >= 0) {
      let direct = false;
      if (tokens[idx] === ">") { direct = true; idx--; }
      const tok = tokens[idx];
      if (tok === ":scope") return cur.parentNode === root;
      if (direct) {
        cur = cur.parentNode;
        if (!cur || !matchSimpleSelector(cur, tok)) return false;
      } else {
        let p = cur.parentNode, ok = false;
        while (p) { if (matchSimpleSelector(p, tok)) { cur = p; ok = true; break; } p = p.parentNode; }
        if (!ok) return false;
      }
      idx--;
    }
    return true;
  });
}

function parseHtmlInto(html, container, doc) {
  const stack = [container];
  const re = /<!--[\s\S]*?-->|<\/([a-zA-Z0-9_-]+)\s*>|<([a-zA-Z0-9_-]+)((?:\s+[^\s>"'=/]+(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s"'=<>`]+))?)*)\s*(\/?)>|([^<]+)/g;
  let m;
  while ((m = re.exec(html))) {
    const parent = stack[stack.length - 1];
    if (m[1]) {
      const closeTag = m[1].toUpperCase();
      for (let i = stack.length - 1; i > 0; i--) {
        if (stack[i].tagName === closeTag) { stack.length = i; break; }
      }
    } else if (m[2]) {
      const tag = m[2].toLowerCase(), selfClose = m[4] === "/" || VOID_TAGS.has(tag);
      const el = new FakeEl(tag, doc);
      const attrs = parseAttrs(m[3] || "");
      for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
      el.parentNode = parent;
      parent.children.push(el);
      if (!selfClose) stack.push(el);
    } else if (m[5]) {
      parent._text += m[5];
    }
  }
}

class FakeDoc {
  constructor() {
    this.documentElement = new FakeEl("html", this);
    this.body = new FakeEl("body", this);
    this.documentElement.append(this.body);
    this.activeElement = this.body;
    this.hidden = false;
    this._listeners = {};
  }
  createElement(tag) { return new FakeEl(tag, this); }
  getElementById(id) { return this.querySelector("#" + id); }
  querySelector(sel) { return this.documentElement.querySelector(sel); }
  querySelectorAll(sel) { return this.documentElement.querySelectorAll(sel); }
  addEventListener(t, fn, opts) { (this._listeners[t] ??= []).push({ fn, capture: !!(opts === true || opts?.capture) }); }
  removeEventListener(t, fn) { const l = this._listeners[t]; if (l) { const i = l.findIndex(x => x.fn === fn); if (i >= 0) l.splice(i, 1); } }
  dispatchEvent(ev) {
    ev.target ??= this;
    ev.preventDefault ??= () => { ev.defaultPrevented = true; };
    ev.stopPropagation ??= () => { ev._stopped = true; };
    for (const item of [...(this._listeners[ev.type] || [])]) item.fn(ev);
  }
  hasFocus() { return !this.hidden; }
}

function makeTimers() {
  let nextId = 1, now = 0;
  const active = new Map();
  return {
    active,
    get now() { return now; },
    setTimeout(fn, ms = 0, ...args) { const id = nextId++; active.set(id, { kind: "timeout", fn, ms, at: now + ms, args }); return id; },
    clearTimeout(id) { active.delete(id); },
    setInterval(fn, ms = 0, ...args) { const id = nextId++; active.set(id, { kind: "interval", fn, ms, at: now + ms, args }); return id; },
    clearInterval(id) { active.delete(id); },
    advance(ms) {
      now += ms;
      for (const [id, t] of [...active]) {
        if (t.at <= now) {
          if (t.kind === "timeout") active.delete(id);
          else t.at = now + t.ms;
          t.fn(...t.args);
        }
      }
    },
  };
}

function deferred() {
  let resolve, reject;
  const promise = new Promise((r, j) => { resolve = r; reject = j; });
  return { promise, resolve, reject };
}

const flush = () => new Promise(r => setImmediate(r));
const escFn = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const busyFn = doc => async (btn, work) => {
  if (btn.disabled) return;
  const focused = doc.activeElement === btn;
  btn.disabled = true;
  try { return await work(); } finally {
    btn.disabled = false;
    if (focused && doc.activeElement === doc.body) btn.focus({ preventScroll: true });
  }
};

function makeOption(doc) {
  return function Option(label, value) {
    const o = doc.createElement("option");
    o.textContent = label;
    o.value = value ?? label;
    return o;
  };
}

function buildAppCtx(apiImpl, opts = {}) {
  const doc = new FakeDoc();
  const bodyHtml = readWeb("index.html").match(/<body>([\s\S]*?)<script src="/)[1];
  doc.body.innerHTML = bodyHtml;
  const timers = makeTimers();
  const storage = new Map(Object.entries(opts.storage || {}));
  const winListeners = {};
  const toasts = [];
  const ctx = {
    document: doc,
    window: null,
    console,
    navigator: { language: "en-GB", clipboard: { writeText: async () => {} } },
    performance: { now: () => timers.now },
    localStorage: {
      getItem: k => (storage.has(k) ? storage.get(k) : null),
      setItem: (k, v) => storage.set(k, String(v)),
      removeItem: k => storage.delete(k),
    },
    matchMedia: q => ({
      matches: q.includes("dark") ? !!opts.prefersDark : q.includes("reduce") ? !!opts.reducedMotion : false,
      addEventListener() {},
    }),
    CSS: { escape: s => String(s) },
    ResizeObserver: class { observe() {} },
    MutationObserver: class { observe() {} },
    HTMLInputElement: { prototype: Object.defineProperty({}, "value", { get() { return this._v || ""; }, set(v) { this._v = v; }, configurable: true }) },
    Image: class {
      set src(v) {
        this._src = v;
        this.width = 1920; this.height = 1080;
        queueMicrotask(() => this.onload?.());
      }
    },
    URL: { createObjectURL: () => "blob:fake", revokeObjectURL() {} },
    Option: makeOption(doc),
    Path2D: class { moveTo() {} lineTo() {} },
    innerWidth: opts.innerWidth || 1280,
    innerHeight: opts.innerHeight || 800,
    devicePixelRatio: 1,
    requestAnimationFrame: () => 0,
    setTimeout: timers.setTimeout.bind(timers),
    clearTimeout: timers.clearTimeout.bind(timers),
    setInterval: timers.setInterval.bind(timers),
    clearInterval: timers.clearInterval.bind(timers),
    addEventListener: (t, fn) => { (winListeners[t] ??= []).push(fn); },
    removeEventListener: (t, fn) => { const l = winListeners[t]; if (l) { const i = l.indexOf(fn); if (i >= 0) l.splice(i, 1); } },
    dispatchEvent: ev => { for (const fn of [...(winListeners[ev.type] || [])]) fn(ev); },
    pywebview: { api: new Proxy(apiImpl || {}, { get: (t, k) => t[k] || (async () => ({})) }) },
    _toasts: toasts,
  };
  ctx.window = ctx;
  ctx.globalThis = ctx;
  vm.createContext(ctx);
  return { ctx, doc, timers, storage, winListeners, toasts };
}

const results = [];
let unhandledInTest = null;
process.on("unhandledRejection", err => { unhandledInTest = err; });
async function test(id, name, fn) {
  unhandledInTest = null;
  try {
    await fn();
    await flush();
    if (unhandledInTest) throw new Error(`Unhandled rejection: ${unhandledInTest.message || unhandledInTest}`);
    results.push({ id, name, ok: true });
    console.log(`PASS [${id}] ${name}`);
  } catch (e) {
    results.push({ id, name, ok: false, err: e.stack || e.message });
    console.log(`FAIL [${id}] ${name}\n     -> ${e.message}`);
  }
}

(async () => {
  // P01: Startup crash in Home.ledges() with Snow/Christmas mood before S arrives
  await test("P01", "Home.ledges() does not crash startup when Snow or Christmas mood runs before S arrives", async () => {
    const { ctx, doc } = buildAppCtx({}, {
      reducedMotion: true,
      storage: { "lanes-ui-look": JSON.stringify({ mood: "Snow", layout: "One row" }) },
    });
    const appSrc = readWeb("app.js");
    vm.runInContext(
      appSrc.slice(0, appSrc.indexOf("// ---------- sparklines ----------")) +
      `const Dashboard = { order: x => x }; let NOW = null, NET_RATE = null; const fmtB = () => "", rate = () => ""; function renderTiles() {} function renderNow() {} function showTab() {} function showSearch() {} function showHogs() {}`,
      ctx
    );
    vm.runInContext(readWeb("look.js"), ctx);
    vm.runInContext(readWeb("home.js"), ctx);
    assert.doesNotThrow(() => {
      vm.runInContext(readWeb("shell.js"), ctx);
    }, "shell.js startup with Snow mood must not throw when #h-alt is empty");
    assert.equal(doc.querySelector(".app").dataset.view, "overview");
  });

  // P02: This PC optimization suggestions ("Review memory" / "Review background apps") open Modes, not Home
  await test("P02", "goTab opens the owning view (#v-modes) for #free-ram and #free-cpu from This PC advice", async () => {
    const { ctx, doc, timers } = buildAppCtx();
    let shown = "";
    ctx.$ = (s, el = doc) => el.querySelector(s);
    ctx.$$ = (s, el = doc) => [...el.querySelectorAll(s)];
    ctx.seg = () => {};
    ctx.revealSection = () => {};
    ctx.tab = "pc";
    ctx.showTab = v => { shown = v; ctx.tab = v; };
    const appSrc = readWeb("app.js");
    const goTabCode = appSrc.slice(appSrc.indexOf("function goTab("), appSrc.indexOf("const NEXT ="));
    vm.runInContext(goTabCode, ctx);
    ctx.goTab("overview", "#free-ram");
    assert.equal(shown, "modes", "goTab('overview', '#free-ram') must open modes view where #free-ram lives");
    timers.advance(100);
    ctx.goTab("overview", "#free-cpu");
    assert.equal(shown, "modes", "goTab('overview', '#free-cpu') must open modes view where #free-cpu lives");
  });

  // P03: Bright user photo in Dark / True black mode switches to light ink instead of white-on-white
  await test("P03", "Bright user photo (photo.dark === false) in Dark/True black mode sets light theme so text is readable over white scrim", async () => {
    const { ctx, doc } = buildAppCtx({}, {
      prefersDark: true,
      storage: {
        "lanes-theme": "black",
        "lanes-ui-look": JSON.stringify({ back: "Yours" }),
        "lanes-ui-photo": "data:image/jpeg;base64,fakebright",
      },
    });
    const appSrc = readWeb("app.js");
    vm.runInContext(appSrc.slice(0, appSrc.indexOf("// ---------- sparklines ----------")), ctx);
    vm.runInContext(readWeb("look.js"), ctx);
    await flush();
    await flush();
    assert.equal(doc.documentElement.dataset.theme, "light", "bright wallpaper with white scrim must use light theme (dark ink)");
    assert.equal(doc.documentElement.hasAttribute("data-black"), false, "True black dark cards must not combine with light-theme dark ink");
  });

  // P04: shots.js #sh-go double-click / concurrent sibling / null response
  await test("P04", "shots.js #sh-go ignores concurrent sibling clicks and does not throw on null/undefined shots_take result", async () => {
    const doc = new FakeDoc();
    doc.body.innerHTML = `<div id="sh-go"><button data-take="area">Area</button><button data-take="screen">Screen</button></div>
      <input type="checkbox" id="sh-copy"><input type="checkbox" id="sh-open"><div id="sh-off"></div><div id="sh-list"></div>
      <button id="sh-folder"></button><button id="rec-folder"></button>
      <div id="rec-need"></div><div id="rec-main"></div><button id="rec-get"></button><div id="rec-why"></div>
      <div id="rec-go"></div><div id="rec-now"></div><span id="rec-time"></span><button id="rec-stop"></button>
      <div id="rec-kind"></div><div id="rec-fps"></div><input type="checkbox" id="rec-sound"><input type="checkbox" id="rec-mic">
      <div id="rec-gif"></div><div id="rec-list"></div>
      <div id="film-view"></div><button id="film-open"></button><div id="film-name"></div><button id="film-all"></button>
      <div id="film-said"></div><input id="film-at"><span id="film-t"></span><img id="film-pic"><button id="film-save"></button>`;
    const d1 = deferred();
    let takeCalls = 0;
    const ctx = {
      document: doc, window: null, tab: "shots",
      $: (s, e = doc) => e.querySelector(s), $$: (s, e = doc) => [...e.querySelectorAll(s)],
      esc: escFn, icon: () => "", setVal: (e, v) => { e.innerHTML = v; },
      pagePoll: () => () => {}, toast() {}, popMenu() {}, mountModal: () => () => {}, seg() {},
      busy: busyFn(doc),
      call: (fn) => {
        if (fn === "shots_take") { takeCalls++; return takeCalls === 1 ? d1.promise : Promise.resolve(null); }
        if (fn === "shots_state") return Promise.resolve({ options: { copy: true, open: false }, busy: false, recent: [] });
        return Promise.resolve({});
      },
    };
    ctx.window = ctx;
    vm.createContext(ctx);
    vm.runInContext(readWeb("shots.js"), ctx);

    const [b1, b2] = doc.querySelectorAll("#sh-go button");
    let unhandled = null;
    const onUnhandled = e => { unhandled = e; };
    process.once("unhandledRejection", onUnhandled);
    b1.click();
    b2.click(); // sibling clicked while first capture is in flight
    assert.equal(takeCalls, 1, "clicking a sibling capture button while one is in flight must not start a second capture");
    d1.resolve(null); // engine returns null
    await flush();
    process.removeListener("unhandledRejection", onUnhandled);
    assert.equal(unhandled, null, `shots_take returning null must not throw: ${unhandled}`);
  });

  // P05: Null/empty engine results across Quick controls, Home, PC loadControls, App report, Apps, Boxes, WinApps, Speed, Tidy
  await test("P05", "Null or empty engine results do not crash Home, Quick controls, PC loadControls, App report, Apps, Boxes, WinApps, Speed, or Tidy", async () => {
    // 5a. Home.readControls when home_controls() returns null
    const { ctx: hCtx } = buildAppCtx({ home_controls: async () => null });
    const appSrc = readWeb("app.js");
    vm.runInContext(appSrc.slice(0, appSrc.indexOf("// ---------- sparklines ----------")) + `api = window.pywebview.api; const Dashboard = { order: x => x };`, hCtx);
    vm.runInContext(readWeb("look.js"), hCtx);
    vm.runInContext(readWeb("home.js"), hCtx);
    await assert.doesNotReject(() => hCtx.Home.readControls(), "Home.readControls must survive null response");

    // 5b. wireQuick showDashboard & radios when dashboard_status() returns null
    const { ctx: qCtx, doc: qDoc } = buildAppCtx({
      dashboard_status: async () => null,
      keep_awake: async () => ({ active: false }),
      playback: async () => ({ available: false }),
      display_controls: async () => [],
      wifi_profiles: async () => [],
      bluetooth_devices: async () => [],
      battery_saver: async () => ({ battery: false }),
      audio_devices: async () => ({ playback: [], recording: [] }),
      tray_autohide: async () => false,
    });
    vm.runInContext(appSrc.slice(0, appSrc.indexOf("// ---------- sparklines ----------")) + `api = window.pywebview.api; const ControlsV2 = { loadNativeTray() {} };`, qCtx);
    // Insert #dash-wifi, #dash-bluetooth, #dash-audio, #quick-button so wireQuick binds cleanly
    qDoc.body.insertAdjacentElement("beforeend", Object.assign(qDoc.createElement("div"), {
      innerHTML: `<button id="dash-wifi"><small></small></button><button id="dash-bluetooth"><small></small></button><button id="dash-audio"><small></small></button><button id="quick-button"></button>`
    }));
    const wireQuickSrc = appSrc.slice(appSrc.indexOf("function wireQuick()"), appSrc.indexOf("wireQuick();"));
    vm.runInContext(wireQuickSrc + "\nwireQuick();", qCtx);
    await flush();
    let rej = null;
    const onRej = e => { rej = e; };
    process.once("unhandledRejection", onRej);
    qCtx.window.openQuick();
    await flush(); await flush();
    process.removeListener("unhandledRejection", onRej);
    assert.equal(rej, null, `dashboard_status() returning null must not throw: ${rej}`);

    // 5c. window.loadControls when S is null or S.modes is empty
    const { ctx: pcCtx } = buildAppCtx({
      power_options: async () => ({ plans: {}, current: "" }),
      connection_history: async () => [],
      server_book: async () => [],
      audio_devices: async () => ({ playback: [], recording: [] }),
    });
    const pcWireSlice = appSrc.slice(appSrc.indexOf("window.loadControls ="), appSrc.indexOf('let gpuPath="";'));
    vm.runInContext(`let S = null; const mode = () => ""; const options = () => {}; const $ = s => document.querySelector(s); const loadPower = () => {}, readPlans = () => {}, readAudio = () => {}, history = () => {}, servers = () => {}, renderMixer = () => {}; const call = async () => [];\n` + pcWireSlice, pcCtx);
    assert.doesNotThrow(() => pcCtx.window.loadControls(), "loadControls must not crash when S is null");
    vm.runInContext(`S = { modes: [], armed: null };`, pcCtx);
    assert.doesNotThrow(() => pcCtx.window.loadControls(), "loadControls must not crash when S.modes is empty");

    // 5d. appreport.js when app_report returns null
    const arDoc = new FakeDoc();
    arDoc.body.innerHTML = `<div class="app"></div>`;
    const arCtx = {
      document: arDoc, window: null, $: (s, e = arDoc) => e.querySelector(s), esc: escFn, fmtB: () => "",
      mountModal: bg => { arDoc.body.append(bg); return () => bg.remove(); },
      setTimeout: () => 0, clearTimeout() {},
      call: async () => null,
    };
    arCtx.window = arCtx;
    vm.createContext(arCtx);
    vm.runInContext(readWeb("appreport.js"), arCtx);
    let arRej = null;
    process.once("unhandledRejection", e => { arRej = e; });
    arCtx.openReport("id1", "DemoApp");
    await flush();
    assert.equal(arRej, null, `app_report returning null must not throw: ${arRej}`);

    // 5e. apps.js when apps_good / apps_list / apps_job / apps_search return null
    const apDoc = new FakeDoc();
    apDoc.body.innerHTML = `<div id="v-apps"><div id="ap-body"><div id="ap-side"></div><input id="ap-q"><div id="ap-list"></div><div id="ap-view"></div></div><div id="ap-work"></div></div><h1 id="place-title"></h1>`;
    const apTimers = makeTimers();
    const apCtx = {
      document: apDoc, window: null, tab: "apps", CSS: { escape: String },
      $: (s, e = apDoc) => e.querySelector(s), $$: (s, e = apDoc) => [...e.querySelectorAll(s)],
      esc: escFn, icon: () => "", setVal: (e, v) => { e.innerHTML = v; },
      pagePoll: (_v, _d, read, paint) => async () => { const v = await read(); paint(v); },
      toast() {}, busy: busyFn(apDoc), addEventListener() {},
      setTimeout: apTimers.setTimeout.bind(apTimers), clearTimeout: apTimers.clearTimeout.bind(apTimers),
      call: async () => null,
    };
    apCtx.window = apCtx;
    vm.createContext(apCtx);
    vm.runInContext(readWeb("apps.js"), apCtx);
    const { AP, loadApps, apSearch } = vm.runInContext("({AP, loadApps, apSearch})", apCtx);
    await assert.doesNotReject(() => loadApps(), "loadApps must not crash when apps_good/apps_list/apps_job return null");
    AP.q = "firefox";
    let apRej = null;
    process.once("unhandledRejection", e => { apRej = e; });
    apSearch();
    apTimers.advance(700);
    await flush();
    assert.equal(apRej, null, `apps_search returning null must not throw: ${apRej}`);

    // 5f. boxes.js, winapps.js, speed.js, tidy.js returning null
    for (const [file, html, fnCall] of [
      ["boxes.js", `<input type="checkbox" id="bx-on"><span id="bx-sub"></span><div id="bx-body"></div>`, "loadBoxes()"],
      ["winapps.js", `<div id="wa-card"><span id="wa-sub"></span><button id="wa-safe"></button><div id="wa-body"></div><div id="wa-bar"></div></div>`, "loadWinApps()"],
      ["speed.js", readWeb("index.html").match(/<div class="view" id="v-speed">[\s\S]*?(?=<div class="view" id="v-search">)/)[0], "loadSpeed()"],
      ["tidy.js", `<div id="td-card"><div id="td-roots"></div><div id="td-plan"></div><div id="td-mode"></div><div id="td-says"></div><div id="td-rules"></div><div id="td-past"></div><div id="td-log"></div></div>`, "loadTidy()"],
    ]) {
      const d = new FakeDoc(); d.body.innerHTML = html;
      const c = {
        document: d, window: null, tab: "clean", $: (s, e = d) => e.querySelector(s), $$: (s, e = d) => [...e.querySelectorAll(s)],
        esc: escFn, icon: () => "", setVal: (e, v) => { e.innerHTML = v; }, fmtB: () => "", ago: () => "", seg() {},
        pagePoll: (_v, _d, read, paint) => async () => { const v = await read(); paint(v); },
        localStorage: { getItem: () => null, setItem() {} },
        toast() {}, modal: async () => null, busy: busyFn(d), call: async () => null,
      };
      c.window = c; vm.createContext(c); vm.runInContext(readWeb(file), c);
      await assert.doesNotReject(() => vm.runInContext(fnCall, c), `${file} ${fnCall} must not crash on null response`);
    }
  });

  // P06: phone.js infinite phCode recursion, null ask crash, and Edit phone switch revert on error
  await test("P06", "phone.js stops short-TTL phCode recursion, guards vanished ask, and reverts failed [data-right] switch", async () => {
    const doc = new FakeDoc();
    doc.body.innerHTML = `<h1 id="place-title"></h1><div id="v-phone"><div id="ph-body"><div id="ph-out"></div><div id="ph-in"></div><div id="ph-outs"></div><div id="ph-ins"></div><div id="ph-list"></div></div><div id="ph-work"></div></div>`;
    let codeCalls = 0, allowCalls = 0, failAllow = false;
    const phoneState = { on: true, ready: true, why: "", folder: "Downloads", phones: [{ id: "p1", name: "Pixel", rights: ["state"], here: true }], out: [], in: [], ask: null };
    const ctx = {
      document: doc, window: null, tab: "phone",
      $: (s, e = doc) => e.querySelector(s), $$: (s, e = doc) => [...e.querySelectorAll(s)],
      esc: escFn, icon: () => "", setVal: (e, v) => { e.innerHTML = v; }, fmtB: () => "1 KB", ago: () => "now",
      pagePoll: (_v, _d, read, paint) => async () => { const v = await read(); paint(v); },
      toast() {}, modal: async () => null, popMenu() {}, goTab() {}, busy: busyFn(doc),
      call: async (fn) => {
        if (fn === "phone_state") return JSON.parse(JSON.stringify(phoneState));
        if (fn === "phone_code") {
          codeCalls++;
          if (codeCalls > 5) throw new Error("infinite phCode recursion loop");
          return { code: "12345678", address: "https://192.168.1.5:47653", qr: "M0 0", seconds: 3 };
        }
        if (fn === "phone_allow") { allowCalls++; if (failAllow) throw new Error("save failed"); return true; }
        return "";
      },
    };
    ctx.window = ctx; vm.createContext(ctx);
    vm.runInContext(readWeb("phone.js"), ctx);
    const { PH, phDo, phDraw, loadPhone } = vm.runInContext("({PH, phDo, phDraw, loadPhone})", ctx);

    // 6a. Short-TTL phone_code must not loop synchronously
    await loadPhone();
    PH.work = "add";
    phDraw();
    await flush(); await flush();
    assert.equal(codeCalls, 1, `phone_code with seconds<=5 must not infinitely recurse (called ${codeCalls} times)`);

    // 6b. Vanished ask must not throw when clicking Accept/Refuse/Let it in
    PH.work = ""; PH.s.ask = null;
    await assert.doesNotReject(() => Promise.resolve().then(() => phDo.yes()), "phDo.yes must not crash when ask disappeared");
    await assert.doesNotReject(() => Promise.resolve().then(() => phDo.let()), "phDo.let must not crash when ask disappeared");
    await assert.doesNotReject(() => Promise.resolve().then(() => phDo.no()), "phDo.no must not crash when ask disappeared");

    // 6c. Edit phone: toggling a right switch when phone_allow rejects must revert the checkbox
    PH.edit = "p1";
    phDraw();
    const modeSwitch = doc.querySelector('#ph-work input[data-right="mode"]');
    assert.equal(modeSwitch.checked, false);
    failAllow = true;
    modeSwitch.checked = true;
    modeSwitch.dispatchEvent({ type: "change" });
    await flush(); await flush();
    assert.equal(allowCalls, 1);
    assert.equal(doc.querySelector('#ph-work input[data-right="mode"]').checked, false, "failed phone_allow must revert checkbox back to saved rights");
  });

  // P07: torrents.js trFiles failure, trDo.folder after Back, trDo.remove on vanished torrent, and live poll re-enabling in-flight Pause
  await test("P07", "torrents.js and find.js #dl-list keep in-flight row buttons disabled across poll redraws and handle vanished state/errors", async () => {
    const doc = new FakeDoc();
    doc.body.innerHTML = `<h1 id="place-title"></h1><div id="v-torrents"><div id="tr-body"><div id="tr-side"></div><input id="tr-add"><button id="tr-file"></button><div id="tr-list"></div><div id="tr-view"></div></div><div id="tr-work"></div></div>`;
    let pauseCalls = 0, pickD = deferred(), pauseD = deferred(), failFiles = true;
    const state = {
      ready: { agreed: true, engine: true, busy: false, ok: true, msg: "" },
      limits: { download: 0, upload: 0, ratio: 1 }, game: "slow", held: false,
      items: [{ id: "t1", name: "Linux.iso", state: "running", size: 1000, completed: 200, down: 5000, up: 0, uploaded: 0, people: 2, files: 1, folder: "C:\\Downloads", here: true }],
    };
    const ctx = {
      document: doc, window: null, tab: "torrents",
      $: (s, e = doc) => e.querySelector(s), $$: (s, e = doc) => [...e.querySelectorAll(s)],
      esc: escFn, icon: () => "", setVal: (e, v) => { if (e.dataset.v !== v) { e.dataset.v = v; e.innerHTML = v; } },
      fmtB: b => `${b} B`, pagePoll: (_v, _d, read, paint) => async () => { const v = await read(); paint(v); },
      toast() {}, modal: async () => null, popMenu() {}, goTab() {}, busy: busyFn(doc),
      call: (fn) => {
        if (fn === "torrents_state") return Promise.resolve(JSON.parse(JSON.stringify(state)));
        if (fn === "torrents_files") return failFiles ? Promise.reject(new Error("busy")) : Promise.resolve({ files: [{ path: "a.iso", size: 1000, on: true }] });
        if (fn === "torrents_pause") { pauseCalls++; return pauseD.promise; }
        if (fn === "pick_folder") return pickD.promise;
        return Promise.resolve("");
      },
    };
    ctx.window = ctx; vm.createContext(ctx);
    vm.runInContext(readWeb("torrents.js"), ctx);
    const { TR, trDo, loadTorrents } = vm.runInContext("({TR, trDo, loadTorrents})", ctx);

    await loadTorrents();
    await flush();
    // 7a. Failed torrents_files must not permanently cache empty files list
    assert.equal(TR.files.t1, undefined, "failed torrents_files must clear cache entry so next view can retry");

    // 7b. Live 1s poll redraw while Pause is in flight must keep Pause button disabled
    failFiles = false;
    const pauseBtn = doc.querySelector('#tr-view button[data-do="pause"]');
    pauseBtn.click();
    assert.equal(pauseCalls, 1);
    state.items[0].completed = 400; // progress ticks on next 1s poll -> redraws #tr-view
    await loadTorrents();
    const redrawnPause = doc.querySelector('#tr-view button[data-do="pause"]');
    assert.equal(redrawnPause.disabled, true, "redrawn Pause button must stay disabled while torrents_pause is in flight");
    redrawnPause.click();
    assert.equal(pauseCalls, 1, "clicking redrawn Pause button during in-flight pause must not double-send");
    pauseD.resolve("");
    await flush(); await flush();

    // 7c. trDo.folder after user clicked Back must not throw
    TR.pick = { id: "t1", name: "x", folder: "C:\\a", free: 10, files: [], on: new Set() };
    const fProm = trDo.folder();
    TR.pick = null; // user pressed Back while folder picker was open
    pickD.resolve("C:\\b");
    await assert.doesNotReject(() => fProm, "trDo.folder must not throw if user backed out while picker was open");

    // 7d. trDo.remove on vanished torrent must not throw
    TR.sel = "missing";
    await assert.doesNotReject(() => trDo.remove(doc.createElement("button")), "trDo.remove must not throw when selected torrent vanished");

    // 7e. find.js #dl-list live 700ms redraw keeps in-flight row button disabled
    const dDl = new FakeDoc();
    dDl.body.innerHTML = `<div class="app"><input id="fd-q"><div id="fd-list"></div><div id="fd-roots"></div><button id="fd-add"></button><input type="checkbox" id="fd-pics"><button id="fd-update"></button><button id="fd-clear"></button><div id="fd-status"></div><div id="fd-note"></div>
      <input id="dl-url"><button id="dl-look"></button><button id="dl-page"></button><div id="dl-got"></div><div id="dl-list"></div><div id="dl-tools"></div><div id="dl-power"></div>
      <button id="dl-pick"></button><span id="dl-folder"></span><span id="dl-ver"></span><select id="dl-limit"><option value="0">0</option></select><select id="dl-game"><option value="slow">slow</option></select>
      <select id="dl-after"><option value="">Nothing</option></select><button id="dl-all"></button><button id="dl-update"></button></div>`;
    let dlPauseCalls = 0; const dlPauseD = deferred();
    const integrityCalls = [];
    const dlState = { folder: "C:\\DL", limit: 0, limits: [0, 5], game: "slow", after: "", ffmpeg: true, deno: true, ytdlp: true, js: true, held: false, helper: { busy: false }, power: null,
      jobs: [{ id: "j1", title: "Video.mp4", kind: "video", fmt: "mp4", state: "running", pct: 20, size: 1000, speed: 100, eta: 8, folder: "C:\\DL" }] };
    const cDl = {
      document: dDl, window: null, tab: "downloads",
      $: (s, e = dDl) => e.querySelector(s), $$: (s, e = dDl) => [...e.querySelectorAll(s)],
      esc: escFn, icon: () => "", setVal: (e, v) => { if (e.dataset.v !== v) { e.dataset.v = v; e.innerHTML = v; } },
      fmtB: b => `${b} B`, secs: s => `${s}s`, pagePoll: (_v, _d, read, paint) => async () => { const v = await read(); paint(v); },
      toast() {}, busy: busyFn(dDl), goTab() {}, setTimeout: () => 0, clearTimeout() {}, CSS: { escape: String },
      call: async (fn, ...args) => {
        if (fn === "dl_state") return JSON.parse(JSON.stringify(dlState));
        if (fn === "dl_pause") { dlPauseCalls++; return dlPauseD.promise; }
        if (fn === "dl_check") { integrityCalls.push(args); return { ok: true, said: "The file matches." }; }
        return "";
      },
    };
    cDl.window = cDl; vm.createContext(cDl); vm.runInContext(readWeb("find.js"), cDl);
    const app = readWeb("app.js");
    vm.runInContext(app.slice(app.indexOf("function mountModal("), app.indexOf("function seg(")), cDl);
    const { loadDl } = vm.runInContext("({loadDl})", cDl);
    await loadDl();
    dDl.querySelector('#dl-list [data-dl-pause="j1"]').click();
    assert.equal(dlPauseCalls, 1);
    dlState.jobs[0].pct = 45;
    await loadDl();
    const redrawnDlPause = dDl.querySelector('#dl-list [data-dl-pause="j1"]');
    assert.equal(redrawnDlPause.disabled, true, "redrawn #dl-list Pause button must stay disabled while dl_pause is in flight");
    dlPauseD.resolve("");
    await flush();

    const checkButton = () => dDl.querySelector('#dl-list [data-dl-sum="j1"]');
    assert.equal(checkButton(), null);
    Object.assign(dlState.jobs[0], { state: "done", file: "C:\\DL\\Video.mp4", pct: 100 });
    await loadDl();
    checkButton().focus();
    checkButton().click();
    const checksum = dDl.querySelector(".modal-bg textarea");
    assert.equal(dDl.activeElement, checksum);
    assert.match(checksum.closest("label").textContent, /Checksum or checksum list/);
    checksum.dispatchEvent({ type: "keydown", key: "Enter" });
    assert.equal(integrityCalls.length, 0, "Enter in the textarea keeps the dialog open");
    const list = `${"0".repeat(64)}  Other.mp4\n${"a".repeat(64)} *Video.mp4`;
    checksum.value = list;
    dDl.querySelector(".modal-bg [data-ok]").click();
    await flush();
    assert.deepEqual(integrityCalls, [["j1", list]]);
    assert.equal(dDl.querySelector(".modal-bg textarea"), null);
    assert.equal(dDl.querySelector(".modal-bg h3").textContent, "Checksum matches");
    dDl.querySelector(".modal-bg [data-ok]").click();
    await flush();
    assert.equal(dDl.activeElement, checkButton());
    checkButton().click();
    const reopened = dDl.querySelector(".modal-bg textarea");
    assert.equal(reopened.value, "");
    reopened.dispatchEvent({ type: "keydown", key: "Escape" });
    await flush();
    assert.equal(dDl.querySelector(".modal-bg"), null);
    assert.equal(integrityCalls.length, 1);
    const unicodeList = Array.from({length:650}, (_, i) =>
      "0".repeat(64) + "  " + i + "-" + "😀".repeat(16) + ".zip").concat(list).join("\n");
    assert(unicodeList.length > 65536 && [...unicodeList].length < 65536);
    for (const length of [65536, 65537]) {
      checkButton().click();
      const value = unicodeList + "\n".repeat(length - [...unicodeList].length);
      dDl.querySelector(".modal-bg textarea").value = value;
      dDl.querySelector(".modal-bg [data-ok]").click();
      await flush();
      assert.equal(dDl.querySelector(".modal-bg h3").textContent, length===65536 ? "Checksum matches" : "Not confirmed");
      assert.equal(integrityCalls.length, 2);
      dDl.querySelector(".modal-bg [data-ok]").click();
      await flush();
    }
  });

  // P08: Failed switches/toggles stay stuck & Network during games out-of-order race
  await test("P08", "Failed switches revert on error/rejection (browser, commands, boxes, find, shots, rec, ram_keep, net_set, vibrance) and net_set avoids out-of-order clobber", async () => {
    // 8a. browser.js #bl-on
    const dBl = new FakeDoc();
    dBl.body.innerHTML = `<input type="checkbox" id="bl-on"><div id="bl-body"></div>`;
    let blFail = true;
    const cBl = {
      document: dBl, window: null, $: (s, e = dBl) => e.querySelector(s), $$: (s, e = dBl) => [...e.querySelectorAll(s)],
      esc: escFn, ago: () => "now", toast() {},
      call: async fn => fn === "browser_state" ? { wanted: false, on: false, seen: {}, error: "" } : (blFail ? Promise.reject(new Error("fail")) : ""),
    };
    cBl.window = cBl; vm.createContext(cBl); vm.runInContext(readWeb("browser.js"), cBl);
    await cBl.loadBrowser();
    dBl.querySelector("#bl-on").checked = true;
    dBl.querySelector("#bl-on").dispatchEvent({ type: "change" });
    await flush(); await flush();
    assert.equal(dBl.querySelector("#bl-on").checked, false, "browser.js #bl-on must revert when browser_set rejects");

    // 8b. commands.js #cli-on
    const dCli = new FakeDoc();
    dCli.body.innerHTML = `<input type="checkbox" id="cli-on"><div id="cli-body"></div>`;
    const cCli = {
      document: dCli, window: null, tab: "settings", $: (s, e = dCli) => e.querySelector(s), $$: (s, e = dCli) => [...e.querySelectorAll(s)],
      esc: escFn, ago: () => "now", toast() {}, modal: async () => null, loadTidy() {},
      call: async fn => fn === "cli_state" ? { wanted: false, on: false, recent: [], error: "" } : Promise.reject(new Error("fail")),
    };
    cCli.window = cCli; vm.createContext(cCli); vm.runInContext(readWeb("commands.js"), cCli);
    await cCli.loadCli();
    dCli.querySelector("#cli-on").checked = true;
    dCli.querySelector("#cli-on").dispatchEvent({ type: "change" });
    await flush(); await flush();
    assert.equal(dCli.querySelector("#cli-on").checked, false, "commands.js #cli-on must revert when cli_set rejects");

    // 8c. boxes.js #bx-on
    const dBx = new FakeDoc();
    dBx.body.innerHTML = `<input type="checkbox" id="bx-on"><span id="bx-sub"></span><div id="bx-body"></div>`;
    const cBx = {
      document: dBx, window: null, $: (s, e = dBx) => e.querySelector(s), $$: (s, e = dBx) => [...e.querySelectorAll(s)],
      esc: escFn, toast() {}, modal: async () => null, busy: busyFn(dBx),
      call: async fn => fn === "boxes" ? { on: false, paused: false, error: "", list: [{ id: "1", title: "Notes", kind: "note" }] } : Promise.reject(new Error("fail")),
    };
    cBx.window = cBx; vm.createContext(cBx); vm.runInContext(readWeb("boxes.js"), cBx);
    await cBx.loadBoxes();
    dBx.querySelector("#bx-on").checked = true;
    dBx.querySelector("#bx-on").dispatchEvent({ type: "change" });
    await flush(); await flush();
    assert.equal(dBx.querySelector("#bx-on").checked, false, "boxes.js #bx-on must revert when boxes_on rejects");

    // 8d. shots.js #sh-copy & #rec-sound
    const dSh = new FakeDoc();
    dSh.body.innerHTML = `<div id="sh-go"></div><input type="checkbox" id="sh-copy"><input type="checkbox" id="sh-open"><div id="sh-off"></div><div id="sh-list"></div>
      <button id="sh-folder"></button><button id="rec-folder"></button>
      <div id="rec-need"></div><div id="rec-main"></div><button id="rec-get"></button><div id="rec-why"></div>
      <div id="rec-go"></div><div id="rec-now"></div><span id="rec-time"></span><button id="rec-stop"></button>
      <div id="rec-kind"></div><div id="rec-fps"></div><input type="checkbox" id="rec-sound"><input type="checkbox" id="rec-mic">
      <div id="rec-gif"></div><div id="rec-list"></div>
      <div id="film-view"></div><button id="film-open"></button><div id="film-name"></div><button id="film-all"></button>
      <div id="film-said"></div><input id="film-at"><span id="film-t"></span><img id="film-pic"><button id="film-save"></button>`;
    const cSh = {
      document: dSh, window: null, tab: "shots", $: (s, e = dSh) => e.querySelector(s), $$: (s, e = dSh) => [...e.querySelectorAll(s)],
      esc: escFn, icon: () => "", setVal: (e, v) => { e.innerHTML = v; }, seg() {},
      pagePoll: (_v, _d, read, paint) => async () => { const v = await read(); paint(v); },
      toast() {}, popMenu() {}, mountModal: () => () => {}, busy: busyFn(dSh),
      call: async fn => {
        if (fn === "shots_state") return { options: { copy: true, open: false }, busy: false, recent: [] };
        if (fn === "rec_state") return { ready: true, state: "", secs: 0, helper: {}, options: { kind: "mp4", fps: 60, sound: true, mic: false } };
        if (fn === "film_state") return { name: "", busy: false, saved: [] };
        return Promise.reject(new Error("fail"));
      },
    };
    cSh.window = cSh; vm.createContext(cSh); vm.runInContext(readWeb("shots.js"), cSh);
    const { loadRec } = vm.runInContext("({loadRec})", cSh);
    await cSh.loadShots(); await loadRec();
    dSh.querySelector("#sh-copy").checked = false;
    dSh.querySelector("#sh-copy").dispatchEvent({ type: "change" });
    dSh.querySelector("#rec-sound").checked = false;
    dSh.querySelector("#rec-sound").dispatchEvent({ type: "change" });
    await flush(); await flush();
    assert.equal(dSh.querySelector("#sh-copy").checked, true, "shots.js #sh-copy must revert when shots_option rejects");
    assert.equal(dSh.querySelector("#rec-sound").checked, true, "shots.js #rec-sound must revert when rec_option rejects");

    // 8d2. find.js #fd-pics reverts when find_pictures rejects
    const dFp = new FakeDoc();
    dFp.body.innerHTML = `<input id="fd-q"><div id="fd-list"></div><div id="fd-roots"></div><button id="fd-add"></button><input type="checkbox" id="fd-pics"><button id="fd-update"></button><button id="fd-clear"></button><span id="fd-sub"></span><span id="fd-now"></span><span id="fd-size"></span>
      <input id="dl-url"><button id="dl-look"></button><button id="dl-page"></button><div id="dl-got"></div><div id="dl-list"></div><div id="dl-tools"></div><div id="dl-power"></div>
      <button id="dl-pick"></button><span id="dl-folder"></span><span id="dl-ver"></span><select id="dl-limit"></select><select id="dl-game"></select><select id="dl-after"></select><button id="dl-all"></button><button id="dl-update"></button>`;
    const cFp = {
      document: dFp, window: null, tab: "search", $: (s, e = dFp) => e.querySelector(s), $$: (s, e = dFp) => [...e.querySelectorAll(s)],
      esc: escFn, icon: () => "", setVal: (e, v) => { e.innerHTML = v; }, fmtB: () => "", ago: () => "now",
      pagePoll: (_v, _d, read, paint) => async () => { const v = await read(); paint(v); },
      toast() {}, modal: async () => null, busy: busyFn(dFp), goTab() {}, setTimeout: () => 0, clearTimeout() {},
      call: async fn => fn === "find_state" ? { pictures: false, roots: [], suggested: [], files: 0, read: 0, bytes: 0, running: false } : Promise.reject(new Error("fail")),
    };
    cFp.window = cFp; vm.createContext(cFp); vm.runInContext(readWeb("find.js"), cFp);
    await vm.runInContext("findPoll()", cFp);
    dFp.querySelector("#fd-pics").checked = true;
    dFp.querySelector("#fd-pics").dispatchEvent({ type: "change" });
    await flush(); await flush();
    assert.equal(dFp.querySelector("#fd-pics").checked, false, "find.js #fd-pics must revert when find_pictures rejects");

    // 8e. app.js Keep RAM free (#rk-on) reverts when ram_keep_set returns error string, and [data-net] avoids out-of-order clobber
    const { ctx: aCtx, doc: aDoc } = buildAppCtx();
    const appSrc = readWeb("app.js");
    const net1 = deferred(), net2 = deferred();
    let netCalls = 0;
    vm.runInContext(`let vibRevision = 0, netRev = 0, ramRev = 0, V = null;
      const $ = (s, e = document) => e.querySelector(s), $$ = (s, e = document) => [...e.querySelectorAll(s)];
      const esc = ${escFn.toString()}, icon = () => "", seg = () => {}, toast = () => {};
      let VIB_MODES = [];`, aCtx);
    aCtx.call = async (fn, ...args) => {
      if (fn === "ram_keep") return { on: false, pct: 10, skip: [] };
      if (fn === "ram_keep_set") return "Invalid setting.";
      if (fn === "net") return { modes: { Gaming: false, Streaming: false }, mbps: 5, pause: [], cap: [], admin: true };
      if (fn === "net_set") { netCalls++; return netCalls === 1 ? net1.promise : net2.promise; }
      if (fn === "vib") return { enabled: true, nvidia: false, backend: "NVIDIA", desktop: 50, desktop_mode: "keep", screens: "all", fullscreen_only: false, displays: [], apps: [] };
      if (fn === "vib_edit") return { error: "Driver busy" };
      return {};
    };
    const vibSlice = appSrc.slice(appSrc.indexOf("async function updateVib"), appSrc.indexOf("let VIB_MODES"));
    const netRamSlice = appSrc.slice(appSrc.indexOf("async function loadNet"), appSrc.indexOf("async function loadStartup"));
    const netWireSlice = appSrc.slice(appSrc.indexOf("// network\n"), appSrc.indexOf("// startup apps\n"));
    vm.runInContext(vibSlice + "\n" + netRamSlice + "\n" + netWireSlice, aCtx);

    await aCtx.loadRam();
    aDoc.querySelector("#rk-on").checked = true;
    aDoc.querySelector("#rk-on").dispatchEvent({ type: "change" });
    await flush(); await flush();
    assert.equal(aDoc.querySelector("#rk-on").checked, false, "Keep RAM free #rk-on must revert when ram_keep_set returns an error");

    await aCtx.updateVib("vib");
    aDoc.querySelector("#vib-on").checked = false;
    await aCtx.updateVib("vib_edit", false);
    assert.equal(aDoc.querySelector("#vib-on").checked, true, "Vibrance #vib-on must revert when vib_edit returns { error }");

    // Out-of-order net_set race: toggle ON (slow #1) then OFF (fast #2)
    await aCtx.loadNet();
    const gBox = aDoc.querySelector('[data-net="Gaming"]');
    gBox.checked = true; gBox.dispatchEvent({ type: "change" });
    gBox.checked = false; gBox.dispatchEvent({ type: "change" });
    net2.resolve({ modes: { Gaming: false, Streaming: false }, mbps: 5, pause: [], cap: [], admin: true });
    await flush();
    assert.equal(gBox.checked, false);
    net1.resolve({ modes: { Gaming: true, Streaming: false }, mbps: 5, pause: [], cap: [], admin: true });
    await flush();
    assert.equal(gBox.checked, false, "late stale net_set response must not overwrite newer toggle");
  });

  // P09: Keyboard focus lost on #dl-after blur, #dl-got redraw, Quick controls run(), controls_v2 once(), and Home 1.7s pick(false)
  await test("P09", "Keyboard focus is preserved on #dl-after, #dl-got, wireQuick run(), controls_v2 once(), and Home delayed pick(false) does not steal focus off-tab", async () => {
    // 9a. find.js #dl-after must not call blur() and #dl-got change preserves focus
    const dF = new FakeDoc();
    dF.body.innerHTML = `<input id="fd-q"><div id="fd-list"></div><div id="fd-roots"></div><button id="fd-add"></button><input type="checkbox" id="fd-pics"><button id="fd-update"></button><button id="fd-clear"></button><div id="fd-status"></div><div id="fd-note"></div>
      <input id="dl-url"><button id="dl-look"></button><button id="dl-page"></button><div id="dl-got"></div><div id="dl-list"></div><div id="dl-tools"></div><div id="dl-power"></div>
      <button id="dl-pick"></button><span id="dl-folder"></span><select id="dl-limit"><option value="0">0</option></select><select id="dl-game"><option value="slow">slow</option></select>
      <select id="dl-after"><option value="">Nothing</option><option value="sleep">Sleep</option></select><button id="dl-all"></button><button id="dl-update"></button>`;
    const cF = {
      document: dF, window: null, tab: "downloads",
      $: (s, e = dF) => e.querySelector(s), $$: (s, e = dF) => [...e.querySelectorAll(s)],
      esc: escFn, icon: () => "", setVal: (e, v) => { if (e.dataset.v !== v) { e.dataset.v = v; e.innerHTML = v; } },
      fmtB: () => "1 MB", pagePoll: () => () => {}, toast() {}, modal: async () => null, busy: busyFn(dF), goTab() {},
      setTimeout: () => 0, clearTimeout() {},
      call: async fn => fn === "dl_after" ? true : {},
    };
    cF.window = cF; vm.createContext(cF); vm.runInContext(readWeb("find.js"), cF);
    const after = dF.querySelector("#dl-after");
    after.focus();
    after.value = "sleep";
    after.dispatchEvent({ type: "change" });
    await flush();
    assert.equal(dF.activeElement, after, "changing #dl-after must not blur keyboard focus to document.body");

    // 9b. controls_v2.js once() restores focus after re-enabling button
    const dV2 = new FakeDoc();
    dV2.body.innerHTML = `<button id="hw-refresh">Refresh</button><div id="hw-charge-status"></div>`;
    const cV2 = {
      document: dV2, window: null,
      pywebview: { api: { hardware_summary: async () => ({ charge: { supported: false }, keyboard_light: {}, gpu_switch: {}, fan: {}, gpu_fan: {} }) } },
      addEventListener() {}, setTimeout: () => 0, clearTimeout() {},
    };
    cV2.window = cV2; vm.createContext(cV2);
    vm.runInContext(readWeb("controls_v2.js"), cV2);
    const hwBtn = dV2.querySelector("#hw-refresh");
    hwBtn.focus();
    assert.equal(dV2.activeElement, hwBtn);
    hwBtn.click();
    await flush(); await flush();
    assert.equal(dV2.activeElement, hwBtn, "controls_v2 once() must restore focus to button after re-enabling");

    // 9c. Home.turn() 1.7s pick(false) timeout must not steal focus when user left overview tab
    const { ctx: hCtx, doc: hDoc, timers: hTimers } = buildAppCtx({
      activate: async () => "Gaming",
      home_controls: async () => ({ dnd: { supported: false }, volume: 50, mute: false, vib: null }),
    });
    const appSrc = readWeb("app.js");
    vm.runInContext(appSrc.slice(0, appSrc.indexOf("// ---------- sparklines ----------")) + `api = window.pywebview.api; S = { modes: [{ name: "Gaming", icon: "gamepad", auto: false }], armed: null, live: false, running: true }; const Dashboard = { order: x => x }; function renderTiles() {} function renderNow() {}`, hCtx);
    vm.runInContext(readWeb("look.js"), hCtx);
    vm.runInContext(readWeb("home.js"), hCtx);
    hCtx.Home.render();
    hCtx.Home.pick(true);
    await hCtx.Home.turn();
    // User navigates to Settings and focuses a control there before 1.7s expires
    vm.runInContext('tab = "settings"', hCtx);
    const otherBtn = hDoc.querySelector("#look-open");
    otherBtn.focus();
    hTimers.advance(2000);
    assert.equal(hDoc.activeElement, otherBtn, "Home delayed pick(false) must not steal focus after user left Home");
  });

  // P10: Native <dialog> focus restoration on close & wireQuick run() double-click + focus preservation
  await test("P10", "Closing #quick, #inspector, or #ai-dialog restores focus to opener, and wireQuick run() blocks double-click and restores focus", async () => {
    const { ctx, doc } = buildAppCtx({
      dashboard_status: async () => ({ wifi: "on", bluetooth: "on", link: "Connected" }),
      keep_awake: async () => ({ active: false }),
      playback: async () => ({ available: false }),
      display_controls: async () => [],
      wifi_profiles: async () => [],
      bluetooth_devices: async () => [],
      battery_saver: async () => ({ battery: false }),
      audio_devices: async () => ({ playback: [], recording: [] }),
      tray_autohide: async () => false,
      quick_open: async () => {},
      mode_summary: async () => ({ Mode: "Gaming" }),
    });
    let quickOpenCalls = 0;
    const qoD = deferred();
    ctx.pywebview.api.quick_open = () => { quickOpenCalls++; return qoD.promise; };
    const appSrc = readWeb("app.js");
    vm.runInContext(readWeb("dashboard.js"), ctx);
    vm.runInContext(appSrc.slice(0, appSrc.indexOf("// ---------- sparklines ----------")) + `api = window.pywebview.api; S = { modes: [{ name: "Gaming", icon: "gamepad" }], armed: null, kpi: { cpu: 10, ram: 20 } }; picked = "Gaming"; const ControlsV2 = { loadNativeTray() {} };`, ctx);
    doc.body.insertAdjacentElement("beforeend", Object.assign(doc.createElement("div"), {
      innerHTML: `<button id="dash-wifi"><small></small></button><button id="dash-bluetooth"><small></small></button><button id="dash-audio"><small></small></button><button id="quick-button"></button>`
    }));
    const wireQuickSrc = appSrc.slice(appSrc.indexOf("function wireQuick()"), appSrc.indexOf("wireQuick();"));
    vm.runInContext(wireQuickSrc + "\nwireQuick(); Dashboard.init();", ctx);

    // 10a. #inspector focus restoration
    const kCpu = doc.querySelector("#k-cpu");
    kCpu.focus();
    kCpu.click();
    assert.equal(doc.querySelector("#inspector").open, true);
    doc.querySelector("#inspector-close").click();
    assert.equal(doc.activeElement, kCpu, "closing #inspector must restore focus to opener (#k-cpu)");

    // 10b. #quick focus restoration & run() focus + double-click guard
    const dashWifi = doc.querySelector("#dash-wifi");
    dashWifi.focus();
    dashWifi.click();
    assert.equal(doc.querySelector("#quick").open, true);
    const sysBtn = doc.querySelector('#quick [data-system="vpn"]');
    sysBtn.focus();
    sysBtn.click();
    sysBtn.onclick?.(); // simulated rapid second invocation while busy
    assert.equal(quickOpenCalls, 1, "wireQuick run() must guard against double-invocation while disabled");
    qoD.resolve();
    await flush();
    assert.equal(doc.activeElement, sysBtn, "wireQuick run() must restore focus after re-enabling button");
    doc.querySelector("#q-close").click();
    assert.equal(doc.activeElement, dashWifi, "closing #quick must restore focus to opener (#dash-wifi)");
  });

  // P11: look.js askPlace double-click & readWeather race; winapps.js [data-wa-un] double-click
  await test("P11", "look.js prevents duplicate weather modals and stale readWeather clobber; winapps.js guards [data-wa-un] double-click", async () => {
    const slowWeather = deferred(), modalD = deferred();
    let modalCount = 0;
    const { ctx, doc } = buildAppCtx({
      weather: q => q ? Promise.resolve({ place: "Tokyo", temp: 20, kind: "clear", words: "Clear" }) : slowWeather.promise,
    }, { storage: { "lanes-ui-look": JSON.stringify({ mood: "Live weather", clock: true }) } });
    const appSrc = readWeb("app.js");
    vm.runInContext(appSrc.slice(0, appSrc.indexOf("// ---------- sparklines ----------")) + `api = window.pywebview.api;`, ctx);
    ctx.modal = () => { modalCount++; return modalD.promise; };
    vm.runInContext(readWeb("look.js"), ctx);
    ctx.Look.apply();
    ctx.Look.open(true);
    ctx.dispatchEvent({ type: "pywebviewready" }); // starts slow readWeather()
    const placeBtn = doc.querySelector("#look [data-place]");
    placeBtn.click();
    placeBtn.click(); // double-click while modal is open
    assert.equal(modalCount, 1, "double-clicking Choose a town must not stack two modals");
    modalD.resolve(["Tokyo"]);
    await flush(); await flush();
    assert.match(doc.querySelector("#look-weather").textContent, /Tokyo/);
    slowWeather.resolve({ place: "OldTown", temp: 5, kind: "rain", words: "Rain" });
    await flush();
    assert.match(doc.querySelector("#look-weather").textContent, /Tokyo/, "stale readWeather() must not overwrite town chosen in askPlace()");

    // winapps.js [data-wa-un] double-click
    const dWa = new FakeDoc();
    dWa.body.innerHTML = `<div id="wa-card"><span id="wa-sub"></span><button id="wa-safe"></button><div id="wa-body"></div><div id="wa-bar"></div></div>`;
    let unCalls = 0; const unD = deferred();
    const cWa = {
      document: dWa, window: null, $: (s, e = dWa) => e.querySelector(s), $$: (s, e = dWa) => [...e.querySelectorAll(s)],
      esc: escFn, ago: () => "now", toast() {}, modal: async () => true, busy: busyFn(dWa), loadInstalled() {},
      confirmUninstall: () => { unCalls++; return unD.promise; },
      call: async fn => fn === "win_apps" ? { admin: false, apps: [], removed: [], programs: [{ id: "p1", name: "TrialApp", what: "Bloat", advice: "safe" }] } : {},
    };
    cWa.window = cWa; vm.createContext(cWa); vm.runInContext(readWeb("winapps.js"), cWa);
    await cWa.loadWinApps();
    const unBtn = dWa.querySelector('[data-wa-un="p1"]');
    unBtn.click();
    unBtn.click();
    assert.equal(unCalls, 1, "double-clicking Uninstall on Windows preinstalled programs must not open two modals");
    unD.resolve();
  });

  // P12: Contrast >= 4.5:1 across Light, Dark, True black, all 10 Look themes & extreme custom colours
  await test("P12", "Status pills/chips, --accent on --soft-2, and .btn.primary:hover (--fill-2) keep >= 4.5:1 contrast across Light/Dark/True black and Look themes", async () => {
    const css = readWeb("style.css");
    const s2l = c => c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    const l2s = c => c <= 0.0031308 ? 12.92 * c : 1.055 * (Math.max(0, c) ** (1 / 2.4)) - 0.055;
    const hex = h => { h = h.replace("#", ""); if (h.length === 3) h = h.split("").map(x => x + x).join(""); return [0, 2, 4].map(i => parseInt(h.slice(i, i + 2), 16) / 255); };
    const parseRgb = s => s.startsWith("#") ? hex(s) : s.match(/\d+(?:\.\d+)?/g).slice(0, 3).map(x => +x / 255);
    const lum = ([r, g, b]) => 0.2126 * s2l(r) + 0.7152 * s2l(g) + 0.0722 * s2l(b);
    const cr = (a, b) => { const la = lum(a), lb = lum(b); return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05); };
    const mixSrgb = (a, b, p) => a.map((v, i) => v * p + b[i] * (1 - p));
    const rgbToOklab = ([r, g, b]) => {
      r = s2l(r); g = s2l(g); b = s2l(b);
      const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
      const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
      const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
      return [0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s, 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s, 0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s];
    };
    const oklabToRgb = ([L, a, b]) => {
      const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3;
      const m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3;
      const s = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3;
      return [Math.min(1, Math.max(0, l2s(4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s))),
        Math.min(1, Math.max(0, l2s(-1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s))),
        Math.min(1, Math.max(0, l2s(-0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s)))];
    };
    const mixOklab = (a, b, p) => { const o1 = rgbToOklab(a), o2 = rgbToOklab(b); return oklabToRgb(o1.map((v, i) => v * p + o2[i] * (1 - p))); };

    // Parse light/dark semantic tokens from style.css
    const lightBlock = css.match(/:root\s*\{([^}]+)\}/)[1];
    const darkBlock = css.match(/:root\[data-theme="dark"\]\s*\{([^}]+)\}/)[1];
    const tok = (blk, name) => hex(blk.match(new RegExp(`--${name}:\\s*(#[0-9a-f]{3,6})`, "i"))[1]);
    const lLive = tok(lightBlock, "live"), lUp = tok(lightBlock, "up"), lWarn = tok(lightBlock, "warn"), lDown = tok(lightBlock, "down");
    const dDown = tok(darkBlock, "down");
    assert(cr(lLive, mixSrgb(lLive, hex("#fff"), 0.12)) >= 4.5, `light .pill.on contrast too low: ${cr(lLive, mixSrgb(lLive, hex("#fff"), 0.12)).toFixed(2)}`);
    assert(cr(lUp, mixSrgb(lLive, hex("#fff"), 0.12)) >= 4.5, `light .chip.done contrast too low: ${cr(lUp, mixSrgb(lLive, hex("#fff"), 0.12)).toFixed(2)}`);
    assert(cr(lWarn, mixSrgb(lWarn, hex("#fff"), 0.14)) >= 4.5, `light .pill.warn contrast too low: ${cr(lWarn, mixSrgb(lWarn, hex("#fff"), 0.14)).toFixed(2)}`);
    assert(cr(lDown, mixSrgb(lDown, hex("#fff"), 0.14)) >= 4.5, `light .chip.bad contrast too low: ${cr(lDown, mixSrgb(lDown, hex("#fff"), 0.14)).toFixed(2)}`);
    assert(cr(dDown, mixSrgb(dDown, mixOklab(hex("#fff"), hex("#18191d"), 0.08), 0.14)) >= 4.5, `dark .chip.bad contrast too low`);

    // Check look.js runtime --accent and --fill-2 across Lanes, Ember, Mono, and custom #808080 / #00ffff
    for (const [mode, lookCfg] of [
      ["dark", { theme: "Lanes" }],
      ["dark", { theme: "Ember" }],
      ["light", { theme: "Ember" }],
      ["light", { own: "#808080" }],
      ["light", { own: "#00ffff" }],
    ]) {
      const { ctx, doc } = buildAppCtx({}, { storage: { "lanes-theme": mode, "lanes-ui-look": JSON.stringify(lookCfg) } });
      const appSrc = readWeb("app.js");
      vm.runInContext(appSrc.slice(0, appSrc.indexOf("// ---------- sparklines ----------")), ctx);
      vm.runInContext(readWeb("look.js"), ctx);
      ctx.Look.apply();
      const props = doc.documentElement.style._props;
      const a = hex(props["--a"]), accent = parseRgb(props["--accent"]), onA = hex(props["--on-a"]);
      const soft2 = mode === "dark" ? mixOklab(a, hex("#30333b"), 0.11) : mixOklab(a, hex("#e4e6eb"), 0.07);
      const card = mode === "dark" ? mixOklab(a, hex("#18191d"), 0.08) : hex("#ffffff");
      assert(cr(accent, soft2) >= 4.5, `${mode} ${JSON.stringify(lookCfg)} --accent on --soft-2 < 4.5 (${cr(accent, soft2).toFixed(2)})`);
      assert(cr(accent, mixSrgb(accent, card, 0.12)) >= 4.5, `${mode} ${JSON.stringify(lookCfg)} .pill.accent < 4.5`);
      const fill2Prop = props["--fill-2"] || "";
      const fill2 = fill2Prop.includes("#fff") ? mixOklab(a, hex("#fff"), 0.86)
        : fill2Prop.includes("#000") ? mixOklab(a, hex("#000"), 0.86)
        : (mode === "dark" ? mixOklab(a, hex("#fff"), 0.88) : mixOklab(a, hex("#000"), 0.86));
      assert(cr(onA, fill2) >= 4.5, `${mode} ${JSON.stringify(lookCfg)} .btn.primary:hover contrast < 4.5 (${cr(onA, fill2).toFixed(2)})`);
    }
  });

  // P13: Words on screen — accurate Hotkeys list, truthful Guide copy, no Logitech-only "HID++" jargon
  await test("P13", "Hotkeys table matches lanes_app.pyw HOTKEYS, Guide matches actual names/screenshot rule, and controls_v2 avoids brand-specific HID++ jargon", async () => {
    const html = readWeb("index.html");
    const appJs = readWeb("app.js");
    const cv2 = readWeb("controls_v2.js");
    const table = html.match(/<table id="shortcut-keys">([\s\S]*?)<\/table>/)[1];
    for (const k of ["G", "F", "O", "L", "M", "D", "V", "S"]) {
      assert.match(table, new RegExp(`<kbd>${k}</kbd>`), `Settings > Hotkeys must list Ctrl+Alt+${k} from lanes_app.pyw HOTKEYS`);
    }
    const guideBlock = appJs.match(/const GUIDE = \[([\s\S]*?)\];/)[1];
    assert.doesNotMatch(guideBlock, /Clean tab/, "Guide should use actual page name 'Clean up', not 'Clean tab'");
    assert.doesNotMatch(guideBlock, /Drivers and updates/, "Guide should use actual Settings section name 'Drivers', not 'Drivers and updates'");
    assert.match(guideBlock, /Ctrl\+Alt\+S[^"]*outside/i, "Guide must not claim Ctrl+Alt+S works inside a game (shots.py disables it during Gaming)");
    assert.doesNotMatch(cv2, /No HID\+\+ remappable/, "controls_v2.js should not expose Logitech-specific HID++ jargon to users");
  });

  // P14: Full API contract check across all web/*.js vs lanes_app.pyw & controls.py
  await test("P14", "Every api.<name> called by web/*.js exists in lanes_app.pyw or controls.py with matching arity", async () => {
    function parsePyMethods(src, className) {
      const lines = src.split(/\r?\n/);
      const methods = {};
      let inClass = false, inTriple = null;
      for (let i = 0; i < lines.length; i++) {
        let l = lines[i], s = l;
        if (inTriple) {
          const idx = s.indexOf(inTriple);
          if (idx >= 0) { s = s.slice(idx + 3); inTriple = null; }
          continue;
        }
        let pos = 0;
        while (pos < s.length) {
          const dq = s.indexOf('"""', pos), sq = s.indexOf("'''", pos);
          const nextQ = dq >= 0 && (sq < 0 || dq < sq) ? '"""' : sq >= 0 ? "'''" : null;
          const idx = nextQ ? s.indexOf(nextQ, pos) : -1;
          const hash = s.indexOf("#", pos);
          if (hash >= 0 && (idx < 0 || hash < idx)) break;
          if (!nextQ) break;
          const close = s.indexOf(nextQ, idx + 3);
          if (close >= 0) { pos = close + 3; } else { inTriple = nextQ; break; }
        }
        if (new RegExp(`^class ${className}\\b`).test(l)) { inClass = true; continue; }
        if (inClass && /^\S/.test(l) && l.trim() && !l.startsWith("#")) { inClass = false; }
        if (!inClass) continue;
        // A default argument may itself contain parentheses, e.g. retained=().
        const m = l.match(/^    def ([a-zA-Z0-9_]+)\((.*?)\):/);
        if (m && !m[1].startsWith("_")) {
          const raw = m[2].split(",").map(x => x.trim()).filter(Boolean).slice(1);
          let min = 0, max = 0, varargs = false;
          for (const p of raw) {
            if (p.startsWith("*")) { varargs = true; continue; }
            if (p.includes("=")) max++; else { min++; max++; }
          }
          methods[m[1]] = { min, max: varargs ? 99 : max };
        }
      }
      return methods;
    }
    const methods = {
      ...parsePyMethods(fs.readFileSync(path.join(ROOT, "controls.py"), "utf8"), "Controls"),
      ...parsePyMethods(fs.readFileSync(path.join(ROOT, "lanes_app.pyw"), "utf8"), "Api"),
    };
    const seen = new Set();
    for (const file of fs.readdirSync(WEB).filter(f => f.endsWith(".js"))) {
      const src = readWeb(file);
      for (const m of src.matchAll(/\bapi\.([a-zA-Z_][a-zA-Z0-9_]*)\s*\(/g)) {
        if (m[1] !== "log_error" && !["then", "catch", "finally"].includes(m[1])) {
          seen.add(m[1]);
          assert.ok(methods[m[1]], `${file} calls missing api.${m[1]}`);
        }
      }
      for (const m of src.matchAll(/\b(?:call|apiCall)\(\s*"([a-zA-Z0-9_]+)"(?!\s*\+)/g)) {
        seen.add(m[1]);
        assert.ok(methods[m[1]], `${file} calls missing call("${m[1]}")`);
      }
      for (const dyn of ["set_boot", "set_focus", "torrents_pause", "torrents_resume", "torrents_finish", "torrents_show"]) {
        seen.add(dyn);
        assert.ok(methods[dyn], `missing dynamic API method ${dyn}`);
      }
    }
    assert(seen.size >= 250, `expected >250 checked API names, got ${seen.size}`);
  });

  const failed = results.filter(r => !r.ok);
  console.log(`\n${results.length - failed.length}/${results.length} passed`);
  if (failed.length) process.exitCode = 1;
})();
