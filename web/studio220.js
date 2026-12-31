window.Lanes220_studio = (() => {
  "use strict";

  const days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
  const triggerTypes = [["app", "App starts"], ["schedule", "Scheduled time"], ["device", "Device connects"]];
  const conditionTypes = [["app", "App is running"], ["app_closed", "App is closed"],
    ["device", "Device is connected"], ["device_absent", "Device is disconnected"]];
  let panel;

  function element(tag, text, style) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (style) node.className = style;
    return node;
  }

  function button(text, action, style = "btn") {
    const node = element("button", text, style);
    node.type = "button";
    node.addEventListener("click", action);
    return node;
  }

  function field(parent, label, control) {
    const wrapper = element("label", label, "studio220-field");
    wrapper.append(control);
    parent.append(wrapper);
    return control;
  }

  function select(entries, value) {
    const control = element("select", "", "field");
    for (const [id, label] of entries) control.add(new Option(label, id));
    control.value = value ?? "";
    control.required = true;
    return control;
  }

  function input(type, value, limits = {}) {
    const control = element("input", "", "field");
    Object.assign(control, limits, {type, value, required: true});
    return control;
  }

  function checkbox(parent, label, checked) {
    const control = element("input");
    control.type = "checkbox";
    control.checked = checked;
    const wrapper = element("label");
    wrapper.append(control, document.createTextNode(" " + label));
    parent.append(wrapper);
    return control;
  }

  function timeText(minute) {
    return [Math.floor(minute / 60), minute % 60].map(n => String(n).padStart(2, "0")).join(":");
  }

  function describe(row, types) {
    const type = types.find(([id]) => id === row.kind)?.[1];
    if (row.kind === "schedule") {
      return type + " · " + row.days.map(day => days[day].slice(0, 3)).join(", ") + " at " +
        timeText(row.minute) + " for " + row.duration + " min";
    }
    return type + " · " + row.value;
  }

  function open() {
    if (panel?.open) return;
    const api = window.pywebview?.api;
    const dialog = element("dialog", "", "modal wide studio220");
    const opener = document.activeElement;
    panel = dialog;
    dialog.style.color = "var(--ink)";
    dialog.setAttribute("aria-labelledby", "studio220-title");
    const head = element("div", "", "card-head");
    const title = element("h2", "Automation Studio");
    title.id = "studio220-title";
    const close = button("Close", dismiss, "btn ghost");
    close.autofocus = true;
    head.append(title, element("span", "", "spacer"), close);
    const status = element("p");
    status.setAttribute("role", "status");
    const error = element("div");
    error.setAttribute("role", "alert");
    const controls = element("div", "", "stack");
    dialog.append(head, status, error, controls);
    document.body.append(dialog);
    function dispose() {
      if (panel !== dialog) return;
      dialog.remove();
      panel = null;
      opener?.focus();
    }
    function dismiss() {
      dialog.close();
      dispose();
    }
    dialog.addEventListener("close", dispose);
    dialog.addEventListener("cancel", event => {
      event.preventDefault();
      dismiss();
    });
    dialog.showModal();
    let data, busy = false;

    function draw(message = "") {
      const active = data.rules.find(rule => rule.id === data.selected?.[0]);
      const detail = !data.running ? "Start the Lanes engine to run rules."
        : data.manual ? "A manually selected mode has priority."
        : active ? active.name + " selected " + active.mode + "."
        : data.rules.some(rule => rule.enabled && rule.available) ? "Waiting for a trigger."
        : data.rules.some(rule => rule.enabled) ? "Enabled rules are waiting for unavailable modes."
        : "No Studio rules are enabled.";
      status.textContent = message ? message + " " + detail : detail;
      controls.replaceChildren();
      for (const rule of data.rules) {
        const card = element("article", "", "card");
        card.style.overflowWrap = "anywhere";
        const state = !rule.available ? "Mode unavailable" : rule.enabled ? "Enabled" : "Disabled";
        const actions = element("div", "", "acts");
        if (data.modes.length) {
          const edit = button("Edit", () => editRule(rule, edit));
          edit.setAttribute("aria-label", "Edit " + rule.name);
          edit.dataset.studioEdit = rule.id;
          actions.append(edit);
        }
        const remove = button("Remove", () => request(
          () => api.studio220_remove(rule.id, rule.revision), "Rule removed."));
        remove.setAttribute("aria-label", "Remove " + rule.name);
        actions.append(remove);
        card.append(element("h3", rule.name),
          element("p", state + " · Priority " + rule.priority, "small muted"),
          element("p", "When " + rule.triggers.map(row => describe(row, triggerTypes)).join(" or ")),
          element("p", "If " + (rule.conditions.map(row => describe(row, conditionTypes)).join(" and ") || "always")),
          element("p", "Then use " + rule.mode), actions);
        controls.append(card);
      }
      for (const legacy of data.legacy || []) {
        const card = element("article", "", "card");
        card.append(element("h3", legacy.exe + " → " + legacy.mode),
          element("p", "Lanes Automations · " + (legacy.enabled ? "Enabled" : "Disabled")),
          element("p", "Moving removes the original app rule and creates a disabled Studio rule. Edit it to add conditions and enable it."));
        if (data.rules.length < data.limit) {
          card.append(button("Move to Studio", () => request(
            () => api.studio220_extend(legacy.exe, legacy.mode, legacy.enabled), "Moved as a disabled rule.")));
        }
        controls.append(card);
      }
      const actions = element("div", "", "acts");
      const refresh = button("Refresh status", () => request(() => api.studio220_state()));
      actions.append(refresh);
      let focus = refresh;
      if (data.modes.length && data.rules.length < data.limit) {
        const add = button("Add rule", () => editRule(null, add), "btn primary");
        add.dataset.studioEdit = "";
        actions.append(add);
        focus = add;
      }
      controls.append(actions);
      return focus;
    }

    async function request(action, message) {
      if (busy) return;
      const previous = document.activeElement;
      busy = controls.inert = true;
      error.textContent = "";
      let focus = previous;
      try {
        const result = await action();
        if (!dialog.open) return;
        if (result.error) {
          error.textContent = result.error;
          return;
        }
        data = result;
        focus = draw(message);
      } catch {
        if (!dialog.open) return;
        error.textContent = "Studio rules could not be loaded or saved. Try again.";
        if (!data) {
          status.textContent = "";
          focus = button("Retry", () => request(() => api.studio220_state()));
          controls.replaceChildren(focus);
        }
      } finally {
        busy = controls.inert = false;
        if (dialog.open && previous !== close) focus?.focus();
      }
    }

    function editRule(rule, openerButton) {
      const form = element("form", "", "stack");
      const name = field(form, "Rule name", input("text", rule?.name ?? "", {maxLength: 80}));
      const deviceStatus = element("div", "", "small muted");
      deviceStatus.setAttribute("role", "status");
      let devices = [];
      const enableDeviceTypes = [];
      if (typeof api.device_choices220 === "function") {
        const load = button("Load device choices", async () => {
          submit.disabled = load.disabled = true;
          deviceStatus.textContent = "Loading device choices…";
          let timer;
          try {
            const timeout = new Promise((_, reject) => { timer = setTimeout(reject, 8000); });
            const result = await Promise.race([api.device_choices220(), timeout]);
            if (!form.isConnected) return;
            devices = result;
            for (const update of enableDeviceTypes) update();
            deviceStatus.textContent = devices.length ? "Device choices loaded." : "No device choices are available.";
          } catch {
            deviceStatus.textContent = "Device choices could not be loaded. Try again.";
          } finally {
            clearTimeout(timer);
            submit.disabled = load.disabled = false;
          }
        });
        const actions = element("div", "", "acts");
        actions.append(load);
        form.append(actions, deviceStatus);
      }

      function group(legend, rows, choices, minimum, label) {
        const section = element("fieldset", "", "card stack");
        section.append(element("legend", legend));
        const list = element("div", "", "stack");
        const editors = new Map();
        const add = button("Add " + label, () => addRow().focus());
        section.append(list, add);
        form.append(section);

        function buttons() {
          add.hidden = editors.size >= data.rows;
          for (const entry of editors.values()) entry.remove.hidden = editors.size <= minimum;
        }

        function addRow(initial = {kind: choices[0][0]}) {
          const row = element("fieldset", "", "card stack");
          row.append(element("legend", label === "trigger" ? "Trigger" : "Condition"));
          const type = field(row, "Type", select([], ""));
          const details = element("div", "", "stack");
          let read, deviceControl;
          function updateTypes(kind = type.value) {
            type.replaceChildren();
            for (const [id, text] of choices) {
              if (!id.startsWith("device") || devices.length || id === kind || id === initial.kind) {
                type.add(new Option(text, id));
              }
            }
            type.value = kind;
            if (deviceControl) setDevices(deviceControl, deviceControl.value);
          }
          function setDevices(control, saved) {
            control.replaceChildren(new Option("Choose a device", ""));
            if (saved && !devices.some(device => device.id === saved)) {
              control.add(new Option("Saved device (unlisted) · " + saved, saved));
            }
            for (const device of devices) control.add(new Option(device.label, device.id));
            control.value = saved || "";
          }
          function drawFields(saved = {}) {
            details.replaceChildren();
            deviceControl = null;
            const kind = type.value;
            if (kind === "schedule") {
              const time = field(details, "Start time (local)", input("time", timeText(saved.minute ?? 540)));
              const duration = field(details, "Duration in minutes",
                input("number", saved.duration ?? 60, {min: 1, max: 1440, step: 1}));
              const weekdays = element("fieldset", "", "studio220-days");
              weekdays.append(element("legend", "Days of the week"));
              const boxes = days.map((day, index) => checkbox(weekdays, day, saved.days?.includes(index) ?? true));
              details.append(weekdays);
              read = () => {
                const [hour, minute] = time.value.split(":").map(Number);
                return {kind, minute: hour * 60 + minute, duration: duration.valueAsNumber,
                  days: boxes.flatMap((box, index) => box.checked ? [index] : [])};
              };
            } else if (kind.startsWith("device")) {
              deviceControl = field(details, "Device", select([], ""));
              setDevices(deviceControl, saved.value);
              read = () => ({kind, value: deviceControl.value});
            } else {
              const exe = field(details, "Executable name", input("text", saved.value ?? "",
                {maxLength: 255, placeholder: "example.exe"}));
              read = () => ({kind, value: exe.value});
            }
          }
          const update = () => updateTypes();
          const remove = button("Remove " + label, () => {
            const next = row.nextElementSibling || row.previousElementSibling;
            row.remove();
            editors.delete(row);
            enableDeviceTypes.splice(enableDeviceTypes.indexOf(update), 1);
            buttons();
            (next?.querySelector("select") || add).focus();
          });
          updateTypes(initial.kind);
          drawFields(initial);
          type.addEventListener("change", () => {
            updateTypes();
            drawFields(type.value === initial.kind ? initial : {});
          });
          row.append(details, remove);
          list.append(row);
          editors.set(row, {read: () => read(), remove});
          enableDeviceTypes.push(update);
          buttons();
          return type;
        }
        for (const row of rows) addRow(row);
        buttons();
        return () => Array.from(editors.values(), entry => entry.read());
      }

      const triggers = group("When any trigger happens", rule?.triggers ?? [{kind: "app"}], triggerTypes, 1, "trigger");
      const conditions = group("If all conditions hold", rule?.conditions ?? [], conditionTypes, 0, "condition");
      const then = element("fieldset", "", "card stack");
      then.append(element("legend", "Then activate a saved mode"));
      const mode = field(then, "Mode", select([["", "Choose a mode"], ...data.modes.map(value => [value, value])],
        data.modes.includes(rule?.mode) ? rule.mode : ""));
      const priority = field(then, "Priority (0–100, higher wins)", input("number", rule?.priority ?? 0,
        {min: 0, max: 100, step: 1}));
      const enabled = checkbox(then, "Enable this rule", rule?.enabled ?? false);
      const actions = element("div", "", "acts");
      const cancel = button("Cancel", () => {
        error.textContent = "";
        draw();
        const matching = Array.from(controls.querySelectorAll("[data-studio-edit]"))
          .find(node => node.dataset.studioEdit === openerButton.dataset.studioEdit);
        (matching || close).focus();
      });
      const submit = element("button", "Save rule", "btn primary");
      submit.type = "submit";
      submit.hidden = true;
      actions.append(cancel, submit);
      form.append(then, actions);
      form.addEventListener("submit", event => {
        event.preventDefault();
        if (submit.disabled) return;
        const when = triggers();
        if (when.some(row => row.kind === "schedule" && !row.days.length)) {
          error.textContent = "Choose at least one day for each scheduled time.";
          return;
        }
        request(() => api.studio220_save({
          name: name.value.trim(), triggers: when, conditions: conditions(), mode: mode.value,
          enabled: enabled.checked, priority: priority.valueAsNumber
        }, rule?.id ?? null, rule?.revision ?? null), "Rule saved.");
      });
      error.textContent = "";
      controls.replaceChildren(form);
      submit.hidden = false;
      name.focus();
    }

    if (!api?.studio220_state || !api.studio220_save || !api.studio220_remove) {
      status.textContent = "Open Automation Studio in the Lanes desktop app.";
      return;
    }
    status.textContent = "Loading Studio rules…";
    request(() => api.studio220_state());
  }

  return {open};
})();
