"use strict";

// Isolated dialog smoke test using an existing Chromium browser and a fake desktop bridge.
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
  "/usr/bin/google-chrome"
].find(file => file && fs.existsSync(file));
assert.ok(browser, "Set LANES_TEST_CHROMIUM to an installed Chromium browser.");

const index = fs.readFileSync(path.join(web, "index.html"), "utf8");
assert.ok(index.indexOf('src="feature_replace.js"') >= 0);
assert.ok(index.indexOf('src="feature_replace.js"') < index.indexOf('src="shell.js"'));
assert.match(fs.readFileSync(path.join(web, "shell.js"), "utf8"), /"Lanes App Replacement".*Lanes210_replace\.open/);

const tempRoot = fs.realpathSync(os.tmpdir());
const scratch = fs.mkdtempSync(path.join(tempRoot, "lanes-replace210-"));
try {
  const page = path.join(scratch, "fixture.html");
  fs.writeFileSync(page, `<!doctype html><html lang="en"><meta charset="utf-8"><title>Pending</title>
    <link rel="stylesheet" href="${url("style.css")}">
    <link rel="stylesheet" href="${url("feature_replace.css")}">
    <button id="return">Launcher</button>
    <script src="${url("feature_replace.js")}"></script>
    <script>
    (async () => {
      function check(condition, message) { if (!condition) throw Error(message); }
      const tick = () => new Promise(resolve => setTimeout(resolve, 25));
      const get = selector => document.querySelector(selector);
      const literal = '<img src=x onerror="throw Error(1)">';
      const demo = { name: literal, publisher: "Sample publisher", version: "1.0\u202e", source: "desktop",
        status: "overlap", functions: [{tool: "Files", description: "Create ZIP archives"}], gaps: ["Encrypted archives"] };
      let calls = 0, release;
      get("#return").focus();
      window.Lanes210_replace.open();
      check(get("[data-scan]").hidden, "scan exposed before bridge");
      window.pywebview = { api: { replace210_scan: () => {
        calls++;
        return new Promise(resolve => { release = resolve; });
      } } };
      window.dispatchEvent(new Event("pywebviewready"));
      check(calls === 0 && !get("[data-scan]").hidden, "scan unavailable or ran without a click");
      check(get("dialog").getAttribute("aria-labelledby") === "replace210-title", "missing accessible name");
      get("[data-scan]").click();
      check(calls === 1 && get("[data-status]").textContent.includes("Scanning"), "missing loading state");
      release({sources: {desktop: "complete", store: "unavailable"}, apps: [
        demo, {...demo, name: "PC Manager", source: "store", publisher: "Microsoft Corporation"},
        ...Array.from({length: 20}, (_, i) => ({...demo, name: "Example " + i, publisher: "", status: "unknown"}))
      ]});
      await tick();
      check(get("h3").textContent === literal && !get("img"), "app metadata was interpreted as markup");
      check(get(".replace210-app p bdi:last-of-type").textContent === demo.version &&
        get(".replace210-app p span").textContent === "Desktop app", "source label is not isolated");
      check(get("[data-status]").textContent.includes("Store apps could not be read"), "missing partial-source state");
      check(get("[data-list]").children.length === 20, "first page size");
      get("[data-next]").click();
      check(get("[data-list]").children.length === 2 && get("[data-next]").hidden, "last page size");
      const input = get("input[type=search]");
      input.value = "Microsoft";
      input.dispatchEvent(new Event("input"));
      check(get("[data-list]").children.length === 1 && get("h3").textContent === "PC Manager", "Store publisher search");
      input.value = "sample publisher";
      input.dispatchEvent(new Event("input"));
      check(get("[data-list]").children.length === 1 && get("[data-prev]").hidden, "publisher filter did not reset page");
      check(get("[data-list]").textContent.includes("Encrypted archives"), "missing capability gap");
      get("[data-scan]").click();
      get("[data-close]").click();
      release({error: "Late result"});
      await tick();
      check(!get("dialog") && document.activeElement.id === "return", "close did not clear dialog and restore focus");
      window.Lanes210_replace.open();
      get("[data-scan]").click();
      release({apps: [], sources: {desktop: "complete", store: "complete"}});
      await tick();
      check(get("[data-status]").textContent === "No apps were listed.", "missing empty state");
      get("dialog").requestClose();
      check(!get("dialog"), "native cancel left the dialog behind");
      document.title = "replace210 passed";
    })().catch(error => { document.title = error.message; });
    </script></html>`);
  const dom = execFileSync(browser, [
    "--headless", "--no-first-run", "--no-default-browser-check", "--disable-background-networking",
    "--disable-component-update", "--disable-sync", "--host-resolver-rules=MAP * ~NOTFOUND",
    "--user-data-dir=" + path.join(scratch, "profile"),
    "--virtual-time-budget=3000", "--dump-dom", pathToFileURL(page).href
  ], { encoding: "utf8", timeout: 45000, windowsHide: true, stdio: ["ignore", "pipe", "ignore"] });
  assert.match(dom.match(/<title>[^<]*<\/title>/)?.[0] || "", /<title>replace210 passed<\/title>/);
  console.log("replace210 dialog passed");
} finally {
  const target = fs.realpathSync(scratch);
  assert.equal(target, scratch);
  assert.equal(path.dirname(target), tempRoot);
  fs.rmSync(target, { recursive: true, force: true, maxRetries: 10, retryDelay: 100 });
}
