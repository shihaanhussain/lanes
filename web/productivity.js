// All tools are explicitly opened. The schedule is dormant until enabled.
const Productivity = (() => {
  "use strict";
  const scheduleKey = "lanes-daily-light", textKey = "lanes-text-shortcuts";
  const validTime = t => typeof t === "string" && /^([01]\d|2[0-3]):[0-5]\d$/.test(t);
  function period(rule, now = new Date()) {
    if (!rule?.enabled || !validTime(rule.light) || !validTime(rule.dark) || rule.light === rule.dark) return null;
    const t = [now.getHours(), now.getMinutes()].map(x => String(x).padStart(2,"0")).join(":");
    const lit = rule.light < rule.dark ? t >= rule.light && t < rule.dark : t >= rule.light || t < rule.dark;
    return lit ? "light" : "dark";
  }
  function read(key, fallback) {
    try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; }
  }
  function write(key, value) {
    try { localStorage.setItem(key, JSON.stringify(value)); return true; }
    catch { toast("This choice could not be saved on this PC."); return false; }
  }
  let overrideUntil = 0, refreshSchedule;
  const schedule = () => Date.now() < overrideUntil ? null : period(read(scheduleKey, null));
  function overrideSchedule(manual) {
    const rule = read(scheduleKey, null);
    overrideUntil = 0;
    const active = period(rule);
    if (manual && active) {
      const next = new Date();
      const [hour, minute] = rule[active === "light" ? "dark" : "light"].split(":");
      next.setHours(+hour, +minute, 0, 0);
      if (next <= Date.now()) next.setDate(next.getDate() + 1);
      overrideUntil = next.getTime();
    }
    refreshSchedule?.();
  }
  function mountSchedule(){
    const enabled = $("#pd-daily"), light = $("#pd-light"), dark = $("#pd-dark"), status = $("#pd-state");
    const rule = read(scheduleKey, {});
    light.value = validTime(rule.light) ? rule.light : "07:00";
    dark.value = validTime(rule.dark) ? rule.dark : "19:00";
    light.defaultValue = light.value;
    dark.defaultValue = dark.value;
    enabled.checked = !!period(read(scheduleKey, null));
    let timer = 0;
    const sync = () => {
      clearTimeout(timer);
      const active = schedule();
      if (Date.now() < overrideUntil) {
        status.textContent = "Manual choice until the next scheduled change.";
        if (!document.hidden) timer = setTimeout(sync, overrideUntil - Date.now() + 50);
        return;
      }
      status.textContent = active ? "Following local time · " + active + " now" : "Off · Uses the Light choice above";
      if (document.hidden || !active) return;
      if (document.documentElement.dataset.theme !== active) Look.apply();
      timer = setTimeout(sync, 60050 - Date.now() % 60000);
    };
    const change = () => {
      const proposed = {enabled: enabled.checked, light: light.value, dark: dark.value};
      if (proposed.enabled && !period(proposed)) {
        enabled.checked = !!period(read(scheduleKey, null));
        status.textContent = "Choose two different times. The last valid schedule still applies.";
        return;
      }
      if (!write(scheduleKey, proposed)) { enabled.checked = !!period(read(scheduleKey, null)); return; }
      light.defaultValue = proposed.light;
      dark.defaultValue = proposed.dark;
      overrideUntil = 0;
      Look.apply(); sync();
    };
    for (const el of [enabled,light,dark]) el.onchange = change;
    refreshSchedule = sync;
    document.addEventListener("visibilitychange", sync);
    sync();
  }
  function dialog(title) {
    const box = document.createElement("dialog");
    box.className = "modal pd-box";
    box.setAttribute("aria-label", title);
    box.innerHTML = '<div class="card-head"><h3></h3><div class="spacer"></div><button class="btn ghost" data-close>Close</button></div><div class="pd-content"></div>';
    $("h3",box).textContent = title;
    $("[data-close]",box).onclick = () => box.close();
    box.onclose = () => box.remove();
    document.body.append(box);
    return box;
  }
  async function copy(value, status) {
    try { await navigator.clipboard.writeText(value); status.textContent = "Copied. Paste with Ctrl+V."; }
    catch { status.textContent = "Select the text and copy with Ctrl+C."; }
  }
  function words(text) {
    const box = dialog("Text from screen");
    $(".pd-content",box).innerHTML = '<p>Read locally. Check the text before copying. No screenshot saved.</p><textarea class="field" aria-label="Recognized text" spellcheck="false"></textarea><div class="acts"><span role="status"></span><button class="btn primary">Copy text</button></div>';
    const field = $("textarea",box);
    field.value = text;
    $(".acts button",box).onclick = () => copy(field.value, $("[role=status]",box));
    box.showModal(); field.focus();
  }
  async function preview(path) {
    const box = dialog("File preview"), body = $(".pd-content",box);
    box.classList.add("pd-preview");
    body.textContent = "Loading preview…";
    box.onkeydown = e => {
      if (e.key === " " && !e.altKey && !e.ctrlKey && !e.metaKey && !e.shiftKey) {
        e.preventDefault();
        e.stopPropagation();  // Do not reopen the selected file from the same event.
        if (!e.repeat) box.close();
      }
    };
    box.showModal();
    try {
      const data = await call("files_preview",path);
      if (!box.open) return;
      if (!data || data.error) { body.textContent = data?.error || "Preview unavailable."; return; }
      $("h3",box).textContent = data.name;
      body.innerHTML = '<p class="muted"></p>';
      $("p",body).textContent = (data.dir ? data.count + " items" : fmtB(data.size)) + " · Space or Esc to close";
      if (data.cloud) body.append("Cloud-only file. Open it separately to download.");
      else if (data.text) {
        const pre = document.createElement("pre"); pre.textContent = data.text; body.append(pre);
      } else if (/^data:image\/(?:png|jpeg|webp|bmp);base64,/i.test(data.picture || "")) {
        const img = new Image(); img.alt = data.name; img.src = data.picture; body.append(img);
      } else body.append(data.dir ? "Folder" : "No local preview available for this file.");
    } catch { if (box.open) body.textContent = "Preview unavailable."; }
  }
  const validShortcut = (key, text) => typeof key === "string" && key.length <= 48 && key.trim() &&
    typeof text === "string" && text.length <= 8192 && text.trim();
  function records(rows) {
    const valid = [];
    if (!Array.isArray(rows)) return valid;
    for (const row of rows) {
      if (!validShortcut(row?.key, row?.text)) continue;
      valid.push({key: row.key, text: row.text});
      if (valid.length === 100) break;
    }
    return valid;
  }
  function shortcuts() {
    const box = dialog("Text shortcuts"), body = $(".pd-content",box);
    body.innerHTML = `<p>Stored on this PC as plain text. Avoid passwords and sensitive details. Nothing monitors your typing.</p>
      <input class="field" placeholder="Type a shortcut and press Enter to copy" aria-label="Find a shortcut">
      <div class="pd-list"></div><label>Shortcut (required)<input class="field" maxlength="48" placeholder="e.g. thanks"></label>
      <label>Expanded text (required)<textarea class="field" maxlength="8192" spellcheck="false"></textarea></label>
      <div role="status"></div><div class="acts"><button class="btn ghost" data-undo hidden>Undo</button><button class="btn ghost" data-remove hidden>Remove</button><button class="btn ghost" data-new>New</button><button class="btn primary" data-save disabled>Save</button></div>`;
    const [query,key] = $$("input",body), field = $("textarea",body), list = $(".pd-list",body);
    const status = $("[role=status]",body), remove = $("[data-remove]",body);
    const undo = $("[data-undo]",body), save = $("[data-save]",body);
    // Allow the existing limits even when every saved character needs a JSON escape.
    const maxStoredLength = 100 * (6 * (48 + 8192) + 24) + 2;
    let stored, rows = [], editing = null, previous = null;
    try {
      const raw = localStorage.getItem(textKey);
      if (raw === null) stored = null;  // No key on first use.
      else if (raw.length <= maxStoredLength) {
        const parsed = JSON.parse(raw);
        if (Array.isArray(parsed)) {
          rows = records(parsed);
          stored = raw;
        }
      }
    } catch { /* Keep writes disabled if the stored shortcuts are unreadable. */ }
    const readError = "Saved shortcuts could not be read. Reopen Text shortcuts to try again.";
    if (stored === undefined) status.textContent = readError;
    const norm = str => str.trim().toLowerCase();
    function syncActions() {
      remove.hidden = !editing;
      undo.hidden = !previous || !!editing || !!key.value || !!field.value;
      save.disabled = stored === undefined || !validShortcut(key.value, field.value);
    }
    function edit(row) {
      editing = row; key.value = row?.key || ""; field.value = row?.text || "";
      syncActions(); key.focus(); status.textContent = stored === undefined ? readError : "";
    }
    const matches = () => {
      const term = query.value.trim();
      if (term.length > 256) return [];
      const needle = term.toLowerCase();
      return rows.filter(r => norm(r.key).includes(needle));
    };
    function draw() {
      list.replaceChildren();
      for (const row of matches()) {
        const line = document.createElement("div");
        line.innerHTML = '<button class="btn ghost"></button><button class="btn">Copy</button>';
        const [select, use] = $$("button",line);
        select.textContent = row.key; select.title = "Edit shortcut";
        use.setAttribute("aria-label", "Copy " + row.key);
        select.onclick = () => edit(row);
        use.onclick = () => copy(row.text,status);
        list.append(line);
      }
      if (!list.children.length) list.textContent = stored === undefined ? "" : rows.length ? "No match" : "Add your first shortcut below.";
    }
    function commit(next, message, restore = false) {
      try {
        if (stored === undefined || localStorage.getItem(textKey) !== stored) {
          status.textContent = "Reopen Text shortcuts to load saved shortcuts before changing them.";
          return;
        }
        const raw = JSON.stringify(next);
        localStorage.setItem(textKey, raw);
        stored = raw;
      } catch {
        status.textContent = "Your text could not be saved locally. Copy your text before reopening Text shortcuts.";
        return;
      }
      previous = restore ? null : rows;
      rows = next;
      query.value = "";
      edit(null);
      draw();
      status.textContent = message;
      query.focus();
    }
    query.oninput = draw;
    query.onkeydown = e => {
      if (e.key !== "Enter" || e.isComposing || e.repeat) return;
      e.preventDefault();
      if (stored === undefined) { status.textContent = readError; return; }
      const hits = matches(), exact = hits.find(r => norm(r.key) === norm(query.value));
      if ((exact || hits.length === 1) && query.value.trim()) copy((exact || hits[0]).text,status);
      else status.textContent = "Type a unique shortcut.";
    };
    key.oninput = field.oninput = syncActions;
    undo.onclick = () => { if (!undo.hidden) commit(previous, "Shortcut change undone.", true); };
    $("[data-new]",body).onclick = () => edit(null);
    save.onclick = () => {
      if (!validShortcut(key.value, field.value)) { status.textContent = "Enter a shortcut of up to 48 characters and text of up to 8192 characters."; return; }
      if (rows.some(r => r!==editing && norm(r.key)===norm(key.value))) { status.textContent = "That shortcut already exists."; return; }
      if (!editing && rows.length>=100) { status.textContent = "Limit of 100 shortcuts reached."; return; }
      commit([{key:key.value.trim(),text:field.value},...rows.filter(r=>r!==editing)], "Shortcut saved.");
    };
    remove.onclick = () => { if (editing) commit(rows.filter(r=>r!==editing),"Shortcut removed."); };
    syncActions(); draw(); box.showModal(); query.focus();
  }
  return {period, schedule, overrideSchedule, mountSchedule, words, shortcuts, preview, records};
})();
if (typeof module !== "undefined") module.exports = Productivity;
