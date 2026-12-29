// Screenshots, marking them up, screen recording, and stills from a video.
const SH = { s: null, r: null, f: null, t: 0, thumbs: {}, want: null };
const shWhen = t => new Date(t * 1000).toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" });
const shTime = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}.${String(Math.floor(s % 1 * 100)).padStart(2, "0")}`;

// ---------- the list of captures, on both pages ----------
async function shList(box, items, empty) {
  const sig = JSON.stringify(items);
  if (box.dataset.sig === sig) return;
  box.dataset.sig = sig;
  box.innerHTML = items.map(x => `<button class="sh-one" data-name="${esc(x.name)}" data-kind="${x.kind}"><span class="sh-pic"></span><b>${esc(x.name.split(" ")[0])}</b><small>${esc(shWhen(x.t))}</small></button>`).join("")
    || `<p class="muted small">${esc(empty)}</p>`;
  for (const b of $$(".sh-one", box)) {
    if (!b.isConnected) break;
    const n = b.dataset.name;
    SH.thumbs[n] ??= await call("shots_thumb", n);
    if (SH.thumbs[n] && b.isConnected) $(".sh-pic", b).style.backgroundImage = `url("${SH.thumbs[n]}")`;
  }
}
async function loadShots() {
  const mine = SH.revision = (SH.revision || 0) + 1;
  const s = await call("shots_state");
  if (mine !== SH.revision) return;
  SH.s = s;
  $("#sh-copy").checked = s.options.copy; $("#sh-open").checked = s.options.open;
  $("#sh-off").hidden = !s.busy;
  $$("#sh-go button, #rec-go button").forEach(b => { b.disabled = s.busy; });
  if (tab === "shots") shList($("#sh-list"), s.recent.filter(x => x.kind === "picture"), "Nothing yet. Your screenshots will show here.");
  if (tab === "record") shList($("#rec-list"), s.recent.filter(x => x.kind === "video"), "Nothing yet. Your recordings will show here.");
}
async function shDo(name, what) {
  if (what === "mark") return shMark(name);
  if (what === "open" || what === "show") { if (!(await call("shots_open", name, what === "show"))) toast("That file isn't there any more."); return; }
  if (what === "words") {
    const [text, why] = await call("shots_words", name);
    if (why) return toast(why, 6000);
    return toast(`Copied: ${text.replace(/\s+/g, " ").slice(0, 90)}${text.length > 90 ? "…" : ""}`, 5000);
  }
  const why = await call({ copy: "shots_copy", pin: "shots_pin", bin: "shots_remove" }[what], name);
  toast(why || { copy: "Copied", pin: "Pinned on top. Double-click it to close it.", bin: "Moved to the Recycle Bin" }[what], why ? 6000 : 3000);
  if (what === "bin") loadShots();
}
document.addEventListener("click", e => {
  const b = e.target.closest(".sh-one"); if (!b) return;
  const n = b.dataset.name, pic = b.dataset.kind === "picture", go = w => ({ run: () => shDo(n, w) });
  popMenu(b, [...(pic ? [{ label: "Mark up", ...go("mark") }, { label: "Copy", ...go("copy") }, { label: "Copy the words in it", ...go("words") }, { label: "Pin on top", ...go("pin") }] : []),
    { label: "Open", ...go("open") }, { label: "Show in its folder", ...go("show") }, "-", { label: "Move to the Recycle Bin", ...go("bin") }]);
});
$("#sh-go").addEventListener("click", async e => {
  const b = e.target.closest("[data-take]"); if (!b || SH.taking) return;
  SH.taking = true;
  try {
    const r = await busy(b, () => call("shots_take", b.dataset.take));
    loadShots();
    if (!r) return;
    if (r.error) return toast(r.error, 6000);
    if (r.words) return Productivity.words(r.words);
    if (r.color) return toast(`${r.color} copied`);
    if (r.name) { toast(r.copied ? "Saved and copied" : "Saved"); if (r.open) shMark(r.name); }
  } finally { SH.taking = false; }
});
for (const k of ["copy", "open"]) $(`#sh-${k}`).onchange = async e => {
  const box = e.target; box.disabled = true;
  try { const why = await call("shots_option", k, box.checked); if (why) toast(why, 6000); }
  catch { /* call already showed the error */ }
  finally { box.disabled = false; loadShots(); }
};
$("#sh-folder").onclick = $("#rec-folder").onclick = () => call("shots_open", "", true);

// ---------- marking up ----------
async function shMark(name) {
  const src = await call("shots_picture", name);
  if (!src) return toast("That picture isn't there any more.");
  const im = new Image(); im.src = src; await im.decode();
  const bg = document.createElement("div"), marks = [], COLS = [["#e5484d", "Red"], ["#ffd60a", "Yellow"], ["#30a46c", "Green"], ["#2f55d8", "Blue"], ["#14161b", "Black"], ["#ffffff", "White"]];
  let tool = "arrow", col = COLS[0][0], now = null, saved = 0, acting = false;
  bg.className = "modal-bg mk"; bg.tabIndex = -1;
  bg.innerHTML = `<div class="mk-bar" role="toolbar" aria-label="Mark up"><div class="seg">${[["arrow", "Arrow"], ["box", "Box"], ["pen", "Draw"], ["text", "Text"], ["num", "Number"], ["hide", "Hide"]].map(([v, t]) => `<button data-v="${v}">${t}</button>`).join("")}</div>
    <div class="mk-cols">${COLS.map(([c, n]) => `<button data-col="${c}" style="--c:${c}" aria-label="${n}" aria-pressed="${c === col}"></button>`).join("")}</div>
    <button class="btn sm ghost" data-do="undo">Undo</button><span class="spacer"></span>
    <button class="btn sm ghost" data-do="close">Close</button><button class="btn sm" data-do="copy">Copy</button><button class="btn sm primary" data-do="save">Save</button></div><div class="mk-stage"><canvas></canvas></div>`;
  const unmount = mountModal(bg);
  const cv = $("canvas", bg), g = cv.getContext("2d"), W = cv.width = im.naturalWidth, H = cv.height = im.naturalHeight, u = Math.max(3, Math.min(W, H) / 200);
  const ink = c => /^#(ffd60a|ffffff)$/.test(c) ? "#14161b" : "#fff";
  function draw() {
    g.drawImage(im, 0, 0);
    for (const m of now ? [...marks, now] : marks) {
      const { x, y, X, Y, c } = m, l = Math.max(0, Math.min(x, X)), t = Math.max(0, Math.min(y, Y)), w = Math.min(W, Math.max(x, X)) - l, h = Math.min(H, Math.max(y, Y)) - t;
      g.strokeStyle = g.fillStyle = c; g.lineWidth = u; g.lineCap = g.lineJoin = "round";
      if (m.tool === "hide" && w > 1 && h > 1) {  // a few big blocks: too little is left to work the words out again
        const n = Math.max(1, Math.round(w / Math.max(h / 2, u * 6))), k = Math.max(1, Math.round(h / Math.max(h / 2, u * 6))), s = Object.assign(document.createElement("canvas"), { width: n, height: k }), q = s.getContext("2d");
        q.imageSmoothingQuality = "high"; q.drawImage(im, l, t, w, h, 0, 0, n, k);
        g.imageSmoothingEnabled = false; g.drawImage(s, 0, 0, n, k, l, t, w, h); g.imageSmoothingEnabled = true;
      } else if (m.tool === "box") { g.beginPath(); g.roundRect(l, t, w, h, u * 1.5); g.stroke(); }
      else if (m.tool === "pen") { g.beginPath(); m.pts.forEach((p, i) => g[i ? "lineTo" : "moveTo"](...p)); g.stroke(); }
      else if (m.tool === "arrow") {
        const a = Math.atan2(Y - y, X - x), d = Math.min(u * 5, Math.hypot(X - x, Y - y) / 2), p = (r, s) => [X - r * Math.cos(a + s), Y - r * Math.sin(a + s)];
        if (d < 1) continue;
        g.beginPath(); g.moveTo(x, y); g.lineTo(...p(d * .7, 0)); g.stroke(); g.beginPath(); g.moveTo(X, Y); g.lineTo(...p(d, .45)); g.lineTo(...p(d, -.45)); g.closePath(); g.fill();
      } else if (m.tool === "num") {
        const r = u * 4.5; g.beginPath(); g.arc(x, y, r, 0, 7); g.fill();
        g.fillStyle = ink(c); g.font = `600 ${r * 1.15}px "Segoe UI Variable Text","Segoe UI",sans-serif`; g.textAlign = "center"; g.textBaseline = "middle"; g.fillText(m.n, x, y + r * .06);
      } else if (m.tool === "text") {
        g.font = `600 ${u * 6.5}px "Segoe UI Variable Text","Segoe UI",sans-serif`; g.textAlign = "left"; g.textBaseline = "top";
        g.lineWidth = u * .9; g.strokeStyle = ink(c); g.strokeText(m.text, x, y); g.fillText(m.text, x, y);
      }
    }
  }
  const at = e => { const r = cv.getBoundingClientRect(); return [(e.clientX - r.left) * W / r.width, (e.clientY - r.top) * H / r.height]; };
  const cols = () => $$("[data-col]", bg).forEach(b => { const on = b.dataset.col === col; b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); });
  function words(e, x, y) {
    const i = Object.assign(document.createElement("input"), { className: "field mk-text", placeholder: "Text", ariaLabel: "Text to add" });
    i.style.left = `${Math.min(e.clientX, innerWidth - 240)}px`; i.style.top = `${e.clientY - 8}px`;
    let over = false;
    const end = ok => { if (over) return; over = true; if (ok && i.value.trim()) { marks.push({ tool: "text", x, y, c: col, text: i.value.trim() }); draw(); } i.remove(); bg.focus(); };
    i.onkeydown = k => { k.stopPropagation(); if (k.key === "Enter") end(true); if (k.key === "Escape") end(false); };
    i.onblur = () => end(true);
    bg.append(i); setTimeout(() => i.focus());
  }
  cv.onpointerdown = e => {
    if (e.button) return;
    const [x, y] = at(e);
    if (tool === "text") { e.preventDefault(); return words(e, x, y); }
    if (tool === "num") { marks.push({ tool, x, y, X: x, Y: y, c: col, n: marks.filter(m => m.tool === "num").length + 1 }); return draw(); }
    now = { tool, x, y, X: x, Y: y, c: col, pts: [[x, y]] }; cv.setPointerCapture(e.pointerId);
  };
  cv.onpointermove = e => { if (!now) return; [now.X, now.Y] = at(e); now.pts.push([now.X, now.Y]); draw(); };
  cv.onpointerup = cv.onpointercancel = () => { if (!now) return; if (Math.hypot(now.X - now.x, now.Y - now.y) > u || now.pts.length > 4) marks.push(now); now = null; draw(); };
  const close = async () => { if (marks.length > saved && !(await modal({ title: "Close without saving?", body: "What you drew on this picture will be lost. The screenshot itself stays.", ok: "Close", danger: true }))) return bg.focus(); unmount(); };
  const act = {
    undo: () => { marks.pop(); draw(); }, close,
    copy: async () => { if (acting) return; acting = true; try { const why = await call("shots_copy_marked", cv.toDataURL("image/png")); toast(why || "Copied"); if (!why) saved = marks.length; } finally { acting = false; } },
    save: async () => { if (acting) return; acting = true; try { const [, why] = await call("shots_save", name, cv.toDataURL("image/png")); if (why) return toast(why, 6000); toast("Saved as a new picture"); unmount(); loadShots(); } finally { acting = false; } },
  };
  bg.addEventListener("click", e => { const b = e.target.closest("[data-do]"), d = b?.dataset.do, c = e.target.closest("[data-col]")?.dataset.col; if (d) (d === "copy" || d === "save" ? busy(b, () => act[d]()) : act[d]()); if (c) { col = c; cols(); } });
  bg.addEventListener("keydown", e => {
    const k = e.ctrlKey && { z: "undo", c: "copy", s: "save" }[e.key.toLowerCase()];
    if (k) { e.preventDefault(); act[k](); } else if (e.key === "Escape") { e.stopPropagation(); close(); }
  });
  seg($(".seg", bg), tool, v => { tool = v; }); cols(); draw();
}

// ---------- recording ----------
const loadRec = pagePoll("record", 500, () => Promise.all([call("rec_state"), call("film_state")]), ([r, film]) => {
  SH.r = r;
  const on = r.state === "recording";
  $("#rec-need").hidden = r.ready; $("#rec-main").hidden = !r.ready;
  $("#rec-get").disabled = !!r.helper.busy; $("#rec-get").textContent = r.helper.busy ? "Getting it…" : "Get ffmpeg…";
  $("#rec-why").textContent = r.helper.ok === false && r.helper.msg ? r.helper.msg : "";
  $("#rec-go").hidden = !!r.state; $("#rec-now").hidden = !r.state;
  $("#rec-time").textContent = on ? `${Math.floor(r.secs / 60)}:${String(r.secs % 60).padStart(2, "0")}` : { picking: "Getting ready…", saving: "Saving…" }[r.state] || "";
  $("#rec-stop").hidden = !on;
  const o = r.options; seg($("#rec-kind"), o.kind, v => recSet("kind", v)); seg($("#rec-fps"), String(o.fps), v => recSet("fps", +v));
  $("#rec-sound").checked = o.sound; $("#rec-mic").checked = o.mic;
  $$("#rec-main .rec-vid").forEach(x => { x.hidden = o.kind === "gif"; }); $("#rec-gif").hidden = o.kind !== "gif";
  if (SH.was && !r.state) { if (r.error) toast(r.error, 8000); else if (r.last) toast("Recording saved"); loadShots(); }
  SH.was = r.state;
  drawFilm(film);
  return r.state || r.helper.busy || SH.f.busy;
});
const recSet = async (k, v, box) => {
  if (box) box.disabled = true;
  try { const why = await call("rec_option", k, v); if (why) toast(why); }
  catch { /* call already showed the error */ }
  finally { if (box) box.disabled = false; loadRec(); }
};
$("#rec-sound").onchange = e => recSet("sound", e.target.checked, e.target);
$("#rec-mic").onchange = e => recSet("mic", e.target.checked, e.target);
$("#rec-go").addEventListener("click", async e => {
  const w = e.target.closest("[data-rec]")?.dataset.rec;
  if (!w || SH.starting) return;
  SH.starting = true;
  try {
    const why = await call("rec_start", w);
    if (why) toast(why, 6000);
    await loadRec();
  } finally { SH.starting = false; }
});
$("#rec-stop").onclick = e => busy(e.currentTarget, async () => { await call("rec_stop"); loadRec(); });
$("#rec-get").onclick = async e => { if (await busy(e.currentTarget, async () => { const why = await getHelper("ffmpeg"); if (why) toast(why); return 1; })) loadRec(); };

// ---------- stills from a video ----------
function drawFilm(f) {
  const was = SH.f; SH.f = f;
  $("#film-view").hidden = !f.name; $("#film-open").textContent = f.name ? "Open another…" : "Open a video…";
  $("#film-name").textContent = f.name ? `${f.name} · ${f.w} × ${f.h}${f.hdr ? " · HDR, saved in normal colours" : ""}` : "";
  $("#film-all").textContent = f.busy ? "Stop" : "One from each scene"; $("#film-open").disabled = f.busy;
  $("#film-said").textContent = f.error || (f.busy ? (f.of ? `Saving ${f.done} of ${f.of}` : "Looking for scenes…") : f.saved.length ? `${f.saved.length} stills saved` : "");
  if (was?.busy && !f.busy) loadShots();
}
async function filmLook(t) {  // only the newest wish is drawn: a slider asks faster than a video answers
  const f = SH.f; SH.t = Math.max(0, Math.min(t, f.secs - 1 / f.fps));
  $("#film-at").value = SH.t; $("#film-t").textContent = `${shTime(SH.t)} of ${shTime(f.secs)}`;
  const pending = SH.want;
  SH.want = { time: SH.t };
  if (pending) return;
  while (SH.want) {
    const request = SH.want;
    try {
      const src = await call("film_look", request.time);
      if (src && request === SH.want) $("#film-pic").src = src;
    } catch { /* call has already shown the error */ }
    if (request === SH.want) SH.want = null;
  }
}
$("#film-open").onclick = e => busy(e.currentTarget, async () => {
  const f = await call("film_open"); if (!f) return;
  drawFilm(f); if (!f.name) return;
  $("#film-pic").removeAttribute("src");
  Object.assign($("#film-at"), { min: 0, max: f.secs, step: 1 / f.fps });
  filmLook(0);
});
$("#film-at").oninput = e => filmLook(+e.target.value);
$("#film-view").addEventListener("click", e => { const n = e.target.closest("[data-step]")?.dataset.step; if (n) filmLook(SH.t + (n.endsWith("s") ? parseFloat(n) : n / SH.f.fps)); });
$("#film-save").onclick = e => busy(e.currentTarget, async () => { const [name, why] = await call("film_save", SH.t); toast(why || `Saved: ${SH.f.w} × ${SH.f.h}`); if (name) loadShots(); });
$("#film-all").onclick = e => busy(e.currentTarget, async () => { const why = SH.f.busy ? (await call("film_stop"), "") : await call("film_scenes"); if (why) toast(why); loadRec(); });
