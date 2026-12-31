window.Lanes220_profiles = (() => {
  "use strict";
  let panel;
  const bridge = () => window.pywebview?.api;
  const available = () => typeof bridge()?.profiles220_state === "function" &&
    typeof bridge()?.profiles220_edit === "function";

  function open(mode) {
    if (panel?.open || !available()) return;
    const opener = document.activeElement;
    const dialog = document.createElement("dialog");
    panel = dialog;
    dialog.className = "modal wide";
    dialog.style.color = "var(--ink)";
    dialog.setAttribute("aria-labelledby", "profiles220-title");
    dialog.innerHTML = `
      <div class="card-head">
        <h2 id="profiles220-title">Smart Profiles</h2>
        <span class="spacer"></span><button type="button" class="btn ghost" data-close autofocus>Close</button>
      </div>
      <p>Review and save preferences for the next time a mode starts.</p>
      <div class="toolrow" data-picker hidden>
        <label class="lbl">Mode <select class="field" data-mode></select></label>
        <button type="button" class="btn sm" data-reload>Reload</button>
      </div>
      <p role="status" data-status></p><div role="alert" data-error></div>
      <div data-editor></div>`;
    const q = selector => dialog.querySelector(selector);
    const picker = q("[data-picker]"), selector = q("[data-mode]");
    const editor = q("[data-editor]"), status = q("[data-status]"), error = q("[data-error]");
    let busy = false;

    async function run(request, after, fallback) {
      if (busy) return;
      const focus = document.activeElement;
      busy = picker.inert = editor.inert = true;
      error.textContent = "";
      try {
        const result = await request();
        if (!dialog.open) return;
        if (result.error) error.textContent = result.error;
        else after(result);
      } catch {
        if (dialog.open) error.textContent = fallback;
      } finally {
        busy = picker.inert = editor.inert = false;
        if (dialog.open) {
          if (dialog.contains(focus) && !focus.hidden) focus.focus({preventScroll: true});
          else if (!picker.hidden) selector.focus({preventScroll: true});
        }
      }
    }

    function draw(data) {
      const { saved, choices, active, connected, notes, revision } = data;
      const name = selector.value;
      status.textContent = active ? "Turn this mode off before saving." : "";
      const form = document.createElement("form");
      form.className = "stack";
      form.innerHTML = `
        <fieldset><legend>Audio</legend><div class="toolrow">
          <label class="lbl">Output <select class="field" name="output"></select></label>
          <label class="lbl">Microphone <select class="field" name="input"></select></label>
          <label class="lbl">Output volume (%) <input class="field" name="volume" type="number" min="0" max="100" step="1" placeholder="Keep"></label>
        </div></fieldset>
        <fieldset><legend>Mouse, power and display</legend><div class="toolrow">
          <label class="lbl">Mouse profile <select class="field" name="mouse"></select></label>
          <label class="lbl">Power plan <select class="field" name="power_plan"></select></label>
          <label class="lbl">Display look <select class="field" name="look"></select></label>
        </div></fieldset>
        <fieldset><legend>Network and apps</legend>
          <label><input type="checkbox" name="limit_net"> Limit background traffic</label>
          <p class="small muted">Pauses selected torrent apps. Upload caps require the existing admin setup.</p>
          <label class="lbl">Prioritize apps (one .exe name per line)
            <textarea class="field" name="boost" rows="3" maxlength="16512" spellcheck="false"></textarea>
          </label>
        </fieldset>
        <div class="small muted" data-notes></div>
        <div aria-live="polite" data-preview></div>
        <div class="acts">
          <button type="button" class="btn" data-preview-button>Preview changes</button>
          <button type="submit" class="btn primary" hidden>Save for next start</button>
        </div>`;
      const fields = form.elements;
      const labels = {output: "Keep current device", input: "Keep current device", mouse: "No rule",
        power_plan: "Mode default", look: "No look"};
      for (const [field, label] of Object.entries(labels)) {
        const select = fields.namedItem(field);
        select.add(new Option(label, ""));
        for (const [value, title] of Object.entries(choices[field])) select.add(new Option(title, value));
        select.value = saved[field];
      }
      fields.volume.value = saved.volume ?? "";
      fields.limit_net.checked = saved.limit_net;
      fields.boost.value = saved.boost.join("\n");
      const note = form.querySelector("[data-notes]");
      for (const message of [...notes, ...(connected.length ? ["Connected devices include " + connected.join(", ")] : [])]) {
        const line = document.createElement("div");
        line.textContent = message;
        note.append(line);
      }
      const preview = form.querySelector("[data-preview]");
      const save = form.querySelector("[type=submit]");
      let reviewed;

      function values() {
        const current = {};
        for (const field of Object.keys(labels)) current[field] = fields.namedItem(field).value;
        current.volume = fields.volume.value === "" ? null : fields.volume.valueAsNumber;
        current.limit_net = fields.limit_net.checked;
        current.boost = fields.boost.value.split(/\r?\n/).map(line => line.trim()).filter(Boolean);
        return Object.fromEntries(Object.entries(current).filter(([field, value]) =>
          JSON.stringify(value) !== JSON.stringify(saved[field])));
      }

      function invalidate() {
        reviewed = undefined;
        preview.replaceChildren();
        save.hidden = true;
      }
      form.addEventListener("input", invalidate);
      form.addEventListener("change", invalidate);
      form.querySelector("[data-preview-button]").onclick = () => {
        if (!form.reportValidity()) return;
        invalidate();
        const changes = values();
        run(() => bridge().profiles220_edit(name, revision, changes), result => {
          if (!result.changes.length) {
            preview.textContent = "No changes to save.";
            return;
          }
          const list = document.createElement("dl");
          for (const { label, before, after } of result.changes) {
            const term = document.createElement("dt"), desc = document.createElement("dd");
            term.textContent = label;
            desc.textContent = `${before} → ${after}`;
            desc.style.overflowWrap = "anywhere";
            list.append(term, desc);
          }
          preview.append(list);
          status.textContent = result.active ? "Turn this mode off and preview again before saving." : "";
          reviewed = JSON.stringify(changes);
          save.hidden = result.active;
        }, "Could not preview these settings.");
      };
      form.onsubmit = event => {
        event.preventDefault();
        const changes = values();
        if (save.hidden || reviewed !== JSON.stringify(changes)) return;
        run(() => bridge().profiles220_edit(name, revision, changes, true), () => {
          dialog.close();
          if (typeof toast === "function") toast("Saved for the next mode start.");
        }, "Could not save these settings.");
      };
      editor.replaceChildren(form);
    }

    function load() {
      editor.replaceChildren();
      status.textContent = "Reading saved settings…";
      run(() => bridge().profiles220_state(selector.value), result => {
        draw(result);
      }, "Could not load these settings. Try Reload.").then(() => {
        if (dialog.open && error.textContent) status.textContent = "";
      });
    }

    q("[data-close]").onclick = () => dialog.close();
    q("[data-reload]").onclick = load;
    selector.onchange = load;
    dialog.addEventListener("close", () => {
      dialog.remove();
      if (panel === dialog) panel = null;
      opener?.focus?.({preventScroll: true});
    });
    document.body.append(dialog);
    dialog.showModal();
    status.textContent = "Reading modes…";
    run(() => bridge().profiles220_state(), ({ modes }) => {
      if (!modes.length) {
        status.textContent = "No editable modes are available.";
        return;
      }
      for (const item of modes) selector.add(new Option(item, item));
      if (modes.includes(mode)) selector.value = mode;
      picker.hidden = false;
    }, "Could not load modes. Close Smart Profiles and try again.").then(() => {
      if (dialog.open && selector.value) load();
      else if (error.textContent) status.textContent = "";
    });
  }
  return { open, available };
})();
