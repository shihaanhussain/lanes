"use strict";
const fs = require("node:fs"), vm = require("node:vm"), assert = require("node:assert/strict");
const nodes = {}, writes = [], drafts = new Map();
const make = () => ({ dataset: {}, style: {}, children: [], appendChild(child) { this.children.push(child); },
  set textContent(v) { this.children = []; this.label = v; } });
for (const id of ["fan-apply","fan-levels","fan-save","fan-load","gpu-mode","gpu-apply",
                  "gpufan-status","gpufan-ack","gpufan-pct","gpufan-apply"]) nodes["hw-" + id] = make();
const mode = nodes["hw-gpu-mode"];
mode.options = ["h0","h1","h2","d"].map(value => ({value}));
const inputs = () => nodes["hw-fan-levels"].children.map(label => label.children[0]);
let wire;
const document = { createElement: make, getElementById: id => nodes[id], querySelectorAll: inputs,
  addEventListener: (_, fn) => { wire = fn; } };
const state = {
  fan: { supported:true, custom:true, model:"demo", minimum:Array(10).fill(1), levels:Array(10).fill(5),
    temps:[50,55,60,65,70,75,80,85,90,95] },
  gpu_switch:{ supported:true, igpu:1, gsync:null },
  gpu_fan:{ supported:true, auto:true, targets:[50,45], temp:55, limit:85, minimum:45, maximum:90 }
};
const api = { hardware_summary: () => state };
for (const key of ["gpu_switch","apply_fan_curve","desktop_gpu_fan"])
  api[key] = (...args) => writes.push([key,...args]);
const ui = vm.runInNewContext(fs.readFileSync("web/controls_v2.js","utf8") + "\nControlsV2", {
  document, window:{ addEventListener(){}, pywebview:{api} },
  localStorage:{ getItem:k => drafts.get(k), setItem:(k,v) => drafts.set(k,v) }
});
(async () => {
  wire();
  await ui.loadHardware();
  assert.equal(mode.options[3].disabled,true);
  inputs()[9].value = "7.5";
  await nodes["hw-fan-save"].onclick();
  await nodes["hw-fan-apply"].onclick();
  assert.equal(drafts.size,0);
  inputs()[9].value = "8";
  await nodes["hw-fan-save"].onclick();
  inputs()[9].value = "6";
  await nodes["hw-fan-load"].onclick();
  assert.equal(inputs()[9].value,8);
  assert.equal(writes.length,0);
  await nodes["hw-fan-apply"].onclick();
  const curve = writes.pop();
  assert.equal(curve[1][9],8);
  assert.deepEqual(curve[3].levels, state.fan.levels);
  assert.deepEqual(curve[3].temps, state.fan.temps);
  state.fan.temps[9]++;
  mode.value = "h2";
  await nodes["hw-gpu-apply"].onclick();
  assert.deepEqual(writes.pop(),["gpu_switch",2,null,false]);
  assert.equal(nodes["hw-fan-load"].disabled,true);
  state.fan.temps = [];
  state.gpu_switch = { supported:true, igpu:null, gsync:1 };
  await ui.loadHardware();
  assert.equal(nodes["hw-fan-apply"].disabled,true);
  assert.equal(nodes["hw-fan-save"].disabled,true);
  assert.ok(inputs().every(input => input.disabled));
  assert.equal(mode.options[1].disabled,true);
  mode.value = "h0";
  await nodes["hw-gpu-apply"].onclick();
  assert.deepEqual(writes.pop(),["gpu_switch",null,0,false]);
  assert.match(nodes["hw-gpufan-status"].label,/50% .*45%.*85/);
  const ack = nodes["hw-gpufan-ack"], apply = nodes["hw-gpufan-apply"];
  assert.equal(nodes["hw-gpufan-pct"].min,45);
  assert.equal(nodes["hw-gpufan-pct"].max,90);
  assert.equal(apply.disabled,true);
  ack.checked = true;
  ack.onchange();
  nodes["hw-gpufan-pct"].value = "70";
  await apply.onclick();
  assert.deepEqual(writes.pop(),["desktop_gpu_fan",70,false]);
  assert.equal(apply.disabled,true);
  console.log("Hardware drafts, partial MUX capabilities and GPU fan warning passed");
})().catch(e => { console.error(e); process.exitCode = 1; });
