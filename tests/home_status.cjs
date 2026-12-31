// Run without a browser, real timers, hardware, user files or a running Lanes process.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

async function test() {
  let now = 0, mode = "quick";
  const calls = {dl_live: 0, power_state: 0, home_display_count: 0};
  const response = {
    dl_live: () => [{name: "private.zip"}],
    power_state: () => ({hourly: true, busy: false, folder: "private"}),
    home_display_count: () => 1
  };
  const bridge = {};
  for (const name of Object.keys(calls)) {
    bridge[name] = () => { calls[name]++; return response[name](); };
  }
  const context = {
    document: {hidden: false}, tab: "overview", performance: {now: () => now},
    S: {kpi: {gpu: {temp: 50.7}}, jobs: [{}, {}, {}]},
    window: {HomePrefs: {mode: () => mode}, pywebview: {api: bridge}}
  };
  const file = path.join(__dirname, "../web/home_status.js");
  vm.runInNewContext(fs.readFileSync(file, "utf8"), context, {filename: file});
  const {refresh, read} = context.window.HomeStatus;
  const counts = n => assert.deepEqual(Object.values(calls), [n, n, n]);
  const labels = (...expected) => assert.deepEqual([...read()], expected);
  labels("Downloads", "Backups", "GPU · 51 °C", "Displays");
  await refresh();
  mode = "pins";
  await refresh();
  mode = "status";
  context.tab = "files";
  await refresh();
  context.tab = "overview";
  context.document.hidden = true;
  await refresh();
  context.document.hidden = false;
  context.window.pywebview.api = null;
  await refresh();
  counts(0);

  context.window.pywebview.api = bridge;
  await Promise.all([refresh(), refresh()]);
  labels("1 transfer", "Backup · Hourly", "GPU · 51 °C", "1 display");
  now = 59_999;
  context.S.kpi.gpu.temp = 46;
  await refresh();
  counts(1);
  labels("1 transfer", "Backup · Hourly", "GPU · 46 °C", "1 display");
  now++;
  response.dl_live = () => [{}, {}];
  response.home_display_count = () => 2;
  response.power_state = () => ({hourly: true, busy: true});
  await refresh();
  counts(2);
  labels("2 transfers", "Backup · Running", "GPU · 46 °C", "2 displays");

  now += 60_000;
  context.document.hidden = true;
  await refresh();
  context.document.hidden = false;
  mode = "quick";
  await refresh();
  counts(2);
  mode = "status";
  response.dl_live = () => Promise.reject(new Error("offline"));
  response.home_display_count = () => { throw Error("unavailable"); };
  response.power_state = () => ({hourly: false, busy: true});
  context.S.kpi.gpu.temp = NaN;
  await refresh();
  await refresh();
  counts(3);
  labels("Downloads", "Copy · Running", "GPU · —", "Displays");

  now += 60_000;
  response.dl_live = () => ({length: 2});
  response.power_state = () => ({error: "private"});
  response.home_display_count = () => 0;
  await refresh();
  labels("Downloads", "Backups", "GPU · —", "Displays");
  now += 60_000;
  response.dl_live = () => [];
  response.power_state = () => ({hourly: false, busy: false});
  response.home_display_count = () => 3;
  await refresh();
  counts(5);
  labels("0 transfers", "Backup · Off", "GPU · —", "3 displays");
  now += 60_000;
  let finish;
  response.power_state = () => new Promise(resolve=>{finish=resolve;});
  response.home_display_count = () => 4;
  const batch = refresh();
  await new Promise(resolve=>setImmediate(resolve));
  labels("0 transfers", "Backup · Off", "GPU · —", "3 displays");
  finish({hourly:true,busy:false});
  await batch;
  labels("0 transfers", "Backup · Hourly", "GPU · —", "4 displays");
  console.log("PASS Home status visibility, throttling, display data and error recovery");
}
test().catch(error => { console.error(error); process.exitCode = 1; });
