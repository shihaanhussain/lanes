// The Windows switch and the Lanes timer are independent. Only a reviewed
// snapshot can add a launch. A saved timer can always be removed.
"use strict";
window.StartupPage = (() => {
  const key = "lanes-startup-layout", choices = $$("[data-startup-layout]");
  const table = $("#su"), picker = $("#su-picker"), panel = $("#su-panel");
  const headings = { list: "Launch timing", timeline: "Your first two minutes", inspector: "App details" };
  const times = new Map([[30, "After 30 s"], [60, "After 1 min"], [120, "After 2 min"]]);
  let layout, selected, snapshot, lanesBoot;
  try { layout = localStorage.getItem(key); } catch { /* Use the default. */ }
  if (!Object.hasOwn(headings, layout)) layout = "timeline";

  function syncBoot(boot = lanesBoot) {
    lanesBoot = boot;
    $("#su-boot").hidden = (snapshot?.delay_boot ?? boot) !== false;
  }
  function canDelay(a) {
    return a.on === false && !a.admin && !a.locked && !a.missing && a.delay_reason === "" &&
      typeof a.delay_token === "string" && a.delay_token.length > 0;
  }
  function order(a) {
    if (a.missing) return Infinity;
    if (a.on) return 0;
    return times.has(a.delay) ? a.delay : Infinity;
  }
  function timing(a) {
    if (a.missing) return "Missing";
    if (a.on) return "At sign-in";
    return times.has(a.delay) ? `+${a.delay} s` : "Off";
  }
  function windowsSwitch(a, admin) {
    if (a.missing) return '<span class="muted small">Missing</span>';
    if (a.locked) return `<span class="lockc" data-tip="Anti-cheat and Windows Security are never switched off by Lanes">${icon("lock")}${a.on ? "On" : "Off"}</span>`;
    const blocked = a.admin && !admin;
    return `<label class="switch" ${blocked ? 'data-tip="All-users apps need admin tweaks"' : ""}>
      <input type="checkbox" data-su aria-label="Start ${esc(a.name)} with Windows" ${a.on ? "checked" : ""} ${blocked ? "disabled" : ""}><span></span></label>`;
  }
  function delayControl(a) {
    const allowed = canDelay(a), saved = times.has(a.delay);
    if (!allowed && !saved) return '<span class="muted small">Unavailable</span>';
    return `<select class="field" data-su-delay aria-label="Lanes delay for ${esc(a.name)}">
      <option value="0">${saved ? "Remove delay" : "Off"}</option>
      ${[...times].filter(([s]) => allowed || s === a.delay).map(([s, label]) =>
        `<option value="${s}" ${s === a.delay ? "selected" : ""}>${label}</option>`).join("")}
      ${saved && allowed ? '<option value="review">Review again…</option>' : ""}
    </select>`;
  }
  function row(a, admin, delays) {
    const notes = [...new Set([a.delay_reason, a.delay_status].filter(Boolean))];
    return `<tr data-id="${esc(a.id)}"><td><div class="su-app">
      ${layout === "timeline" ? `<span class="su-time">${timing(a)}</span>` : ""}
      <span class="su-glyph" aria-hidden="true">${esc(Array.from(a.name || "?")[0])}</span>
      <div class="su-info"><strong>${esc(a.name)}</strong>
        <div class="muted small">${esc(a.where)}${layout === "inspector" ? ` · Current timing · ${timing(a)}` : ""}</div>
        <div class="cmd" title="${esc(a.command)}">${esc(a.command)}</div>
        ${notes.map(note => `<div class="ink2 small">${esc(note)}</div>`).join("")}
      </div></div></td>
      <td>${windowsSwitch(a, admin)}</td>
      ${delays ? `<td>${delayControl(a)}</td>` : ""}
    </tr>`;
  }
  function show(data) {
    snapshot = data;
    syncBoot();
    const apps = Array.isArray(data?.apps) ? data.apps : [];
    const delays = apps.some(a => a.delay !== undefined);
    const inspector = layout === "inspector";
    const on = apps.filter(a => a.on).length, delayed = apps.filter(a => times.has(a.delay)).length;
    $("#su-facts").textContent = !Array.isArray(data?.apps) ? "Unable to read startup apps. Try Refresh." :
      !apps.length ? "No startup apps found." : `${on} start with Windows` + (delays ? ` · ${delayed} saved delay${delayed === 1 ? "" : "s"}` : "");
    $("#su-guide").hidden = $("#su-delay-head").hidden = !delays;
    panel.hidden = $("#su-title").hidden = !apps.length;
    $("#su-title").textContent = headings[layout];
    panel.dataset.layout = layout;
    picker.hidden = !inspector;
    const current = apps.find(a => a.id === selected) || apps[0];
    selected = current?.id;
    picker.innerHTML = inspector ? apps.map(a =>
      `<button type="button" class="btn" data-su-pick="${esc(a.id)}" aria-pressed="${a === current}" aria-controls="su">
        <span>${esc(a.name)}</span><small>${timing(a)}</small></button>`).join("") : "";
    const rows = inspector && current ? [current] : layout === "timeline" ? [...apps].sort((a,b) => order(a) - order(b)) : apps;
    $("tbody", table).innerHTML = rows.map(a => row(a, data.admin, delays)).join("");
  }
  function restoreFocus(id, selector) {
    if (document.activeElement !== document.body) return;
    const tr = $$("tr[data-id]", table).find(r => r.dataset.id === id);
    (tr && $(selector, tr) || $("#su-refresh")).focus();
  }
  function applyLayout() {
    for (const b of choices) b.setAttribute("aria-pressed", String(layout === b.dataset.startupLayout));
    if (snapshot) show(snapshot);
  }
  for (const b of choices) b.onclick = () => {
    layout = b.dataset.startupLayout;
    try { localStorage.setItem(key, layout); } catch { toast("This layout will last until Lanes closes."); }
    applyLayout();
  };
  applyLayout();
  picker.onclick = e => {
    const b = e.target.closest("[data-su-pick]");
    if (!b) return;
    selected = b.dataset.suPick;
    show(snapshot);
    $('[aria-pressed="true"]', picker).focus();
  };
  $("#su-refresh").onclick = loadStartup;
  table.addEventListener("change", async e => {
    const control = e.target.closest("[data-su-delay]");
    if (!control) return;
    const id = control.closest("tr").dataset.id;
    const a = snapshot?.apps.find(item => item.id === id);
    if (!a) return;
    const review = control.value === "review", seconds = review ? a.delay : Number(control.value);
    control.value = String(a.delay || 0);
    if (table.inert || !control.isConnected || (!review && seconds === a.delay)) return;
    if (seconds === 0 ? !times.has(a.delay) : !times.has(seconds) || !canDelay(a)) return;
    table.inert = true;
    try {
      // Bind approval to the executable inspected now, before showing the dialog.
      let token = a.delay_token || "";
      if (seconds) {
        token = await call("startup_delay_prepare", id, seconds, a.delay_token);
        if (!control.isConnected) { toast("Startup apps changed. Please review the entry again."); return; }
        if (typeof token !== "string" || !token.trim()) { toast("Unable to verify this app. Please refresh and try again."); return; }
      }
      const approved = await modal(seconds ? {
        title: `Start ${a.name} after ${seconds} seconds?`,
        body: `When the Windows Startup shortcut opens Lanes, it will wait ${seconds} seconds before running this command. Windows startup stays off for this app. ${a.command}`,
        danger: true, ok: review ? "Approve again" : "Save delay"
      } : {
        title: `Remove the delay for ${a.name}?`,
        body: "Lanes will stop scheduling this app. Its Windows startup setting stays unchanged.",
        danger: true, ok: "Remove delay"
      });
      if (!approved) return;
      if (!control.isConnected) { toast("Startup apps changed. Please review the entry again."); return; }
      const ok = await call("startup_delay_set", id, seconds, token);
      toast(ok ? (seconds ? "Delay saved." : "Delay removed.") : "Unable to update this delay.");
      await loadStartup();
    } catch {
      // call already showed the bridge error. Re-read the row before retrying.
      await loadStartup();
    } finally {
      table.inert = false;
      restoreFocus(id, "[data-su-delay]");
    }
  });
  return { show, restoreFocus, syncBoot };
})();
