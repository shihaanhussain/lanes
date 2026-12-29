const assert = require("node:assert/strict");
const app = require("node:fs").readFileSync(require("node:path").join(__dirname, "../web/app.js"), "utf8");
const elements = {};
const $ = id => elements[id] ??= {};
const status = $("#bk-recover-status");
const limit = $("#bk-limit");
let list = null, choice = null, writes = 0;
async function call(name, value) {
  if (name === "history_backups") return list;
  if (name === "backup_status") return {limit:0, count:10, backups:1};
  assert.equal(name, "recover_history");
  assert.equal(value, "sample.db");
  writes++;
  return "Recovered 1 session.";
}
async function modal(config) {
  assert.equal(config.title, "Recover session history");
  assert.deepEqual(config.fields[0].options, ["sample.db"]);
  return choice;
}
const recovery = new Function("$","call","modal",app.slice(app.indexOf("async function loadBackupStatus("), app.indexOf("function renderSettings()")) + "return recoverSessionHistory;")($,call,modal);
(async () => {
  assert.ok(app.includes('role="dialog" aria-label="${esc(title)}"'));
  await recovery();
  assert.match(status.textContent, /Could not list/);
  list = {names:[]};
  await recovery();
  assert.match(status.textContent, /No eligible/);
  list = {names:["sample.db"]};
  await recovery();
  assert.equal(writes, 0);
  limit.value = "500";
  choice = list.names;
  await recovery();
  assert.equal(writes, 1);
  assert.equal(limit.value, "500");
  assert.equal(status.textContent, "Recovered 1 session.");
  console.log("PASS backup recovery picker, cancellation, errors and pending limit");
})().catch(error => { console.error(error); process.exitCode = 1; });
