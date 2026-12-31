// Files: folders side by side, one column each, with tabs, tags, a preview and a search in the open folder.
const FX = { p: null, tabs: [], at: 0, cols: [], sel: [], sure: -1, clip: null, hits: null, view: null, drag: null, seq: 0, pSeq: 0, pics: new Map(), done: 0 };
const fxTab = () => FX.tabs[FX.at];
const fxBase = p => p.replace(/\\+$/, "").split("\\").pop() || p;
const fxUp = p => { const i = p.replace(/\\+$/, "").lastIndexOf("\\"); return i < 0 ? "" : i < 3 ? p.slice(0, 3) : p.slice(0, i); };
const fxSame = (a, b) => a.toLowerCase().replace(/\\+$/, "") === b.toLowerCase().replace(/\\+$/, "");
const fxIn = (p, root) => fxSame(p, root) || p.toLowerCase().startsWith(root.toLowerCase().replace(/\\+$/, "") + "\\");
const fxIcon = r => ({ folder: "folder", image: "file", video: "film", audio: "music", archive: "layers", app: "cube", code: "code" })[r.kind] || "file";
const FX_KIND = { folder: "Folder", image: "Picture", video: "Video", audio: "Sound", archive: "Archive", app: "Program", code: "Code", pdf: "PDF", doc: "Document", sheet: "Spreadsheet", slides: "Slides", email: "Email", file: "File" };
const FX_TAGS = new Set(["amber", "green", "blue", "red", "purple", "grey"]);
const fxDot = n => { const t = FX.p.tags.find(t => t.name === n), c = FX_TAGS.has(t?.colour) ? t.colour : "grey"; return t ? `<i class="fx-dot" style="--c:var(--tag-${c})"></i>` : ""; };
const fxDots = r => r.tags?.length ? `<span class="fx-dots" title="${esc(r.tags.join(", "))}">${r.tags.map(fxDot).join("")}</span>` : "";
const fxN = (n, w) => `${n.toLocaleString()} ${w}${n === 1 ? "" : "s"}`;
function fxChosen() {
  if (FX.sel.length < 2) return FX.sel.map(fxFind).filter(Boolean);
  const byPath = new Map((FX.hits ? FX.hits.items : FX.cols.flatMap(c => c.items)).map(r => [r.path, r]));
  return FX.sel.map(p => byPath.get(p)).filter(Boolean);
}
const fxFind = p => (FX.hits ? FX.hits.items : FX.cols.flatMap(c => c.items)).find(r => r.path === p);
const fxHere = () => FX.cols.at(-1)?.path || "";  // the folder on the right, where new things go

// ---------- opening folders ----------
async function loadFiles() {
  const mine = ++FX.pSeq, places = await call("files_places");
  if (mine !== FX.pSeq || tab !== "files") return;
  FX.p = places;
  if (!FX.tabs.length) {
    FX.tabs = (FX.p.tabs.length ? FX.p.tabs : [[FX.p.folders.find(f => f.name === "Documents")?.path || FX.p.home]]).filter(t => t.length && t[0]);
    if (!FX.tabs.length) FX.tabs = [[FX.p.home]];
    FX.at = 0;
  }
  await fxGo(fxTab(), { keep: true });
  fxJob();
}
async function fxLook(p) { return p.startsWith("tag:") ? { ...(await call("files_tagged", p.slice(4))), path: p } : call("files_look", p); }
async function fxGo(chain, { keep = false, sel = [] } = {}) {  // show these folders side by side
  clearTimeout(fxTyping);
  const n = ++FX.seq, cols = [];
  for (const p of chain) {
    const have = !keep && FX.cols.find(c => c.path === p), c = have || await fxLook(p);
    if (n !== FX.seq) return;  // another folder was picked meanwhile
    if (c.error && cols.length) { toast(c.error); break; }
    cols.push(c);
    if (c.error) break;
  }
  FX.cols = cols; FX.hits = null; $("#fx-q").value = "";
  FX.sel = (sel.length ? sel : keep ? FX.sel : []).filter(p => cols.some(c => c.items.some(r => r.path === p)));
  fxTab().splice(0, Infinity, ...cols.map(c => c.path));
  call("files_tabs", FX.tabs);
  fxDraw(); fxPreview();
}
const fxAll = () => fxGo([...fxTab()], { keep: true });
function fxChain(p) {  // the columns that lead to a folder: from the nearest standard folder, else from its drive
  const root = FX.p.folders.filter(f => fxIn(p, f.path)).sort((a, b) => b.path.length - a.path.length)[0]?.path || p.slice(0, 3), out = [];
  for (let q = p; q && !fxSame(q, root); q = fxUp(q)) out.unshift(q);
  return [root, ...out];
}

// ---------- file details ----------
const fxOrder = { key: "name", direction: 1 };
const fxCollator = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });
const fxStamp = new Intl.DateTimeFormat(undefined, { dateStyle: "short", timeStyle: "short" });
function fxSize(n) {
  if (!Number.isFinite(n) || n < 0) return "—";
  if (n < 1024) return n + " B";
  const i = Math.min(4, Math.floor(Math.log2(n) / 10));
  return (n / 1024 ** i).toFixed(1) + " " + ["B", "KB", "MB", "GB", "TB"][i];
}
function fxDetailCells(r) {
  const modified = Number.isFinite(r.mtime) && r.mtime > 0 && r.mtime <= 8640000000000 ? fxStamp.format(r.mtime * 1000) : "—";
  return `<span class="fx-size">${r.dir ? "—" : fxSize(r.size)}</span><span class="fx-date">${esc(modified)}</span>`;
}
function fxCompare(a, b) {
  if (!!a.dir !== !!b.dir) return a.dir ? -1 : 1;
  const {key, direction} = fxOrder;
  if (key === "name") return direction * fxCollator.compare(a.name, b.name);
  if (key !== "size" || !a.dir) {
    const min = key === "size" ? 0 : 1;
    const hasA = Number.isFinite(a[key]) && a[key] >= min, hasB = Number.isFinite(b[key]) && b[key] >= min;
    if (hasA !== hasB) return hasA ? -1 : 1;
    if (hasA && a[key] !== b[key]) return direction * (a[key] - b[key]);
  }
  return fxCollator.compare(a.name, b.name);
}
function fxSortHeader() {
  const buttons = [["name", "Name", "n"], ["size", "Size", "fx-size"], ["mtime", "Modified", "fx-date"]].map(([key, label, cls]) => {
    const active = key === fxOrder.key, asc = fxOrder.direction === 1;
    const order = active ? (asc ? ", ascending" : ", descending") : "";
    return `<button type="button" class="${cls}" data-fx-sort="${key}" aria-label="Sort by ${label}${order}" aria-pressed="${active}">${label}${active ? (asc ? " ↑" : " ↓") : ""}</button>`;
  });
  return `<div class="fx-sort" role="group" aria-label="Sort files">${buttons.join("")}</div>`;
}

// ---------- drawing ----------
const fxRow = (r, was, small = "", id = "", details = false, selected = FX.sel.includes(r.path)) => `<button${id ? ` id="${id}"` : ""} class="fx-r${was ? " was" : ""}${selected ? " s" : ""}${FX.clip?.move && FX.clip.paths.includes(r.path) ? " cut" : ""}" data-p="${esc(r.path)}" draggable="true" tabindex="-1" role="option" aria-selected="${selected}">${["image", "video"].includes(r.kind) && !r.cloud ? `<span class="fx-t" data-pic="${esc(r.path)}"></span>` : icon(fxIcon(r))}<span class="n">${esc(r.name)}${small}</span>${fxDots(r)}${r.cloud ? `<small title="Only in the cloud. Opening it downloads it.">Cloud</small>` : ""}${details ? fxDetailCells(r) : ""}</button>`;
function fxSyncActive() {  // keep aria-activedescendant pointed at the active option in each listbox
  const pick = FX.now && FX.sel.includes(FX.now) ? FX.now : FX.sel[0];
  for (const box of [$("#fx-hits"), ...$$("#fx-cols .fx-col")]) {
    if (!box) continue;
    const hit = (pick && $$(".fx-r[data-p]", box).find(b => b.dataset.p === pick)) || $$(".fx-r.s[data-p]", box)[0];
    if (hit?.id) box.setAttribute("aria-activedescendant", hit.id); else box.removeAttribute("aria-activedescendant");
  }
}
function fxDraw() {
  fxEye.disconnect();
  const t = fxTab(), side = (p, i, n, small = "") => `<button class="fx-r${t[0] && fxSame(t[0], p) ? " was" : ""}" data-go="${esc(p)}">${i}<span class="n">${esc(n)}</span>${small}</button>`;
  setVal($("#fx-tabs"), FX.tabs.map((x, i) => `<span class="${i === FX.at ? "on" : ""}"><button role="tab" aria-selected="${i === FX.at}" data-tab="${i}" title="${esc(x.at(-1).replace(/^tag:/, ""))}">${esc(fxBase(x.at(-1)).replace(/^tag:/, ""))}</button>${i === FX.at && FX.tabs.length > 1 ? `<button class="fx-x" data-shut="${i}" aria-label="Close this tab">×</button>` : ""}</span>`).join("")
    + (FX.tabs.length < 10 ? `<button data-new aria-label="New tab" data-tip="New tab">${icon("plus")}</button>` : ""));
  setVal($("#fx-places"), FX.p.folders.map(f => side(f.path, icon("folder"), f.name)).join("") + `<h3>Drives</h3>` + FX.p.drives.map(d => side(d.path, icon("hdd"), d.name, `<small>${fxFree(d.free)} free</small>`)).join("")
    + `<h3>Tags</h3>` + FX.p.tags.map(x => side("tag:" + x.name, fxDot(x.name), x.name)).join("") + `<button class="fx-r" data-newtag>${icon("plus")}<span class="n muted">New tag</span></button>`);
  const box = $("#fx-cols"), tops = $$(".fx-col", box).map(c => [c.dataset.c, c.scrollTop]), had = document.activeElement?.closest?.(".fx-col")?.dataset.c;
  box.hidden = !!FX.hits; $("#fx-hits").hidden = !FX.hits;
  const selected = new Set(FX.sel);
  if (FX.hits) fxHits(); else box.innerHTML = FX.cols.map((c, i) => {
    const details = i === FX.cols.length - 1 && !c.error;
    // Keep pointer, keyboard and Shift selection in the same order as the rendered list.
    if (details) c.items.sort(fxCompare);
    const list = `<div class="fx-col" data-c="${esc(c.path)}" role="listbox" aria-multiselectable="true" aria-label="${esc(c.name || c.path)}" tabindex="0">${c.error ? `<p class="fx-none">${esc(c.error)}</p>`
    : c.items.map((r, j) => fxRow(r, FX.cols[i + 1]?.path === r.path, "", `fx-o-${i}-${j}`, details, selected.has(r.path))).join("") || `<p class="fx-none">${c.path.startsWith("tag:") ? "Nothing has this tag yet." : "This folder is empty."}</p>`}${c.more ? `<p class="fx-none">Only the first ${c.items.length.toLocaleString()} show. Try a more specific search.</p>` : ""}</div>`;
    return details ? `<div class="fx-detail-pane">${fxSortHeader()}${list}</div>` : list;
  }).join("");
  fxSyncActive();
  tops.forEach(([p, y]) => { const c = $$(".fx-col", box).find(c => c.dataset.c === p); if (c) c.scrollTop = y; });
  if (had) ($$(".fx-col", box).find(c => c.dataset.c === had) || $$(".fx-col", box).at(-1))?.focus({ preventScroll: true });
  box.scrollLeft = box.scrollWidth;
  $$("[data-pic]", FX.hits ? $("#fx-hits") : box).forEach(e => fxEye.observe(e));
}
const fxFree = b => b >= 1e12 ? (b / 1024 ** 4).toFixed(1) + " TB" : Math.floor(b / 1024 ** 3) + " GB";
const fxEye = new IntersectionObserver(es => es.forEach(async e => {  // small pictures are made only for rows on screen
  if (!e.isIntersecting) return;
  fxEye.unobserve(e.target);
  const p = e.target.dataset.pic;
  if (!FX.pics.has(p)) {
    if (FX.pics.size >= 256) FX.pics.delete(FX.pics.keys().next().value);
    FX.pics.set(p, api.files_picture(p).catch(() => ""));
  }
  const u = await FX.pics.get(p);
  if (u) e.target.style.backgroundImage = `url("${u}")`; else e.target.outerHTML = icon("file");
}), { rootMargin: "120px" });
function fxMark() {  // only the choice changed: no need to draw every row again
  const selected = new Set(FX.sel);
  $$("#v-files .fx-r[data-p]").forEach(b => { const on = selected.has(b.dataset.p); b.classList.toggle("s", on); b.setAttribute("aria-selected", on); });
  fxSyncActive();
}
const fxWhen = t => { const d = new Date(t * 1000), days = Math.round((new Date().setHours(0, 0, 0, 0) - new Date(d).setHours(0, 0, 0, 0)) / 864e5), h = d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }); return days === 0 ? `today, ${h}` : days === 1 ? `yesterday, ${h}` : d.toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" }); };

// ---------- preview ----------
async function fxPreview() {
  $("#fx-view").oninput = $("#fx-view").onkeydown = null;
  const s = fxChosen(), el = $("#fx-view"), n = ++FX.view;
  const acts = list => `<div class="fx-acts">${list.map(([k, t, c]) => `<button class="btn sm ${c || ""}" data-fx="${k}">${t}</button>`).join("")}</div>`;
  if (!s.length) {
    const c = FX.cols.at(-1), tagged = c?.path.startsWith("tag:");
    if (!c || c.error) return void (el.innerHTML = "");
    el.innerHTML = `<h3>${esc(c.name || c.path)}</h3><p>${fxN(c.items.length, "item")}${c.more ? " or more" : ""}</p>${tagged ? "" : acts([["new", "New folder"], ...(FX.clip ? [["paste", "Paste", "primary"]] : []), ["show", "File Explorer", "ghost"]])}`;
    return;
  }
  if (s.length > 1) {
    const files = s.filter(r => !r.dir);
    el.innerHTML = `<div class="fx-big">${icon("layers")}</div><h3>${s.length} selected</h3><p>${files.length ? fmtB(files.reduce((a, r) => a + r.size, 0)) : ""}${files.length && files.length < s.length ? " and " : ""}${files.length < s.length ? fxN(s.length - files.length, "folder") : ""}</p>` + acts([["convert", "Convert…"], ["move", "Move…"], ["names", "Rename…"], ["tag", "Tag", "ghost"], ["bin", "Recycle", "ghost"], ["more", "More", "ghost"]].filter(a => a[0] !== "convert" || files.some(r => ["image", "audio", "video"].includes(r.kind))));
    return;
  }
  const r = s[0], v = await call("files_preview", r.path);
  if (n !== FX.view) return;
  if (v.error) return void (el.innerHTML = `<p>${esc(v.error)}</p>`);
  const facts = [v.dir ? fxN(v.count, "item") : [FX_KIND[v.kind], v.w ? `${v.w} × ${v.h}` : "", fmtB(v.size)].filter(Boolean).join(" · "), `Changed ${fxWhen(v.mtime)}`, v.cloud ? "Only in the cloud" : ""].filter(Boolean).map(esc);
  el.innerHTML = (v.picture ? `<img src="${esc(v.picture)}" alt="">` : v.text ? `<pre>${esc(v.text)}</pre>` : `<div class="fx-big">${icon(fxIcon(v))}</div>`)
    + `<h3>${esc(v.name)}</h3><p>${[...facts, ...v.tags.map(t => fxDot(t) + esc(t))].join("<br>")}</p>`
    + acts([["open", v.dir ? "New tab" : "Open", v.dir ? "" : "primary"], ...(v.convert ? [["convert", "Convert…"]] : []), ["move", "Move…"], ["tag", "Tag", "ghost"], ["bin", "Recycle", "ghost"], ["more", "More", "ghost"]]);
}

// ---------- choosing ----------
function fxPick(p, e = {}) {
  const r = fxFind(p); if (!r) return;
  ++FX.seq;  // selecting a file also supersedes a pending folder read
  const i = FX.hits ? -1 : FX.cols.findIndex(c => c.items.includes(r)), list = FX.hits ? FX.hits.items : FX.cols[i].items;
  const same = FX.sel.length && list.some(x => x.path === FX.sel[0]);
  if (e.ctrlKey && same) FX.sel = FX.sel.includes(p) ? FX.sel.filter(x => x !== p) : [...FX.sel, p];
  else if (e.shiftKey && same) { const a = list.findIndex(x => x.path === (FX.from && list.some(y => y.path === FX.from) ? FX.from : FX.sel[0])), b = list.indexOf(r); FX.sel = list.slice(Math.min(a, b), Math.max(a, b) + 1).map(x => x.path); }
  else FX.sel = [p];
  if (!e.shiftKey) FX.from = p;
  FX.now = p;
  if (FX.hits) { fxMark(); return fxPreview(); }
  const chain = FX.cols.slice(0, i + 1).map(c => c.path);
  if (FX.sel.length === 1 && r.dir && FX.sel[0] === p) return fxGo([...chain, p], { sel: [p] });
  if (chain.length < FX.cols.length) return fxGo(chain, { sel: FX.sel });
  fxMark(); fxPreview();
}
const fxImage=r=>r&&!r.dir&&/\.(?:jpe?g|png|gif|webp|bmp|tiff?)$/i.test(r.name);
async function fxOpen(p) {
  const r = fxFind(p); if (!r) return;
  if (r.dir) return FX.hits ? fxGo(fxChain(r.path)) : fxPick(p);
  if(fxImage(r))return openUtility("viewer",p);
  const why = await call("files_open", p); if (why) toast(why);
}
function fxNewTab(p = FX.p.home) { if (FX.tabs.length >= 10) return toast("Ten tabs is the most. Close one first."); FX.tabs.push(p.startsWith("tag:") ? [p] : fxChain(p)); FX.at = FX.tabs.length - 1; FX.sel = []; fxGo(fxTab()); }

// ---------- doing ----------
const FX_DO = {
  open: () => { const r = fxChosen()[0]; r?.dir ? fxNewTab(r.path) : r && fxOpen(r.path); },
  async show() { if (!await call("files_show", FX.sel[0] || fxHere())) toast("That file isn't there any more."); },
  async convert() { const why = await call("convert_add", fxChosen().filter(r => !r.dir).map(r => r.path)); shellGo("convert"); if (why) toast(why); },
  async move() { const to = await call("pick_folder"); if (to) fxPut([...FX.sel], to, true); },
  async copy() { const to = await call("pick_folder"); if (to) fxPut([...FX.sel], to, false); },
  async new() {
    const v = await modal({ title: "New folder", fields: [{ label: "Name", value: "New folder" }], ok: "Make it" }); if (!v) return;
    const r = await call("files_new", fxHere(), v[0]); if (r.error) return toast(r.error);
    await fxAll(); FX.sel = [r.path]; fxMark(); fxPreview();
  },
  rename: () => FX.sel.length > 1 ? FX_DO.names() : fxRename(FX.sel[0]),
  names: () => fxNames(),
  details: () => fxDetails(),
  async zip() { fxBegan(await call("files_zip", [...FX.sel])); },
  async unzip() { fxBegan(await call("files_unzip", FX.sel[0])); },
  async join() { fxBegan(await call("files_join", fxList().filter(r => FX.sel.includes(r.path)).map(r => r.path))); },
  async pages() {
    const v = await modal({ title: "Take pages out", body: "They become a new PDF. This one stays as it is.", fields: [{ label: "Pages (empty for all)", placeholder: "1-3, 5" }, { type: "check", label: "", hint: "A PDF for each page", value: false }], ok: "Make it" });
    if (v) v[0].trim() || v[1] ? fxBegan(await call("files_pages", FX.sel[0], v[0], v[1])) : toast('Type pages like "1-3, 5".');
  },
  async same() { toast("Comparing…"); const s = await call("files_same", ...FX.sel); if (s) toast(s, 6000); },
  async bin() {
    const s = fxChosen(); if (!s.length) return;
    if ((s.length > 1 || s[0].dir) && !(await modal({ title: s.length > 1 ? `Move ${s.length} items to the Recycle Bin?` : `Move ${s[0].name} to the Recycle Bin?`, body: s[0].dir && s.length === 1 ? "Everything inside goes with it. You can put it back from the Recycle Bin." : "You can put them back from the Recycle Bin.", ok: "Recycle" }))) return;
    const r = await call("files_recycle", s.map(x => x.path));
    toast(r.errors.length ? `${r.errors[0][0]}: ${r.errors[0][1]}${r.errors.length > 1 ? ` And ${r.errors.length - 1} more.` : ""}` : `${r.done === 1 ? s[0].name : fxN(r.done, "item")} moved to the Recycle Bin.`, r.errors.length ? 6000 : 3200);
    const gone = FX.cols.findIndex(c => s.some(x => fxIn(c.path, x.path)));
    FX.sel = []; fxGo(gone > 0 ? fxTab().slice(0, gone) : [...fxTab()], { keep: true });
  },
  tag(b) {
    const s = fxChosen(); if (!s.length) return;
    popMenu(b, [...FX.p.tags.map(t => { const on = s.every(r => r.tags.includes(t.name)); return { label: t.name, on, run: async () => { const why = await call("files_tag", s.map(r => r.path), t.name, !on); why ? toast(why) : fxAll(); } }; }), "-", { label: "New tag…", run: () => fxNewTag(s.map(r => r.path)) }]);
  },
  more: b => popMenu(b, fxMenu().filter(x => x === "-" || !["Open", "Recycle", "Move to…"].includes(x.label))),
  paste: () => FX.clip && fxPut(FX.clip.paths, fxHere(), FX.clip.move),
};
const fxBegan = why => why ? toast(why, 6000) : fxJob(true);
const fxList = () => FX.hits ? FX.hits.items : FX.cols.find(c => c.items.some(r => r.path === FX.sel[0]))?.items || [];
const fxClip = move => { if (!FX.sel.length) return; FX.clip = { paths: [...FX.sel], move }; fxDraw(); toast(`${fxN(FX.sel.length, "item")} ready. Open a folder and press Ctrl+V.`); };
const fxMenu = () => {
  const s = fxChosen(), one = s.length === 1, r = s[0];
  return !s.length ? [{ label: "New folder", run: FX_DO.new }, { label: "Paste", off: !FX.clip, run: FX_DO.paste }, { label: "Show in File Explorer", run: FX_DO.show }]
    : [...(one ? [{ label: r.dir ? "Open in a new tab" : "Open", run: FX_DO.open }, ...(FX.hits ? [{ label: "Go to its folder", run: () => fxGo(fxChain(fxUp(r.path)), { sel: [r.path] }) }] : [])] : []), { label: "Cut", run: () => fxClip(true) }, { label: "Copy", run: () => fxClip(false) }, { label: "Copy to…", run: FX_DO.copy }, { label: "Move to…", run: FX_DO.move }, "-",
      ...(one ? [{label:"Back up or resume copy",run:()=>fxPower(r.path,!r.dir&&!r.cloud)}] : []),
      ...(one && !r.dir && !r.cloud && typeof api?.power_lockers==="function" ? [{label:"Who is using this file?",run:()=>fxLocks(r.path)}] : []),
      ...(one && !r.dir && /\.(?:7z(?:\.\d{3,})?|rar|r\d\d)$/i.test(r.name) ? [{label:"Extract archive…",run:()=>fxArchives(r.path)}] : []),
      { label: "Rename", run: FX_DO.rename }, one && r.ext === "zip" ? { label: "Unzip", run: FX_DO.unzip } : { label: "Zip", run: FX_DO.zip },
      ...(one && fxImage(r)?[{label:"Open with default app",run:async()=>{const why=await call("files_open",r.path);if(why)toast(why);}}]:[]),
      ...(one && r.ext === "pdf" ? [{ label: "Take pages out…", run: FX_DO.pages }] : []), ...(!one && s.every(x => x.ext === "pdf" || x.kind === "image") ? [{ label: "Join into one PDF", run: FX_DO.join }] : []),
      ...(s.length === 2 && s.every(x => !x.dir) ? [{ label: "Are they the same?", run: FX_DO.same }] : []), ...(one ? [{ label: "Details", run: FX_DO.details }, { label: "Show in File Explorer", run: FX_DO.show }] : []), { label: "Recycle", run: FX_DO.bin }];
};
function fxAt(e, items, el) {
  if (!e.clientX && !e.clientY && el) return popMenu(el, items);
  const a = { getBoundingClientRect: () => ({ left: e.clientX, top: e.clientY, bottom: e.clientY, right: e.clientX }), contains: () => false };
  popMenu(a, items);
}
async function fxPut(paths, to, move) {
  if (!paths.length) return;
  const n = await call("files_clashes", paths, to); let taken = "both";
  if (n && !(move && paths.every(p => fxSame(fxUp(p), to)))) {
    const v = await modal({ title: n === 1 ? "That name is taken there" : `${n} names are taken there`, fields: [{ type: "check", label: "", hint: "Keep both, with a number after the new one", value: true }], body: "Nothing is overwritten. Turn this off to leave those out instead.", ok: move ? "Move" : "Copy" });
    if (!v) return;
    taken = v[0] ? "both" : "skip";
  }
  const why = await call("files_put", paths, to, move, taken);
  if (why) return toast(why, 6000);
  if (move) FX.clip = null;
  fxJob(true);
}
function fxJob(mine) {
  if (mine) FX.follow = true;
  return fxPoll();
}
const fxPoll = pagePoll("files", 250, () => call("files_job"), j => {
  const el = $("#fx-foot");
  if (j.running) {
    const pct = j.total ? Math.min(100, Math.floor(j.done / j.total * 100)) : 0;
    el.hidden = false; el.innerHTML = `<b>${esc(j.what)}</b><div class="st-track"><i style="width:${pct}%"></i></div><span>${j.total ? `${fmtB(j.done)} of ${fmtB(j.total)} · ` : ""}${esc(j.name)}</span><button class="btn sm ghost" data-fstop>Stop</button>`;
    FX.follow = true; return true;
  }
  if (!FX.follow || FX.done === j.id) return void (el.hidden = true);
  FX.follow = false;
  FX.done = j.id;
  const failures = j.errors || [];
  const details = failures.length ? `<button class="btn sm" data-failures aria-haspopup="dialog">View ${failures.length} error${failures.length === 1 ? "" : "s"}</button>` : "";
  el.innerHTML = `<span>${esc([j.said, j.error].filter(Boolean).join(" "))}</span>${details}${j.what === "Moving" && j.undo ? `<button class="btn sm ghost" data-undo>Undo</button>` : ""}<button class="btn sm ghost" data-hush>OK</button>`; el.hidden = false;
  if (failures.length) el.querySelector("[data-failures]").onclick = () => fxFailures(failures);
  const pSeq = ++FX.pSeq;
  call("files_places").then(p => {
    if (tab === "files" && FX.pSeq === pSeq) { FX.p = p; if (!FX.hits) fxAll(); else fxDraw(); }
  });
});
function fxFailures(errors) {
  const dialog = document.createElement("dialog");
  dialog.className = "modal fx-failures";
  dialog.setAttribute("aria-labelledby", "fx-errors-title");
  dialog.innerHTML = `<div class="card-head"><h3 id="fx-errors-title">File transfer errors</h3>
    <div class="spacer"></div><button class="btn ghost" autofocus>Close</button></div>
    <ol tabindex="0" aria-label="Files and reasons"></ol>
    <div class="card-head"><button class="btn sm" data-prev>Previous</button>
    <span role="status" aria-atomic="true"></span><button class="btn sm" data-next>Next</button></div>`;
  const list = dialog.querySelector("ol"), status = dialog.querySelector("[role=status]");
  const prev = dialog.querySelector("[data-prev]"), next = dialog.querySelector("[data-next]");
  const count = 20;
  let start = 0;
  function show(offset) {
    start = offset;
    const page = errors.slice(start, start + count);
    list.start = start + 1;
    list.innerHTML = page.map(([file, reason]) => `<li><strong>${esc(file || "Transfer")}</strong> ${esc(reason)}</li>`).join("");
    list.scrollTop = 0;
    status.textContent = `${start + 1}–${start + page.length} of ${errors.length} error${errors.length === 1 ? "" : "s"}`;
    prev.disabled = !start;
    next.disabled = start + count >= errors.length;
    prev.hidden = next.hidden = errors.length <= count;
  }
  prev.onclick = () => { show(start - count); if (prev.disabled) next.focus(); };
  next.onclick = () => { show(start + count); if (next.disabled) prev.focus(); };
  dialog.querySelector("[autofocus]").onclick = () => dialog.close();
  dialog.addEventListener("close", () => dialog.remove(), { once: true });
  show(0);
  document.body.append(dialog);
  dialog.showModal();
}
async function fxUndo() { const why = await call("files_undo"); toast(why || "Put back where it was."); $("#fx-foot").hidden = true; fxAll(); }
function fxRename(p) {
  const r = fxFind(p), b = $$("#v-files .fx-r[data-p]").find(b => b.dataset.p === p); if (!r || !b) return;
  const i = Object.assign(document.createElement("input"), { className: "fx-ren", value: r.name, spellcheck: false }), row = document.createElement("div");
  i.setAttribute("aria-label", "New name");
  row.className = b.className.replace(" s", ""); row.append(b.firstElementChild.cloneNode(true), i); b.replaceWith(row);
  i.focus(); const dot = r.dir ? -1 : r.name.lastIndexOf("."); i.setSelectionRange(0, dot > 0 ? dot : r.name.length);
  let over = false;
  const end = async keep => {
    if (over) return; over = true;
    const name = i.value.trim();
    if (!keep || !name || name === r.name) return fxDraw();
    const x = await call("files_rename", p, name);
    if (x.error) { toast(x.error); return fxDraw(); }
    const chain = fxTab().map(c => fxIn(c, p) ? x.path + c.slice(p.length) : c);
    await fxGo(chain, { keep: true, sel: [x.path] });
  };
  i.addEventListener("keydown", e => { e.stopPropagation(); if (e.key === "Enter") end(true); if (e.key === "Escape") end(false); });
  i.addEventListener("blur", () => end(true));
}
async function fxNewTag(paths) {
  const v = await modal({ title: "New tag", fields: [{ label: "Name", placeholder: "To pay" }], ok: "Make it" }); if (!v) return;
  const free = ["amber", "green", "blue", "red", "purple", "grey"].find(c => !FX.p.tags.some(t => t.colour === c)) || "grey", name = v[0].trim().replace(/\s+/g, " ").slice(0, 24);
  const why = await call("files_tag_edit", "", name, free) || (paths ? await call("files_tag", paths, name, true) : "");
  if (why) toast(why);
  FX.p = await call("files_places"); fxAll();
}
const fxTagMenu = t => {
  const put = async (name, colour) => { const why = await call("files_tag_edit", t.name, name, colour); if (why) return toast(why); FX.p = await call("files_places");
    FX.tabs.forEach(x => { if (x[0] === "tag:" + t.name) x[0] = name ? "tag:" + name : FX.p.home; }); fxAll(); };
  return [{ label: "Rename…", run: async () => { const v = await modal({ title: "Rename tag", fields: [{ label: "Name", value: t.name }], ok: "Rename" }); if (v?.[0].trim()) put(v[0], t.colour); } }, { head: "Colour" },
    ...["Amber", "Green", "Blue", "Red", "Purple", "Grey"].map(c => ({ label: c, on: c.toLowerCase() === t.colour, run: () => put(t.name, c.toLowerCase()) })), "-",
    { label: "Remove tag", run: async () => { if (await modal({ title: `Remove the tag ${t.name}?`, body: "Your files stay as they are.", ok: "Remove" })) put("", ""); } }];
};

// ---------- in the preview's place: rename many, and what a file really is ----------
function fxNames() {
  const paths = fxList().filter(r => FX.sel.includes(r.path)).map(r => r.path), el = $("#fx-view"), n = ++FX.view; let how = "number";
  el.innerHTML = `<h3 style="margin-top:0">Rename ${paths.length} items</h3><div class="seg fx-how">${[["number", "New name"], ["replace", "Replace"], ["add", "Add"]].map(([k, t]) => `<button data-how="${k}">${t}</button>`).join("")}</div>
    <input class="field" data-a aria-label="New name"><input class="field" data-b aria-label="After the name"><div class="fx-new" aria-live="polite"></div><div class="fx-acts"><button class="btn sm primary" data-yes>Rename</button><button class="btn sm ghost" data-no>Cancel</button></div>`;
  const a = $("[data-a]", el), b = $("[data-b]", el), yes = $("[data-yes]", el);
  let revision = 0, saving = false;
  const draw = async () => {
    const mine = ++revision;
    yes.disabled = true;
    $(".fx-new", el).replaceChildren();
    const rows = await call("files_rename_plan", paths, how, a.value, b.value);
    if (n !== FX.view || mine !== revision || saving) return;
    $(".fx-new", el).innerHTML = rows.slice(0, 60).map(r => `<div><s>${esc(r[0])}</s><b>${esc(r[1])}</b>${r[2] ? `<em>${esc(r[2])}</em>` : ""}</div>`).join("") + (rows.length > 60 ? `<p>And ${rows.length - 60} more.</p>` : "");
    yes.disabled = rows.some(r => r[2]) || rows.every(r => r[0] === r[1]);
  };
  const pick = h => {
    how = h; $$("[data-how]", el).forEach(x => { x.classList.toggle("on", x.dataset.how === h); x.setAttribute("aria-pressed", x.dataset.how === h); });
    const aLabel = { number: "New name", replace: "Find", add: "Before the name" }[h], bLabel = h === "replace" ? "Change to" : "After the name";
    a.placeholder = { number: "Lisbon", replace: "Find", add: "Before the name" }[h]; a.setAttribute("aria-label", aLabel);
    b.placeholder = bLabel; b.setAttribute("aria-label", bLabel); b.hidden = h === "number"; draw();
  };
  const go = async () => {
    if (saving || yes.disabled) return;
    saving = yes.disabled = true;
    try {
      const r = await call("files_rename_many", paths, how, a.value, b.value);
      toast(r.error || `${fxN(r.done, "item")} renamed. Ctrl+Z puts the old names back.`, 5000);
      if (n === FX.view) { FX.sel = []; await fxAll(); }
    } finally { saving = false; if (n === FX.view) draw(); }
  };
  el.oninput = draw; el.onkeydown = e => {
    if (e.key === "Enter" && e.target.matches("input")) go();
    if (e.key === "Escape") { e.stopPropagation(); fxPreview(); }
  };
  $$("[data-how]", el).forEach(x => x.onclick = () => pick(x.dataset.how)); yes.onclick = go; $("[data-no]", el).onclick = () => fxPreview();
  pick("number"); a.focus();
}
async function fxDetails() {
  const r = fxChosen()[0], el = $("#fx-view"), n = ++FX.view; if (!r) return;
  const d = await call("files_details", r.path); if (n !== FX.view) return;
  if (d.error) return toast(d.error);
  el.innerHTML = `<h3 style="margin-top:0">${esc(r.name)}</h3>${d.odd ? `<p class="fx-odd">Its name says .${esc(r.ext)}, but inside it is something else: ${esc(d.really)}.</p>` : ""}
    <dl class="fx-dl">${[["Really is", d.really || "Not one Lanes knows"], ["Size", r.dir ? "" : `${r.size.toLocaleString()} bytes`], ["Made", fxWhen(d.made)], ["Changed", fxWhen(r.mtime)], ["Where", r.path]].filter(x => x[1]).map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join("")}${r.dir || r.cloud ? "" : `<dt>Checksum (SHA-256)</dt><dd class="fx-sum">Working it out…</dd>`}</dl>
    ${r.dir || r.cloud ? "" : `<input class="field" placeholder="Paste one to compare" aria-label="Paste a checksum to compare" spellcheck="false"><p class="fx-ok" role="status"></p>`}<div class="fx-acts"><button class="btn sm" data-no>Done</button></div>`;
  $("[data-no]", el).onclick = () => fxPreview(); if (r.dir || r.cloud) return;
  const sum = await call("files_checksum", r.path), i = $("input", el); if (n !== FX.view) return;
  $(".fx-sum", el).textContent = sum || "Lanes couldn't read it all.";
  const cmp = () => { const v = i.value.toLowerCase().replace(/[^0-9a-f]/g, ""); $(".fx-ok", el).textContent = !v ? "" : v === sum ? "They match." : v.length !== 64 ? "That isn't a SHA-256 checksum." : "They don't match. This isn't the same file."; };
  i.oninput = cmp; cmp();
}

// ---------- search in the open folder ----------
function fxHits() {
  const h = FX.hits, mark = s => esc(s).replace(/\x02/g, "<mark>").replace(/\x03/g, "</mark>"), base = fxHere();
  $("#fx-hits").innerHTML = h.busy ? `<p class="fx-none">Looking…</p>` : h.items.map((r, i) => fxRow(r, false, `<small>${r.snippet ? mark(r.snippet) : esc(fxUp(r.path).slice(base.replace(/\\+$/, "").length + 1) || fxBase(base))}</small>`, `fx-h-${i}`)).join("") + (h.items.length ? "" : `<p class="fx-none">Nothing in ${esc(fxBase(base))} matches.</p>`)
    + (h.more ? `<p class="fx-none">There may be more. A longer name narrows it down.</p>` : "") + (S && !FX.said ? `<p class="fx-none">Words inside files are found in the folders Search reads. <button class="link" data-tosearch>Choose them</button></p>` : "");
  $("#fx-hits").setAttribute("role", "listbox");
}
let fxTyping = 0;
$("#fx-q").addEventListener("input", e => {
  clearTimeout(fxTyping);
  if (!FX.p) return;
  const q = e.target.value.trim(), n = ++FX.seq;
  FX.sel = []; FX.now = FX.from = null;
  if (!q) FX.hits = null;
  else if (fxHere().startsWith("tag:")) FX.hits = { items: FX.cols.at(-1).items.filter(r => r.name.toLowerCase().includes(q.toLowerCase())) };
  else {
    FX.hits = { items: [], busy: true };
    fxTyping = setTimeout(async () => {
      if (n !== FX.seq) return;
      let r;
      try { r = await call("files_find", fxHere(), q); }
      catch { r = { items: [] }; }
      if (n === FX.seq) { FX.hits = r; fxDraw(); fxPreview(); }
    }, 260);
  }
  fxDraw(); fxPreview();
});
$("#fx-q").addEventListener("keydown", e => { if (e.key === "Escape") { e.stopPropagation(); e.target.value = ""; e.target.dispatchEvent(new Event("input")); } if (e.key === "ArrowDown") { e.preventDefault(); const r = FX.hits?.items[0]; if (r) { fxPick(r.path); $("#fx-hits").focus(); } } });

// ---------- mouse ----------
const fxPage = $("#v-files");
fxPage.addEventListener("click", e => {
  const b = e.target.closest("button"), d = b?.dataset;
  if (!b) { if (e.target.matches(".fx-col")) { ++FX.seq; FX.sel = []; fxMark(); fxPreview(); } return; }
  if (d.fxSort && !FX.hits) {
    const key = d.fxSort;
    fxOrder.direction = fxOrder.key === key ? -fxOrder.direction : key === "name" ? 1 : -1;
    fxOrder.key = key;
    fxDraw();
    $("#fx-cols .fx-detail-pane .fx-col").scrollTop = 0;
    $(`#fx-cols [data-fx-sort="${key}"]`).focus({ preventScroll: true });
    return;
  }
  if (d.p) { b.parentNode.focus({ preventScroll: true }); return fxPick(d.p, e); }
  if (d.go) { FX.sel = []; return fxGo([d.go]); }
  if (d.tab) { FX.at = +d.tab; FX.sel = []; return fxGo([...fxTab()], { keep: true }); }
  if (d.shut) { FX.tabs.splice(+d.shut, 1); FX.at = Math.min(FX.at, FX.tabs.length - 1); FX.sel = []; return fxGo([...fxTab()], { keep: true }); }
  if ("new" in d) return fxNewTab();
  if ("newtag" in d) return fxNewTag();
  if ("fstop" in d) return call("files_stop");
  if ("undo" in d) return fxUndo();
  if ("hush" in d) return void ($("#fx-foot").hidden = true);
  if ("tosearch" in d) return goTab("search", "#fd-card");
  if (d.fx) return ["tag", "more", "rename", "names", "details"].includes(d.fx) ? FX_DO[d.fx](b) : busy(b, () => FX_DO[d.fx](b));
});
fxPage.addEventListener("dblclick", e => { const b = e.target.closest("[data-p]"); if (b && !e.ctrlKey) { const r = fxFind(b.dataset.p); if (r && (!r.dir || FX.hits)) fxOpen(r.path); } });
fxPage.addEventListener("auxclick", e => { const b = e.target.closest("[data-shut], [data-tab]"); if (e.button === 1 && b && FX.tabs.length > 1) { const i = +(b.dataset.shut ?? b.dataset.tab); FX.tabs.splice(i, 1); if (FX.at >= i) FX.at = Math.max(0, FX.at - 1); fxGo([...fxTab()], { keep: true }); } });
fxPage.addEventListener("contextmenu", e => {
  const b = e.target.closest(".fx-r"), c = e.target.closest(".fx-col, .fx-hits"), kbd = !e.clientX && !e.clientY;
  if (!b && !c || e.target.matches("input")) return;
  e.preventDefault();
  if (b?.dataset.go?.startsWith("tag:")) return fxAt(e, fxTagMenu(FX.p.tags.find(t => "tag:" + t.name === b.dataset.go)), b);
  if (b?.dataset.go) return fxAt(e, [{ label: "Open in a new tab", run: () => fxNewTab(b.dataset.go) }], b);
  if (b?.dataset.p) { if (!FX.sel.includes(b.dataset.p)) { FX.sel = [b.dataset.p]; FX.from = FX.now = b.dataset.p; fxMark(); fxPreview(); } return fxAt(e, fxMenu(), b); }
  if (c && kbd && FX.sel.length) return fxAt(e, fxMenu(), $(".fx-r.s", c) || c);
  if (c && c.dataset.c && !c.dataset.c.startsWith("tag:")) { FX.sel = []; const chain = FX.cols.slice(0, FX.cols.findIndex(x => x.path === c.dataset.c) + 1).map(x => x.path); fxGo(chain).then(() => fxAt(e, fxMenu(), c)); }
});
// dragging inside Lanes moves on one drive and copies to another, as File Explorer does; Ctrl always copies
const fxSpot = e => { const r = e.target.closest?.(".fx-r"), c = e.target.closest?.(".fx-col"); const row = r?.dataset.p && fxFind(r.dataset.p); return row?.dir ? [r, row.path] : r?.dataset.go && !r.dataset.go.startsWith("tag:") ? [r, r.dataset.go] : c && !c.dataset.c.startsWith("tag:") ? [c, c.dataset.c] : [null, r?.dataset.go || ""]; };
const fxClear = () => $$(".over").forEach(x => x.classList.remove("over"));
fxPage.addEventListener("dragstart", e => { const b = e.target.closest?.("[data-p]"); if (!b) return e.preventDefault(); if (!FX.sel.includes(b.dataset.p)) { FX.sel = [b.dataset.p]; fxMark(); } FX.drag = [...FX.sel]; e.dataTransfer.effectAllowed = "copyMove"; e.dataTransfer.setData("text/plain", fxBase(b.dataset.p)); });
fxPage.addEventListener("dragend", () => { FX.drag = null; fxClear(); });
fxPage.addEventListener("dragover", e => {
  if (!FX.drag && !e.dataTransfer.types.includes("Files")) return;
  const [el, to] = fxSpot(e); fxClear();
  if (to.startsWith?.("tag:") && FX.drag) { e.target.closest(".fx-r").classList.add("over"); e.dataTransfer.dropEffect = "copy"; return; }
  e.dataTransfer.dropEffect = !el ? "none" : FX.drag ? (e.ctrlKey || FX.drag[0].slice(0, 2).toLowerCase() !== to.slice(0, 2).toLowerCase() ? "copy" : "move") : "copy";
  el?.classList.add("over");
});
let fxTo = "";
fxPage.addEventListener("drop", async e => {
  const [el, to] = fxSpot(e); fxClear();
  if (!FX.drag) { fxTo = el ? to : fxHere(); return; }  // from outside: Windows tells Lanes the paths, and filesDropped goes on
  const paths = FX.drag; FX.drag = null;
  if (to.startsWith?.("tag:")) { const why = await call("files_tag", paths, to.slice(4), true); why ? toast(why) : fxAll(); return; }
  if (el && !paths.some(p => fxSame(p, to))) fxPut(paths, to, !e.ctrlKey && paths[0].slice(0, 2).toLowerCase() === to.slice(0, 2).toLowerCase());
});
window.filesDropped = paths => tab === "files" ? (FX.drag || !fxTo || fxTo.startsWith("tag:") ? toast("Open a folder to put them in first.") : fxPut(paths, fxTo, false)) : tab === "convert" ? cvAdd(paths) : tab === "phone" ? phSend(paths) : tab === "torrents" ? trAdd(paths.find(p => /\.torrent$/i.test(p)) || paths[0]) : 0;

// ---------- keys ----------
document.addEventListener("keydown", e => {
  if (tab !== "files" || !FX.p || e.target.matches?.("input, textarea, select") || $("dialog[open], .modal-bg, .pop") || $(".app").matches(".tools-on, .look-on")) return;
  const k = e.key, ctrl = e.ctrlKey && !e.altKey, focus = document.activeElement?.closest?.(".fx-col, .fx-hits");
  const i = FX.hits ? 0 : Math.max(0, FX.cols.findIndex(c => c.items.some(r => r.path === (FX.now && FX.sel.includes(FX.now) ? FX.now : FX.sel[0])))), list = FX.hits ? FX.hits.items : FX.cols[FX.sel.length ? i : FX.cols.length - 1]?.items || [];
  const at = list.findIndex(r => r.path === FX.now), hold = FX.hits ? $("#fx-hits") : null;
  const go = async r => { if (!r) return; e.preventDefault(); const col = FX.hits ? null : FX.cols.find(c => c.items.includes(r))?.path; await fxPick(r.path, { shiftKey: e.shiftKey }); const b = $$(".fx-r[data-p]", hold || $("#fx-cols")).find(b => b.dataset.p === r.path); (hold || $$(".fx-col").find(c => c.dataset.c === col))?.focus({ preventScroll: true }); b?.scrollIntoView({ block: "nearest" }); };
  if (ctrl && k === "z") { e.preventDefault(); return fxUndo(); }
  if (ctrl && k === "f") { e.preventDefault(); return $("#fx-q").focus(); }
  if (ctrl && k === "t") { e.preventDefault(); return fxNewTab(); }
  if (!focus && document.activeElement !== document.body) return;  // a button outside the columns keeps its own keys
  if (ctrl && k === "c") return fxClip(false);
  if (ctrl && k === "x") return fxClip(true);
  if (ctrl && k === "v") return FX_DO.paste();
  if (ctrl && k === "a") { e.preventDefault(); ++FX.seq; FX.sel = list.map(r => r.path); fxMark(); return fxPreview(); }
  if (ctrl || e.altKey || e.metaKey) return;
  if (k === " " && !e.shiftKey && focus && FX.sel.length === 1) {
    e.preventDefault();
    if (!e.repeat) Productivity.preview(FX.sel[0]);
    return;
  }
  if (k === "F2") return fxRename(FX.sel[0]);
  if (k === "F5") { e.preventDefault(); return fxAll(); }
  if (k === "Delete") return FX_DO.bin();
  if (k === "Enter") { e.preventDefault(); return FX.sel[0] && fxOpen(FX.sel[0]); }
  if (k === "ArrowDown") return go(list[at < 0 ? 0 : Math.min(at + 1, list.length - 1)]);
  if (k === "ArrowUp") return go(list[at < 0 ? list.length - 1 : Math.max(at - 1, 0)]);
  if (k === "Home") return go(list[0]);
  if (k === "End") return go(list.at(-1));
  if (FX.hits) return;
  if (k === "ArrowRight") return go(FX.cols[i + 1]?.items[0]);
  if (k === "ArrowLeft" && i > 0) return go(FX.cols[i - 1].items.find(r => r.path === FX.cols[i].path));
  if (/^[^\s]$/u.test(k)) { const l = k.toLowerCase(); go([...list.slice(at + 1), ...list.slice(0, at + 1)].find(r => r.name.toLowerCase().startsWith(l))); }
});
addEventListener("focus", () => { if (tab === "files" && FX.p && !FX.hits && !$(".fx-ren, .pop, .modal-bg, #fx-view input") && !FX.drag) fxAll(); });  // something may have changed in File Explorer

$("#fx-peek")?.addEventListener("click", () => {
  if (FX.sel.length === 1) Productivity.preview(FX.sel[0]);
  else toast("Select a single file first.");
});

let archiveLoader;
async function fxArchives(path=null){
  try{
    if(!window.openArchives){
      archiveLoader??=new Promise((resolve,reject)=>{
        const script=document.createElement("script");
        script.src="archives.js";
        script.onload=resolve;
        script.onerror=()=>{script.remove();reject(new Error("Could not load the archive tool."));};
        document.head.append(script);
      });
      await archiveLoader;
    }
    await window.openArchives(path);
  }catch(error){
    archiveLoader=null;
    toast(error.message||"Could not open the archive tool.");
  }
}
$("#fx-archives")?.addEventListener("click",()=>fxArchives());

async function fxPower(initial="", initialIsFile=false) {
  if ($("#fx-power-panel")) return;
  const dialog=document.createElement("dialog");
  dialog.id="fx-power-panel";
  dialog.className="modal";
  dialog.setAttribute("aria-labelledby","fp-title");
  dialog.innerHTML=`<div class="card-head"><h3 id="fp-title">Copy, backup & recovery</h3><div class="spacer"></div>
    <button class="btn ghost" data-fp="close">Close</button></div>
    <p>Choose a file to copy it or check which app has it locked. Choose a folder to back it up. Use Recover from backup to restore earlier versions.</p>
    <div class="fp-line"><b>Source</b><button class="btn" data-fp="file">Choose file</button><button class="btn" data-fp="source">Choose folder</button></div>
    <div id="fp-source"></div>
    <div class="fp-line"><b>Destination</b><button class="btn" data-fp="folder">Choose folder</button></div>
    <div id="fp-folder"></div>
    <label><input type="checkbox" id="fp-hourly"> Repeat hourly while Lanes runs (folders only)</label>
    <p>One-way sync keeps deleted originals in the backup. Links and cloud placeholders are skipped. Interrupted copies keep a partial file. Run the same job again to resume.</p>
    <div id="fp-progress" role="status"></div>
    <progress hidden max="100" value="0" aria-label="Current file"></progress>
    <div id="fp-result"></div>
    <div class="acts"><button class="btn ghost" data-fp="recover" hidden>Recover from backup…</button>
    <button class="btn ghost" data-fp="locks" hidden>Who is using this file?</button>
    <button class="btn" data-fp="show">Show backup</button>
    <button class="btn" data-fp="stop">Pause</button>
    <button class="btn primary" data-fp="run">Copy now</button></div>`;
  document.body.append(dialog);
  const q=s=>dialog.querySelector(s), button=s=>q('[data-fp="'+s+'"]');
  let source="", sourceIsFile=false, folder="", running=false, scheduled=false, pending=false, available=false, timer;
  const hourly=q("#fp-hourly"), result=q("#fp-result"), bar=q("progress");
  button("recover").onclick=()=>fxRecover();
  function controls(){
    q("#fp-source").textContent=source||"Choose a file or folder";
    q("#fp-folder").textContent=folder||"Choose a destination";
    for(const key of ["source","folder","file"])button(key).disabled=pending||running||scheduled;
    hourly.disabled=pending||running||scheduled;
    button("stop").hidden=!scheduled&&!running;
    button("stop").disabled=pending;
    button("stop").textContent=scheduled?(running?"Pause & stop hourly":"Stop hourly"):"Pause";
    button("run").disabled=pending||running||!source||!folder;
    button("run").textContent=scheduled?"Sync now":hourly.checked?"Start hourly backup":"Copy / resume";
    button("show").disabled=pending||!folder;
    button("locks").hidden=typeof api?.power_lockers!=="function"||(!sourceIsFile&&typeof api?.power_pick!=="function");
    button("locks").disabled=pending;
    button("recover").hidden=!available||running;
    button("recover").disabled=pending;
  }
  function render(r,first=false){
    if(!dialog.open)return;
    if(r.error&&!r.state){result.textContent=r.error;return;}
    available=true;
    scheduled=!!r.hourly;
    running=!!r.busy;
    if(first){
      source=running||scheduled?r.source||"":initial||r.source||"";
      sourceIsFile=!running&&!scheduled&&initial?initialIsFile:r.source_is_file===true;
      folder=r.folder||"";
      hourly.checked=scheduled;
    }
    const detail=r.state?[r.state,r.name,r.copied+" copied",r.unchanged+" unchanged",r.skipped+" skipped",
      r.resumed?Math.ceil(r.resumed/1024)+" KiB resumed":"",r.error,r.partial?"Partial file: "+r.partial:r.latest].filter(Boolean).join(" · "):"";
    q("#fp-progress").textContent=detail;
    bar.hidden=!running||!r.size;
    bar.value=r.size?Math.min(100,100*r.done/r.size):0;
    clearTimeout(timer);
    if(running||scheduled)timer=setTimeout(refresh,running?600:10000);
    controls();
  }
  async function refresh(){
    if(!dialog.open)return;
    if(pending){timer=setTimeout(refresh,600);return;}
    try{render(await call("power_state"));}
    catch{result.textContent="Could not refresh. Close and reopen Copy, backup & recovery.";}
  }
  dialog.addEventListener("close",()=>{clearTimeout(timer);dialog.remove();});
  dialog.addEventListener("click",async e=>{
    const action=e.target.closest("[data-fp]")?.dataset.fp;
    if(action==="close")return dialog.close();
    if(!action||action==="recover"||pending)return;
    if(action==="locks")return fxLocks(sourceIsFile?source:"");
    pending=true;
    controls();
    result.textContent="";
    try{
      if(action==="run")render(await call("power_start",source,folder,hourly.checked));
      else if(action==="stop"){hourly.checked=false;render(await call("power_pause"));}
      else if(action==="show")await call("files_open",folder);
      else {
        const path=await call(action==="file"?"power_pick":"pick_folder");
        if(path){
          if(action==="folder")folder=path;
          else {
            source=path;
            sourceIsFile=action==="file";
          }
          if(action==="file")hourly.checked=false;
        }
      }
    }catch{result.textContent="The action could not be completed.";}
    finally{pending=false;controls();}
  });
  hourly.onchange=controls;
  dialog.showModal();
  pending=true;
  controls();
  try{
    render(await call("power_state"),true);
  }catch{result.textContent="Copy, backup & recovery is unavailable.";}
  finally{pending=false;controls();}
}

function fxLocks(initial="") {
  if ($("#fx-lock-panel") || typeof api?.power_lockers!=="function") return;
  const dialog=document.createElement("dialog");
  dialog.id="fx-lock-panel";
  dialog.className="modal";
  dialog.setAttribute("aria-labelledby","fx-lock-title");
  dialog.setAttribute("aria-describedby","fx-lock-help");
  dialog.innerHTML=`<div class="card-head"><h3 id="fx-lock-title">Who is using this file?</h3></div>
    <p id="fx-lock-help">Windows can only identify some applications using a file. This check excludes Lanes itself. If the file changes, choose it again.</p>
    <p><output id="fx-lock-file" aria-label="Selected file" style="overflow-wrap:anywhere"></output></p>
    <p role="status"></p>
    <ul hidden style="overflow-wrap:anywhere"></ul>
    <div class="acts">
      <button class="btn ghost" data-lock="close">Close</button>
      <button class="btn" data-lock="pick" aria-describedby="fx-lock-file" hidden>Choose file…</button>
      <button class="btn primary" data-lock="check" aria-describedby="fx-lock-file fx-lock-help" hidden>Check file</button>
    </div>`;
  const q=selector=>dialog.querySelector(selector);
  const source=q("output"), status=q('[role="status"]'), apps=q("ul");
  const close=q('[data-lock="close"]'), pick=q('[data-lock="pick"]'), check=q('[data-lock="check"]');
  let pending=false;

  source.value=initial;
  pick.hidden=typeof api?.power_pick!=="function";
  check.hidden=!source.value;
  (initial||pick.hidden?close:pick).autofocus=true;

  function clearResults() {
    apps.replaceChildren();
    apps.hidden=true;
    status.textContent="";
  }

  async function act(action) {
    if (!dialog.open || pending || action.hidden) return;
    pending=true;
    for (const button of [pick,check]) button.setAttribute("aria-disabled","true");
    try {
      if (action===pick) {
        const selected=await call("power_pick");
        if (!dialog.open || !selected) return;
        source.value=selected;
        check.hidden=false;
        check.textContent="Check file";
        clearResults();
        return;
      }

      clearResults();
      status.textContent="Checking with Windows…";
      const result=await call("power_lockers",source.value);
      if (!dialog.open) return;
      check.textContent="Check again";
      if (result?.error) {
        status.textContent=result.error;
        return;
      }
      for (const app of result.apps) {
        const row=document.createElement("li");
        row.textContent=app.name+" (PID "+app.pid+")";
        apps.append(row);
      }
      apps.hidden=!result.apps.length;
      status.textContent=result.apps.length
        ? "Windows reported "+fxN(result.apps.length,"application")+" using this file."
        : "Windows reported no applications using this file.";
    } catch {
      if (dialog.open) {
        clearResults();
        status.textContent=action===pick?"Could not choose a file.":"Could not check this file.";
      }
    } finally {
      pending=false;
      for (const button of [pick,check]) button.removeAttribute("aria-disabled");
    }
  }

  dialog.addEventListener("close",()=>dialog.remove());
  close.onclick=()=>dialog.close();
  pick.onclick=()=>act(pick);
  check.onclick=()=>act(check);
  document.body.append(dialog);
  dialog.showModal();
  if (initial) act(check);
}

function fxRecover() {
  if ($("#fx-recovery-panel")) return;
  const dialog=document.createElement("dialog");
  dialog.id="fx-recovery-panel";
  dialog.className="modal";
  dialog.setAttribute("aria-labelledby","fx-recovery-title");
  dialog.innerHTML=`<div class="card-head"><h3 id="fx-recovery-title">Recover from folder backup</h3></div>
    <p>Choose the backup version you want to recover and a separate destination. Recovery uses the selected file's name and leaves existing files in place.</p>
    <p><button class="btn" data-recovery="source" aria-describedby="fx-recovery-source" autofocus>Choose backup file…</button></p>
    <div><output id="fx-recovery-source" aria-label="Selected backup file"></output></div>
    <p><button class="btn" data-recovery="folder" aria-describedby="fx-recovery-folder">Choose destination folder…</button></p>
    <div><output id="fx-recovery-folder" aria-label="Selected destination folder"></output></div>
    <p role="status"></p>
    <div class="acts"><button class="btn ghost" data-recovery="close">Close</button>
    <button class="btn primary" data-recovery="run" hidden>Recover file</button></div>`;
  const q=selector=>dialog.querySelector(selector);
  const button=name=>q('[data-recovery="'+name+'"]');
  const source=q("#fx-recovery-source"), folder=q("#fx-recovery-folder"), status=q('[role="status"]');
  let pending=false, copying=false;

  function controls() {
    button("run").hidden=!source.value||!folder.value;
    button("run").textContent=copying?"Stop":"Recover file";
    for (const item of dialog.querySelectorAll("button")) item.disabled=pending;
    if(copying) button("run").disabled=button("close").disabled=false;  // a long copy can be stopped, or left to finish
  }

  async function pick(method, output) {
    const path=await call(method);
    if(path) output.value=path;
  }

  dialog.addEventListener("cancel",event=>{if(pending&&!copying)event.preventDefault();});
  dialog.addEventListener("close",()=>dialog.remove());
  dialog.addEventListener("click",async event=>{
    const action=event.target.closest("[data-recovery]")?.dataset.recovery;
    if(!action)return;
    if(action==="close"&&(!pending||copying))return dialog.close();
    if(action==="run"&&copying){
      button("run").disabled=true;
      status.textContent="Stopping…";
      return call("power_recover_stop");
    }
    if(pending||action==="run"&&(!source.value||!folder.value))return;
    pending=true;
    copying=action==="run";
    controls();
    status.textContent=action==="run"?"Recovering the selected file…":"";
    try {
      if(action==="source")await pick("power_pick",source);
      if(action==="folder")await pick("pick_folder",folder);
      if(action==="run") {
        const result=await call("power_recover",source.value,folder.value);
        status.textContent=result?.error||result?.message||"Could not recover the file.";
        if(!dialog.open)toast(status.textContent,7000);
      }
    } catch {
      status.textContent="The action could not be completed.";
    } finally {
      pending=copying=false;
      controls();
      if(dialog.open)button(action).focus();
    }
  });
  document.body.append(dialog);
  dialog.showModal();
}
$("#fx-power")?.addEventListener("click",()=>fxPower());
if ($("#fx-power")) {
  $("#fx-power").textContent = "Copy & backup";
  $("#fx-power").title = "Copy files, back up folders, recover versions or check file locks";
}
