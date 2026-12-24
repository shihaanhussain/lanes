/* Apps that came with Windows (PC tab). Uses app.js' helpers. */
const WA = { r: null, on: new Set(), busy: false };
const WA_CHIP = { safe: ["Safe to remove", "ok"], choice: ["Up to you", ""], keep: ["Keep", ""] };
function renderWinApps() {
  const r = WA.r, body = $("#wa-body");
  if (!r) return;
  const can = r.apps.filter(a => a.advice !== "keep");
  $("#wa-sub").textContent = r.apps.length ? `${r.apps.length} apps · ${can.filter(a => a.advice === "safe").length} safe to remove` : "";
  $("#wa-safe").hidden = !can.some(a => a.advice === "safe");
  body.innerHTML = (r.error ? `<div class="muted small">${esc(r.error)}</div>` : r.apps.map(a => `<label class="wa-row"><input type="checkbox" data-wa="${esc(a.id)}" ${a.advice === "keep" || WA.busy ? "disabled" : ""} ${WA.on.has(a.id) ? "checked" : ""}>
      <div class="st-n"><b>${esc(a.name)}</b><div class="muted small">${esc(a.what)}</div></div><span class="chip ${WA_CHIP[a.advice][1]}">${WA_CHIP[a.advice][0]}</span></label>`).join(""))
    + (r.removed.length ? `<div class="wa-head">Removed with Lanes</div>` + r.removed.map(x => `<div class="wa-row"><div class="st-n"><b>${esc(x.name)}</b><div class="muted small">${ago(x.t)}</div></div>
      <button class="btn sm ghost" data-wa-back="${esc(x.pfn)}" ${WA.busy ? "disabled" : ""}>Put back</button></div>`).join("") : "")
    + `<div class="muted small pc-foot">Removed for you only, not for other people on this PC. A big Windows update can bring some back.</div>`;
  const n = WA.on.size, bar = $("#wa-bar");
  bar.hidden = !n;
  bar.innerHTML = n ? `<b>${WA.busy ? `Removing ${n}…` : `${n} ticked`}</b><span class="spacer"></span><button class="btn sm ghost" data-wa-none ${WA.busy ? "disabled" : ""}>Clear</button><button class="btn sm danger" data-wa-go ${WA.busy ? "disabled" : ""}>Remove…</button>` : "";
}
async function loadWinApps() {
  WA.r = await call("win_apps");
  const have = new Set(WA.r.apps.map(a => a.id));
  WA.on.forEach(id => { if (!have.has(id)) WA.on.delete(id); });
  renderWinApps();
}
async function removeWinApps() {
  const list = WA.r.apps.filter(a => WA.on.has(a.id));
  if (!(await modal({ title: `Remove ${list.length} app${list.length === 1 ? "" : "s"}?`, ok: "Remove", danger: true,
    body: `${list.map(a => a.name).join(", ")}. What they saved on this PC, such as settings and notes, goes with them. You can put the apps back later, but not that.` }))) return;
  WA.busy = true; renderWinApps();
  let r; try { r = await call("win_apps_remove", list.map(a => a.id)); } finally { WA.busy = false; WA.on.clear(); }
  toast(r.failed.length ? `Windows couldn't remove ${r.failed.join(", ")}. Close them and try again.` : `${r.done.length} removed.`, r.failed.length ? 6000 : 2600);
  await loadWinApps(); loadInstalled();
}
$("#wa-card").addEventListener("change", e => { const id = e.target.dataset.wa; if (!id) return; e.target.checked ? WA.on.add(id) : WA.on.delete(id); renderWinApps(); });
$("#wa-card").addEventListener("click", async e => {
  if (e.target.closest("#wa-safe")) { WA.r?.apps.forEach(a => { if (a.advice === "safe") WA.on.add(a.id); }); return renderWinApps(); }
  if (e.target.closest("[data-wa-none]")) { WA.on.clear(); return renderWinApps(); }
  if (e.target.closest("[data-wa-go]")) return removeWinApps();
  const b = e.target.closest("[data-wa-back]");
  if (!b) return;
  WA.busy = true; renderWinApps();
  let how; try { how = await call("win_apps_restore", b.dataset.waBack); } finally { WA.busy = false; }
  toast(how === "back" ? "It's back." : how === "store" ? "Windows has no copy left, so its Store page is open. Choose Get there." : "Windows couldn't put it back. Find it in the Microsoft Store.", 5200);
  loadWinApps(); loadInstalled();
});
