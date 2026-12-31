/* Recovery Centre reads the local bridge only when opened or refreshed. */
(() => {
  const pendingLabels = new Map([
    ["mode", "Windows settings or processes from a previous mode need attention."],
    ["mouse", "Mouse settings are waiting to be restored."],
    ["audio", "Audio settings are waiting to be restored."],
    ["display", "A display refresh-rate change is still in progress or awaiting recovery."]
  ]);
  const copyLabels = new Map([
    ["Interrupted", "The last copy or folder backup was interrupted."],
    ["Paused", "The last copy or folder backup was paused."],
    ["Stopped", "The last copy or folder backup stopped with an error."]
  ]);
  const sources = new Map([
    ["engine", "engine recovery records"], ["database", "activity and session records"], ["backups", "backup inventory"]
  ]);

  function open() {
    const existing = document.getElementById("recovery210");
    if (existing) return;

    const dialog = document.createElement("dialog");
    dialog.id = "recovery210";
    dialog.className = "modal";
    dialog.setAttribute("aria-labelledby", "recovery210-title");
    dialog.innerHTML = `<div class="card-head">
      <h2 id="recovery210-title">Recovery Centre 2.0</h2><div class="spacer"></div>
      <button type="button" class="btn ghost" data-close autofocus>Close</button>
    </div>
    <p class="small muted" role="status"></p>
    <div class="stack" data-results></div>
    <div class="acts"><button type="button" class="btn" data-refresh hidden>Refresh</button></div>`;
    const status = dialog.querySelector('[role="status"]');
    const results = dialog.querySelector("[data-results]");
    const refresh = dialog.querySelector("[data-refresh]");
    const close = dialog.querySelector("[data-close]");
    let disposeBackup;
    close.onclick = () => dialog.close();
    dialog.addEventListener("close", () => { disposeBackup?.(); dialog.remove(); }, { once: true });

    function section(title, rows, empty) {
      const card = document.createElement("section");
      card.className = "card";
      const heading = document.createElement("h3");
      heading.textContent = title;
      card.append(heading);
      const body = document.createElement(rows.length ? "ul" : "p");
      if (rows.length) {
        for (const row of rows) {
          const item = document.createElement("li");
          item.textContent = row;
          body.append(item);
        }
      } else {
        body.textContent = empty;
      }
      card.append(body);
      results.append(card);
      return card;
    }

    function action(card, label, run) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "btn sm ghost";
      button.textContent = label;
      button.onclick = () => {
        dialog.close();
        run();
      };
      card.append(button);
    }

    function reveal(page, target) {
      shellGo(page);
      if (typeof revealSection === "function") revealSection(target);
      target.focus();
    }

    function render(data) {
      const unavailable = new Set(data.unavailable);
      const interrupted = [];
      const copy = copyLabels.get(data.interrupted_copy);
      if (copy) interrupted.push(copy);
      if (data.interrupted_mode) interrupted.push("A Lanes mode was interrupted. Check pending changes below.");
      const operations = section("Interrupted operations", interrupted,
        unavailable.has("engine") || unavailable.has("database") ? "Records are incomplete." : "No interrupted operations recorded.");
      if (copy && typeof fxPower === "function" && typeof api?.power_state === "function") {
        action(operations, "Open Copy & backup", () => fxPower());
      }

      const failures = data.failures.slice(0, 25).map(({ end, count }) => {
        const date = end ? new Date(end * 1000).toLocaleString() : "Undated session";
        return `${date} · ${count} ${count === 1 ? "change" : "changes"} left unrestored when the mode ended`;
      });
      section("Failed restores", failures, unavailable.has("database") ?
        "Session records are unavailable." : "No failed restores in the last 25 mode sessions.");

      const pending = data.pending.map(key => pendingLabels.get(key)).filter(Boolean);
      const changes = section("Pending changes", pending,
        unavailable.has("engine") || unavailable.has("database") ? "Records are incomplete." : "No pending changes recorded.");
      const mouse = document.querySelector("#slot-retry");
      if (data.pending.includes("mouse") && typeof shellGo === "function" && mouse) {
        action(changes, "Open mouse recovery controls", () => reveal("mouse", mouse));
      }
      const audio = document.querySelector("#audio-refresh");
      if (data.pending.includes("audio") && typeof shellGo === "function" && audio) {
        action(changes, "Open audio recovery controls", () => reveal("pc", audio));
      }

      const backups = data.backups.slice(0, 25).map(({ name, kind }) =>
        `${name} · ${kind === "safety" ? "Before restore" : "Automatic"}`);
      const inventory = section("Backups", backups, unavailable.has("backups") ?
        "Backup inventory is unavailable." : "No local database backups found.");
      if (data.more_backups) {
        const note = document.createElement("p");
        note.textContent = "The list is limited. See Backup settings for the backups folder.";
        inventory.append(note);
      }
      const backupFolder = document.querySelector("#bk-folder");
      if (typeof shellGo === "function" && backupFolder) {
        action(inventory, "Open Backup settings", () => reveal("settings", backupFolder));
      }
      if (typeof fxRecover === "function" && typeof api?.power_pick === "function"
          && typeof api.pick_folder === "function" && typeof api.power_recover === "function"
          && typeof api.power_recover_stop === "function") {
        action(inventory, "Find a file in a folder backup…", () => fxRecover());
      }

      disposeBackup = window.Lanes220_recovery?.mount(inventory, data, busy => {
        refresh.disabled = busy;
      });

      const missing = [...unavailable].map(key => sources.get(key)).filter(Boolean);
      status.textContent = missing.length ? `Could not read ${missing.join(", ")}.` : "Recovery details updated.";
    }

    async function load() {
      disposeBackup?.();
      disposeBackup = undefined;
      results.replaceChildren();
      status.textContent = "Checking recovery records…";
      refresh.setAttribute("aria-disabled", "true");
      try {
        const data = await api.recovery210_snapshot();
        if (dialog.open) render(data);
      } catch {
        if (dialog.open) {
          results.replaceChildren();
          status.textContent = "Could not read recovery records. Try refreshing.";
        }
      } finally {
        refresh.removeAttribute("aria-disabled");
      }
    }

    document.body.append(dialog);
    dialog.showModal();
    if (typeof api?.recovery210_snapshot !== "function") {
      status.textContent = "Recovery records are available when connected to Lanes.";
      return;
    }
    refresh.hidden = false;
    refresh.onclick = () => {
      if (!refresh.disabled && !refresh.hasAttribute("aria-disabled")) load();
    };
    load();
  }

  window.Lanes210_recovery = Object.freeze({ open });
})();
