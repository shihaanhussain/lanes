/* Torrents: groups and limits on the left, the list in the middle, one torrent on the right. Nothing starts before its files
   are chosen, and nothing at all before the first page about it has been read. */
const TR = { s: null, place: "all", sel: "", files: {}, pick: null, after: "", busy: "", pickSeq: 0, adding: false };
const TR_IN = ["waiting", "metadata", "choose", "running", "paused", "failed"], TR_SPEED = [0, .5, 1, 2, 5, 10, 25, 50], TR_GIVE = { 0: "Nothing extra", .5: "Half", 1: "1 to 1", 2: "2 to 1" };
const trGroups = { all: ["Everything", () => true], in: ["Getting", t => TR_IN.includes(t.state)], out: ["Sharing", t => t.state === "sharing"], done: ["Finished", t => t.state === "done"] };
const trRows = () => TR.s.items.filter(trGroups[TR.place][1]), trNow = () => TR.s?.items.find(t => t.id === TR.sel);
const trPer = n => fmtB(n) + "/s", trRate = n => n ? `${n} MB/s` : "None", trGames = { slow: "Slow", pause: "Pause", off: "Same speed" };
const trLeft = t => { const s = t.down > 1000 ? (t.size - t.completed) / t.down : 0; return !s || s > 864e4 ? "" : s < 60 ? "under a minute left" : s < 5400 ? `${Math.round(s / 60)} min left` : s < 129600 ? `${Math.round(s / 3600)} hours left` : `${Math.round(s / 86400)} days left`; };
function trSay(t) {
  if (t.state === "waiting") return TR.s.held ? "Waits until your game ends" : TR.s.items.some(x => x.state === "running") ? "Starts when one finishes" : "Starting…";
  if (t.state === "running") return t.checking ? "Checking what's here…" : t.down > 1000 ? [trPer(t.down), trLeft(t)].filter(Boolean).join(", ") : t.people ? "Waiting for the others to send" : "Looking for people who have it…";
  return { metadata: "Getting its list of files…", choose: "Choose its files", paused: "Paused", failed: t.error, sharing: `Sharing, ${fmtB(t.uploaded)} of ${fmtB(t.size * TR.s.limits.ratio)} given back`, done: `Finished, ${fmtB(t.size)}` }[t.state];
}
const trWhole = t => t.size && t.completed >= t.size;
function trStrip(t) {  // which pieces have arrived, in their own places
  const c = t.cells || "", n = c.length;
  if (!n) { const w = t.size ? t.completed / t.size * 100 : 0; return `<svg class="tr-pc" viewBox="0 0 100 10" preserveAspectRatio="none" aria-hidden="true"><rect class="bg" width="100" height="10"/><rect width="${w}" height="10"/></svg>`; }
  let o = "", i = 0;
  while (i < n) { let j = i; while (j < n && c[j] === c[i]) j++; if (c[i] !== "0") o += `<rect x="${i}" width="${j - i + .04}" height="10"${c[i] === "2" ? ' class="now"' : ""}/>`; i = j; }
  return `<svg class="tr-pc" viewBox="0 0 ${n} 10" preserveAspectRatio="none" aria-hidden="true"><rect class="bg" width="${n}" height="10"/>${o}</svg>`;
}
function trMap(t) {
  const n = 216, c = t.cells, m = c?.length, at = i => trWhole(t) ? "1" : !m ? (i < n * (t.size ? t.completed / t.size : 0) ? "1" : "0") : c[Math.floor(i * m / n)];
  return `<svg class="tr-map" viewBox="0 0 264 99" role="img" aria-label="${Math.floor(t.size ? t.completed / t.size * 100 : 0)}% has arrived">${Array.from({ length: n }, (_, i) => `<rect x="${i % 24 * 11 + 1}" y="${(i / 24 | 0) * 11 + 1}" width="9" height="9" rx="2"${{ 1: ' class="y"', 2: ' class="now"' }[at(i)] || ""}/>`).join("")}</svg>`;
}
function trSide() {
  const l = TR.s.limits, row = (k, name, v) => `<button data-limit="${k}" aria-haspopup="menu">${name}<span>${esc(v)}</span></button>`;
  setVal($("#tr-side"), Object.entries(trGroups).map(([k, [name, is]]) => `<button data-place="${k}" ${TR.place === k ? 'class="on" aria-current="true"' : ""}>${name}<span>${TR.s.items.filter(is).length}</span></button>`).join("")
    + `<h3>Limits</h3>` + row("download", "Download", trRate(l.download)) + row("upload", "Upload", trRate(l.upload)) + row("game", "In a game", trGames[TR.s.game]) + row("ratio", "Give back", TR_GIVE[l.ratio] || `${l.ratio} to 1`));
}
const TR_SORT = [["film", "Video", /\.(mkv|mp4|avi|mov|webm|m4v)$/i], ["music", "Sound", /\.(mp3|flac|m4a|ogg|opus|wav)$/i], ["file", "Picture", /\.(jpe?g|png|gif|webp)$/i], ["file", "Subtitles", /\.(srt|ass|sub|vtt)$/i], ["file", "Document", /\.(pdf|txt|nfo|epub|docx?)$/i], ["disc", "Disc image", /\.(iso|img)$/i], ["file", "File", /$/]];
const trSort = f => TR_SORT.find(k => k[2].test(f.path));
const trKind = t => /\.(mkv|mp4|avi|mov|webm)$/i.test(t.name) ? "film" : /\.(iso|img)$/i.test(t.name) ? "disc" : t.files > 1 ? "folder" : "file";
function trList() {
  const rows = trRows(), had = $("#tr-list").contains(document.activeElement);
  if (!rows.some(t => t.id === TR.sel)) TR.sel = rows[0]?.id || "";
  setVal($("#tr-list"), rows.map(t => `<button class="ap-r tr-r" data-t="${esc(t.id)}" ${t.id === TR.sel ? 'aria-current="true"' : ""}><span class="ap-ic">${icon(trKind(t))}</span><span class="n"><b>${esc(t.name)}</b><small>${esc(trSay(t))}</small>${["running", "paused"].includes(t.state) && t.size ? trStrip(t) : ""}</span></button>`).join("")
    || `<p class="ap-say">${TR.place === "all" ? "Nothing here yet. Paste a magnet link above, or choose a torrent file." : TR.place === "in" ? "Nothing is being downloaded." : TR.place === "out" ? "Nothing is being shared." : "Nothing has finished yet."}</p>`);
  if (had && !$("#tr-list").contains(document.activeElement)) $("#tr-list [aria-current]")?.focus({ preventScroll: true });
}
function trView() {
  const t = trNow(), v = $("#tr-view");
  if (!t) return setVal(v, "");
  const live = ["waiting", "metadata", "running"].includes(t.state), b = (d, name, kind = "") => `<button class="btn ${kind}" data-do="${d}"${TR.busy === t.id + ":" + d ? " disabled" : ""}>${name}</button>`;
  const first = t.state === "choose" ? b("choose", "Choose files", "primary") : live ? b("pause", "Pause", "primary") : t.state === "paused" ? b("resume", "Resume", "primary") : t.state === "failed" ? b("resume", "Try again", "primary") : b("show", "Show in folder", "primary");
  const facts = [["Arrived", t.size && !trWhole(t) ? `${fmtB(t.completed)} of ${fmtB(t.size)}` : ""], ["Size", trWhole(t) ? fmtB(t.size) : ""], ["Speed", t.state === "running" && t.down > 1000 ? trPer(t.down) : ""], ["Left", t.state === "running" ? trLeft(t).replace(" left", "") : ""],
    ["Given back", t.size ? fmtB(t.uploaded) : ""], ["Giving", t.up > 1000 ? trPer(t.up) : ""], ["People", t.people || ""], ["Saves to", t.folder.split("\\").filter(Boolean).pop() || t.folder]].filter(f => f[1]);
  const files = (TR.files[t.id]?.files || []).filter(f => f.on), pct = t.size ? Math.floor(t.completed / t.size * 100) : 0;
  const had = v.contains(document.activeElement) ? document.activeElement.dataset.do : "";
  setVal(v, `${t.size ? trMap(t) : `<span class="ap-ic">${icon(trKind(t))}</span>`}<h2>${esc(t.name)}</h2><p>${t.state === "running" && pct ? `${pct}% is here, in no fixed order.` : esc(trSay(t))}</p>
    <div class="ap-acts">${first}${t.state === "sharing" ? b("finish", "Stop sharing", "ghost") : ""}${b("remove", "Remove", "ghost")}</div>
    <dl>${facts.map(([k, x]) => `<dt>${k}</dt><dd ${k === "Saves to" ? `data-tip="${esc(t.folder)}"` : ""}>${esc(x)}</dd>`).join("")}</dl>
    ${files.length ? `<div class="tr-fl">${files.slice(0, 40).map(f => `<div><span data-tip="${esc(f.path)}">${esc(f.path.split("/").pop())}</span><span>${fmtB(f.size)}</span></div>`).join("")}${files.length > 40 ? `<p>And ${files.length - 40} more.</p>` : ""}</div>` : ""}`);
  if (had && !v.contains(document.activeElement)) $$("[data-do]", v).find(b => b.dataset.do === had)?.focus({ preventScroll: true });
}
async function trFiles(t) {  // asked once: what was chosen doesn't change
  if (!t || TR.files[t.id] || ["metadata", "choose"].includes(t.state) || !t.size) return;
  TR.files[t.id] = { files: [] };
  try {
    const r = await call("torrents_files", t.id);
    if (r) { TR.files[t.id] = r; trView(); } else delete TR.files[t.id];
  } catch { delete TR.files[t.id]; }
}
function trFirst() {
  const r = TR.s.ready, busy = r.busy;
  setVal($("#tr-work"), `<div class="tr-first"><p>${r.engine ? "Three things to know before your first torrent." : "Lanes needs its torrent engine for this. It's the one qBittorrent uses: free, and about 16 MB to download."}</p>
    <ul><li><b>Others can see your internet address</b>Everyone who gets or shares the same torrent can see it, in any torrent app.</li>
    <li><b>You share while you download</b>Lanes stops once you've given back as much as you got. You can change that, or stop sooner.</li>
    <li><b>Windows Firewall may ask once</b>It calls the engine Python. Downloads also work if you say no, but can be slower.</li></ul>
    <div class="ap-go"><button class="btn primary" data-do="start" ${busy ? "disabled" : ""}>${busy ? "Getting it…" : r.engine ? "Use torrents" : "Get the engine"}</button><button class="btn ghost" data-do="later">Not now</button></div>
    <p class="tr-note" role="status">${!r.ok && r.msg ? esc(r.msg) : "Only download what you have the right to."}</p></div>`);
}
function trChoose() {
  const p = TR.pick, on = p.files.filter(f => p.on.has(f.index)), size = on.reduce((n, f) => n + f.size, 0), short = size > p.free;
  const box = $("#tr-work .tr-files"), top = box ? $("#tr-work").scrollTop : 0;
  if (!box || box.dataset.id !== p.id) {
    $("#tr-work").innerHTML = `<p>Choose what you want. Nothing downloads until you press Get.</p><div class="tr-files" data-id="${esc(p.id)}">${p.files.map(f => `<label class="tr-f"><input type="checkbox" data-f="${f.index}" ${p.on.has(f.index) ? "checked" : ""}><span class="ap-ic">${icon(f.risk ? "shield" : trSort(f)[0])}</span><span class="n"><b>${esc(f.path.split("/").pop())}</b><small>${f.risk ? "Can run as a program. Only choose it if you trust who made it." : esc([trSort(f)[1], ...f.path.split("/").slice(1, -1)].join(", "))}</small></span><span class="q">${fmtB(f.size)}</span></label>`).join("")}</div>
      <div class="tr-save"><small>Saves to</small><span class="tr-to"></span><button class="btn sm ghost" data-do="folder">Change</button><span class="spacer"></span><small class="tr-free"></small></div>
      <div class="ap-go"><button class="btn primary" data-do="get"></button><button class="btn ghost" data-do="back">Back</button><button class="btn ghost" data-do="drop">Remove</button><span class="spacer"></span><button class="btn sm ghost" data-do="all"></button></div><p class="tr-note">Other people in a torrent can see your internet address.</p>`;
  }
  $("#tr-work .tr-to").textContent = p.folder; $("#tr-work .tr-free").textContent = `${fmtB(p.free)} free on this drive`; $("#tr-work .tr-free").classList.toggle("bad", short);
  const get = $("#tr-work [data-do=get]"); get.disabled = !size || short; get.textContent = !on.length ? "Choose a file" : short ? "Not enough room" : `Get ${on.length === 1 ? "1 file" : `${on.length} files`}, ${fmtB(size)}`;
  $("#tr-work [data-do=all]").textContent = on.length === p.files.length ? "Choose none" : "Choose all"; $("#tr-work").scrollTop = top;
}
function trDraw() {
  if (!TR.s) return;
  const first = !(TR.s.ready.agreed && TR.s.ready.engine), work = first || !!TR.pick;
  $("#tr-body").hidden = work; $("#tr-work").hidden = !work;
  if (tab === "torrents") $("#place-title").textContent = !first && TR.pick ? TR.pick.name : "Torrents";
  if (first) return trFirst();
  if (TR.pick) return trChoose();
  setVal($("#tr-work"), ""); $("#tr-work").innerHTML = "";
  trSide(); trList(); trView(); trFiles(trNow());
}
const loadTorrents = pagePoll("torrents", 1000, () => call("torrents_state"), s => {
  TR.s = s;
  const t = s.items.find(x => x.id === TR.after);
  if (t && t.state === "choose" && !TR.pick) { TR.after = ""; trPick(t.id); } else if (t && t.state === "failed") TR.after = "";
  trDraw();
  return s.ready.busy || s.items.some(x => ["waiting", "metadata", "running", "sharing"].includes(x.state));
});
async function trPick(id) {
  const mine = ++TR.pickSeq, t = TR.s.items.find(x => x.id === id), r = await call("torrents_files", id);
  if (mine !== TR.pickSeq || tab !== "torrents" || !r?.files?.length) return;
  $("#tr-work").innerHTML = "";
  TR.pick = { id, name: t?.name || "Torrent", ...r, on: new Set(r.files.filter(f => !f.risk).map(f => f.index)) };
  trDraw(); $("#tr-work [data-do=get]")?.focus({ preventScroll: true });
}
async function trAdd(text) {
  text = String(text || "").trim(); if (!text || TR.adding) return;
  if (TR.s && !(TR.s.ready.agreed && TR.s.ready.engine)) return toast("Read this first, then add your torrent.");
  TR.adding = true;
  try {
    const r = await call("torrents_add", text);
    if (r.error) return toast(r.error, 6000);
    $("#tr-add").value = ""; TR.place = "all"; TR.sel = TR.after = r.id;
    await loadTorrents();
  } finally { TR.adding = false; }
}
const trDo = {
  async start() { if (!TR.s.ready.engine) { const why = await call("torrents_get"); if (why) toast(why); } else await call("torrents_agree"); await loadTorrents(); if (TR.s.ready.engine && TR.s.ready.agreed) $("#tr-add").focus(); },
  later: () => goTab("overview"),
  back: () => { ++TR.pickSeq; TR.pick = null; trDraw(); },
  drop: async () => { ++TR.pickSeq; const id = TR.pick.id; TR.pick = null; await call("torrents_remove", id, false); loadTorrents(); },
  all: () => { const p = TR.pick; p.on = new Set(p.on.size === p.files.length ? [] : p.files.map(f => f.index)); $$("#tr-work [data-f]").forEach(e => { e.checked = p.on.has(+e.dataset.f); }); trChoose(); },
  async folder() { const p = TR.pick, f = await call("pick_folder"); if (f && TR.pick === p) { p.folder = f; const free = await call("torrents_room", f); if (TR.pick === p) { p.free = free; trChoose(); } } },
  async get() { const p = TR.pick, why = await call("torrents_choose", p.id, [...p.on], p.folder); if (why) return toast(why, 6000); TR.pick = null; TR.sel = p.id; delete TR.files[p.id]; loadTorrents(); },
  choose: () => trPick(TR.sel),
  async remove(b) {
    const t = trNow(); if (!t) return;
    const go = async all => { const why = await call("torrents_remove", t.id, all); if (why) toast(why, 6000); delete TR.files[t.id]; loadTorrents(); };
    if (t.here) return popMenu(b, [{ label: "Take it off this list", run: () => go(false) }, { label: "Also move its files to the Recycle Bin", run: () => go(true) }]);
    return busy(b, async () => {
      if (t.completed && !await modal({ title: `Remove ${t.name}?`, body: "What has arrived so far goes to the Recycle Bin.", ok: "Remove", danger: true })) return;
      await go(false);
    });
  },
};
for (const k of ["pause", "resume", "finish", "show"]) trDo[k] = async () => {
  const id = TR.sel; if (!id || TR.busy === id + ":" + k) return;
  TR.busy = id + ":" + k; trView();
  try { const why = await call("torrents_" + k, id); if (why) toast(why, 6000); }
  finally { TR.busy = ""; await loadTorrents(); }
};
$("#v-torrents").addEventListener("click", e => {
  const b = e.target.closest("button"); if (!b) return;
  const d = b.dataset, l = TR.s?.limits;
  if (d.do) return d.do === "remove" ? trDo.remove(b) : busy(b, async () => trDo[d.do](b)).then(() => TR.pick && trChoose());
  if (d.place) { TR.place = d.place; TR.sel = ""; return trDraw(); }
  if (d.t) { TR.sel = d.t; return trDraw(); }
  if (!d.limit) return;
  const set = (k, v) => async () => { await (k === "game" ? call("torrents_game", v) : call("torrents_limit", k, v)); loadTorrents(); };
  popMenu(b, d.limit === "game" ? [{ head: "Torrents and downloads, while you play" }, ...Object.entries({ slow: "Slow to 1 MB/s", pause: "Pause", off: "Same speed" }).map(([k, label]) => ({ label, on: TR.s.game === k, run: set("game", k) }))]
    : d.limit === "ratio" ? [{ head: "When to stop sharing" }, ...[0, .5, 1, 2].map(n => ({ label: { 0: "As soon as it's finished", .5: "After giving back half", 1: "After giving back as much", 2: "After giving back twice as much" }[n], on: l.ratio === n, run: set("ratio", n) }))]
    : [{ head: d.limit === "upload" ? "Fastest upload" : "Fastest download" }, ...TR_SPEED.map(n => ({ label: n ? `${n} MB/s` : "No limit", on: l[d.limit] === n, run: set(d.limit, n) }))]);
});
$("#v-torrents").addEventListener("change", e => { const f = e.target.dataset.f; if (f && TR.pick) { TR.pick.on[e.target.checked ? "add" : "delete"](+f); trChoose(); } });
$("#tr-add").addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); trAdd(e.target.value); } else if (e.key === "ArrowDown") { e.preventDefault(); $("#tr-list .ap-r")?.focus(); } });
$("#tr-add").addEventListener("paste", () => setTimeout(() => /^magnet:\?/i.test($("#tr-add").value.trim()) && trAdd($("#tr-add").value)));
$("#tr-file").onclick = e => busy(e.currentTarget, async () => { const p = await call("torrents_pick"); if (p) await trAdd(p); });
$("#tr-list").addEventListener("keydown", e => {
  if (!["ArrowDown", "ArrowUp"].includes(e.key)) return;
  const all = $$(".ap-r", $("#tr-list")), i = all.indexOf(document.activeElement), to = all[i + (e.key === "ArrowDown" ? 1 : -1)];
  if (i < 0) return; e.preventDefault();
  if (!to) return e.key === "ArrowUp" ? $("#tr-add").focus() : 0;
  TR.sel = to.dataset.t; to.focus(); trDraw(); $("#tr-list [aria-current]")?.scrollIntoView({ block: "nearest" });
});
