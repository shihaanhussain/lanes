/* Local work environments. Worksets and navigation are independent. */
window.Lanes210_workspace = (() => {
  "use strict";
  const methods = ["state", "pick", "save", "remove", "launch"];
  const available = () => methods.every(name => typeof api?.["workspace210_" + name] === "function");
  const request = (name, ...args) => api["workspace210_" + name](...args);
  const button = (action, label, style = "") =>
    `<button type="button" class="btn ${style}" data-workspace210="${action}">${label}</button>`;
  const option = (value, label, selected) =>
    `<option value="${esc(value)}"${value === selected ? " selected" : ""}>${esc(label)}</option>`;

  const retries = new Map();

  async function open() {
    if (!available() || $(".workspace210-bg")) return;
    const bg = document.createElement("div");
    bg.className = "modal-bg workspace210-bg";
    bg.innerHTML = `<section class="modal wide workspace210-dialog" role="dialog" aria-labelledby="workspace210-title">
      <header class="row"><h2 id="workspace210-title">Lanes Workspaces</h2><span class="spacer"></span>${button("close", "Close")}</header>
      <p class="small" role="status">Loading workspaces…</p>
      <div class="workspace210-body"></div>
    </section>`;
    const body = $(".workspace210-body", bg);
    const status = $("[role=status]", bg);
    const close = $('[data-workspace210="close"]', bg);
    let state, editing, apps, busy = false;
    const dismiss = () => { if (!busy) unmount(); };
    const unmount = mountModal(bg, dismiss, close);
    close.onclick = dismiss;

    function act(task, progress = "") {
      if (busy) return;
      busy = true;
      const focused = document.activeElement;
      body.inert = true;
      close.setAttribute("aria-disabled", "true");
      status.textContent = progress;
      return (async () => {
        try {
          await task();
        } catch (error) {
          status.textContent = error?.message || "The workspace action could not finish.";
        } finally {
          busy = false;
          close.removeAttribute("aria-disabled");
          body.inert = false;
          const target = focused?.isConnected && bg.contains(focused) && !focused.hidden
            ? focused : $("input, button", body) || close;
          target.focus();
        }
      })();
    }

    const layoutName = id => state.layouts.find(row => row.id === id)?.name;
    function blocked(row) {
      if (row.apps.some(app => !app.picked)) return "Pick the executables again before launching.";
      if (row.layout && !layoutName(row.layout)) return "The saved window layout is unavailable.";
      if (row.mode && !state.modes.includes(row.mode)) return "The saved activity mode is unavailable.";
      if (row.layout && row.mode && state.layouts.some(item => item.automatic && item.mode === row.mode)) {
        return "The selected activity mode already applies a window layout.";
      }
      return "";
    }

    function list() {
      editing = null;
      apps = null;
      body.innerHTML = `<div class="workspace210-actions">${state.workspaces.length < state.workspace_limit ? button("new", "New workspace", "primary") : ""}
        ${button("refresh", "Refresh")}</div>
        ${state.workspaces.map(row => {
          const unavailable = blocked(row);
          return `<article class="workspace210-item" aria-label="${esc(row.name)}" data-workspace210-id="${esc(row.id)}">
            <h3>${esc(row.name)}</h3>
            ${row.apps.length ? `<ul>${row.apps.map(app => `<li>${esc(app.path)}</li>`).join("")}</ul>` : ""}
            ${row.layout ? `<p class="small">Window layout · ${esc(layoutName(row.layout) || "Unavailable")}</p>` : ""}
            ${row.mode ? `<p class="small">Activity mode · ${esc(row.mode)}</p>` : ""}
            ${unavailable ? `<p class="small">${esc(unavailable)}</p>` : ""}
            <div class="workspace210-actions">
              ${unavailable ? "" : button("launch", "Launch workspace", "primary")}
              ${retries.get(row.id) === row.revision && layoutName(row.layout) ? button("layout", "Apply layout again") : ""}
              ${button("edit", "Edit")}${button("remove", "Remove")}
            </div>
          </article>`;
        }).join("") || '<p class="small muted">No workspaces saved.</p>'}`;
    }

    function appList() {
      const pick = $('[data-workspace210="pick"]', body);
      pick.hidden = apps.length >= state.app_limit && apps.every(app => app.picked);
      const items = $(".workspace210-apps", body);
      items.innerHTML = apps.map((app, index) => `<li>
        <span>${esc(app.path)}${app.picked ? "" : " · Pick again"}</span>
        <button type="button" class="btn sm" data-workspace210="unpick" data-index="${index}"
          aria-label="Remove ${esc(app.path)}">Remove</button></li>`).join("");
    }

    function edit(row) {
      editing = row || { id: "", revision: "", name: "", layout: "", mode: "", apps: [] };
      apps = [...editing.apps];
      const { name, layout, mode } = editing;
      body.innerHTML = `<form>
        <label class="lbl">Workspace name<input class="field" name="name" maxlength="60" value="${esc(name)}" required></label>
        <label class="lbl">Window layout<select class="field" name="layout">
          ${option("", "Keep current layout", layout)}
          ${layout && !layoutName(layout) ? option(layout, "Unavailable layout", layout) : ""}
          ${state.layouts.map(row => option(row.id, row.name, layout)).join("")}
        </select></label>
        <label class="lbl">Activity mode<select class="field" name="mode">
          ${option("", "Keep current mode", mode)}
          ${mode && !state.modes.includes(mode) ? option(mode, "Unavailable mode", mode) : ""}
          ${state.modes.map(name => option(name, name, mode)).join("")}
        </select></label>
        <fieldset><legend>Apps</legend>
          <ul class="workspace210-apps"></ul>
          ${button("pick", "Pick executable…")}
        </fieldset>
        <div class="workspace210-actions">
          <button class="btn primary" type="submit">Save workspace</button>
          ${button("cancel", "Cancel")}
        </div>
      </form>`;
      appList();
      $("input", body).focus();
    }

    async function refresh() {
      state = await request("state");
      for (const [id, revision] of retries) {
        if (!state.workspaces.some(row => row.id === id && row.revision === revision)) retries.delete(id);
      }
      list();
    }

    body.addEventListener("submit", event => {
      event.preventDefault();
      if (!editing || !event.isTrusted) return;
      const fields = new FormData(event.target);
      act(async () => {
        await request("save", {
          id: editing.id, revision: editing.revision, name: fields.get("name"),
          layout: fields.get("layout"), mode: fields.get("mode"), apps: apps.map(app => app.id)
        });
        await refresh();
        status.textContent = "Workspace saved.";
      }, "Saving workspace…");
    });

    body.addEventListener("click", event => {
      const control = event.target.closest("button[data-workspace210]");
      if (!control || busy || !event.isTrusted) return;
      const action = control.dataset.workspace210;
      const row = state?.workspaces.find(item => item.id === control.closest("article")?.dataset.workspace210Id);
      if (action === "refresh") return act(refresh, "Loading workspaces…");
      if (action === "new" || action === "edit") {
        status.textContent = "";
        return edit(row);
      }
      if (action === "cancel") {
        status.textContent = "";
        list();
        return $("button", body).focus();
      }
      if (action === "unpick") {
        const next = Number(control.dataset.index);
        apps.splice(next, 1);
        appList();
        ($$(".workspace210-apps button", body)[next] || $('[data-workspace210="pick"]', body)).focus();
        return;
      }
      if (action === "pick") return act(async () => {
        const app = await request("pick", apps.map(item => item.id));
        if (!app) return;
        const match = apps.findIndex(item => item.path.toLowerCase() === app.path.toLowerCase());
        if (match >= 0) apps[match] = app;
        else if (apps.length < state.app_limit) apps.push(app);
        else {
          status.textContent = "Remove an app before adding another.";
          return;
        }
        appList();
      });
      if (!row) return;
      if (action === "remove") return act(async () => {
        await request("remove", row.id, row.revision);
        await refresh();
        status.textContent = "Workspace removed.";
      }, "Removing workspace…");
      if (action === "launch" || action === "layout") return act(async () => {
        const result = await request("launch", row.id, row.revision, action === "layout");
        if (row.layout && result !== "Cancelled.") retries.set(row.id, row.revision);
        list();
        status.textContent = result;
      }, action === "launch" ? "Launching workspace…" : "Applying window layout…");
    });

    // A transient bridge error still leaves a usable refresh and close action.
    body.innerHTML = button("refresh", "Refresh");
    await act(refresh, "Loading workspaces…");
  }
  return { available, open };
})();
