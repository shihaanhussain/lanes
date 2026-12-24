/* Search and Downloads tabs. Uses app.js' helpers ($, call, esc, fmtB, icon, modal, toast, ago, tab). */
// ---------- search ----------
const FD = { s: null, r: null, q: "", at: 0, seq: 0, timer: 0, wait: 0 };
const EXT_ICON = { mp4: "film", mkv: "film", mov: "film", mp3: "music", wav: "music", flac: "music", png: "palette", jpg: "palette", jpeg: "palette", py: "code", js: "code", ts: "code", html: "code", css: "code", json: "code" };
const marked = s => esc(s).replaceAll("\x02", "<mark>").replaceAll("\x03", "</mark>");
function renderFind() {
  const r = FD.r, s = FD.s, body = $("#fd-list");
  if (!s) return;
  if (!s.roots.length) {
    body.innerHTML = `<div class="fd-empty"><b>Pick the folders to search</b><span class="muted small">Lanes reads file names and the words inside documents, notes, code and pictures. The index stays on this PC.</span>
      <div class="toolrow"><button class="btn primary" data-fd-usual>Add Documents, Desktop, Downloads and Pictures</button><button class="btn" data-fd-add>Choose a folder…</button></div></div>`;
    return;
  }
  if (!FD.q.trim()) {
    body.innerHTML = `<div class="fd-tips muted small">${["invoice type:pdf", "report last month", "content:\"connection reset\"", "holiday type:video size:>100mb", "notes modified:7d -draft"].map(t => `<button class="chip" data-fd-try="${esc(t)}">${esc(t)}</button>`).join("")}</div>`;
    return;
  }
  if (!r) return;
  if (r.error) { body.innerHTML = `<div class="muted small">${esc(r.error)}</div>`; return; }
  body.innerHTML = (r.meant ? `<div class="muted small fd-meant">Nothing for “${esc(FD.q)}”. Showing results for <b>${esc(r.meant)}</b>.</div>` : "")
    + (r.items.map((x, i) => `<div class="fd-row${i === FD.at ? " on" : ""}" data-fd="${i}" role="option" aria-selected="${i === FD.at}">
      ${icon(EXT_ICON[x.ext] || "file")}<div class="fd-n"><div class="nm">${esc(x.name)}</div><div class="nt" title="${esc(x.path)}">${esc(x.folder)}</div>${x.snippet ? `<div class="fd-s">${marked(x.snippet)}</div>` : ""}</div>
      <span class="muted small">${ago(x.mtime)}</span><span class="sz">${fmtB(x.size)}</span>
      <button class="btn sm ghost" data-fd-show="${i}" data-tip="Show in File Explorer" aria-label="Show in File Explorer">${icon("external")}</button></div>`).join("")
      || `<div class="muted small">Nothing found${s.running ? " yet. Lanes is still reading your files." : "."}</div>`)
    + (r.more ? `<div class="muted small st-more">More files match. Add a word to narrow it down.</div>` : "");
}
function renderFindState() {
  const s = FD.s;
  const doing = s.paused ? "Paused while your game is on" : s.phase === "words" ? `Reading files · ${s.left.toLocaleString()} left` : "Listing files…";
  $("#fd-sub").textContent = s.running ? doing : s.files ? `${s.files.toLocaleString()} files · ${s.read.toLocaleString()} readable inside` : "";
  $("#fd-now").textContent = s.running && !s.paused ? s.current : s.error || (s.done ? `Up to date ${ago(s.done)}. Lanes looks for changes every half hour while it's open.` : "");
  $("#fd-roots").innerHTML = s.roots.map(r => `<span class="chip">${esc(r)}<button class="chip-x" data-fd-rm="${esc(r)}" aria-label="Stop searching ${esc(r)}">${icon("x")}</button></span>`).join("");
  $("#fd-pics").checked = s.pictures;
  $("#fd-size").textContent = s.bytes ? `Index: ${fmtB(s.bytes)}` : "";
  $("#fd-clear").disabled = s.running || !s.bytes;
  $("#fd-update").disabled = s.running || !s.roots.length;
}
async function findPoll() {
  clearTimeout(FD.timer);
  const was = FD.s?.running;
  FD.s = await call("find_state");
  renderFindState();
  if (!FD.r || !FD.q.trim()) renderFind();
  if (was && !FD.s.running && FD.q.trim()) findNow();
  if (FD.s.running && tab === "search") FD.timer = setTimeout(findPoll, 900);
}
async function findNow() {
  const n = ++FD.seq, q = FD.q;
  if (!q.trim()) { FD.r = null; return renderFind(); }
  const r = await call("find", q);
  if (n !== FD.seq) return;  // a newer search is on its way
  FD.r = r; FD.at = 0; renderFind();
}
async function findOpen(i) {
  const x = FD.r?.items[i];
  if (!x) return;
  const why = await call("find_open", x.path);
  if (why) toast(why, 4200);
}
async function loadFind() { await findPoll(); $("#fd-q").focus(); }
async function findAdd(paths) {
  for (const p of paths) { const why = await call("find_root", p, true); if (why && paths.length === 1) toast(why); }
  findPoll();
}
function wireFind() {
  const q = $("#fd-q");
  q.addEventListener("input", () => { FD.q = q.value; clearTimeout(FD.wait); FD.wait = setTimeout(findNow, 130); });
  q.addEventListener("keydown", e => {
    const n = FD.r?.items.length || 0;
    if ((e.key === "ArrowDown" || e.key === "ArrowUp") && n) {
      e.preventDefault();
      FD.at = (FD.at + (e.key === "ArrowDown" ? 1 : n - 1)) % n;
      renderFind(); $(".fd-row.on")?.scrollIntoView({ block: "nearest" });
    } else if (e.key === "Enter") findOpen(FD.at);
    else if (e.key === "Escape" && q.value) { q.value = FD.q = ""; findNow(); }
  });
  $("#fd-list").addEventListener("click", async e => {
    if (e.target.closest("[data-fd-usual]")) return findAdd(FD.s.suggested);
    if (e.target.closest("[data-fd-add]")) return $("#fd-add").click();
    const t = e.target.closest("[data-fd-try]");
    if (t) { q.value = FD.q = t.dataset.fdTry; q.focus(); return findNow(); }
    const sh = e.target.closest("[data-fd-show]");
    if (sh) { if (!(await call("find_reveal", FD.r.items[+sh.dataset.fdShow].path))) toast("That file isn't there any more."); return; }
    const row = e.target.closest("[data-fd]");
    if (row) { FD.at = +row.dataset.fd; $$(".fd-row").forEach((el, i) => el.classList.toggle("on", i === FD.at)); }
  });
  $("#fd-list").addEventListener("dblclick", e => { const row = e.target.closest("[data-fd]"); if (row && !e.target.closest("button")) findOpen(+row.dataset.fd); });
  $("#fd-add").onclick = async () => { const p = await call("pick_folder"); if (p) findAdd([p]); };
  $("#fd-roots").addEventListener("click", async e => { const b = e.target.closest("[data-fd-rm]"); if (b) { await call("find_root", b.dataset.fdRm, false); findPoll(); } });
  $("#fd-pics").onchange = async e => { await call("find_pictures", e.target.checked); findPoll(); };
  $("#fd-update").onclick = async () => { await call("find_update"); findPoll(); };
  $("#fd-clear").onclick = async () => {
    if (!(await modal({ title: "Delete the search index?", body: "Your files stay as they are. Lanes reads them again the next time it updates the index.", ok: "Delete index", danger: true }))) return;
    const why = await call("find_clear");
    toast(why || "The index is deleted."); FD.r = null; findPoll();
  };
}
// ---------- downloads ----------
const DL = { s: null, got: null, busy: false, timer: 0, pick: new Set() };
const secs = s => { if (s == null) return ""; s = Math.round(s); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = String(s % 60).padStart(2, "0"); return h ? `${h}:${String(m).padStart(2, "0")}:${x}` : `${m}:${x}`; };
const FMT = { mp4: "MP4 · plays almost anywhere", mkv: "MKV · keeps the best quality", webm: "WebM", original: "As the site has it",
  "mp3-320": "MP3 · 320 kbps", "mp3-192": "MP3 · 192 kbps", "mp3-128": "MP3 · 128 kbps, smallest", m4a: "M4A", opus: "Opus", flac: "FLAC · large", wav: "WAV · largest" };
const PICK = { what: "video", kind: "best", video: "", sound: "", subs: "", tags: true };  // kept for the next link
function dlQualities() {
  const g = DL.got, hs = g.list ? [2160, 1440, 1080, 720, 480] : g.heights, top = Math.max(0, ...hs);
  return [["best", g.list || !top ? "Best quality" : `Best (${top}p)`], ...[2160, 1440, 1080, 720, 480].filter(h => g.list || (hs.includes(h) && h < top)).map(h => [String(h), g.list ? `Up to ${h}p` : `${h}p`])];
}
const opts = (list, on) => list.map(([v, t]) => `<option value="${v}" ${v === on ? "selected" : ""}>${esc(t)}</option>`).join("");
function renderGot() {
  const g = DL.got, el = $("#dl-got");
  if (DL.busy) { el.innerHTML = `<div class="st-prog"><span class="spin"></span><b>Looking it up…</b></div>`; return; }
  if (!g) { el.innerHTML = ""; return; }
  if (g.error) { el.innerHTML = `<div class="dl-err small">${esc(g.error)}</div>`; return; }
  const sound = PICK.what === "sound", fs = DL.s.formats[PICK.what], qs = dlQualities();
  const fmt = fs.includes(PICK[PICK.what]) ? PICK[PICK.what] : fs[0], q = qs.some(x => x[0] === PICK.kind) ? PICK.kind : "best";
  el.innerHTML = `<div class="dl-card"><div class="fd-n"><div class="nm">${esc(g.title)}</div><div class="nt">${esc(g.list ? `Playlist · ${g.items.length}${g.total > g.items.length ? ` of ${g.total}` : ""} videos` : [g.by, secs(g.secs), g.site].filter(Boolean).join(" · "))}</div></div>
      <div class="dl-picks"><div class="seg" id="dl-what" role="group" aria-label="What to save"><button data-v="video" class="${sound ? "" : "on"}" aria-pressed="${!sound}">${icon("film")}Video</button><button data-v="sound" class="${sound ? "on" : ""}" aria-pressed="${sound}">${icon("music")}Sound only</button></div>
      ${sound ? "" : `<select class="field" id="dl-kind" aria-label="Quality">${opts(qs, q)}</select>`}
      <select class="field" id="dl-fmt" aria-label="Format">${opts(fs.map(f => [f, FMT[f] || f]), fmt)}</select>
      ${sound || !DL.s.ffmpeg || !(g.list || g.subs?.length) ? "" : `<select class="field" id="dl-subs" aria-label="Subtitles">${opts([["", "No subtitles"], ...(g.list ? [["en", "English subtitles, if any"]] : g.subs)], PICK.subs)}</select>`}<span class="spacer"></span>
      <button class="btn primary" id="dl-add">${icon("download")}${g.list ? `Download ${DL.pick.size}` : "Download"}</button></div>
      ${DL.s.ffmpeg ? `<label class="fd-opt dl-tags"><input type="checkbox" id="dl-tags" ${PICK.tags ? "checked" : ""}>Save the title, artist and cover inside the file</label>` : ""}</div>
    ${g.list ? `<div class="dl-items">${g.items.map((x, i) => `<label class="dl-item"><input type="checkbox" data-dl-i="${i}" ${DL.pick.has(i) ? "checked" : ""}><span class="st-n">${esc(x.title)}</span><span class="muted small">${secs(x.secs)}</span></label>`).join("")}</div>` : ""}`;
  $("#dl-add").disabled = g.list && !DL.pick.size;
  seg($("#dl-what"), PICK.what, v => { if (v !== PICK.what) { PICK.what = v; renderGot(); } });
}
const dlWhat = j => [j.kind === "sound" ? "Sound" : j.kind === "best" ? "Best quality" : `${j.kind}p`, j.fmt === "original" ? "" : j.fmt.toUpperCase().replace("-", " ")].filter(Boolean).join(" · ");
function renderDl() {
  const s = DL.s;
  $("#dl-folder").textContent = s.folder;
  $("#dl-folder").title = s.folder;
  $("#dl-tools").innerHTML = [s.ffmpeg ? "" : "Choosing a format, MP3 and the highest qualities need ffmpeg, which isn't on this PC.",
    s.js ? "" : "Some YouTube videos also need Deno or Node installed."].filter(Boolean).map(t => `<div>${t}</div>`).join("");
  $("#dl-ver").textContent = s.version ? `yt-dlp ${s.version}` : "";
  const word = { waiting: s.held ? "Waiting for your game to end" : "Waiting", cancelled: "Cancelled" };
  $("#dl-list").innerHTML = s.jobs.map(j => {
    const live = j.state === "running" || j.state === "waiting";
    const line = j.state === "running" ? (j.pct == null ? "Starting…" : j.pct >= 99 ? "Finishing the file…" : [`${j.pct}%`, j.size ? fmtB(j.size) : "", j.speed ? `${fmtB(j.speed)}/s` : "", j.eta ? `${secs(j.eta)} left` : ""].filter(Boolean).join(" · "))
      : j.state === "done" ? (j.gone ? "Moved or deleted since" : `${fmtB(j.size)} · ${j.folder}`) : j.state === "failed" ? j.error : word[j.state];
    return `<div class="dl-row"><div class="fd-n"><div class="nm">${esc(j.title)}</div><div class="nt${j.state === "failed" ? " bad" : ""}">${esc(`${dlWhat(j)} · ${line}`)}</div>${j.state === "running" ? `<div class="st-track"><i style="width:${j.pct || 0}%"></i></div>` : ""}</div>
      ${j.state === "done" && !j.gone ? `<button class="btn sm ghost" data-dl-show="${j.id}">Show</button>` : ""}${j.state === "failed" || j.state === "cancelled" ? `<button class="btn sm ghost" data-dl-again="${j.id}">Try again</button>` : ""}
      <button class="btn sm ghost" ${live ? `data-dl-stop="${j.id}">Cancel` : `data-dl-rm="${j.id}">Remove`}</button></div>`;
  }).join("") || `<div class="muted small">Nothing downloaded yet.</div>`;
}
async function dlPoll() {
  clearTimeout(DL.timer);
  DL.s = await call("dl_state");
  renderDl();
  if (DL.s.jobs.some(j => j.state === "running" || j.state === "waiting") && tab === "downloads") DL.timer = setTimeout(dlPoll, 700);
}
async function loadDl() { await dlPoll(); renderGot(); }
async function dlLook() {
  const u = $("#dl-url").value.trim();
  if (!u || DL.busy) return;
  DL.busy = true; DL.got = null; renderGot(); $("#dl-look").disabled = true;
  try { DL.got = await call("dl_probe", u); } finally { DL.busy = false; $("#dl-look").disabled = false; }
  DL.pick = new Set((DL.got?.items || []).map((_, i) => i));
  renderGot();
}
function wireDl() {
  $("#dl-look").onclick = dlLook;
  $("#dl-url").addEventListener("keydown", e => { if (e.key === "Enter") dlLook(); });
  $("#dl-url").addEventListener("paste", () => setTimeout(dlLook, 0));
  $("#dl-got").addEventListener("change", e => { if (e.target.id === "dl-kind") PICK.kind = e.target.value;
    if (e.target.id === "dl-fmt") PICK[PICK.what] = e.target.value;
    if (e.target.id === "dl-subs") PICK.subs = e.target.value;
    if (e.target.id === "dl-tags") PICK.tags = e.target.checked;
    const i = e.target.dataset.dlI; if (i == null) return; e.target.checked ? DL.pick.add(+i) : DL.pick.delete(+i);
    $("#dl-add").innerHTML = `${icon("download")}Download ${DL.pick.size}`; $("#dl-add").disabled = !DL.pick.size; });
  $("#dl-got").addEventListener("click", async e => {
    if (!e.target.closest("#dl-add")) return;
    const g = DL.got, kind = PICK.what === "sound" ? "sound" : $("#dl-kind").value, fmt = $("#dl-fmt").value, subs = $("#dl-subs")?.value || "", list = g.list ? g.items.filter((_, i) => DL.pick.has(i)) : [g];
    let why = "", n = 0;
    for (const x of list) { const w = await call("dl_add", x.url, kind, x.title, fmt, subs, PICK.tags); if (w) why = w; else n++; }
    if (why) toast(why, 4200);
    if (n) toast(n > 1 ? `${n} downloads added.` : "Download added.");  // the link stays, to save it another way too
    dlPoll();
  });
  $("#dl-pick").onclick = async () => { const p = await call("pick_folder"); if (!p) return; const why = await call("dl_folder", p); if (why) toast(why); dlPoll(); };
  $("#dl-list").addEventListener("click", async e => {
    const b = e.target.closest("button"); if (!b) return;
    const d = b.dataset;
    if (d.dlStop) await call("dl_cancel", d.dlStop);
    else if (d.dlRm) await call("dl_forget", d.dlRm);
    else if (d.dlShow) { if (!(await call("dl_reveal", d.dlShow))) toast("That file isn't there any more."); }
    else if (d.dlAgain) { const j = DL.s.jobs.find(x => x.id === d.dlAgain); await call("dl_forget", j.id); const why = await call("dl_add", j.url, j.kind, j.title, j.fmt, j.subs, j.tags); if (why) toast(why); }
    dlPoll();
  });
}
wireFind(); wireDl();
