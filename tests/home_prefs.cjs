// Exercise the shipped settings code without accessing WebView or user storage.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const source = fs.readFileSync(require.resolve("../web/home_prefs.js"), "utf8");
const defaults = ["Focus timer", "Screen recorder", "Screenshots"];
const key = "lanes-home-extras";

function mount(raw = null, blocked = false) {
  const buttons = {}, selects = [], messages = [], events = [], navigation = [];
  let focused;
  function element(tag) {
    const node = {
      style: {}, options: [], dataset: {},
      add(option) { this.options.push(option); },
      append(child) { child.parentElement = this; },
      setAttribute(name, value) { this[name] = value; },
      focus() { focused = this; },
      scrollIntoView() {},
      querySelectorAll(selector) {
        assert.equal(selector, "button");
        return [...this.innerHTML.matchAll(/data-home-mode="([^"]+)"/g)].map(([, mode]) => {
          const b = element("button");
          b.dataset.homeMode = mode;
          return buttons[mode] = b;
        });
      }
    };
    if (tag === "select") selects.push(node);
    return node;
  }
  const window = {dispatchEvent(event) { events.push(event.type); }};
  vm.runInNewContext(source, {
    window, Event, ALL: [...defaults, "Downloads", "Files"].map(name => [name]),
    Option: class { constructor(text, value) { this.text = text; this.value = value; } },
    document: {
      createElement: element,
      getElementById(id) {
        assert.equal(id, "workspace-choices");
        return {after(field) { assert.equal(field.id, "home-extras-choices"); }};
      }
    },
    localStorage: {
      getItem(name) { assert.equal(name, key); return raw; },
      setItem(name, value) {
        assert.equal(name, key);
        if (blocked) throw new Error("Storage unavailable");
        raw = value;
      }
    },
    toast(message) { messages.push(message); },
    shellGo(name) { navigation.push(name); },
    openSection(name) { navigation.push(name); }
  });
  return {prefs: window.HomePrefs, buttons, selects, messages, events, navigation,
    raw: () => raw, focused: () => focused,
    change(index, value) { selects[index].value = value; selects[index].onchange(); }};
}

for (const invalid of [null, "{", JSON.stringify({mode:"invalid",pins:["Files","Files","Downloads"]}),
    JSON.stringify({mode:"invalid",pins:["Files","Downloads","Removed tool"]})]) {
  const ui = mount(invalid);
  assert.equal(ui.prefs.mode(), "quick");
  assert.deepEqual([...ui.prefs.pins()], defaults);
  assert.equal(ui.buttons.quick["aria-pressed"], "true");
  assert.ok(ui.selects.every(s => s.parentElement.hidden));
  assert.equal(ui.raw(), invalid, "initialization must not rewrite the stored preference");
}

const ui = mount();
ui.buttons.status.onclick();
assert.equal(mount(ui.raw()).prefs.mode(), "status");
ui.buttons.pins.onclick();
assert.ok(ui.selects.every(s => !s.parentElement.hidden));
assert.equal(ui.buttons.status["aria-pressed"], "false");
ui.change(0, "Files");
const saved = ui.raw();
assert.ok(ui.selects[1].options.find(o => o.value === "Files").disabled);
for (const bad of ["Files", "Unknown"]) {
  ui.change(1, bad);
  assert.equal(ui.selects[1].value, defaults[1]);
  assert.equal(ui.raw(), saved);
}
assert.deepEqual(ui.events, Array(3).fill("home-prefs-change"));
const reload = mount(saved);
assert.equal(reload.prefs.mode(), "pins");
reload.prefs.pins()[0] = "Downloads";
assert.deepEqual([...reload.prefs.pins()], ["Files", ...defaults.slice(1)]);
reload.prefs.edit();
assert.deepEqual(reload.navigation, ["settings", "Page layouts"]);
assert.equal(reload.focused(), reload.selects[0]);

const denied = mount(saved, true);
denied.change(0, "Downloads");
denied.buttons.quick.onclick();
assert.equal(denied.prefs.mode(), "pins");
assert.equal(denied.selects[0].value, "Files");
assert.equal(denied.buttons.pins["aria-pressed"], "true");
assert.equal(denied.raw(), saved);
assert.equal(denied.messages.length, 2);
assert.deepEqual(denied.events, []);
console.log("PASS Home extras defaults, modes, pins, storage failures and edit focus");
