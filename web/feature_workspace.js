/* Local work environments. Worksets and navigation are independent. */
window.Lanes210_workspace = (() => {
  "use strict";
  const methods = ["state", "pick", "save", "remove", "launch"];
  const available = () => methods.every(name => typeof api?.["workspace210_" + name] === "function");
  const request = (name, ...args) => api["workspace210_" + name](...args);
  const plusAvailable = () => available()
    && ["workspace220_pick_folder", "workspace220_restore"]
      .every(name => typeof api?.[name] === "function");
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
      <header class="row"><h2 id="workspace210-title">${plusAvailable() ? "Workspace Plus" : "Lanes Workspaces"}</h2><span class="spacer"></span>${button("close", "Close")}</header>
      <p class="small" role="status">Loading workspaces…</p>
      <div class="workspace210-body"></div>
    </section>`;
    const body = $(".workspace210-body", bg);
    const status = $("[role=status]", bg);
    const close = $('[data-workspace210="close"]', bg);
    const plus = plusAvailable();
    let state, editing, restoring, apps, folders, choices = [], busy = false;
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
    const deviceLabel = id => choices.find(choice => choice.id === id)?.label || `Unavailable device · ${id}`;
    const hasFiles = row => row.apps.length || row.folders?.length;
    const canRestore = row => hasFiles(row) || layoutName(row.layout) || state.modes.includes(row.mode);
    function blocked(row) {
      if (row.apps.some(app => !app.picked)) return "Pick the executables again before launching.";
      if (plus && row.folders?.some(folder => !folder.picked)) return "Pick the folders again before restoring.";
      if (plus) return "";
      if (row.layout && !layoutName(row.layout)) return "The saved window layout is unavailable.";
      if (row.mode && !state.modes.includes(row.mode)) return "The saved activity mode is unavailable.";
      if (row.layout && row.mode && state.layouts.some(item => item.automatic && item.mode === row.mode)) {
        return "The selected activity mode already applies a window layout.";
      }
      return "";
    }

    function list() {
      editing = restoring = null;
      apps = folders = null;
      body.innerHTML = `<div class="workspace210-actions">${state.workspaces.length < state.workspace_limit ? button("new", "New workspace", "primary") : ""}
        ${button("refresh", "Refresh")}</div>
        ${state.workspaces.map(row => {
          const unavailable = blocked(row);
          const files = plus ? [...row.apps, ...(row.folders || [])] : row.apps;
          return `<article class="workspace210-item" aria-label="${esc(row.name)}" data-workspace210-id="${esc(row.id)}">
            <h3>${esc(row.name)}</h3>
            ${files.length ? `<ul>${files.map(file => `<li>${esc(file.path)}</li>`).join("")}</ul>` : ""}
            ${plus && row.devices?.length ? `<p class="small">Preferred devices · ${row.devices.map(id => esc(deviceLabel(id))).join(", ")}</p>` : ""}
            ${row.layout ? `<p class="small">Window layout · ${esc(layoutName(row.layout) || "Unavailable")}</p>` : ""}
            ${row.mode ? `<p class="small">Activity mode · ${esc(row.mode)}</p>` : ""}
            ${unavailable ? `<p class="small">${esc(unavailable)}</p>` : ""}
            <div class="workspace210-actions">
              ${unavailable || (plus && !canRestore(row)) ? "" :
                button(plus ? "preview" : "launch", plus ? "Restore workspace" : "Launch workspace", "primary")}
              ${retries.get(row.id) === row.revision && layoutName(row.layout) ? button("layout", "Apply layout again") : ""}
              ${button("edit", "Edit")}${button("remove", "Remove")}
            </div>
          </article>`;
        }).join("") || '<p class="small muted">No workspaces saved.</p>'}`;
    }

    function fileList(kind, files, limit) {
      const pick = $(`[data-workspace210="pick${kind}"]`, body);
      pick.hidden = files.length >= limit && files.every(file => file.picked);
      const items = $(`.workspace210-${kind || "app"}s`, body);
      items.innerHTML = files.map((file, index) => `<li>
        <span>${esc(file.path)}${file.picked ? "" : " · Pick again"}</span>
        <button type="button" class="btn sm" data-workspace210="unpick${kind}" data-index="${index}"
          aria-label="Remove ${esc(file.path)}">Remove</button></li>`).join("");
    }

    function devicesForm(selected) {
      const ids = [...new Set([...choices.map(choice => choice.id), ...selected])];
      if (!ids.length) return "";
      const atLimit = selected.length >= state.device_limit;
      return `<fieldset><legend>Preferred devices</legend>
        <p class="small">Selected devices must be connected before this workspace can restore.</p>
        ${ids.map(id => `<label class="row"><input type="checkbox" name="device" value="${esc(id)}"
          ${selected.includes(id) ? "checked" : atLimit ? "disabled" : ""}> ${esc(deviceLabel(id))}</label>`).join("")}
      </fieldset>`;
    }

    function edit(row) {
      editing = row || { id: "", revision: "", name: "", layout: "", mode: "", apps: [] };
      apps = [...editing.apps];
      folders = [...(editing.folders || [])];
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
        ${plus ? `<fieldset><legend>Folders</legend>
          <ul class="workspace210-folders"></ul>
          ${button("pickfolder", "Pick folder…")}
        </fieldset>${devicesForm(editing.devices || [])}` : ""}
        <div class="workspace210-actions">
          <button class="btn primary" type="submit">Save workspace</button>
          ${button("cancel", "Cancel")}
        </div>
      </form>`;
      fileList("", apps, state.app_limit);
      if (plus) fileList("folder", folders, state.folder_limit);
      $("input", body).focus();
    }

    function preview(row) {
      restoring = row;
      const layout = layoutName(row.layout);
      const mode = state.modes.includes(row.mode) ? row.mode : "";
      body.innerHTML = `<form aria-labelledby="workspace210-restore-title">
        <h3 id="workspace210-restore-title">Restore ${esc(row.name)}</h3>
        ${hasFiles(row) ? `<ul>${[...row.apps, ...(row.folders || [])]
          .map(file => `<li>${esc(file.path)}</li>`).join("")}</ul>` : ""}
        ${layout ? `<label class="row"><input type="checkbox" name="layout"> Apply window layout · ${esc(layout)}</label>` : ""}
        ${mode ? `<label class="row"><input type="checkbox" name="mode"> Activate activity mode · ${esc(mode)}</label>` : ""}
        <div class="workspace210-actions">
          <button class="btn primary" type="submit" ${hasFiles(row) ? "" : "hidden"}>Continue</button>
          ${button("cancel", "Cancel")}
        </div>
      </form>`;
      $("input, button:not([hidden])", body).focus();
    }

    body.addEventListener("change", event => {
      if (restoring) {
        $("button[type=submit]", body).hidden = !hasFiles(restoring) && !$("input:checked", body);
      }
      if (event.target.name === "device") {
        const boxes = $$('input[name=device]', body);
        const atLimit = boxes.filter(box => box.checked).length >= state.device_limit;
        boxes.forEach(box => { box.disabled = atLimit && !box.checked; });
      }
    });

    async function refresh() {
      const discover = async () => {
        if (!plus || typeof api.device_choices220 !== "function") return [];
        try { return await api.device_choices220(); } catch { return []; }
      };
      const [next, devices] = await Promise.all([request("state"), discover()]);
      state = next;
      choices = devices;
      for (const [id, revision] of retries) {
        if (!state.workspaces.some(row => row.id === id && row.revision === revision)) retries.delete(id);
      }
      list();
    }

    body.addEventListener("submit", event => {
      event.preventDefault();
      if (!event.isTrusted || (!editing && !restoring)) return;
      const fields = new FormData(event.target);
      if (restoring) {
        const row = restoring;
        const options = {layout: fields.has("layout"), mode: fields.has("mode")};
        if (!hasFiles(row) && !options.layout && !options.mode) return;
        return act(async () => {
          const result = await api.workspace220_restore(row.id, row.revision, options);
          if (options.layout && result !== "Cancelled.") retries.set(row.id, row.revision);
          list();
          status.textContent = result;
        }, "Restoring workspace…");
      }
      act(async () => {
        const data = {
          id: editing.id, revision: editing.revision, name: fields.get("name"),
          layout: fields.get("layout"), mode: fields.get("mode"), apps: apps.map(app => app.id)
        };
        if (plus) Object.assign(data, {folders: folders.map(folder => folder.id), devices: fields.getAll("device")});
        await request("save", data);
        editing = apps = folders = null;
        body.innerHTML = button("refresh", "Refresh");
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
      if (["unpick", "unpickfolder", "pick", "pickfolder"].includes(action)) {
        const kind = action.endsWith("folder") ? "folder" : "";
        const files = kind ? folders : apps;
        const limit = kind ? state.folder_limit : state.app_limit;
        if (action.startsWith("unpick")) {
          const next = Number(control.dataset.index);
          files.splice(next, 1);
          fileList(kind, files, limit);
          ($$(`.workspace210-${kind || "app"}s button`, body)[next]
            || $(`[data-workspace210="pick${kind}"]`, body)).focus();
          return;
        }
        return act(async () => {
          const ids = files.map(item => item.id);
          const file = await (kind ? api.workspace220_pick_folder(ids) : request("pick", ids));
          if (!file) return;
          const match = files.findIndex(item => item.path.toLowerCase() === file.path.toLowerCase());
          if (match >= 0) files[match] = file;
          else if (files.length < limit) files.push(file);
          else {
            status.textContent = kind ? "Remove a folder before adding another." : "Remove an app before adding another.";
            return;
          }
          fileList(kind, files, limit);
        });
      }
      if (!row) return;
      if (action === "preview") {
        status.textContent = "";
        return preview(row);
      }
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
  return { available, plusAvailable, open };
})();
window.Lanes220_workspace = {
  available: window.Lanes210_workspace.plusAvailable,
  open: window.Lanes210_workspace.open
};
