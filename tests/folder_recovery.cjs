const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const code = fs.readFileSync(path.join(__dirname, "../web/files.js"), "utf8");
const start = code.indexOf("function fxRecover()");
const end = code.indexOf('\n$("#fx-power")', start);

let panel, focused, finish;
const source = String.raw`D:\Backups\photos\a (Lanes 123).txt`;
const folder = String.raw`C:\Recovered`;
const replies = {power_pick: ["", source], pick_folder: [folder]};
const requests = [];
async function call(method, ...args) {
  requests.push([method, ...args]);
  if (method === "power_recover_stop") return true;
  if (method === "power_recover") return new Promise(resolve => { finish = resolve; });
  return replies[method].shift();
}

function dialogFixture() {
  const buttons = Object.fromEntries(["source", "folder", "close", "run"].map(key => [key, {
    dataset: {recovery: key}, hidden: key === "run", focus() { focused = key; },
  }]));
  const outputs = {"#fx-recovery-source": {value: ""}, "#fx-recovery-folder": {value: ""}};
  const status = {};
  const listeners = {};
  return {
    buttons, outputs, status, listeners, attrs: {},
    setAttribute(key, value) { this.attrs[key] = value; },
    querySelector(selector) {
      return outputs[selector] || (selector === '[role="status"]' ? status : buttons[selector.split('"')[1]]);
    },
    querySelectorAll() { return Object.values(buttons); },
    addEventListener(type, listener) { listeners[type] = listener; },
    showModal() { this.open = true; },
    close() { this.open = false; listeners.close(); },
    remove() { panel = null; },
    click(key) { return listeners.click({target: {closest: () => buttons[key]}}); },
  };
}

const document = {
  createElement(tag) { assert.equal(tag, "dialog"); return dialogFixture(); },
  body: {append(dialog) { panel = dialog; }},
};
const toasts = [];
const open = new Function("$", "document", "call", "toast", code.slice(start, end) + "return fxRecover;")(
  () => panel, document, call, text => toasts.push(text),
);

(async () => {
  open();
  const dialog = panel;
  assert.ok(dialog.open);
  assert.equal(dialog.attrs["aria-labelledby"], "fx-recovery-title");
  assert.match(dialog.innerHTML, /<p role="status">/);
  assert.match(dialog.innerHTML, /aria-describedby="fx-recovery-source" autofocus/);
  assert.match(dialog.innerHTML, /<output id="fx-recovery-folder"/);
  open();
  assert.equal(panel, dialog);
  assert.ok(dialog.buttons.run.hidden);
  await dialog.click("source");
  assert.ok(dialog.buttons.run.hidden);
  await dialog.click("source");
  assert.equal(dialog.outputs["#fx-recovery-source"].value, source);
  assert.equal(focused, "source");
  await dialog.click("folder");
  assert.equal(dialog.outputs["#fx-recovery-folder"].value, folder);
  assert.equal(dialog.buttons.run.hidden, false);
  const recovery = dialog.click("run");
  assert.deepEqual(requests.at(-1), ["power_recover", source, folder]);
  assert.match(dialog.status.textContent, /Recovering/);
  assert.equal(dialog.buttons.run.textContent, "Stop");
  assert.ok(dialog.buttons.source.disabled && !dialog.buttons.close.disabled);
  dialog.listeners.cancel({preventDefault() { assert.fail("Escape must leave a long copy to finish"); }});
  const count = requests.length;
  await dialog.click("source");
  assert.equal(requests.length, count);
  await dialog.click("run");
  assert.deepEqual(requests.slice(count), [["power_recover_stop"]]);
  assert.ok(dialog.buttons.run.disabled);
  finish({message: "A file or folder already uses that name. Choose another destination."});
  await recovery;
  assert.match(dialog.status.textContent, /already uses/);
  assert.equal(dialog.buttons.run.textContent, "Recover file");
  assert.equal(focused, "run");
  const anotherFolder = String.raw`C:\Another destination`;
  replies.pick_folder.push(anotherFolder);
  await dialog.click("folder");
  const retry = dialog.click("run");
  assert.deepEqual(requests.at(-1), ["power_recover", source, anotherFolder]);
  finish({message: "Recovered the selected file."});
  await retry;
  assert.equal(dialog.status.textContent, "Recovered the selected file.");
  await dialog.click("close");
  assert.equal(panel, null);
  open();
  assert.ok(panel.buttons.run.hidden);
  assert.equal(panel.outputs["#fx-recovery-source"].value, "");
  replies.power_pick.push(source);
  replies.pick_folder.push(folder);
  await panel.click("source");
  await panel.click("folder");
  const left = panel.click("run");
  panel.click("close");
  assert.equal(panel, null);
  focused = "elsewhere";
  finish({message: "Recovered the selected file."});
  await left;
  assert.deepEqual(toasts, ["Recovered the selected file."]);
  assert.equal(focused, "elsewhere");
  console.log("PASS folder recovery dialog, native selections, conflict status and cleanup");
})().catch(error => { console.error(error); process.exitCode = 1; });
