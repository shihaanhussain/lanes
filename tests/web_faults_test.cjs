"use strict";
/* Reproducible Node tests with stand-ins for real faults in web/*.html, web/*.css, web/*.js.
   Usage: node tests/web_faults_test.cjs */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const WEB = path.join(ROOT, "web");
const readWeb = name => fs.readFileSync(path.join(WEB, name), "utf8");

// --- Minimal stand-in DOM for executing real web scripts in Node ---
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
  while ((m = re.exec(str))) {
    attrs[m[1].toLowerCase()] = m[2] ?? m[3] ?? m[4] ?? "";
  }
  return attrs;
}

const VOID_TAGS = new Set(["input", "img", "br", "hr", "meta", "link", "path", "rect", "circle", "line", "polyline", "use"]);

class FakeEl {
  constructor(tag, doc) {
    this.tagName = tag.toUpperCase();
    this.ownerDocument = doc;
    this.parentNode = null;
    this.children = [];
    this._attrs = {};
    this._text = "";
    this._innerHTML = "";
    this._listeners = {};
    this.classList = new FakeClassList(this);
    this.style = {
      _props: {},
      setProperty(k, v) { this._props[k] = String(v); },
      getPropertyValue(k) { return this._props[k] || ""; },
    };
    this.dataset = new Proxy({}, {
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
    });
    this.disabled = false;
    this.checked = false;
    this.hidden = false;
    this.open = false;
    this.inert = false;
    this.value = "";
    this.scrollTop = 0;
    this.scrollLeft = 0;
    this.scrollWidth = 100;
    this.clientWidth = 800;
    this.clientHeight = 600;
    this.offsetWidth = 80;
    this.offsetHeight = 30;
    this.offsetLeft = 0;
    this.offsetTop = 0;
    this.options = [];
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
  focus() { if (this.isConnected && !this.disabled) this.ownerDocument.activeElement = this; }
  blur() { if (this.ownerDocument.activeElement === this) this.ownerDocument.activeElement = this.ownerDocument.body; }
  scrollIntoView() {}
  scrollTo() {}
  getBoundingClientRect() { return { left: 10, top: 10, right: 100, bottom: 40, width: 90, height: 30 }; }
  getClientRects() { return this.hidden ? [] : [this.getBoundingClientRect()]; }
  showModal() { this.open = true; }
  close() { this.open = false; this.onclose?.(); this.dispatchEvent({ type: "close" }); }
  add(opt) { this.options.push(opt); this.children.push(opt); }
  insertAdjacentElement(pos, el) { if (pos === "afterbegin") this.prepend(el); else this.append(el); return el; }
  addEventListener(type, fn) { (this._listeners[type] ??= []).push(fn); }
  removeEventListener(type, fn) { const l = this._listeners[type]; if (l) { const i = l.indexOf(fn); if (i >= 0) l.splice(i, 1); } }
  dispatchEvent(ev) {
    ev.target ??= this;
    ev.preventDefault ??= () => { ev.defaultPrevented = true; };
    ev.stopPropagation ??= () => { ev._stopped = true; };
    let cur = this;
    while (cur) {
      ev.currentTarget = cur;
      if (ev.type === "click" && cur.onclick) cur.onclick(ev);
      if (ev.type === "keydown" && cur.onkeydown) cur.onkeydown(ev);
      if (ev.type === "change" && cur.onchange) cur.onchange(ev);
      if (ev.type === "input" && cur.oninput) cur.oninput(ev);
      if (ev.type === "submit" && cur.onsubmit) cur.onsubmit(ev);
      for (const fn of [...(cur._listeners[ev.type] || [])]) fn(ev);
      if (ev._stopped) break;
      cur = cur.parentNode;
    }
    if (!ev._stopped && ev.type === "keydown") {
      for (const fn of [...(this.ownerDocument._listeners[ev.type] || [])]) fn(ev);
    }
  }
  click() { if (!this.disabled) this.dispatchEvent({ type: "click" }); }
  matches(sel) {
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
    else if (p === ":focus") { if (el.ownerDocument.activeElement !== el) return false; }
    else if (p.startsWith(":")) { /* ignore other pseudos */ }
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
  const re = /<!--[\s\S]*?-->|<\/([a-zA-Z0-9_-]+)\s*>|<([a-zA-Z0-9_-]+)((?:\s+[^>"'=]+(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s"'=<>`]+))?)*)\s*(\/?)>|([^<]+)/g;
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
  addEventListener(t, fn) { (this._listeners[t] ??= []).push(fn); }
  removeEventListener(t, fn) { const l = this._listeners[t]; if (l) { const i = l.indexOf(fn); if (i >= 0) l.splice(i, 1); } }
  dispatchEvent(ev) { for (const fn of [...(this._listeners[ev.type] || [])]) fn(ev); }
  hasFocus() { return !this.hidden; }
}

function makeTimers() {
  let nextId = 1;
  const active = new Map();
  return {
    active,
    setTimeout(fn, ms = 0, ...args) { const id = nextId++; active.set(id, { kind: "timeout", fn, ms, args }); return id; },
    clearTimeout(id) { active.delete(id); },
    setInterval(fn, ms = 0, ...args) { const id = nextId++; active.set(id, { kind: "interval", fn, ms, args }); return id; },
    clearInterval(id) { active.delete(id); },
    count(kind) { return [...active.values()].filter(t => !kind || t.kind === kind).length; },
    runAll(kind) {
      for (const [id, t] of [...active]) {
        if (kind && t.kind !== kind) continue;
        if (t.kind === "timeout") active.delete(id);
        t.fn(...t.args);
      }
    },
  };
}

function deferred() {
  let resolve, reject;
  const promise = new Promise((r, j) => { resolve = r; reject = j; });
  return { promise, resolve, reject };
}

const results = [];
async function test(id, name, fn) {
  try {
    await fn();
    results.push({ id, name, ok: true });
    console.log(`PASS [${id}] ${name}`);
  } catch (e) {
    results.push({ id, name, ok: false, err: e.message });
    console.log(`FAIL [${id}] ${name}\n     -> ${e.message}`);
  }
}

// --- Helper: extract exact CSS color math ---
const srgbToLin = c => { c /= 255; return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; };
const linToSrgb = c => { c = Math.max(0, Math.min(1, c)); return (c <= 0.0031308 ? 12.92 * c : 1.055 * (c ** (1 / 2.4)) - 0.055) * 255; };
const hexToRgb = h => { h = h.replace("#", ""); if (h.length === 3) h = h.split("").map(x => x + x).join(""); return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)]; };
const parseCssRgb = s => s.startsWith("#") ? hexToRgb(s) : s.match(/\d+(?:\.\d+)?/g).slice(0, 3).map(Number);
const lum = ([r, g, b]) => 0.2126 * srgbToLin(r) + 0.7152 * srgbToLin(g) + 0.0722 * srgbToLin(b);
const contrast = (c1, c2) => { const l1 = lum(c1), l2 = lum(c2); return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05); };
function rgbToOklab([r, g, b]) {
  const lr = srgbToLin(r), lg = srgbToLin(g), lb = srgbToLin(b);
  const l = Math.cbrt(0.4122214708 * lr + 0.5363325363 * lg + 0.0514459929 * lb);
  const m = Math.cbrt(0.2119034982 * lr + 0.6806995451 * lg + 0.1073969566 * lb);
  const s = Math.cbrt(0.0883024619 * lr + 0.2817188376 * lg + 0.6299787005 * lb);
  return [0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s, 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s, 0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s];
}
function oklabToRgb([L, a, b]) {
  const l_ = L + 0.3963377774 * a + 0.2158037573 * b, m_ = L - 0.1055613458 * a - 0.0638541728 * b, s_ = L - 0.0894841775 * a - 1.2914855480 * b;
  const l = l_ ** 3, m = m_ ** 3, s = s_ ** 3;
  return [linToSrgb(4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s), linToSrgb(-1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s), linToSrgb(-0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s)];
}
const mixOklab = (c1, p1, c2) => { const p = p1 / 100, o1 = rgbToOklab(c1), o2 = rgbToOklab(c2); return oklabToRgb([o1[0] * p + o2[0] * (1 - p), o1[1] * p + o2[1] * (1 - p), o1[2] * p + o2[2] * (1 - p)]); };
const mixSrgb = (c1, p1, c2) => { const p = p1 / 100; return [c1[0] * p + c2[0] * (1 - p), c1[1] * p + c2[1] * (1 - p), c1[2] * p + c2[2] * (1 - p)]; };

function loadLookSandbox({ theme = "light", look = {}, reducedMotion = false } = {}) {
  const doc = new FakeDoc();
  doc.body.innerHTML = `<div class="app"><canvas id="back"></canvas><canvas id="mood"></canvas><aside id="look"></aside><div id="h-clock"></div></div>`;
  const timers = makeTimers();
  const storage = new Map([["lanes-theme", theme], ["lanes-ui-look", JSON.stringify(look)]]);
  const apiCalls = [];
  const winListeners = {};
  const ctx = {
    window: null, document: doc,
    localStorage: { getItem: k => storage.get(k) ?? null, setItem: (k, v) => storage.set(k, String(v)), removeItem: k => storage.delete(k) },
    matchMedia: q => ({ matches: q.includes("reduced-motion") ? reducedMotion : q.includes("dark") ? theme === "dark" : false, addEventListener() {} }),
    $: (s, el = doc) => el.querySelector(s),
    $$: (s, el = doc) => el.querySelectorAll(s),
    esc: s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])),
    icon: id => `<svg class="i"><use href="#${id}"/></svg>`,
    setVal: (el, v) => { if (el.dataset.v !== v) { el.dataset.v = v; el.innerHTML = v; } },
    toast() {},
    call: async (fn, ...a) => { apiCalls.push([fn, a]); return null; },
    api: { weather: async () => { apiCalls.push(["weather", []]); return { place: "Test", temp: 20, words: "Clear", kind: "clear" }; } },
    modal: async () => null,
    S: null, NOW: null,
    navigator: { language: "en-US" },
    performance: { now: () => 0 },
    devicePixelRatio: 1,
    requestAnimationFrame: () => 1,
    addEventListener: (t, fn) => (winListeners[t] ??= []).push(fn),
    ...timers,
    URL: { createObjectURL: () => "", revokeObjectURL() {} },
    Image: class {},
  };
  ctx.window = ctx;
  const back = doc.getElementById("back"), mood = doc.getElementById("mood");
  back.getContext = mood.getContext = () => ({ setTransform() {}, clearRect() {}, fillRect() {}, beginPath() {}, moveTo() {}, lineTo() {}, fill() {}, stroke() {}, arc() {}, createLinearGradient: () => ({ addColorStop() {} }), createRadialGradient: () => ({ addColorStop() {} }) });
  back.offsetWidth = 0; mood.offsetWidth = 0;
  vm.runInNewContext(readWeb("look.js"), ctx, { filename: "look.js" });
  ctx.Look.apply();
  return { doc, timers, apiCalls, ctx, Look: ctx.Look, winListeners };
}

function runExpose(code, ctx, names, filename) {
  const suffix = names.length ? `\n;Object.assign(globalThis, { ${names.join(", ")} });` : "";
  vm.runInNewContext(code + suffix, ctx, filename ? { filename } : undefined);
}

async function runAll() {
  const indexHtml = readWeb("index.html");
  const onphoneHtml = readWeb("onphone.html");
  const styleCss = readWeb("style.css");
  const appJs = readWeb("app.js");
  const pollSlice = appJs.slice(appJs.indexOf("const pagePolls"), appJs.indexOf("function toast"));
  // The queue slice also registers the daily backup poll. Load the production helper.
  const jobsFixture = appJs.slice(appJs.indexOf("const $ ="), appJs.indexOf("// ---------- small UI"))
    + "\n" + pollSlice + "\n" + appJs.slice(appJs.indexOf("function rowsDiff"), appJs.indexOf("function renderSettings"))
    + "\nfunction setS(v){ S = v; }";

  // ========== 1. KEYBOARD-ONLY ACCESSIBILITY ==========
  await test("F01", "showHogs Processes sort headers are keyboard operable with aria-sort", async () => {
    const doc = new FakeDoc();
    doc.body.innerHTML = `<div class="app"></div><div id="toasts"></div>`;
    const timers = makeTimers();
    const slice = appJs.slice(appJs.indexOf("const $ ="), appJs.indexOf("// ---------- sparklines"))
      + "\n" + appJs.slice(appJs.indexOf("// ---------- Free CPU & GPU"), appJs.indexOf("// ---------- help:"));
    const ctx = {
      document: doc, window: null, localStorage: { getItem: () => "", setItem() {} },
      ResizeObserver: class { observe() {} }, addEventListener() {},
      plain: n => ({ name: n, what: "App" }), PLAIN_SVC: {},
      ...timers,
    };
    ctx.window = ctx;
    vm.runInNewContext(slice + "\nfunction setApi(v){ api = v; }", ctx);
    ctx.setApi({ procs: async () => [{ pid: 2, name: "b.exe", cpu: 1, ram: 100, can: "end" }, { pid: 1, name: "a.exe", cpu: 5, ram: 50, can: "end" }], perf: async () => ({ t: 1, cpu: 1, ram: 1, ram_total: 16, cores: [1], procs: 2, up: 100 }), app_icons: async () => ({}) });
    doc.body.append(Object.assign(doc.createElement("div"), { id: "v-memory", innerHTML: `<div class="stack"></div>` }));
    ctx.shellGo = () => ctx.loadHogs(); ctx.showHogs("procs");
    await new Promise(r => setImmediate(r));
    const th = doc.querySelector('th[data-sort="name"]');
    assert.ok(th, "name sort header exists");
    const focusable = th.tabIndex >= 0 || !!th.querySelector("button");
    assert.ok(focusable, "sort header must be keyboard focusable");
    assert.ok(th.hasAttribute("aria-sort"), "sort header must expose aria-sort");
    const target = th.querySelector("button") || th;
    target.focus();
    target.dispatchEvent({ type: "keydown", key: "Enter" });
    if (target.tagName === "BUTTON") target.click();
    assert.ok(th.classList.contains("sorted"), "pressing Enter on sort header sorts by name");
  });

  await test("F02", "Clean > Disk space folder list row can be entered by keyboard", async () => {
    const stSlice = appJs.slice(appJs.indexOf("const $ ="), appJs.indexOf("// ---------- sparklines"))
      + "\n" + appJs.slice(appJs.indexOf("// ---------- storage map"), appJs.indexOf("async function loadClean"));
    const doc = new FakeDoc();
    doc.body.innerHTML = `<div id="st-body"></div><div id="st-drives"></div><div id="st-sub"></div><button id="st-scan"></button><div id="toasts"></div>`;
    const called = [];
    const ctx = {
      document: doc, window: null, ResizeObserver: class { observe() {} }, addEventListener() {},
      fmtB: b => `${b} B`, base: p => p,
      ...makeTimers(),
    };
    ctx.window = ctx;
    runExpose(stSlice + "\nfunction setApi(v){ api = v; tab = 'clean'; }", ctx, ["ST"]);
    ctx.setApi({ storage_view: async (root, parts) => { called.push(parts); return { path: root + parts.join("\\"), parts, size: 100, files: 1, items: [], rest: { n: 0, size: 0 }, big: [], types: [] }; } });
    ctx.wireStorage(); ctx.wireStorageKeys();
    ctx.ST.root = "C:\\";
    ctx.ST.drives = [{ root: "C:\\", used: 100, total: 1000, free: 900, fs: "NTFS" }];
    ctx.ST.view = { path: "C:\\", parts: [], size: 100, files: 2, items: [{ name: "Games", dir: true, size: 80, kind: "apps" }], rest: { n: 0, size: 0 }, big: [], types: [] };
    ctx.renderStorage();
    const row = doc.querySelector(".st-row.in");
    const opener = row.querySelector('button[data-st-in], [data-st-in][tabindex="0"], .st-n[tabindex="0"]');
    assert.ok(opener, "folder row in Disk space list must have a keyboard-focusable control to enter it");
    opener.focus();
    opener.tagName === "BUTTON" ? opener.click() : opener.dispatchEvent({ type: "keydown", key: "Enter" });
    await new Promise(r => setImmediate(r));
    assert.deepEqual([...(called[0] || [])], ["Games"], "keyboard activation enters the folder");
  });

  await test("F03", "Keyboard context actions work on Mouse curves, Monitor looks, and Files selection", async () => {
    // Files: keyboard contextmenu (Shift+F10, clientX=0, clientY=0) on .fx-col keeps selection and opens item menu
    const doc = new FakeDoc();
    doc.body.innerHTML = `<div class="app"><div id="v-files"><div id="fx-tabs"></div><div id="fx-places"></div><div id="fx-cols"></div><div id="fx-hits" hidden></div><aside id="fx-view"></aside><div id="fx-foot"></div><input id="fx-q"></div></div>`;
    let openedItems = null;
    const ctx = {
      document: doc, window: null, S: {}, tab: "files",
      $: (s, el = doc) => el.querySelector(s), $$: (s, el = doc) => el.querySelectorAll(s),
      esc: s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])),
      icon: id => `<svg class="i"><use href="#${id}"/></svg>`,
      setVal: (el, v) => { if (el.dataset.v !== v) { el.dataset.v = v; el.innerHTML = v; } },
      fmtB: b => `${b} B`, pagePoll: () => () => {}, toast() {}, modal: async () => null,
      popMenu: (anchor, items) => { openedItems = { rect: anchor.getBoundingClientRect(), labels: items.map(x => x.label || x) }; },
      call: async () => ({}), api: {},
      IntersectionObserver: class { observe() {} unobserve() {} disconnect() {} },
      addEventListener() {}, ...makeTimers(),
    };
    ctx.window = ctx;
    runExpose(readWeb("files.js"), ctx, ["FX"], "files.js");
    ctx.FX.p = { home: "C:\\Users\\a", folders: [{ name: "Docs", path: "C:\\Docs" }], drives: [], tags: [{ name: "Work", colour: "blue" }] };
    ctx.FX.tabs = [["C:\\Docs"]];
    ctx.FX.cols = [{ path: "C:\\Docs", name: "Docs", items: [{ path: "C:\\Docs\\note.txt", name: "note.txt", kind: "doc", ext: "txt", size: 10, mtime: 1, dir: false, tags: [] }] }];
    ctx.FX.sel = ["C:\\Docs\\note.txt"];
    ctx.fxDraw();
    const col = doc.querySelector(".fx-col");
    col.focus();
    col.dispatchEvent({ type: "contextmenu", clientX: 0, clientY: 0 });
    assert.deepEqual(ctx.FX.sel, ["C:\\Docs\\note.txt"], "keyboard contextmenu on .fx-col must not clear selection");
    assert.ok(openedItems && openedItems.labels.includes("Rename"), "keyboard contextmenu must open file menu (not empty folder menu)");
    assert.ok(openedItems.rect.left > 0 || openedItems.rect.top > 0, "keyboard menu must anchor to element instead of (0,0)");
    // Mouse curves and Monitor looks: Delete key handler present
    assert.match(appJs, /#ra-curves"\)\.addEventListener\("keydown"/, "Mouse curves must support keyboard deletion");
    assert.match(appJs, /root\.addEventListener\("keydown"/, "Monitor custom looks must support keyboard removal");
  });

  await test("F04", "Mouse Draw curve points and speed pad are keyboard operable", async () => {
    assert.match(indexHtml, /id="ra-pad"[^>]*tabindex="0"/, "#ra-pad must be keyboard focusable");
    assert.match(appJs, /<circle[^>]*class="pt[^"]*"[^>]*tabindex="0"/, "Draw mode curve points must be keyboard focusable");
    assert.match(appJs, /svg\.addEventListener\("keydown"/, "#ra-plot must handle keyboard movement and deletion of points");
  });

  // ========== 2. FOCUS LOST AFTER REDRAW ==========
  await test("F05", "renderJobs preserves focus on Queue action button across 1s redraws", async () => {
    const doc = new FakeDoc();
    doc.body.innerHTML = `<table id="jobs"><tbody></tbody></table><div id="jobs-empty"></div>`;
    const ctx = { document: doc, window: null };
    ctx.window = ctx;
    vm.runInNewContext(jobsFixture, ctx);
    ctx.setS({ jobs: [{ id: "j1", state: "Running", kind: "app", ram: "1.0 GB", cmd: "a.exe", running: true, heavy: false }] });
    ctx.renderJobs();
    const btn = doc.querySelector('[data-job="pause"]');
    btn.focus();
    assert.equal(doc.activeElement, btn);
    ctx.setS({ jobs: [{ id: "j1", state: "Running", kind: "app", ram: "1.2 GB", cmd: "a.exe", running: true, heavy: false }] });
    ctx.renderJobs();
    assert.equal(doc.activeElement.dataset.job, "pause", "focus must remain on pause button after RAM redraw");
    assert.equal(doc.activeElement.closest("tr").dataset.id, "j1");
  });

  await test("F06", "renderNow preserves focus on #now chip across 4s network updates", async () => {
    const doc = new FakeDoc();
    doc.body.innerHTML = `<div class="app"><div id="now"></div><div id="h-note"></div></div>`;
    const slice = appJs.slice(appJs.indexOf("const $ ="), appJs.indexOf("// ---------- small UI"))
      + "\nconst setVal = (el, v) => { if (el.dataset.v !== v) { el.dataset.v = v; el.innerHTML = v; } };"
      + "\nconst rate = b => b + ' B/s'; const fmtB = b => b + ' B';"
      + "\nlet NOW = null, NET_RATE = [100, 50]; const Top = { numbers() { document.rates = NET_RATE; } };"
      + "\n" + appJs.slice(appJs.indexOf("function nextLine"), appJs.indexOf("async function loadNow"))
      + "\nfunction setState(s, n, r){ S = s; NOW = n; NET_RATE = r; }";
    const ctx = { document: doc, window: null };
    ctx.window = ctx;
    vm.runInNewContext(slice, ctx);
    ctx.setState({ armed: "Gaming", live: true, modes: [] }, { vib: { on: false }, up: 3600, loose: 3 }, [100, 50]);
    ctx.renderNow();
    assert.equal(doc.querySelector("#now").childElementCount, 0, "closed All tools does not build hidden chips");
    assert.match(doc.querySelector("#h-note").textContent, /3 loose files/);
    assert.deepEqual(doc.rates, [100, 50], "Home rates remain current");
    doc.querySelector(".app").classList.add("tools-on");
    ctx.renderNow();
    const chip = doc.querySelector('[data-now="mode"]');
    chip.focus();
    ctx.setState({ armed: "Gaming", live: true, modes: [] }, { vib: { on: false }, up: 3600 }, [250, 90]);
    ctx.renderNow();
    assert.equal(doc.activeElement.dataset.now, "mode", "focus must stay on Mode chip when network rate redraws #now");
    assert.match(doc.querySelector("#now").textContent, /250 B/);
    doc.querySelector(".app").classList.remove("tools-on");
    const before = doc.querySelector('[data-now="mode"]');
    ctx.setState({ armed: null }, { vib: { on: false }, up: 3600 }, [300, 90]);
    ctx.renderNow();
    assert.equal(doc.querySelector('[data-now="mode"]'), before);
    doc.querySelector(".app").classList.add("tools-on");
    ctx.renderNow();
    assert.match(doc.querySelector("#now").textContent, /No mode.*300 B/);
  });

  function downloadFixture() {
    const doc = new FakeDoc();
    doc.body.innerHTML = `<div id="v-search"><input id="fd-q"><div id="fd-list"></div><button id="fd-add"></button><div id="fd-roots"></div><input id="fd-pics"><button id="fd-update"></button><button id="fd-clear"></button><div id="fd-sub"></div><div id="fd-now"></div><div id="fd-size"></div></div>
      <div id="v-downloads"><input id="dl-url"><button id="dl-look"></button><button id="dl-page"></button><div id="dl-got"></div><span id="dl-folder"></span><button id="dl-pick"></button><div id="dl-tools"></div><span id="dl-ver"></span><button id="dl-update"></button><button id="dl-all"></button><select id="dl-limit"></select><select id="dl-game"></select><select id="dl-after"></select><div id="dl-power"></div><div id="dl-list"></div></div>`;
    const ctx = {
      document: doc, window: null, tab: "downloads",
      $: (s, el = doc) => el.querySelector(s), $$: (s, el = doc) => el.querySelectorAll(s),
      esc: s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])),
      icon: id => `<svg class="i"><use href="#${id}"/></svg>`,
      setVal: (el, v) => { if (el.dataset.v !== v) { el.dataset.v = v; el.innerHTML = v; } },
      fmtB: b => `${b} B`, ago: () => "now", pagePoll: () => () => {}, seg() {}, toast() {}, modal: async () => null, busy: async (b, fn) => fn(), call: async () => ({}),
      ...makeTimers(),
    };
    ctx.window = ctx;
    runExpose(readWeb("find.js"), ctx, ["DL"], "find.js");
    ctx.DL.s = { folder: "C:\\DL", helper: {}, ffmpeg: true, js: true, version: "1", limits: [0], limit: 0, game: "slow", after: "off", sleep: true, power: { what: "off", left: 50 }, jobs: [] };
    return { doc, ctx };
  }

  await test("F07a", "Instagram opens only on request and queues only the chosen video", async () => {
    const { doc, ctx } = downloadFixture();
    ctx.DL.s.formats = { video: ["mp4"] };
    const $ = selector => doc.querySelector(selector), url = "https://www.instagram.com/p/example/";
    const calls = [], failure = { instagram: true, error: "Play the video first.", canWatch: true };
    const videos = { instagram: true, watched: true, list: true, title: "Post", ref: url,
      items: [{ title: "One", url: "https://example.org/a" }, { title: "Two", url: "https://example.org/b" }] };
    ctx.call = async (...args) => {
      calls.push(args);
      return args[0] === "dl_probe" ? failure : args[0] === "dl_watch" ? videos : "";
    };
    $("#dl-url").value = url;
    await ctx.dlLook();
    assert.deepEqual(calls, [["dl_probe", url]]);
    assert.equal($("#dl-watch").textContent, "Open Instagram");
    $("#dl-watch").click();
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(calls[1], ["dl_watch", url]);
    assert.match($("#dl-got").textContent, /Instagram post.*2 videos/);
    assert.doesNotMatch($("#dl-got").textContent, /Playlist|Play the video first/);
    const choices = doc.querySelectorAll("[data-dl-i]");
    assert.equal(choices.length, 2);
    choices[0].checked = false;
    choices[0].dispatchEvent({ type: "change" });
    assert.equal($("#dl-add").disabled, true);
    choices[1].checked = true;
    choices[1].dispatchEvent({ type: "change" });
    assert.equal(calls.length, 2);
    $("#dl-kind").value = "best";
    $("#dl-fmt").value = "mp4";
    $("#dl-add").click();
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(calls.slice(2), [["dl_add", videos.items[1].url, "best", "Two", "mp4", "", true, 0, false, url]]);
  });

  await test("F07b", "Blocked links and superseded Instagram replies cannot reopen the previous post", async () => {
    const { doc, ctx } = downloadFixture();
    const input = doc.querySelector("#dl-url"), button = () => doc.querySelector("#dl-watch");
    input.value = "https://www.instagram.com/p/example/";
    for (const flags of [{ instagram: true, canWatch: false }, { instagram: true }, { canWatch: false }]) {
      ctx.call = async () => ({ error: "Unavailable", ...flags });
      await ctx.dlLook();
      assert.equal(button(), null);
    }
    ctx.call = async () => ({ error: "Unavailable", instagram: true, canWatch: true });
    await ctx.dlLook();
    let finish;
    ctx.call = () => new Promise(resolve => { finish = resolve; });
    button().click();
    input.value = "https://example.org/new";
    input.dispatchEvent({ type: "input" });
    assert.equal(doc.querySelector("#dl-got").textContent, "");
    ctx.call = async () => ({ error: "New lookup" });
    await ctx.dlLook();
    finish({ error: "Old lookup", instagram: true, canWatch: true });
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(button().textContent, "Open the site");
    assert.equal(ctx.DL.got.error, "New lookup");
  });

  await test("F07c", "An expired Instagram job opens a fresh lookup without resuming the old address", async () => {
    for(const state of ["failed","cancelled"]){
      const {doc,ctx}=downloadFixture();
      const url="https://www.instagram.com/p/example/";
      const job={id:"a1",url,title:"Instagram video",kind:"best",fmt:"original",state,lookup_post:true};
      ctx.DL.s.jobs=[job];
      const calls=[];
      ctx.call=async (...args)=>{calls.push(args);return {error:"Unavailable",instagram:true,canWatch:true};};
      ctx.renderDl();
      const control=doc.querySelector("[data-dl-go]");
      assert.equal(control.textContent,"Look up post again");
      control.click();
      assert.deepEqual(calls,[["dl_probe",url]]);
      assert.equal(doc.getElementById("dl-url").value,url);
    }
  });

  await test("F07d", "Instagram offers a fresh post lookup even while an old video address is cached", async () => {
    const {doc,ctx}=downloadFixture();
    const url="https://www.instagram.com/p/example/";
    ctx.DL.s.jobs=[{id:"a2",url,title:"Instagram video",kind:"best",fmt:"original",state:"failed",refresh_post:true}];
    const calls=[];
    ctx.call=async (...args)=>{calls.push(args);return {error:"Unavailable",instagram:true,canWatch:true};};
    ctx.renderDl();
    assert.equal(doc.querySelector("[data-dl-go]").textContent,"Try again");
    doc.querySelector("[data-dl-post]").click();
    assert.deepEqual(calls,[["dl_probe",url]]);
    assert.equal(doc.getElementById("dl-url").value,url);
  });

  await test("F07e", "Public Instagram carousel sends the permalink for direct media only", async () => {
    const {doc,ctx}=downloadFixture();
    ctx.DL.s.formats={video:["mp4"]};
    const url="https://www.instagram.com/p/example/",clip="https://media.cdninstagram.com/item.mp4?token=synthetic";
    const child="https://www.instagram.com/p/child/",calls=[];
    ctx.call=async (...args)=>{
      calls.push(args);
      return args[0]==="dl_probe" ? {instagram:true,list:true,title:"Instagram post",url,
        items:[{title:"First",url:clip,ref:url},{title:"Second",url:child}]} : "";
    };
    doc.querySelector("#dl-url").value=url;
    await ctx.dlLook();
    assert.doesNotMatch(doc.querySelector("#dl-got").textContent,/token=synthetic/);
    doc.querySelector("#dl-kind").value="best";
    doc.querySelector("#dl-fmt").value="mp4";
    doc.querySelector("#dl-add").click();
    await new Promise(resolve=>setImmediate(resolve));
    assert.deepEqual(calls.filter(c=>c[0]==="dl_add").map(c=>[c[1],c.at(-1)]),[[clip,url],[child,""]]);
  });

  await test("F07", "Downloads countdown and recovery buttons support focus across redraws", async () => {
    const { doc, ctx } = downloadFixture();
    ctx.renderDl();
    const cancel = doc.getElementById("dl-stay");
    cancel.focus();
    assert.equal(doc.activeElement, cancel);
    ctx.DL.s.power.left = 49;
    ctx.renderDl();
    assert.equal(doc.activeElement.id, "dl-stay", "focus must stay on Cancel shutdown button as countdown ticks");

    const recovery = { id: "a1", title: "Report", kind: "file", state: "failed", error: "Saved bytes could not be verified." };
    ctx.DL.s.jobs = [recovery];
    ctx.renderDl();
    const freshButton = () => doc.querySelector("#dl-list [data-dl-fresh]");
    assert.equal(freshButton(), null);
    recovery.fresh_copy = true;
    ctx.renderDl();
    const fresh = freshButton();
    assert.equal(fresh.tagName, "BUTTON");
    assert.equal(fresh.textContent, "Start a fresh copy");
    let finish;
    const requested = [];
    ctx.call = (...args) => {
      requested.push(args);
      return new Promise(resolve => { finish = resolve; });
    };
    fresh.focus();
    fresh.click();
    assert.equal(freshButton().disabled, true);
    freshButton().click();
    assert.deepEqual(requested, [["dl_fresh_copy", "a1"]]);
    finish("");
    await new Promise(resolve => setImmediate(resolve));
    assert.ok(doc.activeElement === freshButton(), "focus returns to Start a fresh copy");
    assert.equal(freshButton().disabled, false);
  });

  await test("F08", "Clean > Project junk checkbox keeps focus after toggling", async () => {
    const doc = new FakeDoc();
    doc.body.innerHTML = `<div id="pj-body"></div><button id="pj-go"></button><span id="pj-sub"></span><div id="pj-roots"></div><button id="pj-add"></button><div id="oi-body"></div><button id="oi-go"></button><span id="oi-sub"></span><button id="kl-add"></button><div id="kl-body"></div>`;
    const slice = appJs.slice(appJs.indexOf("const $ ="), appJs.indexOf("// ---------- small UI"))
      + "\nconst fmtB = b => b + ' B'; const ago = () => 'now'; const pagePoll = () => () => {}; const toast = () => {}; const call = async () => ({}); const loadClean = () => {};"
      + "\n" + appJs.slice(appJs.indexOf("// ---------- project junk"), appJs.indexOf("// ---------- drive optimize"));
    const ctx = { document: doc, window: null };
    ctx.window = ctx;
    runExpose(slice, ctx, ["JN"]);
    ctx.wireJunk();
    ctx.JN.s = { roots: ["C:\\code"], projects: { running: false, done: true, total: 100, more: 0, left: 0, items: [{ path: "C:\\code\\a\\node_modules", project: "C:\\code\\a", size: 100, recent: false, newest: 1 }] } };
    ctx.renderJunk("projects");
    const chk = doc.querySelector('[data-jn="C:\\code\\a\\node_modules"]');
    chk.focus(); chk.checked = true;
    chk.dispatchEvent({ type: "change" });
    assert.equal(doc.activeElement.dataset.jn, "C:\\code\\a\\node_modules", "focus must stay on project junk checkbox after toggling");
  });

  await test("F42", "Clean > Add file handles native picker success, cancellation, and refusal", async () => {
    const doc = new FakeDoc();
    doc.body.innerHTML = `<div id="pj-body"></div><button id="pj-go"></button><div id="pj-roots"></div><button id="pj-add"></button>
      <div id="oi-body"></div><button id="oi-go"></button><button id="kl-add"></button><div id="kl-body"></div>`
      + indexHtml.match(/<button[^>]*id="kl-add-file"[^>]*>[^<]*<\/button>/)[0];
    const slice = appJs.slice(appJs.indexOf("const $ ="), appJs.indexOf("// ---------- small UI"))
      + "\nlet busyActions = 0; const pagePoll = () => () => {}; const toast = report; const loadClean = refresh;"
      + appJs.slice(appJs.indexOf("const call ="), appJs.indexOf("// ---------- sparklines"))
      + appJs.slice(appJs.indexOf("// ---------- project junk"), appJs.indexOf("// ---------- drive optimize"))
      + "\nfunction useBridge(value) { api = value; wireJunk(); }";
    let answer = null, reads = 0, refreshes = 0;
    const messages = [];
    const ctx = { document: doc, report: msg => messages.push(msg), refresh: () => refreshes++ };
    ctx.window = ctx.top = ctx;
    runExpose(slice, ctx, []);
    const button = doc.getElementById("kl-add-file");
    assert.equal(button.tagName, "BUTTON");
    assert.equal(button.textContent, "Add file…");
    ctx.useBridge({});
    assert.equal(button.hidden, true);
    ctx.useBridge({
      keep_pick_file: async () => answer,
      keep_list: async () => { reads++; return ["C:\\cache\\keep & save.txt"]; },
    });
    assert.equal(button.hidden, false);
    button.focus();
    await button.onclick({ currentTarget: button });
    assert.equal(reads, 0);
    answer = "It's already on the list.";
    await button.onclick({ currentTarget: button });
    assert.equal(messages.at(-1), answer);
    assert.equal(reads, 0);
    answer = "";
    await button.onclick({ currentTarget: button });
    assert.equal(reads, 1);
    assert.equal(refreshes, 1);
    assert.match(doc.getElementById("kl-body").innerHTML, /keep &amp; save\.txt/);
    assert.match(doc.querySelector("[data-kl-rm]").getAttribute("aria-label"), /^Remove .*keep &amp; save\.txt/);
    assert.equal(doc.activeElement, button);
    assert.equal(button.disabled, false);
  });

  await test("F09", "Performance check (tune.js) preserves focus when toggling Show how", async () => {
    const doc = new FakeDoc();
    doc.body.innerHTML = `<span id="tn-sub"></span><button id="tn-again"></button><button id="tn-measure"></button><div id="tn-body"></div>`;
    const ctx = {
      document: doc, window: null,
      $: (s, el = doc) => el.querySelector(s), $$: (s, el = doc) => el.querySelectorAll(s),
      esc: s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])),
      call: async () => ({}), toast() {}, goTab() {},
    };
    ctx.window = ctx;
    runExpose(readWeb("tune.js"), ctx, ["TN"], "tune.js");
    ctx.TN.r = { partial: false, undo: [], leave: [], rows: [{ id: "hags", state: "do", title: "GPU scheduling", now: "Off", why: "Helps", gain: "some", act: "", steps: ["Open Settings", "Turn on"] }] };
    ctx.renderTune();
    const btn = doc.querySelector('[data-tn-how="hags"]');
    btn.focus(); btn.click();
    assert.equal(doc.activeElement.dataset.tnHow, "hags", "focus must stay on Show how/Hide button after click");
  });

  await test("F10", "Tidy (tidy.js) preserves focus in History/Rules and handles null activeElement", async () => {
    const doc = new FakeDoc();
    doc.body.innerHTML = `<div id="td-card"><div id="td-roots"></div><div id="td-plan"></div><div id="td-mode"></div><span id="td-says"></span><div id="td-rules"></div><details id="td-past"><div id="td-log"></div></details></div>`;
    const ctx = {
      document: doc, window: null,
      $: (s, el = doc) => el.querySelector(s), $$: (s, el = doc) => el.querySelectorAll(s),
      esc: s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])),
      icon: id => `<svg class="i"><use href="#${id}"/></svg>`,
      fmtB: b => `${b} B`, ago: () => "now", pagePoll: () => () => {}, seg() {}, toast() {}, modal: async () => null, busy: async (b, fn) => fn(),
      call: async fn => fn === "tidy_batch" ? [{ i: 0, new: "a.pdf", to: "Docs", back: false }] : null,
    };
    ctx.window = ctx;
    runExpose(readWeb("tidy.js"), ctx, ["TD"], "tidy.js");
    ctx.TD.s = { mode: "suggest", kinds: [], roots: [], rules: [{ id: "r1", name: "A", types: [] }, { id: "r2", name: "B", types: [] }], job: { running: false }, log: [{ id: "b1", count: 1, left: 1, folder: "Downloads", t: 1, auto: false }] };
    doc.activeElement = null;
    assert.doesNotThrow(() => ctx.renderTidy(), "renderTidy must not crash when document.activeElement is null");
    const logBtn = doc.querySelector('[data-td-log="b1"]');
    logBtn.focus();
    logBtn.click();
    await new Promise(r => setImmediate(r));
    assert.equal(doc.activeElement.dataset.tdLog, "b1", "focus must stay on History Show/Hide button after click");
  });

  await test("F11", "Torrents, Phone, Apps, and onphone.html preserve focus on live poll redraws", async () => {
    // 1. Torrents #tr-view
    const docT = new FakeDoc();
    docT.body.innerHTML = `<div id="v-torrents"><div id="tr-body"><div id="tr-side"></div><input id="tr-add"><button id="tr-file"></button><div id="tr-list"></div><aside id="tr-view"></aside></div><div id="tr-work"></div></div><h1 id="place-title"></h1>`;
    const ctxT = {
      document: docT, window: null, tab: "torrents",
      $: (s, el = docT) => el.querySelector(s), $$: (s, el = docT) => el.querySelectorAll(s),
      esc: s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])),
      icon: id => `<svg class="i"><use href="#${id}"/></svg>`,
      setVal: (el, v) => { if (el.dataset.v !== v) { el.dataset.v = v; el.innerHTML = v; } },
      fmtB: b => `${b} B`, pagePoll: () => () => {}, toast() {}, modal: async () => null, busy: async (b, fn) => fn(), call: async () => ({ files: [] }), goTab() {}, popMenu() {},
    };
    ctxT.window = ctxT;
    runExpose(readWeb("torrents.js"), ctxT, ["TR"], "torrents.js");
    ctxT.TR.s = { ready: { agreed: true, engine: true }, limits: { download: 0, upload: 0, ratio: 1 }, game: "slow", items: [{ id: "t1", name: "Ubuntu.iso", state: "running", size: 1000, completed: 200, down: 5000, up: 0, uploaded: 0, people: 3, folder: "C:\\DL", cells: "1100" }] };
    ctxT.TR.sel = "t1";
    ctxT.trDraw();
    docT.querySelector('#tr-view [data-do="pause"]').focus();
    ctxT.TR.s.items[0].completed = 400;
    ctxT.trDraw();
    assert.equal(docT.activeElement.dataset.do, "pause", "focus must stay on Pause button in #tr-view during 1s progress updates");

    // 2. Phone #ph-outs
    const docP = new FakeDoc();
    docP.body.innerHTML = `<div id="v-phone"><div id="ph-body"><div id="ph-out"></div><div id="ph-outs"></div><div id="ph-in"></div><div id="ph-ins"></div><div id="ph-list"></div></div><div id="ph-work"></div></div><h1 id="place-title"></h1>`;
    const ctxP = {
      document: docP, window: null, tab: "phone",
      $: (s, el = docP) => el.querySelector(s), $$: (s, el = docP) => el.querySelectorAll(s),
      esc: s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])),
      icon: id => `<svg class="i"><use href="#${id}"/></svg>`,
      setVal: (el, v) => { if (el.dataset.v !== v) { el.dataset.v = v; el.innerHTML = v; } },
      fmtB: b => `${b} B`, ago: () => "now", pagePoll: () => () => {}, toast() {}, modal: async () => null, busy: async (b, fn) => fn(), call: async () => ({}), goTab() {}, popMenu() {},
    };
    ctxP.window = ctxP;
    runExpose(readWeb("phone.js"), ctxP, ["PH"], "phone.js");
    ctxP.PH.s = { on: true, ready: true, folder: "C:\\DL", phones: [{ id: "p1", name: "Pixel", here: true, rights: ["state"] }], out: [{ id: "f1", name: "vid.mp4", phone: "p1", state: "moving", size: 1000, done: 100 }], in: [] };
    ctxP.phDraw();
    docP.querySelector('#ph-outs [data-do="halt"]').focus();
    ctxP.PH.s.out[0].done = 300;
    ctxP.phDraw();
    assert.equal(docP.activeElement.dataset.do, "halt", "focus must stay on Stop button in #ph-outs during transfer progress");

    // 3. onphone.html list()
    const opDoc = new FakeDoc();
    opDoc.body.innerHTML = onphoneHtml.match(/<body>([\s\S]*)<script>/)[1];
    const opScript = onphoneHtml.match(/<script>([\s\S]*)<\/script>/)[1];
    const opTimers = makeTimers();
    let modeState = null;
    const opCtx = {
      document: opDoc, window: null, location: { hash: "" }, history: { replaceState() {} }, navigator: { userAgent: "Android" },
      localStorage: { getItem: () => "k1", setItem() {}, removeItem() {} },
      fetch: async url => ({ ok: true, status: 200, json: async () => ({ pc: "MyPC", game: false, rights: ["mode"], inbox: [], modes: ["Gaming", "Focus"], mode: modeState, jobs: [] }) }),
      confirm: () => true, ...opTimers,
    };
    opCtx.window = opCtx;
    vm.runInNewContext(opScript, opCtx);
    await new Promise(r => setImmediate(r));
    const gBtn = opDoc.querySelectorAll("#modes button")[0];
    gBtn.focus();
    modeState = "Gaming";
    await opCtx.look();
    assert.equal(opDoc.activeElement.textContent, "Gaming", "focus must stay on Gaming mode button in onphone.html after state update");
  });

  // ========== 3. MISSING OR WRONG SCREEN READER NAMES ==========
  await test("F12", "index.html inputs, dialog, fan group, and empty disk button have valid accessible names", async () => {
    assert.match(indexHtml, /id="macro-name"[^>]*aria-label=/, "#macro-name needs aria-label");
    assert.match(indexHtml, /id="rgb-mode-dev"[^>]*aria-label=/, "#rgb-mode-dev needs aria-label");
    assert.match(indexHtml, /id="hw-fan-levels"[^>]*role="group"|role="group"[^>]*id="hw-fan-levels"/, "#hw-fan-levels needs role='group' for aria-label");
    assert.match(indexHtml, /<dialog[^>]*id="q-confirm"[^>]*aria-labelledby="q-title"/, "#q-confirm dialog needs aria-labelledby='q-title'");
    assert.match(indexHtml, /class="t-disk"[^>]*\bhidden\b|\bhidden\b[^>]*class="t-disk"/, "empty .t-disk button should start hidden until populated");
  });

  await test("F13", "Files batch rename labels, #fx-hits listbox role, and listbox aria-activedescendant", async () => {
    assert.match(indexHtml, /id="fx-hits"[^>]*role="listbox"/, "#fx-hits needs role='listbox' in HTML");
    const doc = new FakeDoc();
    doc.body.innerHTML = `<div class="app"><div id="v-files"><div id="fx-tabs"></div><div id="fx-places"></div><div id="fx-cols"></div><div id="fx-hits" role="listbox" hidden></div><aside id="fx-view"></aside><div id="fx-foot"></div><input id="fx-q"></div></div>`;
    const ctx = {
      document: doc, window: null, S: {}, tab: "files",
      $: (s, el = doc) => el.querySelector(s), $$: (s, el = doc) => el.querySelectorAll(s),
      esc: s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])),
      icon: id => `<svg class="i"><use href="#${id}"/></svg>`,
      setVal: (el, v) => { if (el.dataset.v !== v) { el.dataset.v = v; el.innerHTML = v; } },
      fmtB: b => `${b} B`, pagePoll: () => () => {}, toast() {}, modal: async () => null, popMenu() {},
      call: async () => [], api: {},
      IntersectionObserver: class { observe() {} unobserve() {} disconnect() {} },
      addEventListener() {}, ...makeTimers(),
    };
    ctx.window = ctx;
    runExpose(readWeb("files.js"), ctx, ["FX"], "files.js");
    ctx.FX.p = { home: "C:\\a", folders: [], drives: [], tags: [] };
    ctx.FX.tabs = [["C:\\a"]];
    ctx.FX.cols = [{ path: "C:\\a", name: "a", items: [{ path: "C:\\a\\1.txt", name: "1.txt", kind: "doc", ext: "txt", size: 1, mtime: 1, dir: false, tags: [] }, { path: "C:\\a\\2.txt", name: "2.txt", kind: "doc", ext: "txt", size: 1, mtime: 1, dir: false, tags: [] }] }];
    ctx.FX.sel = ["C:\\a\\1.txt", "C:\\a\\2.txt"];
    ctx.fxDraw();
    const col = doc.querySelector(".fx-col");
    const ad = col.getAttribute("aria-activedescendant");
    assert.ok(ad && doc.getElementById(ad), ".fx-col listbox must expose aria-activedescendant pointing to an option id");
    ctx.fxNames();
    const aInput = doc.querySelector("#fx-view [data-a]");
    assert.notEqual(aInput.getAttribute("aria-label"), "First box", "batch rename input must not use meaningless 'First box' aria-label");
    doc.querySelector('#fx-view [data-how="replace"]').click();
    assert.equal(aInput.getAttribute("aria-label"), "Find");
    assert.equal(doc.querySelector("#fx-view [data-b]").getAttribute("aria-label"), "Change to");
  });

  await test("F14", "modal nested label, showSearch combobox, showHogs search label, look.js #own aria-pressed, shots.js colour names, Home .go & #place-back names", async () => {
    assert.doesNotMatch(appJs, /<label class="lbl"[\s\S]{0,200}<label class="switch">/, "modal() must not nest <label> inside <label>");
    assert.match(appJs, /data-find[^>]*aria-label=|aria-label=[^>]*data-find/, "showHogs search input needs aria-label");
    assert.match(appJs, /srch-in[\s\S]{0,160}aria-label=/, "showSearch input needs aria-label");
    assert.match(appJs, /srch-in[\s\S]{0,220}role="combobox"/, "showSearch input needs role='combobox'");
    assert.doesNotMatch(readWeb("look.js"), /\$\("#own"\)\.setAttribute\("aria-pressed"/, "look.js must not put aria-pressed on <label id='own'>");
    assert.doesNotMatch(readWeb("shots.js"), /aria-label="Colour \$\{c\}"/, "shots.js colour swatches must use human colour names, not raw hex codes");
    assert.match(readWeb("shots.js"), /aria-pressed/, "shots.js colour swatches must expose aria-pressed");
    assert.match(readWeb("home.js"), /aria-label/, "home.js .go button must expose mode name in aria-label");
    assert.match(readWeb("shell.js"), /#place-back"\)\.setAttribute\("aria-label"/, "shell.js #place-back must set descriptive Back aria-label");
  });

  // ========== 4. CONTRAST >= 4.5:1 ==========
  await test("F15", "Apps 'Update all' (.btn.ghost.ap-all) has >= 4.5:1 contrast in dark Mono and light custom yellow", async () => {
    assert.doesNotMatch(styleCss, /\.btn\.ghost\.ap-all\s*\{[^}]*var\(--go-ink\)/, ".btn.ghost.ap-all must use var(--accent), not var(--go-ink)");
  });

  await test("F16", "#v-modes .tile.armed uses var(--on-a) instead of hardcoded #fff", async () => {
    assert.doesNotMatch(styleCss, /#v-modes\s+\.tile\.armed\s*\{[^}]*color:\s*#fff/i, "#v-modes .tile.armed must use var(--on-a)");
  });

  await test("F17", "style.css preserves exact boxes_test.py (lanelook.py) palette parity and 100% text-size geometry", async () => {
    const lanelook = fs.readFileSync(path.join(ROOT, "lanelook.py"), "utf8");
    const parseDict = name => Object.fromEntries([...lanelook.match(new RegExp(name + "\\s*=\\s*\\{([^}]+)\\}"))[1].matchAll(/"(\w+)":\s*"(#\w+)"/g)].map(m => [m[1], m[2]]));
    const parts = styleCss.split("--page:").slice(1, 3).map(p => Object.fromEntries([...p.matchAll(/--([\w-]+):\s*(#\w+)/g)].map(m => [m[1], m[2]])));
    const full = c => c.length === 4 ? "#" + c.slice(1).split("").map(x => x + x).join("") : c;
    const same = { bg: "card", ink: "ink", mut: "muted", hover: "soft", hover2: "soft-2", accent: "accent", fill: "fill", fill2: "fill-2" };
    for (const [i, look] of [parseDict("LIGHT"), parseDict("DARK")].entries()) {
      for (const [a, b] of Object.entries(same)) {
        assert.equal(full(parts[i][b]), look[a], `boxes_test.py color parity broken for ${b}`);
      }
    }
    assert.doesNotMatch(styleCss, /#look\s+\.set\s+button\s*\{[^}]*padding:\s*[1-9]/, "#look .set button must keep padding: 0 so theme circles stay 100% unchanged");
    assert.doesNotMatch(styleCss, /main\s*>\s*header\s*\{[^}]*padding:\s*[1-9]/, "main > header must keep padding: 0 28px at 100%");
    assert.doesNotMatch(styleCss, /\.chip\s*\{[^}]*padding:\s*[1-9]/, ".chip must keep padding: 0 8px so height stays 22px at 100%");
    assert.match(styleCss, /\.cl-row\s*\{[^}]*minmax\(96px,\s*auto\)/, ".cl-row must preserve exact 96px alignment at 100%");
    assert.match(styleCss, /\.nu-row\s*\{[^}]*minmax\(96px,\s*auto\)\s+minmax\(96px,\s*auto\)/, ".nu-row must preserve exact 96px alignment at 100%");
    assert.match(styleCss, /\.ev-row\s*\{[^}]*minmax\(104px,\s*auto\)\s+minmax\(0,\s*1fr\)\s+minmax\(56px,\s*auto\)\s+minmax\(96px,\s*auto\)/, ".ev-row must preserve exact 100% column widths");
  });

  // ========== 5 & 6. LAYOUT AT 860px, 200%, 3840px & LONG NAMES ==========
  await test("F19", "860px media query does not hide .dh-m on Battery, Temperatures, and Windows events", async () => {
    assert.doesNotMatch(styleCss, /@media\s*\(max-width:\s*900px\)[^\n]*\}\s*\.dh-m\s*\{\s*display:\s*none/i, "unscoped .dh-m { display: none } hides Battery, Temperatures, and Events stats at 860px");
  });

  await test("F20", "Installed apps .ia-row actions column does not overlap size column", async () => {
    assert.doesNotMatch(styleCss, /\.ia-row\s*\{[^}]*grid-template-columns:[^;]*150px\s*;/, ".ia-row last column must not be fixed 150px (3 buttons need ~180px)");
  });

  await test("F21", "860px header, All tools, Just names .tx2, and modals do not overflow or collide", async () => {
    assert.match(styleCss, /main\s*>\s*header\s*\{[^}]*minmax\(0,\s*1fr\)\s+auto\s+minmax\(0,\s*1fr\)/, "header columns must use minmax(0, 1fr)");
    assert.match(styleCss, /\.names\s+\.tx2\s*\{[^}]*right:\s*0/, ".names .tx2 must not overflow past right edge");
    assert.match(styleCss, /\.tl\s+\[data-tool\]\s*\{[^}]*overflow:\s*hidden/, ".tl [data-tool] must clip/ellipsis instead of overlapping pin buttons");
    assert.match(styleCss, /\.modal\s*\{[^}]*max-width:\s*calc\(100vw/, ".modal must cap max-width to viewport");
    assert.match(styleCss, /\.pop\s*\{[^}]*max-width:\s*calc\(100vw/, ".pop menu must cap max-width to viewport");
  });

  await test("F22", "200% text size does not clip inside fixed-height rows, buttons, header, or Home description", async () => {
    assert.doesNotMatch(styleCss, /main\s*>\s*header\s*\{[^}]*(?<![a-z-])height:\s*68px/, "header must use min-height, not fixed height: 68px");
    assert.doesNotMatch(styleCss, /\.ht\s+p\s*\{[^}]*(?<![a-z-])height:\s*24px/, ".ht p must use min-height, not fixed height: 24px");
    assert.doesNotMatch(styleCss, /\.ap-r\s*\{[^}]*(?<![a-z-])height:\s*54px/, ".ap-r must use min-height for 200% text scaling");
    assert.doesNotMatch(styleCss, /\.tr-r\s*\{[^}]*(?<![a-z-])height:\s*72px/, ".tr-r must use min-height for 200% text scaling");
    assert.doesNotMatch(styleCss, /\.px-it\s*\{[^}]*(?<![a-z-])height:\s*64px/, ".px-it must use min-height for 200% text scaling");
    assert.doesNotMatch(styleCss, /#look\s+\.set\s+button\s*\{[^}]*(?<![a-z-])height:\s*38px/, "#look .set button must use min-height for 200% text scaling");
    assert.doesNotMatch(styleCss, /\.btn\s*\{[^}]*(?<![a-z-])height:\s*34px/, ".btn must use min-height for 200% text scaling");
    assert.doesNotMatch(styleCss, /\.field\s*\{[^}]*(?<![a-z-])height:\s*34px/, ".field must use min-height for 200% text scaling");
  });

  await test("F23", "Long unbroken names are constrained with min-width:0 / ellipsis / overflow-wrap across lists", async () => {
    assert.match(styleCss, /\.cv-r\s*>\s*span\s*\{[^}]*min-width:\s*0/, ".cv-r > span needs min-width: 0");
    assert.match(styleCss, /\.px-it\s*>\s*span\s*\{[^}]*min-width:\s*0/, ".px-it > span needs min-width: 0");
    assert.match(styleCss, /\.ap-w\s*>\s*div\s*\{[^}]*min-width:\s*0/, ".ap-w > div needs min-width: 0");
    assert.match(styleCss, /\.ai-day\s*>\s*div\s*\{[^}]*min-width:\s*0/, ".ai-day > div needs min-width: 0");
    assert.match(styleCss, /\.sh-one\s+b\s*\{[^}]*overflow:\s*hidden/, ".sh-one b needs overflow: hidden + ellipsis");
    assert.match(styleCss, /\.names\s+#h\s+\.row-tile\s+span\s*\{[^}]*display:\s*block/, "Just names .row-tile span needs display: block so ellipsis works");
    assert.match(styleCss, /#v-modes\s+\.tile\s+\.tn\s*\{[^}]*overflow:\s*hidden/, "#v-modes .tile .tn needs ellipsis");
    assert.match(styleCss, /\.tn-row\s+\.st-n\s*\{[^}]*overflow-wrap:\s*anywhere/, ".tn-row .st-n needs overflow-wrap: anywhere");
    assert.match(onphoneHtml, /#modes\s*\{[^}]*minmax\(0,\s*1fr\)/, "onphone.html #modes grid needs minmax(0, 1fr)");
  });

  // ========== 7. MOTION THAT IGNORES REDUCED MOTION ==========
  await test("F24", "aiAsk countdown does not run a 4 Hz visual animation loop under prefers-reduced-motion: reduce", async () => {
    const doc = new FakeDoc();
    doc.body.innerHTML = `<div class="app"><div id="v-ai"><div id="ai-body"></div></div><div id="layouts-card"><div id="lay-ai"></div><div id="lay-px"></div></div></div>`;
    const timers = makeTimers();
    const ctx = {
      document: doc, window: null, tab: "overview",
      $: (s, el = doc) => el.querySelector(s), $$: (s, el = doc) => el.querySelectorAll(s),
      esc: s => String(s ?? ""), icon: () => "", setVal: (e, v) => { e.innerHTML = v; },
      localStorage: { getItem: () => null, setItem() {} },
      matchMedia: q => ({ matches: q.includes("reduced-motion") }),
      performance: { now: () => 0 }, CSS: { escape: String },
      pagePoll: () => Object.assign(() => {}, { stop() {} }), toast() {}, popMenu() {}, call: async () => true,
      mountModal: (bg) => { doc.body.append(bg); return () => bg.remove(); },
      ...timers,
    };
    ctx.window = ctx;
    vm.runInNewContext(readWeb("ai.js"), ctx);
    ctx.aiAsk({ id: "q1", app: "Claude", title: "Run?", rows: [], yes: "Allow", seconds: 30 });
    const fastIntervals = [...timers.active.values()].filter(t => t.kind === "interval" && t.ms < 1000);
    assert.equal(fastIntervals.length, 0, "aiAsk must not schedule a 250ms animation interval under prefers-reduced-motion: reduce");
  });

  // ========== 8. EXTERNAL VALUE BECOMING HTML (XSS) ==========
  await test("F25", "External/persisted IDs, RawAccel params, tag colours, and box IDs cannot inject HTML", async () => {
    const payload = '"><img src=x onerror=alert(1)>';
    // 1. app.js renderJobs (j.id from queue/*.json)
    const doc1 = new FakeDoc();
    doc1.body.innerHTML = `<table id="jobs"><tbody></tbody></table><div id="jobs-empty"></div>`;
    const c1 = { document: doc1, window: null }; c1.window = c1;
    vm.runInNewContext(jobsFixture, c1);
    c1.setS({ jobs: [{ id: payload, state: "Waiting", kind: "app", ram: "—", cmd: "x", running: false, heavy: false }] });
    c1.renderJobs();
    assert.equal(doc1.querySelectorAll("img").length, 0, "renderJobs must not inject HTML from j.id");

    // 2. boxes.js renderBoxes (b.id from store.py)
    const doc2 = new FakeDoc();
    doc2.body.innerHTML = `<input id="bx-on"><span id="bx-sub"></span><div id="bx-body"></div>`;
    const c2 = { document: doc2, window: null, $: (s, e = doc2) => e.querySelector(s), esc: s => String(s ?? "").replace(/[&<>"']/g, ch => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch])), call: async () => null, toast() {}, modal: async () => null };
    c2.window = c2;
    vm.runInNewContext(readWeb("boxes.js") + "\nfunction setBX(v){ BX = v; }", c2);
    c2.setBX({ on: true, paused: false, list: [{ id: payload, kind: "note", title: "Note" }] });
    c2.renderBoxes();
    assert.equal(doc2.querySelectorAll("img").length, 0, "renderBoxes must not inject HTML from b.id");

    // 3. files.js fxDot (t.colour from store.py)
    const doc3 = new FakeDoc();
    doc3.body.innerHTML = `<div id="v-files"><div id="fx-tabs"></div><div id="fx-places"></div><div id="fx-cols"></div><div id="fx-hits"></div><aside id="fx-view"></aside><div id="fx-foot"></div><input id="fx-q"></div>`;
    const c3 = { document: doc3, window: null, S: {}, tab: "files", $: (s, e = doc3) => e.querySelector(s), $$: (s, e = doc3) => e.querySelectorAll(s), esc: s => String(s ?? "").replace(/[&<>"']/g, ch => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch])), icon: () => "", setVal: (e, v) => { e.innerHTML = v; }, fmtB: () => "", pagePoll: () => () => {}, toast() {}, modal: async () => null, popMenu() {}, call: async () => ({}), api: {}, IntersectionObserver: class { observe() {} disconnect() {} }, addEventListener() {}, ...makeTimers() };
    c3.window = c3;
    runExpose(readWeb("files.js"), c3, ["FX"]);
    c3.FX.p = { home: "C:\\a", folders: [], drives: [], tags: [{ name: "T", colour: payload }] };
    c3.FX.tabs = [["C:\\a"]]; c3.FX.cols = [{ path: "C:\\a", name: "a", items: [] }];
    c3.fxDraw();
    assert.equal(doc3.querySelectorAll("img").length, 0, "files.js fxDot must not inject HTML from t.colour");

    // 4. proxies.js columns/wires (p.id from store.py)
    const doc4 = new FakeDoc();
    doc4.body.innerHTML = `<div id="v-proxies"><div id="px-body"></div></div><h1 id="place-title"></h1>`;
    const esc4 = s => String(s ?? "").replace(/[&<>"']/g, ch => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
    const c4 = { document: doc4, window: null, tab: "proxies", $: (s, e = doc4) => e.querySelector(s), $$: (s, e = doc4) => e.querySelectorAll(s), esc: esc4, icon: () => "", setVal: (e, v) => { e.innerHTML = v; }, pageContent: (e, v) => { e.innerHTML = v; }, pageWork: async (p, l, w) => w(), pagePoll: () => Object.assign(() => {}, { stop() {} }), toast() {}, modal: async () => null, popMenu() {}, busy: async (b, fn) => fn(), call: async () => ({}), ResizeObserver: class { observe() {} }, addEventListener() {}, Layouts: { get: () => "columns", menu() {} }, aiBtn: (a, t, c, i) => `<button data-id="${esc4(i || "")}">${t}</button>`, aiTxt: () => "", aiSwitch: () => "", aiList: x => x.join(", "), CSS: { escape: String }, ...makeTimers() };
    c4.window = c4;
    runExpose(readWeb("proxies.js"), c4, ["PX"]);
    c4.PX.s = { proxies: [{ id: payload, name: "P", kind: "http", host: "1.2.3.4", port: 8080 }], use: { apps: "", downloads: "", torrents: "" } };
    c4.pxDraw();
    assert.equal(doc4.querySelectorAll("img").length, 0, "proxies.js must not inject HTML from p.id");

    // 5. phone.js phBtn (p.id / f.id)
    const doc5 = new FakeDoc();
    doc5.body.innerHTML = `<div id="v-phone"><div id="ph-body"><div id="ph-out"></div><div id="ph-outs"></div><div id="ph-in"></div><div id="ph-ins"></div><div id="ph-list"></div></div><div id="ph-work"></div></div><h1 id="place-title"></h1>`;
    const c5 = { document: doc5, window: null, tab: "phone", $: (s, e = doc5) => e.querySelector(s), $$: (s, e = doc5) => e.querySelectorAll(s), esc: s => String(s ?? "").replace(/[&<>"']/g, ch => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch])), icon: () => "", setVal: (e, v) => { e.innerHTML = v; }, fmtB: () => "", ago: () => "", pagePoll: () => () => {}, toast() {}, modal: async () => null, busy: async (b, fn) => fn(), call: async () => ({}), goTab() {}, popMenu() {} };
    c5.window = c5;
    runExpose(readWeb("phone.js"), c5, ["PH"]);
    c5.PH.s = { on: true, ready: true, folder: "C:\\DL", phones: [{ id: payload, name: "P", here: true, rights: [] }], out: [], in: [] };
    c5.phDraw();
    assert.equal(doc5.querySelectorAll("img").length, 0, "phone.js phBtn must not inject HTML from p.id");

    // 6. torrents.js (t.id)
    const doc6 = new FakeDoc();
    doc6.body.innerHTML = `<div id="v-torrents"><div id="tr-body"><div id="tr-side"></div><input id="tr-add"><button id="tr-file"></button><div id="tr-list"></div><aside id="tr-view"></aside></div><div id="tr-work"></div></div><h1 id="place-title"></h1>`;
    const c6 = { document: doc6, window: null, tab: "torrents", $: (s, e = doc6) => e.querySelector(s), $$: (s, e = doc6) => e.querySelectorAll(s), esc: s => String(s ?? "").replace(/[&<>"']/g, ch => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch])), icon: () => "", setVal: (e, v) => { e.innerHTML = v; }, fmtB: () => "", pagePoll: () => () => {}, toast() {}, modal: async () => null, busy: async (b, fn) => fn(), call: async () => ({ files: [] }), goTab() {}, popMenu() {} };
    c6.window = c6;
    runExpose(readWeb("torrents.js"), c6, ["TR"]);
    c6.TR.s = { ready: { agreed: true, engine: true }, limits: { download: 0, upload: 0, ratio: 1 }, game: "slow", items: [{ id: payload, name: "T", state: "done", size: 10, completed: 10, down: 0, up: 0, uploaded: 0, people: 0, folder: "C:\\DL" }] };
    c6.trDraw();
    assert.equal(doc6.querySelectorAll("img").length, 0, "torrents.js must not inject HTML from t.id");

    // 7. app.js raFields (ed.params from rawaccel settings.json)
    assert.match(appJs, /value="\$\{esc\(ed\.params\[k\] \?\? d\)\}"/, "raFields must escape ed.params[k]");
  });

  // ========== 9. STALE ASYNC ANSWERS OVERWRITING NEWER ONES ==========
  await test("F26", "onphone.html look() ignores late stale response after newer state arrives", async () => {
    const opDoc = new FakeDoc();
    opDoc.body.innerHTML = onphoneHtml.match(/<body>([\s\S]*)<script>/)[1];
    const opScript = onphoneHtml.match(/<script>([\s\S]*)<\/script>/)[1];
    const d1 = deferred(), d2 = deferred();
    let req = 0;
    const opCtx = {
      document: opDoc, window: null, location: { hash: "" }, history: { replaceState() {} }, navigator: { userAgent: "Android" },
      localStorage: { getItem: () => "k1", setItem() {}, removeItem() {} },
      fetch: () => (++req === 1 ? d1.promise : d2.promise),
      confirm: () => true, ...makeTimers(),
    };
    opCtx.window = opCtx;
    vm.runInNewContext(opScript, opCtx); // starts request #1 (d1)
    const p2 = opCtx.look(); // starts request #2 (d2)
    d2.resolve({ ok: true, status: 200, json: async () => ({ pc: "NewPC", game: false, rights: ["mode"], inbox: [], modes: ["Gaming"], mode: "Gaming", jobs: [] }) });
    await p2;
    assert.equal(opDoc.getElementById("pc").textContent, "NewPC");
    // Now stale request #1 arrives late!
    d1.resolve({ ok: true, status: 200, json: async () => ({ pc: "StalePC", game: false, rights: ["mode"], inbox: [], modes: ["Gaming"], mode: null, jobs: [] }) });
    await new Promise(r => setImmediate(r));
    assert.equal(opDoc.getElementById("pc").textContent, "NewPC", "late stale look() answer must not paint over newer state");
  });

  await test("F27", "controls_v2.js loadHardware ignores late stale response", async () => {
    const doc = new FakeDoc();
    doc.body.innerHTML = `<span id="hw-charge-status"></span><button id="hw-charge-normal"></button><button id="hw-charge-cons"></button><button id="hw-charge-rapid"></button><button id="hw-charge-undo"></button><input id="hw-kbd-level"><button id="hw-kbd-apply"></button><button id="hw-kbd-undo"></button><span id="hw-kbd-status"></span><p id="hw-gpu-sw-status"></p><select id="hw-gpu-mode"></select><button id="hw-gpu-apply"></button><button id="hw-gpu-undo"></button><select id="hw-fan-mode"></select><button id="hw-fan-mode-apply"></button><button id="hw-fan-mode-undo"></button><span id="hw-fan-status"></span><div id="hw-fan-levels"></div><button id="hw-fan-apply"></button><button id="hw-fan-undo"></button><span id="hw-gpufan-status"></span><button id="hw-gpufan-apply"></button><button id="hw-gpufan-undo"></button>`;
    const d1 = deferred(), d2 = deferred();
    let n = 0;
    const ctx = {
      document: doc, window: null,
      pywebview: { api: { hardware_summary: () => (++n === 1 ? d1.promise : d2.promise) } },
      addEventListener() {},
    };
    ctx.window = ctx;
    runExpose(readWeb("controls_v2.js"), ctx, ["ControlsV2"], "controls_v2.js");
    const p1 = ctx.ControlsV2.loadHardware();
    const p2 = ctx.ControlsV2.loadHardware();
    d2.resolve({ charge: { supported: true, mode: "conservation", conservation: true, rapid: false } });
    await p2;
    assert.match(doc.getElementById("hw-charge-status").textContent, /conservation/);
    d1.resolve({ charge: { supported: true, mode: "normal", conservation: false, rapid: false } });
    await p1;
    assert.match(doc.getElementById("hw-charge-status").textContent, /conservation/, "late stale hardware_summary must not overwrite newer state");
  });

  await test("F28", "boxes.js, winapps.js, tune.js, studio.js ignore late stale responses", async () => {
    // boxes.js
    const doc = new FakeDoc();
    doc.body.innerHTML = `<input id="bx-on"><span id="bx-sub"></span><div id="bx-body"></div>`;
    const d1 = deferred(), d2 = deferred(); let n = 0;
    const ctx = { document: doc, window: null, $: (s, e = doc) => e.querySelector(s), esc: s => String(s ?? ""), call: () => (++n === 1 ? d1.promise : d2.promise), toast() {}, modal: async () => null };
    ctx.window = ctx;
    vm.runInNewContext(readWeb("boxes.js"), ctx);
    const p1 = ctx.loadBoxes(), p2 = ctx.loadBoxes();
    d2.resolve({ on: true, paused: false, list: [{ id: "2", kind: "note", title: "Newer" }] });
    await p2;
    d1.resolve({ on: false, paused: false, list: [{ id: "1", kind: "note", title: "Stale" }] });
    await p1;
    assert.match(doc.getElementById("bx-body").innerHTML, /Newer/);
    assert.doesNotMatch(doc.getElementById("bx-body").innerHTML, /Stale/, "late loadBoxes must not paint over newer boxes");

    // winapps.js
    const docW = new FakeDoc();
    docW.body.innerHTML = `<div id="wa-card"><span id="wa-sub"></span><button id="wa-safe"></button><div id="wa-body"></div><div id="wa-bar"></div></div>`;
    const w1 = deferred(), w2 = deferred(); let wn = 0;
    const ctxW = { document: docW, window: null, $: (s, e = docW) => e.querySelector(s), esc: s => String(s ?? ""), ago: () => "now", call: () => (++wn === 1 ? w1.promise : w2.promise), toast() {}, modal: async () => null, loadInstalled() {}, confirmUninstall() {} };
    ctxW.window = ctxW;
    vm.runInNewContext(readWeb("winapps.js"), ctxW);
    const wp1 = ctxW.loadWinApps(), wp2 = ctxW.loadWinApps();
    w2.resolve({ apps: [{ id: "new", name: "FreshApp", what: "", advice: "safe" }], removed: [], programs: [] });
    await wp2;
    w1.resolve({ apps: [{ id: "old", name: "StaleApp", what: "", advice: "safe" }], removed: [], programs: [] });
    await wp1;
    assert.doesNotMatch(docW.getElementById("wa-body").innerHTML, /StaleApp/, "late loadWinApps must not paint over newer list");
  });

  await test("F29", "tune.js, commands.js, browser.js, torrents.js trPick ignore late stale responses", async () => {
    const docT = new FakeDoc();
    docT.body.innerHTML = `<span id="tn-sub"></span><button id="tn-again"></button><button id="tn-measure"></button><div id="tn-body"></div>`;
    const t1 = deferred(), t2 = deferred(); let tn = 0;
    const ctxT = { document: docT, window: null, $: (s, e = docT) => e.querySelector(s), $$: (s, e = docT) => e.querySelectorAll(s), esc: s => String(s ?? ""), call: () => (++tn === 1 ? t1.promise : t2.promise), toast() {}, goTab() {} };
    ctxT.window = ctxT;
    vm.runInNewContext(readWeb("tune.js"), ctxT);
    const tp1 = ctxT.loadTune(true), tp2 = ctxT.loadTune(true);
    t2.resolve({ partial: false, undo: [], leave: [], rows: [{ id: "new", state: "do", title: "FreshTip", now: "Off", why: "", gain: "some", act: "", steps: [] }] });
    await tp2;
    t1.resolve({ partial: false, undo: [], leave: [], rows: [{ id: "old", state: "do", title: "StaleTip", now: "Off", why: "", gain: "some", act: "", steps: [] }] });
    await tp1;
    assert.doesNotMatch(docT.getElementById("tn-body").innerHTML, /StaleTip/, "late loadTune must not overwrite newer result");

    const docC = new FakeDoc();
    docC.body.innerHTML = `<input type="checkbox" id="cli-on"><div id="cli-body"></div>`;
    const c1 = deferred(), c2 = deferred(); let cn = 0;
    const ctxC = { document: docC, window: null, $: (s, e = docC) => e.querySelector(s), esc: s => String(s ?? ""), ago: () => "now", call: () => (++cn === 1 ? c1.promise : c2.promise), toast() {}, busy: async (b, fn) => fn() };
    ctxC.window = ctxC;
    vm.runInNewContext(readWeb("commands.js"), ctxC);
    const cp1 = ctxC.loadCli(), cp2 = ctxC.loadCli();
    c2.resolve({ wanted: true, on: true, kind: "exe", recent: [{ line: "lanes fresh", ok: true, said: "", t: 2 }] });
    await cp2;
    c1.resolve({ wanted: true, on: true, kind: "exe", recent: [{ line: "lanes stale", ok: true, said: "", t: 1 }] });
    await cp1;
    assert.doesNotMatch(docC.getElementById("cli-body").innerHTML, /lanes stale/, "late loadCli must not overwrite newer result");

    const docB = new FakeDoc();
    docB.body.innerHTML = `<input type="checkbox" id="bl-on"><div id="bl-body"></div>`;
    const b1 = deferred(), b2 = deferred(); let bn = 0;
    const ctxB = { document: docB, window: null, $: (s, e = docB) => e.querySelector(s), $$: (s, e = docB) => e.querySelectorAll(s), esc: s => String(s ?? ""), ago: () => "now", call: () => (++bn === 1 ? b1.promise : b2.promise), toast() {}, busy: async (b, fn) => fn() };
    ctxB.window = ctxB;
    vm.runInNewContext(readWeb("browser.js"), ctxB);
    const bp1 = ctxB.loadBrowser(), bp2 = ctxB.loadBrowser();
    b2.resolve({ wanted: true, on: true, folder: "C:\\fresh", seen: { Edge: 2 } });
    await bp2;
    b1.resolve({ wanted: false, on: false, error: "StaleError", folder: "C:\\stale", seen: {} });
    await bp1;
    assert.doesNotMatch(docB.getElementById("bl-body").innerHTML, /StaleError/, "late loadBrowser must not overwrite newer result");

    const docTr = new FakeDoc();
    docTr.body.innerHTML = `<div id="v-torrents"><div id="tr-body"><div id="tr-side"></div><input id="tr-add"><button id="tr-file"></button><div id="tr-list"></div><aside id="tr-view"></aside></div><div id="tr-work"></div></div><h1 id="place-title"></h1>`;
    const tr1 = deferred(), tr2 = deferred();
    const ctxTr = {
      document: docTr, window: null, tab: "torrents",
      $: (s, e = docTr) => e.querySelector(s), $$: (s, e = docTr) => e.querySelectorAll(s),
      esc: s => String(s ?? ""), icon: () => "", setVal: (e, v) => { e.innerHTML = v; }, fmtB: () => "", pagePoll: () => () => {}, toast() {}, modal: async () => null, busy: async (b, fn) => fn(),
      call: (fn, id) => (id === "t1" ? tr1.promise : tr2.promise), goTab() {}, popMenu() {},
    };
    ctxTr.window = ctxTr;
    runExpose(readWeb("torrents.js"), ctxTr, ["TR"]);
    ctxTr.TR.s = { ready: { agreed: true, engine: true }, limits: { download: 0, upload: 0, ratio: 1 }, game: "slow", items: [
      { id: "t1", name: "First", state: "done", size: 10, completed: 10, down: 0, up: 0, uploaded: 0, people: 0, folder: "C:\\DL" },
      { id: "t2", name: "Second", state: "done", size: 10, completed: 10, down: 0, up: 0, uploaded: 0, people: 0, folder: "C:\\DL" },
    ] };
    const trp1 = ctxTr.trPick("t1");
    const trp2 = ctxTr.trPick("t2");
    tr2.resolve({ folder: "C:\\DL", free: 1000, files: [{ index: 0, path: "SecondFile.iso", size: 10, risk: false }] });
    await trp2;
    tr1.resolve({ folder: "C:\\DL", free: 1000, files: [{ index: 0, path: "StaleFirstFile.iso", size: 10, risk: false }] });
    await trp1;
    assert.equal(ctxTr.TR.pick.id, "t2", "late trPick response must not replace TR.pick");
    assert.doesNotMatch(docTr.getElementById("tr-work").innerHTML, /StaleFirstFile\.iso/, "late trPick response must not paint torrent A's files over torrent B");
  });

  // ========== 10. DOUBLE CLICK RUNNING A JOB TWICE ==========
  await test("F30", "onphone.html double-click on Add link or Mode does not send duplicate jobs", async () => {
    const opDoc = new FakeDoc();
    opDoc.body.innerHTML = onphoneHtml.match(/<body>([\s\S]*)<script>/)[1];
    const opScript = onphoneHtml.match(/<script>([\s\S]*)<\/script>/)[1];
    const addDeferred = deferred();
    let addCalls = 0, modeCalls = 0;
    const opCtx = {
      document: opDoc, window: null, location: { hash: "" }, history: { replaceState() {} }, navigator: { userAgent: "Android" },
      localStorage: { getItem: () => "k1", setItem() {}, removeItem() {} },
      fetch: async url => {
        if (url === "/add") { addCalls++; return addDeferred.promise; }
        if (url === "/mode") { modeCalls++; return addDeferred.promise; }
        return { ok: true, status: 200, json: async () => ({ pc: "PC", game: false, rights: ["mode", "downloads"], inbox: [], modes: ["Gaming"], mode: null, jobs: [] }) };
      },
      confirm: () => true, ...makeTimers(),
    };
    opCtx.window = opCtx;
    vm.runInNewContext(opScript, opCtx);
    await new Promise(r => setImmediate(r));
    opDoc.getElementById("link").value = "https://example.com/file.zip";
    opDoc.getElementById("link-form").dispatchEvent({ type: "submit" });
    opDoc.getElementById("link-form").dispatchEvent({ type: "submit" });
    assert.equal(addCalls, 1, "double-submit on #link-form must not queue download twice");
    const mBtn = opDoc.querySelector("#modes button");
    mBtn.click(); mBtn.click();
    assert.equal(modeCalls, 1, "double-click on mode button must not send /mode twice");
    addDeferred.resolve({ ok: true, status: 200, json: async () => ({}) });
  });

  await test("F31", "controls_v2.js double-click on hardware/service buttons does not run job twice", async () => {
    const doc = new FakeDoc();
    doc.body.innerHTML = `<button id="hw-charge-cons"></button><span id="hw-charge-status"></span><button id="svc-scan"></button><div id="svc-list"></div><p id="svc-backup"></p>`;
    const d = deferred();
    let chargeCalls = 0, removeCalls = 0;
    const ctx = {
      document: doc, window: null,
      pywebview: {
        api: {
          charge_mode: () => { chargeCalls++; return d.promise; },
          hardware_summary: async () => ({}),
          orphan_services: (tok) => {
            if (!tok) return Promise.resolve({ tok1: { name: "OldSvc", display: "Old Svc", exe: "C:\\x.exe" } });
            removeCalls++; return d.promise;
          },
        },
      },
      addEventListener() {},
    };
    ctx.window = ctx;
    vm.runInNewContext(readWeb("controls_v2.js"), ctx);
    doc.dispatchEvent({ type: "DOMContentLoaded" });
    const btn = doc.getElementById("hw-charge-cons");
    btn.click(); btn.click();
    assert.equal(chargeCalls, 1, "double-click on #hw-charge-cons must not call charge_mode twice");
    doc.getElementById("svc-scan").click();
    await new Promise(r => setImmediate(r));
    const rmBtn = doc.querySelector("#svc-list button");
    rmBtn.click(); rmBtn.click();
    assert.equal(removeCalls, 1, "double-click on orphan service remove must not call orphan_services twice");
    d.resolve({ removed: "OldSvc", backup: "b.reg" });
  });

  await test("F32", "boxes.js, winapps.js, shots.js, and app.js Clean/Junk/Storage double-click cannot run job twice", async () => {
    // 1. boxes.js Add a note double-click
    const docB = new FakeDoc();
    docB.body.innerHTML = `<input id="bx-on"><span id="bx-sub"></span><div id="bx-body"></div>`;
    const dB = deferred(); let addBoxCalls = 0;
    const ctxB = { document: docB, window: null, $: (s, e = docB) => e.querySelector(s), esc: s => String(s ?? ""), call: (fn) => { if (fn === "box_add") { addBoxCalls++; return dB.promise; } return Promise.resolve({ on: true, list: [] }); }, toast() {}, modal: async () => null, busy: async (b, fn) => { if (b.disabled) return; b.disabled = true; try { return await fn(); } finally { b.disabled = false; } } };
    ctxB.window = ctxB;
    vm.runInNewContext(readWeb("boxes.js") + "\nfunction setBX(v){ BX = v; }", ctxB);
    ctxB.setBX({ on: true, paused: false, list: [] });
    ctxB.renderBoxes();
    const noteBtn = docB.querySelector('[data-bx-add="note"]');
    noteBtn.click(); noteBtn.click();
    assert.equal(addBoxCalls, 1, "double-click on 'Add a note' must not create two boxes");
    dB.resolve("");

    // 2. winapps.js Remove double-click while confirm modal is open
    const docW = new FakeDoc();
    docW.body.innerHTML = `<div id="wa-card"><span id="wa-sub"></span><button id="wa-safe"></button><div id="wa-body"></div><div id="wa-bar"></div></div>`;
    const mW = deferred(); let modalCalls = 0;
    const ctxW = { document: docW, window: null, $: (s, e = docW) => e.querySelector(s), esc: s => String(s ?? ""), ago: () => "now", call: async () => ({ done: [], failed: [] }), toast() {}, modal: () => { modalCalls++; return mW.promise; }, loadInstalled() {}, confirmUninstall() {} };
    ctxW.window = ctxW;
    runExpose(readWeb("winapps.js"), ctxW, ["WA"]);
    ctxW.WA.r = { admin: false, apps: [{ id: "a1", name: "App1", what: "", advice: "safe" }], removed: [], programs: [] };
    ctxW.WA.on.add("a1");
    ctxW.renderWinApps();
    const goBtn = docW.querySelector("[data-wa-go]");
    goBtn.click(); goBtn.click();
    assert.equal(modalCalls, 1, "double-click on Remove in winapps must not open two stacked confirm modals");
    mW.resolve(false);
  });

  await test("F33", "convert.js, tune.js, and torrents.js double-clicks cannot run jobs twice", async () => {
    const docCv = new FakeDoc();
    docCv.body.innerHTML = `<div id="v-convert"><button id="cv-drop"></button><div id="cv-list"></div><div id="cv-go"><button id="cv-start"></button><button id="cv-quality"></button><button id="cv-folder"></button><button id="cv-more"></button><button id="cv-clear"></button><span id="cv-said"></span></div><div id="cv-need"><button id="cv-get"></button></div><div id="cv-office"><button id="cv-libre"></button></div></div>`;
    const dCv = deferred(); let cvCalls = 0;
    const ctxCv = { document: docCv, window: null, tab: "convert", $: (s, e = docCv) => e.querySelector(s), $$: (s, e = docCv) => e.querySelectorAll(s), esc: s => String(s ?? ""), icon: () => "", setVal: (e, v) => { e.innerHTML = v; }, pagePoll: () => () => {}, toast() {}, modal: async () => null, busy: async (b, fn) => { if (b.disabled) return; b.disabled = true; try { return await fn(); } finally { b.disabled = false; } }, getHelper: () => { cvCalls++; return dCv.promise; }, call: async () => ({}) };
    ctxCv.window = ctxCv;
    vm.runInNewContext(readWeb("convert.js"), ctxCv);
    docCv.getElementById("cv-get").click();
    docCv.getElementById("cv-get").click();
    assert.equal(cvCalls, 1, "double-click on #cv-get must not run getHelper twice");
    dCv.resolve("");

    const docTn = new FakeDoc();
    docTn.body.innerHTML = `<span id="tn-sub"></span><button id="tn-again"></button><button id="tn-measure"></button><div id="tn-body"></div>`;
    const dTn = deferred(); let tnCalls = 0;
    const ctxTn = { document: docTn, window: null, $: (s, e = docTn) => e.querySelector(s), $$: (s, e = docTn) => e.querySelectorAll(s), esc: s => String(s ?? ""), call: (fn) => { if (fn === "tune_fix") { tnCalls++; return dTn.promise; } return Promise.resolve(ctxTn.TN.r); }, toast() {}, goTab() {}, busy: async (b, fn) => { if (b.disabled) return; b.disabled = true; try { return await fn(); } finally { b.disabled = false; } } };
    ctxTn.window = ctxTn;
    runExpose(readWeb("tune.js"), ctxTn, ["TN"]);
    ctxTn.TN.r = { partial: false, undo: [], leave: [], rows: [{ id: "h1", state: "do", title: "Tip", now: "Off", why: "", gain: "some", act: "fix", steps: [] }] };
    ctxTn.renderTune();
    const fixBtn = docTn.querySelector("[data-tn-fix]");
    fixBtn.click(); fixBtn.click();
    assert.equal(tnCalls, 1, "double-click on tune_fix button must not run twice");
    dTn.resolve("");

    const docTr = new FakeDoc();
    docTr.body.innerHTML = `<div id="v-torrents"><div id="tr-body"><div id="tr-side"></div><input id="tr-add"><button id="tr-file"></button><div id="tr-list"></div><aside id="tr-view"></aside></div><div id="tr-work"></div></div><h1 id="place-title"></h1>`;
    const dTr = deferred(); let trCalls = 0;
    const ctxTr = { document: docTr, window: null, tab: "torrents", $: (s, e = docTr) => e.querySelector(s), $$: (s, e = docTr) => e.querySelectorAll(s), esc: s => String(s ?? ""), icon: () => "", setVal: (e, v) => { e.innerHTML = v; }, fmtB: () => "", pagePoll: () => () => {}, toast() {}, modal: async () => null, busy: async (b, fn) => { if (b.disabled) return; b.disabled = true; try { return await fn(); } finally { b.disabled = false; } }, call: (fn) => { if (fn === "torrents_add") { trCalls++; return dTr.promise; } return Promise.resolve({}); }, goTab() {}, popMenu() {} };
    ctxTr.window = ctxTr;
    vm.runInNewContext(readWeb("torrents.js"), ctxTr);
    const inp = docTr.getElementById("tr-add");
    inp.value = "magnet:?xt=urn:btih:1234";
    inp.dispatchEvent({ type: "keydown", key: "Enter" });
    inp.dispatchEvent({ type: "keydown", key: "Enter" });
    assert.equal(trCalls, 1, "double Enter in #tr-add must not queue the same magnet twice");
    dTr.resolve({ ok: true });
  });

  // ========== 11. TIMERS RUNNING WHILE PAGE IS HIDDEN ==========
  await test("F34", "look.js stops 5s and 30m intervals when document.hidden is true", async () => {
    const { doc, timers, apiCalls, winListeners } = loadLookSandbox({ theme: "light", look: { clock: true, mood: "Live weather" } });
    // Trigger pywebviewready
    (winListeners.pywebviewready || []).forEach(fn => fn());
    await new Promise(r => setImmediate(r));
    const beforeCalls = apiCalls.length;
    doc.hidden = true;
    doc.dispatchEvent({ type: "visibilitychange" });
    assert.equal(timers.count("interval"), 0, `look.js still has ${timers.count("interval")} active setInterval(s) while hidden`);
    timers.runAll("interval");
    assert.equal(apiCalls.length, beforeCalls, "look.js must not call api.weather() while hidden");
  });

  function playbackHome() {
    const doc = new FakeDoc();
    doc.body.innerHTML = `<div class="app" data-view="overview"><div id="top-l"><div id="np" hidden><img hidden><span class="np-b"></span><b></b><small></small></div></div><div id="top-r"><button class="t-down"><b></b></button><button class="t-up"><b></b></button><button class="t-disk"><span></span><b></b></button></div><div id="v-overview"><div id="h"><div id="h-stage"></div><button id="h-done"></button><div id="h-alt"></div><div id="h-ctl"></div></div><div id="h-note"></div></div></div>`;
    const timers = makeTimers();
    const pb = deferred();
    const ctx = {
      document: doc, window: null, tab: "overview", S: { modes: [] }, NOW: null, NET_RATE: null,
      $: (s, e = doc) => e.querySelector(s), $$: (s, e = doc) => e.querySelectorAll(s),
      esc: s => String(s ?? ""), icon: () => "", setVal: (e, v) => { e.innerHTML = v; },
      fmtB: b => `${b} B`, rate: b => `${b}`, call: async () => null, busy: async (b, fn) => fn(),
      Dashboard: { order: x => x }, Look: { L: { top: true, ctl: true, size: "Normal" }, play() {}, apply() {}, arrive() {}, mood: () => "Off" },
      api: { playback: () => pb.promise, playback_art: async () => "", home_controls: async () => ({}), mode_uses: async () => ({}) },
      pywebview: { api: {} },
      matchMedia: () => ({ matches: false }),
      performance: { now: () => 0 }, devicePixelRatio: 1,
      addEventListener() {}, runTool() {}, shellGo() {}, renderTiles() {}, renderNow() {},
      ...timers,
    };
    ctx.window = ctx;
    runExpose(readWeb("home.js"), ctx, ["Top", "Home"], "home.js");
    return { doc, timers, pb, ctx };
  }

  await test("F35b", "Home preserves playback controls and focus until actions change", async () => {
    const { doc, ctx } = playbackHome();
    const np = doc.querySelector("#np"), keys = np.querySelector(".np-b");
    let session = { available: true, title: "Song", artist: "Artist", playing: true, actions: ["pause", "next"], source: "one" };
    let layouts = 0, covers = 0, click;
    ctx.Home.layout = () => ++layouts;
    ctx.api.playback = async () => session;
    ctx.api.playback_art = async () => "cover" + ++covers;
    ctx.call = async (...args) => { click = args; };
    await ctx.Top.read();
    const pause = keys.querySelector('[data-play="pause"]');
    pause.focus();
    assert.equal(doc.activeElement, pause);
    let writes = 0, focuses = 0, icons = 0;
    for (const [element, key] of [[np, "hidden"], [np, "title"], [keys._attrs, "data-source"]]) {
      let value = element[key];
      Object.defineProperty(element, key, { get: () => value, set: v => { value = v; ++writes; } });
    }
    pause.focus = () => ++focuses;
    ctx.icon = () => { ++icons; return ""; };
    session = { ...session, actions: ["next", "pause"] };
    await ctx.Top.read();
    assert.deepEqual([writes, focuses, icons, layouts, covers], [0, 0, 0, 1, 1]);
    session = { ...session, source: "two", title: "New" };
    await ctx.Top.read();
    assert.equal(np.title, "New · Artist");
    assert.equal(np.querySelector("b").textContent, "New");
    assert.equal(doc.activeElement, pause);
    assert.deepEqual([focuses, icons, covers], [0, 0, 2]);
    keys.dispatchEvent({ type: "click", target: pause });
    await new Promise(r => setImmediate(r));
    assert.deepEqual(click, ["playback", "pause", "two"]);
    session = { ...session, playing: false, actions: ["play"] };
    await ctx.Top.read();
    assert.equal(doc.activeElement, keys.querySelector('[data-play="play"]'));
    assert.equal(keys.querySelector('[data-play="next"]').disabled, true);
    session.actions.push("next");
    await ctx.Top.read();
    assert.equal(keys.querySelector('[data-play="next"]').disabled, false);
    session.available = false;
    await ctx.Top.read();
    assert.equal(np.hidden, true);
    session.available = true;
    await ctx.Top.read();
    assert.equal(np.hidden, false);
    assert.equal(np.querySelector("img").src, "cover3");
    assert.equal(layouts, 3);
  });

  await test("F35", "home.js stops 10s readControls interval and Top.read does not reschedule when hidden mid-flight", async () => {
    const { doc, timers, pb, ctx } = playbackHome();
    ctx.Home.syncControls();
    assert.equal(timers.count("interval"), 1, "visible Home must read the controls");
    ctx.tab = "settings";
    ctx.Home.syncControls();
    assert.equal(timers.count("interval"), 0, "leaving Home must stop sampling its controls");
    ctx.tab = "overview";
    ctx.Home.syncControls();
    assert.equal(timers.count("interval"), 1, "returning to Home must resume sampling");
    const quick = doc.createElement("dialog");
    quick.id = "quick";
    doc.body.append(quick);
    let reads = 0;
    ctx.api.home_controls = async () => { ++reads; return {}; };
    quick.open = true;
    ctx.Home.syncControls();
    assert.equal(timers.count("interval"), 0, "Quick suspends hidden Home controls");
    await ctx.Home.readControls();
    assert.equal(reads, 0);
    quick.open = false;
    ctx.Home.syncControls();
    assert.equal(reads, 1);
    doc.querySelector("#h-sound").dispatchEvent({type: "input"});
    ctx.tab = "settings";
    ctx.Home.syncControls();
    ctx.performance.now = () => 500;
    timers.runAll("timeout");
    ctx.tab = "overview";
    ctx.Home.syncControls();
    assert.equal(reads, 1, "returning during the cooldown must wait");
    assert.ok([...timers.active.values()].some(t => t.kind === "timeout" && t.ms === 2000));
    ctx.performance.now = () => 2500;
    timers.runAll("timeout");
    assert.equal(reads, 2, "read immediately after cooldown, before the next interval");
    // Start Top.read, then hide page while api.playback() is in flight
    const p = ctx.Top.read();
    doc.hidden = true;
    doc.dispatchEvent({ type: "visibilitychange" });
    pb.resolve({ available: true, title: "Song", artist: "Artist", playing: true, actions: ["pause"], source: "s" });
    await p;
    assert.equal(timers.count("interval"), 0, "home.js must stop its 10s readControls interval while hidden");
    assert.equal(timers.count("timeout"), 0, "home.js Top.read must not schedule a follow-up timeout after page becomes hidden");
  });

  await test("F37", "appreport.js pauses 600ms polling timer while document.hidden is true", async () => {
    const doc = new FakeDoc();
    doc.body.innerHTML = `<div class="app"></div>`;
    const timers = makeTimers();
    let calls = 0;
    const ctx = {
      document: doc, window: null,
      $: (s, e = doc) => e.querySelector(s), esc: s => String(s ?? ""), fmtB: b => `${b} B`,
      call: async () => ({ loading: ["signed"], startup: [], services: [], tasks: [], commands: [], automation: [], scripts: [], plugins: [], links: [], ports: [] }),
      mountModal: (bg) => { doc.body.append(bg); return () => bg.remove(); },
      ...timers,
    };
    ctx.window = ctx;
    vm.runInNewContext(readWeb("appreport.js"), ctx);
    ctx.openReport("app1", "MyApp");
    await new Promise(r => setImmediate(r));
    assert.equal(timers.count("timeout"), 1, "poll timer starts while visible");
    doc.hidden = true;
    doc.dispatchEvent({ type: "visibilitychange" });
    assert.equal(timers.count("timeout"), 0, "appreport.js must pause its 600ms poll timer while hidden");
  });

  await test("F38", "ai.js aiAsk pauses its 250ms visual interval while document.hidden is true", async () => {
    const doc = new FakeDoc();
    doc.body.innerHTML = `<div class="app"><div id="v-ai"><div id="ai-body"></div></div><div id="layouts-card"><div id="lay-ai"></div><div id="lay-px"></div></div></div>`;
    const timers = makeTimers();
    const ctx = {
      document: doc, window: null, tab: "overview",
      $: (s, e = doc) => e.querySelector(s), $$: (s, e = doc) => e.querySelectorAll(s),
      esc: s => String(s ?? ""), icon: () => "", setVal: (e, v) => { e.innerHTML = v; },
      localStorage: { getItem: () => null, setItem() {} },
      matchMedia: () => ({ matches: false }),
      performance: { now: () => 0 }, CSS: { escape: String },
      pagePoll: () => Object.assign(() => {}, { stop() {} }), toast() {}, popMenu() {}, call: async () => true,
      mountModal: (bg) => { doc.body.append(bg); return () => bg.remove(); },
      ...timers,
    };
    ctx.window = ctx;
    vm.runInNewContext(readWeb("ai.js"), ctx);
    ctx.aiAsk({ id: "q1", app: "Claude", title: "Run?", rows: [], yes: "Allow", seconds: 30 });
    doc.hidden = true;
    doc.dispatchEvent({ type: "visibilitychange" });
    assert.equal(timers.count("interval"), 0, "aiAsk must pause its 250ms setInterval while hidden");
  });

  await test("F39", "onphone.html clears poll timer when hidden and does not reschedule in-flight look() when hidden", async () => {
    const opDoc = new FakeDoc();
    opDoc.body.innerHTML = onphoneHtml.match(/<body>([\s\S]*)<script>/)[1];
    const opScript = onphoneHtml.match(/<script>([\s\S]*)<\/script>/)[1];
    const timers = makeTimers();
    const d = deferred();
    const opCtx = {
      document: opDoc, window: null, location: { hash: "" }, history: { replaceState() {} }, navigator: { userAgent: "Android" },
      localStorage: { getItem: () => "k1", setItem() {}, removeItem() {} },
      fetch: () => d.promise, confirm: () => true, ...timers,
    };
    opCtx.window = opCtx;
    vm.runInNewContext(opScript, opCtx);
    // Hide while fetch is in flight
    opDoc.hidden = true;
    opDoc.dispatchEvent({ type: "visibilitychange" });
    d.resolve({ ok: true, status: 200, json: async () => ({ pc: "PC", game: false, rights: [], inbox: [], modes: [], jobs: [] }) });
    await new Promise(r => setImmediate(r));
    assert.equal(timers.count("timeout"), 0, "onphone.html must not schedule 3s timer after becoming hidden");
  });

  await test("F36", "app.js stops readDashboard, loadNow, and keep_awake timers while document.hidden is true", async () => {
    assert.doesNotMatch(appJs, /^\s*setInterval\(readDashboard,15000\);/m, "readDashboard must not keep a permanently running setInterval while hidden");
    assert.match(appJs, /dashboardVisible = \(\) => !document\.hidden && !panel\.open && tab === "overview"/);
    assert.match(appJs, /if \(!dashboardVisible\(\)\) \{ clearInterval\(dashTimer\)/, "dashboard timer must clear when Home controls are unavailable");
    assert.doesNotMatch(appJs, /setInterval\(\(\) => \{ if \(!document\.hidden\) loadNow\(\); \}, 4000\);/, "loadNow must pause its timer on visibilitychange instead of waking every 4s while hidden");
    assert.match(appJs, /clearInterval\(nowTimer\);[\s\S]{0,80}document\.hidden/, "loadNow timer must clear on document.hidden");
    assert.match(appJs, /awakeRefresh[\s\S]{0,400}document\.hidden/, "keep_awake timer must check/pause on document.hidden");
    assert.match(appJs, /waitVisible\(2000\)/, "optimizePoll must pause while hidden");
    assert.match(appJs, /waitVisible\(1000\)/, "startClean poll must pause while hidden");
  });

  // ========== 12. GUARD RELEASE ON ERROR, EARLY RETURN & CLOSED PAGE ==========
  await test("F40", "Errors and early returns never leave buttons or guards stuck in tune.js, winapps.js, ai.js, convert.js, or optimizePoll", async () => {
    // 1. tune.js: error in tune_fix must re-enable Fix/Undo buttons
    const docTn = new FakeDoc();
    docTn.body.innerHTML = `<span id="tn-sub"></span><button id="tn-again"></button><button id="tn-measure"></button><div id="tn-body"></div>`;
    const ctxTn = { document: docTn, window: null, $: (s, e = docTn) => e.querySelector(s), $$: (s, e = docTn) => e.querySelectorAll(s), esc: s => String(s ?? ""), call: async () => { throw new Error("bridge down"); }, toast() {}, goTab() {} };
    ctxTn.window = ctxTn;
    runExpose(readWeb("tune.js"), ctxTn, ["TN"]);
    ctxTn.TN.r = { partial: false, undo: [], leave: [], rows: [{ id: "h1", state: "do", title: "Tip", now: "Off", why: "", gain: "some", act: "fix", steps: [] }] };
    ctxTn.renderTune();
    docTn.querySelector("[data-tn-fix]").click();
    await new Promise(r => setImmediate(r));
    assert.equal(ctxTn.TN.busy, false, "TN.busy must clear on error");
    assert.equal(docTn.querySelector("[data-tn-fix]").disabled, false, "tune_fix button must not stay stuck disabled after an error");

    // 2. winapps.js: error in win_apps_remove and win_apps_restore must unlock buttons
    const docW = new FakeDoc();
    docW.body.innerHTML = `<div id="wa-card"><span id="wa-sub"></span><button id="wa-safe"></button><div id="wa-body"></div><div id="wa-bar"></div></div>`;
    const ctxW = { document: docW, window: null, $: (s, e = docW) => e.querySelector(s), esc: s => String(s ?? ""), ago: () => "now", call: async () => { throw new Error("bridge down"); }, toast() {}, modal: async () => true, loadInstalled() {}, confirmUninstall() {} };
    ctxW.window = ctxW;
    runExpose(readWeb("winapps.js"), ctxW, ["WA"]);
    ctxW.WA.r = { admin: false, apps: [{ id: "a1", name: "App1", what: "", advice: "safe" }], removed: [{ id: "r1", name: "Gone", at: 1 }], programs: [] };
    ctxW.WA.on.add("a1");
    ctxW.renderWinApps();
    await ctxW.removeWinApps().catch(() => {});
    assert.equal(ctxW.WA.busy, false, "WA.busy must clear on error");
    assert.equal(docW.querySelector("[data-wa-go]").disabled, false, "winapps Remove button must not stay stuck disabled after an error");
    docW.querySelector("[data-wa-back]").click();
    await new Promise(r => setImmediate(r));
    assert.equal(ctxW.WA.busy, false);
    assert.equal(docW.querySelector("[data-wa-back]").disabled, false, "winapps Put back button must not stay stuck disabled after an error");

    // 3. ai.js: error in ai_state after ai_connect must NOT leave page clicks locked by AI.connecting
    const docAi = new FakeDoc();
    docAi.body.innerHTML = `<div class="app"><h1 id="place-title"></h1><div id="v-ai"><div id="ai-body" tabindex="-1"></div></div><div id="layouts-card"><div id="lay-ai"></div><div id="lay-px"></div></div></div>`;
    const aiTimers = makeTimers();
    let failState = false;
    const ctxAi = {
      document: docAi, window: null, tab: "ai",
      $: (s, e = docAi) => e.querySelector(s), $$: (s, e = docAi) => e.querySelectorAll(s),
      esc: s => String(s ?? ""), icon: () => "", setVal: (e, v) => { if (e.dataset.v !== v) { e.dataset.v = v; e.innerHTML = v; } },
      localStorage: { getItem: () => null, setItem() {} },
      matchMedia: () => ({ matches: false }), performance: { now: () => 0 }, CSS: { escape: String },
      toast() {}, popMenu() {}, mountModal: () => () => {}, ...aiTimers,
      call: async fn => {
        if (fn === "ai_connect") return "";
        if (fn === "ai_state" && failState) throw new Error("offline");
        return { on: true, apps: [{ id: "claude", name: "Claude", lanes: { search: "ask" }, seen: 1, here: false }], actions: { search: "Search" }, fixed: [], log: [], setup: { claude: "cmd" }, error: "" };
      },
    };
    ctxAi.window = ctxAi;
    runExpose(pollSlice + "\n" + readWeb("ai.js"), ctxAi, ["AI", "loadAi", "aiDraw"]);
    await ctxAi.loadAi();
    ctxAi.AI.work = "add"; ctxAi.aiDraw();
    failState = true;
    docAi.querySelector('[data-do="connect"][data-id="claude"]').click();
    await new Promise(r => setImmediate(r));
    await new Promise(r => setImmediate(r));
    assert.equal(ctxAi.AI.saving, false, "AI.saving must release even when ai_state throws");
    docAi.querySelector('[data-do="back"]').click();
    assert.equal(ctxAi.AI.work, "", "Back button must still work even when ai_state failed after connect");

    // 4. convert.js: #cv-get stays disabled when loadConvert reports helper.busy=true, and unlocks when getHelper throws
    const docCv = new FakeDoc();
    docCv.body.innerHTML = `<div id="v-convert"><button id="cv-drop"></button><div id="cv-list"></div><div id="cv-go"><button id="cv-start"></button><button id="cv-quality"></button><button id="cv-folder"></button><button id="cv-more"></button><button id="cv-clear"></button><span id="cv-said"></span></div><div id="cv-need"><button id="cv-get"></button></div><div id="cv-office"><button id="cv-libre"></button></div></div>`;
    let helperThrows = false;
    const ctxCv = {
      document: docCv, window: null, tab: "convert",
      $: (s, e = docCv) => e.querySelector(s), $$: (s, e = docCv) => e.querySelectorAll(s),
      esc: s => String(s ?? ""), icon: () => "", setVal: (e, v) => { e.innerHTML = v; }, fmtB: b => `${b}`,
      toast() {}, modal: async () => null,
      busy: async (b, fn) => { if (b.disabled) return; b.disabled = true; try { return await fn(); } finally { b.disabled = false; } },
      getHelper: async () => { if (helperThrows) throw new Error("fail"); return ""; },
      call: async () => ({ rows: [], ffmpeg: false, running: false, waiting: false, helper: { busy: "ffmpeg" }, options: { quality: "medium", folder: "", side: 0, clean: false } }),
      ...makeTimers(),
    };
    ctxCv.window = ctxCv;
    runExpose(pollSlice + "\n" + readWeb("convert.js"), ctxCv, ["loadConvert"]);
    helperThrows = true;
    await docCv.getElementById("cv-get").onclick({ currentTarget: docCv.getElementById("cv-get") }).catch(() => {});
    assert.equal(docCv.getElementById("cv-get").disabled, false, "#cv-get must unlock if getHelper throws");
    helperThrows = false;
    await docCv.getElementById("cv-get").onclick({ currentTarget: docCv.getElementById("cv-get") });
    await new Promise(r => setImmediate(r));
    assert.equal(docCv.getElementById("cv-get").disabled, true, "#cv-get must stay disabled while helper.busy is active");

    // 5. app.js optimizeDrive / optimizePoll: error in optimize_state releases OP.running and re-enables Optimize buttons
    const docOp = new FakeDoc();
    docOp.body.innerHTML = `<div id="dh-body"></div><span id="dh-sub"></span><div id="dh-note"></div>`;
    let diskRenders = 0;
    const opSlice = appJs.slice(appJs.indexOf("// ---------- drive optimize"), appJs.indexOf("// ---------- uninstall leftovers"));
    const ctxOp = {
      document: docOp, window: null,
      modal: async () => true,
      call: async fn => fn === "optimize_start" ? { running: true, letter: "C" } : Promise.reject(new Error("boom")),
      toast() {}, renderDisks() { diskRenders++; },
      setTimeout: fn => { fn(); return 1; }, clearTimeout() {},
    };
    ctxOp.window = ctxOp;
    runExpose(opSlice, ctxOp, ["OP", "optimizeDrive"]);
    await ctxOp.optimizeDrive("C");
    await new Promise(r => setImmediate(r));
    assert.equal(ctxOp.OP.asking, false, "OP.asking must clear after optimizeDrive");
    assert.equal(ctxOp.OP.running, false, "OP.running must clear when optimize_state throws");
    assert.ok(diskRenders >= 2, "renderDisks must re-run to re-enable Optimize buttons after error");
  });

  await test("F41", "Closed pages/dialogs and stale rejections cancel in-flight 'newer answer wins' reads", async () => {
    // 1. appreport.js: rapid hide/show does not overlap two polling requests, and close() cancels in-flight read
    const docAr = new FakeDoc();
    docAr.body.innerHTML = `<div class="app"></div>`;
    const timersAr = makeTimers();
    const ar1 = deferred(), ar2 = deferred();
    let arN = 0;
    const ctxAr = {
      document: docAr, window: null,
      $: (s, e = docAr) => e.querySelector(s), esc: s => String(s ?? ""), fmtB: b => `${b} B`,
      call: () => (++arN === 1 ? ar1.promise : ar2.promise),
      mountModal: (bg) => { docAr.body.append(bg); return () => bg.remove(); },
      ...timersAr,
    };
    ctxAr.window = ctxAr;
    vm.runInNewContext(readWeb("appreport.js"), ctxAr);
    ctxAr.openReport("app1", "MyApp");
    docAr.hidden = true; docAr.dispatchEvent({ type: "visibilitychange" });
    docAr.hidden = false; docAr.dispatchEvent({ type: "visibilitychange" });
    ar2.resolve({ loading: [], startup: [], services: [], tasks: [], commands: [], automation: [], scripts: [], plugins: [], links: [], ports: [], signed: { ok: true, by: "Fresh" } });
    await new Promise(r => setImmediate(r));
    ar1.resolve({ error: "StaleError" });
    await new Promise(r => setImmediate(r));
    assert.doesNotMatch(docAr.querySelector(".ar-body").innerHTML, /StaleError/, "stale app_report answer must not overwrite newer report");

    // 2. torrents.js: clicking Back cancels in-flight trPick
    const docTr = new FakeDoc();
    docTr.body.innerHTML = `<div id="v-torrents"><div id="tr-body"><div id="tr-side"></div><input id="tr-add"><button id="tr-file"></button><div id="tr-list"></div><aside id="tr-view"></aside></div><div id="tr-work"></div></div><h1 id="place-title"></h1>`;
    const trD = deferred();
    const ctxTr = {
      document: docTr, window: null, tab: "torrents",
      $: (s, e = docTr) => e.querySelector(s), $$: (s, e = docTr) => e.querySelectorAll(s),
      esc: s => String(s ?? ""), icon: () => "", setVal: (e, v) => { e.innerHTML = v; }, fmtB: () => "", pagePoll: () => () => {}, toast() {}, modal: async () => null, busy: async (b, fn) => fn(),
      call: () => trD.promise, goTab() {}, popMenu() {},
    };
    ctxTr.window = ctxTr;
    runExpose(readWeb("torrents.js"), ctxTr, ["TR", "trDo"]);
    ctxTr.TR.s = { ready: { agreed: true, engine: true }, limits: { download: 0, upload: 0, ratio: 1 }, game: "slow", items: [{ id: "t1", name: "First", state: "done", size: 10, completed: 10, down: 0, up: 0, uploaded: 0, people: 0, folder: "C:\\DL" }] };
    const p = ctxTr.trPick("t1");
    ctxTr.trDo.back();
    trD.resolve({ folder: "C:\\DL", free: 1000, files: [{ index: 0, path: "Late.iso", size: 10, risk: false }] });
    await p;
    assert.equal(ctxTr.TR.pick, null, "in-flight trPick must not open after Back");

    // 3. onphone.html: forget() cancels in-flight look()
    const opDoc = new FakeDoc();
    opDoc.body.innerHTML = onphoneHtml.match(/<body>([\s\S]*)<script>/)[1];
    const opScript = onphoneHtml.match(/<script>([\s\S]*)<\/script>/)[1];
    const opD = deferred();
    const opCtx = {
      document: opDoc, window: null, location: { hash: "" }, history: { replaceState() {} }, navigator: { userAgent: "Android" },
      localStorage: { getItem: () => "k1", setItem() {}, removeItem() {} },
      fetch: () => opD.promise, confirm: () => true, ...makeTimers(),
    };
    opCtx.window = opCtx;
    vm.runInNewContext(opScript, opCtx);
    opCtx.forget();
    opD.resolve({ ok: true, status: 200, json: async () => ({ pc: "GhostPC", game: false, rights: [], inbox: [], modes: [], jobs: [] }) });
    await new Promise(r => setImmediate(r));
    assert.notEqual(opDoc.getElementById("pc").textContent, "GhostPC", "forget() must cancel in-flight look()");
  });

  await test("F42", "Audio profiles load and save native microphone mute choices", async () => {
    const doc = new FakeDoc(), saves = [], prompts = [];
    const html = readWeb("index.html");
    const section = html.slice(html.indexOf("<h3>Audio</h3>"), html.indexOf('<div id="mic-result"'));
    doc.body.innerHTML = '<select id="tool-mode"></select><select id="tool-plan"></select>' +
      '<button id="plan-save"></button><div id="plan-note"></div>' + section;
    const $ = selector => doc.querySelector(selector);
    const picker = $("#tool-mode"), save = $("#audio-save"), group = $("#profile-mic-mute");
    const radios = group.querySelectorAll('input[type="radio"]');
    assert.equal(group.querySelector("legend").textContent.trim(), "Microphone mute");
    assert.deepEqual(radios.map(radio => radio.getAttribute("name")), Array(3).fill("profile-mic-mute"));
    assert.equal(save.hidden, true);
    assert.equal(group.disabled, true);

    for (const id of ["#out-device", "#in-device"]) {
      const field = $(id), replace = field.replaceChildren.bind(field);
      field.replaceChildren = (...nodes) => { replace(...nodes); field.options = [...nodes]; };
      field.add = node => field.options.push(node);
    }
    for (const id of ["#out-vol", "#profile-gain", "#profile-ceiling"]) $(id).reportValidity = () => true;
    const data = {
      devices: [{kind: 1, id: "mic", name: "Fixture microphone"}],
      profiles: {Code: {input: "mic", mic_mute: true, gain: 25}, Focus: {}},
    };
    let confirm = false, available = true;
    const ctx = {
      $, toast() {},
      add: (id, fn) => { $(id).onclick = fn; },
      Option: function (label, value) {
        const node = doc.createElement("option");
        node.textContent = label;
        node.value = value;
        return node;
      },
      modal: async prompt => { prompts.push(prompt); return confirm; },
      call: async (name, ...args) => {
        if (name === "audio_devices") {
          if (!available) throw new Error("No devices");
          return data;
        }
        if (name === "power_options") return {plans: {}, selected: {}};
        assert.equal(name, "audio_save");
        saves.push(args);
        const [mode, output, input, volume, gain, calls, ceiling, mic_mute] = args;
        data.profiles[mode] = {output, input, volume, gain, calls, ceiling, mic_mute};
      },
    };
    const read = appJs.slice(appJs.indexOf('  const mode = () => $("#tool-mode")'),
                             appJs.indexOf("  function history(rows)"));
    const write = appJs.slice(appJs.indexOf('  add("#audio-save"'), appJs.indexOf('  add("#audio-undo"'));
    vm.runInNewContext("let audio, plans;\n" + read + write + "\nthis.readPlans = readPlans;", ctx);
    picker.value = "Code";
    await $("#audio-refresh").onclick();
    assert.equal(save.hidden, false);
    assert.equal(group.disabled, false);
    const selection = () => radios.find(radio => radio.checked).value;
    const select = value => { for (const radio of radios) radio.checked = radio.value === value; };
    assert.equal(selection(), "mute");

    const devices = data.devices;
    data.devices = [];
    await $("#audio-refresh").onclick();
    assert.equal($("#in-device").value, "mic");
    assert.equal(selection(), "mute");
    assert.equal(group.disabled, true);
    assert.equal(save.disabled, true);
    $("#out-vol").value = "40";
    await save.onclick();
    assert.deepEqual(saves, []);
    data.devices = devices;
    await $("#audio-refresh").onclick();
    assert.equal(save.disabled, false);
    assert.equal(selection(), "mute");

    select("unmute");
    await ctx.readPlans();
    assert.equal(selection(), "unmute");
    await save.onclick();
    assert.match(prompts.at(-1).body, /unmute the selected microphone/);
    assert.deepEqual(saves, []);
    confirm = true;
    await save.onclick();
    assert.deepEqual(saves.at(-1), ["Code", "", "mic", null, 25, false, null, false]);
    assert.equal(selection(), "unmute");
    $("#in-device").value = "other";
    $("#in-device").onchange();
    assert.equal(selection(), "keep");
    assert.equal($("#profile-gain").value, "");

    picker.value = "Focus";
    picker.onchange();
    assert.equal(selection(), "keep");
    assert.equal(group.disabled, true);
    picker.value = "Code";
    picker.onchange();
    assert.equal(selection(), "unmute");
    select("keep");
    await save.onclick();
    assert.equal(saves.at(-1).at(-1), null);

    available = false;
    await $("#audio-refresh").onclick();
    assert.equal(save.hidden, true);
    assert.equal(group.disabled, true);
  });

  await test("F43", "Bluetooth actions stay independent through refresh, reopen and enumeration failure", async () => {
    const doc = new FakeDoc(), panel = {open:true}, messages = [], calls = [];
    doc.body.innerHTML = '<button id="classic-read"></button><div id="classic-list"></div>';
    const el = id => doc.querySelector("#"+id), list = el("classic-list");
    const connect = deferred(), rows = [{key:"a",name:"A",connected:false,auto:false},
                                        {key:"b",name:"B",connected:true,auto:true}];
    let inventory = () => rows;
    const api = async (_, key, action) => {
      if (!key) return inventory();
      calls.push([key, action]);
      if (action === "once") return connect.promise;
      rows[1].auto = false;
      return rows;
    };
    const block = appJs.slice(appJs.indexOf("  const classicPending="),appJs.indexOf("  async function paired()"));
    const {classic, clearClassic} = Function("document","panel","el","apiCall","note","run","on",
      "let classicRev=0;" + block + ";return {classic,clearClassic}")(
      doc,panel,el,api,msg => messages.push(msg),(_,fn) => fn(),() => {});
    const button = action => list.querySelectorAll("button").find(b => b.dataset.classicAction === action);
    await classic();
    const reading = classic();
    button("stop").focus();
    await reading;
    assert.equal(doc.activeElement, button("stop"));
    const attempt = button("once").onclick();
    await button("stop").onclick();
    assert.deepEqual(calls, [["a","once"],["b","stop"]]);
    panel.open=false;
    clearClassic();
    panel.open=true;
    await classic();
    assert.equal(button("once").disabled,true);
    connect.resolve(true);
    await attempt;
    assert.equal(button("once").disabled,false);
    inventory = () => { throw Error("unavailable"); };
    await button("once").onclick();
    assert.equal(messages.at(-1),"Connection verified.");
    assert.match(list.textContent,/endpoints unavailable/);
    assert.equal(list.querySelectorAll("button").length,0);
  });

  const passed = results.filter(r => r.ok).length;
  console.log(`\n${passed}/${results.length} passed`);
  if (passed !== results.length) process.exitCode = 1;
}

runAll().catch(e => { console.error(e); process.exitCode = 1; });
