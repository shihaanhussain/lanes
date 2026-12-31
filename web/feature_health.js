/* Lanes Health uses the existing app tools for any follow-up. */
(() => {
  let panel;
  const repeatDelay = 30000;
  const bridge = () => window.pywebview?.api;
  const deviceStates = new Map([
    ["present", "The selected device appears in the current device list."],
    ["absent", "The selected device is missing from the current device list. If unexpected, check its power or connection."],
    ["unavailable", "Could not verify the selected device in the current device list."]
  ]);
  const states = new Map([
    ["high", "Possible slowdown"],
    ["normal", "Below review threshold"],
    ["context", "Sign-in context"],
    ["unavailable", "Unavailable"]
  ]);
  function openSectionTool(page, section) {
    shellGo(page, section);
    document.querySelector("#place-back")?.focus();
  }
  function openApps(view) {
    showHogs(view);
    document.querySelector("#hog-view button.on")?.focus();
  }
  const actions = new Map([
    ["cpu", ["Review busy apps", () => openApps("busy")]],
    ["memory", ["Review open apps", () => openApps("all")]],
    ["disk", ["Open Disk space", () => openSectionTool("clean", "Disk space")]],
    ["startup", ["Open Startup apps", () => openSectionTool("settings", "Startup apps")]]
  ]);
  const workingAction = (key) => {
    if (key === "cpu" || key === "memory") return typeof showHogs === "function";
    return typeof shellGo === "function";
  };

  function append(parent, tag, value, className = "") {
    if (typeof value !== "string") throw new Error("Invalid health reading");
    const el = document.createElement(tag);
    el.textContent = value.slice(0, 400);
    el.className = className;
    parent.append(el);
    return el;
  }

  function open() {
    if (panel?.open) return;
    const opener = document.activeElement;
    const dialog = document.createElement("dialog");
    panel = dialog;
    dialog.id = "health210";
    dialog.className = "modal wide";
    dialog.setAttribute("aria-labelledby", "health210-title");
    dialog.setAttribute("aria-describedby", "health210-intro");
    dialog.innerHTML = `
      <div class="card-head">
        <h2 id="health210-title" tabindex="-1" autofocus>Lanes Health</h2>
        <div class="spacer"></div>
        <button class="btn sm" type="button" data-close>Done</button>
      </div>
      <p id="health210-intro" class="small muted">Check while the PC feels slow. A short sample can miss intermittent problems. Readings stay in this panel.</p>
      <button class="btn primary" type="button" data-check hidden>Check now</button>
      <p data-repeat-group hidden><label><input type="checkbox" data-repeat> Repeat every 30 seconds while this panel is visible</label></p>
      <p data-device-group hidden><label>Device to check <select data-device></select></label></p>
      <p class="small" role="status" aria-atomic="true" data-status></p>
      <p class="small" role="status" data-device-status hidden></p>
      <ul data-results aria-label="Health readings" hidden></ul>`;
    const check = dialog.querySelector("[data-check]");
    const repeat = dialog.querySelector("[data-repeat]");
    const repeatGroup = dialog.querySelector("[data-repeat-group]");
    const device = dialog.querySelector("[data-device]");
    const deviceGroup = dialog.querySelector("[data-device-group]");
    const deviceStatus = dialog.querySelector("[data-device-status]");
    const status = dialog.querySelector("[data-status]");
    const results = dialog.querySelector("[data-results]");
    const listeners = new AbortController();
    let checking = false;
    let navigating = false;
    let timer;
    let labels = new Map();
    function ready() {
      const api = bridge();
      repeatGroup.hidden = typeof api?.health220_snapshot !== "function";
      check.hidden = repeatGroup.hidden && typeof api?.health210_snapshot !== "function";
      if (repeatGroup.hidden) stopRepeating();
      if (!checking) status.textContent = check.hidden ? "Local diagnostics are available in the Lanes desktop app." : "";
    }
    function clearTimer() {
      if (timer !== undefined) clearTimeout(timer);
      timer = undefined;
    }
    function stopRepeating() {
      clearTimer();
      repeat.checked = false;
    }
    function schedule() {
      clearTimer();
      if (repeat.checked && !checking && !repeatGroup.hidden && dialog.open && !document.hidden) {
        timer = setTimeout(() => {
          timer = undefined;
          if (repeat.checked && !document.hidden) void sample();
        }, repeatDelay);
      }
    }
    async function loadDevices(api) {
      try {
        const choices = await api.device_choices220();
        if (!dialog.open || !Array.isArray(choices)) return;
        const selected = device.value;
        const next = new Map();
        for (const row of choices) {
          if (typeof row?.id !== "string" || !row.id.length || row.id.length > 512 || [...row.id].length > 256 ||
              typeof row.label !== "string" || !row.label.length || row.label.length > 320 ||
              [...row.label].length > 160 || next.has(row.id)) continue;
          next.set(row.id, row.label);
          if (next.size >= 3073) break;
        }
        // A disconnected device stays selectable for a follow-up check.
        if (selected && labels.has(selected) && !next.has(selected)) next.set(selected, labels.get(selected));
        const counts = new Map();
        for (const label of next.values()) counts.set(label, (counts.get(label) || 0) + 1);
        const options = [Object.assign(document.createElement("option"), { value: "", textContent: "None" })];
        for (const [id, label] of next) {
          const text = counts.get(label) > 1 || label === "None" ? `${label} (${id})` : label;
          options.push(Object.assign(document.createElement("option"), { value: id, textContent: text }));
        }
        labels = next;
        device.replaceChildren(...options);
        device.value = selected;
        deviceGroup.hidden = !next.size;
      } catch {
        // The optional device provider can be absent or unavailable.
      }
    }
    dialog.querySelector("[data-close]").onclick = () => dialog.close();
    dialog.addEventListener("close", () => {
      stopRepeating();
      listeners.abort();
      dialog.remove();
      if (!navigating && !panel?.open) opener?.focus({ preventScroll: true });
      if (panel === dialog) panel = null;
    }, { once: true });
    window.addEventListener("pywebviewready", ready, { signal: listeners.signal });
    window.addEventListener("pagehide", stopRepeating, { signal: listeners.signal });
    document.addEventListener?.("visibilitychange", () => {
      if (document.hidden) stopRepeating();
    }, { signal: listeners.signal });
    repeat.onchange = schedule;
    device.onchange = () => { deviceStatus.hidden = true; };
    ready();
    async function sample(loadChoices = false) {
      if (checking || check.hidden || !dialog.open) return;
      clearTimer();
      checking = true;
      check.setAttribute("aria-disabled", "true");
      results.hidden = true;
      results.replaceChildren();
      deviceStatus.hidden = true;
      status.textContent = "Checking the PC…";
      try {
        const api = bridge();
        const deviceId = deviceGroup.hidden ? "" : device.value;
        const report = typeof api?.health220_snapshot === "function"
          ? await api.health220_snapshot(deviceId)
          : await api.health210_snapshot();
        if (!dialog.open) return;
        if (report.status === "busy") {
          status.textContent = "A check is already running. Try again in a moment.";
          return;
        }
        if (report.status !== "ok" || !Array.isArray(report.rows) || report.rows.length > 29) {
          throw new Error("Invalid health report");
        }
        for (const row of report.rows) {
          const item = document.createElement("li");
          const heading = append(item, "h3", row.label);
          append(heading, "span", states.get(row.state), "pill");
          append(item, "p", row.evidence);
          if (row.advice) append(item, "p", row.advice, "small muted");
          const action = actions.get(row.action);
          if (action && workingAction(row.action)) {
            const button = append(item, "button", action[0], "btn sm");
            button.type = "button";
            button.onclick = () => {
              navigating = true;
              dialog.close();
              action[1]();
            };
          }
          results.append(item);
        }
        const count = report.rows.filter(row => row.state === "high").length;
        const partial = report.rows.some(row => row.state === "unavailable");
        status.textContent = count
          ? (count === 1 ? "One possible slowdown found." : `${count} possible slowdowns found.`)
          : report.rows.some(row => row.state === "normal") ? "No high readings in this sample."
            : "Could not assess CPU, memory or disk pressure.";
        if (partial) status.textContent += " Some readings were unavailable.";
        if (deviceId && device.value === deviceId) {
          deviceStatus.textContent = deviceStates.get(report.device) || deviceStates.get("unavailable");
          deviceStatus.hidden = false;
        }
        results.hidden = false;
        check.textContent = "Check again";
      } catch {
        if (dialog.open) status.textContent = "The check could not finish. Try again.";
      } finally {
        const api = bridge();
        if (loadChoices && dialog.open && !repeatGroup.hidden && typeof api?.device_choices220 === "function") {
          await loadDevices(api);
        }
        checking = false;
        check.removeAttribute("aria-disabled");
        schedule();
      }
    }
    check.onclick = () => sample(true);
    document.body.append(dialog);
    dialog.showModal();
  }

  window.Lanes210_health = { open };
  window.Lanes220_health = window.Lanes210_health;
})();
