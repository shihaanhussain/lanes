"use strict";
/* Hostile review regression tests for web/ fixes-only release.
   Run with LANES_HOME, TEMP, TMP pointing at a local scratch directory:
   node tests/review_pages_test.cjs */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const util = require("node:util");

const ROOT = path.resolve(__dirname, "..");
const WEB = path.join(ROOT, "web");
const readWeb = name => fs.readFileSync(path.join(WEB, name), "utf8");

// --- Minimal DOM & browser stand-ins (same style as tests/web_faults_test.cjs) ---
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
  [util.inspect.custom]() { return `<${this.tagName.toLowerCase()}${this.id ? "#" + this.id : ""}${this.className ? "." + this.className.trim().replace(/\s+/g, ".") : ""}>`; }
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
    // Simulate browser top-layer: when a modal <dialog open> is open, everything outside the topmost open dialog is inert.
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
  getBoundingClientRect() { return { left: 10, top: 10, right: 100, bottom: 40, width: 90, height: 30 }; }
  getClientRects() { return this.hidden ? [] : [this.getBoundingClientRect()]; }
  showModal() { this.open = true; this._attrs.open = ""; }
  close() { this.open = false; delete this._attrs.open; this.onclose?.(); this.dispatchEvent({ type: "close" }); }
  add(opt) { this.options.push(opt); this.children.push(opt); }
  insertAdjacentElement(pos, el) { if (pos === "afterbegin") this.prepend(el); else this.append(el); return el; }
  addEventListener(type, fn, opts) { (this._listeners[type] ??= []).push({ fn, capture: !!(opts === true || opts?.capture) }); }
  removeEventListener(type, fn) { const l = this._listeners[type]; if (l) { const i = l.findIndex(x => x.fn === fn); if (i >= 0) l.splice(i, 1); } }
  dispatchEvent(ev) {
    ev.target ??= this;
    ev.preventDefault ??= () => { ev.defaultPrevented = true; };
    ev.stopPropagation ??= () => { ev._stopped = true; };
    // Capture phase on document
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
  [util.inspect.custom]() { return "[FakeDoc]"; }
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
    set now(v) { now = v; },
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

const flush = async (n = 4) => { for (let i = 0; i < n; i++) await new Promise(r => setImmediate(r)); };

function runExpose(code, ctx, names, filename) {
  const suffix = names.length ? `\n;Object.assign(globalThis, { ${names.join(", ")} });` : "";
  vm.runInNewContext(code + suffix, ctx, filename ? { filename } : undefined);
}

function loadOnphone({ key = "k1", fetch, wakeLock, xhrFactory, confirm = () => true } = {}) {
  const html = readWeb("onphone.html");
  const doc = new FakeDoc();
  doc.body.innerHTML = html.match(/<body>([\s\S]*)<script>/)[1];
  const script = html.match(/<script>([\s\S]*)<\/script>/)[1];
  const timers = makeTimers();
  const storage = new Map(key ? [["lanes-key", key]] : []);
  const xhrs = [];
  class FakeXHR {
    constructor() {
      this.headers = {}; this.upload = {}; this.aborted = false; this.status = 0;
      xhrs.push(this);
      xhrFactory?.(this);
    }
    open(m, url) { this.method = m; this.url = url; }
    setRequestHeader(k, v) { this.headers[k] = v; }
    send(body) { this.body = body; this.onSend?.(body); }
    abort() { this.aborted = true; this.onabort?.(); }
  }
  const ctx = {
    document: doc, window: null, location: { hash: "" }, history: { replaceState() {} },
    navigator: { userAgent: "Android", wakeLock },
    localStorage: { getItem: k => storage.get(k) ?? null, setItem: (k, v) => storage.set(k, String(v)), removeItem: k => storage.delete(k) },
    fetch, XMLHttpRequest: FakeXHR, confirm, AbortController,
    Date: Object.assign(function (...a) { return new Date(...a); }, { now: () => 1_700_000_000_000 + timers.now }),
    ...timers,
  };
  ctx.window = ctx;
  runExpose(script, ctx, ["ask", "forget", "show", "look", "draw", "say"], "onphone.html");
  return { doc, timers, ctx, storage, xhrs };
}

function loadAiProxiesEnv({ tab = "ai", layoutAi = "lanes", layoutPx = "route", call, modal, withAppMount = false } = {}) {
  const appJs = readWeb("app.js");
  const doc = new FakeDoc();
  doc.body.innerHTML = `<div class="app"><div id="sheet"><h1 id="place-title"></h1><div class="scroll"><div class="view on" id="v-ai"><div class="stack"><div id="ai-body" tabindex="-1"></div></div></div><div class="view" id="v-proxies"><div class="stack"><div id="px-body" tabindex="-1"></div></div></div></div></div><div id="layouts-card"><div id="lay-ai"></div><div id="lay-px"></div></div></div><div id="toasts"></div>`;
  const timers = makeTimers();
  const storage = new Map([["lanes-ui-layouts", JSON.stringify({ ai: layoutAi, px: layoutPx })]]);
  const toasts = [];
  const winListeners = {};
  const ctx = {
    document: doc, window: null, tab,
    $: (s, el = doc) => el.querySelector(s),
    $$: (s, el = doc) => el.querySelectorAll(s),
    esc: s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])),
    icon: id => `<svg class="i"><use href="#${id}"/></svg>`,
    setVal: (el, v) => { if (el.dataset.v !== v) { el.dataset.v = v; el.innerHTML = v; } },
    localStorage: { getItem: k => storage.get(k) ?? null, setItem: (k, v) => storage.set(k, String(v)) },
    matchMedia: () => ({ matches: false }),
    performance: { now: () => timers.now },
    CSS: { escape: String },
    ResizeObserver: class { observe() {} },
    addEventListener: (t, fn) => (winListeners[t] ??= []).push(fn),
    removeEventListener() {},
    toast: m => toasts.push(m),
    popMenu: Object.assign(() => {}, { close() {} }),
    modal: modal || (async () => true),
    call,
    ...timers,
  };
  ctx.window = ctx;
  const pollSlice = appJs.slice(appJs.indexOf("const pagePolls"), appJs.indexOf("function toast"));
  const mountSlice = withAppMount
    ? appJs.slice(appJs.indexOf("function mountModal"), appJs.indexOf("function modal("))
    : `function mountModal(bg, cancel, initial) { document.body.append(bg); (initial || bg).focus(); return () => bg.remove(); }`;
  runExpose(
    pollSlice + "\n" + mountSlice + "\n" + readWeb("ai.js") + "\n" + readWeb("proxies.js"),
    ctx,
    ["AI", "PX", "Layouts", "loadAi", "loadProxies", "aiDraw", "pxDraw", "pxTest", "pxWork", "pageWork", "pageContent", "pagePolls", "mountModal"],
    "ai+proxies.js"
  );
  return { doc, timers, ctx, toasts, winListeners };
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

async function runAll() {
  const appJs = readWeb("app.js");
  const styleCss = readWeb("style.css");
  const indexHtml = readWeb("index.html");

  // ========== R01: onphone.html 401 in look() drops its own explanation ==========
  await test("R01", "onphone.html look() shows the 401 revoked message instead of dropping it via lookRev", async () => {
    const { doc } = loadOnphone({
      key: "old-key",
      fetch: async () => ({ ok: false, status: 401, json: async () => ({}) }),
    });
    await flush();
    assert.equal(doc.getElementById("join").hidden, false, "phone returns to join screen on 401");
    assert.equal(doc.getElementById("say").hidden, false, "401 message banner must stay visible on join screen");
    assert.match(doc.getElementById("say").textContent, /no longer knows this phone/i);
  });

  // ========== R02: onphone.html forget/stop during send, 401 on /put, offline send cleanup, stale DOM ==========
  await test("R02", "onphone.html forget/stop during send aborts offer, cleans up state, handles 401 on /put, and clears stale session DOM", async () => {
    // Part A: forget() during pending ask("offer") + immediate re-pair must not leave #send stuck disabled or clobber new session
    const offer1 = deferred();
    let offerSignalAborted = false;
    let phase = "first";
    const env1 = loadOnphone({
      key: "k1",
      fetch: async (url, init) => {
        if (url === "/now") {
          return {
            ok: true, status: 200,
            json: async () => phase === "first"
              ? { pc: "OldPC", game: false, rights: ["mode", "files"], inbox: [{ id: "f1", name: "old.txt", size: 10 }], modes: ["Gaming"], mode: "Gaming", jobs: [] }
              : { pc: "NewPC", game: false, rights: ["files"], inbox: [], modes: [], mode: null, jobs: [] },
          };
        }
        if (url === "/offer") {
          init?.signal?.addEventListener?.("abort", () => { offerSignalAborted = true; offer1.reject(Object.assign(new Error("aborted"), { name: "AbortError" })); });
          return offer1.promise;
        }
        if (url === "/pair") return { ok: true, status: 200, json: async () => ({ key: "k2" }) };
        return { ok: true, status: 200, json: async () => ({}) };
      },
    });
    await flush();
    // Start sending a file (waits on ask("offer"))
    const filesEl = env1.doc.getElementById("files");
    filesEl.onchange({ target: { files: [{ name: "photo.jpg", size: 100 }], value: "" } });
    await flush();
    assert.equal(env1.doc.getElementById("going").hidden, false);
    assert.equal(env1.doc.getElementById("send").disabled, true);
    // Forget during pending offer
    env1.ctx.forget();
    assert.equal(env1.doc.getElementById("going").hidden, true, "forget() must hide #going immediately");
    assert.equal(env1.doc.getElementById("inbox").children.length, 0, "forget() must clear stale #inbox rows");
    assert.equal(env1.doc.getElementById("modes").children.length, 0, "forget() must clear stale #modes buttons");
    assert.equal(offerSignalAborted, true, "forget() must abort in-flight offer fetch");
    // Re-pair immediately as a second session before old offer settles
    phase = "second";
    env1.doc.getElementById("code").value = "12345678";
    env1.doc.getElementById("name").value = "Pixel";
    await env1.doc.getElementById("join-form").onsubmit({ preventDefault() {}, target: env1.doc.getElementById("join-form") });
    await flush();
    assert.equal(env1.doc.getElementById("send").disabled, false, "new session #send must not be stuck disabled by forgotten send");
    assert.equal(env1.doc.getElementById("say").hidden, true, "old aborted offer must not paint stale error onto new session");

    // Part B: 401 during XHR /put forgets session and shows revoked message; forget during XHR /put must NOT overwrite banner with "Stopped."
    const env2 = loadOnphone({
      key: "k1",
      fetch: async url => url === "/now"
        ? { ok: true, status: 200, json: async () => ({ pc: "PC", game: false, rights: ["files"], inbox: [], modes: [], jobs: [] }) }
        : { ok: true, status: 200, json: async () => ({ tickets: ["t1"] }) },
    });
    await flush();
    env2.doc.getElementById("files").onchange({ target: { files: [{ name: "a.bin", size: 50 }], value: "" } });
    await flush();
    assert.equal(env2.xhrs.length, 1);
    env2.xhrs[0].status = 401;
    env2.xhrs[0].onload();
    await flush();
    assert.equal(env2.doc.getElementById("join").hidden, false, "401 on /put must forget session and return to #join");
    assert.match(env2.doc.getElementById("say").textContent, /no longer knows this phone/i);

    // Part C: forget() during XHR /put must not paint "Stopped. 0 of 1 arrived." onto #join
    const env3 = loadOnphone({
      key: "k1",
      fetch: async url => url === "/now"
        ? { ok: true, status: 200, json: async () => ({ pc: "PC", game: false, rights: ["files"], inbox: [], modes: [], jobs: [] }) }
        : { ok: true, status: 200, json: async () => ({ tickets: ["t1"] }) },
    });
    await flush();
    env3.doc.getElementById("files").onchange({ target: { files: [{ name: "b.bin", size: 50 }], value: "" } });
    await flush();
    env3.ctx.say("This PC no longer knows this phone.", true);
    env3.ctx.forget();
    await flush();
    assert.doesNotMatch(env3.doc.getElementById("say").textContent, /Stopped/, "forget() during XHR upload must not overwrite banner with Stopped");

    // Part D: send finishing while hidden must still re-enable #send
    const env4 = loadOnphone({
      key: "k1",
      fetch: async url => url === "/now"
        ? { ok: true, status: 200, json: async () => ({ pc: "PC", game: false, rights: ["files"], inbox: [], modes: [], jobs: [] }) }
        : { ok: true, status: 200, json: async () => ({ tickets: ["t1"] }) },
    });
    await flush();
    env4.doc.getElementById("files").onchange({ target: { files: [{ name: "c.bin", size: 50 }], value: "" } });
    await flush();
    env4.doc.hidden = true;
    env4.doc.dispatchEvent({ type: "visibilitychange" });
    env4.xhrs[0].status = 200;
    env4.xhrs[0].onload();
    await flush();
    assert.equal(env4.doc.getElementById("send").disabled, false, "#send must re-enable after send ends even while phone is locked/hidden");

    // Part E: #leave during send must abort upload immediately without waiting for slow /leave fetch
    const leaveReq = deferred();
    const env5 = loadOnphone({
      key: "k1",
      fetch: async url => {
        if (url === "/leave") return leaveReq.promise;
        if (url === "/offer") return { ok: true, status: 200, json: async () => ({ tickets: ["t1"] }) };
        return { ok: true, status: 200, json: async () => ({ pc: "PC", game: false, rights: ["files"], inbox: [], modes: [], jobs: [] }) };
      },
    });
    await flush();
    env5.doc.getElementById("files").onchange({ target: { files: [{ name: "d.bin", size: 50 }], value: "" } });
    await flush();
    env5.doc.getElementById("leave").onclick();
    await flush();
    assert.equal(env5.xhrs[0].aborted, true, "clicking Forget this PC must abort active upload immediately even on slow Wi-Fi");
    assert.equal(env5.doc.getElementById("join").hidden, false, "clicking Forget this PC must switch to #join immediately");
  });

  // ========== R03: onphone.html wakeLock re-acquired on unlock during active send ==========
  await test("R03", "onphone.html re-acquires screen wake lock when phone unlocks during an active file send", async () => {
    let lockCalls = 0, releases = 0;
    const wakeLock = { request: async () => { lockCalls++; return { released: false, async release() { this.released = true; releases++; } }; } };
    const env = loadOnphone({
      key: "k1", wakeLock,
      fetch: async url => url === "/now"
        ? { ok: true, status: 200, json: async () => ({ pc: "PC", game: false, rights: ["files"], inbox: [], modes: [], jobs: [] }) }
        : { ok: true, status: 200, json: async () => ({ tickets: ["t1"] }) },
    });
    await flush();
    env.doc.getElementById("files").onchange({ target: { files: [{ name: "big.mp4", size: 5000 }], value: "" } });
    await flush();
    assert.equal(lockCalls, 1, "wake lock acquired on send start");
    // Phone locks then unlocks mid-upload
    env.doc.hidden = true; env.doc.dispatchEvent({ type: "visibilitychange" });
    env.doc.hidden = false; env.doc.dispatchEvent({ type: "visibilitychange" });
    await flush();
    assert.equal(lockCalls, 2, "wake lock must be re-acquired when phone unlocks during an active upload");
    env.xhrs[0].status = 200; env.xhrs[0].onload();
    await flush();
    assert.ok(releases >= 1, "wake lock released when upload finishes");
  });

  // ========== R04: onphone.html slow Wi-Fi list() redraw re-enabling in-flight button & volume snap-back ==========
  await test("R04", "onphone.html keeps in-flight job/mode buttons disabled across poll redraws and holds volume slider until /volume settles", async () => {
    let pct = 20, vol = 30, holdCalls = 0, modeCalls = 0;
    const holdD = deferred(), modeD = deferred(), volD = deferred();
    const env = loadOnphone({
      key: "k1",
      fetch: async url => {
        if (url === "/hold") { holdCalls++; return holdD.promise; }
        if (url === "/mode") { modeCalls++; return modeD.promise; }
        if (url === "/volume") return volD.promise;
        return {
          ok: true, status: 200,
          json: async () => ({
            pc: "PC", game: false, rights: ["mode", "sound", "downloads"],
            inbox: [], modes: ["Gaming", "Focus"], mode: null,
            sound: { can: "pause", title: "Track", artist: "Art", volume: vol },
            jobs: [{ id: "j1", title: "Ubuntu.iso", state: "running", pct }],
          }),
        };
      },
    });
    await flush();
    // 1. Click Pause on download, then poll ticks pct from 20 -> 25 while /hold is still in flight
    const pauseBtn = env.doc.querySelector("#jobs button");
    pauseBtn.click();
    assert.equal(holdCalls, 1);
    pct = 25;
    await env.ctx.look();
    const redrawnPause = env.doc.querySelector("#jobs button");
    assert.equal(redrawnPause.disabled, true, "Pause button must remain disabled across poll redraw while /hold is in flight");
    redrawnPause.click();
    assert.equal(holdCalls, 1, "clicking redrawn Pause button while /hold is in flight must not duplicate request");
    holdD.resolve({ ok: true, status: 200, json: async () => ({}) });
    await flush();

    // 2. Click Mode A, then try clicking Mode B while /mode is still in flight
    const modeBtns = env.doc.querySelectorAll("#modes button");
    modeBtns[0].click();
    modeBtns[1].click();
    assert.equal(modeCalls, 1, "clicking second mode while first /mode is in flight must not send concurrent /mode");
    modeD.resolve({ ok: true, status: 200, json: async () => ({}) });
    await flush();

    // 3. Drag volume to 80% on slow Wi-Fi (>2.5s); poll at 3s must not snap slider back to 30% before /volume finishes
    const slider = env.doc.getElementById("vol");
    slider.value = "80";
    slider.onchange({ target: slider });
    env.timers.now += 3000;
    await env.ctx.look();
    assert.equal(slider.value, "80", "slow /volume must hold slider at 80 instead of snapping back to 30");
    vol = 80;
    volD.resolve({ ok: true, status: 200, json: async () => ({}) });
    await flush();
  });

  // ========== R05: aiAsk while another <dialog open> or #tools is open ==========
  await test("R05", "aiAsk does not render inline behind <dialog open>/#tools, and modal mounts above top-layer <dialog open>", async () => {
    const { doc, ctx } = loadAiProxiesEnv({
      tab: "ai", layoutAi: "diary", withAppMount: true,
      call: async fn => fn === "ai_state"
        ? { on: true, apps: [{ id: "claude", name: "Claude", lanes: { search: "ask" }, seen: 1, here: true }], actions: { search: "Search" }, fixed: [], log: [], setup: {}, error: "" }
        : true,
    });
    await ctx.loadAi();
    // 1. Open a native <dialog open> (like Quick controls #quick) while on AI Diary
    const quick = doc.createElement("dialog");
    quick.id = "quick";
    doc.body.append(quick);
    quick.showModal();
    ctx.window.aiAsk({ id: "q1", app: "Claude", title: "Move files?", rows: [["Folder", "Downloads"]], yes: "Move", seconds: 30 });
    assert.equal(doc.querySelector(".ai-wait"), null, "aiAsk must not render inline behind an open <dialog>");
    const askModal = doc.querySelector(".ai-ask");
    assert.ok(askModal, "aiAsk must open as a modal when a native <dialog> is open");
    assert.ok(askModal.closest("dialog[open]"), "modal mounted over an open <dialog> must sit in a top-layer <dialog open> so it is reachable");
    assert.ok(askModal.contains(doc.activeElement) || doc.activeElement === askModal, "focus must actually land inside aiAsk above the open <dialog>");
    ctx.AI.shut(false);
    quick.close();

    // 2. Open All tools (#tools -> .app.tools-on) while on AI Diary
    doc.querySelector(".app").classList.add("tools-on");
    doc.getElementById("sheet").inert = true;
    ctx.window.aiAsk({ id: "q2", app: "Claude", title: "Run tidy?", rows: [], yes: "Tidy", seconds: 30 });
    assert.equal(doc.querySelector(".ai-wait"), null, "aiAsk must not render inline inside hidden/inert #sheet when All tools is open");
    assert.ok(doc.querySelector(".ai-ask"), "aiAsk must open as a modal when All tools is open");
    ctx.AI.shut(false);

    // 3. mountModal with null activeElement must not crash on close
    doc.activeElement = null;
    const bg = doc.createElement("div"); bg.className = "modal-bg";
    const off = ctx.mountModal(bg, () => off());
    assert.doesNotThrow(() => off(), "mountModal unmount must not throw when previous activeElement was null");
  });

  // ========== R06: aiAsk arriving while document.hidden must wait 600ms AFTER becoming visible ==========
  await test("R06", "aiAsk arriving while hidden keeps Yes disabled for 600ms after the window becomes visible", async () => {
    const calls = [];
    const { doc, timers, ctx } = loadAiProxiesEnv({
      tab: "overview",
      call: async (fn, ...a) => { calls.push([fn, ...a]); return true; },
    });
    doc.hidden = true;
    ctx.window.aiAsk({ id: "q-hid", app: "Claude", title: "Tidy?", rows: [], yes: "Tidy", seconds: 30 });
    timers.advance(2000);
    const yesBtn = doc.querySelector('[data-a="1"]');
    assert.equal(yesBtn.disabled, true, "Yes button must stay disabled while window remains hidden past 600ms");
    // Now user brings Lanes to front at t = 2000ms
    doc.hidden = false;
    doc.dispatchEvent({ type: "visibilitychange" });
    assert.equal(yesBtn.disabled, true, "Yes button must still be disabled at 0ms after becoming visible");
    // Clicking 100ms after visibility must be rejected
    timers.advance(100);
    await ctx.AI.shut(true, { isTrusted: true, detail: 1 });
    assert.equal(calls.filter(c => c[0] === "ai_answer").length, 0, "Yes must be rejected within 600ms of becoming visible");
    // After 600ms visible, Yes unlocks and works
    timers.advance(500);
    assert.equal(yesBtn.disabled, false, "Yes button unlocks 600ms after becoming visible");
    await ctx.AI.shut(true, { isTrusted: true, detail: 1 });
    assert.deepEqual(calls.find(c => c[0] === "ai_answer"), ["ai_answer", "q-hid", true]);
  });

  // ========== R07: aiAsk in Diary promoted when leaving Diary/tab; held Space blocked; Stop AI apps failure still answers false ==========
  await test("R07", "aiAsk promotes inline Diary prompt when leaving Diary or AI tab, blocks held Space release, and answers false if ai_switch fails", async () => {
    const calls = [];
    let failSwitch = false;
    const { doc, timers, ctx } = loadAiProxiesEnv({
      tab: "ai", layoutAi: "diary",
      call: async (fn, ...a) => {
        calls.push([fn, ...a]);
        if (fn === "ai_state") return { on: true, apps: [{ id: "claude", name: "Claude", lanes: { search: "ask" }, seen: 1, here: true }], actions: { search: "Search" }, fixed: [], log: [], setup: {}, error: "" };
        if (fn === "ai_switch" && failSwitch) return "Couldn't turn off.";
        return true;
      },
    });
    await ctx.loadAi();
    // 1. Inline Diary prompt promoted to modal when switching layout to Three lanes
    ctx.window.aiAsk({ id: "q-diary1", app: "Claude", title: "Move?", rows: [], yes: "Move", seconds: 30 });
    assert.ok(doc.querySelector(".ai-wait"), "starts inline in Diary");
    ctx.Layouts.set("ai", "lanes");
    assert.ok(doc.querySelector(".ai-ask"), "switching layout away from Diary must promote active inline prompt to modal instead of losing it");
    ctx.AI.shut(false);
    await flush();

    // 2. Inline Diary prompt promoted when leaving AI tab
    ctx.Layouts.set("ai", "diary");
    ctx.window.aiAsk({ id: "q-diary2", app: "Claude", title: "Move2?", rows: [], yes: "Move", seconds: 30 });
    assert.ok(doc.querySelector(".ai-wait"));
    ctx.tab = "overview";
    ctx.pagePolls.forEach(u => u());
    assert.ok(doc.querySelector(".ai-ask"), "leaving AI tab with an active inline Diary prompt must promote it to modal");

    // 3. Holding Space (repeat keydown) followed by keyup + trusted click must NOT accept Yes
    timers.advance(700);
    const yesBtn = doc.querySelector('[data-a="1"]');
    yesBtn.focus();
    yesBtn.dispatchEvent({ type: "keydown", key: " ", repeat: true, isTrusted: true });
    const upOk = yesBtn.dispatchEvent({ type: "keyup", key: " ", isTrusted: true });
    assert.equal(upOk, false, "keyup after repeated Space keydown on Yes must be prevented");
    yesBtn.click({ isTrusted: true, detail: 0 });
    assert.equal(calls.filter(c => c[0] === "ai_answer" && c[1] === "q-diary2" && c[2] === true).length, 0, "click triggered by releasing held Space must not accept Yes");

    // 4. Stop AI apps failing must still send ai_answer(id, false) so backend request does not hang
    failSwitch = true;
    await ctx.AI.shut("off", { isTrusted: true, detail: 1 });
    await flush();
    assert.ok(calls.some(c => c[0] === "ai_answer" && c[1] === "q-diary2" && c[2] === false), "failed ai_switch(false) must still send ai_answer(id, false)");
  });

  // ========== R08: pxTest must not silently lock entire Proxies page (blocking Everything direct), and aiDo.copy must not lock AI page ==========
  await test("R08", "pxTest does not lock Proxies clicks (Everything direct still works during a slow test) and form buttons disable during px_save", async () => {
    const testD = deferred(), saveD = deferred();
    const calls = [];
    const { doc, ctx } = loadAiProxiesEnv({
      tab: "proxies", layoutPx: "route",
      call: async (fn, ...a) => {
        calls.push([fn, ...a]);
        if (fn === "px_state") return { proxies: [{ id: "p1", name: "SlowProxy", kind: "http", host: "1.2.3.4", port: 8080, stuck: "Timed out", said: null }], use: { apps: "p1", downloads: "", torrents: "" }, lost: false, other: false };
        if (fn === "px_test") return testD.promise;
        if (fn === "px_save") return saveD.promise;
        return "";
      },
    });
    await ctx.loadProxies();
    // Click Test on the slow proxy
    doc.querySelector('[data-do="test"]').click();
    await flush();
    assert.equal(ctx.PX.saving, false, "pxTest must not set PX.saving=true and freeze the entire Proxies page");
    // While px_test is still hanging (10-15s), click "Everything direct" in the stuck-proxy banner!
    doc.querySelector('[data-do="direct"]').click();
    await flush();
    assert.ok(calls.some(c => c[0] === "px_use" && c[1] === "apps" && c[2] === ""), "Everything direct must work immediately while a slow proxy test is running");
    testD.resolve({ ok: false, why: "Timed out" });
    await flush();

    // Form submit must disable submit button while px_save is in flight
    doc.querySelector('[data-do="add"]').click();
    doc.getElementById("px-at").value = "proxy.example:8080";
    const form = doc.querySelector(".px-form");
    const submitBtn = doc.querySelector('.px-form [type="submit"]');
    form.dispatchEvent({ type: "submit" });
    assert.equal(submitBtn.disabled, true, "submit button must be disabled while px_save is in flight");
    saveD.resolve({ error: "Bad host" });
    await flush();
    assert.equal(submitBtn.disabled, false, "submit button must re-enable after px_save returns an error");
  });

  // ========== R09: pageContent focus on disabled/pre/dd/duplicate & scroll container .scroll ==========
  await test("R09", "pageContent preserves <pre>/<dd>/duplicate button focus, avoids focusing disabled controls, and scrolls .scroll", async () => {
    let aiState = { on: true, apps: [{ id: "claude", name: "Claude", lanes: { search: "ask" }, seen: 1, here: true }], actions: { search: "Search" }, fixed: [], log: [{ t: 10, app: "Claude", did: "Search", end: "Done", sent: [] }], setup: { claude: "npx lanes" }, error: "" };
    const { doc, ctx } = loadAiProxiesEnv({
      tab: "ai", layoutAi: "diary", layoutPx: "route",
      call: async fn => fn === "ai_state" ? aiState : { proxies: [{ id: "p1", name: "Lon", kind: "http", host: "1.2.3.4", port: 8080, stuck: "Down", said: null }], use: { apps: "p1", downloads: "", torrents: "" }, lost: false, other: false },
    });
    await ctx.loadAi();
    // 1. Incoming inline Diary question scrolls .scroll (not #v-ai) to top
    const sc = doc.querySelector(".scroll");
    sc.scrollTop = 420;
    aiState = { ...aiState, ask: { id: "q-sc" } };
    ctx.window.aiAsk({ id: "q-sc", app: "Claude", title: "Run?", rows: [["Path", "C:\\very\\long\\path"]], yes: "Allow", seconds: 30 });
    assert.equal(sc.scrollTop, 0, "incoming inline Diary question must scroll #sheet .scroll to top");

    // 2. Focus on <dd tabindex="0"> in Diary must survive a poll redraw (not jump to "Don't" button!)
    const dd = doc.querySelector(".ai-wait dd");
    dd.focus();
    dd.scrollTop = 35;
    assert.equal(doc.activeElement, dd);
    aiState = { ...aiState, log: [...aiState.log, { t: 20, app: "Claude", did: "PC", end: "Done", sent: [] }] };
    await ctx.loadAi();
    assert.equal(doc.activeElement.tagName, "DD", "poll redraw must keep focus on <dd tabindex='0'>, not jump to Don't button");
    assert.equal(doc.activeElement.scrollTop, 35, "poll redraw must preserve <dd> scroll position");
    aiState = { ...aiState, ask: null };
    ctx.AI.shut(false);

    // 3. Focus on <pre tabindex="0"> in lines view survives redraw
    ctx.AI.work = "lines"; ctx.aiDraw();
    const pre = doc.querySelector("#ai-body pre");
    pre.focus();
    aiState = { ...aiState, apps: [{ ...aiState.apps[0], seen: 2 }] };
    ctx.aiDraw();
    assert.equal(doc.activeElement.tagName, "PRE", "redraw must keep focus on <pre tabindex='0'>");

    // 4. Focus on a button that becomes disabled on redraw must fall back to an enabled control or container (not body)
    ctx.AI.work = "add"; ctx.aiDraw();
    const connBtn = doc.querySelector('[data-do="connect"][data-id="claude"]');
    connBtn.focus();
    aiState = { ...aiState, error: "Port unavailable" };
    ctx.aiDraw();
    assert.notEqual(doc.activeElement, doc.body, "pageContent must not drop focus to document.body when matched button becomes disabled");
    assert.equal(doc.activeElement.disabled, false, "fallback focus target must not be disabled");

    // 5. Duplicate data-do="test" data-id="p1" in PX_PAGE.route() keeps focus on the 2nd button (proxy list row, not banner)
    ctx.tab = "proxies";
    await ctx.loadProxies();
    const tests = doc.querySelectorAll('#px-body [data-do="test"][data-id="p1"]');
    assert.equal(tests.length, 2, "route view has Test in alert banner and in proxy list");
    tests[1].focus();
    ctx.pageContent(doc.getElementById("px-body"), doc.getElementById("px-body").innerHTML + " ");
    const afterTests = doc.querySelectorAll('#px-body [data-do="test"][data-id="p1"]');
    assert.equal(doc.activeElement, afterTests[1], "pageContent must keep focus on the same occurrence of a duplicated data-do/data-id button");
  });

  // ========== R10: renderJobs focus fallback on removal & busy lock preserved across rowsDiff ==========
  await test("R10", "renderJobs moves focus when focused row disappears and keeps in-flight job buttons disabled across rowsDiff", async () => {
    const doc = new FakeDoc();
    doc.body.innerHTML = `<button id="add-prog"></button><table id="jobs"><tbody></tbody></table><div id="jobs-empty"></div><div id="toasts"></div>`;
    const endD = deferred();
    let endCalls = 0;
    const slice = appJs.slice(appJs.indexOf("const $ ="), appJs.indexOf("// ---------- sparklines"))
      + "\n" + appJs.slice(appJs.indexOf("function rowsDiff"), appJs.indexOf("function renderSettings"))
      + "\n" + appJs.slice(appJs.indexOf("const ACTS ="), appJs.indexOf("// ---------- \"right now\""))
      + "\nObject.assign(globalThis, { setS: v => { S = v; }, setApi: v => { api = v; } });";
    const ctx = { document: doc, window: null, modal: async () => true, updateVib() {}, renderTiles() {}, loadMouse() {}, loadSmooth() {}, addEventListener() {}, removeEventListener() {}, ...makeTimers() };
    ctx.window = ctx;
    vm.runInNewContext(slice, ctx);
    ctx.setApi({ end_job: () => { endCalls++; return endD.promise; }, pause_job: () => { endCalls++; return endD.promise; } });
    ctx.setS({ jobs: [
      { id: "j1", state: "Running", kind: "app", ram: "1.0 GB", cmd: "a.exe", running: true, heavy: false },
      { id: "j2", state: "Running", kind: "app", ram: "2.0 GB", cmd: "b.exe", running: true, heavy: false },
    ] });
    ctx.renderJobs();

    // 1. Click Pause on j1, then a 1s RAM redraw fires via rowsDiff while pause_job is still in flight
    const p1 = doc.querySelector('tr[data-id="j1"] [data-job="pause"]');
    p1.focus();
    p1.click();
    assert.equal(endCalls, 1);
    ctx.setS({ jobs: [
      { id: "j1", state: "Running", kind: "app", ram: "1.3 GB", cmd: "a.exe", running: true, heavy: false },
      { id: "j2", state: "Running", kind: "app", ram: "2.0 GB", cmd: "b.exe", running: true, heavy: false },
    ] });
    ctx.renderJobs();
    const p1After = doc.querySelector('tr[data-id="j1"] [data-job="pause"]');
    assert.equal(p1After.disabled, true, "in-flight Queue button must remain disabled after rowsDiff redraws the row");
    p1After.click();
    assert.equal(endCalls, 1, "clicking redrawn button during in-flight job action must not run pause_job twice");
    endD.resolve("");
    await flush();

    // 2. When focused row j1 disappears, focus moves to j2 instead of dropping to document.body
    doc.querySelector('tr[data-id="j1"] [data-job="end"]').focus();
    ctx.setS({ jobs: [{ id: "j2", state: "Running", kind: "app", ram: "2.0 GB", cmd: "b.exe", running: true, heavy: false }] });
    ctx.renderJobs();
    assert.equal(doc.activeElement.closest("tr")?.dataset.id, "j2", "removing focused job row must move focus to remaining row");

    // 3. When last job row disappears, focus moves to #add-prog instead of document.body
    ctx.setS({ jobs: [] });
    ctx.renderJobs();
    assert.equal(doc.activeElement.id, "add-prog", "removing last job row must move focus to #add-prog");
  });

  // ========== R11: #su startup checkbox & wireMonitors buttons must not stay disabled on error ==========
  await test("R11", "Startup app switch (#su) and Monitors look/restore/plain buttons recover when API call fails", async () => {
    const unhandled = [];
    const onRej = e => unhandled.push(e);
    process.on("unhandledRejection", onRej);
    try {
      // 1. #su startup switch in app.js
      const suBlock = appJs.slice(appJs.indexOf('// startup apps'), appJs.indexOf('$("#dr-check")'));
      const doc1 = new FakeDoc();
      doc1.body.innerHTML = `<table id="su"><tbody><tr data-id="app1"><td><input type="checkbox" data-su></td></tr></tbody></table>`;
      const ctx1 = {
        document: doc1, window: null,
        $: (s, e = doc1) => e.querySelector(s),
        call: async () => { throw new Error("bridge error"); },
        toast() {}, loadStartup() {},
      };
      ctx1.window = ctx1;
      vm.runInNewContext(suBlock, ctx1);
      const chk = doc1.querySelector("[data-su]");
      chk.checked = true;
      chk.dispatchEvent({ type: "change" });
      await flush();
      assert.equal(chk.disabled, false, "#su checkbox must not stay permanently disabled when startup_set rejects");
      assert.equal(chk.checked, false, "#su checkbox must revert checked state when startup_set rejects");

      // 2. wireMonitors look / restore / plain buttons
      const monBlock = appJs.slice(appJs.indexOf("// ---------- Monitors ----------"), appJs.indexOf("// ---------- graphics memory nearly full"));
      const doc2 = new FakeDoc();
      doc2.body.innerHTML = `<div id="mon-list"></div>`;
      const ctx2 = {
        document: doc2, window: null, tab: "monitors",
        $: (s, e = doc2) => e.querySelector(s), $$: (s, e = doc2) => e.querySelectorAll(s),
        esc: s => String(s ?? ""), icon: () => "",
        call: async () => { throw new Error("DDC fail"); },
        busy: async (b, fn) => { if (b.disabled) return; b.disabled = true; try { return await fn(); } finally { b.disabled = false; } },
        toast() {}, modal: async () => null, ...makeTimers(),
      };
      ctx2.window = ctx2;
      runExpose(monBlock, ctx2, ["MON", "renderMonitors", "wireMonitors"]);
      ctx2.MON.list = [{
        id: "m1", name: "Dell", ok: true, changed: true, look: null,
        controls: {}, choices: {},
        looks: [{ name: "Warm", values: { warmth: 4500 }, custom: false }],
        layer: { ok: true, on: true, strength: 1, v: { warmth: 6500, gamma: 2.2, shadows: 0, punch: 0, dim: 0, red: 100, green: 100, blue: 100 } },
      }];
      ctx2.wireMonitors();
      ctx2.renderMonitors();
      for (const sel of ['[data-look="Warm"]', '[data-mon="restore"]', '[data-mon="plain"]']) {
        const btn = doc2.querySelector(sel);
        btn.click();
        await flush();
        assert.equal(btn.disabled, false, `Monitors button ${sel} must not stay disabled after API failure`);
      }
      assert.equal(doc2.querySelector("[data-profile]"), null, "profile controls start hidden");
      const calls = [], notices = [];
      let profileRows = [{ name: "Evening", connected: 0, total: 2 }];
      ctx2.call = async (method, value) => {
        calls.push([method, value]);
        if (method === "mon_profile_state") return { screens: ctx2.MON.list, profiles: profileRows, can_save: true };
        if (method === "mon_profile_apply") return { applied: 1, partial: 0, failed: 0, missing: 1 };
        return true;
      };
      ctx2.toast = msg => notices.push(msg);
      ctx2.MON.profiles = profileRows;
      ctx2.MON.canSave = true;
      ctx2.renderMonitors();
      assert.equal(doc2.querySelector('[data-profile="apply"]'), null, "no Apply without an available display");
      doc2.querySelector('[data-profile="remove"]').click();
      await flush();
      assert.deepEqual(calls, [], "Cancel keeps the profile");

      ctx2.modal = async ({ fields }) => { assert.equal(fields[0].label, "Name"); return ["  Desk  "]; };
      profileRows = [{ name: "Desk", connected: 1, total: 2 }];
      doc2.querySelector('[data-profile="save"]').click();
      await flush();
      assert.deepEqual(calls[0], ["mon_profile_save", "Desk"]);
      const apply = doc2.querySelector('[data-profile="apply"]');
      assert.equal(apply.getAttribute("aria-label"), "Apply profile Desk");
      apply.click();
      await flush();
      assert.deepEqual(calls[2], ["mon_profile_apply", "Desk"]);
      assert.match(notices.at(-1), /1 applied.*1 unavailable/);

      ctx2.modal = async () => [];
      const remove = deferred(), stale = deferred();
      const screens = ctx2.MON.list;
      let statusCalls = 0;
      ctx2.call = async (method, value) => {
        calls.push([method, value]);
        if (method === "mon_profile_remove") return remove.promise;
        assert.equal(method, "mon_profile_state");
        return ++statusCalls === 1 ? stale.promise : {screens, profiles: [], can_save: true};
      };
      doc2.querySelector('[data-profile="remove"]').click();
      await flush();
      assert.deepEqual(calls[4], ["mon_profile_remove", "Desk"]);
      doc2.querySelector("#mon-again").click();
      await flush();
      assert.equal(statusCalls, 1);
      remove.resolve(true);
      await flush();
      stale.resolve({screens, profiles: profileRows, can_save: true});
      await flush();
      assert.equal(doc2.querySelector('[data-profile="remove"]') === null, true, "stale refresh must not resurrect a removed profile");
      assert.equal(statusCalls, 2);
      assert.equal(notices.at(-1), "Monitor profile removed.");
      assert.equal(unhandled.length, 0, "failed API calls must not leave unhandled rejections");
    } finally {
      process.off("unhandledRejection", onRej);
    }
  });

  // ========== R12: controls_v2.js setDis must not re-enable a button that is currently inside once() ==========
  await test("R12", "controls_v2.js setDis keeps an in-flight once() button disabled during concurrent refresh", async () => {
    const doc = new FakeDoc();
    doc.body.innerHTML = `<button id="hw-refresh"></button><button id="hw-charge-cons"></button><span id="hw-charge-status"></span>`;
    const chargeD = deferred();
    let chargeCalls = 0;
    const ctx = {
      document: doc, window: null, addEventListener() {},
      pywebview: {
        api: {
          charge_mode: () => { chargeCalls++; return chargeD.promise; },
          hardware_summary: async () => ({ charge: { supported: true, mode: "normal", conservation: false, rapid: false } }),
        },
      },
    };
    ctx.window = ctx;
    runExpose(readWeb("controls_v2.js"), ctx, ["ControlsV2"]);
    doc.dispatchEvent({ type: "DOMContentLoaded" });
    const btn = doc.getElementById("hw-charge-cons");
    btn.click();
    assert.equal(btn.disabled, true);
    assert.equal(chargeCalls, 1);
    // Concurrent hardware refresh completes while charge_mode is still in flight
    await ctx.ControlsV2.loadHardware();
    assert.equal(btn.disabled, true, "setDis(btn, false) during refresh must not re-enable a button whose once() action is still running");
    chargeD.resolve({});
    await flush();
    assert.equal(btn.disabled, false, "button re-enables once its action completes");
  });

  // ========== R13: files.js FX.seq must not drop loadFiles / fxPoll files_places when user selects or types ==========
  await test("R13", "files.js loadFiles and post-job files_places refresh are not dropped by selection or search input", async () => {
    const doc = new FakeDoc();
    doc.body.innerHTML = `<div class="app"><div id="v-files"><div id="fx-tabs"></div><div id="fx-places"></div><div id="fx-cols"></div><div id="fx-hits" hidden></div><aside id="fx-view"></aside><div id="fx-foot"></div><input id="fx-q"></div></div>`;
    const places1 = deferred(), places2 = deferred();
    let placesN = 0, lookCalls = 0;
    const samplePlaces = (free) => ({ home: "C:\\U", folders: [{ name: "Docs", path: "C:\\Docs" }], drives: [{ name: "C:", path: "C:\\", free }], tags: [], tabs: [] });
    const ctx = {
      document: doc, window: null, S: {}, tab: "files",
      $: (s, e = doc) => e.querySelector(s), $$: (s, e = doc) => e.querySelectorAll(s),
      esc: s => String(s ?? ""), icon: () => "", setVal: (e, v) => { if (e.dataset.v !== v) { e.dataset.v = v; e.innerHTML = v; } },
      fmtB: b => `${b} B`, toast() {}, modal: async () => null, popMenu() {}, busy: async (b, fn) => fn(),
      api: { files_picture: async () => "" },
      IntersectionObserver: class { observe() {} unobserve() {} disconnect() {} },
      addEventListener() {}, ...makeTimers(),
      call: async fn => {
        if (fn === "files_places") return (++placesN === 1 ? places1.promise : places2.promise);
        if (fn === "files_look") { lookCalls++; return { path: "C:\\Docs", name: "Docs", items: [{ path: "C:\\Docs\\a.txt", name: "a.txt", kind: "doc", ext: "txt", size: 1, mtime: 1, dir: false, tags: [] }] }; }
        if (fn === "files_preview") return { name: "a.txt", kind: "doc", size: 1, mtime: 1, tags: [] };
        if (fn === "files_job") return { running: false, id: 7, what: "Copying", said: "Copied 1 item." };
        return {};
      },
    };
    ctx.window = ctx;
    const pollSlice = appJs.slice(appJs.indexOf("const pagePolls"), appJs.indexOf("function toast"));
    runExpose(pollSlice + "\n" + readWeb("files.js"), ctx, ["FX", "loadFiles", "fxPick", "fxJob"]);

    // 1. User types in #fx-q while initial files_places is still loading: must not crash and must not drop initial loadFiles!
    const loadP = ctx.loadFiles();
    const q = doc.getElementById("fx-q");
    q.value = "a";
    assert.doesNotThrow(() => q.dispatchEvent({ type: "input" }), "typing in #fx-q before files_places arrives must not crash");
    places1.resolve(samplePlaces(1000));
    await loadP;
    assert.ok(ctx.FX.p, "loadFiles must not drop the only files_places answer");
    assert.ok(lookCalls >= 1, "loadFiles must load initial folder after files_places arrives");

    // 2. Post-job refresh: job finishes -> starts files_places; user selects a file while it's in flight -> must NOT drop refresh!
    const looksBefore = lookCalls;
    ctx.FX.follow = true;
    await ctx.fxJob();
    ctx.fxPick("C:\\Docs\\a.txt");
    places2.resolve(samplePlaces(2048 * 1024 * 1024));
    await flush();
    assert.equal(ctx.FX.p.drives[0].free, 2048 * 1024 * 1024, "selecting a file must not drop post-job files_places update");
    assert.ok(lookCalls > looksBefore, "selecting a file must not drop post-job folder refresh");
  });

  // ========== R14: appreport.js error recovery & tune.js tab re-entry not dropping fresh scan ==========
  await test("R14", "appreport.js recovers from a failed poll instead of sticking on Reading, and tune.js non-fresh load does not drop an in-flight fresh scan", async () => {
    const unhandled = [];
    const onRej = e => unhandled.push(e);
    process.on("unhandledRejection", onRej);
    try {
      // 1. appreport.js: transient error must not stick permanently on "Reading…"
      const docAr = new FakeDoc();
      docAr.body.innerHTML = `<div class="app"></div>`;
      const timersAr = makeTimers();
      let arCalls = 0;
      const ctxAr = {
        document: docAr, window: null,
        $: (s, e = docAr) => e.querySelector(s), esc: s => String(s ?? ""), fmtB: b => `${b} B`,
        call: async () => {
          if (++arCalls === 1) throw new Error("bridge blip");
          return { loading: [], startup: [], services: [], tasks: [], commands: [], automation: [], scripts: [], plugins: [], links: [], ports: [], publisher: "Acme" };
        },
        mountModal: (bg) => { docAr.body.append(bg); return () => bg.remove(); },
        ...timersAr,
      };
      ctxAr.window = ctxAr;
      vm.runInNewContext(readWeb("appreport.js"), ctxAr);
      ctxAr.openReport("app1", "MyApp");
      await flush();
      assert.ok(timersAr.active.size > 0 || !/Reading/.test(docAr.querySelector(".ar-body").textContent), "appreport must either retry or show an error instead of sticking on Reading… forever");
      timersAr.runAll();
      await flush();
      assert.match(docAr.querySelector(".ar-body").innerHTML, /Acme/, "appreport retries and renders once bridge answers");
      assert.equal(unhandled.length, 0, "appreport must catch bridge rejections cleanly");

      // 2. tune.js: tab re-entry loadTune(false) must not cancel an in-flight fresh loadTune(true)
      const docTn = new FakeDoc();
      docTn.body.innerHTML = `<span id="tn-sub"></span><button id="tn-again"></button><button id="tn-measure"></button><div id="tn-body"></div>`;
      const freshD = deferred();
      const ctxTn = {
        document: docTn, window: null,
        $: (s, e = docTn) => e.querySelector(s), $$: (s, e = docTn) => e.querySelectorAll(s),
        esc: s => String(s ?? ""), toast() {}, goTab() {},
        call: (fn, fresh) => fresh ? freshD.promise : Promise.resolve({ partial: false, undo: [], leave: [], rows: [{ id: "old", state: "do", title: "CachedOld", now: "Off", why: "", gain: "some", act: "", steps: [] }] }),
      };
      ctxTn.window = ctxTn;
      runExpose(readWeb("tune.js"), ctxTn, ["TN", "loadTune"]);
      const pFresh = ctxTn.loadTune(true);
      await ctxTn.loadTune(false); // user leaves and returns to PC tab
      freshD.resolve({ partial: false, undo: [], leave: [], rows: [{ id: "new", state: "do", title: "FreshScan", now: "Off", why: "", gain: "big", act: "", steps: [] }] });
      await pFresh;
      assert.match(docTn.getElementById("tn-body").innerHTML, /FreshScan/, "cached tab re-entry loadTune(false) must not drop an in-flight fresh scan");
    } finally {
      process.off("unhandledRejection", onRej);
    }
  });

  // ========== R15: 150%/200% zoom fixed-height clipping left behind in diff ==========
  await test("R15", "Text controls do not override min-height with fixed height rules that clip at 150%/200% zoom", async () => {
    assert.doesNotMatch(styleCss, /\.btn\.sm\.danger\s*\{[^}]*(?<![a-z-])height:\s*28px/, ".btn.sm.danger must use min-height: 28px instead of overriding .btn.sm with fixed height: 28px");
    assert.doesNotMatch(styleCss, /#vib-apps\s+select\.field\s*\{[^}]*(?<![a-z-])height:\s*30px/, "#vib-apps select.field must not keep fixed height: 30px alongside min-height: 30px");
    assert.doesNotMatch(indexHtml, /id="du-min"[^>]*style="[^"]*(?<![a-z-])height:\s*30px/, "#du-min must use min-height:30px instead of inline height:30px");
    assert.doesNotMatch(styleCss, /\.policy-field\s+input\s*\{[^}]*(?<![a-z-])height:\s*32px/, ".policy-field input must use min-height: 32px");
    assert.doesNotMatch(styleCss, /\.policy-field\s+select\s*\{[^}]*(?<![a-z-])height:\s*32px/, ".policy-field select must use min-height: 32px");
    assert.doesNotMatch(styleCss, /:is\(#ap-side,\s*#tr-side\)\s+button\s*\{[^}]*(?<![a-z-])height:\s*36px/, "Apps/Torrents sidebar buttons must use min-height: 36px");
    assert.doesNotMatch(styleCss, /#pill\s*\{[^}]*(?<![a-z-])height:\s*30px/, "#pill must use min-height: 30px");
    assert.doesNotMatch(styleCss, /\.nchip,\s*\.nchip:hover\s*\{[^}]*(?<![a-z-])height:\s*24px/, ".nchip must use min-height: 24px");
    assert.doesNotMatch(styleCss, /#srch-all\s*\{[^}]*(?<![a-z-])height:\s*46px/, "#srch-all must use min-height: 46px");
    assert.doesNotMatch(styleCss, /\.pin\s*\{[^}]*(?<![a-z-])height:\s*28px/, ".pin must use min-height: 28px");
    assert.doesNotMatch(styleCss, /\.fx-ren\s*\{[^}]*(?<![a-z-])height:\s*26px/, ".fx-ren must use min-height: 26px");
    assert.doesNotMatch(styleCss, /#top-l,\s*#top-r\s*\{[^}]*(?<![a-z-])height:\s*44px/, "#top-l, #top-r must use min-height: 44px");
    assert.match(styleCss, /#look\s*\{[^}]*max-width:\s*calc\(100vw/, "#look drawer must cap max-width to viewport at high zoom");
    assert.match(styleCss, /\.ai-chip\s*\{[^}]*max-width:\s*100%|#ai-body[^}]*\.ai-chip[^}]*max-width:\s*100%/, ".ai-chip must constrain max-width: 100% so long labels do not overflow at 200%");
  });

  // ========== R16: Dark/light focus outline contrast on inverted AI surfaces, Alt+Left behind <dialog open>, Home row-tile arrow focus ==========
  await test("R16", "Inverted AI surfaces use high-contrast var(--card) focus outlines, Alt+Left ignores open dialogs, and Home row arrows move tile focus", async () => {
    // 1. Focus outline on inverted .ai-wait and .ai-lane.yes uses var(--card) (contrast >= 15:1 in light & dark instead of 1.76-2.97:1)
    assert.match(styleCss, /:is\(\.ai-wait,\s*\.ai-lane\.yes\)[^{]*:focus-visible\s*\{[^}]*outline-color:\s*var\(--card\)/, "inverted AI cards (.ai-wait, .ai-lane.yes) must use var(--card) focus outline");

    // 2. shell.js Alt+Left must not navigate behind an open <dialog open>
    assert.match(readWeb("shell.js"), /e\.altKey\s*&&\s*e\.key\s*===\s*"ArrowLeft"[\s\S]{0,80}dialog\[open\]/, "Alt+Left shortcut must not fire when a native <dialog open> is open");

    // 3. Home "One row" / "Just names" layout: ArrowRight while focused on a .row-tile moves focus to the newly selected .row-tile
    const docH = new FakeDoc();
    docH.body.innerHTML = `<div class="app row" data-view="overview"><div id="top-l"><div id="np" hidden><img hidden><span class="np-b"></span><b></b><small></small></div></div><div id="top-r"><button class="t-down"><b></b></button><button class="t-up"><b></b></button><button class="t-disk"><span></span><b></b></button></div><div id="v-overview"><div id="h"><div id="h-stage"></div><button id="h-done"></button><div id="h-alt"></div><div id="h-ctl"></div></div><div id="h-note"></div></div></div>`;
    const ctxH = {
      document: docH, window: null, tab: "overview",
      S: { armed: null, live: false, running: true, modes: [{ name: "Gaming", icon: "gamepad", desc: "Play" }, { name: "Code", icon: "code", desc: "Code" }] },
      NOW: null, NET_RATE: null,
      $: (s, e = docH) => e.querySelector(s), $$: (s, e = docH) => e.querySelectorAll(s),
      esc: s => String(s ?? ""), icon: () => "", setVal: (e, v) => { e.innerHTML = v; },
      fmtB: b => `${b}`, rate: b => `${b}`, call: async () => null, busy: async (b, fn) => fn(),
      Dashboard: { order: x => x }, Look: { L: { top: true, ctl: true, size: "Normal" }, play() {}, restartRoad() {}, apply() {}, arrive() {}, mood: () => "Off" },
      api: { playback: async () => ({}), playback_art: async () => "", home_controls: async () => ({}), mode_uses: async () => ({}) },
      matchMedia: () => ({ matches: false }), performance: { now: () => 0 }, devicePixelRatio: 1,
      addEventListener() {}, runTool() {}, shellGo() {}, renderTiles() {}, renderNow() {}, ...makeTimers(),
    };
    ctxH.window = ctxH;
    vm.runInNewContext(readWeb("home.js"), ctxH);
    ctxH.Home.render();
    const tiles = docH.querySelectorAll("#h-alt .row-tile");
    tiles[0].focus();
    assert.equal(docH.activeElement, tiles[0]);
    tiles[0].dispatchEvent({ type: "keydown", key: "ArrowRight" });
    assert.equal(docH.activeElement, tiles[1], "pressing ArrowRight on a Home row tile must move keyboard focus to the newly selected tile");
    let now=100000, redraws=0;
    ctxH.Date={now:()=>now};
    ctxH.Workspace={mode(){redraws++;}};
    Object.assign(ctxH.S,{armed:"Code",live:true,since:95});
    ctxH.Home.render();
    const altLine=docH.querySelector("#h-alt p"), activeLine=docH.querySelectorAll("#h-stage p")[1];
    assert.match(altLine.textContent,/On for 0:05/);
    for(let n=0;n<10;n++){now+=1000;ctxH.Home.render();}
    assert.match(altLine.textContent,/On for 0:15/);
    assert.equal(activeLine.textContent,altLine.textContent);
    assert.equal(redraws,1,"elapsed seconds alone must not redraw all cards");
    ctxH.Home.selectMode("Gaming");now+=1000;ctxH.Home.render();
    assert.match(activeLine.textContent,/On for 0:16/);
    assert.match(altLine.textContent,/Turns on when a game starts/);
    assert.equal(redraws,2,"selection updates the active tile");
    docH.querySelector("#h-done").focus();now+=1000;ctxH.Home.render();
    assert.equal(redraws,3,"leaving the row refreshes the keyboard pin");
    ctxH.S.live=false;ctxH.Home.render();
    assert.match(activeLine.textContent,/Turning on/);
    assert.equal(redraws,4,"live transitions still redraw");
  });

  await test("R17", "Startup layouts, delay review and switch protections use independent bridge calls", async () => {
    const doc = new FakeDoc();
    doc.body.innerHTML = indexHtml.match(/<fieldset[^>]+id="startup-choices"[\s\S]*?<\/fieldset>/)[0]
      + indexHtml.match(/<div class="card su-card">[\s\S]*?<\/table>/)[0];
    const find = s => doc.querySelector(s), rows = () => doc.querySelectorAll("#su tr[data-id]").map(r => r.dataset.id);
    const app = (id, extra) => ({ id, name:id, command:id+".exe", on:false, delay:0,
      delay_reason:"", delay_token:"token-"+id, ...extra });
    let response = { admin:false, delay_boot:false, apps:[
      app("slow", {delay:120, delay_status:"Entry changed. Review again."}),
      app("fast", {delay:30}),
      app("now", {on:true}),
      app("empty", {name:'<img src=x onerror=oops>'}),
      app("locked", {locked:true}),
      app("admin", {admin:true}),
      app("blocked", {delay_reason:"Unavailable <img>"}),
      app("old", {delay_token:""}),
      app("gone", {locked:true, missing:true, delay:60, delay_reason:"Missing"})
    ]};
    let approved = false, failing = false, storage = "bad";
    let token = "review-token";
    const calls = [], dialogs = [];
    const ctx = {
      document:doc, suRev:0, toast() {},
      localStorage:{getItem:()=>storage, setItem(k,v){ assert.equal(k, "lanes-startup-layout"); storage=v; }},
      modal:async options=>{ dialogs.push(options); return approved; },
      call:async (fn,...args)=>{
        if (fn === "startup_apps") return response;
        calls.push([fn,...args]);
        if (fn === "startup_delay_prepare") return token;
        if (failing) throw Error("stale");
        if (fn === "startup_delay_set") response.apps.find(a=>a.id===args[0]).delay = args[1];
        return true;
      }
    };
    ctx.window = ctx;
    vm.runInNewContext([
      appJs.slice(appJs.indexOf("const $ ="), appJs.indexOf("let api =")),
      appJs.slice(appJs.indexOf("async function loadStartup"), appJs.indexOf("async function loadDriver")),
      readWeb("startup.js"),
      appJs.slice(appJs.indexOf("// startup apps"), appJs.indexOf('$("#dr-check")'))
    ].join("\n"), ctx);
    await ctx.loadStartup();
    ctx.StartupPage.syncBoot(true);
    assert.equal(find("#su-boot").hidden, false, "shortcut disabled even with the Lanes setting on");
    delete response.delay_boot;
    await ctx.loadStartup();
    assert.equal(find("#su-boot").hidden, true, "old bridge uses the Lanes setting");
    assert.equal(find("#su-panel").dataset.layout, "timeline");
    assert.deepEqual(rows().slice(0,3), ["now","fast","slow"]);
    assert.equal(find("#su img"), null);
    assert.equal(find('#su [data-id="admin"] [data-su]').disabled, true);
    for (const id of ["locked", "gone"]) assert.equal(find(`[data-id="${id}"] [data-su]`), null);
    const delay = id => find(`[data-id="${id}"] [data-su-delay]`);
    for (const id of ["now","locked","admin","blocked","old"]) assert.equal(delay(id), null);
    assert.equal(delay("gone").querySelectorAll("option").length, 2);
    assert.ok(delay("fast").querySelector('[value="review"]'), "can review a saved delay even without a status");
    assert.equal(find("#su tbody").innerHTML.includes("token-"), false);
    find('[data-startup-layout="list"]').click();
    assert.equal(storage, "list");
    assert.deepEqual(rows(), response.apps.map(a => a.id));
    find('[data-startup-layout="inspector"]').click();
    find('[data-su-pick="empty"]').click();
    assert.deepEqual(rows(), ["empty"]);
    assert.equal(doc.activeElement.dataset.suPick, "empty");
    find('[data-startup-layout="timeline"]').click();
    async function change(id, value) {
      const control = delay(id);
      control.value = String(value);
      control.focus();
      control.dispatchEvent({type:"change"});
      await flush();
    }
    await change("empty", 60);
    assert.equal(delay("empty").value, "0", "cancel restores the saved value");
    assert.match(dialogs.at(-1).body, /empty\.exe/);
    assert.equal(dialogs.at(-1).danger, true, "Cancel gets initial focus");
    approved = true;
    await change("empty", 61);
    await change("gone", 120);
    assert.deepEqual(calls.splice(0), [["startup_delay_prepare","empty",60,"token-empty"]]);
    await change("empty", 60);
    assert.deepEqual(rows().slice(0,4), ["now","fast","empty","slow"]);
    assert.equal(doc.activeElement, delay("empty"));
    await change("gone", 0);
    await change("slow", "review");
    assert.deepEqual(calls.splice(0), [
      ["startup_delay_prepare","empty",60,"token-empty"],
      ["startup_delay_set","empty",60,"review-token"],
      ["startup_delay_set","gone",0,"token-gone"],
      ["startup_delay_prepare","slow",120,"token-slow"],
      ["startup_delay_set","slow",120,"review-token"]
    ]);
    const initialDialogs = dialogs.length;
    for (token of ["", "  ", false, null]) await change("fast", 120);
    assert.equal(dialogs.length, initialDialogs, "invalid review tokens do not open a dialog");
    assert.ok(calls.splice(0).every(([fn]) => fn === "startup_delay_prepare"));
    const pending = deferred();
    token = pending.promise;
    await change("fast", 120);
    await change("fast", 120);
    assert.equal(find("#su").inert, true);
    await ctx.loadStartup();
    pending.resolve("stale");
    await flush();
    assert.equal(dialogs.length, initialDialogs, "detached control cannot open a delayed dialog");
    assert.deepEqual(calls.splice(0), [["startup_delay_prepare","fast",120,"token-fast"]]);
    assert.equal(find("#su").inert, false);
    const confirmation = deferred();
    token = "fresh";
    approved = confirmation.promise;
    await change("fast", 120);
    await change("fast", 120);
    assert.equal(dialogs.length, initialDialogs + 1);
    await ctx.loadStartup();
    confirmation.resolve(true);
    await flush();
    assert.deepEqual(calls.splice(0), [["startup_delay_prepare","fast",120,"token-fast"]], "stale dialog cannot save");
    approved = true;
    failing = true;
    await change("fast", 120);
    assert.equal(find("#su").inert, false);
    assert.equal(delay("fast").querySelector("[selected]").value, "30");
    response = {apps:[{name:"Legacy",id:"legacy",on:true}]};
    await ctx.loadStartup();
    assert.equal(find("#su-guide").hidden, true);
    assert.equal(delay("legacy"), null);
    const toggle = find("[data-su]");
    failing = false;
    toggle.checked = false;
    toggle.dispatchEvent({type:"change"});
    await flush();
    assert.deepEqual(calls.at(-1), ["startup_set","legacy",false]);
    response = undefined;
    await ctx.loadStartup();
    assert.deepEqual(rows(), []);
    assert.match(find("#su-facts").textContent, /Refresh/);
  });

  const passed = results.filter(r => r.ok).length;
  console.log(`\n${passed}/${results.length} passed`);
  if (passed !== results.length) process.exitCode = 1;
}

runAll().catch(e => { console.error(e); process.exitCode = 1; });
