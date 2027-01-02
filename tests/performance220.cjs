const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

async function main() {
  const html = fs.readFileSync(require.resolve("../web/index.html"), "utf8");
  assert.match(html, /id="performance220-help">[^<]*30 seconds[^<]*suspension fails[^<]*9 minutes 55 seconds/);
  const window = new EventTarget(), document = new EventTarget(), checkbox = new EventTarget();
  const status = {textContent: ""};
  const row = {hidden: true, querySelector: s => s === "input" ? checkbox : status};
  document.getElementById = () => row;
  const step = () => new Promise(resolve => setImmediate(resolve));
  let saved = false;
  window.pywebview = {api: {performance220_release: async () => saved,
    performance220_set_release: async value => (saved = value)}};
  const context = vm.createContext({window, document});
  vm.runInContext(fs.readFileSync(require.resolve("../web/performance220.js"), "utf8"), context);

  assert.equal(row.hidden, true);
  window.dispatchEvent(new Event("pywebviewready"));
  await step();
  assert.equal(row.hidden, false);
  assert.equal(checkbox.checked, false);
  checkbox.checked = true;
  checkbox.dispatchEvent(new Event("change"));
  await step();
  assert.equal(saved, true);
  assert.match(status.textContent, /Saved/);
  window.pywebview.api.performance220_set_release = async () => ({error: "failed"});
  checkbox.checked = false;
  checkbox.dispatchEvent(new Event("change"));
  await step();
  assert.equal(checkbox.checked, true);
  assert.equal(checkbox.disabled, false);
  assert.match(status.textContent, /Could not save/);

  console.log("Performance switch consent and save failure passed.");
}

main().catch(error => { console.error(error); process.exitCode = 1; });
