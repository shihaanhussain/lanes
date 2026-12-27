/* Tidy your folders (Downloads tab). Uses app.js' helpers. */
const TD = { s: null, plan: null, skip: new Set(), open: new Set(), log: {}, busy: "", run: false };
const num = n => n.toLocaleString(), filesN = n => `${num(n)} file${n === 1 ? "" : "s"}`;
const TD_MODE = { off: "Lanes leaves new files alone.", suggest: "Lanes counts new files and moves them only when you say so.",
  auto: "Lanes tidies new files once they finish downloading, and waits while you play. Files already there stay until you tidy them." };
const loadTidy = pagePoll("downloads", 400, () => call("tidy_state"), s => {
  if (!s || !s.job) return false;
  TD.s = s; renderTidy();
  if (s.job.running) { TD.run = true; return true; }
  if (!TD.run) return;
  TD.run = false;
  const r = TD.s.job.result; if (!r) return;
  const left = r.left.reduce((n, x) => n + x[1], 0);
  toast(r.error || `${r.undo ? "Put back" : "Moved"} ${filesN(r.moved)}.${left ? ` ${num(left)} stayed: ${r.left.map(x => x[0].toLowerCase()).join(", ")}.` : ""}${r.stopped ? " Stopped." : ""}`, left || r.error ? 8000 : 4000);
});
function ruleSays(r) {
  const what = [r.types.map(t => TD.s.kinds.includes(t) ? t : `.${t}`).join(", ") || "any file", r.words && `named ${r.words}`, r.min_mb && `${r.min_mb} MB or more`, r.older && `here over ${r.older} days`].filter(Boolean).join(", ");
  return r.stay ? `${what}: leave where they are` : `${what} → ${[r.to, r.rename && `renamed ${r.rename}`].filter(Boolean).join(", ")}${r.cloud ? " (OneDrive uploads these)" : ""}`;
}
const tdGroups = () => { const g = new Map(); TD.plan.items.forEach(i => g.has(i.folder) ? g.get(i.folder).push(i) : g.set(i.folder, [i])); return [...g].sort((a, b) => b[1].length - a[1].length); };
const tdLeft = () => TD.plan.items.length - TD.skip.size;
function planHtml() {
  const p = TD.plan;
  if (TD.busy) return `<div class="dl-card muted">Looking…</div>`;
  if (!p) return "";
  if (p.error) return `<div class="dl-card dl-err">${esc(p.error)}</div>`;
  const stays = p.left.length ? `<details class="td-stay"><summary>${filesN(p.left.reduce((n, x) => n + x[1], 0))} would stay</summary>${p.left.map(x => `<div class="muted small">${esc(x[0])}: ${num(x[1])}</div>`).join("")}</details>` : "";
  if (!p.items.length) return `<div class="dl-card"><b>Nothing to tidy.</b>${stays}<div class="td-acts"><button class="btn sm" data-td="close">Close</button></div></div>`;
  return `<div class="dl-card"><b>Nothing has moved yet.</b> <span class="muted">Untick what should stay.</span>
    ${p.projects ? `<div class="td-warn">${p.projects === 1 ? "A video, design or music project is" : `${num(p.projects)} video, design or music projects are`} in this folder. If a project uses files from here, untick them, or it will ask where they went.</div>` : ""}
    <div class="td-list">${tdGroups().map(([f, list], k) => { const off = list.filter(i => TD.skip.has(i.i)).length;
      return `<div class="td-g"><input type="checkbox" data-td-g="${k}" ${off === list.length ? "" : "checked"} ${off && off < list.length ? "data-some" : ""} aria-label="${esc(f)}">
        <button class="td-name" data-td-open="${k}" aria-expanded="${TD.open.has(f)}">${icon("folder")}<span class="nm">${esc(f)}</span><span class="muted">${filesN(list.length)} · ${fmtB(list.reduce((n, i) => n + i.size, 0))}</span><span class="td-see">${TD.open.has(f) ? "Hide" : "Show"}</span></button></div>
        ${TD.open.has(f) ? `<div class="td-files">${list.map(i => `<label class="dl-item"><input type="checkbox" data-td-i="${i.i}" ${TD.skip.has(i.i) ? "" : "checked"}><span class="st-n" title="${esc(i.name)}">${esc(i.name)}${i.new === i.name ? "" : ` <span class="muted">→ ${esc(i.new)}</span>`}</span><span class="muted small">${fmtB(i.size)}</span></label>`).join("")}</div>` : ""}`; }).join("")}</div>
    ${stays}<div class="td-acts"><button class="btn ghost" data-td="close">Cancel</button><button class="btn primary" data-td="go" ${tdLeft() ? "" : "disabled"}>Move ${filesN(tdLeft())}</button></div></div>`;
}
function renderTidy() {
  const active = document.activeElement, ds = active?.dataset || {};
  const focus = ["tdOpen", "tdI", "tdG", "tdLook", "tdNew", "tdSkip", "tdOff", "tdUp", "tdEdit", "tdGone", "tdLog", "tdUndo"].find(k => k in ds);
  const focusVal = focus ? ds[focus] : "", focusI = ds.i ?? "";
  const s = TD.s, j = s.job, keep = $(".td-list")?.scrollTop;
  $("#td-roots").innerHTML = s.roots.map((r, k) => `<div class="tn-row"><div class="st-n"><b>${esc(r.name)}</b> <span class="muted small">${r.here ? `${r.loose === 1 ? "1 loose file" : `${num(r.loose)} loose files`}${r.new ? `, ${num(r.new)} new to tidy` : ""}` : "Not here right now"}</span><div class="muted small">${esc(r.path)}</div></div>
      ${r.new && r.here ? `<button class="btn sm ghost" data-td-skip="${k}">Leave the new ones</button><button class="btn sm" data-td-new="${k}">See the new ones</button>` : ""}
      <button class="btn sm" data-td-look="${k}" ${r.here && !j.running && !TD.busy ? "" : "disabled"}>See what would move</button>${k ? `<button class="btn sm ghost" data-td-off="${k}">Remove</button>` : ""}</div>`).join("");
  $("#td-plan").innerHTML = j.running ? `<div class="dl-card"><div class="td-run"><b>${j.undo ? "Putting files back" : "Moving files"}</b> <span class="muted">${num(j.at)} of ${num(j.total)}</span><span class="spacer"></span><button class="btn sm" data-td="stop">Stop</button></div><div class="st-track"><i style="width:${100 * j.at / (j.total || 1)}%"></i></div></div>` : planHtml();
  $$("#td-plan [data-some]").forEach(x => x.indeterminate = true);
  if (keep && $(".td-list")) $(".td-list").scrollTop = keep;
  seg($("#td-mode"), s.mode, async v => { const why = await call("tidy_mode", v); if (why) toast(why); loadTidy(); });
  $("#td-says").textContent = TD_MODE[s.mode];
  $("#td-rules").innerHTML = s.rules.map((r, k) => `<div class="tn-row"><div class="st-n"><b>${esc(r.name)}</b><div class="muted small">${esc(ruleSays(r))}</div></div>
      ${k ? `<button class="btn sm ghost" data-td-up="${esc(r.id)}">Move up</button>` : ""}<button class="btn sm ghost" data-td-edit="${esc(r.id)}">Edit</button><button class="btn sm ghost" data-td-gone="${esc(r.id)}">Remove</button></div>`).join("") || `<div class="muted small">No rules, so nothing moves.</div>`;
  $("#td-past").hidden = !s.log.length;
  $("#td-log").innerHTML = s.log.map(b => `<div class="tn-row"><div class="st-n">${filesN(b.count)} in ${esc(b.folder)}${b.auto ? ", automatically" : ""} <span class="muted small">${ago(b.t)}${b.left < b.count ? `, ${num(b.count - b.left)} put back` : ""}</span></div>
      <button class="btn sm ghost" data-td-log="${esc(b.id)}">${TD.log[b.id] ? "Hide" : "Show"}</button>${b.left ? `<button class="btn sm" data-td-undo="${esc(b.id)}" ${j.running ? "disabled" : ""}>Undo${b.left > 1 ? " all" : ""}</button>` : ""}</div>
      ${TD.log[b.id] ? `<div class="td-files">${TD.log[b.id].map(i => `<div class="dl-item"><span class="st-n">${esc(i.new)} <span class="muted">${i.back ? "put back" : `in ${esc(i.to)}`}</span></span>${i.back ? "" : `<button class="btn sm ghost" data-td-undo="${esc(b.id)}" data-i="${i.i}" ${j.running ? "disabled" : ""}>Undo</button>`}</div>`).join("")}</div>` : ""}`).join("");
  if (focus && (!active || !active.isConnected)) {
    $$("#td-card button, #td-card input").find(x => x.dataset[focus] === focusVal && (!focusI || x.dataset.i === focusI))?.focus({ preventScroll: true });
  }
}
async function tidyLook(k, fresh) {
  if (TD.busy) return;
  TD.busy = "look"; TD.plan = null; renderTidy();
  try { TD.plan = await call("tidy_plan", TD.s.roots[k].path, fresh); } finally {
    TD.busy = ""; TD.skip.clear(); TD.open.clear(); renderTidy();
  }
}
async function editRule(r) {
  let v = [r.name, (r.types || []).join(", "), r.words, r.min_mb || "", r.older || "", r.to, r.rename, r.stay];
  for (;;) {
    v = await modal({ title: r.id ? "Edit rule" : "New rule", ok: "Save", body: "A file has to fit every line you fill in. {year}, {month}, {day}, {name} and {ext} are filled in for each file.", fields: [
      { label: "Name", value: v[0], placeholder: "Invoices" },
      { label: "Kinds or endings", value: v[1], placeholder: "documents, pdf" },
      { label: "Words in the name", value: v[2], placeholder: "invoice, receipt" },
      { label: "At least this many MB", value: String(v[3]) }, { label: "Here for more than this many days", value: String(v[4]) },
      { label: "Move to", value: v[5], placeholder: "Invoices\\{year}", browse: () => call("pick_folder") },
      { label: "Rename to (the ending stays)", value: v[6], placeholder: "{year}-{month} {name}" },
      { label: "Leave these files where they are", type: "check", value: v[7] }] });
    if (!v) return;
    const why = await call("tidy_rule", { id: r.id || "", name: v[0], types: v[1], words: v[2], min_mb: v[3], older: v[4], to: v[5], rename: v[6], stay: v[7] });
    if (!why) break;
    toast(why, 5000);
  }
  TD.plan = null; loadTidy();
}
$("#td-card").addEventListener("change", e => {
  const d = e.target.dataset;
  if (d.tdI != null) e.target.checked ? TD.skip.delete(+d.tdI) : TD.skip.add(+d.tdI);
  else if (d.tdG != null) tdGroups()[+d.tdG][1].forEach(i => e.target.checked ? TD.skip.delete(i.i) : TD.skip.add(i.i));
  else return;
  renderTidy();
});
$("#td-card").addEventListener("click", e => {
  const b = e.target.closest("button"); if (!b) return;
  const d = b.dataset, tell = why => { if (why) toast(why, 5000); };
  if (d.tdLook != null) return tidyLook(+d.tdLook, false);
  if (d.tdNew != null) return tidyLook(+d.tdNew, true);
  if (d.tdOpen != null) { const f = tdGroups()[+d.tdOpen][0]; TD.open.has(f) ? TD.open.delete(f) : TD.open.add(f); return renderTidy(); }
  if (d.td === "close") { TD.plan = null; return renderTidy(); }
  if (d.tdEdit) return busy(b, () => editRule(TD.s.rules.find(r => r.id === d.tdEdit)));
  if (b.id === "td-new") return busy(b, () => editRule({}));
  if (d.tdLog) return busy(b, async () => { TD.log[d.tdLog] ? delete TD.log[d.tdLog] : TD.log[d.tdLog] = await call("tidy_batch", d.tdLog); renderTidy(); });
  busy(b, async () => {
    if (d.td === "go") { const why = await call("tidy_go", TD.plan.id, [...TD.skip]); tell(why); TD.run = !why; TD.plan = null; }
    else if (d.td === "stop") await call("tidy_stop");
    else if (d.tdUndo) { const why = await call("tidy_undo", d.tdUndo, d.i == null ? null : +d.i); tell(why); TD.run = !why; TD.log = {}; }
    else if (d.tdSkip != null) await call("tidy_dismiss", TD.s.roots[+d.tdSkip].path);
    else if (d.tdOff != null) await call("tidy_root", TD.s.roots[+d.tdOff].path, false);
    else if (b.id === "td-add") { const p = await call("pick_folder"); if (!p) return; tell(await call("tidy_root", p, true)); }
    else if (d.tdUp) { await call("tidy_rule_do", "up", d.tdUp); TD.plan = null; }
    else if (d.tdGone) { const r = TD.s.rules.find(x => x.id === d.tdGone); if (!(await modal({ title: `Remove the rule ${r.name}?`, body: "Files it already moved stay where they are.", ok: "Remove" }))) return; await call("tidy_rule_do", "remove", d.tdGone); TD.plan = null; }
    else if (b.id === "td-reset") { if (!(await modal({ title: "Go back to the six starting rules?", body: "Rules you added or changed are removed.", ok: "Go back" }))) return; await call("tidy_rule_do", "reset"); TD.plan = null; }
    else return;
    loadTidy();
  });
});
