"use strict";

// Exercise the real dialog using only an in-memory bridge and a temporary Chromium profile.
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const web = path.resolve(__dirname, "../web");
const url = name => pathToFileURL(path.join(web, name)).href;
const browser = [
  process.env.LANES_TEST_CHROMIUM,
  path.join(process.env.ProgramFiles || "C:/Program Files", "Google/Chrome/Application/chrome.exe"),
  path.join(process.env["ProgramFiles(x86)"] || "C:/Program Files (x86)", "Microsoft/Edge/Application/msedge.exe"),
  "/usr/bin/chromium",
].find(file => file && fs.existsSync(file));
assert.ok(browser, "Set LANES_TEST_CHROMIUM to an installed Chromium browser.");

const index = fs.readFileSync(path.join(web, "index.html"), "utf8");
assert.ok(index.indexOf('src="feature_replace220.js"') >= 0);
assert.ok(index.indexOf('src="feature_replace220.js"') < index.indexOf('src="shell.js"'));
assert.match(fs.readFileSync(path.join(web, "shell.js"), "utf8"), /Lanes220_replace\.open\(\)/);

function fixture() {
  const assert = (value, message) => { if (!value) throw new Error(message); };
  const get = query => document.querySelector(query);
  const tick = () => new Promise(resolve => setTimeout(resolve, 25));
  const model = {enabled: false, progress: {}, products: [{id: "lghub", label: "Logitech G HUB", recovery: "Save the original profile."}]};
  let reads = 0;
  let release;
  const api = {
    replace210_scan: () => { throw new Error("Unexpected inventory scan"); },
    replace220_state: () => structuredClone(model),
    replace220_enable: enabled => { model.enabled = enabled; return structuredClone(model); },
    replace220_check: id => {
      assert(id === "lghub", "wrong product");
      reads++;
      return new Promise(resolve => { release = resolve; });
    },
    replace220_checkpoint: (id, key, value) => {
      model.progress[id] ??= {};
      model.progress[id][key] = value;
      return structuredClone(model);
    },
  };
  const result = {
    inventory: {status: "listed", sources: {desktop: "complete", store: "complete"}},
    features: [{name: "Mouse DPI", status: "verified", evidence: "<img src=x>"}],
    gaps: ["Keep the driver."], advice: "trial", topology: "stable", choice_count: 2,
    recovery: "Save the original profile.",
  };
  (async () => {
    window.pywebview = {api: {replace210_scan: api.replace210_scan}};
    get("#launcher").focus();
    window.Lanes220_replace.open();
    assert(!get("#replace220-title"), "Advisor appeared before a working bridge");
    window.pywebview = {api};
    window.dispatchEvent(new Event("pywebviewready"));
    await tick();
    const panel = get('section[aria-labelledby="replace220-title"]');
    const [enable, check] = panel.querySelectorAll("button");
    const [backup, tried] = panel.querySelectorAll("input");
    assert(document.activeElement === get("#replace220-title"), "Advisor was not focused");
    assert(!enable.hidden && check.closest("[hidden]") && reads === 0, "live checks enabled by default");
    enable.click();
    await tick();
    assert(!check.closest("[hidden]") && reads === 0, "enabling ran a check");
    check.click();
    assert(check.disabled && reads === 1, "busy check was not guarded");
    release(result);
    await tick();
    assert(panel.textContent.includes("<img src=x>") && !panel.querySelector("img"), "evidence was not text");
    assert(document.activeElement.textContent === "Live check results", "result focus missing");
    assert(tried.disabled && !backup.disabled, "trial allowed before recovery");
    backup.click();
    await tick();
    assert(backup.checked && !tried.disabled, "recovery was not saved");
    tried.click();
    await tick();
    assert(tried.checked, "trial was not saved");
    check.click();
    assert(!enable.disabled, "cannot disable during a stalled check");
    enable.click();
    await tick();
    release(result);
    await tick();
    assert(!model.enabled && !panel.textContent.includes("Read verified"), "late check updated disabled panel");
    enable.click();
    await tick();
    check.click();
    get("dialog").dispatchEvent(new Event("cancel", {cancelable: true}));
    release(result);
    await tick();
    assert(!get("dialog") && document.activeElement === get("#launcher"), "closed panel or focus leaked");
    window.Lanes220_replace.open();
    await tick();
    assert(get("fieldset input").checked && !get("fieldset").hidden, "saved recovery did not reopen");
    assert(!get("dialog").textContent.includes("Read verified"), "stale evidence reopened");
    document.title = "replace220 passed";
  })().catch(error => { document.title = "FAIL " + error.message; });
}

const scratch = fs.mkdtempSync(path.join(fs.realpathSync(os.tmpdir()), "lanes-replace220-"));
try {
  const page = path.join(scratch, "fixture.html");
  fs.writeFileSync(page, [
    '<!doctype html><meta charset="utf-8"><title>Pending</title><button id="launcher">Launcher</button>',
    '<script src="' + url("feature_replace.js") + '"></script>',
    '<script src="' + url("feature_replace220.js") + '"></script>',
    "<script>(" + fixture.toString() + ")()</script>",
  ].join("\n"));
  const dom = execFileSync(browser, [
    "--headless", "--disable-gpu", "--disable-background-networking", "--disable-component-update",
    "--disable-sync", "--no-first-run", "--no-default-browser-check",
    "--user-data-dir=" + path.join(scratch, "profile"), "--virtual-time-budget=5000", "--dump-dom",
    pathToFileURL(page).href,
  ], {encoding: "utf8", timeout: 25000, windowsHide: true, stdio: ["ignore", "pipe", "ignore"]});
  assert.match(dom.match(/<title>[^<]*<\/title>/)?.[0] || "", /<title>replace220 passed<\/title>/);
  console.log("replace220 dialog passed");
} finally {
  fs.rmSync(scratch, {recursive: true, force: true, maxRetries: 10, retryDelay: 100});
}
