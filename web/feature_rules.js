window.Lanes210_rules = (() => {
  "use strict";
  let panel;

  function button(text, action, style = "btn") {
    const element = document.createElement("button");
    element.type = "button";
    element.className = style;
    element.textContent = text;
    element.addEventListener("click", action);
    return element;
  }

  function open() {
    if (panel?.open) return;
    const bridge = window.pywebview?.api;
    const dialog = document.createElement("dialog");
    panel = dialog;
    dialog.className = "modal wide";
    dialog.style.color = "var(--ink)";
    dialog.setAttribute("aria-labelledby", "rules210-title");
    dialog.setAttribute("aria-describedby", "rules210-description");
    dialog.innerHTML = `<div class="card-head"><h2 id="rules210-title">Lanes Automations</h2>
      <span class="spacer"></span><button class="btn ghost" type="button" data-close autofocus>Close</button></div>
      <p id="rules210-description">Use a saved mode while an app is running. Manually selected modes take priority.</p>
      <p role="status" data-status></p><div role="alert" data-error></div>
      <div data-controls><div class="stack" data-list></div><div data-editor></div>
      <div class="acts" data-actions></div></div>`;
    const q = selector => dialog.querySelector(selector);
    const list = q("[data-list]"), editor = q("[data-editor]"), actions = q("[data-actions]");
    const controls = q("[data-controls]"), status = q("[data-status]"), error = q("[data-error]");
    let data, busy = false;

    function draw() {
      list.replaceChildren();
      actions.replaceChildren();
      if (!data) return;
      if (!data.running) status.textContent = "Start the Lanes engine to run automations.";
      else if (!data.rules.some(rule => rule.enabled && rule.available)) status.textContent = "No app rules are enabled.";
      else if (data.manual) status.textContent = "Automations are waiting for the selected mode to turn off.";
      else {
        const [exe, mode] = data.selected || [];
        const selected = data.rules.some(rule => rule.exe === exe && rule.mode === mode && rule.enabled && rule.available);
        status.textContent = selected ? `${exe} selected ${mode}.` : "Waiting for an enabled app.";
      }
      if (!data.rules.length) list.textContent = "No app rules yet.";
      for (const rule of data.rules) {
        const row = document.createElement("div");
        row.className = "card";
        const title = document.createElement("h3");
        title.textContent = rule.exe;
        title.style.overflowWrap = "anywhere";
        const detail = document.createElement("div");
        detail.className = "small muted";
        detail.textContent = `${rule.mode} · ${!rule.available ? "Mode unavailable" : rule.enabled ? "Enabled" : "Disabled"}`;
        const buttons = document.createElement("div");
        buttons.className = "acts";
        const edit = button("Edit", () => editRule(rule));
        edit.setAttribute("aria-label", `Edit rule for ${rule.exe}`);
        if (data.modes.length) buttons.append(edit);
        const remove = button("Remove", () => update(() => bridge.rules210_remove(rule.exe), "Rule removed."));
        remove.setAttribute("aria-label", `Remove rule for ${rule.exe}`);
        buttons.append(remove);
        row.append(title, detail, buttons);
        list.append(row);
      }
      actions.append(button("Refresh status", () => update(() => bridge.rules210_state())));
      if (data.rules.length < data.limit && data.modes.length) {
        actions.append(button("Add rule", () => editRule(), "btn primary"));
      }
    }

    function showList() {
      editor.replaceChildren();
      list.hidden = actions.hidden = false;
    }

    function editRule(rule) {
      const form = document.createElement("form");
      form.className = "stack";
      form.innerHTML = `<label>Executable name <input class="field" name="exe" maxlength="255" placeholder="game.exe" required></label>
        <label>Mode <select class="field" name="mode" required></select></label>
        <label><input type="checkbox" name="enabled"> Enable this rule</label>
        <div class="acts"><button class="btn" type="button" data-cancel>Cancel</button>
        <button class="btn primary" type="submit" hidden>Save rule</button></div>`;
      const { exe, mode, enabled } = form.elements;
      const prompt = new Option("Choose a mode", "");
      prompt.disabled = true;
      mode.add(prompt);
      for (const name of data.modes) mode.add(new Option(name, name));
      exe.value = rule?.exe || "";
      mode.value = data.modes.includes(rule?.mode) ? rule.mode : "";
      enabled.checked = Boolean(rule?.enabled);
      const previous = document.activeElement;
      form.querySelector("[data-cancel]").onclick = () => {
        error.textContent = "";
        showList();
        previous.focus();
      };
      form.addEventListener("submit", event => {
        event.preventDefault();
        update(() => bridge.rules210_save(exe.value, mode.value, enabled.checked, rule?.exe ?? null), "Rule saved.");
      });
      form.querySelector("[type=submit]").hidden = false;
      list.hidden = actions.hidden = true;
      error.textContent = "";
      editor.replaceChildren(form);
      exe.focus();
    }

    async function update(request, message) {
      if (busy) return;
      const previous = document.activeElement;
      busy = controls.inert = true;
      error.textContent = "";
      let focus = previous;
      try {
        const result = await request();
        if (!dialog.open) return;
        if (result.error) {
          error.textContent = result.error;
          return;
        }
        data = result;
        showList();
        draw();
        if (message) status.textContent = `${message} ${status.textContent}`;
        focus = actions.lastElementChild;
      } catch {
        if (!dialog.open) return;
        error.textContent = "Automations could not be loaded or saved. Try again.";
        if (!data) {
          status.textContent = "";
          if (!actions.lastElementChild) actions.append(button("Retry", () => update(() => bridge.rules210_state())));
          focus = actions.lastElementChild;
        }
      } finally {
        busy = controls.inert = false;
        if (dialog.open && previous !== q("[data-close]")) focus?.focus();
      }
    }

    q("[data-close]").onclick = () => dialog.close();
    dialog.addEventListener("close", () => {
      dialog.remove();
      if (panel === dialog) panel = null;
    });
    document.body.append(dialog);
    dialog.showModal();
    if (!bridge?.rules210_state || !bridge.rules210_save || !bridge.rules210_remove) {
      status.textContent = "Open Lanes Automations in the desktop app to manage rules.";
      return;
    }
    status.textContent = "Loading app rules…";
    update(() => bridge.rules210_state());
  }

  return { open };
})();
