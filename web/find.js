/* Search and Downloads tabs. Uses app.js' helpers ($, call, esc, fmtB, icon, modal, toast, ago, tab). */
// ---------- search ----------
const FD = { s: null, r: null, q: "", at: 0, seq: 0, wait: 0 };
const EXT_ICON = { mp4: "film", mkv: "film", mov: "film", mp3: "music", wav: "music", flac: "music", png: "palette", jpg: "palette", jpeg: "palette", py: "code", js: "code", ts: "code", html: "code", css: "code", json: "code" };
const marked = s => esc(s).replaceAll("\x02", "<mark>").replaceAll("\x03", "</mark>");
function renderFind() {
  const r = FD.r, s = FD.s, body = $("#fd-list");
  const q = $("#fd-q");
  const has = !!(s?.roots.length && FD.q.trim() && r?.items?.length);
  q.setAttribute("aria-expanded", has);
  if (has) q.setAttribute("aria-activedescendant", "fd-result-" + FD.at);
  else q.removeAttribute("aria-activedescendant");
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
  if (!r) return body.replaceChildren();
  if (r.error) { body.innerHTML = `<div class="muted small">${esc(r.error)}</div>`; return; }
  body.innerHTML = (r.meant ? `<div class="muted small fd-meant">Nothing for “${esc(FD.q)}”. Showing results for <b>${esc(r.meant)}</b>.</div>` : "")
    + (r.items.map((x, i) => `<div class="fd-row${i === FD.at ? " on" : ""}" data-fd="${i}" id="fd-result-${i}" role="option" aria-selected="${i === FD.at}">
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
  setVal($("#fd-roots"), s.roots.map(r => `<span class="chip">${esc(r)}<button class="chip-x" data-fd-rm="${esc(r)}" aria-label="Stop searching ${esc(r)}">${icon("x")}</button></span>`).join(""));
  $("#fd-pics").checked = s.pictures;
  $("#fd-size").textContent = s.bytes ? `Index: ${fmtB(s.bytes)}` : "";
  $("#fd-clear").disabled = s.running || !s.bytes;
  $("#fd-update").disabled = s.running || !s.roots.length;
}
const findPoll = pagePoll("search", 900, () => call("find_state"), s => {
  const was = FD.s?.running;
  FD.s = s;
  renderFindState();
  if (!s.roots.length) { FD.seq++; FD.r = null; }
  if (!FD.r || !FD.q.trim()) renderFind();
  if (was && !s.running && s.roots.length && FD.q.trim()) findNow();
  return s.running;
});
function findSelect(i) {
  FD.at = i;
  $$(".fd-row").forEach((el, k) => {
    el.classList.toggle("on", k === i);
    el.setAttribute("aria-selected", k === i);
  });
  $("#fd-q").setAttribute("aria-activedescendant", "fd-result-" + i);
}
async function findNow() {
  clearTimeout(FD.wait);
  const n = ++FD.seq, q = FD.q;
  if (!q.trim()) { FD.r = null; return renderFind(); }
  let r;
  try { r = await call("find", q); } catch { return; }
  if (n !== FD.seq) return;  // a newer search is on its way
  FD.r = r; FD.at = 0; renderFind();
}
async function findOpen(i) {
  const x = FD.r?.items?.[i];
  if (!x) return;
  const why = await call("find_open", x.path);
  if (why) toast(why, 4200);
}
function loadFind() { $("#fd-q").focus(); return findPoll(); }
async function findAdd(paths) {
  for (const p of paths) { const why = await call("find_root", p, true); if (why) toast(why); }
  findPoll();
}
function wireFind() {
  const q = $("#fd-q");
  q.addEventListener("input", () => {
    ++FD.seq; FD.r = null; FD.q = q.value; renderFind();
    clearTimeout(FD.wait); FD.wait = setTimeout(findNow, 130);
  });
  q.addEventListener("keydown", e => {
    const n = FD.r?.items?.length || 0;
    if ((e.key === "ArrowDown" || e.key === "ArrowUp") && n) {
      e.preventDefault();
      findSelect((FD.at + (e.key === "ArrowDown" ? 1 : n - 1)) % n);
      $(".fd-row.on")?.scrollIntoView({ block: "nearest" });
    } else if (e.key === "Enter") findOpen(FD.at);
    else if (e.key === "Escape" && q.value) { e.stopPropagation(); e.preventDefault(); q.value = FD.q = ""; findNow(); }
  });
  $("#fd-list").addEventListener("click", async e => {
    if (e.target.closest("[data-fd-usual]")) return findAdd(FD.s.suggested);
    if (e.target.closest("[data-fd-add]")) return $("#fd-add").click();
    const t = e.target.closest("[data-fd-try]");
    if (t) { q.value = FD.q = t.dataset.fdTry; q.focus(); return findNow(); }
    const sh = e.target.closest("[data-fd-show]");
    if (sh) { if (!(await call("find_reveal", FD.r.items[+sh.dataset.fdShow].path))) toast("That file isn't there any more."); return; }
    const row = e.target.closest("[data-fd]");
    if (row) { findSelect(+row.dataset.fd); q.focus({ preventScroll: true }); }
  });
  $("#fd-list").addEventListener("dblclick", e => { const row = e.target.closest("[data-fd]"); if (row && !e.target.closest("button")) findOpen(+row.dataset.fd); });
  $("#fd-add").onclick = async () => { const p = await call("pick_folder"); if (p) findAdd([p]); };
  $("#fd-roots").addEventListener("click", e => { const b = e.target.closest("[data-fd-rm]"); if (b) busy(b, async () => { await call("find_root", b.dataset.fdRm, false); findPoll(); }); });
  $("#fd-pics").onchange = async e => {
    const box = e.target; box.disabled = true;
    try { await call("find_pictures", box.checked); }
    catch { /* call already showed the error */ }
    finally { box.disabled = false; findPoll(); }
  };
  $("#fd-update").onclick = async e => { if (await busy(e.currentTarget, async () => { await call("find_update"); return 1; })) findPoll(); };
  $("#fd-clear").onclick = async e => {
    const ran = await busy(e.currentTarget, async () => {
      if (!(await modal({ title: "Delete the search index?", body: "Your files stay as they are. Lanes reads them again the next time it updates the index.", ok: "Delete index", danger: true }))) return;
      const why = await call("find_clear");
      toast(why || "The index is deleted."); ++FD.seq; FD.r = null; return 1;
    });
    if (ran) findPoll();
  };
}
// ---------- downloads ----------
const DL = { s: null, got: null, busy: false, revision: 0, adding: false, pick: new Set(), act: new Set() };
const secs = s => { if (s == null) return ""; s = Math.round(s); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = String(s % 60).padStart(2, "0"); return h ? `${h}:${String(m).padStart(2, "0")}:${x}` : `${m}:${x}`; };
const FMT = { mp4: "MP4 · plays almost anywhere", mkv: "MKV · keeps the best quality", webm: "WebM", original: "As the site has it",
  "mp3-320": "MP3 · 320 kbps", "mp3-192": "MP3 · 192 kbps", "mp3-128": "MP3 · 128 kbps, smallest", m4a: "M4A", opus: "Opus", flac: "FLAC · large", wav: "WAV · largest" };
const PICK = { what: "video", kind: "best", video: "", sound: "", subs: "", tags: true, media: "file", when: "", at: "02:00" };  // kept for the next link
function dlQualities() {
  const g = DL.got, hs = g.list ? [2160, 1440, 1080, 720, 480] : g.heights, top = Math.max(0, ...hs);
  return [["best", g.list || !top ? "Best quality" : `Best (${top}p)`], ...[2160, 1440, 1080, 720, 480].filter(h => g.list || (hs.includes(h) && h < top)).map(h => [String(h), g.list ? `Up to ${h}p` : `${h}p`])];
}
const DL_MAX = 300;
function dlSeries(u) {  // …/photo[01-20].jpg is twenty links
  const m = u.match(/\[(\d{1,6})-(\d{1,6})\]/); if (!m || +m[2] < +m[1]) return [u];
  return Array.from({ length: Math.min(+m[2] - +m[1] + 1, DL_MAX) }, (_, i) => u.replace(m[0], String(+m[1] + i).padStart(m[1].length, "0")));
}
const dlMode = g => g.file ? (g.media && PICK.media === "sound" ? "sound" : "file") : PICK.what;
const opts = (list, on) => list.map(([v, t]) => `<option value="${esc(v)}" ${v === on ? "selected" : ""}>${esc(t)}</option>`).join("");
const dlTypes = g => [...new Set(g.items.map(x => x.type))].map(t => [t, g.items.filter(x => x.type === t).length, g.items.every((x, i) => x.type !== t || DL.pick.has(i))]);
function dlCanWatch(g) {
  if (!g?.error || g.canWatch === false || !/^https?:\/\/\S+$/i.test(DL.url || "")) return false;
  return g.instagram ? g.canWatch === true : !/copy-protected|full web link|public websites/.test(g.error);
}
function dlListCaption(g) {
  return g.watched && g.instagram
    ? `Choose what to download from the Instagram post you opened · ${g.items.length} video${g.items.length === 1 ? "" : "s"}`
    : `Playlist · ${g.items.length}${g.total > g.items.length ? ` of ${g.total}` : ""} videos`;
}
function renderGot() {
  const g = DL.got, el = $("#dl-got");
  const ae = document.activeElement, keep = ae && el.contains(ae) ? (ae.id ? `#${ae.id}` : ae.dataset.dlType ? `[data-dl-type="${CSS.escape(ae.dataset.dlType)}"]` : ae.dataset.dlI != null ? `[data-dl-i="${ae.dataset.dlI}"]` : "") : "";
  if (DL.busy) { el.innerHTML = `<div class="st-prog"><span class="spin"></span><b>${esc(DL.busy === true ? /reddit\.com|redd\.it/i.test(DL.url || "") ? "Reddit opens in its own window. Pass its check there if it asks…" : "Looking it up…" : DL.busy)}</b></div>`; return; }
  if (!g) { el.innerHTML = ""; return; }
  if (g.error) {
    const watch = dlCanWatch(g) ? '<button class="btn sm" id="dl-watch" title="Play the video in the new window, then close it to see what played">' + (g.instagram ? "Open Instagram" : "Open the site") + '</button>' : "";
    el.innerHTML = `<div class="dl-need"><span class="dl-err small">${esc(g.error)}</span>${watch}</div>`;
    return;
  }
  if (!DL.s) return;
  const what = dlMode(g), fs = DL.s.formats[what], qs = dlQualities();
  const startTime = $("#dl-at");
  const fmt = fs.includes(PICK[what]) ? PICK[what] : fs[0], first = g.file ? ["file", "download", "The file"] : ["video", "film", "Video"], q = qs.some(x => x[0] === PICK.kind) ? PICK.kind : "best";
  el.innerHTML = `<div class="dl-card"><div class="fd-n"><div class="nm">${esc(g.title)}</div><div class="nt">${esc(g.page ? `${g.items.length}${g.total > g.items.length ? ` of ${g.total}` : ""} files on ${new URL(g.url).hostname}` : g.links ? "Plain files are saved as they are. The choices below are for videos." : g.file ? [g.size ? fmtB(g.size) : "", g.site, g.resume ? "" : "can't be paused and resumed"].filter(Boolean).join(" · ") : g.list ? dlListCaption(g) : [g.by, secs(g.secs), g.site].filter(Boolean).join(" · "))}</div></div>
      <div class="dl-picks">${g.file && !g.media ? "" : `<div class="seg" id="dl-what" role="group" aria-label="What to save"><button data-v="${first[0]}">${icon(first[1])}${first[2]}</button><button data-v="sound">${icon("music")}Sound only</button></div>`}
      ${what !== "video" ? "" : `<select class="field" id="dl-kind" aria-label="Quality">${opts(qs, q)}</select>`}
      ${what === "file" ? "" : `<select class="field" id="dl-fmt" aria-label="Format">${opts(fs.map(f => [f, FMT[f] || f]), fmt)}</select>`}
      ${what !== "video" || !DL.s.ffmpeg || !(g.list || g.subs?.length) ? "" : `<select class="field" id="dl-subs" aria-label="Subtitles">${opts([["", "No subtitles"], ...(g.list ? [["en", "English subtitles, if any"]] : g.subs)], PICK.subs)}</select>`}
      <select class="field" id="dl-when" aria-label="When to start">${opts([["", "Start now"], ["at", "Start at…"]], PICK.when)}</select>${PICK.when ? `<input class="field" type="time" id="dl-at" value="${PICK.at}" aria-label="Start time">` : ""}<span class="spacer"></span>
      <button class="btn primary" id="dl-add">${icon("download")}${g.list ? `Download ${DL.pick.size}` : "Download"}</button></div>
      ${PICK.when ? `<div class="muted small dl-tags">Lanes has to be open and the PC awake at that time. If not, it starts as soon as they are.</div>` : ""}
      ${DL.s.ffmpeg && what !== "file" ? `<label class="fd-opt dl-tags"><input type="checkbox" id="dl-tags" ${PICK.tags ? "checked" : ""}>Save the title, artist and cover inside the file</label>` : ""}</div>
    ${g.page ? `<div class="dl-types">${dlTypes(g).map(([t, n, on]) => `<label class="dl-item"><input type="checkbox" data-dl-type="${esc(t)}" ${on ? "checked" : ""}>${esc(t)} <span class="muted small">${n}</span></label>`).join("")}</div>` : ""}
    ${g.list ? `<div class="dl-items">${g.items.map((x, i) => `<label class="dl-item"><input type="checkbox" data-dl-i="${i}" ${DL.pick.has(i) ? "checked" : ""}><span class="st-n">${esc(x.title)}</span><span class="muted small">${secs(x.secs)}</span></label>`).join("")}</div>` : ""}`;
  // Retain the edited field and its saved baseline when formats refresh.
  if (startTime) $("#dl-at")?.replaceWith(startTime);
  $("#dl-add").disabled = DL.adding || (g.list && !DL.pick.size);
  if ($("#dl-what")) seg($("#dl-what"), what, v => { if (v !== dlMode(g)) { PICK[g.file ? "media" : "what"] = v; renderGot(); } });
  if (keep && !el.contains(document.activeElement)) $(keep, el)?.focus({ preventScroll: true });
}
const dlWhat = j => j.kind === "file" ? "File" : [j.kind === "sound" ? "Sound" : j.kind === "best" ? "Best quality" : `${j.kind}p`, j.fmt === "original" ? "" : j.fmt.toUpperCase().replace("-", " ")].filter(Boolean).join(" · ");
function renderDl() {
  const s = DL.s;
  $("#dl-folder").textContent = s.folder;
  $("#dl-folder").title = s.folder;
  const h = s.helper, need = (text, id, name) => `<div class="dl-need"><span>${text}</span>${id ? `<button class="btn sm" data-dl-get="${id}" ${h.busy ? "disabled" : ""}>${h.busy === id ? "Getting it…" : `Get ${name}`}</button>` : ""}</div>`;
  $("#dl-tools").innerHTML = (s.ffmpeg ? "" : s.blocked ? need("Windows blocks ffmpeg on this PC, so only the basic formats work.") : need("Choosing a format, MP3 and the highest qualities need ffmpeg.", "ffmpeg", "ffmpeg"))
    + (s.js ? "" : need("Some YouTube videos also need Deno.", "deno", "Deno"));
  $("#dl-ver").textContent = s.version ? `yt-dlp ${s.version}` : "";
  $("#dl-update").disabled = !!h.busy;
  $("#dl-update").textContent = h.busy === "update" ? "Checking…" : "Check for updates";
  if (DL.helper && !h.busy && h.msg) toast(h.msg, h.ok ? 3200 : 7000);
  DL.helper = h.busy;
  if (document.activeElement !== $("#dl-limit")) $("#dl-limit").innerHTML = opts(s.limits.map(n => [String(n), n ? `${n} MB/s` : "No limit"]), String(s.limit));
  $("#dl-game").value = s.game;
  const after = $("#dl-after");
  if (after.dataset.sleep !== String(!!s.sleep) || !after.options?.length) {
    after.dataset.sleep = String(!!s.sleep);
    after.innerHTML = opts([["", "Do nothing"], ...(s.sleep ? [["sleep", "Sleep"]] : []), ["off", "Shut down"]], s.after);
  }
  after.value = s.after;
  const stayFocused = document.activeElement?.id === "dl-stay";
  $("#dl-power").innerHTML = s.power ? `<div class="dl-need"><span><b>Downloads finished. ${s.power.what === "sleep" ? "Sleeping" : "Shutting down"} in ${s.power.left} seconds.</b></span><button class="btn sm primary" id="dl-stay">Cancel</button></div>` : "";
  if (stayFocused) $("#dl-stay")?.focus({ preventScroll: true });
  if (s.why) toast(s.why, 7000);
  $("#dl-all").hidden = !s.jobs.some(j => ["running", "waiting", "paused"].includes(j.state));
  $("#dl-all").textContent = s.jobs.some(j => j.state === "running" || j.state === "waiting") ? "Pause all" : "Resume all";
  const word = { waiting: s.held ? "Waiting for your game to end" : "Waiting", cancelled: "Cancelled" }, clock = t => new Date(t * 1000).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" });
  const focus = document.activeElement;
  const action = focus?.closest?.("#dl-list") && Object.keys(focus.dataset).find(k => k.startsWith("dl"));
  setVal($("#dl-list"), s.jobs.map(j => {
    const id = esc(j.id), dis = DL.act.has(j.id) ? " disabled" : "";
    const live = ["running", "waiting", "paused"].includes(j.state), later = j.state === "waiting" && j.at * 1000 > Date.now();
    const line = later ? `Starts ${clock(j.at)}` : j.state === "paused" ? ["Paused", j.pct ? (j.resume ? `${j.pct}%` : "starts again from 0, as this site can't resume") : ""].filter(Boolean).join(" · ")
      : j.state === "running" ? (j.pct == null ? "Starting…" : j.pct >= 99 ? "Finishing the file…" : [`${j.pct}%`, j.size ? fmtB(j.size) : "", j.speed ? `${fmtB(j.speed)}/s` : "", j.eta ? `${secs(j.eta)} left` : ""].filter(Boolean).join(" · "))
      : j.state === "done" ? (j.gone ? "Moved or deleted since" : `${fmtB(j.size)} · ${j.folder}`) : j.state === "failed" ? j.error : word[j.state];
    return `<div class="dl-row"><div class="fd-n"><div class="nm">${esc(j.title)}</div><div class="nt${j.state === "failed" ? " bad" : ""}">${esc(`${dlWhat(j)} · ${line}`)}</div>${j.state === "running" ? `<div class="st-track"><i style="width:${j.pct || 0}%"></i></div>` : ""}</div>
      ${j.state === "running" || (j.state === "waiting" && !later) ? `<button class="btn sm ghost" data-dl-pause="${id}"${dis}>Pause</button>` : ""}${j.state === "paused" || later ? `<button class="btn sm ghost" data-dl-go="${id}"${dis}>${later ? "Start now" : "Resume"}</button>` : ""}
      ${j.state === "done" && !j.gone ? `<button class="btn sm ghost" data-dl-show="${id}"${dis}>Show</button><button class="btn sm ghost" data-dl-sum="${id}"${dis} title="Compare the file with the checksum its site gives">Check</button>` : ""}${j.kind === "file" && ["paused", "failed"].includes(j.state) ? `<button class="btn sm ghost" data-dl-link="${id}"${dis} title="Check a replacement link for this download">New link</button>` : ""}${j.state === "failed" || j.state === "cancelled" ? `<button class="btn sm ghost" data-dl-go="${id}"${dis}>${j.lookup_post ? "Look up post again" : "Try again"}</button>` : ""}
      ${j.refresh_post ? `<button class="btn sm ghost" data-dl-post="${id}"${dis}>Look up post again</button>` : ""}
      ${j.fresh_copy ? `<button class="btn sm ghost" data-dl-fresh="${id}"${dis}>Start a fresh copy</button>` : ""}
      <button class="btn sm ghost" ${live ? `data-dl-stop="${id}"${dis}>Cancel` : `data-dl-rm="${id}"${dis}>Remove`}</button></div>`;
  }).join("") || `<div class="muted small">Nothing downloaded yet.</div>`);
  if (action && !focus.isConnected) {
    $$("#dl-list button").find(b => b.dataset[action] === focus.dataset[action])?.focus({ preventScroll: true });
  }
}
const dlPoll = pagePoll("downloads", 700, () => call("dl_state"), s => {
  const formatsChanged = !DL.s || DL.s.ffmpeg !== s.ffmpeg;
  DL.s = s; renderDl();
  if (formatsChanged) renderGot();
  return s.helper.busy || s.power || s.jobs.some(j => j.state === "running" || j.state === "waiting");
});
const loadDl = dlPoll;
function dlReset() {
  ++DL.revision;
  DL.got = null; DL.url = ""; DL.pick.clear(); DL.busy = false;
  $("#dl-look").disabled = $("#dl-page").disabled = false;
  renderGot();
}
async function dlRequest(method, u) {
  if (!u || DL.busy) return;
  const mine = ++DL.revision;
  DL.url = u; DL.got = null;
  DL.busy = method === "dl_watch" ? "Play the video in the window that opened, then close that window…" : true;
  $("#dl-look").disabled = $("#dl-page").disabled = true;
  renderGot();
  try {
    const r = await call(method, u);
    if (mine !== DL.revision) return;
    const page = method === "dl_page";
    DL.got = page && !r.error ? { ...r, list: true, page: true, file: true, media: false } : r;
    // Linked files start unticked. In the player only the first stream is likely to be the whole video.
    DL.pick = new Set((r.items || []).map((_, i) => i).slice(0, page ? 0 : method === "dl_watch" ? 1 : Infinity));
  } catch { /* call has already shown the error */ }
  finally {
    if (mine === DL.revision) {
      DL.busy = false; $("#dl-look").disabled = $("#dl-page").disabled = false;
      renderGot();
    }
  }
}
async function dlLook() {
  if (/^magnet:\?/i.test($("#dl-url").value.trim())) { const link = $("#dl-url").value.trim(); $("#dl-url").value = ""; goTab("torrents"); await loadTorrents(); return trAdd(link); }
  const u = $("#dl-url").value.trim(), all = [...new Set(u.split(/[\s,]+(?=https?:\/\/)|\s+/i).filter(x => /^https?:\/\//i.test(x)).flatMap(dlSeries))], many = all.slice(0, DL_MAX);
  if (!u || DL.busy) return;
  if (many.length > 1) {
    DL.got = { list: true, links: true, title: all.length > DL_MAX || /\[\d+-\d+\]/.test(u) && many.length === DL_MAX ? `The first ${DL_MAX} links` : `${many.length} links`, items: many.map(x => ({ url: x, title: x })), total: many.length };
    DL.pick = new Set(many.map((_, i) => i));
    return renderGot();
  }
  return dlRequest("dl_probe", u);
}
function wireDl() {
  $("#dl-look").onclick = dlLook;
  $("#dl-page").onclick = () => dlRequest("dl_page", $("#dl-url").value.trim());
  $("#dl-url").addEventListener("input", dlReset);
  $("#dl-url").addEventListener("keydown", e => { if (e.key === "Enter") dlLook(); });
  $("#dl-url").addEventListener("paste", e => {
    const t = e.clipboardData?.getData("text") || "";
    if (/\n/.test(t.trim())) { e.preventDefault(); dlReset(); $("#dl-url").value = t.trim().split(/\s+/).join(" "); }  // the box is one line: keep the links apart
    setTimeout(dlLook, 0);
  });
  $("#dl-got").addEventListener("change", e => { if (e.target.id === "dl-kind") PICK.kind = e.target.value;
    if (e.target.id === "dl-fmt") PICK[dlMode(DL.got)] = e.target.value;
    if (e.target.id === "dl-when") { PICK.when = e.target.value; return renderGot(); }
    if (e.target.id === "dl-at" && e.target.value) PICK.at = e.target.value;
    if (e.target.id === "dl-subs") PICK.subs = e.target.value;
    if (e.target.id === "dl-tags") PICK.tags = e.target.checked;
    const t = e.target.dataset.dlType; if (t) { DL.got.items.forEach((x, i) => { if (x.type === t) e.target.checked ? DL.pick.add(i) : DL.pick.delete(i); }); return renderGot(); }
    const i = e.target.dataset.dlI; if (i == null) return; e.target.checked ? DL.pick.add(+i) : DL.pick.delete(+i);
    $("#dl-add").innerHTML = `${icon("download")}Download ${DL.pick.size}`; $("#dl-add").disabled = DL.adding || !DL.pick.size;
    if (DL.got.page) dlTypes(DL.got).forEach((x, k) => { $$("[data-dl-type]")[k].checked = x[2]; }); });
  $("#dl-got").addEventListener("click", async e => {
    if (e.target.closest("#dl-watch")) {
      if (dlCanWatch(DL.got) && $("#dl-url").value.trim() === DL.url) return dlRequest("dl_watch", DL.url);
      return;
    }
    if (!e.target.closest("#dl-add") || DL.adding) return;
    const g = DL.got, what = dlMode(g), kind = what === "video" ? $("#dl-kind").value : what, fmt = $("#dl-fmt")?.value || "", subs = $("#dl-subs")?.value || "", list = g.list ? g.items.filter((_, i) => DL.pick.has(i)) : [g];
    let why = "", n = 0, at = 0;
    if (PICK.when) { const [h, m] = PICK.at.split(":").map(Number), d = new Date(); d.setHours(h, m, 0, 0); if (d <= new Date()) d.setDate(d.getDate() + 1); at = d / 1000; }
    const tags = PICK.tags;
    const startTime = $("#dl-at"), scheduled = PICK.at;
    DL.adding = $("#dl-add").disabled = true;
    try {
      for (const x of list) {
        const w = await call("dl_add", x.url, kind, x.title, fmt, subs, tags, at, !!g.links, (g.instagram && x.ref) || g.ref || "");
        if (w) why = w; else n++;
      }
    } finally {
      DL.adding = false;
      if ($("#dl-add")) $("#dl-add").disabled = !!DL.got?.list && !DL.pick.size;
      dlPoll();
    }
    if (why) toast(why, 4200);
    if (startTime && n === list.length && n) startTime.defaultValue = scheduled;
    if (n) toast(n > 1 ? `${n} downloads added.` : "Download added.");  // the link stays, to save it another way too
  });
  $("#dl-pick").onclick = async () => { const p = await call("pick_folder"); if (!p) return; const why = await call("dl_folder", p); if (why) toast(why); dlPoll(); };
  const prefs = () => call("dl_prefs", +$("#dl-limit").value, $("#dl-game").value);
  $("#dl-limit").onchange = prefs; $("#dl-game").onchange = async () => { await prefs(); dlPoll(); };
  $("#dl-after").onchange = async e => {
    const v = e.target.value;
    try { if (await call("dl_after", v) && v) toast(`Once every download has finished, the PC will ${v === "sleep" ? "sleep" : "shut down"}. You get 60 seconds to cancel.`, 6000); }
    catch { /* call already showed the error */ }
    finally { dlPoll(); }
  };
  $("#dl-power").addEventListener("click", async e => { if (e.target.closest("#dl-stay")) { await call("dl_stay_on"); setTimeout(dlPoll, 150); } });
  $("#dl-all").onclick = e => busy(e.currentTarget, async () => {
    const go = DL.s.jobs.filter(j => j.state === "running" || j.state === "waiting"), stop = go.length > 0;
    for (const j of stop ? go : DL.s.jobs.filter(j => j.state === "paused").reverse()) await call(stop ? "dl_pause" : "dl_resume", j.id);
    dlPoll();
  });
  $("#dl-update").onclick = async e => { if (await busy(e.currentTarget, async () => { const why = await call("dl_helper", "update"); if (why) toast(why); return 1; })) dlPoll(); };
  $("#dl-tools").addEventListener("click", async e => {
    const b = e.target.closest("[data-dl-get]"); if (!b) return;
    if (await busy(b, async () => { const why = await getHelper(b.dataset.dlGet); if (why) toast(why); return 1; })) dlPoll();
  });
  $("#dl-list").addEventListener("click", e => {
    const b = e.target.closest("button"); if (!b) return;
    const d = b.dataset, jobId = d.dlStop || d.dlRm || d.dlShow || d.dlSum || d.dlLink || d.dlPause || d.dlGo || d.dlFresh || d.dlPost;
    if (jobId && DL.act.has(jobId)) return;
    const post = (d.dlGo || d.dlPost) && DL.s.jobs.find(j =>
      (j.id === d.dlGo && j.lookup_post) || (j.id === d.dlPost && j.refresh_post));
    if (post) {
      if (DL.busy) return toast("Wait for the current lookup to finish.");
      dlReset();
      $("#dl-url").value = post.url;
      $("#dl-url").focus();
      return dlRequest("dl_probe", post.url);
    }
    const restoreFocus = (d.dlFresh || d.dlSum) && document.activeElement === b;
    busy(b, async () => {
      if (jobId) { DL.act.add(jobId); renderDl(); }
      try {
        if (d.dlStop) await call("dl_cancel", d.dlStop);
        else if (d.dlRm) await call("dl_forget", d.dlRm);
        else if (d.dlShow) { if (!(await call("dl_reveal", d.dlShow))) toast("That file isn't there any more."); }
        else if (d.dlSum) {
          const filename = DL.s.jobs.find(j => j.id === jobId)?.file?.split(/[\\/]/).at(-1);
          const title = filename ? `Check ${filename}` : "Check this file";
          const v = await modal({ title, body: "Paste a digest alone or a checksum list. A named entry must match the exact saved filename, even for a single line.", fields: [{ label: "Checksum or checksum list", type: "textarea" }], ok: "Check" });
          if (!v) return;
          // Python counts code points. Avoid allocating an array for huge pastes.
          if (v[0].length > 131072 || (v[0].length > 65536 && [...v[0]].length > 65536)) {
            await modal({ title: "Not confirmed", body: "The checksum text is too long. Paste up to 65,536 characters.", cancel: "" });
            return;
          }
          const at = $(`[data-dl-sum="${CSS.escape(jobId)}"]`) || b, label = at.textContent;  // the list was drawn again
          let r;
          try { at.textContent = "Checking…"; r = await call("dl_check", d.dlSum, v[0]); }
          finally { at.textContent = label; }
          await modal({ title: r.ok ? "Checksum matches" : "Not confirmed", body: r.said, cancel: "" });
        } else if (d.dlLink) {
          const v = await modal({ title: "Carry on from a new link", body: "Paste a fresh link to the same file. Lanes keeps the saved bytes and resumes only if it can verify the match.", fields: [{ label: "New link", placeholder: "https://…" }], ok: "Carry on" });
          if (!v || !v[0].trim()) return;
          const why = await call("dl_relink", d.dlLink, v[0]); if (why) toast(why, 7000);
        }
        else if (d.dlFresh) {
          const why = await call("dl_fresh_copy", d.dlFresh);
          if (why) toast(why, 7000);
        }
        else if (d.dlPause) await call("dl_pause", d.dlPause);
        else if (d.dlGo) await call("dl_resume", d.dlGo);
      } finally {
        if (jobId) DL.act.delete(jobId);
        if (restoreFocus && tab === "downloads" && document.activeElement === document.body) {
          renderDl();
          $$("#dl-list [data-dl-fresh], #dl-list [data-dl-sum]")
            .find(button => (button.dataset.dlFresh || button.dataset.dlSum) === jobId)?.focus({ preventScroll: true });
        }
        dlPoll();
      }
    });
  });
}
wireFind(); wireDl();
async function getHelper(id) {  // ffmpeg, Deno or LibreOffice, after a yes. Why it did not start, or ""
  if (id === "libreoffice") return await modal({ title: "Get LibreOffice?", ok: "Get it", body: "Windows' own installer, winget, downloads it from its makers, The Document Foundation. It's a large download, free and open source (MPL-2.0), and Windows asks for permission to install it. Continuing accepts its licence and winget's source terms." }) ? call("dl_helper", id) : "";
  const ff = id === "ffmpeg";
  if (!(await modal({ title: `Get ${ff ? "ffmpeg" : "Deno"}?`, ok: "Get it",
      body: ff ? "Windows' own installer, winget, downloads it from its Windows builder, gyan.dev. It's a large download, free and open source (GPL-3.0). Continuing accepts its licence and winget's source terms."
        : "Windows' own installer, winget, downloads it from its makers. It's free and open source (MIT). Continuing accepts its licence and winget's source terms." })))
    return "";
  return call("dl_helper", id);
}
