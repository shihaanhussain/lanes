"use strict";
(() => {
  const root = document.getElementById("rp-root");
  if (!root) return;
  const get = id => document.getElementById("rp-" + id);
  root.innerHTML = `
    <div class="rp-row"><h2>Instant replay</h2><label>Layout
      <select id="rp-layout">
        <option value="quick">A · Quick save</option>
        <option value="timeline" selected>B · Timeline</option>
        <option value="performance">C · Performance</option>
      </select></label></div>
    <div class="rp-row">
      <b id="rp-number">Off</b>
      <label>Replay buffer<select id="rp-seconds">
        <option value="15">15 seconds</option><option value="30" selected>30 seconds</option>
        <option value="60">60 seconds</option><option value="120">120 seconds</option></select></label>
    </div>
    <p>Records the entire primary screen, including notifications and private content. No audio. The sound and microphone controls below apply only to regular recordings.</p>
    <div id="rp-timeline">
      <div id="rp-strip" aria-hidden="true"></div>
      <label for="rp-trim">Keep up to <b id="rp-keep"></b> from the end</label>
      <input type="range" min="1" max="30" step="1" value="30" id="rp-trim">
    </div>
    <div id="rp-budget" hidden>
      <div class="rp-row"><label>Quality limit<select id="rp-quality">
        <option value="low">720p · 15 fps</option>
        <option value="standard">720p · 30 fps</option>
        <option value="high">1080p · 30 fps</option>
      </select></label><span id="rp-mb"></span></div>
      <p id="rp-cost"></p>
      <p>Software encoding uses additional memory and CPU. Choose a lower frame rate for less work. Shorter buffers retain less video.</p>
    </div>
    <p id="rp-status" role="status">Replay starts only after you confirm in Windows.</p>
    <div class="rp-row">
      <button class="btn" id="rp-toggle">Start replay…</button>
      <button class="btn primary" id="rp-save" disabled>Save last clip</button>
    </div>
    <p class="small">Keep Lanes visible. Hiding it, minimizing it, or starting a detected game stops replay and discards unsaved footage. Requires ffmpeg. Saved clips stay in Videos → Lanes.</p>`;
  const live = document.createElement("div");
  live.id = "rp-live";
  live.hidden = true;
  live.innerHTML = '<span id="rp-message" role="status"></span><button id="rp-end">Stop replay</button>';
  document.body.append(live);
  const layout = get("layout"), seconds = get("seconds"), trim = get("trim");
  const quality = get("quality");
  quality.value = "low";
  const key = "lanes-replay-layout";
  try { layout.value = localStorage.getItem(key) || "timeline"; } catch {}
  if (!layout.value) layout.value = "timeline";
  const states = Array.from({length:120}, () => {
    const piece = document.createElement("i");
    get("strip").append(piece);
    return piece;
  });
  let info = {active:false, buffered:0}, action = "", generation = 0, timer, uncertain = false;
  const available = () => Math.min(Number(seconds.value), Math.max(0, Math.floor(info.buffered || 0)));
  const desired = () => layout.value === "timeline" ? Number(trim.value) : Number(seconds.value);
  const keeping = () => Math.min(available(), desired());
  const status = text => { get("status").textContent = text; };
  function paint() {
    const length = Number(seconds.value), running = !!info.active;
    const liveNow = running || uncertain || !!action;
    live.hidden = !liveNow;
    const text = uncertain ? "Replay status unknown" : action === "stop" ? "Stopping replay" :
      action === "start" ? "Replay requested" : "● Recording primary screen";
    if (get("message").textContent !== text) get("message").textContent = text;
    seconds.disabled = liveNow || !!info.busy;
    quality.disabled = seconds.disabled;
    get("toggle").disabled = action === "stop" || (!liveNow && !!info.busy);
    get("toggle").textContent = liveNow ? "Stop replay" : "Start replay…";
    get("end").disabled = action === "stop";
    get("number").textContent = uncertain ? "Check replay" : running ? available()+" / "+length+" s" : "Off";
    get("timeline").hidden = layout.value !== "timeline";
    get("budget").hidden = layout.value !== "performance";
    const rate = {low:2, standard:3, high:4}[quality.value];
    const cap = length === 120 ? rate * 16 : (quality.value === "high" ? 32 : 24);
    get("mb").textContent = "About "+(length*rate/8).toFixed(1)+" MB of video";
    get("cost").textContent = "Target "+rate+" Mbit/s. The "+cap+" MiB video cap may shorten the replay.";
    trim.max = length;
    get("keep").textContent = trim.value+" s";
    trim.setAttribute("aria-valuetext",trim.value+" seconds");
    states.forEach((piece,i) => {
      const bars = Math.max(60, length);
      piece.hidden = i >= bars;
      if (piece.hidden) return;
      const offset = (bars-i)*length/bars;
      piece.className = offset <= keeping() ? "rp-kept" : offset <= available() ? "rp-filled" : "";
    });
    get("save").disabled = !running || !!action || uncertain || !keeping();
    get("save").textContent = action === "save" ? "Saving…" : keeping() ? "Save last "+keeping()+" s" : "Save last clip";
  }
  function indicatorVisible() {
    if (document.hidden || live.hidden) return false;
    const box = live.getBoundingClientRect();
    const front = document.elementFromPoint(box.left+box.width/2, box.top+box.height/2);
    return box.width>0 && box.height>0 && live.contains(front) && getComputedStyle(live).visibility==="visible";
  }
  function schedule() {
    clearTimeout(timer);
    if (info.active || info.busy || uncertain) timer = setTimeout(check,1000);
  }
  async function check() {
    const token = generation;
    if (!uncertain && info.active && !indicatorVisible()) {
      await operate("stop");
      return;
    }
    try {
      const reply = await window.pywebview.api.replay_status(info.active && !uncertain);
      if (token !== generation) return;
      if (uncertain && reply.active) {
        await operate("stop");
        return;
      }
      if (info.active && !reply.active) status(reply.why || "Replay stopped. Unsaved footage discarded.");
      info = reply;
      uncertain = false;
    } catch {
      if (token !== generation) return;
      uncertain = true;
      status("Unable to verify replay. Stop it from the tray if necessary.");
    }
    paint();
    schedule();
  }
  async function operate(kind) {
    if (action && (kind !== "stop" || action === "stop")) return;
    if (kind === "start" && (info.active || document.hidden || uncertain || info.busy)) return;
    if (kind === "save" && (!info.active || uncertain || !keeping())) return;
    const token = ++generation;
    action = kind;
    paint();
    if (kind === "save") schedule();
    else clearTimeout(timer);
    try {
      const bridge = window.pywebview.api;
      const result = kind === "start" ? await bridge.replay_start(Number(seconds.value),quality.value) :
        kind === "stop" ? await bridge.replay_stop() : await bridge.replay_save(keeping());
      if (token !== generation) return;
      info = result;
      uncertain = false;
      status(result.why || (result.path ? "Saved "+result.path :
        kind === "save" ? "No clip was saved." : result.active ? "Recording in memory." : "Replay stopped."));
    } catch {
      if (token !== generation) return;
      uncertain = true;
      status("Cannot confirm replay status. Check the tray.");
    } finally {
      if (token === generation) {
        action = "";
        paint();
        schedule();
      }
    }
  }
  get("end").onclick = () => operate("stop");
  get("toggle").onclick = () => operate(live.hidden ? "start" : "stop");
  get("save").onclick = () => operate("save");
  layout.onchange = () => {
    try { localStorage.setItem(key, layout.value); } catch { status("Layout could not be saved."); }
    paint();
  };
  seconds.onchange = () => { trim.max = seconds.value; trim.value = seconds.value; paint(); };
  trim.oninput = paint;
  quality.onchange = paint;
  document.addEventListener("visibilitychange", () => {
    if (document.hidden && !live.hidden) operate("stop");
  });
  paint();
  root.hidden = false;
})();
