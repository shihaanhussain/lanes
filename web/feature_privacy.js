/* Local privacy review. Changes are made by the user in Windows Settings. */
window.Lanes210_privacy = (() => {
  "use strict";
  let active;

  function node(tag, text, className) {
    const element = document.createElement(tag);
    element.textContent = text;
    if (className) element.className = className;
    return element;
  }

  function button(text, action) {
    const element = node("button", text, "btn sm");
    element.type = "button";
    element.addEventListener("click", action);
    return element;
  }

  function open() {
    if (active?.open) return;
    let bridge;
    const dialog = node("dialog", "", "modal-top");
    const backdrop = node("div", "", "modal-bg");
    const panel = node("div", "", "modal");
    const header = node("div", "", "card-head");
    const title = node("h2", "Privacy Dashboard");
    const status = node("p", "", "small");
    const results = node("div", "");
    const settingsStatus = node("p", "", "small");
    title.id = "privacy210-title";
    dialog.setAttribute("aria-labelledby", title.id);
    status.setAttribute("role", "status");
    settingsStatus.setAttribute("role", "status");
    const close = button("Done", () => dialog.close());
    close.autofocus = true;
    header.append(title, node("div", "", "spacer"), close);
    panel.append(header, status, settingsStatus, results);
    backdrop.append(panel);
    dialog.append(backdrop);

    let launching = false;
    function settingsButton(label, key) {
      return button(label, async event => {
        if (launching) return;
        const control = event.currentTarget;
        launching = true;
        control.setAttribute("aria-disabled", "true");
        settingsStatus.textContent = "Opening Windows Settings…";
        try {
          const opened = await bridge.privacy210_open_settings(key);
          if (!opened) throw new Error();
          settingsStatus.textContent = "Refresh after making changes in Windows.";
        } catch {
          settingsStatus.textContent = "Windows Settings could not be opened.";
        } finally {
          launching = false;
          control.removeAttribute("aria-disabled");
        }
      });
    }

    const states = new Map();
    const entries = node("div", "");
    let hasReading = false;
    function buildControls() {
      const permissions = node("section", "");
      permissions.append(node("h3", "App permissions"),
        node("p", "These are saved choices for your Windows account. Device policy and per-app permissions can differ.", "small"));
      for (const [key, label] of [
        ["camera", "Camera"], ["microphone", "Microphone"], ["location", "Location"],
        ["contacts", "Contacts"], ["calendar", "Calendar"], ["app-diagnostics", "App diagnostics"]
      ]) {
        const state = node("span", "Check in Windows");
        states.set(key, state);
        const row = node("div", "", "toolrow");
        row.append(node("strong", label), state, node("span", "", "spacer"),
          settingsButton(`Review ${label}`, key));
        permissions.append(row);
      }

      const startup = node("section", "");
      startup.append(node("h3", "Startup behaviour"),
        node("p", "These apps are registered to start at sign-in. Windows Startup settings shows more apps and lets you switch them on or off.", "small"),
        settingsButton("Open Startup settings", "startup"));
      startup.append(entries);
      const settings = node("section", "");
      const links = node("div", "", "toolrow");
      links.append(settingsButton("General privacy", "general"), settingsButton("Diagnostics & feedback", "diagnostics"));
      settings.append(node("h3", "Windows privacy settings"), links);
      results.replaceChildren(permissions, startup, settings);
    }

    function render(report) {
      const values = new Map(report.permissions.map(item => [item.key, item.state]));
      const details = node("div", "");
      if (report.startup.incomplete) details.append(node("p", "Some startup entries could not be listed.", "small"));
      if (report.startup.entries.length) {
        const list = node("ul", "");
        list.style.overflowWrap = "anywhere";
        for (const row of report.startup.entries) {
          const item = node("li", "");
          const name = node("bdi", row.name.replace(/[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]/gu, "�"));
          item.append(name, node("span", ` · ${row.source} · ${row.state}`));
          list.append(item);
        }
        details.append(list);
      } else if (!report.startup.incomplete) {
        details.append(node("p", "No sign-in entries in the registry locations checked.", "small"));
      }

      entries.replaceChildren(details);
      for (const [key, state] of states) state.textContent = values.get(key) || "Check in Windows";
      hasReading = true;
    }

    let reading = false;
    const refresh = button("Refresh", async () => {
      if (reading) return;
      reading = true;
      refresh.setAttribute("aria-disabled", "true");
      status.textContent = "Reading local Windows settings…";
      try {
        const report = await bridge.privacy210_snapshot();
        if (!dialog.open) return;
        render(report);
        if (!launching) settingsStatus.textContent = "";
        status.textContent = "Local Windows settings refreshed.";
      } catch {
        status.textContent = hasReading
          ? "Refresh failed. Showing the previous reading." : "Local Windows settings could not be read.";
      } finally {
        reading = false;
        refresh.removeAttribute("aria-disabled");
      }
    });

    dialog.addEventListener("close", () => {
      window.removeEventListener("pywebviewready", connect);
      dialog.remove();
      if (active === dialog) active = undefined;
    }, { once: true });
    document.body.append(dialog);
    active = dialog;
    dialog.showModal();
    function connect() {
      if (!dialog.open || bridge) return;
      const api = window.pywebview?.api;
      if (typeof api?.privacy210_open_settings !== "function") {
        status.textContent = "Open this dashboard in the Lanes desktop app to read Windows settings.";
        return;
      }
      bridge = api;
      buildControls();
      if (typeof bridge.privacy210_snapshot === "function") {
        header.insertBefore(refresh, close);
        refresh.click();
      } else {
        status.textContent = "Local Windows settings could not be read.";
      }
    }
    window.addEventListener("pywebviewready", connect);
    connect();
  }

  return { open };
})();
