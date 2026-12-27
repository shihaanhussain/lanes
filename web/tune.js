/* Performance check (PC tab). Uses app.js' helpers. */
const TN = { r: null, open: new Set(), all: false, busy: false, rev: 0, fresh: 0 };
const TN_GAIN = { big: ["Big gain", "ok"], some: ["Some gain", "ok"], small: ["Small gain", ""], none: ["Tidier, not faster", ""] };
const TN_OPEN = { "open:screen": "Open Display settings", "open:graphics": "Open Graphics settings", "open:startup": "Open Startup apps", "open:power": "Open Power settings", "go:clean": "Open Clean" };
function renderTune() {
  const active = document.activeElement, ds = active?.dataset || {};
  const keepId = active?.id === "tn-all" ? "tn-all" : "";
  const keepKey = !keepId && ["tnHow", "tnFix", "tnUndo", "tnAct"].find(k => k in ds);
  const keepVal = keepKey ? ds[keepKey] : "";
  const r = TN.r, todo = r.rows.filter(x => x.state === "do"), rest = r.rows.filter(x => x.state !== "do");
  $("#tn-sub").textContent = todo.length ? `${todo.length} thing${todo.length === 1 ? "" : "s"} to look at` : "Nothing is holding this PC back that Lanes can see";
  const dis = TN.busy ? "disabled" : "";
  const undo = x => r.undo.includes(x.id) ? `<button class="btn sm ghost" data-tn-undo="${esc(x.id)}" ${dis}>Undo</button>` : "";
  const body = todo.map(x => `<div class="tn-row"><div class="st-n"><b>${esc(x.title)}</b> <span class="muted small">${esc(x.now)}</span><div class="muted small">${esc(x.why)}</div>
      ${TN.open.has(x.id) ? `<ol class="tn-steps small">${x.steps.map(s => `<li>${esc(s)}</li>`).join("")}</ol>` : ""}</div>
      <span class="chip ${TN_GAIN[x.gain][1]}">${TN_GAIN[x.gain][0]}</span>${undo(x)}
      ${x.steps.length && !(x.act && x.steps.length === 1) ? `<button class="btn sm" data-tn-how="${esc(x.id)}">${TN.open.has(x.id) ? "Hide" : "Show how"}</button>` : ""}${x.act === "fix" ? `<button class="btn sm primary" data-tn-fix="${esc(x.id)}" ${dis}>Fix</button>` : x.act ? `<button class="btn sm" data-tn-act="${esc(x.act)}" ${x.steps.length ? `data-tip="${esc(x.steps[0])}"` : ""}>${TN_OPEN[x.act]}</button>` : ""}</div>`).join("");
  $("#tn-body").innerHTML = (r.partial ? `<div class="muted small">Windows didn't answer everything, so some checks are missing.</div>` : "") + body
    + `<button class="btn sm ghost tn-more" id="tn-all">${TN.all ? "Hide the rest" : "Show what's already right, and what Lanes leaves alone"}</button>`
    + (TN.all ? rest.map(x => `<div class="tn-row"><div class="st-n"><b>${esc(x.title)}</b>${x.why ? `<div class="muted small">${esc(x.why)}</div>` : ""}</div><span class="muted small">${esc(x.now)}</span>${undo(x)}</div>`).join("")
      + `<div class="wa-head">Left alone, and why</div>` + r.leave.map(([t, w]) => `<div class="tn-row"><div class="st-n"><b>${esc(t)}</b><div class="muted small">${esc(w)}</div></div></div>`).join("") : "")
    + `<div class="muted small pc-foot">Gains come from published tests on other PCs, and most games gain less than the best case. Measure your own before and after.</div>`;
  if (keepId) $("#tn-all")?.focus({ preventScroll: true });
  else if (keepKey) $$("#tn-body button").find(b => b.dataset[keepKey] === keepVal)?.focus({ preventScroll: true });
}
async function loadTune(fresh = false) {
  if (!fresh && TN.fresh) return;
  const mine = ++TN.rev, b = $("#tn-again"); b.disabled = true;
  if (fresh) TN.fresh = mine;
  try {
    const r = await call("tune_scan", fresh);
    if (mine !== TN.rev) return;
    TN.r = r; renderTune();
  } finally {
    if (TN.fresh === mine) TN.fresh = 0;
    if (mine === TN.rev) b.disabled = false;
  }
}
$("#tn-again").onclick = () => loadTune(true);
$("#tn-measure").onclick = () => goTab("smooth");
$("#tn-body").addEventListener("click", async e => {
  if (e.target.closest("#tn-all")) { TN.all = !TN.all; return renderTune(); }
  const d = e.target.closest("button")?.dataset; if (!d) return;
  if (d.tnHow) { TN.open.has(d.tnHow) ? TN.open.delete(d.tnHow) : TN.open.add(d.tnHow); return renderTune(); }
  if (d.tnAct) { const [how, to] = d.tnAct.split(":"); return how === "go" ? goTab(to) : call("tune_open", to); }
  const id = d.tnFix || d.tnUndo; if (!id || TN.busy) return;
  TN.busy = true; renderTune();
  let why; try { why = await call(d.tnFix ? "tune_fix" : "tune_undo", id); } catch { return; } finally { TN.busy = false; renderTune(); }
  toast(why || (d.tnFix ? "Done. You can undo it here." : "Put back as it was."), why ? 4200 : 2600);
  loadTune();
});
