// Lanes front end. Polls api.state() once a second; buttons call the other Api methods in lanes_app.pyw.
// Motion has a job only: tab content enters, the segmented thumb slides, sparklines and the curve morph,
// new rows flash once. Numbers are final on arrival (no count-up). Reduced motion turns it all off (style.css).
"use strict";
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const icon = id => `<svg class="i"><use href="#${esc(id)}"/></svg>`;
let api = null, S = null, picked = null, tab = "overview";
let syncHomeRadios;
const HIST = { cpu: [], gpu: [], ram: [], fps: [] }, HMAX = 60;

// Supply one-use proof of a top-document click when WebView2 omits its main-frame flag.
if (window === window.top && window.chrome?.webview) {
  let click;
  const frames = "iframe, frame, object, embed, fencedframe";
  const editable = el => el && !el.closest(frames) &&
    (el.isContentEditable || el.matches("textarea:read-write, input:read-write"));
  document.addEventListener("pointerdown", () => { click = undefined; }, true);
  window.addEventListener("blur", () => { click = undefined; });
  window.addEventListener("contextmenu", event => {
    click = undefined;
    if (!event.isTrusted || event.defaultPrevented) return;
    const {clientX: x, clientY: y} = event;
    const element = document.elementFromPoint(x, y);
    if (editable(element) && event.composedPath().includes(element)) {
      click = {x, y, element, scale: devicePixelRatio, at: performance.now()};
    }
  });
  window.lanesConfirmEditMenu = (url, x, y) => {
    const hit = click;
    click = undefined;
    return !!hit && editable(hit.element) && location.href.split("#", 1)[0] === url &&
      performance.now() - hit.at < 500 &&
      Math.abs(hit.x * hit.scale - x) <= 2 && Math.abs(hit.y * hit.scale - y) <= 2 &&
      document.elementFromPoint(hit.x, hit.y) === hit.element &&
      document.elementFromPoint(x / hit.scale, y / hit.scale) === hit.element &&
      !document.activeElement?.matches(frames);
  };
}

// ---------- small UI helpers ----------
// Only the latest read can paint or schedule a follow-up. Resume unfinished work on return.
const pagePolls = new Set();
const userDrafts = new Set();
const calendarInput = el => el.tagName === "INPUT" && ["time", "date", "datetime-local"].includes(el.type);
let busyActions = 0;
document.addEventListener("input", e => {
  const el = e.target;
  if (!e.isTrusted || el.id==="kit-search" || el.closest?.("#lf-root")) return;
  if (calendarInput(el)) {
    // defaultValue is the last committed value, including after an automatic save.
    if (el.readOnly || el.matches(":disabled")) return;
  } else if (!el.matches('textarea,input:not([type]),input:is([type=text],[type=url],[type=search],[type=number],[type=email],[type=password]),[contenteditable]')) return;
  userDrafts.add(el);
}, true);
window.lanesCanRest = () => {
  for (const el of userDrafts) {
    if (el.isConnected && (el.value ?? el.textContent) &&
        (!calendarInput(el) || el.value !== el.defaultValue)) return false;
    userDrafts.delete(el);
  }
  if (window.lanesKitBusy || window.lanesMacroDraft || window.lanesWriteBusy ||
      window.lanesCompareBusy || window.lanesPdfCompareBusy || window.lanesPDFBusy) return false;
  if (busyActions || document.querySelector("dialog[open],.modal-bg,[aria-modal=true]:not([hidden])")) return false;
  const pending = window.pywebview?._returnValuesCallbacks;
  return !!api && !!pending && !Object.values(pending).some(group => Object.keys(group).length);
};
function pagePoll(view, delay, read, paint, retry = false) {
  let timer, revision = 0, pending = false;
  const active = () => tab === view && !document.hidden;
  const stop = () => { clearTimeout(timer); ++revision; };
  async function refresh() {
    stop();
    pending = true;
    if (!active()) return;
    const mine = revision;
    let value;
    try { value = await read(); } catch {
      if (retry && mine === revision && active()) timer = setTimeout(refresh, Math.max(delay, 5000));
      return;  // call already showed the error
    }
    if (mine !== revision || !active()) return;
    pending = !!paint(value);
    if (pending) timer = setTimeout(refresh, delay);
    return value;
  }
  pagePolls.add(Object.assign(() => { if (!active()) stop(); else if (pending) refresh(); }, { view }));
  refresh.stop = () => { pending = false; stop(); };
  return refresh;
}
document.addEventListener("visibilitychange", () => pagePolls.forEach(update => update()));

function toast(msg, ms = 3200) {
  const t = document.createElement("div");
  t.className = "toast"; t.textContent = msg;
  $("#toasts").append(t);
  setTimeout(() => { t.classList.add("out"); setTimeout(() => t.remove(), 260); }, ms);
}
// The custom dialogs can nest (for instance a confirmation over Memory).
function mountModal(bg, cancel, initial) {
  const previous = document.activeElement, behind = $$(".modal-bg").at(-1) || $(".app");
  const dialog = $('[role="dialog"]', bg) || bg;
  dialog.setAttribute("role", "dialog");
  dialog.setAttribute("aria-modal", "true");
  if (!dialog.hasAttribute("aria-label")) dialog.setAttribute("aria-label", $("h3", bg)?.textContent || $("input", bg)?.placeholder || "Mark up");
  let host = null;
  if ($$("dialog[open]").length) {
    host = document.createElement("dialog");
    host.className = "modal-top";
    host.append(bg);
    host.addEventListener("cancel", e => { e.preventDefault(); cancel?.(); });
    document.body.append(host);
    host.showModal();
  } else {
    behind.inert = true;
    document.body.append(bg);
  }
  (initial || $("[data-x], [data-next]", bg) || bg).focus({ preventScroll: true });
  bg.addEventListener("keydown", e => {
    if (e.key === "Escape" && cancel) { e.preventDefault(); e.stopPropagation(); cancel(); }
    if (e.key !== "Tab") return;
    const items = $$("button, input, select, textarea, summary, a[href], [tabindex]", bg).filter(x => x.tabIndex >= 0 && !x.disabled && x.getClientRects().length);
    const i = items.indexOf(document.activeElement);
    if (i < 0 || (e.shiftKey ? i === 0 : i === items.length - 1)) {
      e.preventDefault(); (e.shiftKey ? items.at(-1) : items[0])?.focus();
    }
  });
  return () => {
    if (host) {
      if (!host.isConnected) return;
      if (host.open) host.close();
      host.remove();
    } else {
      if (!bg.isConnected) return;
      bg.remove();
      behind.inert = false;
    }
    previous?.focus?.({ preventScroll: true });
  };
}
function modal({ title, body = "", fields = [], ok = "OK", cancel = "Cancel", danger = false }) {
  return new Promise(res => {
    const bg = document.createElement("div");
    bg.className = "modal-bg";
    bg.innerHTML = `<div class="modal" role="dialog" aria-label="${esc(title)}"><h3>${esc(title)}</h3>${body ? `<p>${esc(body)}</p>` : ""}
      ${fields.map((f, i) => `<label class="lbl" style="margin-bottom:10px">${esc(f.label)}
        ${f.type === "check" ? `<span style="display:flex;gap:8px;align-items:center;color:var(--ink)"><span class="switch"><input type="checkbox" data-f="${i}" aria-label="${esc([f.label, f.hint].filter(Boolean).join(" "))}" ${f.value ? "checked" : ""}><span></span></span>${esc(f.hint || "")}</span>`
        : f.type === "select" ? `<select class="field" data-f="${i}"></select>`
        : f.type === "textarea" ? `<textarea class="field" data-f="${i}" rows="4" spellcheck="false" autocapitalize="off" autocomplete="off"></textarea>`
        : `<span style="display:flex;gap:6px"><input class="field" data-f="${i}" value="${esc(f.value || "")}" placeholder="${esc(f.placeholder || "")}">
           ${f.browse ? `<button class="btn sm" data-browse="${i}">Browse…</button>` : ""}</span>`}</label>`).join("")}
      <div class="acts">${cancel ? `<button class="btn ghost" data-x>${esc(cancel)}</button>` : ""}
        <button class="btn ${danger ? "danger" : "primary"}" data-ok>${esc(ok)}</button></div></div>`;
    fields.forEach((field, i) => {
      if (field.type === "select") {
        $(`[data-f="${i}"]`, bg).replaceChildren(...field.options.map(value => new Option(value, value)));
      }
      if (Number.isInteger(field.maxLength)) $(`[data-f="${i}"]`, bg).maxLength = field.maxLength;
    });
    const close = v => { unmount(); res(v); };
    const vals = () => fields.map((f, i) => { const el = $(`[data-f="${i}"]`, bg); return f.type === "check" ? el.checked : el.value; });
    // Enter confirms only from a text box. On a button the browser presses that button, so Enter on Cancel cancels.
    bg.addEventListener("keydown", e => {
      if (e.key === "Enter" && !danger && !e.isComposing && e.target.matches("input.field")) { e.preventDefault(); close(vals()); }
    });
    bg.addEventListener("click", async e => {
      if (e.target === bg || e.target.closest("[data-x]")) close(null);
      else if (e.target.closest("[data-ok]")) close(vals());
      const b = e.target.closest("[data-browse]");
      if (b) { const v = await fields[+b.dataset.browse].browse(); if (v) $(`[data-f="${b.dataset.browse}"]`, bg).value = v; }
    });
    // A stray Enter or Space must not confirm a destructive action.
    const initial = (danger && $("[data-x]", bg)) || $("input.field, select.field, textarea.field", bg) || $("[data-ok]", bg);
    const unmount = mountModal(bg, () => close(null), initial);
  });
}
function seg(el, value, onPick) {
  const thumb = $(".thumb", el) || el.insertAdjacentElement("afterbegin", Object.assign(document.createElement("span"), { className: "thumb" }));
  const place = () => {
    const on = $$("button", el).find(b => b.dataset.v === el.dataset.value);
    $$("button", el).forEach(b => { b.classList.toggle("on", b === on); b.setAttribute("aria-pressed", b === on); });
    thumb.style.opacity = on ? 1 : 0;
    if (on) { thumb.style.left = on.offsetLeft + "px"; thumb.style.width = on.offsetWidth + "px"; }
  };
  el.dataset.value = value;
  if (!el.dataset.wired) {
    el.dataset.wired = 1;
    el.addEventListener("click", e => { const b = e.target.closest("button"); if (b) { el.dataset.value = b.dataset.v; place(); onPick(b.dataset.v); } });
    new ResizeObserver(place).observe(el);
  }
  place();
}
// a file or link dropped on the window must not open in it
["dragover", "drop"].forEach(t => window.addEventListener(t, e => e.preventDefault()));
const setVal = (el, v) => { if (el.dataset.v !== v) { el.dataset.v = v; el.innerHTML = v; } };
const call = async (fn, ...a) => { try { return await api[fn](...a); } catch (e) { toast(`Something went wrong: ${e.message || e}`); throw e; } };
const busy = async (btn, work) => {
  if (btn.disabled) return;
  const focused = document.activeElement === btn;
  btn.disabled = true;
  busyActions++;
  try { return await work(); } finally {
    busyActions--;
    btn.disabled = false;
    if (focused && document.activeElement === document.body) btn.focus({ preventScroll: true });
  }
};

// ---------- sparklines ----------
const push = (k, v) => { HIST[k].push(v ?? 0); if (HIST[k].length > HMAX) HIST[k].shift(); };

// ---------- render ----------
function renderHeader() {
  const version = S.version ? "v"+S.version : "";
  if ($("#header-version").textContent !== version) $("#header-version").textContent = version;
  const p = $("#pill"), txt = { on: "On now", waiting: "Waiting for a game", stopped: "Lanes is stopped", off: S.running ? "Lanes is running" : "Lanes is stopped" }[S.status] + (S.running && S.heat?.gpu_hot ? " · graphics card is hot" : "");
  const cls = "pill " + (S.status === "on" ? "accent" : S.running ? "on" : "");
  if (p.className !== cls) p.className = cls;
  setVal($("#engine-status"), esc(txt));
  Dashboard.pulse(S);
  setVal($("#startstop span"), S.running ? "Stop" : "Start");
  const button = $("#startstop"), tip = S.running ? "Stops Lanes: everything a mode changed goes back" : "Starts Lanes";
  if (button.dataset.tip !== tip) button.dataset.tip = tip;
  const up = $("#upd-pill");
  if (up.hidden !== !S.update) up.hidden = !S.update;
  if (S.update) setVal($("span", up), esc(S.update_msg || `Update to ${S.update.version}`));
}

function renderKpis() {
  const k = S.kpi, g = k.gpu;
  push("cpu", k.cpu); push("ram", k.ram); if(g && Number.isFinite(g.load))push("gpu",g.load); else HIST.gpu.length=0;
  window.Home?.render();
  const kpi = (id, v, sub, hot) => {
    const el = $(id);
    el.classList.toggle("hot", !!hot);
    setVal($(".val", el), v);
    setVal($(".sub", el), esc(sub));
    if (el.dataset.tip !== sub) el.dataset.tip = sub;
  };
  const h = S.heat || {};
  kpi("#k-cpu", `${Math.round(k.cpu)}<span class="u">%</span>`,
      h.cpu_slowing ? `held at ${h.cpu_limit}% speed · heat or power` : `${k.threads} threads`, k.cpu >= 90 || h.cpu_slowing);
  const gHot = h.gpu_hot || h.gpu_slowing;
  kpi("#k-gpu", g ? `${Math.round(g.load)}<span class="u">%</span>` : "—",
      g ? `VRAM ${g.vram_used.toFixed(1)}/${Math.round(g.vram_total)} GB${g.temp != null ? ` · ${g.temp}°C` : ""}${gHot ? " · slowing down" : ""}` : "No GPU readings",
      g && (g.load >= 95 || gHot));
  kpi("#k-ram", `${Math.round(k.ram_free)} GB free`, `${Math.round(k.ram)}% used · ${k.ram_free.toFixed(1)} GB free of ${Math.round(k.ram_total)}`,
      k.ram_free < k.reserve);
  const f = k.fps, fe = $("#k-fps");
  if(f && Number.isFinite(f.avg_fps)){
    if(renderKpis.game!==f.game)HIST.fps.length=0;
    renderKpis.game=f.game;
    push("fps",f.avg_fps);
  }else HIST.fps.length=0;
  $(".val", fe).classList.toggle("off", !f);
  kpi("#k-fps", f ? `${Math.round(f.avg_fps)}<span class="u">fps</span>` : "—",
      f ? `1% low ${Math.round(f.low1)} · ${f.game}` : S.live ? "measuring…" : "measured during games",
      false);
}

function renderTiles() {
  const box = $("#tiles");
  const ordered=Dashboard.order(S.modes);
  const sig=JSON.stringify(ordered.map(m=>[m.name,m.icon,m.desc]));
  if (box.dataset.sig !== sig) {
    box.dataset.sig = sig;
    box.innerHTML = ordered.map(m => `<button class="tile" data-name="${esc(m.name)}" data-tip="${esc(m.desc)}">
      <span class="ti">${icon(m.icon)}</span><span class="tn">${esc(m.name)}</span><span class="tag"></span></button>`).join("");
  }
  if (!picked || !S.modes.some(m => m.name === picked)) picked = S.armed || S.modes[0]?.name;
  if (S.armed) picked = S.armed;
  $$(".tile", box).forEach(t => {
    const armed = t.dataset.name === S.armed;
    t.classList.toggle("armed", armed);
    t.classList.toggle("sel", !S.armed && t.dataset.name === picked);
    t.disabled = !!S.armed && !armed;
    t.style.opacity = S.armed && !armed ? .45 : "";
    setVal($(".tag", t), armed ? (S.live ? "● on" : "armed") : "");
  });
  Dashboard.modes(picked);
  const m = S.modes.find(x => x.name === picked);
  $("#remove-mode").hidden=!m?.custom || !!S.armed;
  $("#new-mode").disabled=!!S.armed;
  setVal($("#mode-desc"), esc(m?.desc || ""));
  setVal($("#mode-look span"), m?.look ? `Look: ${esc(m.look)}` : "Look");
  $("#mode-look").classList.toggle("set", !!m?.look);
  setVal($("#activate"), S.armed ? "Turn off" : `Turn on ${esc(picked || "")}`);
  $("#activate").className = "btn " + (S.armed ? "" : "primary");
  const st = $("#mode-status");
  st.hidden = !S.armed;
  st.className = "pill " + (S.live ? "accent" : "");
  setVal(st, `<span class="dot"></span>${esc({ on: "On now", waiting: "Turns on when a game starts", stopped: "Start Lanes to use it" }[S.status] || "")}`);
}

function rowsDiff(tbody, rows, key, html) {
  const sig = JSON.stringify(rows);
  if (tbody.dataset.sig === sig) return;
  const old = new Set((tbody.dataset.keys || "").split("\u0001"));
  tbody.dataset.sig = sig;
  tbody.dataset.keys = rows.map(key).join("\u0001");
  tbody.innerHTML = rows.map(r => html(r, !old.has(key(r)) && old.size > 1)).join("");
}

function renderOptimized() {
  const o = S.optimized, h = o.head, facts = $("#opt-facts");
  let f = "";
  if (h) {
    const fps = h.fps ? ` · <b>${Math.round(h.fps.avg_fps)}</b> fps · 1% low <b>${Math.round(h.fps.low1)}</b>` : "";
    if (h.live) f = `<span class="pill accent"><span class="dot"></span>${esc(h.profile)} since ${esc(h.start)}</span>${h.game ? `<span><b>${esc(h.game)}</b></span>` : ""}<span>${fps.replace(/^ · /, "")}</span>`;
    else {
      const pk = h.peak ? ` · peak CPU <b>${esc(h.peak.cpu)}%</b> · GPU <b>${esc(h.peak.gpu)}%</b> · RAM <b>${Math.round(h.peak.ram_gb)} GB</b>` : "";
      const ht = h.heat || {}, slow = (ht.gpu_slow_s || 0) + (ht.cpu_slow_s || 0);
      const heat = (ht.gpu_max ? ` · GPU max <b>${esc(ht.gpu_max)}°C</b>` : "") + (slow >= 30 ? `</span><span class="chip warn" data-tip="Time the GPU or CPU ran slower to protect itself from heat or a power limit">${icon("thermo")}slowed ${Math.round(slow / 60) || 1} min by heat` : "");
      f = `<span>Last: <b>${esc(h.profile)}</b>${h.game ? ` · ${esc(h.game)}` : ""} · ${esc(h.start)}–${esc(h.end)} (${esc(h.mins)} min)${fps}${pk}${heat}</span>${h.not_restored?.length
        ? `<details><summary class="chip warn">Check restore: ${esc(h.not_restored.join(", "))}</summary>Windows did not confirm these changes when the mode ended. Check the current values in Windows Settings. Lanes retries pending changes when the engine restarts.</details>`
        : `<span class="chip ok">${icon("check")}everything restored</span>`}`;
    }
  }
  setVal(facts, f);
  rowsDiff($("#opt tbody"), o.rows, r => r.app + r.change, (r, fresh) => `<tr class="${fresh ? "enter" : ""}">
    <td>${esc(r.app)}</td><td><span class="chip ${r.note ? "warn" : r.live ? "acc" : ""}">${esc(r.change)}</span></td>
    <td class="ink2">${esc(r.before)}</td><td class="arrow">→</td>
    <td>${r.live || r.note ? esc(r.after) : `<span class="chip ok">${icon("check")}${esc(r.after)}</span>`}</td></tr>`);
  $("#opt-empty").hidden = o.rows.length > 0;
  $("#opt").hidden = !o.rows.length;
}

const busyJobs = new Set();
function renderJobs() {
  const tbody = $("#jobs tbody"), active = document.activeElement;
  const keep = active && tbody.contains(active) && active.dataset.job ? [active.closest("tr")?.dataset.id, active.dataset.job] : null;
  const keepIdx = keep ? $$("tr", tbody).findIndex(r => r.dataset.id === keep[0]) : -1;
  rowsDiff(tbody, S.jobs, j => j.id, (j, fresh) => {
    const dis = busyJobs.has(j.id) ? " disabled" : "";
    return `<tr class="${fresh ? "enter" : ""}" data-id="${esc(j.id)}">
    <td><span class="chip ${j.state === "Running" ? "acc" : j.state.startsWith("Paused") ? "warn" : ""}">${esc(j.state)}</span>${j.heavy ? ` <span class="muted small">heavy</span>` : ""}</td>
    <td>${esc(j.kind)}</td><td class="num">${esc(j.ram)}</td><td><div class="cmd" title="${esc(j.cmd)}">${esc(j.cmd)}</div></td>
    <td><div class="row-actions">${j.running ? (j.state === "Paused" ? `<button class="btn sm icon" data-job="resume" aria-label="Resume" data-tip="Resume"${dis}>${icon("play")}</button>`
      : `<button class="btn sm icon" data-job="pause" aria-label="Pause" data-tip="Pause"${dis}>${icon("pause")}</button>`) : ""}
      <button class="btn sm icon danger" data-job="end" aria-label="${j.running ? "End it" : "Remove from queue"}" data-tip="${j.running ? "End it" : "Remove from queue"}"${dis}>${icon("x")}</button></div></td></tr>`;
  });
  $$("tr", tbody).forEach(r => { const off = busyJobs.has(r.dataset.id); $$("[data-job]", r).forEach(b => { b.disabled = off; }); });
  if (keep && !tbody.contains(document.activeElement)) {
    const trs = $$("tr", tbody), tr = trs.find(r => r.dataset.id === keep[0]);
    const next = tr ? (tr.querySelector(`[data-job="${keep[1]}"]`) || (keep[1] === "pause" || keep[1] === "resume" ? tr.querySelector('[data-job="pause"],[data-job="resume"]') : null) || tr.querySelector("[data-job]"))
      : (trs.length ? trs[Math.min(Math.max(0, keepIdx), trs.length - 1)]?.querySelector("[data-job]") : $("#add-prog"));
    next?.focus({ preventScroll: true });
  }
  $("#jobs-empty").hidden = S.jobs.length > 0;
  $("#jobs").hidden = !S.jobs.length;
}

let backupScheduleRevision = 0;
let savingBackupSchedule = false;

function renderBackupSchedule(schedule) {
  if (!schedule) return;
  const box = $("#bk-daily");
  box.checked = schedule.on;
  box.disabled = !schedule.available;
  const status = $("#bk-daily-status");
  if (status.textContent !== schedule.message) status.textContent = schedule.message;
}

async function changeBackupSchedule(event) {
  const box = event.currentTarget;
  const wanted = box.checked;
  const focused = document.activeElement === box;
  backupScheduleRevision++;
  savingBackupSchedule = box.disabled = true;
  pollDailyBackup.stop();
  try {
    const result = await call("backup_schedule_set", wanted);
    if (typeof result?.on !== "boolean" || typeof result.available !== "boolean") throw new Error("Schedule unavailable");
    renderBackupSchedule(result);
  } catch {
    box.checked = !wanted;
    box.disabled = false;
    $("#bk-daily-status").textContent = "Could not change the daily backup schedule.";
  } finally {
    backupScheduleRevision++; // Discard status requests started during the toggle.
    savingBackupSchedule = false;
    if (box.checked && !box.disabled) pollDailyBackup();
    if (focused && document.activeElement === document.body) box.focus({ preventScroll: true });
  }
}

async function loadBackupStatus(preserveLimit = false) {
  const rev = loadBackupStatus.rev = (loadBackupStatus.rev || 0) + 1;
  const scheduleRev = backupScheduleRevision;
  const info = await call("backup_status");
  if (!info || rev !== loadBackupStatus.rev) return;
  if (!savingBackupSchedule && scheduleRev === backupScheduleRevision) renderBackupSchedule(info.schedule);
  if (!preserveLimit) $("#bk-limit").value = String(info.limit);
  $("#bk-limit").disabled = $("#bk-apply").disabled = false;
  renderBackupHistory(info);
  return info;
}

function renderBackupHistory(info) {
  $("#bk-recover").hidden = !info.backups;
  const status = $("#bk-status");
  const message = info.count + " sessions saved · " + info.backups + " automatic backups. A full restore resets the limit to Keep all.";
  if (status.textContent !== message) status.textContent = message;
}

const pollDailyBackup = pagePoll("settings", 60_000, () => call("backup_status"), info => {
  if (!info) return false;
  renderBackupSchedule(info.schedule);
  renderBackupHistory(info);
  return info.schedule?.on;
});

async function recoverSessionHistory() {
  const status = $("#bk-recover-status");
  status.textContent = "";
  const list = await call("history_backups");
  if (!Array.isArray(list?.names) || !list.names.length) {
    status.textContent = list?.message || (list ? "No eligible automatic backups found." : "Could not list automatic backups.");
    return;
  }
  const chosen = await modal({
    title: "Recover session history",
    body: "Add missing sessions from an automatic backup and keep your current settings and history.",
    fields: [{ type: "select", label: "Automatic backup", options: list.names }],
    ok: "Recover sessions"
  });
  if (!chosen) return;
  status.textContent = await call("recover_history", chosen[0]);
  await loadBackupStatus(true);
}
function renderSettings() {
  $("#s-boot").checked = S.boot;
  window.StartupPage?.syncBoot(S.boot);
  $("#s-focus").checked = S.focus;
  const a = $("#s-admin-pill");
  a.className = "pill " + (S.admin_old ? "warn" : S.admin ? "on" : "");
  a.dataset.tip = S.admin_old ? "Lanes now keeps its admin helper in a protected folder. Click Update once; Windows asks for permission." : "";
  setVal(a, S.admin_old ? "Needs update" : S.admin ? `${icon("check")}On` : "Off");
  setVal($("#s-admin"), S.admin_old ? "Update…" : S.admin ? "Remove" : "Allow…");
  setVal($("#s-ver"), `Version ${esc(S.version)}`);
  const u = $("#s-upd");
  renderSettings.defaultUpdate ??= u.innerHTML;
  if (!S.update && u.dataset.v) setVal(u, renderSettings.defaultUpdate);
  if (S.update) setVal(u, `<div class="banner"><div class="txt"><b>Lanes ${esc(S.update.version)}</b> is ready.
    <span class="muted">${esc((S.update.notes || "").split("\n")[0])}</span></div>
    <button class="btn primary sm" data-act="update">${icon("download")}${esc(S.update_msg || "Update now")}</button></div>`);
}

async function tick() {
  clearTimeout(tick.t);
  if (document.hidden) return;
  const mine = tick.revision = (tick.revision || 0) + 1;
  let state;
  try { state = await api.state(); } catch (e) {
    if (mine !== tick.revision) return;
    if (!tick.failed) toast(`Something went wrong: ${e.message || e}`);
    tick.failed = true; tick.t = setTimeout(tick, 2000); return;
  }
  if (mine !== tick.revision) return;
  tick.failed = false;
  S = state;
  if (document.hidden) return;
  // Idle Home has no live session clock or queue to follow.
  const idleHome = tab === "overview" && S.status !== "on" && !S.jobs?.length && !S.update_msg;
  tick.t = setTimeout(tick, idleHome ? 5000 : 1000);
  if (!tick.shiftSaid && S.shift_keys?.length) {
    tick.shiftSaid=true;
    for (const cell of $$("#shortcut-keys td:first-child")) {
      const last=cell.lastElementChild;
      if (last && S.shift_keys.includes(last.textContent)) last.insertAdjacentHTML("beforebegin","<kbd>Shift</kbd> ");
    }
    toast("Shortcuts in use. Add Shift to Ctrl+Alt for "+S.shift_keys.join(", ")+". See Settings.",8500);
  }
  if (!tick.keysSaid && S.hotkeys_off?.length) {  // once per run: hotkeys that aren't working, and why
    tick.keysSaid = true;
    const by = why => S.hotkeys_off.filter(h => h.why === why).map(h => h.key).join(", ");
    const a = by("letter"), b = by("taken");
    toast([a && `${a}: off, because on your keyboard that types a letter.`, b && `${b}: another app is using it.`,
      "Modes still switch from the window and the tray."].filter(Boolean).join(" "), 9000);
  }
  if (NOW && !renderNow.ready) { renderNow.ready = true; renderNow(); }
  window.Workspace?.start(S.prior_home);
  if(pendingQuickSearch){pendingQuickSearch=false;window.requestQuickSearch();}
  const globalSearch=$("#qs-global");
  if(!globalSearch.disabled && globalSearch.checked!==!!S.quick_bound)globalSearch.checked=!!S.quick_bound;
  renderHeader(); renderKpis(); window.Workspace?.readings(); Dashboard.chart(); renderVram();
  if (tab === "modes" || !tick.ready) { renderTiles(); renderOptimized(); renderJobs(); }
  if (tab === "settings" || !tick.ready) renderSettings();
  tick.ready = true;
  if (tab === "focus") renderPomo();

}
document.addEventListener("visibilitychange", () => {
  if (document.hidden) { clearTimeout(tick.t); tick.revision = (tick.revision || 0) + 1; }
  else if (api) tick();
});

// ---------- mouse ----------
// Curves go to Raw Accel's own driver through Lanes' bridge. The graph is Raw Accel's own maths (mouse_curve),
// run in Lanes, never in the driver. The speed pad reads the mouse only inside Lanes, while you hold it there.
let M = null;
const RA = { ed: null, nowPts: null, newPts: null, timer: 0, ask: 0, hist: [], top: 60, drag: -1, live: null, peak: 0, map: null, frame: 0 };
try { RA.hist = JSON.parse(localStorage.getItem("ra-hist") || "[]").filter(Number.isFinite).slice(-5000); } catch { RA.hist = []; }
const raClone = o => JSON.parse(JSON.stringify(o));
const raLabel = s => s.kind === "drawn" ? `drawn curve, ${s.points.length} points` : (M?.modes[s.mode]?.[0] || s.mode);
const raAt = (pts, x) => {  // straight lines between points, flat past the ends: how Raw Accel joins a drawn curve
  if (!pts || !pts.length) return 1;
  if (x <= pts[0][0]) return pts[0][1];
  for (let i = 1; i < pts.length; i++) if (x <= pts[i][0]) { const [a, b] = [pts[i - 1], pts[i]]; return a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0] || 1); }
  return pts[pts.length - 1][1];
};
function raTop() {  // the speed range shown: your fastest moves and the drawn points, at least 40 counts/ms
  const h = [...RA.hist].sort((a, b) => a - b), p99 = h.length > 20 ? h[Math.floor(h.length * .99)] : 0;
  const pts = RA.ed?.kind === "drawn" ? RA.ed.points.at(-1)[0] : 0;
  return Math.ceil(Math.max(40, p99 * 1.3, pts * 1.05) / 10) * 10;
}
function raLocal(ed) { return Array.from({ length: 161 }, (_, i) => { const x = RA.top * i / 160; return [x, ed.sens * raAt(ed.points, x)]; }); }
function raControls(enabled) {
  $$("#ra-kind button, #ra-sens, #ra-save-curve, #ra-formula button, #ra-params input, #ra-from").forEach(el => el.disabled = !enabled);
}
function raFields() {
  const ed = RA.ed;
  $("#ra-formula").hidden = ed.kind !== "formula";
  $("#ra-draw").hidden = ed.kind !== "drawn";
  if (document.activeElement !== $("#ra-sens")) $("#ra-sens").value = +(+ed.sens).toFixed(4);
  if (ed.kind === "formula") {
    seg($("#ra-mode"), ed.mode, m => { RA.ed.mode = m; raFields(); raChanged(); });
    seg($("#ra-gain"), ed.gain ? "gain" : "vel", v => { RA.ed.gain = v === "gain"; raChanged(); });
    $("#ra-gain").style.visibility = ed.mode === "noaccel" ? "hidden" : "";
    $("#ra-params").innerHTML = M.modes[ed.mode][1].map(([k, l, lo, hi, d]) =>
      `<label class="lbl">${esc(l)}<input class="field num" type="number" step="any" min="${lo}" max="${hi}" data-k="${k}" value="${esc(ed.params[k] ?? d)}"></label>`).join("");
  } else $("#ra-npts").textContent = `${ed.points.length} of ${M.lut_max} points`;
}
function raChanged() {
  const n = ++RA.ask;
  clearTimeout(RA.timer);
  $("#ra-err").textContent = "";
  if (RA.ed.kind === "drawn") { RA.newPts = raLocal(RA.ed); $("#ra-npts").textContent = `${RA.ed.points.length} of ${M.lut_max} points`; return raDraw(); }
  RA.timer = setTimeout(async () => {
    const r = await call("mouse_curve", RA.ed, RA.top);
    if (n !== RA.ask) return;
    if (r.error) { $("#ra-err").textContent = r.error; return; }
    RA.newPts = r.pts; raDraw();
  }, 250);
}
function raSample() {  // the curve on screen as points to drag (without the sensitivity, which stays its own box)
  const src = RA.newPts || RA.nowPts, sens = +RA.ed.sens || 1;
  const xs = [...new Set([0.5, 2, 4, 7, 11, 16, 23, 32, 45, 60, 80, 110, 150].filter(x => x < RA.top).concat([RA.top]))];
  return xs.map(x => [x, src ? +(raAt(src, x) / sens).toFixed(4) : 1]);
}
function raKind(k) {
  if (k === RA.ed.kind) return;
  if (k === "drawn") RA.ed = { kind: "drawn", sens: RA.ed.sens, points: raSample() };
  else {
    const f = M.spec?.kind === "formula" ? M.spec : { mode: "natural", gain: true, params: {} };
    RA.ed = { kind: "formula", sens: RA.ed.sens, mode: f.mode, gain: f.gain, params: { ...f.params } };
  }
  raFields(); raChanged();
}
function raDraw() {
  const svg = $("#ra-plot"), L = 46, R = 790, T = 12, B = 230, top = RA.top;
  const ys = [...(RA.newPts || []), ...(RA.nowPts || [])].filter(p => p[0] <= top).map(p => p[1]).filter(Number.isFinite);
  if (RA.ed?.kind === "drawn") RA.ed.points.forEach(p => ys.push(p[1] * RA.ed.sens));
  const ymax = Math.max(1, ...ys) * 1.15;
  const X = x => L + (R - L) * x / top, Y = y => B - (B - T) * y / ymax;
  const path = pts => (pts || []).filter(p => p[0] <= top + 1e-9).map((p, i) => `${i ? "L" : "M"}${X(p[0]).toFixed(1)},${Y(p[1]).toFixed(1)}`).join("");
  const bins = new Array(40).fill(0);
  RA.hist.forEach(v => { if (v <= top) bins[Math.min(39, Math.floor(v / top * 40))]++; });
  const bmax = Math.max(1, ...bins), bw = (R - L) / 40;
  const hist = bins.map((c, i) => c ? `<rect class="rh" x="${(L + bw * i + 1).toFixed(1)}" y="${(B - 70 * c / bmax).toFixed(1)}" width="${(bw - 2).toFixed(1)}" height="${(70 * c / bmax).toFixed(1)}" rx="2"/>` : "").join("");
  const grid = [0, .25, .5, .75, 1].map(f => `<line class="grid-l" x1="${L}" x2="${R}" y1="${Y(ymax * f)}" y2="${Y(ymax * f)}"/><text class="ax" x="${L - 8}" y="${Y(ymax * f) + 4}" text-anchor="end">${+(ymax * f).toPrecision(2)}</text>`).join("")
    + [0, .2, .4, .6, .8].map(f => `<text class="ax" x="${X(top * f)}" y="${B + 18}" text-anchor="middle">${+(top * f).toPrecision(3)}</text>`).join("")
    + `<text class="ax" x="${R}" y="${B + 18}" text-anchor="end">${top} counts/ms</text>`;
  const keepPt = svg.contains(document.activeElement) && document.activeElement.classList.contains("pt") ? document.activeElement.dataset.i : null;
  const dots = RA.ed?.kind === "drawn" ? RA.ed.points.map((p, i) => `<circle class="pt${i === RA.drag ? " on" : ""}" data-i="${i}" tabindex="0" role="slider" aria-label="Curve point ${i + 1}: speed ${p[0]}, gain ${p[1]}" cx="${X(p[0]).toFixed(1)}" cy="${Y(p[1] * RA.ed.sens).toFixed(1)}" r="6"/>`).join("") : "";
  const live = RA.live ? `<line class="lv-l" x1="${X(RA.live[0])}" x2="${X(RA.live[0])}" y1="${T}" y2="${B}"/><circle class="live" cx="${X(RA.live[0]).toFixed(1)}" cy="${Y(RA.live[1]).toFixed(1)}" r="5"/>` : "";
  svg.innerHTML = `<g>${grid}</g>${hist}<path class="cnow" d="${path(RA.nowPts)}"/><path class="cl" d="${path(RA.newPts)}"/>${dots}${live}`;
  if (keepPt != null) svg.querySelector(`.pt[data-i="${keepPt}"]`)?.focus({ preventScroll: true });
  RA.map = { L, R, T, B, ymax, top };
}
function raCurves() {
  const c = M.curves || {};
  $("#ra-curves").innerHTML = Object.keys(c).map(n => `<button class="chip acc" data-curve="${esc(n)}" data-tip="${esc(raLabel(c[n]))}. Click to edit it here; Apply to use it. Right-click to remove.">${esc(n)}</button>`).join("");
}
function raSpeed(out) {  // the pointer's speed is after the curve: work back to the speed of your hand on the driver's curve
  const eff = RA.nowPts || [[0, 1]];
  let lo = 0, hi = Math.max(out * 4, 1);
  for (let i = 0; i < 40; i++) { const mid = (lo + hi) / 2; if (mid * raAt(eff, mid) < out) lo = mid; else hi = mid; }
  const s = (lo + hi) / 2, at = raAt(RA.newPts || eff, s);
  if (s > 0.3) { RA.hist.push(+s.toFixed(2)); if (RA.hist.length > 6000) RA.hist.splice(0, 1000); }
  RA.peak = Math.max(RA.peak, s);
  RA.live = [Math.min(s, RA.top), at];
  $("#ra-spd").textContent = s.toFixed(1); $("#ra-peak").textContent = RA.peak.toFixed(1); $("#ra-at").textContent = "×" + at.toFixed(2);
  if (!RA.frame) RA.frame = requestAnimationFrame(() => { RA.frame = 0; raDraw(); });
}
let mouseRevision = 0;
async function loadMouse() {
  const mine = ++mouseRevision, m = await call("mouse");
  if (mine !== mouseRevision) return;
  M = m;
  const ask = ++RA.ask; clearTimeout(RA.timer);
  $("#ra-missing").hidden = !!M.dir;
  $("#ra-dir").textContent = M.own ? "Lanes Mouse, built into Lanes" : M.dir || "Mouse driver folder not set";
  const drv = $("#ra-driver");
  const other = M.driver === "other" && M.own;  // another driver version, with Lanes' own files in use: they don't match
  drv.hidden = !M.dir || !(M.driver === "missing" || other);
  $(".txt", drv).textContent = M.installing
    ? "Restart Windows to finish installing the Lanes Mouse driver. Your curves work after that."
    : other
    ? "This PC has a different version of the mouse driver than Lanes carries, so curves can't be sent. Install Lanes' own (signed), then restart."
    : "Your mouse curves need the Lanes Mouse driver, installed once. Lanes carries it (signed by Microsoft). Windows asks first, then a restart finishes it.";
  $("button", drv).hidden = !!M.installing;
  const ev = $("#ra-every");
  ev.className = "pill " + (M.everyday ? "on" : "");
  ev.innerHTML = M.everyday ? `${icon("check")}Saved` : "Not saved";
  $("#ra-saved").textContent = M.saved.length ? "Saved: " + M.saved.join(" · ") : "None saved";
  $("#ra-prof").innerHTML = (S?.modes || []).map(m => `<option>${esc(m.name)}</option>`).join("");
  $("#ra-faceit").hidden = !M.faceit;
  $(".txt", $("#ra-faceit")).textContent = M.faceit_no;
  $("#ra-apply").disabled = !M.spec || M.faceit;
  if (!$("#ra-mode button")) $("#ra-mode").innerHTML = Object.entries(M.modes).map(([k, [l]]) => `<button data-v="${k}">${esc(l)}</button>`).join("");
  raCurves();
  $("#ra-now").textContent = M.error ? `Couldn't read the mouse driver: ${M.error}` : "";
  raControls(!!M.spec);
  if (!M.spec) { RA.ed = RA.newPts = RA.nowPts = null; $("#ra-plot").innerHTML = ""; return; }
  $("#ra-now").textContent = `In the driver: ${raLabel(M.spec)} · sens ×${+M.spec.sens.toFixed(3)}` + (M.spec.partly ? " · left-right and up-down have their own curves: Lanes sets the left-right one" : "");
  RA.ed = raClone(M.spec); delete RA.ed.partly;
  RA.top = raTop();
  seg($("#ra-kind"), RA.ed.kind, raKind);
  raFields();
  const r = await call("mouse_curve", M.spec, RA.top);
  if (mine !== mouseRevision) return;
  RA.nowPts = r.pts || null;
  if (ask !== RA.ask) return;
  RA.newPts = RA.ed.kind === "drawn" ? raLocal(RA.ed) : RA.nowPts;
  raDraw();
}
let MOUSE_WHO = null;
function whyNot() {  // what this mouse can't do in Lanes yet, and what does it instead
  const m = MOUSE_WHO, rest = "The curve, Windows' own speed, and a feel for each mode and game work with any mouse.";
  if (!m?.maker) return `No mouse answered. Switch it on, or plug in its receiver. ${rest}`;
  if (m.reads) return `This ${m.maker} mouse doesn't keep profiles that Lanes can read. ${rest}`;
  return `Lanes can't change the settings inside ${/^[AEIOU]/i.test(m.maker) ? "an" : "a"} ${m.maker} mouse yet${m.app ? `; ${m.app} does that` : "; its own app does that"}. ${rest}`;
}
let whoRev = 0, dpiRev = 0;
async function loadWho() {
  const mine = ++whoRev, m = await call("mouse_who");
  if (mine !== whoRev) return;
  MOUSE_WHO = m;
  const name = [m.maker, m.name.replace(m.maker + " ", "")].filter(Boolean).join(" ");
  $("#mouse-who").textContent = name;
  $("#onboard-read").hidden = $("#dpi-tip").hidden = $("#remap-read").hidden = $("#slot-card").hidden = !m.reads;
  if (!m.reads) { $("#onboard-options").hidden = true; $("#onboard-note").textContent = $("#dpi-none").textContent = $("#remap-status").textContent = whyNot(); }
}
async function loadDpi() {
  loadWho().catch(() => {});
  const mine = ++dpiRev, D = await call("dpi");
  if (mine !== dpiRev) return;
  window.readRate().catch(()=>{});
  $("#dpi-none").hidden = D.found;
  $("#dpi-ctl").hidden = !D.found;
  $("#dpi-name").textContent = D.found ? D.name || "Your mouse" : "";
  $("#dpi-now").textContent = D.dpi ?? "—";
  if (D.found && document.activeElement !== $("#dpi-val")) $("#dpi-val").value = D.dpi;
  const ev = $("#dpi-every");
  ev.className = "pill " + (D.everyday ? "on" : "");
  ev.textContent = D.everyday ? `Everyday ${D.everyday}` : "";
  ev.hidden = !D.everyday;
  $("#dpi-forget").hidden = !D.everyday;
  $("#dpi-presets").innerHTML = D.presets.map(p => `<button class="btn sm ghost${p === D.dpi ? " on" : ""}" data-dpi="${p}">${p}</button>`).join("");
}
function wireDpi() {
  const set = async (v, every) => {
    const err = await call("dpi_set", +v, every);
    toast(err || (every ? `${v} DPI, kept as everyday` : `${v} DPI`), err ? 6000 : 2400);
    loadDpi();
  };
  $("#dpi-presets").addEventListener("click", e => { const b = e.target.closest("[data-dpi]"); if (b) busy(b, () => set(b.dataset.dpi, false)); });
  $("#dpi-apply").onclick = e => busy(e.currentTarget, () => set($("#dpi-val").value, false));
  $("#dpi-save").onclick = e => busy(e.currentTarget, () => set($("#dpi-val").value, true));
  $("#dpi-val").addEventListener("keydown", e => { if (e.key === "Enter") set(e.target.value, false); });
  $("#dpi-forget").onclick = e => busy(e.currentTarget, async () => { await call("dpi_forget"); toast("Lanes won't set DPI at start any more"); loadDpi(); });
}
function wireMouse() {
  wireDpi();
  raControls(false);
  $("#ra-sens").addEventListener("input", e => { const v = +e.target.value; if (RA.ed && v > 0) { RA.ed.sens = v; raChanged(); } });
  $("#ra-params").addEventListener("input", e => { const k = e.target.dataset.k, v = e.target.value; if (RA.ed && k && v !== "" && isFinite(+v)) { RA.ed.params[k] = +v; raChanged(); } });
  $("#ra-reset").onclick = loadMouse;
  $("#ra-apply").onclick = e => busy(e.currentTarget, async () => {
    if (!RA.ed) return;
    if (M.faceit) return toast(M.faceit_no, 6000);
    const err = await call("mouse_set", RA.ed);
    toast(err ? `The mouse driver said no: ${err}` : "Applied. Save it as everyday or to a mode to keep it.", err ? 6000 : 3200);
    if (!err) loadMouse();
  });
  $("#ra-from").onclick = () => { const f = M.spec?.kind === "formula" ? M.spec : null; RA.ed.points = f ? (RA.newPts = RA.nowPts, raSample()) : raSample(); raFields(); raChanged(); };
  $("#ra-save-curve").onclick = async () => {
    if (!RA.ed) return;
    const v = await modal({ title: "Save curve", ok: "Save", body: "Keeps this curve in Lanes so you can come back to it. It is not sent to the driver until you Apply.",
      fields: [{ label: "Name", value: "", placeholder: "Valorant" }] });
    if (!v || !v[0].trim()) return;
    const r = await call("mouse_curve_save", v[0], RA.ed);
    if (r.error) return toast(r.error, 5000);
    M.curves[r.name] = raClone(RA.ed); raCurves(); toast(`Saved ${r.name}.`);
  };
  $("#ra-curves").addEventListener("click", e => {
    const b = e.target.closest("[data-curve]"); if (!b || !M.curves[b.dataset.curve]) return;
    RA.ed = raClone(M.curves[b.dataset.curve]);
    raControls(true);
    RA.top = raTop();
    seg($("#ra-kind"), RA.ed.kind, raKind); raFields(); raChanged();
    toast(`${b.dataset.curve} is in the editor. Apply to use it.`);
  });
  const removeCurve = async name => {
    if (!(await modal({ title: `Remove the curve ${name}?`, ok: "Remove", danger: true, body: "The curve in the driver doesn't change." }))) return;
    await call("mouse_curve_del", name); delete M.curves[name]; raCurves();
  };
  $("#ra-curves").addEventListener("contextmenu", e => {
    const b = e.target.closest("[data-curve]"); if (!b) return;
    e.preventDefault(); removeCurve(b.dataset.curve);
  });
  $("#ra-curves").addEventListener("keydown", e => {
    if (!["Delete", "Backspace"].includes(e.key)) return;
    const b = e.target.closest("[data-curve]"); if (!b) return;
    e.preventDefault(); removeCurve(b.dataset.curve);
  });
  // drawing: click to add, drag or arrow keys to move, double-click or Delete to remove
  const svg = $("#ra-plot");
  const pos = e => {
    const pt = svg.createSVGPoint(); pt.x = e.clientX; pt.y = e.clientY;
    const p = pt.matrixTransform(svg.getScreenCTM().inverse()), m = RA.map;
    return [Math.min(m.top, Math.max(0.1, (p.x - m.L) / (m.R - m.L) * m.top)), Math.max(0, (m.B - p.y) / (m.B - m.T) * m.ymax / (+RA.ed.sens || 1))];
  };
  svg.addEventListener("pointerdown", e => {
    if (RA.ed?.kind !== "drawn" || !RA.map || e.button !== 0) return;
    const c = e.target.closest(".pt");
    if (c) RA.drag = +c.dataset.i;
    else {
      if (RA.ed.points.length >= M.lut_max) return toast(`A drawn curve can have at most ${M.lut_max} points.`);
      const [x, y] = pos(e), pts = RA.ed.points;
      if (pts.some(p => Math.abs(p[0] - x) < 0.05)) return;
      pts.push([+x.toFixed(3), +y.toFixed(4)]); pts.sort((a, b) => a[0] - b[0]);
      RA.drag = pts.findIndex(p => p[0] === +x.toFixed(3));
      raChanged();
    }
    svg.setPointerCapture(e.pointerId);
  });
  svg.addEventListener("pointermove", e => {
    if (RA.drag < 0) return;
    const pts = RA.ed.points, i = RA.drag, [x, y] = pos(e);
    const lo = i ? pts[i - 1][0] + 0.01 : 0.1, hi = i < pts.length - 1 ? pts[i + 1][0] - 0.01 : RA.top;
    pts[i] = [+Math.min(hi, Math.max(lo, x)).toFixed(3), +y.toFixed(4)];
    raChanged();
  });
  const up = () => { if (RA.drag >= 0) { RA.drag = -1; raDraw(); } };
  svg.addEventListener("pointerup", up); svg.addEventListener("pointercancel", up);
  svg.addEventListener("dblclick", e => {
    const c = e.target.closest(".pt"); if (!c || RA.ed?.kind !== "drawn") return;
    if (RA.ed.points.length <= 2) return toast("A drawn curve needs at least 2 points.");
    RA.ed.points.splice(+c.dataset.i, 1); raChanged();
  });
  svg.addEventListener("keydown", e => {
    const c = e.target.closest(".pt"); if (!c || RA.ed?.kind !== "drawn") return;
    const pts = RA.ed.points, i = +c.dataset.i;
    if (["Delete", "Backspace"].includes(e.key)) {
      e.preventDefault();
      if (pts.length <= 2) return toast("A drawn curve needs at least 2 points.");
      pts.splice(i, 1); raChanged();
      svg.querySelector(`.pt[data-i="${Math.min(i, pts.length - 1)}"]`)?.focus({ preventScroll: true });
      return;
    }
    const stepX = (e.shiftKey ? 0.1 : 1) * (RA.top / 60), stepY = e.shiftKey ? 0.01 : 0.05;
    if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(e.key)) return;
    e.preventDefault();
    const lo = i ? pts[i - 1][0] + 0.01 : 0.1, hi = i < pts.length - 1 ? pts[i + 1][0] - 0.01 : RA.top;
    let [x, y] = pts[i];
    if (e.key === "ArrowLeft") x = Math.max(lo, x - stepX);
    if (e.key === "ArrowRight") x = Math.min(hi, x + stepX);
    if (e.key === "ArrowUp") y += stepY;
    if (e.key === "ArrowDown") y = Math.max(0, y - stepY);
    pts[i] = [+x.toFixed(3), +y.toFixed(4)];
    raChanged();
  });
  // the speed pad: the pointer is held in Lanes while testing, nothing outside Lanes is read
  const pad = $("#ra-pad");
  let acc = { d: 0, t0: 0 }, idle = 0;
  pad.onclick = async () => {
    if (!RA.ed) return;
    try { await pad.requestPointerLock({ unadjustedMovement: true }); } catch { try { await pad.requestPointerLock(); } catch { toast("Couldn't hold the pointer for the test."); } }
  };
  pad.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pad.onclick(); } });
  document.addEventListener("pointerlockchange", () => {
    const on = document.pointerLockElement === pad;
    pad.classList.toggle("on", on);
    if (!on) { RA.live = null; acc = { d: 0, t0: 0 }; try { localStorage.setItem("ra-hist", JSON.stringify(RA.hist.slice(-5000))); } catch {} raDraw(); }
  });
  const move = "onpointerrawupdate" in window ? "pointerrawupdate" : "pointermove";
  document.addEventListener(move, e => {
    if (document.pointerLockElement !== pad) return;
    if (!acc.t0) acc.t0 = e.timeStamp;
    acc.d += Math.hypot(e.movementX, e.movementY);
    const dt = e.timeStamp - acc.t0;
    if (dt >= 16) { raSpeed(acc.d / dt); acc = { d: 0, t0: e.timeStamp }; }
    clearTimeout(idle);
    idle = setTimeout(() => { if (document.pointerLockElement === pad) { acc = { d: 0, t0: 0 }; $("#ra-spd").textContent = "0.0"; RA.live = null; raDraw(); } }, 120);
  });
  $("#ra-hclear").onclick = () => { RA.hist = []; RA.peak = 0; localStorage.removeItem("ra-hist"); $("#ra-peak").textContent = "—"; RA.top = raTop(); if (RA.ed) raChanged(); if (RA.ed?.kind !== "drawn") raDraw(); };
}

// ---------- vibrance ----------
let V = null, vibRevision = 0;
async function updateVib(method, ...args) {
  const mine = ++vibRevision;
  let v;
  try { v = await call(method, ...args); }
  catch { if (mine === vibRevision && V) renderVib(V); return; }
  if (mine !== vibRevision) return;
  if (!v || v.error) { if (v?.error) toast(v.error, 5000); if (V) renderVib(V); return; }
  renderVib(v);
  return v;
}
const rangeFill = r => r.style.setProperty("--p", `${(r.value - (r.min || 0)) / ((r.max || 100) - (r.min || 0)) * 100}%`);
// Every slider's coloured part follows its handle, whether a hand or a script moves it.
{ const own = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value");
  Object.defineProperty(HTMLInputElement.prototype, "value", { ...own, set(v) { own.set.call(this, v); if (this.type === "range") rangeFill(this); } });
  document.addEventListener("input", e => { if (e.target.type === "range") rangeFill(e.target); }, true);
  document.querySelectorAll("input[type=range]").forEach(rangeFill); }
function renderVib(v) {
  V = v;
  $("#vib-on").checked = v.enabled;
  const nv = $("#vib-nv");
  nv.className = "pill " + (v.nvidia ? "warn" : "on");
  nv.innerHTML = v.nvidia ? "No NVIDIA or AMD driver" : `${icon("check")}${esc(v.backend || "NVIDIA")}`;
  nv.dataset.tip = v.nvidia ? "Vibrance needs an NVIDIA or AMD card. Intel's driver doesn't offer it to other apps."
    : v.backend === "AMD" ? "Uses the Radeon driver's saturation setting" : "Uses NVIDIA's own driver setting";
  const d = $("#vib-desk");
  if (document.activeElement !== d) { d.value = v.desktop; rangeFill(d); $("#vib-desk-v").textContent = v.desktop + "%"; }
  seg($("#vib-dmode"), v.desktop_mode, m => updateVib("vib_opts", null, null, m));
  $("#vib-desk-row").hidden = v.desktop_mode !== "custom";
  seg($("#vib-scr"), v.screens, s => updateVib("vib_opts", s));
  $("#vib-full").checked = v.fullscreen_only;
  $("#vib-scr-list").textContent = (v.displays || []).map(d => `${d.name}${d.primary ? " (main)" : ""}${d.now ? ` ${d.now.w}×${d.now.h} ${d.now.hz} Hz` : ""}`).join(" · ");
  const resOpt = a => {
    const cur = a.res ? `${a.res.w}x${a.res.h}x${a.res.hz}` : "";
    const list = VIB_MODES.slice();
    if (cur && !list.some(m => `${m.w}x${m.h}x${m.hz}` === cur)) list.unshift(a.res);
    return `<select class="field sm" data-res aria-label="Resolution for ${esc(a.app)}"><option value="">Screen's own</option>${list.map(m => { const k = `${m.w}x${m.h}x${m.hz}`;
      return `<option value="${esc(k)}"${k === cur ? " selected" : ""}>${esc(m.w)}×${esc(m.h)} · ${esc(m.hz)} Hz</option>`; }).join("")}</select>`;
  };
  const focus = document.activeElement, row = focus?.closest?.("#vib-apps tr[data-app]");
  $("#vib-apps tbody").innerHTML = v.apps.map(a => { const p = a.pct ?? v.desktop; return `<tr data-app="${esc(a.app)}"><td>${esc(a.app)}</td>
    <td><input type="range" aria-label="Vibrance for ${esc(a.app)}" min="50" max="100" value="${p}" style="--p:${(p - 50) * 2}%"></td>
    <td class="num"><b>${a.pct != null ? a.pct + "%" : "—"}</b></td><td>${resOpt(a)}</td><td><div class="row-actions"><button class="btn sm icon danger" data-vib="rm" aria-label="Remove ${esc(a.app)}" data-tip="Remove">${icon("x")}</button></div></td></tr>`; }).join("");
  $("#vib-empty").hidden = v.apps.length > 0;
  $("#vib-apps").hidden = !v.apps.length;
  if (row) $$("#vib-apps tr[data-app]").find(t => t.dataset.app === row.dataset.app)?.querySelector(focus.tagName)?.focus({ preventScroll: true });
}
let VIB_MODES = [];
async function loadVib() {
  if (!VIB_MODES.length) { const r = await call("vib_modes"); VIB_MODES = (r.modes || []).filter(m => m.hz >= 50); }
  await updateVib("vib");
  loadVibSuggest();
}
let vibSugRev = 0, smoothRev = 0, hiRev = 0, gamesRev = 0, netRev = 0, ramRev = 0, suRev = 0, drRev = 0, ckRev = 0;
async function loadVibSuggest() {
  const mine = ++vibSugRev, s = await call("vib_suggest");
  if (mine !== vibSugRev) return;
  const chip = (n, g) => `<button class="chip acc vib-add" data-run="${esc(n)}" data-tip="${g ? "A game you've played with Lanes" : "Open now"}">${icon(g ? "gamepad" : "plus")}${esc(n.replace(/\.exe$/i, ""))}</button>`;
  const all = [...s.played.map(n => chip(n, true)), ...s.running.map(n => chip(n, false))];
  $("#vib-run").innerHTML = all.length ? all.join("") : `<span class="small muted">Start a game and it shows here. Or pick its .exe.</span>`;
}

// ---------- smoothness ----------
const pct = v => `${v >= 0 ? "+" : "−"}${Math.abs(v * 100).toFixed(0)}%`;
async function loadSmooth() {
  const mine = ++smoothRev, s = await call("smooth");
  if (mine !== smoothRev) return;
  const need = $("#sm-need");
  need.hidden = !s.need;
  if (s.need) $(".txt", need).innerHTML = s.need === "admin"
    ? `Frame-rate measuring needs admin tweaks. <button class="btn sm" data-act="admin" style="margin-left:8px">Allow…</button>` : esc(s.need);
  $("#verdicts").innerHTML = s.verdicts.length ? s.verdicts.map(v => {
    if (!v.ready) return `<div class="card verdict"><div class="card-head"><h2>${esc(v.game)}</h2></div><div class="muted">Play at least 5 minutes in each mode for a fair verdict.</div></div>`;
    const cls = Math.abs(v.low1) < .03 ? "same" : v.low1 > 0 ? "up" : "down";
    const word = cls === "same" ? "No real difference" : v.low1 > 0 ? "Smoother with Gaming" : "Rougher with Gaming";
    const mx = Math.max(v.base, v.gaming) * 1.05;
    return `<div class="card verdict"><div class="card-head"><h2>${esc(v.game)}</h2><div class="spacer"></div><span class="muted small">${word}</span></div>
      <div class="big ${cls}" data-tip="Change in 1% low frame rate, Gaming vs Baseline. Under 3% is noise.">${cls === "same" ? "≈" : pct(v.low1)} <span class="muted small" style="font-weight:400">1% low · avg ${pct(v.avg)}</span></div>
      <div class="bars"><span class="muted">Baseline</span><div class="bar"><i style="width:${v.base / mx * 100}%"></i></div><span class="num">${Math.round(v.base)}</span>
      <span>Gaming</span><div class="bar acc"><i style="width:${v.gaming / mx * 100}%"></i></div><span class="num"><b>${Math.round(v.gaming)}</b></span></div></div>`;
  }).join("") : `<div class="muted">No comparison yet. Play the same game once in Baseline and once in Gaming.</div>`;
  const mins = s => s >= 3600 ? `${(s / 3600).toFixed(1)} h` : `${Math.max(1, Math.round(s / 60))} min`;
  $("#sm tbody").innerHTML = s.rows.map(r => `<tr><td>${esc(r.game)}</td><td><span class="chip ${r.mode === "Gaming" ? "acc" : ""}">${esc(r.mode)}</span></td>
    <td class="num">${mins(r.secs)}</td><td class="num">${Math.round(r.avg)}</td><td class="num"><b>${Math.round(r.low1)}</b></td><td class="num">${Math.round(r.low01)}</td><td class="num">${r.n}</td></tr>`).join("");
  $("#sm-empty").hidden = s.rows.length > 0;
  $("#sm").hidden = !s.rows.length;
}

// ---------- focus: big local clock + world clocks ----------
const ZONES = [["Colombo", "Sri Lanka", "Asia/Colombo"], ["Tokyo", "Japan", "Asia/Tokyo"], ["New Delhi", "India", "Asia/Kolkata"],
  ["Dubai", "UAE", "Asia/Dubai"], ["Singapore", "Singapore", "Asia/Singapore"], ["Shanghai", "China", "Asia/Shanghai"],
  ["Sydney", "Australia", "Australia/Sydney"], ["London", "UK", "Europe/London"], ["Paris", "France · Central Europe", "Europe/Paris"],
  ["New York", "US East", "America/New_York"], ["Los Angeles", "US West", "America/Los_Angeles"], ["São Paulo", "Brazil", "America/Sao_Paulo"]];
const HOME_TZ = Intl.DateTimeFormat().resolvedOptions().timeZone;
const parts = (tz, d) => Object.fromEntries(new Intl.DateTimeFormat("en-GB", { timeZone: tz, hour12: false, year: "numeric", month: "2-digit",
  day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" }).formatToParts(d).map(p => [p.type, p.value]));
const wall = (tz, d) => { const p = parts(tz, d); return Date.UTC(+p.year, p.month - 1, +p.day, p.hour % 24, +p.minute); };
let clockTimer = null;
document.addEventListener("visibilitychange", () => {
  clearInterval(clockTimer);
  if (!document.hidden && tab === "focus") { renderFocus(); clockTimer = setInterval(renderFocus, 1000); }
});
function renderFocus() {
  const d = new Date(), hm = new Intl.DateTimeFormat(undefined, { hour: "2-digit", minute: "2-digit" });
  $("#f-zone").textContent = `Your time · ${HOME_TZ.replace(/_/g, " ")}`;
  const p = hm.formatToParts(d), period = p.find(x => x.type === "dayPeriod")?.value || "";
  const core = p.filter(x => x.type !== "dayPeriod").map(x => x.value).join("").trim();
  $("#f-time").innerHTML = `${esc(core)}<span class="sec">:${String(d.getSeconds()).padStart(2, "0")}${period ? " " + esc(period) : ""}</span>`;
  $("#f-date").textContent = d.toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long", year: "numeric" });
  const home = wall(HOME_TZ, d);
  const box = $("#clocks");
  if (!box.children.length) box.innerHTML = ZONES.map(([c, n, tz]) => `<div class="card clock${tz === HOME_TZ ? " home" : ""}" data-tz="${tz}">
    <div class="top"><span>${esc(c)}</span><svg class="i"><use href="#sun"/></svg></div><div class="t"></div><div class="d"></div><div class="d n">${esc(n)}</div></div>`).join("");
  $$(".clock", box).forEach(el => {
    const tz = el.dataset.tz, w = wall(tz, d), h = new Date(w).getUTCHours();
    const diff = Math.round((w - home) / 60000), day = Math.floor(w / 864e5) - Math.floor(home / 864e5);
    const off = diff === 0 ? "Same time as you" : `${diff > 0 ? "+" : "−"}${Math.floor(Math.abs(diff) / 60)}h${Math.abs(diff) % 60 ? ` ${Math.abs(diff) % 60}m` : ""}`;
    const night = h < 6 || h >= 19;
    el.classList.toggle("night", night); el.classList.toggle("day", !night);
    $("use", el).setAttribute("href", night ? "#moon" : "#sun");
    setVal($(".t", el), esc(new Intl.DateTimeFormat(undefined, { timeZone: tz, hour: "2-digit", minute: "2-digit" }).format(d)));
    setVal($(".d", el), esc(off + (day > 0 ? " · tomorrow" : day < 0 ? " · yesterday" : "")));
  });
  if (S) {
    const on = S.armed === "Focus";
    const st = $("#f-state");
    st.className = "pill " + (on && S.live ? "accent" : "");
    setVal(st, `<span class="dot"></span>${on ? (S.live ? "Focus on" : "Focus armed") : S.armed ? `${esc(S.armed)} on` : "Focus off"}`);
    setVal($("#f-toggle"), on ? "Turn Focus off" : S.armed ? "Switch to Focus" : "Turn Focus on");
    $("#f-toggle").className = "btn " + (on ? "" : "primary");
  }
}

// ---------- focus timer ----------
const mmss = s => `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
function renderPomo() {
  const p = S?.pomo; if (!p) return;
  const run = !!p.phase, t = $("#po-time");
  t.classList.toggle("break", p.phase === "break");
  setVal(t, run ? mmss(p.left) : mmss((+$("#po-work").value || 25) * 60));
  const ph = $("#po-phase");
  ph.className = "pill " + (p.phase === "work" ? "accent" : p.phase === "break" ? "on" : "");
  setVal(ph, run ? `<span class="dot"></span>${p.phase === "work" ? "Focus on" : "Break"}` : "Not running");
  $("#po-start").hidden = run; $("#po-stop").hidden = !run;
  $("#po-work").disabled = $("#po-brk").disabled = run;
  const week = (Array.isArray(p.week) ? p.week : []).map(n => +n || 0);  // numbers only: these come from saved settings
  setVal($("#po-blocks"), String(+p.blocks || 0)); setVal($("#po-mins"), String(+p.mins || 0));
  const mx = Math.max(4, ...week);
  setVal($("#po-week"), week.map((n, i) => `<i class="${i === 6 ? "today" : ""}" style="height:${Math.max(4, n / mx * 100)}%" data-tip="${n} block${n === 1 ? "" : "s"}"></i>`).join(""));
  setVal($("#po-week-l"), `${week.reduce((a, b) => a + b, 0)} blocks in 7 days`);
}

// ---------- history ----------
let HI = null;
async function loadHistory() {
  const mine = ++hiRev, h = await call("history");
  if (mine !== hiRev) return;
  HI = h;
  const games = Object.keys(HI).sort((a, b) => HI[b].length - HI[a].length);
  const sel = $("#hi-game"), keep = sel.value;
  sel.innerHTML = games.map(g => `<option>${esc(g)}</option>`).join("");
  if (games.includes(keep)) sel.value = keep;
  $("#hi-empty").hidden = games.length > 0; $("#hi-plot").style.display = games.length ? "" : "none";
  $("#hi-game").hidden = !games.length;
  drawHistory();
  window.FramePacing?.show(sel.value, HI[sel.value]);
}
function drawHistory() {
  const rows = HI?.[$("#hi-game").value] || [], svg = $("#hi-plot");
  if (!rows.length) { $("#hi-facts").textContent = ""; return; }
  const W = Math.max(300, svg.clientWidth || 800), H = 220, L = 40, R = W - 12, T = 10, B = 190;
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`); svg.removeAttribute("preserveAspectRatio");
  const top = Math.max(...rows.map(r => r.avg)) * 1.12 || 1;
  const X = i => rows.length === 1 ? (L + R) / 2 : L + (R - L) * i / (rows.length - 1), Y = v => B - (B - T) * v / top;
  const line = k => rows.map((r, i) => `${i ? "L" : "M"}${X(i).toFixed(1)},${Y(r[k]).toFixed(1)}`).join("");
  const grid = [0, .5, 1].map(f => `<line class="grid-l" x1="${L}" x2="${R}" y1="${Y(top * f)}" y2="${Y(top * f)}"/><text class="ax" x="${L - 6}" y="${Y(top * f) + 4}" text-anchor="end">${Math.round(top * f)}</text>`).join("");
  const day = t => new Date(t * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short" });
  const xs = rows.length > 1 ? [0, rows.length - 1].map(i => `<text class="ax" x="${X(i)}" y="${H - 8}" text-anchor="${i ? "end" : "start"}">${day(rows[i].t)}</text>`).join("") : "";
  const pts = rows.map((r, i) => `<circle class="pt ${r.mode === "Baseline" ? "base" : ""} ${r.slow_s >= 30 ? "hot" : ""}" cx="${X(i)}" cy="${Y(r.low1)}" r="4"
    data-tip="${esc(`${day(r.t)} · ${r.mode} · ${r.mins} min — 1% low ${Math.round(r.low1)}, avg ${Math.round(r.avg)} fps${r.gpu_temp ? `, GPU max ${r.gpu_temp}°C` : ""}${r.slow_s >= 30 ? ", slowed by heat" : ""}`)}"></circle>`).join("");
  svg.innerHTML = grid + xs + `<path class="avg" d="${line("avg")}"/><path class="low" d="${line("low1")}"/>` + pts;
  const best = Math.max(...rows.map(r => r.low1)), hot = Math.max(0, ...rows.map(r => r.gpu_temp || 0));
  $("#hi-facts").innerHTML = `${rows.length} session${rows.length > 1 ? "s" : ""} · best 1% low <b>${Math.round(best)}</b>${hot ? ` · hottest GPU <b>${hot}°C</b>` : ""}`;
}

// ---------- per game ----------
let GAMES = [];
async function loadGames() {
  const mine = ++gamesRev, g = await call("games");
  if (mine !== gamesRev) return;
  GAMES = g;
  const sel = $("#pg-game"), keep = sel.value;
  sel.innerHTML = GAMES.map(g => `<option>${esc(g.game)}</option>`).join("");
  if (GAMES.some(g => g.game === keep)) sel.value = keep;
  renderGame();
}
function renderGame() {
  const g = GAMES.find(x => x.game === $("#pg-game").value);
  if (!g) return;
  $("#pg-state").textContent = [g.mouse ? "own curve" : "mode's curve", g.vib != null ? `vibrance ${g.vib}%` : "desktop vibrance"].join(" · ");
  const r = $("#pg-vib");
  r.value = g.vib ?? (V?.desktop ?? 50); rangeFill(r);
  $("#pg-vib-v").textContent = g.vib != null ? g.vib + "%" : "—";
}

// ---------- settings: network, startup, driver ----------
async function loadNet(n) {
  const mine = ++netRev;
  n = n || await call("net");
  if (mine !== netRev) return;
  $$("[data-net]").forEach(c => { c.checked = !!n.modes[c.dataset.net]; c.closest(".setting").hidden = !(c.dataset.net in n.modes); });
  if (document.activeElement !== $("#n-mbps")) $("#n-mbps").value = n.mbps;
  if (document.activeElement !== $("#n-pause")) $("#n-pause").value = n.pause.join(", ");
  if (document.activeElement !== $("#n-cap")) $("#n-cap").value = n.cap.join(", ");
  const a = $("#n-admin");
  a.className = "pill " + (n.admin ? "on" : "warn");
  a.innerHTML = n.admin ? `${icon("check")}Ready` : "Upload caps need admin tweaks";
}
async function loadRam() {
  const mine = ++ramRev, r = await call("ram_keep");
  if (mine !== ramRev) return;
  $("#rk-on").checked = r.on; $("#rk-pct").value = r.pct; $("#rk-skip").value = r.skip.join(", ");
  const save = async (...a) => {
    try { const why = await call("ram_keep_set", ...a); toast(why || "Saved."); }
    catch { /* call already showed the error */ }
    finally { loadRam(); }
  };
  $("#rk-on").onchange = e => save(e.target.checked);
  $("#rk-pct").onchange = e => save(null, +e.target.value);
  $("#rk-skip").onchange = e => save(null, null, e.target.value);
}
async function loadStartup() {
  const mine = ++suRev;
  let r;
  try { r = await call("startup_apps"); }
  catch { /* call showed the error. Clear stale controls and offer a retry. */ }
  if (mine !== suRev) return;
  StartupPage.show(r);
}
async function loadDriver(force = false) {
  const mine = ++drRev;
  $("#dr-body").textContent = "Checking…";
  loadCheckup(force);
  const d = await call("driver", force);
  if (mine !== drRev) return;
  $("#dr-checked").textContent = d.checked ? `Checked ${d.checked}` : "";
  const rows = d.cards.map(c => `<div class="dr-row">${icon("gpu")}<span style="flex:1">${esc(c.name)} <span class="muted small">${c.vram_gb ? `${c.vram_gb} GB` : ""}</span></span>
    <span class="muted small">${esc(c.vendor === "NVIDIA" && d.installed ? d.installed : c.driver)}</span></div>`).join("");
  let st = "";
  if (d.installed && d.latest) st = d.newer
    ? `<div class="banner warn" style="margin-top:10px"><div class="txt">NVIDIA driver <b>${esc(d.latest.version)}</b> is out (${esc(d.latest.date)}). You have ${esc(d.installed)}.</div><button class="btn sm primary" data-link="${esc(d.latest.url)}">${icon("ext")}Get it</button></div>`
    : `<div style="margin-top:10px"><span class="chip ok">${icon("check")}Up to date</span> <span class="muted small">${esc(d.installed)} is NVIDIA's newest Game Ready driver for this card</span></div>`;
  else if (d.installed) st = `<div class="muted small" style="margin-top:10px">${esc(d.error || "NVIDIA doesn't list this card")}.</div>`;
  else st = `<div class="muted small" style="margin-top:10px">The newest-driver check is for NVIDIA cards. AMD Software and Intel's Arc Control check their own drivers.</div>`;
  $("#dr-body").innerHTML = (rows || `<div class="muted">No graphics card found</div>`) + st;
}
// BIOS, chipset, Windows Update and devices (checkup.py). Lanes only reads and links: it installs nothing.
async function loadCheckup(force = false) {
  const row = (ic, main, sub, right = "") => `<div class="dr-row ck-row">${icon(ic)}<span style="flex:1"><div>${main}</div>${sub ? `<div class="muted small">${sub}</div>` : ""}</span>${right}</div>`;
  const link = (url, label) => `<button class="btn sm ghost" data-link="${esc(url)}">${icon("ext")}${esc(label)}</button>`;
  const draw = (c, waiting) => {
    const b = c.board, ch = c.chipset, w = c.windows;
    let html = row("cpu", `BIOS <b>${esc(b.bios)}</b> <span class="muted small">${esc(b.date)}</span>`,
      `${esc(b.maker)} ${esc(b.model)}. Lanes can't see the maker's newest version; their page lists it.`, link(b.url, `${b.maker || "Maker"}'s page`));
    html += row("gauge", `${esc(ch.name)} <b>${esc(ch.version || "not installed")}</b>`,
      ch.chip ? `For the ${esc(ch.chip)} chipset. Compare with the newest on ${esc(ch.vendor)}'s page.` : `Compare with the newest on ${esc(ch.vendor)}'s page.`,
      link(ch.url, `${ch.vendor}'s page`));
    let st;
    if (waiting) st = `<span class="muted small"><span class="spin" style="display:inline-block;vertical-align:-3px;width:12px;height:12px"></span> Asking Windows Update…</span>`;
    else if (c.error) st = `<span class="chip warn">${esc(c.error)}</span>`;
    else {
      const sw = (c.updates || []).filter(u => !u.driver), dr = (c.updates || []).filter(u => u.driver);
      const chips = [];
      if (!sw.length && !dr.length) chips.push(`<span class="chip ok">${icon("check")}Up to date</span>`);
      if (sw.length) chips.push(`<span class="chip ${sw.some(u => u.security) ? "warn" : "acc"}" title="${esc(sw.map(u => u.title).join("\n"))}">${sw.length} update${sw.length > 1 ? "s" : ""} waiting</span>`);
      if (dr.length) chips.push(`<span class="chip acc" title="${esc(dr.map(u => u.title).join("\n"))}">${dr.length} driver update${dr.length > 1 ? "s" : ""}${dr.every(u => u.optional) ? " (optional)" : ""}</span>`);
      if (c.reboot) chips.push(`<span class="chip warn">Restart needed</span>`);
      st = chips.join(" ");
    }
    const list = !waiting && c.updates?.length ? `<div class="ck-list">${c.updates.map(u => `<div>${esc(u.title)} <span class="muted">${u.mb} MB${u.driver ? " · driver" : ""}${u.optional ? " · optional" : ""}</span> ${u.display?`<button class="btn sm" data-display-update="${esc(u.uid)}" data-rev="${esc(u.revision)}" data-title="${esc(u.title)}">Install display driver</button>`:""}</div>`).join("")}</div>` : "";
    html += row("monitor", `${esc(w.name)} ${esc(w.release)} <span class="muted small">build ${esc(w.build)}</span>`,
      st + list, link("ms-settings:windowsupdate", "Windows Update"));
    if (!waiting && c.devices?.length)
      html += row("x", `<b>${c.devices.length} device${c.devices.length > 1 ? "s" : ""} with a problem</b>`,
        c.devices.map(d => `${esc(d.name || d.cls)} <span class="muted">(code ${d.code})</span>`).join("<br>"), link("devmgmt.msc", "Device Manager"));
    else if (!waiting) html += row("check", "No devices with problems", "", "");
    $("#ck-body").innerHTML = html;
  };
  const mine = ++ckRev, quick = await call("checkup", false, false);
  if (mine !== ckRev) return;
  draw(quick, !quick.checked || force);
  if (!quick.checked || force) { const full = await call("checkup", force, true); if (mine === ckRev) draw(full, false); }
}

// ---------- disk cleanup ----------
const CL = { scan: null, sel: null, result: null, busy: false };
function fmtB(b) {
  if (!b) return "0 MB";
  if (b < 1024 ** 2) return "<1 MB";
  if (b < 1024 ** 3) return `${Math.floor(b / 1024 ** 2)} MB`;
  return `${(Math.floor(b / 1024 ** 3 * 10) / 10).toFixed(1)} GB`;  // never rounds up
}
// ---------- battery (laptops) ----------
const BAT = { r: null, busy: false };
const hm = s => { if (!s) return "—"; const h = Math.floor(s / 3600), m = Math.round(s % 3600 / 60); return h ? `${h} h ${m} min` : `${m} min`; };
function batChart(hist) {
  const h = hist.filter(x => x.design);
  if (h.length < 2) return "";
  const W = 600, H = 120, lo = Math.min(50, ...h.map(x => x.full / x.design * 100)) - 5;
  const X = i => i / (h.length - 1) * W, Y = p => H - (p - lo) / (105 - lo) * H;
  const pts = h.map((x, i) => `${X(i).toFixed(1)},${Y(x.full / x.design * 100).toFixed(1)}`).join(" ");
  const swaps = h.map((x, i) => x.changed ? `<line class="swap" x1="${X(i)}" x2="${X(i)}" y1="0" y2="${H}"/>` : "").join("");
  return `<div class="bat-chart"><div class="muted small">Capacity against new, week by week</div>
    <svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none"><line class="base" x1="0" x2="${W}" y1="${Y(100)}" y2="${Y(100)}"/><line class="base worn" x1="0" x2="${W}" y1="${Y(80)}" y2="${Y(80)}"/>${swaps}<polyline points="${pts}"/></svg>
    <div class="bat-axis muted small"><span>${esc(h[0].start)}</span><span>80% line</span><span>${esc(h[h.length - 1].end)}</span></div></div>`;
}
function renderBattery() {
  const r = BAT.r, card = $("#bat-card");
  card.hidden = !r || !r.has;
  if (!r || !r.has) return;
  const L = r.live || {};
  $("#bat-sub").textContent = `${L.pct}% · ${L.plugged ? "plugged in" : L.left ? `${hm(L.left)} left` : "on battery"}`;
  if (r.error) { $("#bat-body").innerHTML = `<div class="muted small">${esc(r.error)}</div>`; return; }
  const hl = r.health, lv = hl == null ? null : hl >= 80 ? ["Good", "done"] : hl >= 60 ? ["Worn", "warn"] : ["Replace soon", "bad"];
  const note = hl == null ? "" : hl >= 80 ? "" : hl >= 60 ? "It holds noticeably less than when new. Windows and most makers count a battery below 80% as worn."
    : "It holds well under two thirds of its first charge. A new battery would bring back the time away from the charger.";
  const wh = v => v ? (v / 1000).toFixed(1) + " Wh" : "—";
  $("#bat-body").innerHTML = `<div class="bat-top">
      <div class="bat-big"><b>${hl ?? "—"}<small>%</small></b><span class="muted small">of its capacity when new</span>${lv ? `<span class="chip ${lv[1]}">${lv[0]}</span>` : ""}</div>
      <div class="dh-m"><small>Full charge now</small><b>${wh(r.batteries.reduce((a, b) => a + b.full, 0))}</b><small class="muted">new: ${wh(r.batteries.reduce((a, b) => a + b.design, 0))}</small></div>
      <div class="dh-m"><small>Charge cycles</small><b>${r.cycles ?? "—"}</b></div>
      <div class="dh-m"><small>A full charge lasts</small><b>${hm(r.runtime_full)}</b>${r.runtime_new ? `<small class="muted">when new: ${hm(r.runtime_new)}</small>` : ""}</div>
    </div>
    ${note ? `<div class="muted small bat-note">${note}</div>` : ""}
    ${batChart(r.history)}
    <div class="muted small">From Windows' own battery report. Times are Windows' estimates for ordinary use; a game drains it faster.</div>`;
}
async function loadBattery(fresh = false) {
  if (BAT.busy) return;
  BAT.busy = true;
  try { BAT.r = await call("battery", fresh); } finally { BAT.busy = false; }
  renderBattery();
}

// ---------- drive health ----------
const DH = { r: null, busy: false };
async function wireDriveAlerts() {
  const setting = $("#dh-alert-setting"), input = $("#dh-alert");
  if (input.disabled) return;
  input.disabled = true;
  try {
    const enabled = await api.disk_alerts();
    if (typeof enabled !== "boolean") return;
    input.checked = enabled;
    const status = $("#dh-alert-status");
    status.textContent = "";
    input.onchange = () => busy(input, async () => {
      const requested = input.checked;
      status.textContent = "";
      try {
        input.checked = await api.disk_alerts(requested);
      } catch {
        input.checked = !requested;
        status.textContent = "Could not save the drive health alert setting. Try again.";
      }
    });
    setting.hidden = false;
  } catch {
    // Retry on returning to Clean if the saved value could not be loaded.
  } finally {
    input.disabled = false;
  }
}
const ago = t => { const s = Date.now() / 1000 - t; return s < 90 ? "just now" : s < 5400 ? `${Math.round(s / 60)} min ago` : s < 129600 ? `${Math.round(s / 3600)} h ago` : `${Math.round(s / 86400)} days ago`; };
const hoursTxt = h => h == null ? "—" : h < 48 ? `${h} h` : h < 24 * 400 ? `${Math.round(h / 24)} days` : `${(h / 24 / 365).toFixed(1)} years`;
function renderDisks() {
  const r = DH.r, body = $("#dh-body");
  if (!r) return;
  if (r.error) { body.innerHTML = `<div class="muted small">${esc(r.error)}</div>`; return; }
  const read = r.drives.map(d => d.read_at).filter(Boolean);
  $("#dh-sub").textContent = DH.busy ? "Reading…" : read.length ? `Readings ${ago(Math.min(...read))}` : "";
  const lv = { good: ["Good", "done"], watch: ["Watch", "warn"], bad: ["Failing", "bad"] };
  const row = d => {
    const c = d.c || {}, life = c.wear != null && d.media === "SSD" ? 100 - c.wear : null;
    const h = d.hist.filter(p => p[1] != null);
    const trend = h.length > 1 && life != null ? `${h[h.length - 1][1] - h[0][1]}% used since ${new Date(h[0][0] * 1000).toLocaleDateString()}` : "";
    return `<div class="dh-row">
      <div class="dh-name"><svg class="i"><use href="#${d.media === "HDD" ? "disc" : "hdd"}"/></svg><div><b>${esc(d.name)}</b>
        <div class="muted small">${esc([d.bus, d.media].filter(x => x && x !== "Unspecified").join(" "))} · ${fmtB(d.size)}${d.letters.length ? " · " + esc(d.letters.join(" ")) : ""}</div></div></div>
      <span class="chip ${lv[d.level][1]}" data-tip="${esc(`Windows says: ${d.health}`)}">${lv[d.level][0]}</span>
      <div class="dh-m"><small>Life left</small>${life != null ? `<div class="dh-life"><i style="width:${life}%" class="${life < 30 ? "low" : ""}"></i></div><b>${life}%</b>` : `<b class="muted">${d.media === "HDD" ? "n/a" : "—"}</b>`}</div>
      <div class="dh-m"><small>Temperature</small><b>${c.temp ? c.temp + " °C" : "—"}</b>${c.temp_max ? `<small class="muted">limit ${c.temp_max} °C</small>` : ""}</div>
      <div class="dh-m"><small>Powered on</small><b>${hoursTxt(c.hours)}</b></div>
      <div class="dh-m"><small>Errors</small><b>${d.c ? (c.read_err || 0) + (c.write_err || 0) : "—"}</b></div>
      ${d.notes.length || trend ? `<div class="dh-notes muted small">${[...d.notes.map(esc), trend].filter(Boolean).join(" ")}</div>` : ""}
      ${d.letters.length && d.bus !== "USB" && d.level !== "bad" ? `<div class="dh-notes">${d.letters.map(l => esc(l[0])).map(l => `<button class="btn sm ghost" data-opt="${l}" ${OP.running || !r.admin ? "disabled" : ""} data-tip="${r.admin ? "Windows' own drive optimize: TRIM on an SSD, defragment on a hard disk" : "Needs Admin tweaks in Settings"}">${OP.running && OP.letter === l ? `Optimizing ${l}:…` : `Optimize ${l}:`}</button>`).join("")}</div>` : ""}
    </div>`;
  };
  const need = !r.drives.some(d => d.c) || r.why;
  const msg = { admin: r.admin_can === false ? "Temperature, wear and hours need a Windows administrator account." : `Temperature, wear and hours need admin tweaks. <button class="link" data-act="admin">Turn on admin tweaks</button>`,
    update: `Lanes' admin helper is older than this version. Update it in Settings › Admin tweaks, then read again.`,
    busy: "The admin helper didn't answer in time. Try Read again in a minute.", failed: "Windows didn't share the detailed readings this time." }[r.why];
  body.innerHTML = (r.drives.length ? r.drives.map(row).join("") : `<div class="muted small">Windows didn't list any drives.</div>`)
    + (need && msg ? `<div class="dh-need muted small">${msg}</div>` : "");
}
async function loadDisks(fresh = false) {
  if (DH.busy) return;
  DH.busy = true; renderDisks();
  try { DH.r = await call("disk_health", fresh); } finally { DH.busy = false; }
  renderDisks();
}

// ---------- project junk, old installers, keep list ----------
const JN = { s: null, keep: [], sel: { projects: new Set(), installers: new Set() }, busy: null };
const JN_UI = { projects: ["#pj-body", "#pj-go", "#pj-sub"], installers: ["#oi-body", "#oi-go", "#oi-sub"] };
const base = p => p.slice(p.lastIndexOf("\\") + 1);
function renderJunk(kind) {
  const [bodySel, goSel, subSel] = JN_UI[kind], s = JN.s?.[kind], sel = JN.sel[kind], proj = kind === "projects", roots = JN.s?.roots || [];
  $(goSel).innerHTML = s?.running ? `${icon("x")}Stop` : `${icon("search")}Find`;
  $(goSel).disabled = JN.busy === kind || (proj && !roots.length);
  $(subSel).textContent = s?.done && !s.error ? `${s.items.length + s.more} found · ${fmtB(s.total)}` : "";
  if (proj) $("#pj-roots").innerHTML = roots.map(r => `<span class="chip">${esc(r)}<button class="chip-x" data-pj-rm="${esc(r)}" aria-label="Stop looking in ${esc(r)}">${icon("x")}</button></span>`).join("");
  const body = $(bodySel), active = document.activeElement;
  const keepKey = active && body.contains(active) ? (active.dataset.jn ? ["jn", active.dataset.jn] : active.dataset.jnShow ? ["jnShow", active.dataset.jnShow] : "jnGo" in active.dataset ? ["jnGo", ""] : null) : null;
  if (!s) {
    body.innerHTML = `<div class="muted small">${proj ? (roots.length ? "Press Find to look for folders your tools can build again: node_modules, venv, caches and build output." : "Add the folder that holds your code projects, then press Find. Lanes looks for folders your tools can build again: node_modules, venv, caches and build output.")
      : "Press Find to list installers that have been in Downloads for over 14 days."}</div>`;
    return;
  }
  if (s.running && !s.items.length) { body.innerHTML = `<div class="st-prog"><span class="spin"></span><div><b>Looking…</b><div class="muted small st-cur">${esc(s.current)}</div></div></div>`; return; }
  if (s.error) { body.innerHTML = `<div class="muted small">${esc(s.error)}</div>`; return; }
  const locked = s.running || JN.busy === kind;
  for (const p of [...sel]) if (!s.items.some(x => x.path === p)) sel.delete(p);
  const pick = s.items.filter(x => sel.has(x.path)), sum = pick.reduce((a, x) => a + x.size, 0);
  body.innerHTML = (s.running ? `<div class="st-prog"><span class="spin"></span><div class="muted small st-cur">${esc(s.current)}</div></div>` : "")
    + (s.items.map(x => `<div class="cl-row"><input type="checkbox" data-jn="${esc(x.path)}" aria-label="${esc(x.path)}" ${sel.has(x.path) ? "checked" : ""} ${locked ? "disabled" : ""}>
      <div class="jn-n"><div class="nm">${esc(proj ? `${base(x.project)} · ${base(x.path)}` : x.name)}</div><div class="nt" title="${esc(x.path)}">${esc(x.path)}</div></div>
      <div class="tags">${x.recent ? `<span class="chip warn" data-tip="Something in it changed in the last 7 days">Used this week</span>` : `<span class="muted small" data-tip="${proj ? "Last change" : "Arrived"}">${ago(x.newest)}</span>`}
        <button class="btn sm ghost" data-jn-show="${esc(x.path)}" data-tip="Show in File Explorer" aria-label="Show in File Explorer">${icon("external")}</button></div><span class="sz">${fmtB(x.size)}</span></div>`).join("")
      || `<div class="muted small">${proj ? "Nothing to clear here." : "No old installers in Downloads."}</div>`)
    + (s.more ? `<div class="muted small st-more">${s.more} smaller ones not shown.</div>` : "")
    + (s.left ? `<div class="muted small st-more">${s.left} left out: they hold a repository, keys or protected files, or are too big to check.</div>` : "")
    + (s.items.length ? `<div class="toolrow"><button class="btn danger" data-jn-go ${pick.length && !locked ? "" : "disabled"}>${JN.busy === kind ? "Moving…" : pick.length ? `Move ${pick.length} to the Recycle Bin · ${fmtB(sum)}` : "Tick what can go"}</button></div>` : "");
  if (keepKey && !body.contains(document.activeElement)) {
    const [k, v] = keepKey;
    (k === "jnGo" ? $("[data-jn-go]", body) : $$("input, button", body).find(x => x.dataset[k] === v))?.focus({ preventScroll: true });
  }
}
function renderKeep() {
  $("#kl-body").innerHTML = JN.keep.map(p => `<div class="st-row">${icon("lock")}<span class="st-n" title="${esc(p)}">${esc(p)}</span><button class="btn sm ghost" data-kl-rm="${esc(p)}" aria-label="Remove ${esc(p)} from Never clean these">Remove</button></div>`).join("")
    || `<div class="muted small">Add a file or folder to protect it from cleanup and moves to the Recycle Bin.</div>`;
}
const junkPoll = pagePoll("clean", 800, () => call("junk_state"), s => {
  JN.s = s;
  renderJunk("projects"); renderJunk("installers");
  return s.projects?.running || s.installers?.running;
});
async function loadJunk() { JN.keep = await call("keep_list"); renderKeep(); await junkPoll(); }
async function junkMove(kind) {
  if (JN.busy) return;
  const pick = JN.s[kind].items.filter(x => JN.sel[kind].has(x.path));
  if (!pick.length) return;
  const recent = pick.filter(x => x.recent).length;
  JN.busy = kind; renderJunk(kind);
  let ok = false;
  try {
    ok = !!(await modal({ title: `Move ${pick.length} ${kind === "projects" ? "folder" : "installer"}${pick.length === 1 ? "" : "s"} to the Recycle Bin?`, ok: "Recycle", danger: true,
      body: `${pick.slice(0, 6).map(x => x.path).join(", ")}${pick.length > 6 ? ` and ${pick.length - 6} more` : ""}. ${recent ? `${recent} changed in the last 7 days. ` : ""}${kind === "projects" ? "Your tools can build these again, but a project may need its install step first. " : ""}The space is free once you empty the Recycle Bin.` }));
    if (!ok) return;
    let n = 0, why = "";
    for (const x of pick) { const err = await call("junk_recycle", kind, x.path); if (err) why = `${base(x.path)}: ${err}`; else { n++; JN.sel[kind].delete(x.path); } }
    toast(why ? `${n} of ${pick.length} moved. ${why}` : `${n} moved to the Recycle Bin.`, why ? 6000 : 2600);
  } finally { JN.busy = null; renderJunk(kind); }
  await junkPoll();
}
function wireJunk() {
  for (const kind of ["projects", "installers"]) {
    const [bodySel, goSel] = JN_UI[kind];
    $(goSel).onclick = () => busy($(goSel), async () => {
      if (JN.s?.[kind]?.running) { await call("junk_cancel", kind); return; }
      const r = await call("junk_start", kind);
      if (r?.error) return toast(r.error);
      JN.sel[kind].clear(); await junkPoll();
    });
    $(bodySel).addEventListener("change", e => { const p = e.target.dataset.jn; if (!p) return; e.target.checked ? JN.sel[kind].add(p) : JN.sel[kind].delete(p); renderJunk(kind); });
    $(bodySel).addEventListener("click", async e => {
      const sh = e.target.closest("[data-jn-show]");
      if (sh) { if (!(await call("junk_reveal", kind, sh.dataset.jnShow))) toast("It isn't there any more."); return; }
      if (e.target.closest("[data-jn-go]")) junkMove(kind);
    });
  }
  $("#pj-add").onclick = e => busy(e.currentTarget, async () => { const p = await call("pick_folder"); if (!p) return; const err = await call("junk_root", p, true); if (err) toast(err); junkPoll(); });
  $("#pj-roots").addEventListener("click", e => { const b = e.target.closest("[data-pj-rm]"); if (b) busy(b, async () => { await call("junk_root", b.dataset.pjRm, false); junkPoll(); }); });
  $("#kl-add").onclick = e => busy(e.currentTarget, async () => { const p = await call("pick_folder"); if (!p) return; const err = await call("keep_add", p); if (err) return toast(err); JN.keep = await call("keep_list"); renderKeep(); loadClean(); });
  const addFile = $("#kl-add-file");
  if (addFile && typeof api?.keep_pick_file === "function") {
    addFile.onclick = e => busy(e.currentTarget, async () => {
      const err = await call("keep_pick_file");
      if (err === null) return;
      if (err) return toast(err);
      JN.keep = await call("keep_list");
      renderKeep();
      toast("File added to Never clean these.");
      loadClean();
    });
    addFile.hidden = false;
  }
  $("#kl-body").addEventListener("click", e => { const b = e.target.closest("[data-kl-rm]"); if (b) busy(b, async () => { JN.keep = await call("keep_remove", b.dataset.klRm); renderKeep(); loadClean(); }); });
}
// ---------- drive optimize ----------
const waitVisible = ms => new Promise(res => {
  if (!document.hidden) return setTimeout(res, ms);
  const on = () => { if (!document.hidden) { document.removeEventListener("visibilitychange", on); res(); } };
  document.addEventListener("visibilitychange", on);
});
let OP = { running: false, asking: false };
async function optimizeDrive(letter) {
  if (OP.running || OP.asking) return;
  OP.asking = true;
  let r = null;
  try {
    if (!await modal({ title: `Optimize drive ${letter}?`, body: "Windows' own tool runs in the background: seconds to minutes on an SSD, up to hours on a hard disk. Windows already does this on a schedule, so it's rarely needed.", ok: "Optimize" })) return;
    r = await call("optimize_start", letter);
  } finally { OP.asking = false; }
  if (r.error) return toast(r.error, 4200);
  OP = r; renderDisks(); optimizePoll();
}
async function optimizePoll() {
  try {
    while (OP.running) { await waitVisible(2000); OP = await call("optimize_state"); }
  } catch { OP.running = false; renderDisks(); return; }
  renderDisks();
  toast(OP.why ? `Drive ${OP.letter}: ${OP.why}` : `Drive ${OP.letter} is optimized.`, 4200);
}
// ---------- uninstall leftovers ----------
const loadLeftovers = pagePoll("pc", 10000, () => call("leftovers"), lo => {
  if (PC.lo && lo.items.length > PC.lo.items.length) loadInstalled();
  PC.lo = lo;
  renderLeftovers();
  return lo.waiting;
});
function renderLeftovers() {
  setVal($("#ia-left"), (PC.lo?.items || []).map(a => `<div class="lo-row"><div class="st-n"><b>${esc(a.name)} is gone, but its folder is still here</b><div class="muted small" title="${esc(a.folder)}">${esc(a.folder)} · ${fmtB(a.size)} · ${a.files.toLocaleString()} files</div></div>
    <div class="acts"><button class="btn sm ghost" data-lo-show="${esc(a.id)}">Open</button><button class="btn sm ghost" data-lo-keep="${esc(a.id)}">Keep</button><button class="btn sm" data-lo-bin="${esc(a.id)}">Recycle</button></div></div>`).join(""));
}

// ---------- PC tab: temperatures, network use, Windows events, installed apps, duplicate files ----------
const PC = { tpH: 24, nu: "today", ev: "7d", harmless: false, iaSort: "size", iaFind: "", ia: null, tpRev: 0, nuRev: 0, evRev: 0, evR: null, du: null, duRes: null, duRoot: null, duDrives: [], duShow: 40 };
const when = t => new Date(t * 1000).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" });
async function pcIcons(rows, redraw) {
  const need = [...new Set(rows.map(r => r.ico).filter(i => i && !(i in ICO)))];
  if (!need.length) return;
  const got = await call("app_icons", need) || {};
  for (const i of need) ICO[i] = got[i] || "";
  redraw();
}
function tpChart(r) {
  const p = r.points;
  if (p.length < 2) return `<div class="muted small">Lanes takes a reading every minute while it runs. The graph fills in from here.</div>`;
  const W = 600, H = 150, t0 = p[0][0], t1 = p[p.length - 1][0];
  const X = t => (t - t0) / Math.max(1, t1 - t0) * W, Yc = c => H - (Math.min(100, Math.max(20, c)) - 20) / 80 * H, Yp = v => H - Math.min(100, v) / 100 * H;
  const line = (i, Y, cls) => { const s = p.filter(x => x[i] != null).map(x => `${X(x[0]).toFixed(1)},${Y(x[i]).toFixed(1)}`).join(" "); return s ? `<polyline class="${cls}" points="${s}"/>` : ""; };
  const grid = [40, 60, 80].map(c => `<line class="grid" x1="0" x2="${W}" y1="${Yc(c)}" y2="${Yc(c)}"/>`).join("");
  const held = p.filter(x => x[4] != null && x[4] < 90).map(x => `<rect class="held" x="${(X(x[0]) - 1).toFixed(1)}" y="${H - 6}" width="3" height="6"/>`).join("");
  return `<div class="tp-chart"><div class="tp-y">${[100, 80, 60, 40, 20].map(c => `<span style="top:${Yc(c) / H * 100}%">${c}°</span>`).join("")}</div>
    <svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">${grid}<line class="hot" x1="0" x2="${W}" y1="${Yc(r.hot)}" y2="${Yc(r.hot)}"/>
      ${line(1, Yp, "cpu")}${line(3, Yp, "gl")}${line(5, Yc, "zone")}${line(2, Yc, "gpu")}${held}</svg>
    <div class="tp-axis"><span>${when(t0)}</span><span>${when(t1)}</span></div>
    <div class="tp-legend">${r.has.gpu ? `<span class="gpu"><i></i>GPU °C</span>` : ""}${r.has.zone ? `<span class="zone"><i></i>Board sensor °C</span>` : ""}
      ${r.has.load ? `<span class="gl"><i></i>GPU load %</span>` : ""}<span class="cpu"><i></i>CPU load %</span><span class="hotl"><i></i>${r.hot} °C: cards start slowing</span>
      ${r.has.limit ? `<span class="heldl"><i></i>CPU held back</span>` : ""}</div></div>`;
}
async function loadTemps() {
  const mine = ++PC.tpRev, r = await call("temps", PC.tpH), n = r.now;
  if (mine !== PC.tpRev) return;
  $("#tp-sub").textContent = r.gpu_name || "";
  if (!n) { $("#tp-body").innerHTML = `<div class="muted small">Lanes takes a reading every minute while it runs. Come back in a few minutes.</div>`; return; }
  const m = (label, val, tip, cls = "") => `<div class="dh-m ${cls}"${tip ? ` data-tip="${esc(tip)}"` : ""}><small>${label}</small><b>${val}</b></div>`;
  const span = r.span >= 3600 ? `${Math.round(r.span / 3600)} h` : `${Math.max(1, Math.round(r.span / 60))} min`;
  $("#tp-body").innerHTML = `<div class="tp-stats">
      ${m("GPU now", n[2] != null ? `${n[2]} °C` : "—", r.has.gpu ? "" : "This graphics card doesn't report its temperature to Windows.")}
      ${m(`GPU peak (${span})`, r.peak_gpu ? `${r.peak_gpu[0]} °C` : "—", r.peak_gpu ? `At ${when(r.peak_gpu[1])}` : "")}
      ${m(`GPU at ${r.hot} °C or more`, `${r.hot_min} min`, "Around this temperature most cards lower their clocks to protect themselves.", r.hot_min ? "warn" : "")}
      ${m("CPU held back", r.has.limit ? `${r.held_min} min` : "—", "Minutes Windows ran the CPU below 90% of its normal top speed, because of heat or power limits.", r.held_min > 10 ? "warn" : "")}
      ${r.has.zone ? m("Board sensor now", n[5] != null ? `${n[5]} °C` : "—", "A temperature the PC's firmware reports (an ACPI thermal zone). On many PCs it sits near the CPU.") : ""}
      ${m("CPU load now", `${n[1]}%`)}
    </div>${tpChart(r)}
    <div class="muted small">A reading every minute while Lanes runs, kept for 7 days. CPU core temperature needs a kernel driver, which Lanes never installs; Windows' own "CPU held back" shows when heat or power slowed it.</div>`;
}
async function loadNetUse(fresh = false) {
  const mine = ++PC.nuRev, body = $("#nu-body");
  $("#nu-sub").textContent = "";
  body.innerHTML = `<div class="muted small">Asking Windows…</div>`;
  const r = await call("net_use", PC.nu, fresh);
  if (mine !== PC.nuRev) return;
  if (r.error) { $("#nu-sub").textContent = ""; body.innerHTML = `<div class="muted small">${esc(r.error)}</div>`; return; }
  $("#nu-sub").textContent = `↓ ${fmtB(r.total.down)} · ↑ ${fmtB(r.total.up)} all apps`;
  const draw = () => {
    if (mine !== PC.nuRev) return;
    const top = r.apps[0]?.total || 1;
    body.innerHTML = (r.apps.length ? r.apps.slice(0, 30).map(a => `<div class="nu-row"${a.path ? ` title="${esc(a.path)}"` : ""}>${appIco(a)}<span class="st-n">${esc(a.name)}</span>
        <span class="st-s" data-tip="Downloaded">↓ ${fmtB(a.down)}</span><span class="st-s" data-tip="Uploaded">↑ ${fmtB(a.up)}</span><i class="st-bar" style="width:${a.total / top * 100}%"></i></div>`).join("")
      : `<div class="muted small">Windows has no data use recorded for this time.</div>`)
      + (r.apps.length > 30 || r.more ? `<div class="muted small st-more">${r.apps.length - 30 + r.more} more apps used less</div>` : "")
      + `<div class="muted small pc-foot">From Windows' own data-usage records, the same numbers as Settings › Network › Data usage. Every network adapter counted. Anti-cheat and Riot programs aren't listed.</div>`;
  };
  draw(); pcIcons(r.apps.slice(0, 30), draw);
}
const SEV = { serious: ["Serious", "bad"], check: ["Worth a look", "warn"], harmless: ["Harmless", ""] };
function renderEvents() {
  const r = PC.evR, body = $("#ev-body");
  if (!r) return;
  if (r.error) { body.innerHTML = `<div class="muted small">${esc(r.error)}</div>`; return; }
  const c = r.counts;
  $("#ev-sub").textContent = c.serious ? `${c.serious} serious · ${c.check} worth a look` : c.check ? `Nothing serious · ${c.check} worth a look` : "Nothing serious";
  const gs = r.groups.filter(g => PC.harmless || g.sev !== "harmless");
  body.innerHTML = (gs.length ? gs.slice(0, 60).map(g => `<div class="ev-row">
      <span class="chip ${SEV[g.sev][1]}">${SEV[g.sev][0]}</span>
      <div class="ev-t" data-tip="${esc(`${g.source}: ${g.sample || "no message"}`)}"><b>${esc(g.title)}</b><div class="muted small">${esc(g.what)}${g.fix ? ` <span class="ev-fix">${esc(g.fix)}</span>` : ""}</div></div>
      <div class="dh-m"><small>Times</small><b>${g.n}</b></div><div class="dh-m"><small>Last</small><b>${ago(g.last)}</b></div></div>`).join("")
    : `<div class="muted small">Windows logged no errors or warnings in this time.</div>`)
    + (!PC.harmless && c.harmless ? `<div class="muted small st-more">${c.harmless} kinds of harmless notes hidden</div>` : "")
    + (r.capped ? `<div class="muted small">Only the newest ${r.n.toLocaleString()} entries were read.</div>` : "");
}
async function loadEvents(fresh = false) {
  $("#ev-body").innerHTML = `<div class="muted small">Reading Windows' event log…</div>`;
  PC.evR = null; $("#ev-sub").textContent = "";
  const mine = ++PC.evRev, r = await call("win_events", PC.ev, fresh);
  if (mine !== PC.evRev) return;
  PC.evR = r;
  renderEvents();
}
const ymd = s => s ? new Date(+s.slice(0, 4), +s.slice(4, 6) - 1, +s.slice(6, 8)).toLocaleDateString() : "—";
function renderInstalled() {
  const r = PC.ia, body = $("#ia-body");
  if (!r) return;
  if (r.error) { $("#ia-sub").textContent = ""; setVal(body, `<div class="muted small">${esc(r.error)}</div>`); return; }
  $("#ia-sub").textContent = `${r.apps.length} apps · ${fmtB(r.total)}${r.measuring ? ` · measuring ${r.measuring} folders` : ""}${r.store_loading && !r.store_ok ? " · reading Store apps" : ""}`;
  const f = PC.iaFind.trim().toLowerCase();
  let apps = r.apps.filter(a => !f || `${a.name} ${a.publisher}`.toLowerCase().includes(f));
  apps = [...apps].sort(PC.iaSort === "name" ? (a, b) => a.name.localeCompare(b.name) : PC.iaSort === "date" ? (a, b) => (b.date || "").localeCompare(a.date || "") : (a, b) => (b.size || 0) - (a.size || 0));
  const size = a => a.size ? `<span${a.how === "installer" ? ` data-tip="The size the app gave Windows when it installed"` : a.how === "partial" ? ` data-tip="At least this much: the folder was too big to measure fully"` : ` data-tip="Its folder, measured by Lanes"`}>${fmtB(a.size)}</span>` : a.folder && r.measuring ? `<span class="muted">measuring…</span>` : `<span class="muted" data-tip="The app didn't tell Windows its size or folder">—</span>`;
  const html = (apps.length ? apps.map(a => `<div class="ia-row">${appIco(a)}<div class="st-n"><b>${esc(a.name)}</b><div class="muted small">${esc([a.publisher, a.version].filter(Boolean).join(" · "))}</div></div>
      <span class="st-s">${ymd(a.date)}</span><span class="st-s">${size(a)}</span>
      <div class="acts">${a.riot ? `<span class="muted small" data-tip="Lanes never touches Riot's apps or files.">Left alone</span>` : `<button class="btn sm ghost" data-ia-rep="${esc(a.id)}">Report</button>${a.folder && !a.store ? `<button class="btn sm ghost" data-ia-dir="${esc(a.id)}" aria-label="Open its folder" data-tip="Open its folder">${icon("folder")}</button>` : ""}
        ${a.can_uninstall ? `<button class="btn sm ghost" data-ia-un="${esc(a.id)}">Uninstall</button>` : `<span class="muted small" data-tip="${a.store ? "Windows needs this one" : "It has no uninstaller of its own. Windows Settings may still remove it."}">—</span>`}`}</div></div>`).join("")
    : `<div class="muted small">No app matches.</div>`)
    + `<div class="muted small pc-foot">${r.store_ok || r.store_loading ? "Some" : "Store apps couldn't be read this time. They and some"} Windows parts are listed in Windows Settings. <button class="link" id="ia-settings">Open Installed apps</button></div>`;
  if (body.dataset.v !== html) {
    const active = document.activeElement, ds = active?.dataset || {};
    const key = ["iaDir", "iaRep", "iaUn"].find(k => k in ds);
    setVal(body, html);
    if (key) $$("button", body).find(b => b.dataset[key] === ds[key])?.focus({ preventScroll: true });
  }
  pcIcons(apps.slice(0, 200), renderInstalledIcons);
}
function renderInstalledIcons() { if (tab === "pc") renderInstalled(); }
const loadInstalled = pagePoll("pc", 4000, () => call("installed_apps"), ia => {
  PC.ia = ia;
  renderInstalled();
  return ia.measuring || ia.store_loading;
});
function renderDupes() {
  const body = $("#du-body"), s = PC.du, res = PC.duRes;
  $("#du-go").innerHTML = s?.running ? `${icon("x")}Stop` : `${icon("search")}Find`;
  $("#du-sub").textContent = PC.duRoot ? `In ${PC.duRoot}` : "";
  if (s?.running) {
    body.innerHTML = s.phase === "list" ? `<div class="st-prog"><span class="spin"></span><div><b>Listing files · ${s.files.toLocaleString()}</b><div class="muted small st-cur">${esc(s.current)}</div></div></div>`
      : `<div class="st-prog"><span class="spin"></span><div><b>Comparing files that have the same size</b><div class="muted small">${fmtB(s.hashed)} of ${fmtB(s.to_hash)} read</div></div></div>
         <div class="st-track"><i style="width:${s.to_hash ? Math.min(100, s.hashed / s.to_hash * 100) : 0}%"></i></div>`;
    return;
  }
  if (!res) {
    body.innerHTML = s?.error ? `<div class="muted small">${esc(s.error)}</div>`
      : `<div class="muted small">Pick a drive or folder and press Find. Lanes compares file contents byte for byte, so only real copies are shown. It skips Windows' own folders, links, cloud files that aren't on this PC, and Riot's folders.</div>`;
    return;
  }
  const st = res.status, gs = res.groups, extra = gs.reduce((a, g) => a + g.size * (g.files.filter(f => !f.gone).length - 1), 0);
  const head = `<div class="du-sum"><b>${gs.length ? `${gs.length} sets of copies · ${fmtB(extra)} in extra copies` : "No duplicate files found"}</b>
    <span class="muted small">${st.files.toLocaleString()} files checked in ${esc(st.root)}${st.cancelled ? " · stopped early" : ""}${st.cloud ? ` · ${st.cloud.toLocaleString()} online-only files skipped` : ""}</span></div>`;
  const grp = (g, gi) => {
    const left = g.files.filter(f => !f.gone).length;
    return `<div class="du-group"><div class="du-gh"><b>${left} copies</b> · ${fmtB(g.size)} each · <span class="muted">${fmtB(g.size * (left - 1))} extra</span></div>
      ${g.files.map(f => { const i = f.path.lastIndexOf("\\"); return `<div class="du-file${f.gone ? " gone" : ""}">${icon("file")}<span class="st-n" title="${esc(f.path)}">${esc(f.path.slice(i + 1))}<small class="muted"> ${esc(f.path.slice(0, i))}</small></span>
        <span class="st-s" data-tip="Last changed">${new Date(f.mtime * 1000).toLocaleDateString()}</span>
        <span class="acts">${f.gone ? `<span class="muted small">moved</span>` : `<button class="btn sm ghost" data-du-show="${esc(f.path)}" aria-label="Show in File Explorer" data-tip="Show in File Explorer">${icon("external")}</button>
          <button class="btn sm ghost" data-du-bin="${esc(f.path)}" data-g="${gi}" ${left < 2 ? "disabled" : ""} data-tip="${left < 2 ? "The last copy always stays" : "Move this copy to the Recycle Bin"}">Recycle</button>`}</span></div>`; }).join("")}</div>`;
  };
  body.innerHTML = head + gs.slice(0, PC.duShow).map(grp).join("")
    + (gs.length > PC.duShow ? `<button class="btn sm ghost" id="du-more">Show ${Math.min(40, gs.length - PC.duShow)} more</button>` : "")
    + (st.more ? `<div class="muted small">${st.more} smaller sets not shown.</div>` : "")
    + `<div class="muted small pc-foot">Recycle moves one copy to the Recycle Bin, where you can put it back. Lanes checks the copies still match first, and the last copy always stays.</div>`;
}
const duPoll = pagePoll("pc", 700, async () => {
  const status = await call("dupes_status");
  const result = status?.done && !status.running && !status.error ? await call("dupes_result") : null;
  return { status, result };
}, ({ status, result }) => {
  PC.du = status; PC.duRes = result;
  if (status?.root && (!PC.duRoot || status.running)) PC.duRoot = status.root;
  renderDupes();
  return status?.running;
});
async function loadDupes() {
  const chosen = PC.duRoot, r = await call("storage_drives");
  if (chosen !== PC.duRoot || tab !== "pc") return;
  PC.duDrives = r.drives;
  if (!PC.duRoot) PC.duRoot = (PC.duDrives.find(d => /^c:/i.test(d.root)) || PC.duDrives[0])?.root || null;
  $("#du-drives").innerHTML = PC.duDrives.map(d => `<button data-v="${esc(d.root)}" data-tip="${esc(`${d.fs} · ${fmtB(d.used)} used`)}">${esc(d.root.replace(/\\$/, ""))}</button>`).join("");
  seg($("#du-drives"), PC.duRoot, v => { PC.duRoot = v; renderDupes(); });
  await duPoll();
}
async function confirmUninstall(id, name, protect=false) {
    if (id.startsWith("STORE|")) {
      if (!(await modal({ title: `Uninstall ${name}?`, body: "Windows removes this Store app and its settings for your account. You can install it again from the Store.", ok: "Uninstall", danger: true }))) return;
      toast(`Removing ${name}…`);
      const err = await call("app_uninstall", id);
      toast(err || `${name} is removed.`, 4200);
      return loadInstalled();
    }
    const ok = await modal({ title: `Uninstall ${name || "this app"}?`, body: protect ? "Lanes will first create and verify a new Windows restore point. If that fails, the uninstaller will not run." : "Its own uninstaller opens and asks its own questions. Windows may ask for permission first.", ok: "Uninstall", danger: true });
    if (!ok) return;
    const err = await call(protect ? "protected_remove" : "app_uninstall", id);
    toast(err || `${name || "The app"}'s uninstaller is open. The list updates when you come back here.`, 4200);
    if (!err) loadLeftovers();
}
async function detailedScan() {
  const button = $("#dx-scan"), box = $("#dx-results");
  button.disabled = true;
  box.textContent = "Reading Windows diagnostics… This can take up to two minutes.";
  try {
    const sections = Object.entries(await call("dx_scan"));
    box.innerHTML = sections.map(([title,rows]) => `<details><summary>${esc(title)} (${rows.length})</summary><ul>${rows.map(row => `<li>${esc(row)}</li>`).join("")}</ul></details>`).join("") || "DxDiag couldn't complete this scan. Try again later.";
  } catch { box.textContent = "Windows diagnostics unavailable."; }
  finally { button.disabled = false; }
}
function renderAdvice(m) {
  const box = $("#pc-advice");
  box.innerHTML = '<h3>Optimization suggestions</h3>' + (m.actions.map(([reason,label],i) =>
    `<div class="maker-line"><span>${esc(reason)}</span><button class="btn sm" data-advice="${i}">${esc(label)}</button></div>`).join("") ||
    '<div class="muted">No immediate memory, CPU or storage pressure in this sample.</div>') +
    '<div class="small muted">Refresh to sample again. You choose which changes to apply.</div>';
  box.onclick = e => {
    const b = e.target.closest("[data-advice]");
    if (b) { const [,,tab,sel] = m.actions[b.dataset.advice]; goTab(tab,sel); }
  };
}

function renderMachine(m) {
  renderAdvice(m);
  $("#machine-sub").textContent = [m.chassis,m.maker,m.model].filter(Boolean).join(" · ");
  const fields = [["Windows",m.windows],["Processor", m.cpu + " · " + m.threads + " threads · " + m.cpuLoad + "% in use"],
    ["Memory",m.ram + " GB · " + m.load + "% in use"], ...m.disks.map(d => [d.drive,d.free + " GB free of " + d.size + " GB"]), ...m.gpus.map(g => ["Graphics", g.name + (g.vram_gb ? " · " + g.vram_gb + " GB" : "")]),
    ["Motherboard",[m.board_maker,m.board].filter(Boolean).join(" ")],["BIOS", m.bios], ...m.devices.map(d => [d.kind, [d.maker, d.name].filter(Boolean).join(" ")])];
  $("#machine-body").innerHTML = '<dl class="hardware">' + fields.filter(([,v]) => v).map(([k,v]) =>
    `<div><dt class="small muted">${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join("") + "</dl>" +
    (m.devices.length ? "" : '<span class="small muted">No supported USB peripherals detected.</span>');
}
const verdictLabels = {replaced:"Replaced", turn_on:"Setup needed", partly:"Partial", keep:"Keep", needed:"Required", optional:"Optional"};
function renderMakers({rows, summary:s}) {
  $("#maker-sub").textContent = `${s.found} found · ${s.replaced} replaced · ${s.mb} MB in use`;
  const box = $("#maker-body");
  box.innerHTML = rows.map((r,i) => {
    const startup = r.startup.map((a,j) => `<div class="maker-line small">Startup · ${esc(a.name)} · ${a.on ? "On" : "Off"}
      ${a.locked || r.role === "needed" ? " (protected)" : `<button class="link" data-start="${j}">${a.on ? "Disable" : "Enable"} at startup${a.admin ? " (admin)" : ""}</button>`}</div>`).join("");
    const services = r.services.map(a => esc(a.display || a.name) + (a.running ? " (running)" : " (stopped)")).join(", ");
    return `<article class="maker-entry" data-row="${i}">
      <div class="maker-line"><strong>${esc(r.name)}</strong><span class="pill ${r.verdict === "replaced" ? "on" : r.verdict === "partly" ? "accent" : ""}">${verdictLabels[r.verdict]}</span>
      <span class="muted small">${esc(r.version)} · ${r.running ? r.mb+" MB" : "Not running"}</span></div>
      <p>${esc(r.why)} ${esc(r.note)}</p>
      ${services ? `<div class="muted small">Services · ${services}</div>` : ""}${startup}
      <div class="maker-line">${r.covers.map((f,j) => `<button class="btn sm ghost" data-feature="${j}">${esc(f.label)}${f.ready ? "" : " (inactive)"}</button>`).join("")}
      ${r.folder ? '<button class="btn sm" data-folder>Open folder</button>' : ""}
      ${r.settings_app ? '<button class="btn sm" data-settings>Windows apps</button>' : ""}
      ${r.uninstall_id && ["replaced","optional"].includes(r.verdict) ? '<button class="btn sm" data-remove>Uninstall</button>' : ""}</div>
    </article>`;
  }).join("") || '<p class="muted">No matching maker apps found.</p>';
  box.dataset.loaded = "yes";
  box.onclick = async e => {
    const b = e.target.closest("button");
    if (!b || b.disabled) return;
    const r = rows[b.closest("article").dataset.row], d = b.dataset;
    if ("feature" in d) { const f = r.covers[d.feature]; return goTab(f.tab, f.sel); }
    if ("settings" in d) return call("apps_settings");
    if ("folder" in d) { if (!await call("maker_folder", r.id)) toast("Folder unavailable."); return; }
    if ("remove" in d) return busy(b,()=>confirmUninstall(r.uninstall_id, r.name,true));
    if ("start" in d) {
      const a = r.startup[d.start];
      b.disabled = true;
      try {
        if (!await call("startup_set", a.id, !a.on)) toast("Windows didn't allow that change.");
        loadStartup(); refreshInventory();
      } finally { b.disabled = false; }
    }
  };
}
async function refreshInventory() {
  const btn = $("#machine-refresh");
  if (btn.disabled) return;
  btn.disabled = true;
  await Promise.all([["machine",renderMachine],["maker",renderMakers]].map(async ([id,render]) => {
    const box = $("#" + id + "-body");
    try { render(await call(id === "machine" ? id : "maker_apps")); }
    catch { box.textContent = "Unable to read this information. Try Refresh."; box.dataset.loaded = "no"; $("#" + id + "-sub").textContent = ""; }
  }));
  btn.disabled = false;
}

function loadPC() { window.loadControls(); refreshInventory(); loadTemps(); loadNetUse(); if (!PC.evR) loadEvents(); loadTune(); loadInstalled(); loadWinApps(); loadLeftovers(); loadDupes(); }
function wireControls() {
  let audio, plans;
  const add = (id, fn) => {
    const b = $(id);
    b.onclick = () => busy(b,fn).catch(e => toast(String(e.message || e),5000));
  };
  function drawEffects(items){
    const box=$("#effects-body");
    box.textContent=items.length?"":"No compatible effects found on the default input or output.";
    for(const item of items){
      const row=document.createElement("div");
      row.className="toolrow";
      row.append(item.label+(item.enabled?" · On":" · Off"));
      for(const undo of (item.undo?[false,true]:[false])){
        const btn=document.createElement("button");
        btn.className="btn sm";
        btn.textContent=undo?"Undo":item.enabled?"Turn off":"Turn on";
        btn.onclick=()=>busy(btn,async()=>{
          if(!await modal({title:item.label,body:"Lower the volume first. This change may affect other apps on the current device.",ok:btn.textContent}))return;
          drawEffects(await call("hardware_effects",item.key,item.enabled,undo));
          toast("Device setting verified.");
        }).catch(e=>toast(String(e.message||e)));
        row.append(btn);
      }
      box.append(row);
    }
  }
  add("#effects-read",async()=>{
    $("#effects-body").textContent="";
    drawEffects(await call("hardware_effects"));
  });
  function drawTone(data) {
    const box=$("#tone-body");
    box.textContent=data.name || "Default output";
    if(!Object.keys(data.rows).length) box.append(" · No adjustable hardware tone controls reported.");
    for(const [label,band] of Object.entries(data.rows)) {
      const row=document.createElement("div"), field=document.createElement("input");
      row.className="toolrow";
      field.type="number"; field.className="field"; field.style.width="90px";
      field.required=true; field.min=band.low; field.max=band.high; field.step=band.step;
      field.value=band.levels[0]; field.setAttribute("aria-label",label+" in dB");
      row.append(label+" · "+band.levels.join(" / ")+" dB",field);
      for (const undo of (band.undo?[false,true]:[false])) {
        const b=document.createElement("button");
        b.className="btn sm"; b.textContent=undo?"Undo":"Apply";
        b.onclick=()=>busy(b,async()=>{
          if(!undo && !field.reportValidity())return;
          const v=Number(field.value);
          if(!await modal({title:undo?"Restore "+label+"?":"Set "+label+" to "+v+" dB?",
            body:"Turn down the volume first. This changes all channels on "+data.name+".",ok:b.textContent}))return;
          drawTone(await call("speaker_tone",data.device,label,v,undo,band.levels));
          toast("Output levels verified.");
        }).catch(e=>toast(String(e.message||e),5000));
        row.append(b);
      }
      box.append(row);
    }
  }
  add("#tone-read",async()=>{ $("#tone-body").textContent="";drawTone(await call("speaker_tone")); });
  add("#gpu-read",async()=>{
    const box=$("#gpu-cards"), cards=await call("gpu_cards");
    box.textContent=cards.length?"":"No physical adapter reported by Windows.";
    for(const card of cards) {
      const row=document.createElement("div");
      row.className="toolrow";
      row.textContent=card.name+" · "+(card.load==null?"Load unavailable":card.load+"% load")+" · "+
        (card.used==null?"Usage unavailable":card.used.toFixed(2)+" GB used")+" · "+
        card.total.toFixed(2)+" GB dedicated · "+card.shared.toFixed(2)+" GB shared limit";
      box.append(row);
    }
  });
  const mode = () => $("#tool-mode").value;
  const options = (el, values) => el.replaceChildren(...values.map(([v,l]) => new Option(l,v)));
  const micMute = $("#profile-mic-mute");
  const micMuteOptions = micMute.querySelectorAll('input[type="radio"]');
  const micMissing = mic => !!mic && !audio?.devices.some(d=>d.kind===1 && d.id===mic);
  function chooseMic() {
    const mic = $("#in-device").value;
    const missing = micMissing(mic);
    $("#audio-save").disabled = !!missing;
    micMute.disabled = !mode() || !mic || !!missing || $("#audio-save").hidden;
    if (audio) $("#audio-note").textContent = missing ?
      "Saved microphone disconnected. Reconnect it and refresh, or choose another input before saving." :
      "Current output volume "+(audio.volume ?? "—")+"%. Lanes restores previous settings when the mode ends. Manual adjustments take priority.";
  }
  $("#in-device").onchange = () => {
    // Mute and gain consent is specific to the previously selected endpoint.
    for (const radio of micMuteOptions) radio.checked = radio.value === "keep";
    $("#profile-gain").value = "";
    chooseMic();
  };
  function choosePlan() {
    $("#tool-plan").value = plans?.selected[mode()] || "";
  }
  function chooseAudio() {
    const saved = audio?.profiles?.[mode()] || {};
    for (const [id,key] of [["#out-device","output"],["#in-device","input"]]) {
      const el = $(id), v = saved[key] || "";
      if (v && ![...el.options].some(o=>o.value===v)) el.add(new Option("Disconnected device",v));
      el.value=v;
    }
    $("#out-vol").value = saved.volume ?? "";
    $("#profile-gain").value = saved.gain ?? "";
    $("#profile-ceiling").value = saved.ceiling ?? "";
    $("#profile-calls").checked = !!saved.calls;
    const mute = saved.mic_mute === true ? "mute" : saved.mic_mute === false ? "unmute" : "keep";
    for (const radio of micMuteOptions) radio.checked = radio.value === mute;
    $("#audio-save").hidden = !audio || !mode();
    chooseMic();
  }
  $("#tool-mode").onchange = () => { choosePlan(); chooseAudio(); };
  let audioRev = 0, plansRev = 0;
  async function readAudio() {
    const mine = ++audioRev;
    audio = null;
    $("#audio-save").hidden = true;
    $("#audio-undo").hidden = true;
    chooseMic();
    $("#audio-note").textContent = "Checking audio devices…";
    try {
      const a = await call("audio_devices");
      if (mine !== audioRev) return;
      for (const [i,sel] of ["#out-device","#in-device"].entries()) {
        const selected = i ? a.input : a.output;
        options($(sel),[["","Keep current"], ...a.devices.filter(d=>d.kind===i).map(d=>[d.id,d.name+(d.id===selected?" · current":"")])]);
      }
      audio = a;
      $("#audio-undo").hidden=!audio.pending;
      chooseAudio();
    } catch { if (mine === audioRev) $("#audio-note").textContent="Audio controls unavailable. Check Windows sound settings."; }
  }
  async function readPlans() {
    const mine = ++plansRev;
    $("#plan-save").disabled = true;
    try {
      const p = await call("power_options");
      if (mine !== plansRev) return;
      plans = p;
      options($("#tool-plan"),[["","Mode default"],...Object.entries(plans.plans)]);
      $("#plan-note").textContent = "Current Windows plan · "+(plans.current || "Unavailable");
      $("#plan-save").disabled = false;
      choosePlan();
    } catch { if (mine === plansRev) $("#plan-note").textContent = "Windows power plans unavailable."; }
  }
  function history(rows) {
    const item = r => `<div class="toolrow"><b>${esc(r.host)}</b><span class="small muted">${esc(r.when)}</span><span>${!r.resolved?"Name resolution failed":r.mean==null?"No ICMP replies. Some hosts block ping.":`${r.mean} ms average · ${r.jitter ?? "—"} ms jitter · ${r.lost}/${r.sent} lost`}</span></div>`;
    $("#net-samples").innerHTML = rows.length ? item(rows[0])+(rows.length>1 ? "<details><summary>Earlier tests</summary>"+rows.slice(1).map(item).join("")+"</details>" : "") : "";
  }
  const loadPower=wirePower(call,add,mode,toast);
  window.loadControls = () => {
    const old = mode(), modes = S?.modes || [];
    options($("#tool-mode"),modes.map(m=>[m.name,m.name]));
    $("#tool-mode").value = old || S?.armed || modes[0]?.name || "";
    loadPower();
    readPlans();
    readAudio();
    call("connection_history").then(history);
    call("server_book").then(servers);
    renderMixer();
  };
  let gpuPath="";
  const labels={gaming:"Full Gaming",capture:"Record or stream",light:"Light touch"};
  const explainGame=()=>$("#game-explain").textContent={
    "":"Remove the path rule. Normal Gaming triggers still work.",
    gaming:"Use your Gaming settings when this exact program runs.",
    capture:"Keep capture and background apps running. Skip memory trimming, network limits, CPU calming and update pauses.",
    light:"Also leave the Gaming power boost, notifications, app priorities and queue alone. Your separate audio, power and display preferences still apply."
  }[$("#game-preset").value];
  $("#game-preset").onchange=explainGame;
  async function listRules(remove=null){
    const rules=await call("game_rules",remove), box=$("#game-rules");
    box.textContent=Object.keys(rules).length?"":"No saved game rules.";
    for(const [path,mode] of Object.entries(rules)){
      const b=document.createElement("button"), row=document.createElement("div");
      b.className="link";b.textContent="Remove";row.className="toolrow";row.style.overflowWrap="anywhere";
      row.append(labels[mode]+" · "+path,b);box.append(row);
      b.onclick=()=>busy(b,async()=>{
        if(!await modal({title:"Remove game rule?",body:path,ok:"Remove"}))return;
        await listRules(path);
        if(path===gpuPath.toLowerCase()){$("#game-preset").value="";explainGame();}
      }).catch(e=>toast(String(e.message||e)));
    }
  }
  $("#game-rules").parentElement.ontoggle=e=>{if(e.target.open)listRules().catch(e=>toast(String(e.message||e)));};
  add("#game-save",async()=>{
    const path=gpuPath, preset=$("#game-preset").value;
    if(!await modal({title:preset?"Use "+labels[preset]+"?":"Clear this rule?",body:path+" · This change also applies to a running Gaming session.",ok:"Save"}))return;
    await call("game_rule",path,preset);
    await listRules();toast(preset?"Game rule saved. Select Gaming to arm detection.":"Game rule cleared.");
  });
  let cap=null;
  function showCap(r){
    cap=r;
    $("#cap-editor").hidden=!r;
    $("#cap-status").textContent=r?r.profile+" · "+(r.fps==null?"Driver default":r.fps===0?"Limit off":r.fps+" FPS"):"";
    $("#cap-value").value=r?.fps||"";
    $("#cap-undo").hidden=!r?.undo;
  }
  add("#cap-read",async()=>{
    const file=gpuPath;
    showCap(null);
    try{ const r=await call("nvidia_limit",file);if(file===gpuPath)showCap(r); }
    catch(e){if(file===gpuPath)$("#cap-status").textContent=e.message||"Profile unavailable.";}
  });
  for(const name of ["save","off","undo"]){
    add("#cap-"+name,async()=>{
      const r=cap,file=gpuPath;
      if(!r || (name==="save" && !$("#cap-value").reportValidity()))return;
      const value=name==="save"?Number($("#cap-value").value):name==="off"?0:null;
      const title=name==="save"?"Limit to "+value+" FPS?":name==="off"?"Turn off frame limit?":"Restore the previous limit?";
      if(!await modal({title,body:"This saves a persistent NVIDIA driver setting for "+r.profile+" ("+r.app+"). Restart the application after changing it.",ok:"Confirm"}))return;
      if(file!==gpuPath||r!==cap)return;
      showCap(null);
      const result=await call("nvidia_limit",file,r.token,value,name==="undo");
      if(file===gpuPath)showCap(result);
      toast("NVIDIA profile verified.");
    });
  }
  function showGPU(item){
    if(!item)return;
    gpuPath=item.path;
    showCap(null);
      $("#game-preset").value=item.rule||"";explainGame();
    $("#gpu-options").hidden=false;
    $("#gpu-program").textContent=item.name;
    $("#gpu-program").title=item.path;
    $("#gpu-level").value=String(item.choice);
    $("#gpu-revert-wrap").hidden=!item.undo;
  }
  add("#gpu-select",async()=>showGPU(await call("gpu_choose")));
  for(const [btn,undo] of [["#gpu-write",false],["#gpu-revert",true]]){
    add(btn,async()=>{
      showGPU(await call("gpu_save",gpuPath,Number($("#gpu-level").value),undo));
      toast(undo?"Previous preference restored":"Preference saved. Restart the selected app.");
    });
  }
  function showLights(list){
    const box=$("#lamp-list");
    box.textContent=list.length?"":"No compatible RGB device reported by Windows.";
    for(const item of list){
      const row=document.createElement("div");
      row.className="toolrow";
      row.append(item.name);
      for(const reset of item.held?[false,true]:[false]){
        const b=document.createElement("button");
        b.className=reset?"link":"btn sm";
        b.textContent=reset?"Release to Windows":"Apply color";
        b.onclick=()=>busy(b,async()=>showLights(await call("device_lights",item.id,reset?null:$("#lamp-color").value))).catch(e=>toast(e.message||String(e)));
        row.append(b);
      }
      box.append(row);
    }
  }
  add("#lamp-find",async()=>showLights(await call("device_lights")));
  function servers(data){
    options($("#server-list"),[["","Saved game servers"],...Object.entries(data).map(([n,h])=>[h,n])]);
    $("#server-remove").disabled=true;
  }
  $("#server-list").onchange=e=>{
    if(e.target.value)$("#net-host").value=e.target.value;
    $("#server-remove").disabled=!e.target.value;
  };
  add("#server-save",async()=>{
    const h=$("#net-host").value.trim();
    const r=await modal({title:"Save server",body:"Enter a name for "+h+". A host may block ping even when the game is working.",fields:[{label:"Game and region"}],ok:"Save"});
    if(r && r[0]) servers(await call("server_book",r[0],h));
  });
  add("#server-remove",async()=>{
    const s=$("#server-list");
    if(s.value) servers(await call("server_book",s.selectedOptions[0].textContent,"",true));
  });
  add("#path-test",async()=>{
    const box=$("#path-results");
    box.textContent="Checking both routes and verifying TLS…";
    try{
      const result=await call("compare_paths");
      box.replaceChildren();
      for(const path of result.paths){
        const row=document.createElement("p");
        row.textContent=path.name+" · "+path.passed+"/3 verified · "+(path.ms==null?"No timing":path.ms+" ms median TCP connect")+" · Route cost "+path.metric;
        box.append(row);
      }
      box.append((result.default?"Windows used "+result.default+". ":"")+result.note);
    }catch{
      box.textContent="Could not compare stable paths. Check both adapters, DNS and VPN status, then retry.";
    }
  });
  let watchId=0,watchTimer,watchEnd;
  const watchButton=$("#path-watch"),stopButton=$("#path-stop"),watchOptions=$("#path-watch-options");
  const stopWatch=()=>{
    ++watchId;
    clearTimeout(watchTimer);
    clearTimeout(watchEnd);
    watchOptions.disabled=false;
    watchButton.disabled=false;
    if(document.activeElement===stopButton)watchButton.focus();
    stopButton.hidden=true;
  };
  watchButton.onclick=()=>{
    if(watchButton.disabled)return;
    const id=++watchId,start=performance.now(),history=$("#path-history"),summary=$("#path-summary");
    const local=$("#path-watch-local").checked;
    const verified=local?" reported gateway reachable":" verified";
    let count=0,passed=0,last=null,failedAt=null;
    history.replaceChildren();
    summary.textContent=local?"Reading the Windows IPv4 gateway…":"Checking the Windows route…";
    watchOptions.disabled=true;
    watchButton.disabled=true;
    stopButton.hidden=false;
    stopButton.focus();
    function complete(){
      if(watchId!==id)return;
      stopWatch();
      summary.textContent=count?passed+"/"+count+verified+" · Watch complete":"No checks completed.";
    }
    stopButton.onclick=()=>{
      if(id!==watchId || stopButton.hidden)return;
      stopWatch();
      summary.textContent=count?passed+"/"+count+verified+" · Stopped":"Stopped";
    };
    watchEnd=setTimeout(complete,90000);
    async function sample(){
      if(id!==watchId)return;
      if(performance.now()-start>=90000)return complete();
      let r;
      try{r=await (local?api.observe_gateway():api.observe_path());}catch{r=null;}
      if(id!==watchId)return;
      const t=performance.now(),elapsed=Math.floor((t-start)/1000);
      if(t-start>=90000)return complete();
      if(local && r?.state==="busy"){
        summary.textContent="Waiting for the previous gateway check to finish…";
        watchTimer=setTimeout(sample,1000);
        return;
      }
      const online=local?r?.state==="reachable":r?.online===true;
      const offline=local?r?.state==="unreachable":r?.online===false;
      let path="Check unavailable";
      if(r && local){
        const state=online?"Gateway reachable":offline?"Gateway unreachable":"Gateway state unknown";
        path=r.name?r.name+" · "+state:state;
      }else if(r){
        path=online?(r.name||"Connected · adapter unknown"):"Test site unreachable";
      }
      count++;
      if(online)passed++;
      let detail="";
      if(online && failedAt!==null){
        detail=(local?" · First reachable reading since failure: ":" · First successful check after ")+Math.round((t-failedAt)/1000)+" s";
        failedAt=null;
      }else if(offline && failedAt===null)failedAt=t;
      if(path!==last || detail){
        const line=document.createElement("p");
        line.textContent=elapsed+" s · "+path+detail;
        history.prepend(line);last=path;
      }
      summary.textContent=passed+"/"+count+verified+" · "+path+(!local && online?" · "+r.ms+" ms TCP":"")+" · "+Math.max(0,90-elapsed)+" s left";
      watchTimer=setTimeout(sample,4000);
    }
    sample();
  };
  document.addEventListener("visibilitychange",()=>{
    if(document.hidden && !stopButton.hidden)stopButton.click();
  });
  window.addEventListener("pagehide",()=>{
    if(!stopButton.hidden)stopButton.click();
  });
  watchOptions.hidden=false;
  watchButton.hidden=false;
  add("#route-check",async()=>{
    const box=$("#route-status");
    box.textContent="Checking active gateways...";
    try {
      const r=await call("check_failover");
      box.textContent=r.note;
      if(r.ready && await modal({title:"Change temporary route priority?",body:r.note+" Windows will ask again. Active connections may drop. Avoid during VPN or remote access.",ok:"Review repair",danger:true})){
        box.textContent=(await call("check_failover",true)).note;
      }
    } catch(e){box.textContent="Unable to verify routes. Check Windows network settings.";}
  });
  add("#adapter-check",async()=>{
    const list=await call("link_details"), box=$("#adapter-list");
    const gateways=list.flatMap(a=>a.gateway);
    const duplicate=gateways.some((g,i)=>g && gateways.indexOf(g)!==i);
    box.innerHTML=(duplicate?"<p>Two interfaces use the same gateway. Check priority and VPN settings before changing a route.</p>":"")+
      list.map(a=>`<p><b>${esc(a.adapter)}</b> · ${esc(a.speed)} · MTU ${esc(a.mtu)} · metric ${esc(a.metric)}<br>Gateway ${esc(a.gateway.join(", ")||"unavailable")} · DNS ${esc(a.dns.join(", ")||"unavailable")}</p>`).join("") || "No active IPv4 interfaces.";
  });
  const privacyBox=$("#privacy-events");
  let privacyRead=0;
  function hideHistory(){privacyRead++;privacyBox.replaceChildren();}
  $("#privacy-hide").onclick=hideHistory;
  privacyBox.parentElement.ontoggle=e=>{if(!e.target.open)hideHistory();};
  add("#privacy-read",async()=>{
    const n=++privacyRead;
    privacyBox.replaceChildren();
    const groups=await call("recent_access");
    if(n!==privacyRead)return;
    for(const group of groups){
      const heading=document.createElement("h4");
      heading.textContent=group.label;
      privacyBox.append(heading);
      if(!group.entries.length)privacyBox.append(group.available?"No recent records found.":"History unavailable.");
      for(const item of group.entries){
        const row=document.createElement("p");
        row.style.overflowWrap="anywhere";
        row.textContent=item.start+" · "+item.app+(item.ended?"":" · No end recorded");
        privacyBox.append(row);
      }
    }
  });
  add("#permission-check",async()=>{
    const settings=["microphone","webcam","location","contacts","calendar","appdiagnostics"];
    const data=await call("privacy_report");
    const box=$("#permission-details");
    box.replaceChildren();
    for(const [i,label] of ["Microphone","Camera","Location","Contacts","Calendar","App diagnostics"].entries()){
      const row=document.createElement("div"), link=document.createElement("button");
      row.className="toolrow";
      link.className="link";
      link.dataset.link="ms-settings:privacy-"+settings[i];
      link.textContent="Review in Windows";
      row.append(label+" · "+data[label],link);
      box.append(row);
    }
  });
  wireStudio(call,mode,add);
  function showStale(rows){
    const box=$("#stale-list");
    box.textContent=rows.length?"":"No missing startup programs found in the local folders checked.";
    for(const item of rows){
      const row=document.createElement("div"),b=document.createElement("button");
      row.className="toolrow";b.className="btn sm";b.textContent="Disable startup";
      b.onclick=()=>busy(b,async()=>{
        if(!await modal({title:"Disable startup for "+item.name+"?",body:"The referenced program appears to be missing. You can reverse this in Settings under Startup. No files will be deleted.",ok:"Disable"}))return;
        showStale(await call("startup_leftovers",item.token));
        toast("Disabled startup for "+item.name);
      }).catch(()=>{});
      row.append(item.name,b);box.append(row);
    }
  }
  add("#stale-check",async()=>showStale(await call("startup_leftovers")));
  async function orphanTasks(token=null) {
    const box=$("#task-list");
    box.textContent="Verifying tasks…";
    try {
      const list=await call("stale_tasks",token);
      box.textContent=list.length?"":"No eligible tasks found.";
      for (const t of list){
        const row=document.createElement("div"), b=document.createElement("button");
        row.className="toolrow";row.style.overflowWrap="anywhere";
        b.className="btn sm";b.textContent=t.enabled?"Disable":"Undo disable";
        row.append(t.name+" · "+t.exe,b);box.append(row);
        if(!t.enabled){
          const remove=document.createElement("button");
          remove.className="btn sm danger";remove.textContent="Back up and remove";
          remove.onclick=()=>busy(remove,async()=>{
            if(!await modal({title:"Remove disabled task "+t.name+"?",danger:true,ok:"Back up and remove",
              body:"Lanes will verify an XML backup first. This deletes the scheduled task. Restoration requires importing the XML in Task Scheduler. Program files stay untouched."}))return;
            const path=await call("delete_disabled_task",t.token);
            $("#task-backup").textContent="Removed "+t.name+". Backup saved to "+path;
            await orphanTasks();
          }).catch(e=>toast(String(e.message||e),5000));
          row.append(remove);
        }
        b.onclick=()=>busy(b,async()=>{
          if(!await modal({title:(t.enabled?"Disable ":"Re-enable ")+t.name+"?",
            body:t.enabled?"Lanes will keep the task and stop it running. No files will be removed.":"The task can run again on schedule if its program returns. Only continue if you trust the path.",ok:b.textContent}))return;
          await orphanTasks(t.token);
          toast(t.enabled?"Task disabled.":"Task re-enabled.");
        }).catch(e=>toast(String(e.message||e),5000));
      }
    }catch(e){box.textContent="Could not verify task status. Check Windows Task Scheduler.";throw e;}
  }
  add("#task-scan",()=>orphanTasks());
  add("#left-scan",async()=>{
    const box=$("#left-results");box.textContent="Checking registered paths…";
    try {
      const rows=await call("inspect_leftovers");
      box.innerHTML=rows.map(r=>`<p><b>${esc(r.kind)}</b> · ${esc(r.name)}</p>`).join("")||"No missing executable found in the local paths checked.";
    } catch {box.textContent="Windows did not return the full list. Nothing changed.";}
  });
  let mixer;
  function renderMixer(){
    if(!mixer)return;
    const saved=mixer.saved[mode()]||{}, apps=[...new Set([...Object.keys(mixer.current),...Object.keys(saved)])].sort();
    const box=$("#mix-apps");
    box.innerHTML=apps.map((name,i)=>`<label class="toolrow"><span>${esc(name)}</span>
      <span class="small muted">${mixer.current[name]==null?"Not playing":"Now "+mixer.current[name]+"%"}</span>
      <input type="number" min="0" max="100" step="1" aria-label="${esc(name)} volume" class="field" style="width:84px" placeholder="Keep" value="${esc(saved[name]??"")}">
      <button class="btn sm" data-mix="${i}">Save</button></label>`).join("") || "Play audio in an app and refresh the list.";
    box.onclick=async e=>{
      const b=e.target.closest("[data-mix]");if(!b)return;
      const field=b.previousElementSibling;
      if(!field.reportValidity())return;
      const name=apps[+b.dataset.mix],m=mode(),value=field.value===""?null:Number(field.value);
      await busy(b,async()=>{await call("mix_save",m,name,value);const prefs=mixer.saved[m]??={}; if(value==null) delete prefs[name]; else prefs[name]=value;toast("Mixer saved for "+m);renderMixer();});
    };
  }
  add("#mix-refresh",async()=>{mixer=await call("mix_apps");renderMixer();});
  $("#tool-mode").addEventListener("change",renderMixer);
  $("#ck-body").addEventListener("click",async e=>{
    const b=e.target.closest("[data-display-update]");if(!b)return;
    const ok=await modal({title:"Install this display driver?",body:b.dataset.title+". Close games and save your work. The display may go blank and a restart may be required. Lanes checks Windows Update again and requires a new restore point.",ok:"Continue",danger:true});
    if(ok) await busy(b,async()=>toast(await call("install_display",b.dataset.displayUpdate,Number(b.dataset.rev)),7000));
  });

  add("#plan-save",async()=>{
    const v=$("#tool-plan").value, m=mode();
    await call("power_save",m,v); plans.selected[m]=v; toast("Power plan saved for "+m);
  });
  add("#audio-save",async()=>{
    if (!audio || micMissing($("#in-device").value)) return;
    const m=mode(), fields=["#out-vol","#profile-gain","#profile-ceiling"].map(id=>$(id));
    if(!fields.every(field=>field.reportValidity()))return;
    const [vol,gain,ceiling]=fields.map(field=>field.value===""?null:Number(field.value));
    const output=$("#out-device").value, mic=$("#in-device").value, calls=$("#profile-calls").checked;
    if(gain!==null && !mic)return toast("Select a microphone for this gain.");
    if(calls && !mic && !output)return toast("Choose a device for calls.");
    const choice = [...micMuteOptions].find(radio => radio.checked)?.value;
    const mute = choice === "mute" ? true : choice === "unmute" ? false : null;
    if(mute!==null && !mic)return toast("Select a microphone for this mute setting.");
    if(gain!==null || calls || ceiling!==null || mute!==null) {
      const micNote = mute === null ? "The microphone mute state stays unchanged." :
        mute ? "Lanes will mute the selected microphone." : "Lanes will unmute the selected microphone.";
      if(!await modal({title:"Save audio for "+m+"?",body:"The next time this activity starts, these changes may affect calls and other playing apps. "+micNote,ok:"Save"}))return;
    }
    await call("audio_save",m,output,mic,vol,gain,calls,ceiling,mute);
    await readAudio(); toast("Audio saved for "+m);
  });
  add("#audio-refresh",readAudio);
  add("#audio-undo",async()=>{await call("audio_retry"); await readAudio();});
  add("#mic-test",async()=>{
    const note=$("#mic-result");
    note.textContent="Speak into your current Windows microphone. No recording is saved.";
    try {
      const v=await call("microphone_peak");
      note.textContent=v ? "Peak level · "+v+"%" : "No signal detected. Check mute and Windows mic permissions.";
    } catch {note.textContent="The microphone meter is unavailable.";}
  });
  add("#link-run",async()=>{
    const note=$("#route-note");
    note.textContent="Checking routes and sending pings…";
    try {
      const r=await call("connection",$("#net-host").value);
      note.textContent=(r.routes.length>1?"Multiple default routes can be normal with VPNs. ":"")+(r.routes.map(d=>d.adapter+" via "+d.gateway+" (metric "+d.metric+")").join(" · ") || "No default IPv4 route found.");
      history(r.history);
    } catch {note.textContent="Could not finish the test. Check the hostname and connection.";}
  });
  add("#dns-clear",async()=>{
    if(await modal({title:"Clear Windows DNS cache?",body:"Windows will look up cached names again. Adapter and DNS server settings stay unchanged.",ok:"Clear cache"}))
      toast(await call("dns_flush")?"DNS cache cleared. Retest the connection.":"Windows could not clear the DNS cache.");
  });
  call("thermal_panel").then(ok=>$("#thermal-panel").hidden=!ok).catch(()=>{});
  add("#thermal-open",async()=>{await call("thermal_panel",true);});
  function renderInput(r){
    const box=$("#input-fields");
    box.replaceChildren();
    for(const [key,label] of Object.entries({primary:"Primary button",lines:"Wheel scroll",repeat:"Key repeat speed",delay:"Key repeat delay"})){
      const row=document.createElement("div"), select=document.createElement("select");
      row.className="toolrow";
      select.className="field";
      select.setAttribute("aria-label",label);
      let items=key==="primary"?["Left","Right"]:key==="delay"?["Shortest","Short","Long","Longest"]:Array.from({length:key==="repeat"?32:101},(_,n)=>String(n)+(key==="lines"?" lines":""));
      items.forEach((name,n)=>select.add(new Option(name,String(n))));
      if(key==="lines")select.add(new Option("One page","4294967295"));
      select.value=String(r.values[key]);
      if(!select.value)select.add(new Option(String(r.values[key]),String(r.values[key]),true,true));
      row.append(label,select);
      for(const undo of r.undo.includes(key)?[false,true]:[false]){
        const b=document.createElement("button");
        b.className=undo?"link":"btn sm";
        b.textContent=undo?"Undo":"Apply";
        b.onclick=()=>busy(b,async()=>{
          if(key==="primary" && !await modal({title:"Switch primary button?",body:"This changes which button clicks and selects throughout Windows. Use your new primary button for Undo.",ok:"Switch"}))return;
          renderInput(await call("input_options",key,Number(select.value),undo));
        }).catch(()=>{});
        row.append(b);
      }
      box.append(row);
    }
  }
  add("#input-read",async()=>renderInput(await call("input_options")));
  let onboard, rules;
  window.displayedOnboardProfile=()=>$("#onboard-options").hidden ? null : onboard;
  function showRule(){
    if(!rules)return;
    const mode=$("#slot-mode").value, item=rules.saved[mode];
    $("#slot-clear").disabled=!item;
    $("#slot-retry").hidden=!rules.pending;
    $("#slot-state").textContent=(item?item.device[2]+(item.desktop?" · "+item.dpi+" DPI · "+item.hz+" Hz":" · Slot "+item.slot):"No saved rule for "+mode)+
      (rules.pending&&!rules.manual?" · Restore pending until activity ends.":"")+" "+rules.note;
  }
  let desktopTarget=null;
  function resetDesktop(){
    desktopTarget=null;
    for(const id of ["dpi","hz","save"])$("#desktop-"+id).disabled=true;
    $("#desktop-dpi").value="";
    $("#desktop-hz").replaceChildren();
  }
  $("#slot-mode").onchange=()=>{resetDesktop();showRule();};
  add("#desktop-read",async()=>{
    resetDesktop();
    const mode=$("#slot-mode").value;
    const result=await call("onboard_profiles");
    drawProfiles(result);
    if(result.profile?.mode!==2)return toast("Choose Desktop control above and switch first.");
    const values=await call("desktop_rule",mode,result.profile);
    if(mode!==$("#slot-mode").value)return;
    desktopTarget=result.profile;
    const saved=rules?.saved?.[mode];
    $("#desktop-dpi").value=saved?.desktop?saved.dpi:values.dpi;
    options($("#desktop-hz"),values.choices.map(n=>[String(n),n+" Hz"]));
    $("#desktop-hz").value=String(saved?.desktop?saved.hz:values.hz);
    for(const id of ["dpi","hz","save"])$("#desktop-"+id).disabled=false;
    showRule();
    $("#slot-state").append(" · Current mouse: "+values.dpi+" DPI · "+values.hz+" Hz");
  });
  add("#desktop-save",async()=>{
    const mode=$("#slot-mode").value, target=desktopTarget;
    const dpi=$("#desktop-dpi").valueAsNumber,hz=Number($("#desktop-hz").value);
    if(!target||!Number.isInteger(dpi)||!hz)return toast("Read the mouse and select both values.");
    if(await modal({title:"Save desktop settings for "+mode+"?",body:target.device[2]+" will use "+dpi+" DPI and "+hz+" Hz next time this activity starts. This replaces the activity’s previous mouse rule.",ok:"Save rule"})){
      await loadRules("desktop_rule",mode,target,dpi,hz);
    }
  });
  async function loadRules(action="slot_rules",...args){
    const sel=$("#slot-mode"), current=sel.value;
    rules=await call(action,...args);
    if(action!=="desktop_rule")resetDesktop();
    options(sel,rules.modes.map(m=>[m,m]));
    if(rules.modes.includes(current))sel.value=current;
    showRule();
  }
  add("#slot-load",()=>loadRules());
  add("#slot-clear",()=>loadRules("slot_rules",$("#slot-mode").value));
  add("#slot-retry",async()=>{await loadRules("slot_restore");drawProfiles(await call("onboard_profiles"));});
  add("#slot-save",async()=>{
    const slot=Number($("#onboard-slot").value), m=$("#slot-mode").value, selected=onboard;
    if(!selected?.enabled?.includes(slot))return toast("Read profiles and select an enabled onboard slot first.");
    if(await modal({title:"Use slot "+slot+" for "+m+"?",body:"This can change buttons, DPI and polling rate when the activity starts. Keep a backup input device available.",ok:"Save rule"}))
      await loadRules("slot_rules",m,slot,selected);
  });
  loadRules().catch(()=>$("#slot-state").textContent="Refresh to check rules.");
  function drawProfiles(r){
    resetDesktop();
    onboard=r.profile;
    $("#onboard-options").hidden=!onboard.mode;
    $("#onboard-undo-wrap").hidden=!r.undo;
    $("#onboard-note").textContent=onboard.mode?onboard.enabled.length+" enabled of "+onboard.count+" slots · "+(onboard.mode===1?"Slot "+onboard.slot:"Desktop control")+" active":whyNot();
    if(!onboard.mode)return;
    options($("#onboard-slot"),[["0","Desktop control"],...onboard.enabled.map(n=>[String(n),"Onboard slot "+n])]);
    $("#onboard-slot").value=String(onboard.slot||0);
  }
  for(const [id,compare] of [["#slot-backup",false],["#slot-compare",true]]){
    add(id,async()=>{
      const slot=Number($("#onboard-slot").value);
      if(!onboard?.enabled?.includes(slot))return toast("Select an enabled slot first.");
      const out=$("#backup-result");
      out.textContent="Reading the slot twice and checking its checksum…";
      try{
        const r=await call("mouse_snapshot",onboard,slot,compare);
        out.textContent="Slot "+r.slot+" · "+(compare?(r.same?"Matches backup":"Different from backup"):"Backup verified")+" · "+r.path;
      }catch(e){out.textContent="Could not verify slot "+slot+". Read profiles and check the backup.";throw e;}
    });
  }
  add("#onboard-read",async()=>{
    $("#onboard-options").hidden=true;
    $("#onboard-note").textContent="Reading onboard memory…";
    try{ drawProfiles(await call("onboard_profiles")); }
    catch{ $("#onboard-note").textContent=MOUSE_WHO&&!MOUSE_WHO.reads?whyNot():"Couldn't read the profiles. Close other mouse apps and try again."; }
  });
  for(const [id,undo] of [["#onboard-apply",false],["#onboard-undo",true]]){
    add(id,async()=>{
      const n=Number($("#onboard-slot").value);
      if(!await modal({title:"Switch mouse profile?",body:"Existing settings may change your buttons, DPI and polling rate. Have another input device available. No profile data will be rewritten.",ok:undo?"Undo":"Switch"}))return;
      drawProfiles(await call("onboard_profiles",onboard,n?1:2,n||null,undo));
      await window.readRate();
    });
  }
  add("#check-sensors",async()=>{
    $("#sensor-grid").replaceChildren();
    $("#sensor-note").textContent="Reading PC sensors…";
    let d;
    try{ d=await call("platform_sensors"); }
    catch{ $("#sensor-note").textContent="Could not read sensors. Refresh and try again.";return; }
    const rows=Object.entries(d);
    const hasRpm=rows.some(([key,value])=>!key.toLowerCase().includes("target") && /\bRPM\b/i.test(value));
    $("#sensor-note").textContent=rows.length?(hasRpm?"Current readings · Fan targets are requested speeds.":"Measured fan RPM unavailable. Fan targets are requested speeds."):"No readings available from the current drivers or local sensor providers.";
    $("#sensor-grid").innerHTML=rows.map(([k,v])=>"<div><dt class='small muted'>"+esc(k)+"</dt><dd>"+esc(v)+"</dd></div>").join("");
  });
  add("#float-perf",()=>call("performance_window"));
  $$("[data-native]").forEach(b=>b.onclick=()=>call("open_link",b.dataset.native));
  function rate(r) {
    $("#poll-box").hidden=!r.current;
    if(!r.current) return;
    options($("#poll-rate"),r.choices.map(hz=>[hz,hz+" Hz"]));
    $("#poll-rate").value=r.current;
    $("#poll-undo").hidden=!r.undo;
    $("#poll-now").textContent=r.current+" Hz";
  }
  window.readRate=async()=>{ $("#poll-box").hidden=true; rate(await call("polling_rate")); };
  add("#poll-set",async()=>rate(await call("polling_rate",Number($("#poll-rate").value))));
  add("#poll-undo",async()=>rate(await call("polling_rate",null,true)));
}

function wirePC() {
  wireControls();
  $("#dx-scan").onclick = detailedScan;
  $("#machine-refresh").onclick = refreshInventory;
  seg($("#tp-span"), String(PC.tpH), v => { PC.tpH = +v; loadTemps(); });
  seg($("#nu-span"), PC.nu, v => { PC.nu = v; loadNetUse(); });
  seg($("#ev-span"), PC.ev, v => { PC.ev = v; loadEvents(); });
  seg($("#ia-sort"), PC.iaSort, v => { PC.iaSort = v; renderInstalled(); });
  $("#ev-harmless").onchange = e => { PC.harmless = e.target.checked; renderEvents(); };
  $("#ev-open").onclick = () => call("event_viewer");
  $("#ia-find").addEventListener("input", e => { PC.iaFind = e.target.value; renderInstalled(); });
  $("#ia-body").addEventListener("click", e => {
    const b = e.target.closest("button"); if (!b) return;
    if (b.id === "ia-settings") return busy(b, () => call("apps_settings"));
    const d = b.closest("[data-ia-dir]");
    if (d) return busy(d, async () => { if (!(await call("app_folder", d.dataset.iaDir))) toast("That folder isn't there any more."); });
    const rep = b.closest("[data-ia-rep]");
    if (rep) return openReport(rep.dataset.iaRep, PC.ia.apps.find(x => x.id === rep.dataset.iaRep)?.name || "App");
    const u = b.closest("[data-ia-un]");
    if (!u) return;
    const a = PC.ia.apps.find(x => x.id === u.dataset.iaUn);
    return busy(u, () => confirmUninstall(u.dataset.iaUn, a?.name));
  });
  $("#ia-left").addEventListener("click", e => {
    const b = e.target.closest("[data-lo-show],[data-lo-keep],[data-lo-bin]");
    if (!b) return;
    busy(b, async () => {
      const id = b.dataset.loShow || b.dataset.loKeep || b.dataset.loBin, a = PC.lo.items.find(x => x.id === id);
      if (b.dataset.loShow) { if (!(await call("leftover_open", id))) toast("That folder isn't there any more."); return; }
      if (b.dataset.loKeep) { await call("leftover_keep", id); return loadLeftovers(); }
      if (!(await modal({ title: `Move ${a.name}'s folder to the Recycle Bin?`, body: `${a.folder}. It may still hold your settings or saved files, so look first if you're unsure. Windows may ask for permission.`, ok: "Recycle", danger: true }))) return;
      const err = await call("leftover_recycle", id);
      toast(err || `${a.name}'s folder is in the Recycle Bin.`, 4200);
      loadLeftovers();
    });
  });
  $("#du-pick").onclick = e => busy(e.currentTarget, async () => { const p = await call("pick_folder"); if (p) { PC.duRoot = p; loadDupes(); } });
  $("#du-go").onclick = () => busy($("#du-go"), async () => {
    if (PC.du?.running) { await call("dupes_cancel"); return; }
    if (!PC.duRoot) return toast("Pick a drive or folder first.");
    const r = await call("dupes_start", PC.duRoot, +$("#du-min").value);
    if (r?.error) return toast(r.error);
    PC.duRes = null; PC.duShow = 40; PC.du = r; renderDupes(); duPoll();
  });
  $("#du-body").addEventListener("click", e => {
    if (e.target.closest("#du-more")) { PC.duShow += 40; return renderDupes(); }
    const sh = e.target.closest("[data-du-show]");
    if (sh) return busy(sh, async () => { if (!(await call("dupes_reveal", sh.dataset.duShow))) toast("That file isn't there any more."); });
    const b = e.target.closest("[data-du-bin]");
    if (!b) return;
    busy(b, async () => {
      const p = b.dataset.duBin, name = p.slice(p.lastIndexOf("\\") + 1);
      const ok = await modal({ title: `Move ${name} to the Recycle Bin?`, body: `${p}\n\nThe other copies stay. You can put this one back from the Recycle Bin.`, ok: "Recycle", danger: true });
      if (!ok) return;
      const err = await call("dupes_recycle", p);
      if (err) return toast(err, 4200);
      toast(`${name} is in the Recycle Bin.`);
      await duPoll();
    });
  });
}

// ---------- storage map ----------
const ST = { drives: [], root: null, parts: [], view: null, scans: {}, revision: 0, drivesRev: 0 };
function squarify(vals, x, y, w, h) {
  const total = vals.reduce((a, b) => a + b, 0), out = [];
  if (!total || w <= 0 || h <= 0) return out;
  const areas = vals.map(v => v * w * h / total);
  let i = 0;
  while (i < areas.length) {
    const short = Math.min(w, h), row = [areas[i]];
    const worst = r => { const s = r.reduce((a, b) => a + b, 0); return Math.max(short * short * Math.max(...r) / (s * s), s * s / (short * short * Math.min(...r))); };
    let j = i + 1;
    while (j < areas.length && worst([...row, areas[j]]) <= worst(row)) row.push(areas[j++]);
    const s = row.reduce((a, b) => a + b, 0);
    if (w >= h) { const cw = s / h; let cy = y; row.forEach(a => { out.push([x, cy, cw, a / cw]); cy += a / cw; }); x += cw; w -= cw; }
    else { const rh = s / w; let cx = x; row.forEach(a => { out.push([cx, y, a / rh, rh]); cx += a / rh; }); y += rh; h -= rh; }
    i = j;
  }
  return out;
}
const stName = d => `${d.root.replace(/\\$/, "")}${d.label ? ` (${d.label})` : ""}`;
// The map draws folders inside folders: each block's share of its parent's area is its share of the size.
const ST_KINDS = { apps: "Apps and games", video: "Video", pictures: "Pictures", sound: "Sound", archives: "Archives", documents: "Documents", code: "Code", other: "Other" };
const ST_MARK = new Map();  // path -> size, kept while moving around the map
const stPath = parts => [ST.root.replace(/\\$/, ""), ...parts].join("\\");
function stBlocks(items, total, x, y, w, h, parts, depth, extra = []) {
  const least = total * 0.0012, big = items.filter(it => it.size > least), rest = total - big.reduce((a, t) => a + t.size, 0) - extra.reduce((a, t) => a + t.size, 0);
  const all = [...big, ...extra, ...(rest > total * 0.002 ? [{ rest: true, name: "Smaller items", size: rest }] : [])].sort((a, b) => b.size - a.size);
  return squarify(all.map(t => t.size), x, y, w, h).map((r, i) => {
    const it = all[i], [bx, by, bw, bh] = r;
    if (bw < 3 || bh < 3) return "";
    const p = [...parts, it.name], path = it.rest || it.unseen ? "" : stPath([...ST.parts, ...p]), inside = it.kids?.length && depth < 3 && bw > 64 && bh > 46;
    const into = it.dir && it.flag !== "riot", label = bw > 46 && bh > 17;
    const cls = it.unseen || it.rest ? "rest" : it.flag === "riot" ? "riot" : `k-${it.kind || "other"}${it.dir ? " dir" : ""}`;
    const tip = `${it.name} · ${fmtB(it.size)}${it.dir && it.files ? ` · ${it.files.toLocaleString()} files` : ""}${it.again ? " · your tools can build this again" : ""}${it.unseen ? " · folders Windows keeps to itself, restore points and drive overhead" : ""}`;
    return `<div class="st-t ${cls}${it.again ? " again" : ""}${path && ST_MARK.has(path) ? " marked" : ""}${inside ? " nest" : ""}" style="left:${bx}px;top:${by}px;width:${bw}px;height:${bh}px"${into ? ` data-st-go="${esc(p.join("\\"))}" tabindex="0" role="button" aria-label="${esc(tip)}"` : ""} title="${esc(tip)}">${label ? `<span>${esc(it.name)}${inside || bh < 34 ? ` <small>${fmtB(it.size)}</small>` : ""}</span>${inside || bh < 34 ? "" : `<small>${fmtB(it.size)}</small>`}` : ""}</div>`
      + (inside ? stBlocks(it.kids, it.size, bx + 3, by + 20, bw - 6, bh - 23, p, depth + 1) : "");
  }).join("");
}
function stDraw() {
  const map = $("#st-body .st-map"), v = ST.view, d = ST.drives.find(x => x.root === ST.root);
  if (!map || !v || !map.clientWidth) return;
  const unseen = !v.parts.length && !v.scan?.cancelled ? d.used - v.size : 0;
  const extra = unseen > d.used * 0.01 ? [{ unseen: true, name: "Not visible to Lanes", size: unseen }] : [];
  map.innerHTML = stBlocks(v.items, v.size + (extra[0]?.size || 0), 0, 0, map.clientWidth, map.clientHeight, [], 1, extra);
}
function stBasket() {
  const n = ST_MARK.size, el = $("#st-basket");
  if (!el) return;
  el.hidden = !n;
  el.innerHTML = n ? `<b>${n} marked · ${fmtB([...ST_MARK.values()].reduce((a, b) => a + b, 0))}</b><span class="spacer"></span><button class="btn sm ghost" data-st-none>Clear</button><button class="btn sm danger" data-st-review>Review and recycle…</button>` : "";
}
async function stReview() {
  const list = [...ST_MARK].sort((a, b) => b[1] - a[1]);
  if (ST.recycling || !list.length) return;
  ST.recycling = true;
  $$("#st-basket button").forEach(b => b.disabled = true);
  let n = 0, why = "", ok = false;
  try {
    ok = !!(await modal({ title: `Move ${list.length} item${list.length === 1 ? "" : "s"} to the Recycle Bin?`, ok: "Recycle", danger: true,
      body: `${list.slice(0, 10).map(([p, s]) => `${p} (${fmtB(s)})`).join(", ")}${list.length > 10 ? ` and ${list.length - 10} more` : ""}. You can put them back until you empty the Recycle Bin; the space is free after that.` }));
    if (!ok) return;
    for (const [p] of list) { const err = await call("storage_recycle", p); if (err) why = `${base(p)}: ${err}`; else { n++; ST_MARK.delete(p); } }
  } finally { ST.recycling = false; stBasket(); }
  toast(why ? `${n} of ${list.length} moved. ${why}` : `${n} moved to the Recycle Bin.`, why ? 6000 : 2600);
  stLoadView();
}
const ST_OPEN = new Map();  // folders opened inside the list: their path below the folder shown -> what they hold
const stTick = (path, size, can) => `<input type="checkbox" class="st-tick" data-st-tick="${esc(path)}" data-size="${size}" ${can ? "" : "disabled"} ${ST_MARK.has(path) ? "checked" : ""} aria-label="Mark ${esc(path)}" ${can ? "" : `title="Lanes leaves this one alone"`}>`;
function stRow(it, above = []) {
  const v = ST.view, rel = [...above, it.name], key = rel.join("\\"), into = it.dir && it.flag !== "riot", open = ST_OPEN.get(key);
  const nameEl = into
    ? `<button type="button" class="st-n" data-st-in="${esc(key)}" title="${esc(it.name)}">${esc(it.name)}${it.again ? ` <small class="muted">can be built again</small>` : ""}</button>`
    : `<span class="st-n" title="${esc(it.name)}">${esc(it.name)}${it.again ? ` <small class="muted">can be built again</small>` : ""}</span>`;
  return `<div class="st-row tree${into ? " in" : ""}" style="--in:${above.length}"${into ? ` data-st-in="${esc(key)}"` : ""}>
      ${into && it.size ? `<button class="st-fold" data-st-fold="${esc(key)}" aria-expanded="${!!open}" aria-label="${open ? "Close" : "Open"} ${esc(it.name)}"><svg class="i"><use href="#chev"/></svg></button>` : `<i class="st-fold"></i>`}
      ${stTick(stPath([...v.parts, ...rel]), it.size, !it.flag && !it.stays)}<i class="st-dot k-${it.kind || "other"}"></i>${nameEl}
      <span class="st-s">${it.flag === "riot" ? `<span class="muted">not read</span>` : fmtB(it.size)}</span>
      <i class="st-bar" style="width:${v.size ? it.size / v.size * 100 : 0}%"></i>
      ${it.flag === "riot" ? "" : `<button class="btn sm ghost st-show" data-st-show="${esc(key)}" aria-label="Show in File Explorer" data-tip="Show in File Explorer"><svg class="i"><use href="#external"/></svg></button>`}</div>${open ? stRows(open, rel) : ""}`;
}
function stRows(v, above = []) {
  const n = above.length ? 20 : 40, more = v.items.slice(n), rest = v.rest.n + more.length, size = v.rest.size + more.reduce((a, x) => a + x.size, 0);
  return v.items.slice(0, n).map(x => stRow(x, above)).join("") + (rest ? `<div class="muted small st-more" style="--in:${above.length}">${rest.toLocaleString()} more · ${fmtB(size)}</div>` : "");
}
async function stFold(key) {
  if (!ST_OPEN.delete(key)) {
    const root = ST.root, at = ST.parts.join("\\"), v = await call("storage_view", root, [...ST.parts, ...key.split("\\")]);
    if (!v || root !== ST.root || at !== ST.parts.join("\\")) return;  // moved on while it was read
    ST_OPEN.set(key, v);
  }
  const list = $("#st-body .st-list");
  if (!list) return;
  const top = list.scrollTop;
  list.innerHTML = stRows(ST.view);
  list.scrollTop = top;
  $$("[data-st-fold]", list).find(b => b.dataset.stFold === key)?.focus({ preventScroll: true });
}
function renderStorage() {
  const body = $("#st-body"), d = ST.drives.find(x => x.root === ST.root), sc = ST.scans[ST.root], v = ST.view;
  if (!d) { body.innerHTML = `<div class="muted small">No drives found.</div>`; return; }
  $("#st-sub").textContent = `${fmtB(d.used)} used of ${fmtB(d.total)} · ${fmtB(d.free)} free`;
  const scanning = sc && sc.running;
  $("#st-scan").innerHTML = scanning ? `<svg class="i"><use href="#x"/></svg>Stop` : `<svg class="i"><use href="#activity"/></svg>${v ? "Scan again" : "Scan"}`;
  if (scanning) {
    body.innerHTML = `<div class="st-prog"><span class="spin"></span><div><b>${sc.files.toLocaleString()} files · ${fmtB(sc.bytes)}</b><div class="muted small st-cur">${esc(sc.current)}</div></div></div>
      <div class="st-track"><i style="width:${Math.min(100, sc.bytes / Math.max(1, d.used) * 100)}%"></i></div>`;
    return;
  }
  if (!v) {
    body.innerHTML = sc?.error ? `<div class="muted small">${esc(sc.error)}</div>`
      : `<div class="st-empty"><div class="st-track big"><i style="width:${d.used / d.total * 100}%"></i></div><div class="muted small">Scan ${esc(stName(d))} to see which folders and files fill it. Lanes only reads the folder lists; nothing is changed. Riot, Vanguard and Valorant folders are skipped.</div></div>`;
    return;
  }
  const crumbs = [stName(d), ...v.parts].map((p, i) => i === v.parts.length ? `<b>${esc(p)}</b>` : `<button class="link" data-st-up="${i}">${esc(p)}</button>`).join(`<span class="muted">›</span>`);
  body.innerHTML = `<div class="st-crumbs">${crumbs}<span class="spacer"></span><span class="muted small">${fmtB(v.size)} · ${v.files.toLocaleString()} files${v.scan?.denied ? ` · ${v.scan.denied} folders on this drive Windows didn't let Lanes read` : ""}</span></div>
    <div class="st-main"><div class="st-map"></div>
      <div class="st-list">${stRows(v)}</div></div>
    <div class="st-legend">${Object.entries(ST_KINDS).map(([k, t]) => `<span><i class="st-dot k-${k}"></i>${t}</span>`).join("")}<span><i class="st-dot again"></i>Can be built again</span></div>
    <div class="st-basket" id="st-basket" hidden></div>
    <div class="st-extra">
      <div><h3>Biggest files${v.parts.length ? " here" : ""}</h3>${v.big.slice(0, 12).map(b => `<div class="st-row">${stTick(b.path, b.size, !b.stays)}<span class="st-n" title="${esc(b.path)}">${esc(b.path.split("\\").pop())}<small class="muted"> ${esc(b.path.split("\\").slice(0, -1).join("\\"))}</small></span><span class="st-s">${fmtB(b.size)}</span><button class="btn sm ghost st-show" data-st-path="${esc(b.path)}" aria-label="Show in File Explorer" data-tip="Show in File Explorer"><svg class="i"><use href="#external"/></svg></button></div>`).join("") || `<div class="muted small">None</div>`}</div>
      ${v.types.length ? `<div><h3>By file type</h3>${v.types.map(t => `<div class="st-row"><span class="st-n">${esc(t.ext)}</span><span class="st-s">${fmtB(t.size)}</span><i class="st-bar" style="width:${t.size / v.types[0].size * 100}%"></i></div>`).join("")}</div>` : ""}
    </div>
    <div class="muted small">Press an arrow to open a folder in the list, or a name to go into it. Tick what you don't need, then review them together. Windows, installed apps and your keep list are left alone. Sizes are file sizes as Windows lists them.${v.scan?.elapsed ? ` Scanned in ${v.scan.elapsed} s.` : ""}</div>`;
  stDraw(); stBasket();
}
async function stLoadView() {
  const mine = ++ST.revision, root = ST.root, view = await call("storage_view", root, ST.parts);
  if (mine !== ST.revision || root !== ST.root) return;
  ST.view = view;
  ST_OPEN.clear();
  renderStorage();
}
const stPoll = pagePoll("clean", 700, async () => {
  const root = ST.root, revision = ST.revision;
  return { root, revision, s: await call("storage_status", root) };
}, ({ root, revision, s }) => {
  if (root !== ST.root || revision !== ST.revision) return;
  ST.scans[root] = s;
  if (s?.running) { renderStorage(); return true; }
  if (s?.done && !s.error) { ST.parts = []; stLoadView(); } else renderStorage();
});
async function loadStorage() {
  const mine = ++ST.drivesRev, r = await call("storage_drives");
  if (mine !== ST.drivesRev) return;
  ST.drives = r.drives; ST.scans = r.scans || {};
  if (!ST.root || !ST.drives.some(d => d.root === ST.root)) { ST.root = (ST.drives.find(d => /^c:/i.test(d.root)) || ST.drives[0])?.root; ST.view = null; ST.parts = []; ++ST.revision; }
  stPoll.stop();
  $("#st-scan").disabled = !ST.root;
  $("#st-drives").innerHTML = ST.drives.map(d => `<button data-v="${esc(d.root)}" data-tip="${esc(`${d.fs} · ${fmtB(d.free)} free of ${fmtB(d.total)}`)}">${esc(d.root.replace(/\\$/, ""))}</button>`).join("");
  seg($("#st-drives"), ST.root, v => {
    stPoll.stop(); ++ST.revision;
    ST.root = v; ST.parts = []; ST.view = null; ST_OPEN.clear();
    renderStorage();
    if (ST.scans[v]?.running) stPoll(); else if (ST.scans[v]?.done) stLoadView();
  });
  const s = ST.scans[ST.root];
  if (s?.running) stPoll(); else if (s?.done) await stLoadView(); else renderStorage();
}
function wireStorage() {
  $("#st-scan").disabled = true;
  $("#st-scan").onclick = () => busy($("#st-scan"), async () => {
    const root = ST.root;
    if (!root) return;
    const s = ST.scans[ST.root];
    if (s?.running) { await call("storage_cancel", root); return; }
    const r = await call("storage_scan", root);
    if (r?.error) return toast(r.error);
    ++ST.drivesRev; ST.scans[root] = r;
    if (root !== ST.root) return;
    ++ST.revision; ST.view = null; ST_MARK.clear(); renderStorage(); stPoll();
  });
  $("#st-body").addEventListener("click", async e => {
    const show = e.target.closest("[data-st-show],[data-st-path]");
    if (show) {
      const p = show.dataset.stPath || [ST.view.path.replace(/\\$/, ""), show.dataset.stShow].join("\\");
      if (!(await call("storage_reveal", p))) toast("Lanes can't show that one. It may have moved since the scan.");
      return;
    }
    if (e.target.closest("[data-st-tick]")) return;
    const fold = e.target.closest("[data-st-fold]");
    if (fold) return stFold(fold.dataset.stFold);
    if (e.target.closest("[data-st-none]")) { ST_MARK.clear(); return renderStorage(); }
    if (e.target.closest("[data-st-review]")) return stReview();
    const go = e.target.closest("[data-st-go]");
    if (go) { ST.parts = [...ST.view.parts, ...go.dataset.stGo.split("\\")]; return stLoadView(); }
    const up = e.target.closest("[data-st-up]");
    if (up) { ST.parts = ST.parts.slice(0, +up.dataset.stUp); return stLoadView(); }
    const into = e.target.closest("[data-st-in]");
    if (into && ST.view) { ST.parts = [...ST.view.parts, ...into.dataset.stIn.split("\\")]; stLoadView(); }
  });
}
function wireStorageKeys() {
  $("#st-body").addEventListener("change", e => { const t = e.target.dataset.stTick; if (!t) return; e.target.checked ? ST_MARK.set(t, +e.target.dataset.size) : ST_MARK.delete(t); stDraw(); stBasket(); });
  $("#st-body").addEventListener("keydown", e => {
    if (["Enter", " "].includes(e.key) && e.target.matches("[data-st-go]")) { e.preventDefault(); e.target.click(); }
    if (e.key === "Backspace" && !e.target.matches("input") && ST.view?.parts.length) { ST.parts = ST.parts.slice(0, -1); stLoadView(); }
  });
  let t = 0; new ResizeObserver(() => { clearTimeout(t); t = setTimeout(stDraw, 80); }).observe($("#st-body"));
}
async function loadClean() {
  if (CL.busy || CL.loading) return;  // one scan at a time
  CL.loading = true;
  $("#cl-scan").disabled = true;
  $("#cl-found").textContent = "Scanning…";
  try {
    const r = await call("clean_scan");
    CL.scan = r;
    if (!CL.sel) CL.sel = new Set(r.cats.filter(c => c.on && usable(c) && (c.bytes > 0 || !c.known)).map(c => c.id));
    for (const id of [...CL.sel]) { const c = r.cats.find(x => x.id === id); if (!c || !usable(c)) CL.sel.delete(id); }
  } catch (e) {
    $("#cl-found").textContent = "—";
    toast("Couldn't scan this time. Press Scan to try again.", 5000);
  } finally { $("#cl-scan").disabled = false; CL.loading = false; }
  renderClean();
}
const usable = c => !c.blocked.length && (!c.admin || CL.scan.admin);
function renderClean() {
  const r = CL.scan; if (!r) return;
  const found = r.cats.reduce((a, c) => a + (c.known ? c.bytes : 0), 0);
  $("#cl-found").textContent = fmtB(found);
  const last = r.last;
  $("#cl-last").innerHTML = last
    ? `Last clean freed ${fmtB(last.freed)} · ${new Date(last.t * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short" })}`
      + (r.total > last.freed ? ` · ${fmtB(r.total)} in all` : "")
    : "Not cleaned with Lanes yet";
  $("#cl-drives").innerHTML = r.drives.map(d => {
    const used = (d.size - d.free) / d.size, low = d.free < 15 * 1024 ** 3 || d.free / d.size < .05;
    return `<div class="cl-drive ${low ? "low" : ""}"><b>${esc(d.drive.replace("\\", ""))}</b>
      <div class="bar"><i style="width:${(used * 100).toFixed(1)}%"></i></div>
      <span class="num">${fmtB(d.free)} free of ${fmtB(d.size)}</span></div>`;
  }).join("");
  const res = CL.result?.result || {};
  $("#cl-groups").innerHTML = r.groups.map(g => {
    const cats = r.cats.filter(c => c.group === g);
    if (!cats.length) return "";
    const sum = cats.reduce((a, c) => a + (c.known ? c.bytes : 0), 0);
    return `<div class="card"><div class="card-head"><h2>${esc(g)}</h2><span class="sub">${fmtB(sum)}</span></div>${cats.map(c => {
      const ok = usable(c), on = CL.sel.has(c.id), x = res[c.id];
      const tags = [];
      if (x && !CL.busy) {
        if (x.why) tags.push(`<span class="chip warn" title="${esc(x.why)}">${esc(x.why === "admin" ? "Needs admin tweaks" : x.why)}</span>`);
        else tags.push(`<span class="chip done" ${x.skipped ? `title="${x.skipped} files in use were left"` : ""}>${icon("check")}Freed ${fmtB(x.freed)}</span>`);
      }
      if (c.blocked.length) tags.push(`<span class="chip warn">Close ${esc(c.blocked.map(b => b.replace(/\.exe$/, "").replace(/^(?!npm|uv|pip|yarn|pnpm|nuget)./, ch => ch.toUpperCase())).join(", "))} first</span>`);
      else if (c.admin && !r.admin) tags.push(`<span class="chip warn" data-tip="Turn on admin tweaks in Settings">${icon("shield")}Admin</span>`);
      const size = !c.known ? `<span class="sz zero" data-tip="Not measured${c.partial ? ": the scan ran out of time here" : ""}">—</span>`
        : `<span class="sz ${c.bytes ? "" : "zero"}" ${c.partial ? 'data-tip="At least this much: the scan ran out of time here"' : ""}>${fmtB(c.bytes)}${c.partial ? "+" : ""}</span>`;
      return `<label class="cl-row ${on ? "" : "off"}"><input type="checkbox" data-cl="${esc(c.id)}" ${on ? "checked" : ""} ${ok && !CL.busy ? "" : "disabled"}>
        <div><div class="nm">${esc(c.name)}</div><div class="nt">${esc(c.note)}</div></div><div class="tags">${tags.join("")}</div>${size}</label>`;
    }).join("")}</div>`;
  }).join("");
  $("#cl-left").innerHTML = r.left_out.map(([a, b]) => `<div class="cl-left-row"><b>${esc(a)}</b><span>${esc(b)}</span></div>`).join("");
  const pick = r.cats.filter(c => CL.sel.has(c.id)), total = pick.reduce((a, c) => a + (c.known ? c.bytes : 0), 0);
  const unknown = pick.some(c => !c.known);
  $("#cl-go span").textContent = pick.length ? `Clean ${fmtB(total)}${unknown ? "+" : ""}` : "Clean";
  $("#cl-go").disabled = !pick.length || CL.busy;
}
async function startClean() {
  if (CL.busy || CL.asking) return;
  const r = CL.scan, pick = r.cats.filter(c => CL.sel.has(c.id));
  if (!pick.length) return;
  const total = pick.reduce((a, c) => a + (c.known ? c.bytes : 0), 0);
  CL.asking = true;
  let ok = false;
  try {
    ok = !!(await modal({ title: `Clean ${fmtB(total)}?`, ok: "Clean", danger: true,
      body: `${pick.map(c => c.name).join(", ")}. Deleted files don't go to the Recycle Bin; files in use are skipped.` }));
  } finally { CL.asking = false; }
  if (!ok) return;
  CL.busy = true; CL.result = null; renderClean();
  $("#cl-busy").hidden = false;
  try {
    let st = await call("clean_start", pick.map(c => c.id)), misses = 0;
    if (st?.error) { toast(st.error, 4200); return; }
    while (st?.running || (!st && misses < 30)) {
      if (st) { misses = 0; $("#cl-busy-t").textContent = st.step_name ? `Cleaning ${st.step_name}…` : "Cleaning…"; }
      await waitVisible(1000);
      try { st = await call("clean_state"); } catch (e) { st = null; }
      if (!st) misses++;
    }
    if (!st) throw new Error("no answer");
    CL.result = st.result;
    toast(`Freed ${fmtB(st.result?.freed || 0)}`);
  } catch (e) {
    toast("Lanes lost track of this clean. Press Scan to see what is left.", 6000);
  } finally {
    CL.busy = false;
    $("#cl-busy").hidden = true;
    renderClean();
  }
  await loadClean();
}
function wireClean() {
  $("#cl-scan").addEventListener("click", loadClean);
  $("#cl-go").addEventListener("click", startClean);
  $("#cl-groups").addEventListener("change", e => {
    const id = e.target.dataset.cl; if (!id) return;
    e.target.checked ? CL.sel.add(id) : CL.sel.delete(id);
    renderClean();
    $$("[data-cl]").find(x => x.dataset.cl === id)?.focus({ preventScroll: true });
  });
}




// ---------- Monitors ----------
const MON = { list: null, profiles: [], canSave: false, loading: false, profileBusy: false, timers: {} };
const MON_NAMES = { brightness: "Brightness", contrast: "Contrast", sharpness: "Sharpness", saturation: "Saturation",
  red: "Red", green: "Green", blue: "Blue", volume: "Speaker volume", preset: "Colour", mode: "Picture mode" };
const r0 = v => Math.round(v);
const PIC = [  // key, label, low, high, step, how the number reads, help
  ["warmth", "Warmth", 2700, 10000, 100, v => `${r0(v)}K`, "Lower is warmer and easier on the eyes at night. 6500K is plain white."],
  ["gamma", "Gamma", 1.8, 2.6, 0.05, v => (+v).toFixed(2), "2.2 is a PC's normal. Higher gives deeper shadows, like a film; lower is flatter and brighter."],
  ["shadows", "Shadow detail", 0, 100, 1, r0, "Lifts dark areas without greying out black. Helps see into dark corners in games."],
  ["punch", "Punch", -40, 40, 1, v => (v > 0 ? "+" : "") + r0(v), "More contrast in the middle tones; below 0 is softer."],
  ["dim", "Dim", 0, 50, 1, v => `${r0(v)}%`, "Darkens the picture itself, for screens whose own brightness Lanes can't set."],
  ["red", "Red", 40, 100, 1, r0], ["green", "Green", 40, 100, 1, r0], ["blue", "Blue", 40, 100, 1, r0],
];
function monSub(m) {
  return [m.maker, m.model && m.model !== m.name ? m.model : "", m.conn !== "Built-in" ? m.conn : "", m.internal ? "Built-in" : "",
    m.primary ? "Main display" : "", m.hdr ? "HDR on" : ""].filter(Boolean).join(" · ");
}
function picRow(m, [k, label, lo, hi, step, fmt, tip]) {
  const v = m.layer.v[k];
  return `<label class="mon-row"${tip ? ` data-tip="${esc(tip)}"` : ""}><span>${label}</span>
    <input type="range" min="${lo}" max="${hi}" step="${step}" value="${v}" style="--p:${(v - lo) / (hi - lo) * 100}%" data-p="${k}" class="${["red", "green", "blue"].includes(k) ? "mon-" + k : ""}"><b data-pv="${k}">${fmt(v)}</b></label>`;
}
function monCard(m) {
  const id = esc(m.id), can = m.ok || m.layer.ok;
  const head = `<div class="card-head"><h2>${esc(m.name)}</h2><span class="sub">${esc(monSub(m))}</span><div class="spacer"></div>
    ${can ? `<button class="btn sm ghost" data-mon="restore" ${m.changed ? "" : "disabled"} data-tip="Everything Lanes changed on this screen goes back to how it was.">Put back</button>` : ""}</div>`;
  const noDdc = m.internal ? "Brightness for this screen is set by Windows (the laptop's keys or the slider in Quick Settings)."
    : `Settings inside the monitor (its brightness and colour presets) need <b>DDC/CI</b>: switch it on in the monitor's own menu (often under Others, Setup or System), then press Ask again.`;
  if (!can) return `<div class="card mon" data-id="${id}">${head}<div class="muted">Lanes can't change this screen. ${noDdc}</div></div>`;
  const slider = k => { const c = m.controls[k]; return !c ? "" : `<label class="mon-row"><span>${MON_NAMES[k]}</span>
      <input type="range" min="0" max="${c.max}" value="${c.v}" style="--p:${c.v / (c.max || 1) * 100}%" data-k="${k}" class="mon-${k}"><b data-v="${k}">${c.v}</b></label>`; };
  const pick = k => { const c = m.choices[k]; return !c ? "" : `<label class="mon-row"><span>${MON_NAMES[k]}</span>
      <select class="field" data-k="${k}">${c.options.map(o => `<option value="${o.v}" ${o.v === c.v ? "selected" : ""}>${esc(o.name)}</option>`).join("")}
      ${c.options.some(o => o.v === c.v) ? "" : `<option selected disabled>Set on the monitor</option>`}</select><b></b></label>`; };
  const looks = m.looks.filter(l => Object.keys(l.values).length);
  const rgb = ["red", "green", "blue"].map(slider).join("");
  const lookRow = looks.length ? `<div class="mon-looks">${looks.map(l => `<button class="btn sm ${m.look === l.name ? "primary" : ""}" data-look="${esc(l.name)}"
      data-tip="${l.custom ? (l.builtin ? "Your version. Right-click to go back to Lanes' own." : "Your look. Right-click to remove.") : "Ready-made. Change the sliders, then Save look to make it yours."}">${esc(l.name)}${l.custom ? `<i class="dot"></i>` : ""}</button>`).join("")}
    <div class="spacer"></div><button class="btn sm ghost" data-mon="save">${icon("plus")}Save look</button></div>` : "";
  const ddc = m.ok ? `<div class="mon-sec">On the ${m.internal ? "screen" : "monitor"}</div>
    <div class="mon-grid"><div>${["brightness", "contrast", "sharpness", "saturation"].map(slider).join("")}${pick("mode")}${slider("volume")}</div>
      <div>${pick("preset")}${rgb}${rgb && m.choices.preset ? `<div class="muted small">Moving a colour slider switches Colour to a custom slot: monitors only take their own mix there.</div>` : ""}</div></div>`
    : `<div class="mon-note muted small">${noDdc}</div>`;
  const weak = m.layer.strength < 0.99 ? `<span class="chip" data-tip="Windows limits how far a screen's colours can be pushed. Lanes applied as much as it allowed.">Windows took ${r0(m.layer.strength * 100)}%</span>` : "";
  const pic = m.layer.ok ? `<div class="mon-sec">Picture <span class="muted small">on any screen</span>${weak}<div class="spacer"></div>
      <button class="btn sm ghost" data-mon="plain" ${m.layer.on ? "" : "disabled"} data-tip="Back to the screen's own colours.">Plain</button></div>
    <div class="mon-grid"><div>${PIC.slice(0, 5).map(p => picRow(m, p)).join("")}</div>
      <div>${PIC.slice(5).map(p => picRow(m, p)).join("")}${m.hdr ? `<div class="muted small">HDR is on for this screen: Windows applies the picture settings only partly while it is.</div>` : ""}</div></div>` : "";
  return `<div class="card mon" data-id="${id}">${head}${lookRow}${ddc}${pic}</div>`;
}
function monProfiles() {
  if (!MON.canSave && !MON.profiles.length) return "";
  const rows = MON.profiles.map(({ name, connected, total }) => `<div class="mon-looks">
    <span>${esc(name)}</span><span class="muted small">${connected} of ${total} available</span><div class="spacer"></div>
    ${connected ? `<button type="button" class="btn sm" data-profile="apply" data-name="${esc(name)}" aria-label="Apply profile ${esc(name)}">Apply</button>` : ""}
    <button type="button" class="btn sm ghost" data-profile="remove" data-name="${esc(name)}" aria-label="Remove profile ${esc(name)}">Remove</button></div>`).join("");
  return `<section class="card" aria-labelledby="mon-profiles-title"><div class="card-head">
    <h2 id="mon-profiles-title">Monitor profiles</h2><div class="spacer"></div>
    ${MON.canSave ? `<button type="button" class="btn sm ghost" data-profile="save">Save profile</button>` : ""}</div>${rows}</section>`;
}
function renderMonitors() {
  const el = $("#mon-list");
  if (!MON.list) { el.innerHTML = `<div class="card muted small">Asking your screens…</div>`; return; }
  el.innerHTML = monProfiles() + (MON.list.length ? MON.list.map(monCard).join("") : `<div class="card muted">No screen found.</div>`)
    + `<div class="mon-foot"><span class="muted small">Lanes sets the same controls as the monitor's own buttons, and a picture layer that works on any screen. Input switching and factory reset are left out on purpose.</span><div class="spacer"></div>
       <button class="btn sm" id="mon-again">${icon("activity")}Ask again</button></div>`;
}
async function loadMonitors(fresh = false, afterChange = false) {
  if (MON.loading && !afterChange) return;
  // A scan started before a profile write cannot report the result of that write.
  const request = {};
  MON.loading = request;
  try {
    const state = await call("mon_profile_state", fresh);
    if (MON.loading !== request) return;
    MON.list = state.screens;
    MON.profiles = state.profiles;
    MON.canSave = state.can_save;
  }
  catch (e) {
    if (MON.loading !== request) return;
    MON.list = MON.list || [];
    toast("Couldn't read the screens this time. Press Ask again.");
  }
  finally { if (MON.loading === request) MON.loading = false; }
  if (tab === "monitors") renderMonitors();
}
function monApply(card, m, vals) {  // show what the monitor now reports, without redrawing a slider being dragged
  for (const [k, v] of Object.entries(vals)) {
    if (m.controls[k]) m.controls[k].v = v; else if (m.choices[k]) m.choices[k].v = v; else continue;
    const el = $(`[data-k="${k}"]`, card);
    if (el && document.activeElement !== el) el.value = v;
    const b = $(`[data-v="${k}"]`, card); if (b) b.textContent = v;
  }
}
function monChanged(card, m) {
  m.changed = true; m.look = null;
  $("[data-mon=restore]", card).disabled = false;
  $$("[data-look].primary", card).forEach(b => b.classList.remove("primary"));
}
async function runMonProfile(button) {
  if (MON.profileBusy) return;
  const { profile, name } = button.dataset;
  const focused = document.activeElement === button;
  MON.profileBusy = true;
  try {
    let message;
    if (profile === "save") {
      const fields = await modal({ title: "Save monitor profile", ok: "Save", body: "Saves each available screen’s brightness and picture slider settings together.",
        fields: [{ label: "Name", placeholder: "Evening", maxLength: 24 }] });
      if (!fields?.[0].trim()) return;
      message = await call("mon_profile_save", fields[0].trim()) ? "Monitor profile saved." : "Couldn't save the profile. Use a new name and connect at least two supported screens.";
    } else if (profile === "remove") {
      if (!(await modal({ title: `Remove profile ${name}?`, ok: "Remove", danger: true }))) return;
      message = await call("mon_profile_remove", name) ? "Monitor profile removed." : "Couldn't remove the profile.";
    } else {
      const result = await call("mon_profile_apply", name);
      message = result ? `${result.applied} applied, ${result.partial} partly applied, ${result.failed} failed, ${result.missing} unavailable.`
        : "Couldn't apply the profile.";
    }
    await loadMonitors(false, true);
    toast(message, 5500);
  } catch { /* call already showed the error */ }
  finally {
    MON.profileBusy = false;
    if (focused && tab === "monitors" && !button.isConnected && document.activeElement === document.body) {
      const buttons = $$("#mon-list [data-profile]");
      const replacement = buttons.find(b => b.dataset.profile === profile && b.dataset.name === name);
      (replacement || buttons[0] || $("#mon-again"))?.focus({ preventScroll: true });
    }
  }
}
function wireMonitors() {
  const root = $("#mon-list");
  const of = e => { const card = e.target.closest(".mon"); return card ? [card, MON.list.find(x => x.id === card.dataset.id)] : []; };
  const send = async (card, m, k, v) => {
    const r = await call("mon_set", m.id, k, +v);
    if (!r || !r.ok) return toast(`The monitor didn't take ${MON_NAMES[k].toLowerCase()}.`);
    monApply(card, m, { [k]: r.v, ...(r.also || {}) });
    monChanged(card, m);
  };
  const sendPic = async (card, m, k, v) => {
    const r = await call("mon_layer", m.id, k, +v);
    if (!r || !r.ok) return toast("Windows didn't take that picture setting on this screen.");
    m.layer.v[k] = r.v; m.layer.on = true;
    const plain = $("[data-mon=plain]", card); if (plain) plain.disabled = false;
    if (r.strength < 0.99 && m.layer.strength >= 0.99) toast(`Windows limits how far this screen's colours go: Lanes applied ${r0(r.strength * 100)}%.`, 4500);
    m.layer.strength = r.strength;
    monChanged(card, m);
  };
  const timed = (m, k, fn) => {  // while dragging: the number follows at once, the screen a few times a second
    const key = m.id + k;
    if (MON.timers[key]) return;
    MON.timers[key] = setTimeout(() => { delete MON.timers[key]; fn(); }, 180);
  };
  root.addEventListener("input", e => {
    const [card, m] = of(e), t = e.target;
    if (!m || t.type !== "range") return;
    if (t.dataset.p) {
      const p = PIC.find(x => x[0] === t.dataset.p);
      $(`[data-pv="${p[0]}"]`, card).textContent = p[5](+t.value);
      return timed(m, "p" + p[0], () => sendPic(card, m, p[0], t.value));
    }
    $(`[data-v="${t.dataset.k}"]`, card).textContent = t.value;
    timed(m, t.dataset.k, () => send(card, m, t.dataset.k, t.value));
  });
  root.addEventListener("change", e => {
    const [card, m] = of(e), t = e.target, k = t.dataset.p ? "p" + t.dataset.p : t.dataset.k;
    if (!m || !k) return;
    clearTimeout(MON.timers[m.id + k]); delete MON.timers[m.id + k];
    if (t.dataset.p) sendPic(card, m, t.dataset.p, t.value); else send(card, m, k, t.value);
  });
  root.addEventListener("click", async e => {
    const profile = e.target.closest("[data-profile]");
    if (profile) return runMonProfile(profile);
    if (e.target.closest("#mon-again")) { MON.list = null; renderMonitors(); return loadMonitors(true); }
    const [card, m] = of(e);
    if (!m) return;
    const lk = e.target.closest("[data-look]");
    if (lk) {
      return busy(lk, async () => {
        try {
          const r = await call("mon_look", m.id, lk.dataset.look);
          if (!r.ok) toast("The screen didn't take that look.");
          await loadMonitors();
        } catch { /* call already showed the error */ }
      });
    }
    const b = e.target.closest("[data-mon]");
    if (!b) return;
    if (b.dataset.mon === "restore") {
      return busy(b, async () => {
        try {
          const r = await call("mon_restore", m.id);
          const names = { ...MON_NAMES, picture: "picture" };
          toast(r.ok ? `${m.name} is back to how it was.` : `Couldn't put back: ${r.left.map(k => names[k].toLowerCase()).join(", ")}.`, 4500);
          await loadMonitors();
        } catch { /* call already showed the error */ }
      });
    }
    if (b.dataset.mon === "plain") {
      return busy(b, async () => {
        try {
          if (!(await call("mon_plain", m.id))) toast("Couldn't put the screen's own colours back.");
          await loadMonitors();
        } catch { /* call already showed the error */ }
      });
    }
    if (b.dataset.mon === "save") {
      const v = await modal({ title: "Save look", ok: "Save", body: "Keeps this screen's settings as they are now. Use a ready-made look's name to make it yours.",
        fields: [{ label: "Name", value: m.look || "", placeholder: "Evening" }] });
      if (!v || !v[0].trim()) return;
      if (!(await call("mon_save", m.id, v[0]))) toast("Couldn't save that look.");
      return loadMonitors();
    }
  });
  const removeLook = async (m, l) => {
    if (!(await modal({ title: l.builtin ? `Put ${l.name} back to Lanes' own?` : `Remove the look ${l.name}?`, ok: l.builtin ? "Put back" : "Remove", danger: !l.builtin,
      body: "The screen's settings right now don't change." }))) return;
    await call("mon_del", m.id, l.name);
    loadMonitors();
  };
  root.addEventListener("contextmenu", e => {
    const lk = e.target.closest("[data-look]"), [, m] = of(e);
    if (!lk || !m) return;
    const l = m.looks.find(x => x.name === lk.dataset.look);
    if (!l || !l.custom) return;
    e.preventDefault(); removeLook(m, l);
  });
  root.addEventListener("keydown", e => {
    if (!["Delete", "Backspace"].includes(e.key)) return;
    const lk = e.target.closest("[data-look]"), [, m] = of(e);
    if (!lk || !m) return;
    const l = m.looks.find(x => x.name === lk.dataset.look);
    if (!l || !l.custom) return;
    e.preventDefault(); removeLook(m, l);
  });
}

// ---------- graphics memory nearly full ----------
let vramHidden = "";  // the app the user dismissed the notice for, this session
function showVramHelp(v) {
  const app = v.app.replace(/\.exe$/i, ""), App = app[0].toUpperCase() + app.slice(1);
  const steps = v.browser ? [
    ["Keep every tab, use less memory", `${App} › Settings › Performance › turn on Memory Saver. Tabs you aren't looking at sleep and give their memory back; they reload when you click them.`],
    ["Close it while you render, lose nothing", `${App} › Settings › On startup › Continue where you left off. Then every window and tab comes back the next time you open ${App}.`],
    ["Biggest saving", `${App} › Settings › System › turn off "Use graphics acceleration when available", then Relaunch. ${App} stops using the graphics card's memory; videos may use a little more CPU.`]]
    : [["Close it while you work", `Closing ${App} gives its ${v.app_gb} GB back. Pausing it doesn't: a paused app keeps its graphics memory.`]];
  const bg = document.createElement("div");
  bg.className = "modal-bg";
  bg.innerHTML = `<div class="modal wide" role="dialog"><h3>Free graphics memory</h3>
    <p>${esc(App)} holds ${v.app_gb} of your ${v.total} GB. When the card's memory is full, Blender and games borrow slower system RAM and slow down.</p>
    <ol class="vram-steps">${steps.map(([h, b]) => `<li><b>${esc(h)}</b><div class="muted">${esc(b)}</div></li>`).join("")}</ol>
    <div class="acts"><button class="btn primary" data-x>Done</button></div></div>`;
  bg.addEventListener("click", e => { if (e.target === bg || e.target.closest("[data-x]")) close(); });
  const close = mountModal(bg, () => close());
}
function renderVram() {
  const v = S.vram, el = $("#vram-note");
  if (!v || vramHidden === v.app) { el?.remove(); return; }
  const app = v.app.replace(/\.exe$/i, "");
  const txt = `Graphics memory is ${v.used} of ${v.total} GB full. ${app[0].toUpperCase() + app.slice(1)} holds ${v.app_gb} GB of it, which slows Blender and games.`;
  if (el) { $(".txt", el).textContent = txt; el._v = v; return; }
  const n = document.createElement("div");
  n.className = "banner warn"; n.id = "vram-note"; n._v = v;
  n.innerHTML = `<div class="txt"></div><button class="btn sm ghost" data-dismiss>Dismiss</button><button class="btn sm primary" data-help>How to free it</button>`;
  $(".txt", n).textContent = txt;
  n.addEventListener("click", e => {
    if (e.target.closest("[data-help]")) showVramHelp(n._v);
    if (e.target.closest("[data-dismiss]")) { vramHidden = n._v.app; n.remove(); }
  });
  $("#notice").prepend(n);
}

// ---------- Free CPU & GPU ----------
function hogBar(v) {
  return `<span class="hog-v"><span class="hog-bar"><i style="width:${Math.min(100, v)}%"></i></span>${v < 0.5 ? "—" : (v < 10 ? v.toFixed(1) : Math.round(v)) + "%"}</span>`;
}
const ICO = {};  // logo id -> image; "" when the program has none
function appIco(r) {
  const src = r.ico && ICO[r.ico];
  return src ? `<img class="app-ico" src="${esc(src)}" alt="">`
    : `<span class="app-ico letter">${esc(((r.label || r.name || "?").match(/[a-z0-9]/i) || ["?"])[0].toUpperCase())}</span>`;
}
function hogRow(r) {
  const state = r.front ? `<span class="chip">In use</span>`
    : r.held ? `<span class="chip warn">${icon("pause")}Paused</span>`
    : r.eased ? `<span class="chip done">${icon("check")}Eased</span>`
    : r.locked ? `<span class="chip" data-tip="Audio, streaming, voice chat and Windows-protected apps are left alone.">Left alone</span>` : "";
  const n = esc(r.name);
  const ease = `<button class="btn sm" data-hog="ease" data-n="${n}" data-tip="Lower its CPU priority and turn on Windows' efficiency mode. It keeps running.">Ease</button>`;
  const acts = r.front || (r.locked && !r.eased && !r.held) ? ""
    : (r.eased || r.held) ? `<button class="btn sm" data-hog="undo" data-n="${n}">${r.held ? "Resume" : "Undo"}</button>`
    : r.ease_only ? `${ease} <span class="muted small" data-tip="A Windows or service program: slowing it is safe, freezing or closing it could harm Windows.">Ease only</span>`
    : `${ease}
       <button class="btn sm ghost" data-hog="pause" data-n="${n}" data-tip="Freeze it until you resume. Frees CPU and GPU.">Pause</button>
       <button class="btn sm ghost" data-hog="close" data-n="${n}">Close</button>
       <button class="btn sm ghost" data-hog="end" data-n="${n}" data-tip="Ends it now. Anything not saved in it is lost.">End task</button>
       <button class="btn sm ghost tech" data-hog="tree" data-n="${n}" data-tip="Ends it and every program it started.">End tree</button>`;
  return `<tr><td><div class="app-cell">${appIco(r)}<div>${plainCell(r.name, r, r.pids.length)}</div></div></td>
    <td class="num">${hogBar(r.cpu)}</td><td class="num">${hogBar(r.gpu)}</td><td class="num">${r.ram.toFixed(1)} GB</td>
    <td>${state}</td><td class="hog-acts">${acts}</td></tr>`;
}
function appRow(r, asked) {
  const kind = r.kind === "window" ? "" : `<span class="hog-need" data-tip="Runs with no window: a helper, launcher or leftover script.">Background</span>`;
  const act = asked.has(r.key) && r.polite
    ? `<span class="muted small">Still open: close it from its own window or tray</span>`
    : asked.has(r.key)
    ? `<span class="muted small" data-tip="It may be asking you to save.">Still open</span> <button class="btn sm danger" data-app="end" data-k="${esc(r.key)}">End task</button>`
    : r.polite ? `<button class="btn sm ghost" data-app="close" data-k="${esc(r.key)}" data-tip="The same request as clicking its X. Lanes never ends this app itself.">Close</button>`
    : `${r.kind === "window" ? `<button class="btn sm" data-app="close" data-k="${esc(r.key)}" data-tip="Like clicking its X: it can ask you to save.">Close</button>` : ""}
       <button class="btn sm ghost" data-app="end" data-k="${esc(r.key)}" data-tip="Ends it now. Anything not saved in it is lost.">End task</button>
       <button class="btn sm ghost tech" data-app="tree" data-k="${esc(r.key)}" data-tip="Ends it and every program it started.">End tree</button>`;
  return `<tr><td><div class="app-cell">${appIco(r)}<div>${plainCell(r.key || r.label, r, r.n)}</div></div></td>
    <td>${kind}</td><td class="num">${hogBar(r.cpu)}</td><td class="num">${r.ram >= 0.05 ? r.ram.toFixed(1) + " GB" : "—"}</td><td class="hog-acts">${act}</td></tr>`;
}
const svcWhat = s => PLAIN_SVC[s.name.toLowerCase()] || "";
function plainCell(name, r, n, extra = "") {  // the plain name and what it does; the real file name shows with technical details on
  const p = plain(name, r);
  return `<div class="hog-name">${esc(p.name)}</div><div class="muted small">${esc(p.what)}</div><div class="muted small tech">${esc(String(r.name || r.label || name) + (n > 1 ? ` · ${n} processes` : "") + extra)}</div>`;
}
function sysRow(r) {
  const tip = r.why === "windows" ? "Part of Windows. Ending it can crash or sign out the PC, so Lanes offers nothing here."
    : "A driver, security, VPN or service program. Ending it can drop the display, sound, connection or protection.";
  return `<tr class="sys"><td><div class="app-cell">${appIco(r)}<div>${plainCell(r.name || r.key || r.label, r, r.n)}</div></div></td>
    <td><span class="hog-need" data-tip="${tip}">Needed</span></td><td class="num">${hogBar(r.cpu)}</td><td class="num">${r.ram >= 0.05 ? r.ram.toFixed(1) + " GB" : "—"}</td><td></td></tr>`;
}
const fmtMB = mb => mb >= 1024 ? (mb / 1024).toFixed(1) + " GB" : mb >= 1 ? Math.round(mb) + " MB" : "—";
function procRow(r) {
  const why = { windows: ["Windows", "Part of Windows. Ending it can crash or sign out the PC."],
    protected: ["Protected", "A driver, security, VPN or service program. Ending it can drop the display, sound, connection or protection."],
    lanes: ["Lanes", "Lanes itself."] }[r.why];
  const act = r.can === "end" ? `<button class="btn sm ghost" data-proc="end" data-pid="${r.pid}" data-n="${esc(r.name)}" data-tip="Ends this one process now. Anything not saved in it is lost.">End task</button>`
    : r.can === "close" ? `<button class="btn sm ghost" data-proc="close" data-pid="${r.pid}" data-n="${esc(r.name)}" data-tip="The same request as clicking its X. Lanes never ends this app itself.">Close</button>`
    : why ? `<span class="hog-need" data-tip="${why[1]}">${r.why === "lanes" ? "Lanes" : "Needed"}</span>` : "";
  return `<tr${r.can ? "" : ` class="sys"`}><td><div class="app-cell">${appIco(r)}<div>${plainCell(r.name, r, 0, r.parent_name ? ` · from ${r.parent_name}` : "")}</div></div></td>
    <td class="num tech">${r.pid}</td><td class="num">${hogBar(r.cpu)}</td><td class="num">${fmtMB(r.ram)}</td><td>${r.window ? `<span class="chip">Window</span>` : ""}</td><td class="hog-acts">${act}</td></tr>`;
}
function svcRow(s) {
  const st = s.state === "running" ? `<span class="chip done">Running</span>` : s.state === "stopped" ? `<span class="chip">Stopped</span>` : `<span class="chip warn">${esc(s.state)}</span>`;
  return `<tr><td><div class="hog-name">${esc(s.display)}</div>${svcWhat(s) ? `<div class="muted small">${esc(svcWhat(s))}</div>` : ""}<div class="muted small tech">${esc(s.name)}</div></td><td>${st}</td>
    <td class="muted">${esc(s.start)}</td><td class="num tech">${s.pid || "—"}</td></tr>`;
}
const PERF_N = 60;
function perfLine(vals, max, cls) {
  const w = 300, h = 70, pts = vals.map((v, i) => [w - (vals.length - 1 - i) * w / (PERF_N - 1), h - Math.min(1, (v ?? 0) / (max || 1)) * (h - 2) - 1]);
  if (pts.length < 2) return `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none"></svg>`;
  const d = pts.map((p, i) => `${i ? "L" : "M"}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join("");
  return `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none"><path class="pa ${cls}" d="${d}L${w},${h}L${pts[0][0].toFixed(1)},${h}Z"/><path class="pl ${cls}" d="${d}"/></svg>`;
}
const rate = b => b >= 1e9 ? (b / 1e9).toFixed(1) + " GB/s" : b >= 1e6 ? (b / 1e6).toFixed(1) + " MB/s" : b >= 1e3 ? Math.round(b / 1e3) + " KB/s" : Math.round(b) + " B/s";
function perfCards(h) {
  const last = h.at(-1);
  if (!last) return `<div class="muted small">Measuring…</div>`;
  const col = k => h.map(x => x[k]);
  const pair = (k, i) => h.map(x => x[k] ? x[k][i] : 0);
  const peak = a => Math.max(1, ...a);
  const up = s => `${Math.floor(s / 86400)}d ${Math.floor(s % 86400 / 3600)}h ${Math.floor(s % 3600 / 60)}m`;
  const card = (title, big, sub, graph) => `<div class="perf-card"><div class="perf-top"><b>${title}</b><span class="perf-big">${big}</span></div>${graph}<div class="muted small">${sub}</div></div>`;
  const cores = last.cores.map(c => `<i style="height:${Math.max(4, c)}%" title="${c}%"></i>`).join("");
  const dr = pair("dr", 0), dw = pair("dr", 1), nr = pair("nr", 0), ns = pair("nr", 1);
  return card("CPU", `${Math.round(last.cpu)}%`, `${last.cores.length} threads · ${last.procs} processes · up ${up(last.up)}`, perfLine(col("cpu"), 100, "c1") + `<div class="perf-cores">${cores}</div>`)
    + card("Memory", `${last.ram.toFixed(1)} GB`, `of ${last.ram_total} GB · ${Math.round(last.ram / last.ram_total * 100)}% in use`, perfLine(col("ram"), last.ram_total, "c2"))
    + (last.gpu != null ? card("Graphics", `${last.gpu}%`, `${esc(last.gpu_name || "")}${last.vram != null ? ` · ${last.vram.toFixed(1)} of ${last.vram_total} GB memory` : ""}`, perfLine(col("gpu"), 100, "c3"))
      : card("Graphics", "—", "The graphics card doesn't report its load", ""))
    + card("Disk", rate((dr.at(-1) || 0) + (dw.at(-1) || 0)), `read ${rate(dr.at(-1) || 0)} · write ${rate(dw.at(-1) || 0)}`, perfLine(dr.map((v, i) => v + dw[i]), peak(dr.map((v, i) => v + dw[i])), "c4"))
    + card("Network", rate((nr.at(-1) || 0) + (ns.at(-1) || 0)), `down ${rate(nr.at(-1) || 0)} · up ${rate(ns.at(-1) || 0)}`, perfLine(nr.map((v, i) => v + ns[i]), peak(nr.map((v, i) => v + ns[i])), "c5"));
}
let closeHogs = null, hogView = "all";
function showHogs(view = "busy") { hogView = view; shellGo("memory"); }
function loadHogs() {  // the Memory page: built when it opens, stopped when you leave it
  closeHogs?.();
  let view = hogView;
  const bg = document.createElement("div");
  bg.className = "hogs";
  bg.innerHTML = `<div class="hog-head">
      <div class="seg" id="hog-view"><button data-v="busy">Busy now</button><button data-v="all">All apps</button><button data-v="procs">Processes</button><button data-v="svcs">Services</button><button data-v="perf">Performance</button></div>
      <div class="acts"><button class="btn sm ghost" data-tech aria-pressed="false">Show technical details</button><button class="btn sm ghost" data-undo-all>Undo all</button><button class="btn sm" data-ease-all>Ease all</button></div></div>
    <p class="hog-intro"></p>
    <div class="hog-tools" hidden><input class="field sm" type="search" placeholder="Search" aria-label="Search processes or services" data-find><label class="chk" data-svc-run><input type="checkbox"> Running only</label><span class="spacer"></span><span class="muted small" data-count></span><button class="btn sm ghost" data-svc-open data-tip="Windows' own Services window, where a service can be started, stopped or set up.">Open Services</button></div>
    <div class="hog-wrap"><table><thead></thead><tbody></tbody></table><div class="perf-grid" hidden></div></div>
    <p class="muted small hog-note"></p>`;
  const held = () => bg.closest("[inert]") || document.hidden;  // a question is open over it, or Lanes is hidden
  let open = true, rows = [], apps = { apps: [], hidden: 0, system: [] }, busyNow = false, loaded = false, showSys = false;
  let procs = [], svcs = { list: [] }, sortBy = ["ram", -1], find = "", runOnly = false, perfH = [], perfPrev = null;
  const asked = new Set();  // apps asked to close that may be showing a "save changes?" prompt
  const easable = r => !r.front && !r.locked && !r.eased && !r.held && r.cpu >= 5;
  const INTRO = {
    busy: `Background apps using your processor or graphics card right now. <b>Ease</b> lowers an app's priority so the one you're using goes first; <b>Pause</b> freezes it, freeing CPU and GPU; <b>End task</b> ends it now. Riot, Vanguard and Windows itself are never listed.`,
    all: `Everything running, idle apps too. <b>Close</b> is like clicking its X, so it can ask you to save. <b>End task</b> stops it at once, and anything not saved is lost.`,
    procs: `Everything running, one row each. Click a column to sort. <b>End task</b> ends that one process. Windows' own and protected processes are shown with nothing to press.`,
    svcs: `Windows services and whether they run. Lanes only lists them; to start, stop or change one, use <b>Open Services</b>. Anti-cheat services are never listed.`,
    perf: `Live use over the last minute.`,
  };
  const head = {
    busy: `<tr><th>App</th><th class="num">CPU</th><th class="num">GPU</th><th class="num">RAM</th><th></th><th></th></tr>`,
    all: `<tr><th>App</th><th></th><th class="num">CPU</th><th class="num">RAM</th><th></th></tr>`,
    procs: `<tr><th data-sort="name" tabindex="0" role="button" aria-sort="none">Process</th><th class="num tech" data-sort="pid" tabindex="0" role="button" aria-sort="none">PID</th><th class="num" data-sort="cpu" tabindex="0" role="button" aria-sort="none">CPU</th><th class="num" data-sort="ram" tabindex="0" role="button" aria-sort="descending">RAM</th><th></th><th></th></tr>`,
    svcs: `<tr><th>Service</th><th>State</th><th>Starts</th><th class="num tech">PID</th></tr>`,
    perf: "",
  };
  const shown = () => {
    const q = find.trim().toLowerCase();
    if (view === "procs") {
      const [k, dir] = sortBy;
      return procs.filter(r => !q || (r.name + " " + plain(r.name, r).name).toLowerCase().includes(q) || String(r.pid) === q)
        .sort((a, b) => (k === "name" ? a.name.localeCompare(b.name) : a[k] - b[k]) * dir);
    }
    return (svcs.list || []).filter(s => (!runOnly || s.state === "running") && (!q || s.display.toLowerCase().includes(q) || s.name.toLowerCase().includes(q)));
  };
  const table = html => {
    const body = $("tbody", bg), active = document.activeElement;
    if (body.dataset.v === html) return;
    const focused = body.contains(active) && active.matches("button");
    const wasSys = focused && !!active.closest("[data-sys]");
    setVal(body, html);
    if (wasSys) return $("[data-sys] button", body)?.focus({ preventScroll: true });
    if (focused) {
      const keys = ["hog", "app", "proc", "n", "pid", "k"];
      $$("button", body).find(b => keys.every(k => b.dataset[k] === active.dataset[k]))?.focus({ preventScroll: true });
    }
  };
  const draw = () => {
    setVal($(".hog-intro", bg), INTRO[view]);
    setVal($("thead", bg), head[view]);
    const tools = view === "procs" || view === "svcs";
    $(".hog-tools", bg).hidden = !tools;
    $("[data-svc-run]", bg).hidden = $("[data-svc-open]", bg).hidden = view !== "svcs";
    $("table", bg).hidden = view === "perf";
    $(".perf-grid", bg).hidden = view !== "perf";
    $(".hog-wrap", bg).classList.toggle("perf-on", view === "perf");
    $$("[data-sort]", bg).forEach(th => {
      const on = th.dataset.sort === sortBy[0];
      th.classList.toggle("sorted", on);
      th.setAttribute("aria-sort", on ? (sortBy[1] > 0 ? "ascending" : "descending") : "none");
    });
    $("[data-undo-all]", bg).hidden = $("[data-ease-all]", bg).hidden = view !== "busy";
    if (view === "perf") { $(".perf-grid", bg).innerHTML = perfCards(perfH); $(".hog-note", bg).textContent = ""; return; }
    if (tools) {
      const list = shown(), cols = view === "procs" ? 6 : 4;
      $("[data-count]", bg).textContent = loaded ? `${list.length} of ${view === "procs" ? procs.length : svcs.list.length}` : "";
      table(!loaded ? `<tr><td colspan="${cols}" class="muted">${icon("activity")} Reading…</td></tr>`
        : svcs.error && view === "svcs" ? `<tr><td colspan="4" class="muted">${esc(svcs.error)}</td></tr>`
        : list.length ? list.slice(0, 400).map(view === "procs" ? procRow : svcRow).join("") + (list.length > 400 ? `<tr><td colspan="${cols}" class="muted small">${list.length - 400} more: search to narrow the list</td></tr>` : "")
        : `<tr><td colspan="${cols}" class="muted">Nothing matches</td></tr>`);
      $(".hog-note", bg).textContent = "Vanguard and other anti-cheat are never listed.";
      return;
    }
    const cols = view === "busy" ? 6 : 5;
    const list = view === "busy" ? rows : apps.apps;
    const sys = apps.system || [];
    const sysPart = view === "all" && loaded && sys.length
      ? `<tr class="hog-sec" data-sys><td colspan="${cols}"><span>Windows and protected programs</span> <span class="muted">${sys.length}</span><button class="btn sm ghost" aria-expanded="${showSys}">${showSys ? "Hide" : "Show"}</button></td></tr>${showSys ? sys.map(sysRow).join("") : ""}` : "";
    table(!loaded ? `<tr><td colspan="${cols}" class="muted">${icon("activity")} Measuring for a second…</td></tr>`
      : (list.length ? list.map(r => view === "busy" ? hogRow(r) : appRow(r, asked)).join("")
      : `<tr><td colspan="${cols}" class="muted">${view === "busy" ? "Nothing in the background is using much right now." : "No apps to close."}</td></tr>`) + sysPart);
    $(".hog-note", bg).textContent = view === "busy" ? "Changes stay until you undo them or quit Lanes."
      : "Vanguard and other anti-cheat are never listed.";
    $("[data-undo-all]", bg).hidden = $("[data-ease-all]", bg).hidden = view !== "busy";
    $("[data-undo-all]", bg).disabled = !rows.some(r => r.eased || r.held);
    $("[data-ease-all]", bg).disabled = !rows.some(r => easable(r));
  };
  const load = async () => {
    if (busyNow || !open || held()) return;
    busyNow = true;
    const want = view;
    try {
      if (want === "busy") rows = await call("hogs");
      else if (want === "perf") return;
      else if (want === "procs") procs = await call("procs");
      else if (want === "svcs") svcs = await call("services");
      else {
        apps = await call("apps");
        for (const k of [...asked]) if (!apps.apps.some(a => a.key === k)) asked.delete(k);  // it closed
      }
      if (!open || held() || want !== view) return;
      loaded = true;
      draw();
      if (want === "svcs") return;
      const need = [...new Set((want === "busy" ? rows : want === "procs" ? shown().slice(0, 120) : [...apps.apps, ...(apps.system || [])]).map(r => r.ico).filter(i => i && !(i in ICO)))];
      if (need.length) {
        const got = await call("app_icons", need) || {};
        for (const i of need) ICO[i] = got[i] || "";
        if (open && !held() && want === view) draw();
      }
    } catch { /* call already showed the error; keep refreshing */ }
    finally { busyNow = false; if (open && want !== view) load(); }
  };
  const tech = on => { bg.classList.toggle("tech-on", on); $("[data-tech]", bg).textContent = on ? "Hide technical details" : "Show technical details"; $("[data-tech]", bg).setAttribute("aria-pressed", on); localStorage.setItem("lanes-tech", on ? "1" : ""); };
  tech(!!localStorage.getItem("lanes-tech"));
  $("[data-tech]", bg).onclick = () => tech(!bg.classList.contains("tech-on"));
  seg($("#hog-view", bg), view, v => { view = hogView = v; loaded = false; find = ""; $("[data-find]", bg).value = ""; draw(); load(); });
  $("[data-find]", bg).addEventListener("input", e => { find = e.target.value; draw(); });
  $("[data-svc-run] input", bg).addEventListener("change", e => { runOnly = e.target.checked; draw(); });
  let sampleTimer, listTimer, cycle = 0;
  async function sample(mine = cycle) {  // the performance graphs: one sample a second while the panel is open
    if (!open || document.hidden) return;
    try {
      const s = await call("perf");
      if (mine !== cycle) return;
      if (perfPrev) {
        const dt = Math.max(0.2, s.t - perfPrev.t);
        s.dr = s.disk && perfPrev.disk ? [0, 1].map(i => Math.max(0, s.disk[i] - perfPrev.disk[i]) / dt) : null;
        s.nr = s.net && perfPrev.net ? [0, 1].map(i => Math.max(0, s.net[i] - perfPrev.net[i]) / dt) : null;
        perfH.push(s); if (perfH.length > PERF_N) perfH.shift();
      }
      perfPrev = s;
      if (open && view === "perf") draw();
    } catch {}
    if (mine === cycle && open && !document.hidden) sampleTimer = setTimeout(sample, 1000);
  }
  async function again(mine = cycle) {
    await load();
    if (mine === cycle && open && !document.hidden) listTimer = setTimeout(again, 2500);
  }
  function visibility() {
    ++cycle;
    clearTimeout(sampleTimer); clearTimeout(listTimer);
    if (!document.hidden && open) { sample(); again(); }
  }
  const close = () => {
    open = false; closeHogs = null; visibility(); document.removeEventListener("visibilitychange", visibility); bg.remove();
    const left = rows.filter(r => r.eased || r.held).length;
    if (left) toast(`${left} app${left > 1 ? "s" : ""} still eased or paused. Memory › Busy now › Undo all puts them back.`, 4500);
  };
  const endTree = async (label, key, pids, btn) => {  // asks first, naming what ends and what stays; true when it went ahead
    const t = await call("app_tree", key, pids);
    const names = l => l.slice(0, 8).map(n => n.replace(/\.exe$/i, "")).join(", ") + (l.length > 8 ? ` and ${l.length - 8} more` : "");
    const body = (t.count ? `Ends ${label} and the ${t.count} process${t.count > 1 ? "es" : ""} it started: ${names(t.ends)}.`
        : `${label} hasn't started any other programs, so this ends ${label} alone.`)
      + (t.kept.length ? ` Left running (protected): ${names(t.kept)}.` : "") + " Anything not saved in them is lost.";
    if (!(await modal({ title: `End ${label} and what it started?`, ok: "End tree", danger: true, body }))) return false;
    const res = await busy(btn, () => call("app_end_tree", key, pids));
    toast(res.ended ? `Ended ${res.ended} process${res.ended > 1 ? "es" : ""}.${res.kept.length ? ` Left running: ${names(res.kept)}.` : ""}`
      : `Windows didn't let Lanes end ${label}.`, 5000);
    await new Promise(res2 => setTimeout(res2, 800));
    return true;
  };
  bg.addEventListener("click", async e => {
    const b = e.target.closest("[data-hog]");
    if (b && (b.dataset.hog === "end" || b.dataset.hog === "tree")) {
      const r = rows.find(x => x.name === b.dataset.n);
      if (!r) return;
      const label = r.name.replace(/\.exe$/i, ""), key = r.name.toLowerCase();
      if (b.dataset.hog === "tree") { if (await endTree(label, key, r.pids, b)) await load(); return; }
      if (!(await modal({ title: `End ${label}?`, ok: "End task", danger: true,
        body: `${r.pids.length > 1 ? `All ${r.pids.length} of its processes end` : "It ends"} straight away. Anything not saved in it is lost. Programs it started keep running.` }))) return;
      const res = await busy(b, () => call("app_close", key, r.pids, true));
      toast(res.ended ? `${label} ended.` : `Windows didn't let Lanes end ${label}.`);
      await new Promise(res2 => setTimeout(res2, 800));
      return load();
    }
    if (b) {
      const act = b.dataset.hog, name = b.dataset.n;
      if (act === "close" && !(await modal({ title: `Close ${name.replace(/\.exe$/i, "")}?`, ok: "Close it",
        body: "Its windows get the same request as clicking X, so it can ask you to save first. If it has no window, Lanes ends it." }))) return;
      const n = await busy(b, () => call("hog_act", act, name));
      if (!n && act !== "undo") toast(`Windows didn't let Lanes change ${name}.`);
      await load();
    }
    if (e.target.closest("[data-sys]")) { showSys = !showSys; return draw(); }
    const th = e.target.closest("[data-sort]");
    if (th) { sortBy = [th.dataset.sort, sortBy[0] === th.dataset.sort ? -sortBy[1] : (th.dataset.sort === "name" ? 1 : -1)]; return draw(); }
    if (e.target.closest("[data-svc-open]")) { if (!(await call("services_open"))) toast("Windows didn't open Services."); return; }
    const pb = e.target.closest("[data-proc]");
    if (pb) {
      const name = pb.dataset.n, label = name.replace(/\.exe$/i, ""), pid = +pb.dataset.pid, polite = pb.dataset.proc === "close";
      if (!(await modal(polite ? { title: `Close ${label}?`, ok: "Close", body: "Lanes sends the same request as clicking its X and never ends it itself." }
        : { title: `End ${label} (${pid})?`, ok: "End task", danger: true, body: "This one process ends straight away. Anything not saved in it is lost. The rest of the program may keep running." }))) return;
      const res = await busy(pb, () => call("proc_end", pid, name));
      toast(res.ended ? `${label} (${pid}) ended.` : res.asked ? `Asked ${label} to close.` : `Windows didn't let Lanes end ${label}.`);
      await new Promise(r => setTimeout(r, 700));
      return load();
    }
    const a = e.target.closest("[data-app]");
    if (a && a.dataset.app === "tree") {
      const r = apps.apps.find(x => x.key === a.dataset.k);
      if (!r) return;
      if (await endTree(r.label, r.key, r.pids, a)) { asked.delete(r.key); await load(); }
      return;
    }
    if (a) {
      const r = apps.apps.find(x => x.key === a.dataset.k);
      if (!r) return;
      const force = a.dataset.app === "end";
      const ok = force
        ? await modal({ title: `End ${r.label}?`, ok: "End task", danger: true, body: "It ends straight away. Anything not saved in it is lost. Programs it started keep running." })
        : r.polite
          ? await modal({ title: `Close ${r.label}?`, ok: "Close", body: /claude/i.test(r.name)
              ? "Lanes sends the same request as clicking its X. Any Claude sessions running in it stop." : "Lanes sends the same request as clicking its X and never ends it itself. Vanguard keeps running." })
        : r.kind === "window"
          ? await modal({ title: `Close ${r.label}?`, ok: "Close", body: "Its windows get the same request as clicking X, so it can ask you to save first." })
          : false;
      if (!ok) return;
      const res = await busy(a, () => call("app_close", r.key, r.pids, force));
      if (res.asked) { asked.add(r.key); toast(`Asked ${r.label} to close.`); }
      else if (res.ended) { asked.delete(r.key); toast(`${r.label} closed.`); }
      else if (res.busy) toast(`${r.label} has a dialog open (saving or opening a file?). Answer that first, then close it.`, 6000);
      else if (res.denied) toast(`${r.label} runs as administrator, so Lanes can't ask it to close. Close it from its own window.`, 6000);
      else toast(`Windows didn't let Lanes close ${r.label}.`);
      await new Promise(res2 => setTimeout(res2, 1200));
      await load();
    }
    const ua = e.target.closest("[data-undo-all]");
    if (ua) { if (await busy(ua, async () => { await call("hog_act", "undo", ""); return 1; })) await load(); return; }
    const ea = e.target.closest("[data-ease-all]");
    if (ea) { if (await busy(ea, async () => { for (const r of rows.filter(easable)) await call("hog_act", "ease", r.name); return 1; })) await load(); return; }
  });
  bg.addEventListener("keydown", e => {
    const th = e.target.closest("th[data-sort]");
    if (th && (e.key === "Enter" || e.key === " ")) {
      e.preventDefault();
      sortBy = [th.dataset.sort, sortBy[0] === th.dataset.sort ? -sortBy[1] : (th.dataset.sort === "name" ? 1 : -1)];
      draw();
    }
  });
  $("#v-memory .stack").append(bg);
  closeHogs = close;
  draw();
  document.addEventListener("visibilitychange", visibility);
  visibility();
}

// ---------- help: problem reports and the first-run guide ----------
async function showReport() {
  const r = await call("problem_report");
  const bg = document.createElement("div");
  bg.className = "modal-bg";
  bg.innerHTML = `<div class="modal wide" role="dialog"><h3>Report a problem</h3>
    <p>GitHub opens in your browser with this filled in. Add what happened, then press Submit there. Nothing is sent until you do.</p>
    <pre class="report">${esc(r.text)}</pre>
    <div class="acts"><button class="btn ghost" data-x>Close</button><button class="btn" data-copy>Copy</button>
      <button class="btn primary" data-open>${icon("ext")}Open GitHub</button></div></div>`;
  const close = mountModal(bg, () => close());
  bg.addEventListener("click", async e => {
    if (e.target === bg || e.target.closest("[data-x]")) close();
    if (e.target.closest("[data-copy]")) { await navigator.clipboard.writeText(r.text); toast("Copied"); }
    if (e.target.closest("[data-open]")) { call("open_link", r.url); call("crash_notice", true); $("#crash-note")?.remove(); close(); }
  });
}
const GUIDE = [
  ["Modes", "gamepad", "A mode sets up your PC for one job. Gaming pauses heavy background jobs, calms other apps, switches the power plan, frees RAM and turns on Do Not Disturb; Focus keeps notifications quiet. Pick one on Home and press Turn on. Gaming can wait armed and turn on by itself when a game starts."],
  ["Hotkeys", "target", "They work anywhere, even inside a game: Ctrl+Alt+G Gaming on or off, Ctrl+Alt+F Focus, Ctrl+Alt+O any mode off, Ctrl+Alt+M frees RAM, Ctrl+Alt+L shows Lanes, Ctrl+Alt+S takes a screenshot (outside games). Check Settings for alternate shortcuts if another app already uses these."],
  ["Lanes keeps running", "power", "Closing the window keeps Lanes by the clock in the tray, ready for your next game. Use Quit in the tray menu to stop it. When a mode ends, everything goes back the way it was."],
  ["Admin tweaks", "shield", "Pausing Windows Update, upload caps and Windows' own cleanup need admin. Turn on Admin tweaks in Settings once: Windows asks you, then Lanes can do only those things."],
  ["Clean and check", "broom", "Clean up frees disk space without touching cookies, passwords or your files. Settings › Drivers shows your BIOS, chipset driver and Windows updates."],
];
function showGuide(step = 0) {
  $(".guide-bg")?.unmount();
  const [title, ic, text] = GUIDE[step], last = step === GUIDE.length - 1;
  const bg = document.createElement("div");
  bg.className = "modal-bg guide-bg";
  bg.innerHTML = `<div class="modal guide" role="dialog"><div class="guide-ic">${icon(ic)}</div>
    <div class="muted small">${step + 1} of ${GUIDE.length}</div><h3>${esc(title)}</h3><p>${esc(text)}</p>
    <div class="dots">${GUIDE.map((_, i) => `<i class="${i === step ? "on" : ""}"></i>`).join("")}</div>
    <div class="acts">${last ? "" : `<button class="btn ghost" data-skip>Skip</button>`}${step ? `<button class="btn" data-back>Back</button>` : ""}
      <button class="btn primary" data-next>${last ? "Done" : "Next"}</button></div></div>`;
  const finish = () => { bg.unmount(); call("guide", true); };
  bg.addEventListener("click", e => {
    if (e.target.closest("[data-skip]")) finish();
    else if (e.target.closest("[data-back]")) showGuide(step - 1);
    else if (e.target.closest("[data-next]")) last ? finish() : showGuide(step + 1);
  });
  bg.unmount = mountModal(bg, finish);
}
async function wireHelp() {
  if (wireHelp.done) return;  // once per page
  wireHelp.done = true;
  $("#h-report").onclick = e => busy(e.currentTarget, showReport);
  $("#h-guide").onclick = () => showGuide(0);
  if (!(await call("guide"))) showGuide(0);
  if (await call("crash_notice")) {
    const n = document.createElement("div");
    n.className = "banner warn"; n.id = "crash-note";
    n.innerHTML = `<div class="txt">Lanes ran into an error since you last looked. A report helps get it fixed.</div>
      <button class="btn sm ghost" data-dismiss>Dismiss</button><button class="btn sm primary" data-report>Report…</button>`;
    n.addEventListener("click", e => {
      if (e.target.closest("[data-report]")) showReport();
      if (e.target.closest("[data-dismiss]")) { call("crash_notice", true); n.remove(); }
    });
    $("#notice").prepend(n);
  }
}

// ---------- tabs and theme ----------
function showTab(v, directSection = "") {
  if(v!=="pc" && !$("#noise-stop").disabled)$("#noise-stop").click();
  if(v!=="pc" && !$("#path-stop").hidden)$("#path-stop").click();
  tab = v;
  $$(".view").forEach(el => el.classList.toggle("on", el.id === "v-" + v));
  $$(".view:not(.on) dialog[open]").forEach(d => d.close());  // a page that is left must not keep the window blocked
  pagePolls.forEach(update => { if (update.view !== v) update(); });
  if (v !== "memory") closeHogs?.();
  if (S && v === "modes") { renderTiles(); renderOptimized(); renderJobs(); }
  if (S && v === "settings" && !directSection) renderSettings();
  window.shellTab?.(v, directSection);
  if (v === "mouse") {
    loadMouse(); loadDpi();
    const mine = ++vibRevision;
    call("vib").then(v => { if (mine === vibRevision) { V = v; loadGames(); } });
  }
  if (v === "vibrance") loadVib();
  if (v === "smooth") { loadSmooth(); loadHistory(); }
  if (v === "settings") {
    pollDailyBackup.stop();
    if (directSection === "Startup apps") loadStartup();
    else {
      loadBackupStatus().then(info => {
        if (info?.schedule?.on && !savingBackupSchedule && $("#bk-daily").checked) pollDailyBackup();
      });
      loadCli(); loadBrowser(); loadRam(); loadKeys(); loadNet(); loadStartup(); loadDriver();
    }
  }
  if (v === "focus") renderPomo();
  if (v === "clean") {
    if (directSection === "Disk space") loadStorage();
    else {
      if (!CL.scan) loadClean();
      loadStorage(); if (!DH.r) loadDisks(); wireDriveAlerts(); loadBattery(); loadJunk();
    }
  }
  if (v === "monitors") { loadMonitors(); loadBoxes(); }
  if (v === "search") loadFind();
  if (v === "speed") loadSpeed();
  if (v === "files") loadFiles();
  if (v === "memory") loadHogs();
  if (v !== "toolbox") window.cancelLanesWrite?.();
  if (v === "toolbox") {
    if (window.openToolbox) window.openToolbox();
    else if (!$("#kit-loader")) {
      const script=document.createElement("script");
      script.src="kit.js";
      script.id="kit-loader";
      script.onload=()=>window.openToolbox();
      script.onerror=()=>{
        script.remove();
        $("#kit-status").textContent="Open Toolbox again to retry.";
      };
      document.head.append(script);
    }
  }
  if (v === "convert") loadConvert();
  if (v === "apps") loadApps();
  if (v === "torrents") loadTorrents();
  if (v === "phone") loadPhone();
  if (v === "ai") loadAi();
  if (v === "proxies") loadProxies();
  if (v === "shots") loadShots();
  if (v === "record") { loadShots(); loadRec(); }
  if (v === "downloads") { loadDl(); loadTidy(); }
  if (v === "pc") loadPC();
  clearInterval(clockTimer);
  if (v === "focus" && !document.hidden) { renderFocus(); clockTimer = setInterval(renderFocus, 1000); }
}

// ---------- actions ----------
const ACTS = {
  async update(btn) { const r = await busy(btn, () => call("install_update")); if (r) toast(r, 6000); },
  async admin(btn) {
    if (S.admin_can === false) return toast("Admin tweaks need a Windows administrator account, and this one is a standard account. Everything else in Lanes works without them.", 8000);
    toast("Windows will ask for permission. Click Yes.");
    const ok = await busy(btn, () => call("allow_admin"));
    toast(ok ? "Admin tweaks on." : "Not allowed. Nothing changed.");
    if (tab === "smooth") loadSmooth();
  },
  async "ra-install"(btn) { const r = await busy(btn, () => call("ra_install")); if (r) { toast(r.msg, 6000); loadMouse(); } },
  async "ra-licence"(btn) { await busy(btn, () => call("ra_licence")); },
  async "ra-dir"(btn) { const r = await busy(btn, () => call("mouse_dir")); if (r) toast(r, 5000); loadMouse(); },
};
document.addEventListener("click", async e => {
  const a = e.target.closest("[data-act]");
  if (a) return ACTS[a.dataset.act](a);
  const t = e.target.closest(".tile");
  if (t && S.armed) S = await api.state();  // a hotkey or the tray may have turned the mode off since the last refresh
  if (t && !S.armed) { picked = t.dataset.name; renderTiles(); }
  const j = e.target.closest("[data-job]");
  if (j) {
    const id = j.closest("tr").dataset.id, job = S.jobs.find(x => x.id === id), act = j.dataset.job;
    if (busyJobs.has(id)) return;
    return busy(j, async () => {
      if (act === "end" && job?.running && !await modal({ title: `End ${job.kind}?`, body: "Unsaved work in it will be lost.", ok: "End it", danger: true })) return;
      busyJobs.add(id);
      renderJobs();
      try {
        const r = await call(act === "end" ? "end_job" : "pause_job", ...(act === "end" ? [id, !job?.running] : [id, act === "pause"]));
        if (r) toast(r);
      } finally {
        busyJobs.delete(id);
        renderJobs();
      }
    });
  }
  const lk = e.target.closest("[data-link]");
  if (lk) return call("open_link", lk.dataset.link);
  const vb = e.target.closest("[data-vib]");
  if (vb) return busy(vb, () => updateVib("vib_edit", null, null, null, null, vb.closest("tr").dataset.app));
});

// ---------- "right now" chips and search, by the tabs ----------
let NOW = null, NET_PREV = null, NET_RATE = null;
function popMenu(anchor, items) {
  popMenu.close?.();
  const m = document.createElement("div");
  m.className = "pop";
  m.innerHTML = items.map((it, i) => it === "-" ? `<hr>` : it.head ? `<div class="pop-h">${esc(it.head)}</div>`
    : `<button data-i="${i}"${it.on ? ` class="on"` : ""}${it.off ? " disabled" : ""}>${esc(it.label)}${it.on ? `<svg class="i"><use href="#check"/></svg>` : ""}</button>`).join("");
  document.body.append(m);
  const r = anchor.getBoundingClientRect();
  m.style.top = Math.max(8, r.bottom + 6 + m.offsetHeight > innerHeight ? r.top - 6 - m.offsetHeight : r.bottom + 6) + "px";
  m.style.left = Math.max(8, Math.min(r.left, innerWidth - m.offsetWidth - 8)) + "px";
  const close = (restore = true) => {
    m.remove(); popMenu.close = null;
    document.removeEventListener("pointerdown", away, true);
    document.removeEventListener("keydown", key, true);
    if (restore) anchor.focus?.({ preventScroll: true });
  };
  const away = e => { if (!m.contains(e.target) && !anchor.contains(e.target)) close(false); };
  const buttons = $$("button:enabled", m);
  const key = e => {
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); }
    else if (e.key === "Tab") close();
    else if (buttons.length && ["ArrowDown", "ArrowUp"].includes(e.key)) {
      e.preventDefault(); e.stopPropagation();
      const i = buttons.indexOf(document.activeElement);
      buttons[(i + (e.key === "ArrowDown" ? 1 : -1) + buttons.length) % buttons.length].focus();
    }
  };
  popMenu.close = close;
  document.addEventListener("pointerdown", away, true);
  document.addEventListener("keydown", key, true);
  buttons[0]?.focus({ preventScroll: true });
  m.onclick = e => { const b = e.target.closest("button[data-i]"); if (b) { close(); items[+b.dataset.i].run(); } };
}
function goTab(v, sel) {
  if (sel) {
    const target = typeof sel === "string" ? $(sel) : sel;
    const owner = target?.closest?.(".view")?.id?.slice(2);
    if (owner) v = owner;
  }
  seg($("#tabs"), v, showTab); showTab(v);
  if (sel) setTimeout(() => { if (tab !== v) return; const el = typeof sel === "string" ? $(sel) : sel; revealSection(el); el?.scrollIntoView({ block: "start", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth" }); el?.classList.add("flash"); setTimeout(() => el?.classList.remove("flash"), 1400); }, 60);
}
const NEXT = { drives: () => goTab("clean", "#dh-card"), battery: () => goTab("clean", "#bat-card"), faceit: () => goTab("mouse"), update: () => goTab("settings", "#s-upd"), disk: () => goTab("clean", "#cl-groups"), watch: () => goTab("clean", "#dh-card"),
  loose: () => goTab("downloads", "#td-card"), up: () => showHogs("perf") };
function nextLine(n) {  // the most pressing thing: [key, the line, the button]
  const gb = b => b >= 1024 ** 3 ? Math.floor(b / 1024 ** 3) + " GB" : fmtB(b), days = Math.floor((n.up || 0) / 86400);
  return [n.drives?.level === "bad" && ["drives", "A drive is failing. Copy what matters off it first.", "See which"],
    n.battery && !n.battery.plugged && n.battery.pct <= 20 && ["battery", `The battery is at ${n.battery.pct}%.`, "Battery"],
    n.faceit && ["faceit", "FACEIT is running, so your mouse curve is on hold.", "Mouse"],
    n.disk && n.disk.free / n.disk.total < .1 && ["disk", `${n.disk.root} has only ${gb(n.disk.free)} left.`, "Free up space"],
    n.drives?.level === "watch" && ["watch", "One of your drives is wearing out.", "See which"],
    S.update && ["update", `Lanes ${S.update.version} is ready.`, "See the update"],
    n.loose && ["loose", `Downloads has ${n.loose} loose files.`, "Tidy them"],
    days >= 14 && ["up", `This PC has been on for ${days} days. A restart finishes updates and frees memory.`, "What's running"]].find(x => x && !(n.later || []).includes(x[0]));
}
function renderNow() {
  const n = NOW, box = $("#now");
  if (!n || !box || !S) return;
  // Home uses the note and counters. All tools calls renderNow synchronously on open.
  const ae = document.activeElement;
  const next = nextLine(n), note = $("#h-note");  // Home says one thing at a time, and only when something needs you
  const keepNote = ae && note.contains(ae) ? (ae.dataset.next ? ["next", ae.dataset.next] : ae.dataset.later ? ["later", ae.dataset.later] : null) : null;
  setVal(note, next ? `<span>${esc(next[1])}</span><button data-next="${next[0]}">${esc(next[2])}</button><button class="nx" data-later="${next[0]}">Not now</button>` : "");
  if (keepNote && !note.contains(document.activeElement)) $(`[data-${keepNote[0]}="${keepNote[1]}"]`, note)?.focus({ preventScroll: true });
  Top.numbers();
  if (renderNow.line !== !!next) { renderNow.line = !!next; window.Home?.layout(); }  // the cards make room for it
  if (!$(".app").classList.contains("tools-on")) return;
  const live = S.armed ? (S.live ? "on" : "armed") : "";
  const chip = (k, icon, text, tip, cls = "") => `<button class="nchip ${cls}" data-now="${k}" data-tip="${esc(tip)}"><svg class="i"><use href="#${icon}"/></svg><span>${text}</span></button>`;
  const all = [
    n.game ? chip("game", "target", esc(n.game.replace(/(-win64-shipping)?\.exe$/i, "")), "In front now. Its vibrance and resolution follow it.", "hot") : "",
    chip("mode", "layers", S.armed ? `${esc(S.armed)}<i>${live}</i>` : "No mode", S.armed ? "The mode Lanes runs. Click to switch or turn it off." : "Click to turn a mode on.", S.armed ? "act" : ""),
    n.battery ? chip("battery", "battery", `${n.battery.pct}%${n.battery.plugged ? "<i>plugged in</i>" : ""}`, "Battery charge now. Click for its health.", !n.battery.plugged && n.battery.pct <= 20 ? "warn" : "") : "",
    n.faceit ? chip("faceit", "shield", "FACEIT: mouse held", "Lanes doesn't change your mouse curve while FACEIT runs.", "warn")
      : n.mouse_set ? chip("mouse", "mouse", n.mouse ? esc(n.mouse) : "Mouse…", "The mouse curve in use now. Click to switch to a saved curve.") : "",
    chip("vib", "palette", n.vib.on ? `Vibrance ${n.vib.pct}%${n.vib.game ? "<i>game</i>" : ""}` : "Vibrance off", n.vib.on ? "Colour strength now. Click to turn it off or change it." : "Click to turn vibrance on."),
    n.look ? chip("look", "monitor", esc(n.look), "The look on your screens. Click to put one look on every screen.") : "",
    n.disk ? chip("disk", "hdd", `${esc(n.disk.root)} ${n.disk.free >= 1024 ** 3 ? Math.floor(n.disk.free / 1024 ** 3) + " GB" : fmtB(n.disk.free)} free`, "Free space on the Windows drive. Click for the storage map.", n.disk.free / n.disk.total < 0.1 ? "warn" : "") : "",
    n.drives?.level ? chip("drives", "disc", n.drives.level === "good" ? `Drives good` : n.drives.level === "bad" ? "Drive failing" : "Drive: watch",
      `Health of your ${n.drives.n} drive${n.drives.n === 1 ? "" : "s"}. Click for details.`, n.drives.level === "bad" ? "bad" : n.drives.level === "watch" ? "warn" : "") : "",
    NET_RATE ? chip("net", "activity", `↓ ${rate(NET_RATE[0])}`, `Network now: down ${rate(NET_RATE[0])}, up ${rate(NET_RATE[1])}, all apps. Click for the performance graphs.`) : "",
    chip("up", "clock", `Up ${n.up >= 86400 ? Math.floor(n.up / 86400) + "d " : ""}${Math.floor(n.up % 86400 / 3600)}h ${Math.floor(n.up % 3600 / 60)}m`, "Time since Windows started. A restart now and then clears leaks and finishes updates."),
  ].filter(Boolean);
  const keepNow = ae && box.contains(ae) ? ae.dataset.now : "";
  setVal(box, all.join(""));
  if (keepNow && !box.contains(document.activeElement)) $(`[data-now="${keepNow}"]`, box)?.focus({ preventScroll: true });
  const chips = [...box.children];  // narrow window: the least important chips go first, from the right
  chips.forEach(c => { if (c.hidden) c.hidden = false; });
  const width = box.clientWidth, widths = chips.map(c => c.offsetWidth);
  const firstWide = widths.findIndex(w => w > width);
  if (firstWide >= 0) chips.slice(Math.max(1, firstWide)).forEach(c => c.hidden = true);
}
async function loadNow() {
  loadNow.lastRead = performance.now();
  try {
    const mine = loadNow.revision = (loadNow.revision || 0) + 1;
    // All tools uses visibility and inert, so a hidden chip may still have a layout box.
    const chips = !document.hidden && $(".app").classList.contains("tools-on") &&
      !$("#tools").inert && !!$("#now").getClientRects().length;
    const mouse = chips && $('#now [data-now="mouse"]');
    // No chip yet on first open. Let the bridge discover whether Raw Accel is available.
    const readMouse = chips && !$('#now [data-now="faceit"]') &&
      (!mouse || (!mouse.hidden && !!mouse.getClientRects().length));
    const n = await call("now", chips, readMouse);
    if (mine !== loadNow.revision) return;
    NOW = n;
    const t = NOW.net;
    if (t && NET_PREV && t.t > NET_PREV.t) NET_RATE = [Math.max(0, t.down - NET_PREV.down) / (t.t - NET_PREV.t), Math.max(0, t.up - NET_PREV.up) / (t.t - NET_PREV.t)];
    NET_PREV = t;
    renderNow();
  } catch {}
}

function syncHomeControls() {
  window.Home?.syncControls?.();
  syncHomeRadios?.();
}
async function nowClick(k, el) {
  const n = NOW;
  if (k === "game") return goTab("vibrance");
  if (k === "faceit") return goTab("mouse");
  if (k === "battery") return goTab("clean", "#bat-card");
  if (k === "disk") return goTab("clean", "#st-card");
  if (k === "drives") return goTab("clean", "#dh-card");
  if (k === "net" || k === "up") return showHogs("perf");
  if (k === "mode") return popMenu(el, [{ head: "Mode" }, ...S.modes.map(m => ({ label: m.name, on: m.name === S.armed,
    run: async () => { S.armed = await call("activate", m.name); renderTiles(); renderNow(); toast(`${m.name} ${m.auto ? "is armed: it turns on when a game starts" : "is on"}`); } })),
    "-", { label: "Turn off", off: !S.armed, run: async () => { await call("activate", null); S.armed = null; renderTiles(); renderNow(); toast("Mode off. Everything went back."); } }]);
  if (k === "mouse") return popMenu(el, [{ head: "Saved curves" }, ...(n.curves.length ? n.curves.map(c => ({ label: c, on: c === n.mouse,
    run: async () => { const err = await call("now_curve", c); toast(err || `Mouse curve: ${c}`); loadNow(); } })) : [{ label: "None saved yet", off: true, run() {} }]),
    "-", { label: "Open Mouse", run: () => goTab("mouse") }]);
  if (k === "vib") return popMenu(el, [{ label: n.vib.on ? "Turn vibrance off" : "Turn vibrance on",
    run: async () => { await call("vib_edit", !n.vib.on); toast(n.vib.on ? "Vibrance off." : "Vibrance on."); loadNow(); } }, { label: "Open Vibrance", run: () => goTab("vibrance") }]);
  if (k === "look") return popMenu(el, [{ head: "Every screen" }, ...n.looks.map(l => ({ label: l, on: l === n.look,
    run: async () => { const r = await call("now_look", l); toast(r.ok ? `${l} on ${r.ok} of ${r.of} screen${r.of === 1 ? "" : "s"}.` : "No screen took the look. Open Monitors to see why."); loadNow(); } })),
    "-", { label: "Open Monitors", run: () => goTab("monitors") }]);
}
const TAB_NAMES = { overview: "Home", files: "Files", apps: "Apps", torrents: "Torrents", phone: "Phone", ai: "AI", proxies: "Proxies", toolbox: "Toolbox", convert: "Convert", shots: "Screenshots", record: "Screen recorder", speed: "Internet speed", modes: "Modes", optimize: "Optimizer", mouse: "Mouse", vibrance: "Vibrance", monitors: "Monitors", smooth: "Smoothness", focus: "Focus", clean: "Clean", search: "Search", downloads: "Downloads", pc: "PC", settings: "Settings" };
function searchItems() {
  const out = [];
  // Search navigates to the control. It never restores data or changes the schedule.
  const backupControl = selector => {
    shellGo("settings");
    openSection("Backup");
    const target = $(selector);
    if (target.hidden || target.disabled) {
      const card = $("#bk-in").closest(".card");
      card.tabIndex = -1;
      card.focus();
      toast(target.hidden ? "No session backups available." : "This backup control is currently unavailable.");
      return;
    }
    target.scrollIntoView({block:"nearest"});
    target.focus({preventScroll:true});
  };
  for (const [v, name] of Object.entries(TAB_NAMES)) {
    out.push({ label: name, kind: "Tab", run: () => goTab(v) });
    $$(`#v-${v} .card-head h2`).forEach(h => out.push({ label: h.textContent.trim(), kind: name, run: () => goTab(v, h.closest(".card")) }));
  }
  const acts = [
    ["Backups", "Files", () => {shellGo("files"); return fxPower();}],
    ["File locks", "Files", () => {shellGo("files"); return fxLocks();}],
    ["Recover sessions", "Settings", () => backupControl("#bk-recover")],
    ["Restore backup", "Settings", () => backupControl("#bk-in")],
    ["Daily backup", "Settings", () => backupControl("#bk-daily")],
    ["Clipboard history", "Tools", () => openUtility("clips")],
    ["Window layouts", "Tools", () => openUtility("windows")],
    ["Image viewer", "Tools", () => openUtility("viewer")],
    ["Extract 7z and RAR archives", "Files", () => {shellGo("files");fxArchives();}],
    ["Quick Search layout and global shortcut", "Settings", () => {shellGo("settings");openSection("Page layouts");$("#qs-global").focus();}],
    ["Free RAM on its own when it runs low", "Settings", () => goTab("settings", "#rk-on")],
    ["Free RAM now", "Action", () => $("#free-ram").click()],
    ["Disk space", "Clean up", () => goTab("clean", "#st-card")],
    ["Drive health", "Clean", () => goTab("clean", "#dh-card")],
    ["Project junk, node_modules and build folders", "Clean", () => goTab("clean", "#pj-card")],
    ["Desktop boxes: folders, notes, to-dos, clock", "Monitors", () => goTab("monitors", "#bx-card")],
    ["Performance check: what holds back my frame rate", "PC", () => goTab("pc", "#tune-card")],
    ["Remove apps that came with Windows, or put them back", "PC", () => goTab("pc", "#wa-card")],
    ["Search inside my files, documents and screenshots", "Search", () => goTab("search")],
    ["Download a video or its sound from a link", "Downloads", () => goTab("downloads")],
    ["App report: licence, signature, updates and what can drive an app", "PC", () => goTab("pc", "#ia-card")],
    ["Command line, let scripts and AI apps use Lanes", "Settings", () => goTab("settings", "#cli-card")],
    ["Tidy my Downloads folder, sort files into folders", "Downloads", () => goTab("downloads", "#td-card")],
    ["Old installers in Downloads", "Clean", () => goTab("clean", "#oi-card")],
    ["Never clean these files and folders", "Clean", () => goTab("clean", "#kl-card")],
    ["Optimize a drive, TRIM, defragment", "Clean", () => goTab("clean", "#dh-card")],
    ...(NOW?.battery ? [["Battery health", "Clean", () => goTab("clean", "#bat-card")], ["Battery report", "Battery", () => goTab("clean", "#bat-card")]] : []),
    ["SSD wear and disk temperature", "Drive health", () => goTab("clean", "#dh-card")],
    ["What fills my drive", "Disk space", () => goTab("clean", "#st-card")],
    ["Page layouts, Sidebar, Dock, Compact, Toolbox layout, Category browser, Visual catalogue, Workspace", "Settings", () => { shellGo("settings"); openSection("Page layouts"); }],
    ["VPN, countries, locations, reconnect", "Action", () => window.openLanesVPN()],
    ["Quick controls, Wi-Fi, Bluetooth, devices, audio, battery saver", "Action", () => window.openQuick()],
    ["Device controls, audio and power", "PC", () => goTab("pc", "#tools-card")],
    ["Connection test, ping, jitter and DNS", "PC", () => goTab("pc", "#link-card")],
    ["Floating performance window", "Action", () => $("#float-perf").click()],
    ["This PC, hardware and peripherals", "PC", () => goTab("pc", "#machine-card")],
    ["Maker apps and replacements", "PC", () => goTab("pc", "#maker-card")],
    ["CPU and GPU temperature history", "PC", () => goTab("pc", "#tp-card")],
    ["Data usage per app", "PC", () => goTab("pc", "#nu-card")],
    ["Event log, crashes and errors", "PC", () => goTab("pc", "#ev-card")],
    ["Uninstall apps, app sizes", "PC", () => goTab("pc", "#ia-card")],
    ["Find duplicate files", "PC", () => goTab("pc", "#du-card")],
    ["Memory manager: what is running", "Your PC", () => showHogs()],
    ["Processes", "Memory", () => showHogs("procs")],
    ["Services", "Memory", () => showHogs("svcs")],
    ["Performance graphs", "Memory", () => showHogs("perf")],
    ["All apps", "Memory", () => showHogs("all")],
    ["Add a game", "Action", () => $("#add-game").click()],
    ["Turn the mode off", "Mode", () => S.armed && call("activate", null).then(() => { S.armed = null; renderTiles(); loadNow(); })],
    ["Check for updates", "Settings", () => goTab("settings", "#s-check")],
  ];
  acts.forEach(([label, kind, run]) => out.push({ label, kind, run }));
  (S.modes || []).forEach(m => out.push({ label: `${m.name} mode`, kind: "Turn on", run: async () => { S.armed = await call("activate", m.name); renderTiles(); loadNow(); toast(`${m.name} is on`); } }));
  (NOW?.curves || []).forEach(c => out.push({ label: c, kind: "Mouse curve", run: async () => { toast(await call("now_curve", c) || `Mouse curve: ${c}`); loadNow(); } }));
  (NOW?.looks || []).forEach(l => out.push({ label: `${l} look`, kind: "Every screen", run: async () => { const r = await call("now_look", l); toast(`${l} on ${r.ok} of ${r.of} screens.`); loadNow(); } }));
  if(window.Worksets) out.push(...window.Worksets.commands());
  // Opening a panel is the only search action. No probe or device access while typing.
  for (const [key, label] of Object.entries({
    rules:"Lanes Automations", recovery:"Recovery Centre", replace:"Lanes App Replacement",
    workspace:"Lanes Workspaces", health:"Lanes Health", timeline:"Lanes Timeline",
    game:"Game Intelligence", meeting:"Meeting Mode", privacy:"Privacy Dashboard", devices:"Device Centre"
  })) {
    const panel = window["Lanes210_" + key];
    if (typeof panel?.open === "function" && (key !== "workspace" || panel.available()))
      out.push({ label, kind:"Lanes tool", run:() => panel.open() });
  }
  for (const [key, label] of Object.entries({
    studio:"Automation Studio", profiles:"Smart Profiles", timeline:"Performance Timeline",
    workspace:"Workspace Plus", alerts:"Notification Centre", recovery:"Recovery Centre 2.0",
    replace:"App Replacement Advisor"
  })) {
    const panel = window["Lanes220_" + key];
    if (typeof panel?.open !== "function" || (panel.available && !panel.available())) continue;
    out.push({ label, kind:"Lanes tool", run:() => panel.open() });
  }
  return out;
}
let pendingQuickSearch=false, quickToolList=null;
window.requestQuickSearch=()=>{
  if(!S){pendingQuickSearch=true;return;}
  const current=$(".srch-bg input");
  if(current)current.focus();
  else showSearch();
};

function showSearch() {
  if (!S || $(".modal-bg,dialog[open]")) return;
  const layout=$("#search-choices [aria-pressed=true]")?.dataset.searchLayout || "filters";
  const categories=["All","Apps","Files","Modes","Settings","Toolbox"];
  let source=searchItems().map(h=>({...h,group:h.kind==="Turn on"?"Modes":h.kind==="Lanes tool"?"Toolbox":"Settings"}));
  const bg=document.createElement("div");
  bg.className="modal-bg srch-bg";
  bg.innerHTML=`<div class="srch-box" data-layout="${layout}">
    <div class="srch-in">${icon("search")}<input placeholder="Search apps, files, modes and tools" aria-label="Quick Search" role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="srch-list" aria-describedby="srch-help" maxlength="160" spellcheck="false" autocomplete="off"><kbd>Esc</kbd></div>
    <div class="qs-filters" role="group" aria-label="Search in">${categories.map(c=>`<button aria-pressed="${c==="All"}">${c}</button>`).join("")}</div>
    <div class="qs-body"><div class="srch-list" id="srch-list" role="listbox" aria-label="Search results"></div><div class="qs-preview"></div></div>
    <div class="qs-foot"><span id="srch-help">↑ ↓ Navigate · Enter to select</span><span role="status"></span></div></div>`;
  const inp=$("input",bg), list=$(".srch-list",bg), preview=$(".qs-preview",bg);
  const labels={Apps:"apps",Files:"file",Modes:"zap",Settings:"sliders",Toolbox:"layers"};
  let hits=[],at=0,category="All",files=[],revision=0,timer,worker,workerTimer,closed=false,moved=false;
  const pending=new Set(),failed=new Set(),started=new Set();
  const wanted=group=>category===group || (category==="All" && !!query());
  const query=()=>inp.value.trim().toLowerCase();
  const score=(h,q)=>{
    const label=h.label.toLowerCase();
    const word=label.split(/\s+/).includes(q);
    const rank=label===q?8:word?6:label.startsWith(q)?5:label.split(/\s+/).some(w=>w.startsWith(q))?4:
      label.includes(q)?3:h.group==="Files"?2:h.kind.toLowerCase().includes(q)?1:0;
    return rank && rank+(h.group==="Apps"?0.5:h.group==="Modes"?0.25:0);
  };
  function render(moveOnly=false){
    const waiting=[...pending].some(wanted), unavailable=[...failed].filter(wanted);
    const hint=category==="Files"&&query().length<2;
    if(!moveOnly)inp.removeAttribute("aria-activedescendant");
    if(moveOnly){
      const old=$(".on",list), next=list.children[at];
      old?.classList.remove("on");
      old?.setAttribute("aria-selected","false");
      next.classList.add("on");
      next.setAttribute("aria-selected","true");
    }else list.innerHTML=hits.map((h,i)=>`<button id="srch-opt-${i}" role="option" tabindex="-1" data-i="${i}" aria-selected="${i===at}" class="${i===at?"on":""}">
      ${icon(labels[h.group])}<span>${esc(h.label)}${layout==="filters"&&h.path?`<small>${esc(h.folder)}</small>`:""}</span><small>${esc(h.kind)}</small></button>`).join("") ||
      `<div class="muted small srch-none">${hint?"Type at least two characters to search indexed files.":waiting?"Searching…":"No matches"}</div>`;
    // Only reference active options after they exist in the list.
    inp.setAttribute("aria-expanded",String(!!hits.length));
    if(hits.length)inp.setAttribute("aria-activedescendant","srch-opt-"+at);
    const h=hits[at];
    preview.innerHTML=h&&layout==="preview"?`${icon(labels[h.group])}<b>${esc(h.label)}</b><small>${esc(h.path||h.kind)}</small>
      <button class="btn primary" data-action="open">${esc(h.verb||(h.group==="Modes"?"Turn on":"Open"))}</button>
      ${h.path&&!h.reveal?'<button class="btn ghost" data-action="folder">Show in folder</button>':""}`:"";
    if(!moveOnly){
      const status=$(".qs-foot [role=status]",bg);
      const message=hint?"Type at least two characters":unavailable.length?unavailable.join(", ")+" unavailable":
        waiting?"Searching…":hits.length===1?"1 result":hits.length+" results";
      if(status.textContent!==message)status.textContent=message;
    }
    list.children[at]?.scrollIntoView({block:"nearest"});
    if(layout==="preview")preview.scrollTop=0;
  }
  function draw(reset=false){
    if(closed)return;
    const q=query(), keep=!reset&&moved?hits[at]:null;
    const pool=source.concat(files).filter(h=>category==="All"||category===h.group);
    hits=q?pool.map(h=>[score(h,q),h]).filter(([s])=>s).sort((a,b)=>b[0]-a[0]).map(x=>x[1]):
      pool.filter(h=>category!=="All"||["Tab","Action"].includes(h.kind));
    hits=hits.slice(0,30);
    if(keep&&!hits.includes(keep))hits.splice(Math.min(at,29),0,keep);
    at=keep?hits.indexOf(keep):0;
    render();
  }
  function finish(){closed=true;clearTimeout(timer);clearTimeout(workerTimer);worker?.terminate();unmount();}
  const go=async(i,folder=false)=>{
    const h=hits[i];
    if(!h||closed)return;
    finish();
    try{
      if(folder){if(!await call("find_reveal",h.path))toast("File is no longer available.");}
      else await h.run();
    }catch{/* call reports the failure */}
  };
  function filter(){
    if(closed)return;
    moved=false;files=[];clearTimeout(timer);
    // Empty All only displays tabs and actions. No app scan or worker until needed.
    for(const group of ["Apps","Toolbox"]){
      if(!wanted(group)||started.has(group))continue;
      started.add(group);pending.add(group);
      if(group==="Apps")loadApps();else loadTools();
    }
    const q=query(),mine=++revision;
    pending.delete("Files");failed.delete("Files");
    if(q.length>=2 && (category==="All"||category==="Files")){
      pending.add("Files");
      timer=setTimeout(async()=>{
        try{
          const rows=await api.quick_files(q);
          if(closed||mine!==revision)return;
          files=rows.map(f=>({...f,label:f.name,kind:"File",group:"Files",verb:f.reveal?"Show in folder":"Open file",
            run:async()=>{const msg=await call("find_open",f.path);if(msg)toast(msg);}}));
        }catch{if(mine===revision)failed.add("Files");}
        if(mine===revision){pending.delete("Files");draw();}
      },180);
    }
    draw(true);
  }
  $(".qs-filters",bg).onclick=e=>{
    const button=e.target.closest("button");if(!button)return;
    category=button.textContent;
    for(const b of button.parentNode.children)b.setAttribute("aria-pressed",String(b===button));
    filter();inp.focus();
  };
  inp.oninput=filter;
  inp.onkeydown=e=>{
    if(e.isComposing)return;
    if(e.key==="Enter"){e.preventDefault();return go(at);}
    if(!["ArrowDown","ArrowUp"].includes(e.key)||!hits.length)return;
    e.preventDefault();moved=true;
    const next=Math.max(0,Math.min(hits.length-1,at+(e.key==="ArrowDown"?1:-1)));
    if(next!==at){at=next;render(true);}
  };
  list.onpointerdown=e=>{
    const b=e.target.closest("[data-i]");
    if(!b||e.button!==0)return;
    if(e.pointerType==="mouse")e.preventDefault();
    moved=true;
    if(at!==+b.dataset.i){at=+b.dataset.i;render(true);}
  };
  list.onclick=e=>{const b=e.target.closest("[data-i]");if(b)go(+b.dataset.i);};
  preview.onclick=e=>{const b=e.target.closest("[data-action]");if(b)go(at,b.dataset.action==="folder");};
  bg.onpointerdown=e=>{if(e.target===bg)finish();};
  async function loadApps(){
    try{
      const apps=await api.quick_apps();
      if(closed)return;
      source.push(...apps.map(a=>({label:a.name,kind:"App",group:"Apps",verb:"Open app",
        run:async()=>{const msg=await call("quick_launch",a.id);if(msg)toast(msg);}})));
    }catch{failed.add("Apps");}
    pending.delete("Apps");if(wanted("Apps"))draw();
  }
  function toolsReady(rows,fromCache=false){
    clearTimeout(workerTimer);worker?.terminate();
    if(closed||!pending.has("Toolbox"))return;
    if(!Array.isArray(rows))failed.add("Toolbox");
    else {
      quickToolList=rows;
      source.push(...rows.map(t=>({label:t.name,kind:t.category+" · Toolbox",group:"Toolbox",
        run:()=>{window.pendingTool=t.category+"/"+t.name;shellGo("toolbox");}})));
    }
    pending.delete("Toolbox");if(!fromCache&&wanted("Toolbox"))draw();
  }
  function loadTools(){
    if(quickToolList)return toolsReady(quickToolList,true);
    try{
      worker=new Worker("kit_worker.js");
      worker.onmessage=e=>toolsReady(e.data.list);
      worker.onerror=e=>{e.preventDefault();toolsReady();};
      workerTimer=setTimeout(()=>toolsReady(),5000);
      worker.postMessage({list:true});
    }catch{toolsReady();}
  }
  // Mount with the initial rows ready, so focusing only forces one layout.
  filter();
  const unmount=mountModal(bg,finish,inp);
}
let actionKeys;
function paintKeys(){
  const slot=$("#key-slot").value, steps=actionKeys.saved[slot]||[];
  $("#key-status").textContent=steps.length?(actionKeys.bound.includes(Number(slot))?"Active":"Unavailable. Choose a different key or action."):"Unassigned";
  $("#key-steps").replaceChildren(...[0,1,2,3,4,5].map(i=>{
    const select=document.createElement("select");
    select.className="field";
    select.setAttribute("aria-label","Action "+(i+1));
    select.add(new Option((i+1)+"  ·  No action",""));
    for(const [key,label] of Object.entries(actionKeys.choices))select.add(new Option(label,key));
    select.value=steps[i]||"";
    return select;
  }));
}
let keysRev = 0;
async function loadKeys(){
  const mine=++keysRev, slot=$("#key-slot"), chosen=slot.value||"1";
  try{
    const data=await call("key_actions");
    if(mine!==keysRev)return;
    actionKeys=data;
    slot.replaceChildren(...Array.from({length:8},(_,i)=>new Option("Ctrl + Shift + F"+(i+1)+(actionKeys.saved[i+1]?"  ·  Saved":""),String(i+1))));
    for(let i=13;i<=24;i++)slot.add(new Option("F"+i+(actionKeys.saved[i]?"  ·  Saved":""),String(i)));
    for(const [id,label] of [[31,"Mouse back"],[32,"Mouse forward"]])
      slot.add(new Option(label+" · Inside Lanes"+(actionKeys.saved[id]?" · Saved":""),String(id)));
    for(const [id,label] of [[41,"Mouse back"],[42,"Mouse forward"]])
      slot.add(new Option(label+" · File Explorer"+(actionKeys.saved[id]?" · Saved":""),String(id)));
    slot.value=chosen;
    paintKeys();
  } catch(e){ if(mine===keysRev) $("#key-status").textContent="Could not read shortcuts."; }
}
function sideAction(e){
  if(!e.isTrusted || (e.button!==3 && e.button!==4))return;
  const slot=e.button+28;
  if(!actionKeys?.bound.includes(slot))return;
  e.preventDefault();
  e.stopPropagation();
  if(e.type==="mouseup")call("side_action",slot).catch(()=>toast("Shortcut unavailable"));
}
function wire() {
  loadKeys();
  for(const event of ["mousedown","mouseup","auxclick"])window.addEventListener(event,sideAction,true);
  $("#key-slot").onchange=paintKeys;
  for(const id of ["key-save","key-clear"]){
    const b=$("#"+id);
    b.onclick=()=>busy(b,async()=>{
      const steps=id==="key-clear"?[]:Array.from(document.querySelectorAll("#key-steps select"),s=>s.value).filter(Boolean);
      if(id==="key-save"&&!steps.length)return toast("Choose an action first.");
      const slot=Number($("#key-slot").value);
      await call("key_assign",slot,steps);
      await loadKeys();
      toast(steps.length?"Shortcut saved":"Shortcut removed");
    }).catch(e=>toast(e.message||String(e)));
  }
  $("#now").addEventListener("click", e => { const c = e.target.closest("[data-now]"); if (c) nowClick(c.dataset.now, c); });
  $("#h-note").addEventListener("click", async e => {
    const b = e.target.closest("button"); if (!b) return;
    if (b.dataset.next) return NEXT[b.dataset.next]();
    NOW.later = [...(NOW.later || []), b.dataset.later]; renderNow(); await call("next_later", b.dataset.later);
  });
  $("#srch-btn").onclick = showSearch;
  wireStorage(); wireStorageKeys(); wireJunk();
function wireQuick() {
  const el=id=>$("#q-"+id), panel=$("#quick"), note=t=>{el("info").textContent=t;};
  const options=(id,rows)=>el(id).replaceChildren(...rows.map(([value,label])=>new Option(label,value)));
  const ask=(title,body,label)=>new Promise(resolve=>{
    const d=el("confirm");
    d.returnValue="cancel"; el("title").textContent=title; el("text").textContent=body; el("ok").textContent=label;
    d.onclose=()=>resolve(d.returnValue==="ok");
    d.showModal();
  });
  const run=async (b,fn)=>{
    if(b.disabled)return;
    const focused=document.activeElement===b;
    b.disabled=true; note("");
    try {await fn();} catch(e){note(e.message||String(e));}
    finally {b.disabled=false; if(focused && document.activeElement===document.body)b.focus({preventScroll:true});}
  };
  const on=(id,fn)=>{const b=el(id);b.onclick=()=>run(b,fn);};
  const apiCall=(name,...args)=>api[name](...args);
  const links={devices:"Add or remove devices",printers:"Printers & scanners",eject:"Safely remove hardware",airplane:"Airplane mode",hotspot:"Mobile hotspot",vpn:"Windows VPN settings",night:"Night light",project:"Project",notice:"Notifications",focus:"Focus",date:"Date & time",access:"Accessibility",taskbar:"Taskbar",security:"Windows Security",updates:"Windows Update"};
  for(const [key,label] of Object.entries(links)){
    const b=document.createElement("button"); b.className="btn sm"; b.dataset.system=key;b.textContent=label;el("links").append(b);
  }
  $$("[data-system]",panel).forEach(b=>b.onclick=()=>run(b,async()=>{
    await apiCall("quick_open",b.dataset.system); note("Opened in Windows. Refresh when you return.");
  }));
  let radioRequest=0;
  function showDashboard(states){
    states=states||{};
    for(const name of ["wifi","bluetooth"]){
      const b=$("#dash-"+name), value=states[name];
      const text=name==="wifi"?(states.link||"Status unavailable"):(value==="on"?"On":value==="off"?"Off":"Manage");
      const state=text==="Connected"||text==="On"?"on":"off", label=b.querySelector("small");
      if(b.dataset.state!==state)b.dataset.state=state;
      if(label.textContent!==text)label.textContent=text;
    }
  }
  const dashboardVisible = () => !document.hidden && !panel.open && tab === "overview" &&
    !$("#sheet")?.inert && !$(".app")?.classList.contains("no-ctl");
  async function readDashboard(){
    if (!dashboardVisible()) return;
    const request=++radioRequest;
    let states={};
    try{states=await apiCall("dashboard_status");}catch{}
    if(request===radioRequest && dashboardVisible())showDashboard(states);
  }
  let dashTimer=0, wifiRev=0, classicRev=0, pairedRev=0;
  function syncDashTimer(){
    if (!dashboardVisible()) { clearInterval(dashTimer); dashTimer = 0; return; }
    if (dashTimer) return;
    dashTimer = setInterval(readDashboard, 15000);
    readDashboard();
  }
  syncHomeRadios = syncDashTimer;
  window.addEventListener("focus", readDashboard);
  document.addEventListener("visibilitychange", syncDashTimer);
  syncDashTimer();
  async function radios(){
    const mine=++radioRequest;
    let states={};
    try {states=(await apiCall("dashboard_status"))||{};} catch {}
    if(mine!==radioRequest)return;
    showDashboard(states);
    for(const name of ["wifi","bluetooth"]){
      const b=el(name), state=states[name], live=state==="on";
      b.textContent=live?"On · turn off":state==="off"?"Off · turn on":"Use settings";
      b.disabled=false;
      b.onclick=()=>run(b,async()=>{
        if(!["on","off"].includes(state)) return apiCall("quick_open",name);
        if(live && !await ask("Turn off "+(name==="wifi"?"Wi-Fi":"Bluetooth")+"?",name==="wifi"?"This can disconnect your internet session.":"Connected keyboards, mice and headphones may stop working.","Turn off"))return;
        await apiCall("radio_state",name,!live);
        if(name==="bluetooth")clearClassic();
        await refresh();
      });
    }
  }
  async function wifi(){
    const mine=++wifiRev;
    el("connect").disabled=true;
    try {
      const rows=await apiCall("wifi_list");
      if(mine!==wifiRev || !panel.open)return;
      options("net",rows.length?rows.map(p=>[p.name,p.name+(p.active?" · connected":"")]):[["","No saved profiles"]]);
      const active=rows.find(p=>p.active);
      if(active)el("net").value=active.name;
      el("connect").disabled=!rows.length;
    }catch{if(mine===wifiRev && panel.open)options("net",[["","Use Available networks"]]);}
  }
  on("connect",async()=>{
    const name=el("net").value;
    if(!name || !await ask("Connect to "+name+"?","Your current Wi-Fi connection may be interrupted.","Connect"))return;
    note(await apiCall("wifi_connect",name)?"Connected to "+name:"Connection not verified. Check Wi-Fi and signal strength.");
    await Promise.all([wifi(),radios()]);
  });
  function renderQuickMix(items){
    const box=el("mix-list");
    box.textContent=items.length?"":"No app sessions found on this output.";
    for(const item of items){
      const row=document.createElement("div"),input=document.createElement("input"),out=document.createElement("output");
      row.className="toolrow"; input.type="range"; input.min=0; input.max=100;
      input.value=item.volume;input.setAttribute("aria-label",item.name+" volume");
      input.oninput=()=>out.textContent=input.value+"%";input.oninput();
      input.onchange=()=>run(input,async()=>{
        try{
          const result=await apiCall("quick_mixer",item.key,item.volume,Number(input.value));
          renderQuickMix(result);
        }catch(e){input.value=item.volume;input.oninput();throw e;}
      });
      row.append(item.name+(item.muted?" · muted":""),input,out);
      box.append(row);
    }
  }
  on("mix-read",async()=>renderQuickMix(await apiCall("quick_mixer")));
  const classicPending=new Set();
  let classicEpoch=0;
  function clearClassic(){
    ++classicEpoch;
    ++classicRev;
    el("classic-list").replaceChildren();
  }
  function renderClassic(devices, focusKey){
    const box=el("classic-list"), active=document.activeElement;
    const focused=box.contains(active)?active.dataset:null;
    const key=focused?.classicKey||(active===document.body?focusKey:null);
    const unavailable=!Array.isArray(devices);
    box.textContent=unavailable?"Audio endpoints unavailable. Check Bluetooth settings.":
      devices.length?"":"No compatible audio endpoints found. Use Bluetooth settings to connect.";
    let nextFocus;
    for(const d of devices||[]){
      const row=document.createElement("div");
      row.className="toolrow";
      const status=d.connected===null?"waiting for the device":d.connected?"connected":"disconnected";
      row.append(d.name+" · "+status+(d.auto?" · auto reconnect on":""));
      for(const action of [d.connected===false&&!d.auto?"once":null,d.auto?"stop":"auto"].filter(Boolean)){
        const b=document.createElement("button");
        const label={once:"Connect",auto:"Auto reconnect",stop:"Stop retrying"}[action];
        b.className="btn sm";
        b.textContent=label;
        b.dataset.classicKey=d.key;
        b.dataset.classicAction=action;
        b.disabled=classicPending.has(d.key);
        b.setAttribute("aria-label",label+" · "+d.name);
        b.onclick=()=>{
          if(b.disabled||classicPending.has(d.key))return;
          const keepFocus=document.activeElement===b?d.key:null;
          return run(b,async()=>{
            const epoch=classicEpoch;
            classicPending.add(d.key);
            for(const other of row.querySelectorAll("button"))other.disabled=true;
            let message="";
            try{
              if(action==="auto" && !await ask("Reconnect "+d.name+"?","This may switch the audio connection away from another device. Retries stop when Lanes exits.","Start"))return;
              if(epoch!==classicEpoch||!panel.open)return;
              const result=await apiCall("classic_audio",d.key,action);
              message=action==="once"?(result?"Connection verified.":"Connection not confirmed. Check Bluetooth settings."):
                action==="stop"?"Retries stopped.":result?.some(r=>r.key===d.key&&r.auto)?"Auto reconnect is on for this session.":"Auto reconnect stopped. Check Bluetooth settings.";
            }catch(e){
              message=e.message||String(e);
            }finally{
              classicPending.delete(d.key);
              if(panel.open){
                if(epoch===classicEpoch && message)note(message);
                await classic(epoch===classicEpoch?keepFocus:null);
              }
            }
          });
        };
        row.append(b);
        if(d.key===key && !b.disabled && (!nextFocus||focused?.classicAction===action))nextFocus=b;
      }
      box.append(row);
    }
    if(key)(nextFocus||el("classic-read")).focus({preventScroll:true});
  }
  async function classic(focusKey){
    const mine=++classicRev;
    let devices;
    try{devices=await apiCall("classic_audio");}catch{devices=null;}
    if(mine===classicRev && panel.open)renderClassic(devices,focusKey);
  }
  on("classic-read",classic);
  async function paired(){
    const mine=++pairedRev, box=el("paired");
    box.textContent="Reading paired devices…";
    try {
      const list=await apiCall("bluetooth_list");
      if(mine!==pairedRev || !panel.open)return;
      box.textContent=list.length?"":"No paired devices reported.";
      for (const d of list){
        const row=document.createElement("div"), b=document.createElement("button");
        row.className="toolrow";b.className="link";b.textContent="Remove";
        row.append(d.name+" · "+d.kind+(d.connected?" · connected":"")+(d.battery==null?"":" · "+d.battery+"%"),b);box.append(row);
        if(d.kind==="LE"){
          const keep=document.createElement("button");
          keep.className="btn sm";
          keep.textContent=d.keep?"Stop reconnecting":"Auto reconnect";
          keep.onclick=()=>run(keep,async()=>{
            const enabled=await apiCall("bluetooth_keep",d.id,!d.keep);
            note(enabled?"Windows will try to reconnect this device while Lanes is open.":"Reconnect request released.");
            await paired();
          });
          row.insertBefore(keep,b);
        }
        b.onclick=()=>run(b,async()=>{
          if(!await ask("Remove "+d.name+"?", "Windows will forget this "+d.kind+" pairing. You must pair again to reconnect. Have another input device ready if this is a keyboard or mouse.","Remove"))return;
          const after=await apiCall("bluetooth_remove",d.id);
          clearClassic();
          note(after.some(x=>x.id===d.id)?"Removal not verified. Refresh to check.":"Removed "+d.name);
          await Promise.all([paired(),el("classic").open?classic():null]);
        });
      }
    }catch{box.textContent="Use Bluetooth settings to manage pairings.";}
  }
  let sound;
  function audio(a){
    sound=a;
    for(const [i,id,key] of [[0,"out","output"],[1,"in","input"]]){
      options(id,[["","Keep current"],...a.devices.filter(d=>d.kind===i).map(d=>[d.id,d.name+(a[key]===d.id?" · current":"")])]);
      el(id).value=a[key]||"";
    }
    el("audio").hidden=false;el("undo").hidden=!a.undo;
    el("mute").textContent=a.mute?"Unmute":"Mute";
    el("micmute").textContent=a.mic_mute?"Unmute mic":"Mute mic";
    for(const [id,short,b] of [["volume","v","mute"],["gain","g","micmute"]]){
      el(b).disabled=el(id).disabled=a[id]==null;
      el(id).value=a[id]??0;el(short).textContent=a[id]==null?"—":a[id]+"%";
    }
  }
  async function apply(request){
    try{audio(await apiCall("sound_now",request));note("Windows audio settings verified.");}
    catch(e){audio(await apiCall("audio_devices"));throw e;}
  }
  on("switch",()=>apply({output:el("out").value,input:el("in").value,calls:el("calls").checked}));
  on("undo",()=>apply({undo:true}));
  on("mute",()=>apply({mute:!sound.mute}));
  on("micmute",()=>apply({mic_mute:!sound.mic_mute}));
  for(const [id,short] of [["volume","v"],["gain","g"]]){
    el(id).oninput=()=>{el(short).textContent=el(id).value+"%";};
    el(id).onchange=()=>run(el(id),()=>apply({[id]:Number(el(id).value)}));
  }
  on("hardware",async()=>{
    const items=await apiCall("connected_devices");
    const groups=new Map();
    for (const d of items) {
      if(!groups.has(d.PNPClass)) groups.set(d.PNPClass,[]);
      groups.get(d.PNPClass).push(d);
    }
    el("hardware-list").innerHTML=[...groups].map(([kind,rows])=>
      `<details><summary>${esc(kind)} (${rows.length})</summary><ul>${rows.map(d=>`<li>${esc(d.Name)} · ${d.ConfigManagerErrorCode ? "Windows error "+esc(d.ConfigManagerErrorCode) : esc(d.Status || "Unknown")}</li>`).join("")}</ul></details>`
    ).join("") || "Windows did not report any matching devices.";
  });
  on("drivers",async()=>{
    const rows=await apiCall("sound_drivers");
    el("driver-list").innerHTML=rows.map(r=>`<p><b>${esc(r.DeviceName)}</b><br>${esc(r.DriverProviderName)} · ${esc(r.DriverVersion)} · ${r.IsSigned?"Signed":"Signature unverified"}</p>`).join("") || "No audio drivers reported.";
  });
  let awakeRefresh=0, awakeOn=false;
  function awake(r){
    clearTimeout(awakeRefresh); awakeRefresh=0;
    awakeOn=!!r.seconds;
    el("awake-note").textContent=r.seconds?Math.ceil(r.seconds/60)+" min left"+(r.screen?" · Displays on":""):"Off";
    el("awake-start").textContent=r.seconds?"Restart timer":"Start timer";
    el("awake-stop").hidden=!r.seconds;
    if(r.seconds && panel.open && !document.hidden)awakeRefresh=setTimeout(()=>apiCall("keep_awake").then(awake).catch(()=>{}),Math.min(30000,r.seconds*1000));
  }
  on("awake-start",async()=>awake(await apiCall("keep_awake",Number(el("awake-time").value),el("awake-screen").checked)));
  on("awake-stop",async()=>awake(await apiCall("keep_awake",0)));
  panel.addEventListener("close",()=>{ clearTimeout(awakeRefresh); awakeRefresh=0; clearTimeout(mediaTimer); ++mediaRev; ++wifiRev; ++classicRev; ++pairedRev; ++screenRev; });
  function battery(b){
    el("energy").hidden=!b;
    el("bat").textContent=b ? b.pct+"% · "+(b.plugged?"Plugged in":"On battery")+" · "+(b.saving?"Active":"Inactive"):"No battery detected";
    el("threshold").hidden=b?.threshold==null;
    if(b?.threshold==null)return;
    options("percent",[...new Set([0,10,20,30,40,50,60,70,80,90,100,b.threshold])].sort((a,b)=>a-b).map(v=>[v,v===0?"Never":v===100?"Always on battery":v+"%"]));
    el("percent").value=b.threshold;el("revert").hidden=!b.undo;
  }
  on("save",async()=>battery(await apiCall("battery_saver",Number(el("percent").value))));
  on("revert",async()=>battery(await apiCall("battery_saver",null,true)));
  let mediaTimer, mediaRev=0, screenRev=0;
  document.addEventListener("visibilitychange", () => {
    clearTimeout(mediaTimer); ++mediaRev;
    clearTimeout(awakeRefresh); awakeRefresh=0;
    if (panel.open && !document.hidden) { player(); if(awakeOn) apiCall("keep_awake").then(awake).catch(()=>{}); }
  });
  async function player() {
    if (!panel.open || document.hidden) return;
    const rev=++mediaRev, track=el("track"),bar=el("playback");
    clearTimeout(mediaTimer);
    try {
      const m=await apiCall("playback");
      if(rev!==mediaRev || !panel.open) return;
      track.textContent=m.available?[m.title,m.artist].filter(Boolean).join(" · "):"No active Windows media player.";
      const sig=JSON.stringify([m.source,m.playing,m.actions]);
      if(bar.dataset.sig!==sig){
        const had=bar.contains(document.activeElement)?document.activeElement.dataset.k:"";
        bar.replaceChildren(); bar.dataset.sig=sig;
        if(m.available) for(const key of ["previous",m.playing?"pause":"play","next"]){
          const b=document.createElement("button"); b.className="btn sm"; b.dataset.k=key;
          b.textContent={previous:"Previous",play:"Play",pause:"Pause",next:"Next"}[key];
          b.disabled=!m.actions.includes(key);
          b.onclick=async()=>{
            clearTimeout(mediaTimer); ++mediaRev;
            for(const item of bar.children) item.disabled=true;
            try{await apiCall("playback",key,m.source);note("");}
            catch(e){note(e.message||"Player unavailable.");}
            finally{bar.dataset.sig="";if(panel.open && !document.hidden) mediaTimer=setTimeout(player,350);}
          };
          bar.append(b);
        }
        if(had)(bar.querySelector(`[data-k="${had}"]`)||(had==="play"||had==="pause"?bar.querySelector('[data-k="play"],[data-k="pause"]'):null))?.focus({preventScroll:true});
      }
      mediaTimer=setTimeout(player,4000);
    } catch {
      if(rev!==mediaRev)return;
      track.textContent="Media controls unavailable. Open a supported player and refresh.";
      bar.replaceChildren();bar.dataset.sig="";
    }
  }
  async function screens(){
    const box=el("screens"),rev=++screenRev;
    box.textContent="Checking displays…";
    try{
      const list=await apiCall("mon_list",false);
      if(rev!==screenRev || !panel.open)return;
      box.replaceChildren();
      for(const m of list){
        const c=m.controls?.brightness;
        if(!m.ok || !c || !(c.max>0))continue;
        const label=document.createElement("label"),row=document.createElement("div"),slider=document.createElement("input"),value=document.createElement("output"),undo=document.createElement("button");
        label.textContent=m.name||m.model||"Display";row.className="toolrow";
        slider.type="range";slider.min=0;slider.max=c.max;slider.value=c.v;slider.setAttribute("aria-label",label.textContent+" brightness");
        let last=c.v,prior=null;
        slider.oninput=()=>{value.textContent=Math.round(100*Number(slider.value)/c.max)+"%";};
        slider.oninput();undo.textContent="Undo";undo.className="link";undo.hidden=true;
        async function change(v,revert){
          slider.disabled=undo.disabled=true;
          try{
            const r=await apiCall("mon_set",m.id,"brightness",v);
            if(!r?.ok) throw new Error("Display did not accept the brightness change.");
            prior=revert?null:last;last=r.v;undo.hidden=prior==null;
            if(tab==="monitors") loadMonitors();
          } catch(e){note(e.message||"Display unavailable.");}
          finally{slider.value=last;slider.oninput();slider.disabled=undo.disabled=false;}
        }
        slider.onchange=()=>change(Number(slider.value),false);
        undo.onclick=()=>change(prior,true);
        row.append(slider,value,undo);box.append(label,row);
      }
      if(!box.children.length)box.textContent="Use Display settings or enable DDC/CI on the monitor.";
    }catch{if(rev===screenRev && panel.open)box.textContent="No display reading. Use Display settings.";}
  }
  panel.addEventListener("close",()=>{clearTimeout(mediaTimer);++mediaRev;++screenRev;el("track").textContent="Looking for a player…";el("playback").replaceChildren();el("playback").dataset.sig="";});
  async function refresh(){
    await Promise.allSettled([el("classic").open?classic():null,readBar(),apiCall("keep_awake").then(awake),player(),screens(),radios(),wifi(),paired(),apiCall("battery_saver").then(battery),
      apiCall("audio_devices").then(audio).catch(()=>{el("audio").hidden=true;note("Audio unavailable. Use Windows Sound settings.");})]);
  }
  let barState;
  async function readBar(){
    const b=el("autohide");
    b.disabled=true;
    try{
      barState=await apiCall("tray_autohide");
      b.textContent=barState?"Keep taskbar visible":"Auto-hide taskbar";b.disabled=false;
    }catch{b.textContent="Taskbar unavailable";}
  }
  on("autohide",async()=>{
    if(!await ask(el("autohide").textContent+"?","This changes the Windows taskbar until you switch it back.","Apply"))return;
    await apiCall("tray_autohide",barState);
    await readBar();
  });
  let vpnLoad, placesLoad;
  const loadVPNFile=name=>new Promise((ok,fail)=>{
    const script=document.createElement("script");
    script.src=name;script.onload=ok;script.onerror=fail;document.head.append(script);
  });
  window.loadVpnPlaces=()=>placesLoad??=loadVPNFile("vpn_places.js").then(()=>window.VpnPlaces).catch(e=>{placesLoad=null;throw e});
  window.openLanesVPN=async()=>{
    try {
      vpnLoad ??= window.loadVpnPlaces().then(()=>loadVPNFile("vpn.js"));
      await vpnLoad;
      await window.LanesVPN.open(api,ask);
    } catch {
      vpnLoad=null;
      await modal({title:"VPN unavailable",body:"Reopen Lanes and try again.",cancel:""});
    }
  };
  el("vpn").onclick=window.openLanesVPN;
  on("refresh",refresh);
  el("close").onclick=()=>panel.close();
  let quickOpener=null;
  window.openQuick=()=>{
    if(!panel.open){
      const ae=document.activeElement;
      quickOpener=ae&&ae.closest?.("#tools")?(window.Workspace?.launcher()||$("#tools-open")):ae;
      panel.showModal();
      syncDashTimer();
      window.Home?.syncControls?.();
    }
    note("");refresh();ControlsV2.loadNativeTray();
  };
  $("#quick-button").onclick=window.openQuick;
  for(const name of ["wifi","bluetooth","audio"]){
    $("#dash-"+name).onclick=()=>{
      if(!panel.open)window.openQuick();
      panel.querySelector(".dashboard-target")?.classList.remove("dashboard-target");
      const section=el(name).closest("section");
      section.classList.add("dashboard-target");
      section.tabIndex=-1;
      section.focus({preventScroll:true});
      section.scrollIntoView({block:"nearest"});
    };
  }
  panel.addEventListener("close",()=>{
    clearClassic();
    panel.querySelector(".dashboard-target")?.classList.remove("dashboard-target");
    const back=quickOpener; quickOpener=null;
    back?.focus?.({preventScroll:true});
    syncDashTimer();
    window.Home?.syncControls?.();
  });
}
wireQuick();

wirePC();
  $("#dh-read").onclick = e => busy(e.currentTarget, () => loadDisks(true));
  $("#dh-read").hidden = false;
  $("#bat-read").onclick = e => busy(e.currentTarget, () => loadBattery(true));
  $("#dh-body").addEventListener("click", e => { const o = e.target.closest("[data-opt]"); if (o) return optimizeDrive(o.dataset.opt); });
  document.addEventListener("keydown", e => {
    if (e.defaultPrevented || e.isComposing || e.altKey || e.shiftKey || !(e.ctrlKey || e.metaKey) || e.key.toLowerCase() !== "k") return;
    if ($("dialog[open], .modal-bg:not(.srch-bg), .pop")) return;
    e.preventDefault();
    window.requestQuickSearch();
  });
  let nowTimer = 0;
  const syncNowTimer = () => { clearInterval(nowTimer); nowTimer = document.hidden ? 0 : setInterval(() => {
    // Idle Home can skip alternate status reads. Restore full cadence for activity.
    if (tab === "overview" && S?.status !== "on" && !S?.jobs?.length &&
        performance.now() - (loadNow.lastRead ?? -Infinity) < 7000) return;
    loadNow();
  }, 4000); };
  document.addEventListener("visibilitychange", () => { syncNowTimer(); if (!document.hidden) loadNow(); });
  loadNow(); syncNowTimer();
  seg($("#tabs"), "overview", showTab);
  $("#look-open").onclick = () => Look.open(true);
  showTab("overview");
  $("#startstop").onclick = e => busy(e.currentTarget, () => call("start_stop"));
  $("#header-quit").onclick = $("#quit").onclick = e => busy(e.currentTarget, async () => { if (await modal({ title: "Quit Lanes?", body: "Everything a mode changed goes back first. Hotkeys stop working until you open Lanes again.", ok: "Quit" })) await call("quit"); });
  $("#upd-pill").onclick = () => goTab("settings", "#s-upd");
  $("#activate").onclick = e => busy(e.currentTarget, async () => {
    S.armed = await call("toggle", picked);  // Lanes decides on its real state; show the answer at once
    S.status = S.armed ? "waiting" : "off"; S.live = false;
    renderTiles();
    const name = S.armed;
    toast(name ? `${name} ${S.modes.find(m => m.name === name)?.auto ? "is armed: it turns on when a game starts" : "is on"}` : "Mode off. Everything went back.");
  });
  $("#add-game").onclick = e => busy(e.currentTarget, async () => { const g = await call("add_game"); if (g) toast(`${g} added to Gaming`); });
  $("#free-cpu").onclick = () => showHogs();
  $("#free-ram").onclick = e => busy(e.currentTarget, async () => toast(`Freed ${await call("free_ram")} GB`));
  $("#edit-modes").onclick = () => call("edit_profiles");
  $("#mode-look").onclick = async e => {
    const el = e.currentTarget, mode = picked, cur = S.modes.find(x => x.name === mode)?.look || null;
    const r = await call("mode_looks");
    const pick = l => async () => {
      await call("mode_look", mode, l);
      toast(l ? `${l} goes on your screens when ${mode} turns on.` : `${mode} leaves your screens alone.`);
      tick();
    };
    popMenu(el, [{ head: `Look for ${mode}` }, { label: "No change", on: !cur, run: pick(null) }, "-",
      ...(r.looks || []).map(l => ({ label: l, on: l === cur, run: pick(l) })), "-", { label: "Open Monitors", run: () => goTab("monitors") }]);
  };
  $("#add-prog").onclick = e => busy(e.currentTarget, async () => {
    const r = await modal({ title: "Add program", ok: "Queue it", fields: [
      { label: "Program", browse: () => api.pick_program(), placeholder: "C:\\path\\to\\program.exe" },
      { label: "Arguments (optional)" },
      { label: "Heavy", type: "check", hint: "Waits while a mode is on" }] });
    if (r && r[0]) { const why = await call("add_program", r[0], r[1], r[2]); toast(why || "Queued. It starts when there's room.", why ? 6000 : undefined); }
  });
  $("#new-mode").onclick = e => busy(e.currentTarget, async () => {
    const r=await modal({title:"Create a mode",ok:"Create mode",body:"Pick what changes while this mode is on. Set its audio and power plan under PC.",
      fields:[{label:"Name",placeholder:"Study, Writing, Travel…"},
      {type:"check",label:"Notifications",hint:"Turn on Do Not Disturb"},
      {type:"check",label:"Priority",hint:"Prioritize the window in front",value:true},
      {type:"check",label:"Background apps",hint:"Lower priority for heavy CPU use"},
      {type:"check",label:"Queue",hint:"Hold heavy jobs until this mode ends"}]});
    if(!r)return;
    const err=await call("create_mode",...r);
    if(err)return toast(err);
    S=await api.state(); picked=r[0].trim(); renderTiles(); toast("Mode created.");
  });
  $("#remove-mode").onclick = e => busy(e.currentTarget, async () => {
    const name=picked;
    if(!await modal({title:"Remove "+name+"?",body:"Removes this custom mode and its audio and monitor preferences.",danger:true,ok:"Remove"})) return;
    const err=await call("remove_mode",name);
    if(err)return toast(err);
    S=await api.state();picked=null;renderTiles();
  });

  let aiGpuRev = 0;
  $("#add-ai").onclick = e => busy(e.currentTarget, async () => {
    const mineGpu = ++aiGpuRev;
    const tools = await call("ai_tools"), dialog = $("#ai-dialog"), form = $("#ai-form"), select = $("#ai-tool");
    form.reset();
    $("#ai-video").disabled=true;
    $("#ai-gpu-info").textContent="Checking video memory…";
    const adapter=$("#ai-adapter"), placement=$("#ai-placement");
    let memoryAvailable=false,cardCount=0;
    function placementUI(){
      const gguf=!$("#ai-gguf").hidden, cpu=gguf && placement.value==="cpu";
      for(const key of ["margin","layers"]){
        const live=gguf && (key==="margin"?placement.value==="fit":placement.value==="layers");
        $("#ai-"+key+"-row").hidden=!live;
        $("#ai-"+key).disabled=!live;
        $("#ai-"+key).required=live;
      }
      $("#ai-context").disabled=!gguf;
      $("#ai-video").disabled=cpu||!memoryAvailable;
      if(cpu)$("#ai-video").value="";
      adapter.disabled=cpu||!cardCount;
      $("#ai-gpu-info").hidden=cpu;
    }
    placement.onchange=placementUI;
    adapter.disabled=true;adapter.replaceChildren(new Option("Automatic",""));
    Promise.all([call("video_memory"),call("gpu_cards")]).then(([fallback,all])=>{
      if (mineGpu !== aiGpuRev || !dialog.open) return;
      const cards=all.filter(c=>c.selectable);
      if(!fallback && cards.length) adapter.replaceChildren();
      for(const c of cards) adapter.add(new Option(c.name+" · "+c.identity,c.identity));
      cardCount=cards.length;
      adapter.onchange=()=>{
        const v=adapter.value?cards.find(c=>c.identity===adapter.value):fallback;
        memoryAvailable=!!v;placementUI();
        $("#ai-gpu-info").textContent=v?v.name+" · "+v.free+" GB free of "+v.total.toFixed(2)+" GB. This only checks memory. Choose the execution GPU in your AI tool.":"GPU memory unavailable. RAM limits still apply.";
      };
      adapter.onchange();
    }).catch(()=>{ if (mineGpu === aiGpuRev && dialog.open) $("#ai-gpu-info").textContent="Video memory unavailable."; });
    const choices = tools.slice().sort((a,b) => Number(!!b.exe) - Number(!!a.exe));
    select.replaceChildren(...choices.map(t => new Option(t.label + (t.exe ? " · detected" : ""), t.key)));
    const current = () => choices[select.selectedIndex];
    select.onchange = () => {
      const t = current(), gguf = t.mode === "gguf", model = t.mode === "model";
      $("#ai-exe").value = t.exe;
      $("#ai-model-row").hidden = !(gguf || model);
      $("#ai-gguf").hidden=!gguf;
      placement.value="default";
      $("#ai-context").value="";
      placementUI();
      $("#ai-model-label").textContent = gguf ? "GGUF model file" : "Ollama model name";
      $("#ai-model").value = "";
      $("#ai-model").placeholder = model ? "e.g. llama3.2:3b" : "Choose a .gguf file";
      $("#ai-model").required = model || gguf;
      $("#ai-file").hidden = !gguf;
      $("#ai-project").hidden = !["cli","editor","custom"].includes(t.mode);
      $("#ai-tree").checked = false;
      $("#ai-branch").hidden = true;
      $("#ai-memory").value=""; $("#ai-video").value="";
      $("#ai-heavy").checked = gguf || model || t.key === "studio";
      $("#ai-error").textContent = "";
      $("#ai-help").textContent = model ? "Ollama may download the model if it isn't installed." :
        gguf ? "Runs the selected file with llama-cli." : t.mode === "app" ? "The app may reuse an existing window." :
        t.mode === "custom" ? "Choose any launcher. For custom arguments, use Add program." : "Use a folder you trust. Git is optional.";
    };
    select.onchange();
    $("#ai-tree").onchange = e => { $("#ai-branch").hidden = !e.target.checked; };
    for (const [button, field, fn] of [["browse","exe","pick_program"],["dir","folder","pick_folder"],["file","model","pick_gguf"]]) {
      $("#ai-"+button).onclick = async () => { const file = await call(fn); if (file) $("#ai-"+field).value = file; };
    }
    $("#ai-cancel").onclick = () => dialog.close();
    form.onsubmit = async e => {
      e.preventDefault();
      if ($("#ai-submit").disabled) return;
      $("#ai-submit").disabled = true;
      try {
        const err = await call("queue_ai", {key:select.value, exe:$("#ai-exe").value, folder:$("#ai-folder").value,
          placement:placement.value, margin:Number($("#ai-margin").value), layers:Number($("#ai-layers").value),
          context:$("#ai-context").value===""?null:Number($("#ai-context").value),
          model:$("#ai-model").value, tree:$("#ai-tree").checked, branch:$("#ai-branch").value, adapter:adapter.value, video:$("#ai-video").value===""?null:Number($("#ai-video").value),memory:$("#ai-memory").value===""?null:Number($("#ai-memory").value),heavy:$("#ai-heavy").checked});
        if (err) $("#ai-error").textContent = err;
        else { dialog.close(); toast("Queued. It starts when there's room."); }
      } finally { $("#ai-submit").disabled = false; }
    };
    const aiOpener = document.activeElement;
    dialog.onclose = () => { aiOpener?.focus?.({ preventScroll: true }); };
    dialog.showModal();
  });
  // mouse
  $("#ra-save-every").onclick = e => busy(e.currentTarget, async () => { const err = await call("mouse_save", "everyday"); toast(err || "Saved as everyday"); loadMouse(); });
  $("#ra-use").onclick = e => busy(e.currentTarget, async () => { const n = $("#ra-prof").value, err = await call("mouse_save", n); toast(err || `${n} uses this curve now`); loadMouse(); });
  $("#ra-clear").onclick = e => busy(e.currentTarget, async () => { const n = $("#ra-prof").value; await call("mouse_clear", n); toast(`${n}: mouse cleared`); loadMouse(); });
  $("#ra-open").onclick = e => busy(e.currentTarget, async () => { const err = await call("mouse_open"); if (err) toast(err); });
  // vibrance
  $("#vib-on").onchange = e => updateVib("vib_edit", e.target.checked);
  const d = $("#vib-desk");
  d.oninput = () => { rangeFill(d); $("#vib-desk-v").textContent = d.value + "%"; };
  d.onchange = () => updateVib("vib_edit", null, +d.value);
  $("#vib-run").addEventListener("click", async e => {
    const b = e.target.closest("[data-run]"); if (!b) return;
    const v = await busy(b, () => updateVib("vib_edit", !V?.enabled && !(V?.apps || []).length ? true : null, null, b.dataset.run, 100));
    if (!v) return;
    loadVibSuggest();
    toast(`${b.dataset.run.replace(/\.exe$/i, "")} added at 100%. Drag its slider to change it.`);
  });
  $("#vib-browse").onclick = async () => { await updateVib("vib_pick", 100); loadVibSuggest(); };
  $("#vib-full").onchange = e => updateVib("vib_opts", null, e.target.checked);
  $("#vib-apps").addEventListener("input", e => { const r = e.target; if (r.type === "range") { rangeFill(r); r.closest("tr").querySelector("b").textContent = r.value + "%"; } });
  $("#vib-apps").addEventListener("change", async e => {
    const r = e.target, app = r.closest("tr")?.dataset.app;
    if (r.type === "range") await updateVib("vib_edit", null, null, app, +r.value);
    if (r.matches("[data-res]")) {
      const [w, h, hz] = r.value ? r.value.split("x").map(Number) : [];
      if (!await updateVib("vib_res", app, r.value ? { w, h, hz } : null)) return;
      if (r.value) toast(`${app} will switch its screen to ${w}×${h} while it's in front.`, 4000);
    }
  });
  // smoothness
  $("#sm-base").onclick = e => busy(e.currentTarget, async () => { await call("activate", "Baseline"); toast("Baseline armed: the next game is measured with nothing changed."); });
  // focus
  $("#f-toggle").onclick = e => busy(e.currentTarget, async () => {
    S.armed = await call("focus_toggle");
    S.live = !!S.armed && S.running;
    renderFocus(); renderTiles();
    toast(S.armed ? "Focus on: notifications silenced, the app in front gets a boost." : "Focus off. Everything went back.");
  });
  // focus timer
  $("#po-start").onclick = e => busy(e.currentTarget, async () => {
    S.pomo = await call("pomo_start", +$("#po-work").value || 25, +$("#po-brk").value || 5);
    S.armed = "Focus"; renderPomo(); renderFocus(); toast("Focus on until the block ends.");
  });
  $("#po-stop").onclick = e => busy(e.currentTarget, async () => { S.pomo = await call("pomo_stop"); renderPomo(); toast("Timer stopped."); });
  $("#po-work").oninput = renderPomo;
  // history
  $("#hi-game").onchange = e => {
    drawHistory();
    window.FramePacing?.show(e.target.value, HI?.[e.target.value]);
  };
  new ResizeObserver(() => tab === "smooth" && drawHistory()).observe($("#hi-plot"));
  // per game
  $("#pg-game").onchange = renderGame;
  $("#pg-use").onclick = e => busy(e.currentTarget, async () => { const g = $("#pg-game").value, err = await call("mouse_save_game", g); toast(err || `${g} uses this curve now`); loadGames(); });
  $("#pg-clear").onclick = e => busy(e.currentTarget, async () => { const g = $("#pg-game").value; await call("mouse_clear_game", g); toast(`${g}: back to the mode's curve`); loadGames(); });
  $("#pg-vib").oninput = e => { rangeFill(e.target); $("#pg-vib-v").textContent = e.target.value + "%"; };
  $("#pg-vib").onchange = async e => { V = await call("vib_edit", null, null, $("#pg-game").value, +e.target.value); loadGames(); };
  $("#pg-vib-clear").onclick = e => busy(e.currentTarget, async () => { V = await call("vib_edit", null, null, null, null, $("#pg-game").value); loadGames(); });
  // network
  const saveNet = async (msg, ...args) => {
    const mine = ++netRev;
    try {
      const n = await call("net_set", ...args);
      if (mine !== netRev) return;
      loadNet(n);
      if (msg) toast(msg);
    } catch {
      if (mine === netRev) loadNet();
    }
  };
  $$("[data-net]").forEach(c => c.onchange = () => saveNet("", c.dataset.net, c.checked));
  $("#n-mbps").onchange = e => saveNet("Saved. Applies the next time the mode turns on.", null, null, +e.target.value);
  const list = v => v.split(/[,\n]/).map(x => x.trim()).filter(Boolean);
  $("#n-pause").onchange = e => saveNet("", null, null, null, list(e.target.value));
  $("#n-cap").onchange = e => saveNet("", null, null, null, null, list(e.target.value));
  // startup apps
  $("#su").addEventListener("change", async e => {
    const c = e.target.closest("[data-su]"); if (!c || c.disabled) return;
    const table = $("#su"), id = c.closest("tr").dataset.id, wanted = c.checked;
    if (table.inert) { c.checked = !wanted; return; }
    table.inert = c.disabled = true;
    try {
      const ok = await call("startup_set", id, wanted);
      if (!ok) { c.checked = !wanted; toast("Windows didn't allow that change."); }
      await loadStartup();
    } catch {
      c.checked = !wanted;
    } finally {
      table.inert = c.disabled = false;
      window.StartupPage?.restoreFocus(id, "[data-su]");
    }
  });
  $("#dr-check").onclick = e => busy(e.currentTarget, () => loadDriver(true));
  $("#bk-out").onclick = e => busy(e.currentTarget, async () => { const r = await call("backup_export"); if (r) toast(r, 5000); });
  $("#bk-folder").onclick = e => busy(e.currentTarget, () => call("open_backups"));
  $("#bk-apply").onclick = e => busy(e.currentTarget, async () => {
    const n = Number($("#bk-limit").value);
    if (n && !await modal({ title: "Keep the last " + n + " sessions?", danger: true,
        body: "Lanes will back up your history before removing any older sessions now. Future sessions will replace the oldest entries automatically.", ok: "Apply limit" })) return;
    await call("history_limit", n);
    await loadBackupStatus();
  });
  $("#bk-in").onclick = e => busy(e.currentTarget, async () => {
    if (!await modal({ title: "Restore a backup?", danger: true, body: "Lanes saves a safety snapshot before replacing your modes, mouse curves, vibrance, settings and history with the selected backup.", ok: "Choose file…" })) return;
    const r = await call("backup_import"); if (r) { toast(r, 5000); await loadBackupStatus(); }
  });
  $("#bk-recover").onclick = e => busy(e.currentTarget, recoverSessionHistory);
  $("#bk-daily").onchange = changeBackupSchedule;
  // settings
  for (const name of ["boot", "focus"]) {
    const box = $("#s-" + name);
    let revision = 0;
    box.onchange = async () => {
      const mine = ++revision;
      try {
        const on = await call("set_" + name, box.checked);
        if (mine === revision) {
          box.checked = on;
          if (name === "boot") void loadStartup();
        }
      } catch {
        if (mine === revision) box.checked = S[name];
      }
    };
  }
  $("#s-admin").onclick = async e => {
    if (!S.admin || S.admin_old) return ACTS.admin(e.currentTarget);
    if (await modal({ title: "Remove admin tweaks?", body: "Modes will stop pausing Windows Update, clearing cached memory and measuring frame rate. Windows asks you to confirm.", ok: "Remove" }))
      toast(await busy(e.currentTarget, () => call("remove_admin")) ? "Still on: Windows said no." : "Admin tweaks removed.");
  };
  $("#s-check").onclick = e => busy(e.currentTarget, async () => {
    let timer;
    try {
      const timeout = new Promise(resolve => { timer = setTimeout(() => resolve({ error: "Request timed out." }), 30000); });
      const u = await Promise.race([call("check_update", true), timeout]);
      toast(u?.error ? u.error : u ? `Lanes ${u.version} is ready` : "You have the latest version.", u?.error ? 6000 : undefined);
    } catch { /* call already showed the error */ }
    finally { clearTimeout(timer); }
  });
  $("#s-releases").onclick = () => call("open_link", "https://github.com/shihaanhussain/lanes/releases");
  document.addEventListener("keydown", e => { if (e.key === "Escape" && !e.defaultPrevented && !$("dialog[open], .modal-bg, .pop")) tab === "memory" ? goTab("overview") : call("hide"); });
}

window.addEventListener("pywebviewready", () => {
  api = window.pywebview.api;
  // any script error ends up in ~/.lanes/crash.log, so a broken button is found rather than silently ignored
  addEventListener("error", e => api.log_error(`${e.message} @ ${e.filename}:${e.lineno}`));
  addEventListener("unhandledrejection", e => api.log_error(`promise: ${e.reason?.stack || e.reason}`));
  Dashboard.init(); wire(); wireClean(); wireMonitors(); wireMouse(); wireHelp(); tick();
});
