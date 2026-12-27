/* Apps: groups on the left, apps in the middle, one app's details on the right. Nothing is installed, updated or removed
   before its review has been read and confirmed: apps_plan makes the review, apps_run takes the same one back. */
const AP = { items: null, good: [], loading: false, err: "", at: 0, place: "updates", sel: "", q: "", found: null, info: {}, ico: {}, plan: null, checking: "", job: null, had: null, started: false, stale: false };
const AP_DO = { update: ["Update", "Updating", "Updated", "updated"], install: ["Install", "Installing", "Installed", "installed"], remove: ["Uninstall", "Uninstalling", "Removed", "uninstalled"] };
const AP_ASK = { yes: "Windows will ask", no: "No permission needed", unknown: "Windows may ask" };
const AP_END = { skipped: "Left alone", cancelled: "Stopped", restart_needed: "Restart to finish", restarting: "Restart to finish", already_installed: "You have it", checking: "Checking…" };
const apKey = a => a.id || "local:" + a.name, apMine = id => (AP.items || []).find(a => a.id && a.id.toLowerCase() === String(id).toLowerCase());
const apDue = a => a.available && !a.held && !a.skipped, apCount = n => n === 1 ? "1 app" : `${n} apps`;
const apLogo = a => { const u = AP.ico[a?.ico]; return `<span class="ap-ic${u ? " real" : ""}" ${u ? `style="background-image:url('${esc(u)}')"` : ""}>${u ? "" : icon("cube")}</span>`; };

function apRows() {
  const all = AP.items || [], q = AP.q.trim().toLowerCase();
  if (!q) return AP.place === "updates" ? all.filter(apDue) : AP.place === "mine" ? all : AP.good.filter(a => a.group === AP.place).map(a => ({ ...a, ...apMine(a.id), line: a.line }));
  const mine = all.filter(a => (a.name + " " + a.maker).toLowerCase().includes(q));
  return [...mine, ...(AP.found || []).filter(a => !apMine(a.id))];
}
function apNote(a) {
  if (a.group) return a.source ? "You have it" : a.line;
  if (!a.id || a.version === undefined) return a.version || "";
  if (!apMine(a.id)) return `New, ${a.version}`;
  return a.held ? `Staying on ${a.version}` : a.skipped ? `${a.version}, skipping ${a.available}` : a.available ? `${a.version} to ${a.available}` : a.version;
}
function apSide() {
  const n = (AP.items || []).filter(apDue).length, on = AP.q ? "" : AP.place;
  const b = (id, name, count) => `<button data-place="${esc(id)}" ${on === id ? 'class="on" aria-current="true"' : ""}>${esc(name)}${count === undefined ? "" : `<span>${count}</span>`}</button>`;
  setVal($("#ap-side"), b("updates", "Updates", AP.items ? n : "") + b("mine", "Your apps", AP.items ? AP.items.length : "")
    + `<h3>Good free apps</h3>` + [...new Set(AP.good.map(a => a.group))].map(g => b(g, g)).join("")
    + `<h3>New PC</h3><button data-do="save">Save my apps</button><button data-do="open">Open a list</button>`);
}
function apList() {
  const rows = apRows(), q = AP.q.trim(), had = $("#ap-list").contains(document.activeElement), needs = !(!q && AP.good.some(a => a.group === AP.place));
  if (!rows.some(a => apKey(a) === AP.sel)) AP.sel = rows.length ? apKey(rows[0]) : "";
  const head = q ? "Results" : AP.place === "updates" ? (AP.items ? (rows.length === 1 ? "1 update" : `${rows.length} updates`) : "Updates") : AP.place === "mine" ? "Your apps" : AP.place;
  let say = "";
  if (needs && AP.loading && !AP.items) say = "Looking at your apps…";
  else if (needs && AP.err && !AP.items) say = esc(AP.err);
  else if (q && AP.found === null) say = q.length > 1 ? "Looking for new apps…" : "";
  else if (q && AP.found.error) say = esc(AP.found.error);
  else if (!rows.length) say = q ? "Nothing found." : AP.place === "updates" ? "Everything is up to date." : "No apps found.";
  const foot = q || !needs ? "" : AP.loading ? (AP.items ? "Checking for updates…" : "") : `${AP.items && AP.err ? esc(AP.err) + " " : ""}<button class="link" data-do="again">Check again</button>`;
  setVal($("#ap-list"), `<div class="ap-h"><h2>${esc(head)}</h2>${!q && AP.place === "updates" && rows.length > 1 ? `<button class="btn sm ghost ap-all" data-do="all">Update all</button>` : ""}</div>`
    + rows.map(a => `<button class="ap-r" data-app="${esc(apKey(a))}" ${apKey(a) === AP.sel ? 'aria-current="true"' : ""}>${apLogo(a)}<span class="n"><b>${esc(a.name)}</b><small>${esc(apNote(a))}</small></span></button>`).join("")
    + (say ? `<p class="ap-say">${say}</p>` : "") + (foot ? `<p class="ap-foot">${foot}</p>` : "")
    + (!q && AP.place === "mine" && rows.length ? `<p class="ap-foot">Microsoft Store apps aren't listed here. The Store updates them.</p>` : ""));
  if (had && !$("#ap-list").contains(document.activeElement)) $("#ap-list [aria-current]")?.focus({ preventScroll: true });
}
function apView() {
  const a = apRows().find(x => apKey(x) === AP.sel);
  if (!a) return setVal($("#ap-view"), "");
  const mine = a.id ? apMine(a.id) : a, i = AP.info[a.id] || {}, good = AP.good.find(g => g.id === a.id), due = mine && mine.available;
  const facts = [["You have", mine?.version], [mine ? "New" : "Version", mine ? mine.available : i.version || a.version], ["Maker", i.maker || a.maker], ["Comes from", a.id ? "winget" : ""],
    ["Licence", i.licence], ["Permission", i.ok && (due || !mine) ? AP_ASK[i.admin] : ""]].filter(f => f[1]);
  const acts = !mine ? `<button class="btn primary" data-ap="install">Install</button>` : (due ? `<button class="btn primary" data-ap="update" ${mine.held || mine.skipped ? "disabled" : ""}>Update</button>` : "")
    + (mine.id || mine.key ? `<button class="btn ${due ? "ghost" : ""}" data-ap="remove">Uninstall</button>` : "");
  const more = !mine?.id ? "" : (due && !mine.held ? `<button class="btn sm ghost" data-ap="skip">${mine.skipped ? `Don't skip ${esc(mine.available)}` : `Skip ${esc(mine.available)}`}</button>` : "")
    + `<button class="btn sm ghost" data-ap="hold">${mine.held ? "Allow updates" : `Stay on ${esc(mine.version || "this version")}`}</button>`;
  const el = $("#ap-view"), had = el.contains(document.activeElement) ? document.activeElement.dataset.ap : "";
  setVal(el, `${apLogo(a)}<h2>${esc(a.name)}</h2>${good ? `<p>${esc(good.line)}</p>` : ""}<div class="ap-acts">${acts}</div>
    <dl>${facts.map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join("")}</dl>${more ? `<div class="ap-acts less">${more}</div>` : ""}${i.ok === false ? `<p>${esc(i.error)}</p>` : ""}${mine && !a.id ? "<p>Windows' app installer doesn't know this one, so it updates itself or through its maker.</p>" : ""}`);
  if (had && !el.contains(document.activeElement)) $$("[data-ap]", el).find(b => b.dataset.ap === had)?.focus({ preventScroll: true });
}
let apInfoT = 0;
function apInfo() {  // asked once the choice has settled: each question starts winget
  clearTimeout(apInfoT);
  const id = AP.sel;
  if (!id || id.startsWith("local:") || AP.info[id]?.ok) return;
  apInfoT = setTimeout(async () => { const r = await call("apps_details", id); AP.info[id] = r; if (AP.sel === id) apView(); }, 350);
}
async function apIcons() {
  const need = [...new Set((AP.items || []).map(a => a.ico).filter(i => i && !(i in AP.ico)))];
  if (!need.length) return;
  need.forEach(i => { AP.ico[i] = ""; });
  Object.assign(AP.ico, await call("app_icons", need) || {});
  apDraw();
}
function apWork() {
  const p = AP.plan, j = AP.job, live = j?.running && j.what !== "plan" && j.what !== "pin", act = p?.action || j?.what, [verb, doing, , past] = AP_DO[act] || AP_DO.update;
  const ready = p ? p.items.filter(i => !i.reason).length : 0;
  let title, text, rows = "", foot;
  if (AP.checking) {
    title = "Checking first"; text = j?.what === "plan" && j.running && j.total > 1 ? `${j.done} of ${j.total} apps checked.` : "Reading the maker, version and source.";
    foot = `<button class="btn" data-do="stop">Cancel</button>`;
  } else if (j && AP.started) {
    const bad = (j.results || []).filter(r => !r.ok && !["cancelled", "restart_needed", "restarting"].includes(r.state)).length, did = (j.results || []).filter(r => r.ok && r.state !== "skipped").length;
    title = live ? doing : bad ? "Finished, with problems" : "Finished";
    text = live ? `${j.done} of ${j.total} done. You can leave this page.` : `${did || !bad ? `${did === 1 ? "1 app is" : `${did} apps are`} ${past}.` : ""}${bad ? ` ${bad === 1 ? "1 app needs" : `${bad} apps need`} a look.` : ""}`.trim();
    rows = p ? p.items.map((i, n) => {
      const r = j.results[n], now = live && !r && n === j.done;
      const s = r ? (AP_END[r.state] || (r.ok ? AP_DO[act][2] : r.state === "unverified" ? "Can't tell if it worked" : "Didn't work")) : now ? "Working…" : live ? "Waiting" : "Stopped";
      return apLine(i, act, s, r && !r.ok && r.error && r.state !== "cancelled" ? r.error : "");
    }).join("") : live ? `<p class="ap-say">${esc(j.name)}</p>` : "";
    foot = live ? `<button class="btn" data-do="stop" ${j.stop ? "disabled" : ""}>${j.stop ? "Stopping after this one" : j.total > 1 ? "Stop after this one" : "Stop"}</button>` : `<button class="btn primary" data-do="done">Done</button>`;
    if (live && j.total === 1) foot = "";
  } else {
    title = p.items.length === 1 ? `${verb} ${p.items[0].name}` : `${verb} ${apCount(p.items.length)}`;
    text = act === "remove" ? "Its own uninstaller does the work and may ask its own questions." : `Check ${p.items.length === 1 ? "the maker" : "the makers"} before you start.${ready > 1 ? ` If you stop, the app being ${past} finishes first.` : ""}`;
    rows = p.items.map(i => apLine(i, act, i.reason || AP_ASK[i.admin] || "", "")).join("") + p.rejected.map(r => `<div class="ap-w out"><span class="ap-ic">${icon("cube")}</span><div><b>${esc(r.id || "Unknown app")}</b><small>Left out</small></div><span></span><span class="q">${esc(r.reason)}</span></div>`).join("");
    foot = (ready ? `<button class="btn primary${act === "remove" ? " danger" : ""}" data-do="go">${verb}${ready > 1 ? ` ${apCount(ready)}` : ""}</button>` : "") + `<button class="btn ghost" data-do="back">Back</button><span class="spacer"></span><small>From winget, Windows' app installer</small>`;
  }
  if (tab === "apps") $("#place-title").textContent = title;
  const el = $("#ap-work"), had = el.contains(document.activeElement) ? document.activeElement.dataset.do : "";
  setVal(el, `<p role="status">${esc(text)}</p>${rows}<div class="ap-go">${foot}</div>`);
  if (had && !el.contains(document.activeElement)) $$("[data-do]", el).find(b => b.dataset.do === had)?.focus({ preventScroll: true });
}
function apLine(i, act, state, error) {
  const m = AP.had?.[i.id], have = m?.version;
  return `<div class="ap-w">${apLogo(m)}<div><b>${esc(i.name)}</b><small>${esc(i.maker)}</small></div><span class="v">${esc(act === "update" && have && have !== i.version ? `${have} to ${i.version}` : i.version)}</span><span class="q">${esc(state)}</span>${error ? `<small class="e">${esc(error)}</small>` : ""}</div>`;
}
function apDraw() {
  const work = !!(AP.checking || AP.plan || AP.started);
  $("#ap-body").hidden = work; $("#ap-work").hidden = !work;
  if (work) return apWork();
  if (tab === "apps") $("#place-title").textContent = "Apps";
  $("#ap-work").dataset.v = "";
  apSide(); apList(); apView(); apInfo();
}
async function apLoad(fresh) {
  if (AP.loading) return;
  AP.loading = true; AP.err = ""; apDraw();
  try {
    const r = await call("apps_list", !!fresh);
    if (r?.ok) { AP.items = r.items.sort((a, b) => a.name.localeCompare(b.name)); AP.at = Date.now() - r.age * 1000; AP.stale = false; } else AP.err = r?.error || "Lanes couldn't read your apps.";
  } catch { AP.err = "Lanes couldn't read your apps."; } finally { AP.loading = false; }
  apDraw(); apIcons();
}
const apPoll = pagePoll("apps", 700, () => call("apps_job"), j => {
  if (!j) return !!AP.checking;
  const was = AP.job; AP.job = j;
  const live = j.running && AP_DO[j.what];
  if (live && !AP.started && !AP.checking) AP.started = true;  // the page was opened again while it works
  if (AP.checking || AP.started) apWork(), $("#ap-body").hidden = true, $("#ap-work").hidden = false;
  if (was?.running && !j.running && AP.started) apLoad(true);
  return j.running || !!AP.checking;
});
async function loadApps() {
  if (!AP.items || AP.stale || Date.now() - AP.at > 15 * 60000) apLoad(!!AP.items); else apDraw();
  apPoll();
  if (!AP.good.length) { AP.good = (await call("apps_good")) || []; apDraw(); }
}
async function apReview(what, ask) {
  if (AP.checking || AP.started) return;
  AP.checking = what; apDraw();
  const going = ask(); apPoll();
  let p = null;
  try { p = await going; } catch {} finally { AP.checking = ""; }
  if (p?.ok) { AP.had = Object.fromEntries(p.items.map(i => { const m = apMine(i.id); return [i.id, m && { version: m.version, ico: m.ico }]; })); AP.plan = p; }
  else if (p?.error && p.error !== "Review stopped.") toast(p.error, 7000);
  apDraw(); $("#ap-work [data-do=go], #ap-list [aria-current]")?.focus({ preventScroll: true });
}
const apAsk = (action, ids) => apReview(action, () => call("apps_plan", action, ids));
const apDo = {
  all: () => apAsk("update", AP.items.filter(apDue).map(a => a.id)),
  again: () => apLoad(true),
  back: () => { AP.plan = null; apDraw(); },
  done: () => { AP.plan = null; AP.started = false; AP.found = null; apDraw(); if (AP.q) apSearch(); },
  stop: () => call("apps_stop").then(apPoll),
  async go() {
    const r = await call("apps_run", AP.plan);
    if (!r.ok) return toast(r.error, 6000);
    AP.started = true; AP.job = { running: true, what: AP.plan.action, done: 0, total: AP.plan.items.length, results: [] };
    apDraw(); apPoll();
  },
  async save() { const r = await call("apps_save"); if (r) toast(r.ok ? `Saved ${apCount(r.count)}. Open the list on your new PC.` : r.error, 5000); },
  open: () => apReview("install", () => call("apps_open")),
};
let apFindT = 0, apFindN = 0;
function apSearch() {
  const q = AP.q.trim(), n = ++apFindN;
  AP.found = null; clearTimeout(apFindT); apDraw();
  if (q.length < 2) return;
  apFindT = setTimeout(async () => {
    let r; try { r = await call("apps_search", q); } catch { r = { ok: false, error: "The search didn't work." }; }
    if (n !== apFindN) return;
    AP.found = r?.ok ? r.items.slice(0, 40) : Object.assign([], { error: r?.error || "The search didn't work." }); apDraw();
  }, 600);
}
$("#ap-q").addEventListener("input", e => { AP.q = e.target.value; AP.sel = ""; apSearch(); });
$("#ap-q").addEventListener("keydown", e => { if (e.key === "ArrowDown") { e.preventDefault(); $("#ap-list .ap-r")?.focus(); } else if (e.key === "Escape" && AP.q) { e.stopPropagation(); e.target.value = AP.q = ""; apSearch(); } });
$("#v-apps").addEventListener("click", async e => {
  const b = e.target.closest("button"); if (!b) return;
  const d = b.dataset;
  if (d.do) return busy(b, async () => apDo[d.do]());
  if (d.place) { AP.place = d.place; AP.q = $("#ap-q").value = ""; AP.sel = ""; apSearch(); $("#ap-list").scrollTop = 0; return $(`#ap-side [data-place="${CSS.escape(d.place)}"]`)?.focus({ preventScroll: true }); }
  if (d.app) { AP.sel = d.app; return apDraw(); }
  if (!d.ap) return;
  const a = apRows().find(x => apKey(x) === AP.sel), m = a && (a.id ? apMine(a.id) : a); if (!a) return;
  if (d.ap === "remove" && !a.id) { AP.stale = true; return confirmUninstall(m.key, m.name); }
  if (d.ap === "hold" || d.ap === "skip") return busy(b, async () => {
    const on = d.ap === "hold" ? !m.held : !m.skipped, r = await (d.ap === "hold" ? call("apps_hold", m.id, on) : call("apps_skip", m.id, on ? m.available : ""));
    if (!r.ok) return toast(r.error, 5000);
    m[d.ap === "hold" ? "held" : "skipped"] = on; apDraw();
  });
  apAsk(d.ap, [a.id]);
});
$("#ap-list").addEventListener("keydown", e => {
  if (!["ArrowDown", "ArrowUp"].includes(e.key)) return;
  const all = $$(".ap-r", $("#ap-list")), i = all.indexOf(document.activeElement); if (i < 0) return;
  e.preventDefault(); const to = all[i + (e.key === "ArrowDown" ? 1 : -1)];
  if (!to) return e.key === "ArrowUp" ? $("#ap-q").focus() : 0;
  AP.sel = to.dataset.app; to.focus(); apDraw(); $("#ap-list [aria-current]")?.scrollIntoView({ block: "nearest" });
});
addEventListener("focus", () => { if (tab === "apps" && AP.stale && !AP.started) apLoad(true); });  // its own uninstaller may have finished
