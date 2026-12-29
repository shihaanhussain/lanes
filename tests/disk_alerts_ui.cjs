"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const read = name => fs.readFileSync(path.join(__dirname, "..", "web", name), "utf8");
const html = read("index.html");
assert.match(html, /id="dh-alert-setting" hidden/);
assert.match(html, /<label for="dh-alert">Drive health alerts<\/label>/);
assert.match(html, /<input type="checkbox" id="dh-alert" aria-describedby="dh-alert-help">/);
assert.match(html, /id="dh-alert-status" role="status"/);
assert.match(html, /id="dh-read" hidden/);

const nodes = {
  "#dh-alert-setting": {hidden: true},
  "#dh-alert": {checked: false, disabled: false},
  "#dh-alert-status": {textContent: ""},
};
const calls = [];
let fail = true;
let saved = true;
async function disk_alerts(...args) {
  calls.push(args);
  if (fail) throw new Error("Fixture failure");
  if (args.length) saved = args[0];
  return saved;
}
const source = read("app.js");
const section = source.slice(source.indexOf("const DH ="), source.indexOf("const ago ="));
const busy = source.slice(source.indexOf("const busy ="), source.indexOf("// ---------- sparklines"));
const wire = vm.runInNewContext(busy + section + "\nwireDriveAlerts", {
  $: id => nodes[id], api: {disk_alerts}, document: {}, busyActions: 0,
});

(async () => {
  const setting = nodes["#dh-alert-setting"], input = nodes["#dh-alert"], status = nodes["#dh-alert-status"];
  await wire();
  assert.equal(setting.hidden, true);
  assert.equal(input.onchange, undefined);
  fail = false;
  await wire();
  assert.equal(setting.hidden, false);
  assert.equal(input.checked, true);
  assert.equal(typeof input.onchange, "function");
  input.checked = false;
  await input.onchange();
  assert.deepEqual(calls.at(-1), [false]);
  assert.equal(input.checked, false);
  fail = true;
  input.checked = true;
  await input.onchange();
  assert.equal(input.checked, false);
  assert.equal(input.disabled, false);
  assert.match(status.textContent, /Could not save/);
  fail = false;
  saved = true; // A backup was restored on the Settings page.
  await wire();
  assert.equal(input.checked, true);
  console.log("Drive health alert control passed");
})().catch(error => { console.error(error); process.exitCode = 1; });
