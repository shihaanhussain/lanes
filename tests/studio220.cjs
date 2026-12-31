/* Chromium smoke test with a disposable profile and mocked desktop bridge. */
"use strict";
const assert = require("node:assert/strict");
const { spawnSync } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

const chrome = process.env.LANES_STUDIO_BROWSER || "C:/Program Files/Google/Chrome/Application/chrome.exe";
const temp = fs.realpathSync(os.tmpdir());
const root = fs.realpathSync(fs.mkdtempSync(path.join(temp, "lanes-studio-browser-")));
assert.equal(path.dirname(root), temp);
const view = path.join(root, "studio.html");
const script = fs.readFileSync(path.join(__dirname, "../web/studio220.js"), "utf8");
const style = ["style.css", "studio220.css"].map(name =>
  fs.readFileSync(path.join(__dirname, "../web", name), "utf8")).join("\n");

async function exercise() {
  const check = (value, message) => { if (!value) throw new Error(message); };
  const flush = () => new Promise(resolve => setTimeout(resolve, 0));
  const buttons = text => [...document.querySelectorAll("button")].find(node => node.textContent === text && !node.hidden);
  const type = (select, value) => {
    select.value = value;
    select.dispatchEvent(new Event("change"));
  };
  const state = { rules: [], modes: ["Quiet"], running: true, manual: false, limit: 32, rows: 8 };
  let submitted;
  window.pywebview = {api: {
    async studio220_state() { return state; },
    async studio220_save(rule, id, revision) {
      submitted = [rule, id, revision];
      state.rules = [{...rule, id: "synthetic-rule", revision: "synthetic-revision", available: true}];
      return state;
    },
    async studio220_remove(id, revision) {
      check(id === "synthetic-rule" && revision === "synthetic-revision", "remove uses the current revision");
      state.rules = [];
      return state;
    },
    async device_choices220() { return [{id: "dock", label: "<img src=x> Synthetic dock"}]; }
  }};
  document.querySelector("button").focus();
  window.Lanes220_studio.open();
  await flush();
  buttons("Add rule").click();
  const form = document.querySelector("form");
  check(document.activeElement === form.querySelector('input[type="text"]'), "editor focus");
  check(![...form.querySelectorAll('input[type="checkbox"]')].some(input => input.checked), "disabled by default");
  form.querySelector('input[type="text"]').value = "<b> Quiet hours";
  form.querySelector('input[placeholder="example.exe"]').value = "work.exe";
  buttons("Add trigger").click();
  type(form.querySelectorAll("select")[1], "schedule");
  form.querySelector('input[type="time"]').value = "09:15";
  form.querySelector('input[type="number"]').value = "45";
  buttons("Load device choices").click();
  await flush();
  buttons("Add condition").click();
  type(form.querySelectorAll("select")[2], "device");
  const device = form.querySelectorAll("select")[3];
  check(device.options[1].textContent === "<img src=x> Synthetic dock", "safe option labels");
  check(!document.querySelector("img"), "no injected image");
  device.value = "dock";
  form.querySelectorAll("select")[4].value = "Quiet";
  form.querySelectorAll('input[type="number"]')[1].value = "30";
  buttons("Save rule").click();
  await flush();
  check(!document.querySelector("form"), "submitted form removed");
  const [saved, id, revision] = submitted;
  check(id === null && revision === null && saved.name === "<b> Quiet hours", "new rule name and identity");
  check(saved.triggers.length === 2 && saved.triggers[0].value === "work.exe", "multiple triggers");
  check(saved.triggers[1].minute === 555 && saved.triggers[1].duration === 45 &&
    saved.triggers[1].days.length === 7, "schedule fields");
  check(saved.conditions[0].value === "dock" && saved.priority === 30 &&
    saved.mode === "Quiet" && saved.enabled === false, "condition, priority, mode and consent");
  check(document.querySelector("article").textContent.includes("Device is connected · dock"), "device summary");
  buttons("Edit").click();
  check(document.querySelector("form").textContent.includes("Saved device (unlisted) · dock"), "unlisted device");
  const reload = buttons("Load device choices");
  reload.click();
  check(buttons("Save rule").disabled, "save waits for refresh");
  await flush();
  check(!buttons("Save rule").disabled, "refresh releases save");
  check(document.querySelector("form"), "edit opens");
  buttons("Cancel").click();
  check(!document.querySelector("form") && document.activeElement.textContent === "Edit", "cancel clears draft and restores focus");
  buttons("Remove").click();
  await flush();
  check(!buttons("Edit"), "remove redraws rules");
  state.rules = [{...saved, id: "missing", enabled: true, available: false}];
  state.legacy = [{exe: "editor.exe", mode: "Quiet", enabled: true}];
  buttons("Refresh status").click();
  await flush();
  check(document.querySelector('[role=status]').textContent.includes("unavailable modes"), "missing mode status");
  check(buttons("Move to Studio"), "legacy rule appears");
  buttons("Close").click();
  await flush();
  check(!document.querySelector("dialog") && document.activeElement.textContent === "Open", "dialog closes and restores focus");
}

try {
  const browserScript = "const exercise = " + exercise.toString() +
    "; exercise().then(() => { document.body.dataset.result = 'passed'; }, error => {" +
    "document.body.dataset.result = 'failed'; document.querySelector('output').textContent = error.message; });";
  fs.writeFileSync(view, '<!doctype html><meta charset="utf-8"><style>' + style +
    '</style><button>Open</button><output></output><script>' + script + "</script><script>" + browserScript + "</script>");
  const result = spawnSync(chrome, ["--headless=new", "--no-first-run", "--no-default-browser-check",
    "--disable-background-networking", "--disable-sync", "--disable-component-update",
    "--disable-gpu", "--virtual-time-budget=1500", "--dump-dom",
    "--user-data-dir=" + path.join(root, "profile"), pathToFileURL(view).href],
  { windowsHide: true, timeout: 30000, encoding: "utf8" });
  if (result.error) throw result.error;
  assert.equal(result.status, 0);
  const failure = result.stdout.match(/<output>([^<]*)<\/output>/)?.[1];
  assert.ok(/<body data-result="passed">/.test(result.stdout), failure || "Studio smoke test did not finish");
  console.log("PASS Automation Studio browser workflow");
} finally {
  fs.rmSync(root, { recursive: true, force: true, maxRetries: 4 });
}
