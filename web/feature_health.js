/* Lanes Health uses the existing app tools for any follow-up. */
(() => {
  let panel;
  const bridge = () => window.pywebview?.api;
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
      <p id="health210-intro" class="small muted">Check while the PC feels slow. A short sample can miss intermittent problems. The check only reads local diagnostics.</p>
      <button class="btn primary" type="button" data-check hidden>Check now</button>
      <p class="small" role="status" aria-atomic="true" data-status></p>
      <ul data-results aria-label="Health readings" hidden></ul>`;
    const check = dialog.querySelector("[data-check]");
    const status = dialog.querySelector("[data-status]");
    const results = dialog.querySelector("[data-results]");
    const listeners = new AbortController();
    let checking = false;
    let navigating = false;
    function ready() {
      check.hidden = typeof bridge()?.health210_snapshot !== "function";
      status.textContent = check.hidden ? "Local diagnostics are available in the Lanes desktop app." : "";
    }
    dialog.querySelector("[data-close]").onclick = () => dialog.close();
    dialog.addEventListener("close", () => {
      listeners.abort();
      dialog.remove();
      if (!navigating && !panel?.open) opener?.focus({ preventScroll: true });
      if (panel === dialog) panel = null;
    }, { once: true });
    window.addEventListener("pywebviewready", ready, { signal: listeners.signal });
    ready();
    check.onclick = async () => {
      if (checking || check.hidden || !dialog.open) return;
      checking = true;
      check.setAttribute("aria-disabled", "true");
      results.hidden = true;
      results.replaceChildren();
      status.textContent = "Checking the PC…";
      try {
        const report = await bridge().health210_snapshot();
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
        results.hidden = false;
        check.textContent = "Check again";
      } catch {
        if (dialog.open) status.textContent = "The check could not finish. Try again.";
      } finally {
        checking = false;
        check.removeAttribute("aria-disabled");
      }
    };
    document.body.append(dialog);
    dialog.showModal();
  }

  window.Lanes210_health = { open };
})();
