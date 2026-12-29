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
  const schedule = () => period(read(scheduleKey, null));
  function mountSchedule(){
    const enabled = $("#pd-daily"), light = $("#pd-light"), dark = $("#pd-dark"), status = $("#pd-state");
    const rule = read(scheduleKey, {});
    light.value = validTime(rule.light) ? rule.light : "07:00";
    dark.value = validTime(rule.dark) ? rule.dark : "19:00";
    enabled.checked = !!schedule();
    let timer = 0;
    const sync = () => {
      clearTimeout(timer);
      const active = schedule();
      status.textContent = active ? "Following local time · " + active + " now" : "Off · Uses the Light choice above";
      if (document.hidden || !active) return;
      if (document.documentElement.dataset.theme !== active) Look.apply();
      timer = setTimeout(sync, 60050 - Date.now() % 60000);
    };
    const change = () => {
      const proposed = {enabled: enabled.checked, light: light.value, dark: dark.value};
      if (proposed.enabled && !period(proposed)) {
        enabled.checked = !!schedule();
        status.textContent = "Choose two different times. The last valid schedule still applies.";
        return;
      }
      if (!write(scheduleKey, proposed)) { enabled.checked = !!schedule(); return; }
      Look.apply(); sync();
    };
    for (const el of [enabled,light,dark]) el.onchange = change;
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
  function records(rows) {
    return Array.isArray(rows) ? rows.filter(r => typeof r?.key === "string" && r.key.length<=48 && r.key.trim() &&
      typeof r.text === "string" && r.text.length<=8192 && r.text.trim()).slice(0,100) : [];
  }
  function shortcuts() {
    const box = dialog("Text shortcuts"), body = $(".pd-content",box);
    body.innerHTML = `<p>Stored on this PC as plain text. Avoid passwords and sensitive details. Nothing monitors your typing.</p>
      <input class="field" placeholder="Type a shortcut and press Enter to copy" aria-label="Find a shortcut">
      <div class="pd-list"></div><label>Shortcut<input class="field" maxlength="48" placeholder="e.g. thanks"></label>
      <label>Expanded text<textarea class="field" maxlength="8192" spellcheck="false"></textarea></label>
      <div role="status"></div><div class="acts"><button class="btn ghost" data-remove hidden>Remove</button><button class="btn ghost" data-new>New</button><button class="btn primary" data-save>Save</button></div>`;
    const [query,key] = $$("input",body), field = $("textarea",body), list = $(".pd-list",body);
    const status = $("[role=status]",body), remove = $("[data-remove]",body);
    let rows = records(read(textKey, [])), editing = null;
    const norm = str => str.trim().toLowerCase();
    function edit(row) {
      editing = row; key.value = row?.key || ""; field.value = row?.text || "";
      remove.hidden = !row; key.focus(); status.textContent = "";
    }
    const matches = () => rows.filter(r => norm(r.key).includes(norm(query.value)));
    function draw() {
      list.replaceChildren();
      for (const row of matches()) {
        const line = document.createElement("div");
        line.innerHTML = '<button class="btn ghost"></button><button class="btn">Copy</button>';
        const [select, use] = $$("button",line);
        select.textContent = row.key; select.title = "Edit shortcut";
        select.onclick = () => edit(row);
        use.onclick = () => copy(row.text,status);
        list.append(line);
      }
      if (!list.children.length) list.textContent = rows.length ? "No match" : "Add your first shortcut below.";
    }
    function save(next, message) {
      if (!write(textKey,next)) return;
      rows = next; query.value = ""; edit(null); draw(); status.textContent = message; query.focus();
    }
    query.oninput = draw;
    query.onkeydown = e => {
      if (e.key !== "Enter" || e.isComposing) return;
      e.preventDefault();
      const hits = matches(), exact = hits.find(r => norm(r.key) === norm(query.value));
      if (query.value.trim() && (exact || hits.length===1)) copy((exact || hits[0]).text,status);
      else status.textContent = "Type a unique shortcut.";
    };
    $("[data-new]",body).onclick = () => edit(null);
    $("[data-save]",body).onclick = () => {
      if (!key.value.trim() || !field.value.trim()) { status.textContent = "Enter a shortcut and its text."; return; }
      if (rows.some(r => r!==editing && norm(r.key)===norm(key.value))) { status.textContent = "That shortcut already exists."; return; }
      if (!editing && rows.length>=100) { status.textContent = "Limit of 100 shortcuts reached."; return; }
      save([{key:key.value.trim(),text:field.value},...rows.filter(r=>r!==editing)], "Shortcut saved.");
    };
    remove.onclick = () => { if (editing) save(rows.filter(r=>r!==editing),"Shortcut removed."); };
    draw(); box.showModal(); query.focus();
  }
  return {period, schedule, mountSchedule, words, shortcuts, preview, records};
})();
if (typeof module !== "undefined") module.exports = Productivity;
