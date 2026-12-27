/* Apps that came with Windows (PC tab). Uses app.js' helpers. */
const WA = { r: null, on: new Set(), busy: false, everyone: false, rev: 0 };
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
    + (r.programs?.length ? `<div class="wa-head">Programs that often come with a new PC</div>` + r.programs.map(a => `<div class="wa-row"><div class="st-n"><b>${esc(a.name)}</b><div class="muted small">${esc(a.what)}</div></div>
      <span class="chip ${WA_CHIP[a.advice][1]}">${WA_CHIP[a.advice][0]}</span><button class="btn sm ghost" data-wa-un="${esc(a.id)}" ${WA.busy ? "disabled" : ""}>Uninstall</button></div>`).join("") : "")
    + `<div class="muted small pc-foot">${r.admin ? "Removing for everyone also stops an app from coming with new accounts." : "Apps are removed for you only. To remove them for everyone on this PC, turn on Admin tweaks in Settings."} A big Windows update can bring some back.</div>`;
  renderWinBar();
}
function renderWinBar() {
  const n = WA.on.size, bar = $("#wa-bar");
  bar.hidden = !n;
  bar.innerHTML = n ? `<b>${WA.busy ? `Removing ${n}…` : `${n} ticked`}</b><span class="spacer"></span>${WA.r.admin ? `<label class="fd-opt small"><input type="checkbox" id="wa-everyone" ${WA.everyone ? "checked" : ""} ${WA.busy ? "disabled" : ""}>For everyone on this PC</label>` : ""}<button class="btn sm ghost" data-wa-none ${WA.busy ? "disabled" : ""}>Clear</button><button class="btn sm danger" data-wa-go ${WA.busy ? "disabled" : ""}>Remove…</button>` : "";
}
async function loadWinApps() {
  const mine = ++WA.rev, r = await call("win_apps");
  if (mine !== WA.rev || !r || !Array.isArray(r.apps)) return;
  WA.r = r;
  const have = new Set(WA.r.apps.map(a => a.id));
  WA.on.forEach(id => { if (!have.has(id)) WA.on.delete(id); });
  renderWinApps();
}
async function removeWinApps() {
  if (WA.busy) return;
  const all = !!(WA.r.admin && WA.everyone);
  const list = WA.r.apps.filter(a => WA.on.has(a.id));
  WA.busy = true; renderWinBar();
  let r;
  try {
    if (!await modal({ title: `Remove ${list.length} app${list.length === 1 ? "" : "s"}${all ? " for everyone on this PC" : ""}?`, ok: "Remove", danger: true,
      body: `${list.map(a => a.name).join(", ")}. What they saved on this PC, such as settings and notes, goes with them. ${all ? "Windows' own copy goes too, so putting an app back means getting it from the Microsoft Store." : "You can put the apps back later, but not that."}` })) return;
    renderWinApps();
    r = await call("win_apps_remove", list.map(a => a.id), all);
    WA.on.clear();
  } catch { return; } finally { WA.busy = false; renderWinApps(); }
  toast(r.error ? r.error : r.failed.length ? `Windows couldn't remove ${r.failed.join(", ")}. Close them and try again.` : `${r.done.length} removed.`, r.error || r.failed.length ? 6000 : 2600);
  await loadWinApps(); loadInstalled();
}
$("#wa-card").addEventListener("change", e => { if (e.target.id === "wa-everyone") { WA.everyone = e.target.checked; return; } const id = e.target.dataset.wa; if (!id) return; e.target.checked ? WA.on.add(id) : WA.on.delete(id); renderWinBar(); });
$("#wa-card").addEventListener("click", async e => {
  if (e.target.closest("#wa-safe")) { WA.r?.apps.forEach(a => { if (a.advice === "safe") WA.on.add(a.id); }); return renderWinApps(); }
  if (e.target.closest("[data-wa-none]")) { WA.on.clear(); return renderWinApps(); }
  if (e.target.closest("[data-wa-go]")) return removeWinApps();
  const un = e.target.closest("[data-wa-un]");
  if (un) return busy(un, () => confirmUninstall(un.dataset.waUn, WA.r.programs.find(a => a.id === un.dataset.waUn)?.name));
  const b = e.target.closest("[data-wa-back]");
  if (!b || WA.busy) return;
  WA.busy = true; renderWinApps();
  let how; try { how = await call("win_apps_restore", b.dataset.waBack); } catch { return; } finally { WA.busy = false; renderWinApps(); }
  toast(how === "back" ? "It's back." : how === "store" ? "Windows has no copy left, so its Store page is open. Choose Get there." : "Windows couldn't put it back. Find it in the Microsoft Store.", 5200);
  loadWinApps(); loadInstalled();
});
