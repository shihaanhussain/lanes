"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const nodes = {};
class Element {
  querySelector(selector) { return nodes[selector] ??= new Element(); }
  setAttribute() {}
  addEventListener() {}
  showModal() { this.open = true; }
  append(...children) { this.children = children; }
  replaceChildren(...children) { this.children = children; this.selectedIndex = 0; }
}
const document = {body: new Element(), createElement: () => new Element()};
const before = {measured: 1, sessions: 1, seconds: 300, average_fps: 60, low1_fps: 40};
const after = {...before, average_fps: 75, low1_fps: 30};
const pair = {game: "O'Brien.exe", title: "Gaming · #1 → #2", labels: ["Before", "After"], before, after,
  complete: true, change_percent: {average_fps: 25, low1_fps: -25}, reasons: [], recommendations: ["Repeat"]};
const profiles = {...pair, title: "Baseline vs Gaming", labels: ["Baseline", "Gaming"],
  before: {...before, measured: 2, sessions: 2, low1_fps: null}, change_percent: {average_fps: 25}};
const games = [{...pair, alternatives: [profiles]}];
const window = {pywebview: {api: {game210_comparisons: async () => ({games})}}};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../web/feature_game.js"), "utf8"),
  {window, document, Option: class { constructor(text) { this.text = text; } }});

(async () => {
  await window.Lanes210_game.open();
  const get = key => nodes["[data-game210=" + key + "]"];
  const lowChange = () => get("metrics").children[2].children[3].textContent;
  assert.equal(nodes.select.children[0].text, "O'Brien.exe");
  assert.equal(get("left").textContent, "Before");
  assert.match(lowChange(), /25%/);
  const selector = nodes["#game210-pair"];
  selector.selectedIndex = 1;
  selector.onchange();
  assert.equal(get("left").textContent, "Baseline");
  assert.equal(get("pooled").hidden, false);
  assert.equal(lowChange(), "Unavailable");
  selector.selectedIndex = 0;
  selector.onchange();
  assert.equal(get("pooled").hidden, true);
  assert.equal(get("right").textContent, "After");
  console.log("Game Intelligence comparison selector passed");
})();
