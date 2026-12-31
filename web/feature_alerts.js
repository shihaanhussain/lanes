/* Notification Centre (MIT). All destinations are existing Lanes tools. */
(() => {
  "use strict";

  const bridge = () => window.pywebview?.api;
  const available = () => typeof bridge()?.alerts220_snapshot === "function";
  const groups = new Map([
    ["alert", "Alerts"],
    ["failure", "Failures"],
    ["recommendation", "Recommendations"],
    ["pending", "Pending actions"]
  ]);
  const states = new Map([["unread", "Unread"], ["read", "Read"], ["dismissed", "Dismissed"]]);
  let panel;

  function section(page, name) {
    if (typeof shellGo !== "function" || !document.querySelector("#v-" + page)) return;
    return () => {
      shellGo(page, name);
      document.querySelector("#place-back")?.focus();
    };
  }

  function apps(view) {
    if (typeof showHogs !== "function" || !document.querySelector("#v-memory")) return;
    return () => {
      showHogs(view);
      document.querySelector("#hog-view button.on")?.focus();
    };
  }

  const links = new Map([
    ["drive", ["Open Drive health", () => section("clean", "Drive health")]],
    ["disk", ["Open Disk space", () => section("clean", "Disk space")]],
    ["startup", ["Open Startup apps", () => section("settings", "Startup apps")]],
    ["cpu", ["Review busy apps", () => apps("busy")]],
    ["memory", ["Review open apps", () => apps("all")]],
    ["recovery", ["Open Recovery Centre", () => typeof bridge()?.recovery210_snapshot === "function" &&
      window.Lanes210_recovery?.open]],
    ["devices", ["Open Device Centre", () => typeof bridge()?.devices210_read === "function" &&
      window.Lanes210_devices?.open]],
    ["copy", ["Open Copy & backup", () => typeof fxPower === "function" &&
      typeof bridge()?.power_state === "function" && (() => fxPower())]]
  ]);

  function node(tag, text, className) {
    const el = document.createElement(tag);
    el.textContent = text;
    if (className) el.className = className;
    return el;
  }

  function button(text, action) {
    const el = node("button", text, "btn sm");
    el.type = "button";
    el.onclick = action;
    return el;
  }

  function open() {
    if (!available() || panel?.open) return;
    const opener = document.activeElement;
    const dialog = node("dialog", "", "modal wide alerts220");
    panel = dialog;
    dialog.setAttribute("aria-labelledby", "alerts220-title");
    dialog.setAttribute("aria-describedby", "alerts220-intro");
    dialog.innerHTML = `
      <div class="card-head">
        <h2 id="alerts220-title" tabindex="-1" autofocus>Notification Centre</h2>
        <div class="spacer"></div>
        <button type="button" class="btn sm" data-close>Close</button>
      </div>
      <p id="alerts220-intro" class="small muted">Check local Lanes records and take a short health sample.</p>
      <div class="alerts220-actions">
        <button type="button" class="btn primary" data-check>Check now</button>
        <label data-filter hidden><input type="checkbox" data-dismissed> Show dismissed</label>
      </div>
      <p class="small" role="status" aria-atomic="true"></p>
      <div class="stack" data-results></div>`;
    const check = dialog.querySelector("[data-check]");
    const filter = dialog.querySelector("[data-filter]");
    const dismissed = dialog.querySelector("[data-dismissed]");
    const status = dialog.querySelector('[role="status"]');
    const results = dialog.querySelector("[data-results]");
    let busy = false;
    let navigating = false;
    let rows = [];
    let missing = [];

    dialog.querySelector("[data-close]").onclick = () => dialog.close();
    dialog.addEventListener("close", () => {
      dialog.remove();
      if (panel === dialog) {
        panel = null;
        if (!navigating) opener?.focus({ preventScroll: true });
      }
    }, { once: true });

    function render(focusId, message = "") {
      results.replaceChildren();
      const hiddenCount = rows.filter(row => row.state === "dismissed").length;
      filter.hidden = hiddenCount === 0;
      if (filter.hidden) dismissed.checked = false;
      let focus;
      let visibleCount = 0;
      for (const [kind, name] of groups) {
        const visible = rows.filter(row => row.kind === kind && (dismissed.checked || row.state !== "dismissed"));
        if (!visible.length) continue;
        visibleCount += visible.length;
        const group = node("section", "");
        group.append(node("h3", name));
        const list = node("ul", "", "alerts220-list");
        for (const row of visible) {
          const item = node("li", "", "card");
          const heading = node("h4", row.title);
          heading.tabIndex = -1;
          if (row.id === focusId) focus = heading;
          item.append(heading, node("p", states.get(row.state), "pill"));
          if (typeof row.end === "number" && row.end > 0 && row.end < 253402300800) {
            item.append(node("p", new Date(row.end * 1000).toLocaleString(), "small muted"));
          }
          item.append(node("p", row.detail));
          const actions = node("div", "", "alerts220-actions");
          const link = links.get(row.target);
          const navigate = link?.[1]();
          if (typeof navigate === "function") {
            actions.append(button(link[0], () => {
              navigating = true;
              dialog.close();
              navigate();
            }));
          }
          if (typeof bridge()?.alerts220_set_state === "function" && !missing.includes("local state")) {
            if (row.state === "dismissed") {
              actions.append(button("Restore to list", () => change(row, "unread")));
            } else {
              actions.append(
                row.state === "unread" ? button("Mark as read", () => change(row, "read"))
                  : button("Mark as unread", () => change(row, "unread")),
                button("Dismiss", () => change(row, "dismissed"))
              );
            }
          }
          item.append(actions);
          list.append(item);
        }
        group.append(list);
        results.append(group);
      }
      const summary = visibleCount ? `${visibleCount} ${visibleCount === 1 ? "notification" : "notifications"} shown.`
        : hiddenCount ? "All current notifications are dismissed."
          : missing.length ? "No notifications in the available evidence." : "No current notifications.";
      status.textContent = [message, summary, missing.length ? `Could not read ${missing.join(", ")}.` : ""]
        .filter(Boolean).join(" ");
      if (focusId) (focus || (filter.hidden ? check : dismissed)).focus();
    }

    async function change(row, state) {
      if (busy || !dialog.open) return;
      busy = true;
      status.textContent = "Saving…";
      try {
        const response = await bridge().alerts220_set_state(row.id, state);
        if (!dialog.open) return;
        if (response?.status !== "ok" || response.state !== state) throw new Error("State unavailable");
        row.state = state;
        render(row.id, state === "dismissed" ? "Notification dismissed."
          : state === "read" ? "Notification marked as read." : "Notification marked as unread.");
      } catch {
        if (dialog.open) status.textContent = "Could not save the change. Try again.";
      } finally {
        busy = false;
      }
    }

    dismissed.onchange = () => render();
    check.onclick = async () => {
      if (busy || !dialog.open) return;
      busy = true;
      check.setAttribute("aria-disabled", "true");
      status.textContent = "Checking local evidence…";
      try {
        const report = await bridge().alerts220_snapshot();
        if (!dialog.open) return;
        if (report?.status === "busy") {
          status.textContent = "A check is already running. Try again in a moment.";
          return;
        }
        if (report?.status !== "ok" || !Array.isArray(report.rows) ||
            !Array.isArray(report.unavailable) || report.unavailable.length > 4) {
          throw new Error("Invalid notifications");
        }
        const ids = new Set();
        rows = report.rows.filter(row => row && typeof row.id === "string" && row.id.length === 32 &&
          /^[0-9a-f]{32}$/.test(row.id) && !ids.has(row.id) && groups.has(row.kind) &&
          states.has(row.state) && typeof row.title === "string" && row.title.length <= 120 &&
          typeof row.detail === "string" && row.detail.length <= 800 && ids.add(row.id));
        missing = [...new Set(report.unavailable.filter(name =>
          ["recovery", "Lanes Health", "device events", "local state"].includes(name)))];
        render();
        check.textContent = "Check again";
      } catch {
        if (dialog.open) status.textContent = "The check could not finish. Try again.";
      } finally {
        busy = false;
        check.removeAttribute("aria-disabled");
      }
    };

    document.body.append(dialog);
    dialog.showModal();
  }

  window.Lanes220_alerts = Object.freeze({ open, available });
})();
