"use strict";

const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const path = require("node:path");
const {test} = require("node:test");
const vm = require("node:vm");

const web = name => readFileSync(path.join(__dirname, "..", "web", name), "utf8");

function fixture() {
  const devicesRequested = [], timers = new Map(), audio = [];
  let reads = 0, probes = 0, nextTimer = 0, dialog;
  const document = new EventTarget();
  const window = new EventTarget();
  const launcher = {isConnected: true, focus() { document.activeElement = this; }};
  document.activeElement = launcher;
  const node = () => ({
    focus() { document.activeElement = this; },
    play: async () => {},
    setAttribute() {},
    hidden: false
  });
  document.body = { append(el) { dialog = el; } };
  document.createElement = () => {
    const controls = new Map();
    return Object.assign(new EventTarget(), {
      setAttribute() {},
      showModal() { this.open = true; this.querySelector("[data-close]").focus(); },
      close() { this.open = false; this.dispatchEvent(new Event("close")); },
      remove() { this.removed = true; },
      querySelector(selector) {
        const marker = selector.startsWith("[") ? selector.slice(1, -1) : "<" + selector;
        assert.ok(this.innerHTML.includes(marker), "Missing element " + selector);
        if (!controls.has(selector)) controls.set(selector, node());
        return controls.get(selector);
      },
      querySelectorAll(selector) {
        assert.equal(selector, "[data-start]");
        return ["camera", "mic", "tone"].map(start => Object.assign(
          this.querySelector('[data-start="' + start + '"]'), {dataset: {start}}));
      }
    });
  };
  window.pywebview = {api: {
    meeting210_status: async () => {
      reads++;
      return {dnd: true, mode: "Focus", audio: {input: {name: "<Fixture mic>", muted: true}}};
    },
    meeting210_connection: async () => {
      probes++;
      return {state: "sampled", sent: 3, lost: 1, mean: 12, jitter: 2};
    }
  }};
  window.AudioContext = class {
    constructor() { audio.push(this); }
    resume() { return Promise.resolve(); }
    close() { this.closed = true; return Promise.resolve(); }
    audioWorklet = {addModule: async source => {
      vm.runInNewContext(source, {
        AudioWorkletProcessor: class {}, currentFrame: 0, sampleRate: 48000,
        registerProcessor: (name, Processor) => { this.processor = new Processor(); }
      });
    }};
    createAnalyser() { return {}; }
    createMediaStreamSource() { return {connect() {}}; }
    createOscillator() {
      return this.tone = {frequency: {}, connect() {}, start() {}, stop() {}};
    }
    createGain() {
      return {gain: {setValueAtTime() {}, linearRampToValueAtTime() {}}, connect() {}};
    }
  };
  const navigator = {mediaDevices: {getUserMedia(options) {
    return new Promise((resolve, reject) => devicesRequested.push({options, resolve, reject}));
  }}};
  const set = (fn, ms) => { timers.set(++nextTimer, {fn, ms}); return nextTimer; };
  const clear = id => timers.delete(id);
  vm.runInNewContext(web("feature_meeting.js"), {
    document, window, navigator, Event,
    Blob: class { constructor([source]) { this.source = source; } },
    URL: { createObjectURL: blob => blob.source, revokeObjectURL() {} },
    AudioWorkletNode: class {
      constructor(graph) {
        this.port = {postMessage: data => this.port.onmessage?.({data})};
        graph.processor.port = this.port;
      }
      disconnect() {}
    },
    setTimeout: set, setInterval: set, clearTimeout: clear, clearInterval: clear
  });
  return {
    open: window.Lanes210_meeting.open, window, navigator, document, launcher, devicesRequested, audio, timers,
    get dialog() { return dialog; }, get reads() { return reads; }, get probes() { return probes; },
    get: selector => dialog.querySelector(selector),
    tick(ms) {
      const timer = [...timers.values()].find(entry => entry.ms === ms);
      assert.ok(timer, "Missing timer for " + ms);
      timer.fn();
    }
  };
}

function fakeStream() {
  const track = Object.assign(new EventTarget(), {
    readyState: "live", stopped: false, stop() { this.stopped = true; }
  });
  return {track, getTracks: () => [track], getVideoTracks: () => [track], getAudioTracks: () => [track]};
}

test("the registered entry opens a read-only preflight with opt-in networking", async () => {
  const index = web("index.html");
  assert.ok(index.indexOf('src="feature_meeting.js"') >= 0);
  assert.ok(index.indexOf('src="feature_meeting.js"') < index.indexOf('src="shell.js"'));
  assert.match(web("shell.js"), /\["Meeting Mode",.*Lanes210_meeting\.open\(\)/);
  const f = fixture();
  f.open();
  f.open();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(f.reads, 1);
  assert.equal(f.probes, 0);
  assert.equal(f.devicesRequested.length, 0);
  assert.equal(f.timers.size, 0);
  assert.equal(f.get("[data-input]").textContent, "Windows default · <Fixture mic> · Muted");
  assert.equal(f.get("[data-dnd]").textContent, "Do Not Disturb: On");
  await f.get("[data-network]").onclick();
  assert.equal(f.probes, 1);
  assert.match(f.get("[data-network-note]").textContent, /2 of 3 replies · 12 ms average/);
  f.get("[data-close]").onclick();
  assert.equal(f.dialog.removed, true);
  assert.equal(f.document.activeElement, f.launcher);
});

test("camera uses video only and releases tracks on timeout, Escape, and late permission", async () => {
  const f = fixture();
  f.open();
  const camera = f.get('[data-start="camera"]');
  let run = camera.onclick();
  const request = f.devicesRequested[0];
  assert.equal(request.options.video, true);
  assert.equal(request.options.audio, false);
  const stream = fakeStream();
  request.resolve(stream);
  await run;
  assert.equal(f.get("video").srcObject, stream);
  f.tick(10000);
  assert.ok(stream.track.stopped);
  assert.equal(f.get("video").srcObject, null);

  run = camera.onclick();
  const late = fakeStream();
  f.dialog.dispatchEvent(new Event("cancel", {cancelable: true}));
  f.devicesRequested[1].resolve(late);
  await run;
  assert.ok(late.track.stopped);
  assert.equal(f.timers.size, 0);
});

test("microphone displays a timed peak, and hiding the window stops sound checks", async () => {
  const f = fixture();
  f.open();
  const run = f.get('[data-start="mic"]').onclick();
  const request = f.devicesRequested[0];
  assert.equal(request.options.video, false);
  assert.equal(request.options.audio, true);
  const stream = fakeStream();
  request.resolve(stream);
  await run;
  // A pulse between two old 80ms UI polls still reaches the render processor.
  for (let block = 0; block < 30; block++) {
    const samples = new Float32Array(128);
    if (block === 12) samples[0] = 0.5;
    f.audio[0].processor.process([[samples]]);
  }
  assert.equal(f.get("meter").value, 50);
  f.tick(5000);
  assert.match(f.get('[data-note="mic"]').textContent, /Peak 50%/);
  assert.ok(stream.track.stopped);
  assert.ok(f.audio[0].closed);

  await f.get('[data-start="tone"]').onclick();
  assert.equal(f.devicesRequested.length, 1);
  f.document.hidden = true;
  f.document.dispatchEvent(new Event("visibilitychange"));
  assert.ok(f.audio[1].closed);
  assert.equal(f.timers.size, 0);
});

test("late bridge enables status and gateway without probing", async () => {
  const f = fixture();
  const bridge = f.window.pywebview;
  delete f.window.pywebview;
  f.open();
  assert.ok(f.get("[data-network]").hidden);
  f.window.pywebview = bridge;
  f.window.dispatchEvent(new Event("pywebviewready"));
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(f.reads, 1);
  assert.equal(f.probes, 0);
  assert.equal(f.get("[data-network]").hidden, false);
  assert.equal(f.get("[data-refresh]").hidden, false);
});

test("stalled camera cannot block microphone or retain a late stream", async () => {
  const f = fixture();
  f.open();
  const camera = f.get('[data-start="camera"]').onclick();
  f.tick(20000);
  f.dialog.close();
  f.open();
  const microphone = f.get('[data-start="mic"]').onclick();
  const mic = fakeStream(), late = fakeStream();
  f.devicesRequested[1].resolve(mic);
  await microphone;
  f.devicesRequested[0].resolve(late);
  await camera;
  assert.ok(late.track.stopped);
  assert.ok(!mic.track.stopped);
  f.window.dispatchEvent(new Event("lanes-media-hide"));
  assert.ok(mic.track.stopped && f.dialog.removed);
  assert.equal(f.timers.size, 0);
});

test("native minimize releases video and tray hide removes idle modal", async () => {
  const f = fixture();
  f.open();
  const camera = f.get('[data-start="camera"]').onclick();
  const stream = fakeStream();
  f.devicesRequested[0].resolve(stream);
  await camera;
  f.window.dispatchEvent(new Event("lanes-media-hide"));
  assert.ok(stream.track.stopped && f.dialog.removed);
  f.open();
  f.document.hidden = true;
  f.document.dispatchEvent(new Event("visibilitychange"));
  assert.ok(f.dialog.removed);
});

test("same-task reopen cleans previous stream before queued close", async () => {
  const f = fixture();
  f.open();
  const camera = f.get('[data-start="camera"]').onclick();
  const stream = fakeStream();
  f.devicesRequested[0].resolve(stream);
  await camera;
  const old = f.dialog;
  old.close = () => { old.open = false; };
  old.close();
  f.open();
  assert.ok(old.removed && stream.track.stopped);
  old.dispatchEvent(new Event("close"));
  assert.ok(f.dialog.open);
  f.get("[data-close]").onclick();
  assert.ok(f.dialog.removed);
});

test("opening Meeting Mode releases Audio Studio before another mic test", async () => {
  const f = fixture();
  const fields = new Map();
  const make = () => ({style: {}, append() {}, setAttribute() {}, closest: () => new EventTarget()});
  const get = id => {
    if (!fields.has(id)) fields.set(id, make());
    return fields.get(id);
  };
  const document = new EventTarget();
  Object.assign(document, {getElementById: get, createElement: make, querySelector: () => f.dialog?.open});
  vm.runInNewContext(web("studio.js") + "\nwireStudio(null,null,()=>{});", {
    document, window: f.window, navigator: f.navigator, AudioContext: f.window.AudioContext,
    setTimeout, clearTimeout, setInterval, clearInterval
  });
  const studio = get("noise-start").onclick();
  const stream = fakeStream();
  stream.track.getSettings = () => ({noiseSuppression: true});
  f.devicesRequested[0].resolve(stream);
  await studio;
  assert.equal(stream.track.stopped, false);
  f.open();
  assert.ok(stream.track.stopped && f.audio[0].closed);
  await get("noise-start").onclick();
  assert.equal(f.devicesRequested.length, 1);
});
