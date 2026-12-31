(() => {
  "use strict";

  const sections = [
    ["inventory", "Connected devices", drawInventory],
    ["batteries", "Battery levels", drawBatteries],
    ["profiles", "Device profiles", drawProfiles],
    ["firmware", "Firmware features", drawFirmware]
  ];
  const bridge = () => window.pywebview?.api;
  let active;

  function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text != null) node.textContent = text;
    if (className) node.className = className;
    return node;
  }

  function button(text, action) {
    const node = element("button", text, "btn sm");
    node.type = "button";
    node.onclick = action;
    return node;
  }

  function message(box, text) {
    box.append(element("p", text, "small muted"));
  }

  function list(box, rows) {
    const ul = element("ul", null, "small");
    for (const row of rows) ul.append(element("li", row));
    box.append(ul);
  }

  function limited(box, result) {
    if (result.limited) message(box, "Only the first 120 entries are shown.");
  }

  function settings(ui, actions, text, method, key) {
    if (typeof bridge()?.[method] !== "function") return;
    const control = button(text, async () => {
      if (control.getAttribute("aria-disabled") === "true") return;
      control.setAttribute("aria-disabled", "true");
      ui.actionStatus.textContent = "";
      try {
        await bridge()[method](key);
      } catch {
        if (ui.dialog.open) ui.actionStatus.textContent = text + " could not be opened.";
      } finally {
        control.removeAttribute("aria-disabled");
      }
    });
    actions.append(control);
  }

  function navigation(ui, actions, text, page, section, target) {
    if (typeof shellGo !== "function" || typeof openSection !== "function" ||
        !document.querySelector(target)) return;
    actions.append(button(text, () => {
      ui.returnFocus = false;
      ui.dialog.close();
      shellGo(page);
      openSection(section);
      const node = document.querySelector(target);
      if (node.matches("details")) node.open = true;
      const focus = node.matches("details") ? node.querySelector("summary") : node;
      focus.focus();
      focus.scrollIntoView({block: "nearest"});
    }));
  }

  function drawInventory(box, data, ui, actions) {
    settings(ui, actions, "Windows device settings", "quick_open", "devices");
    if (!data) return message(box, "Windows device inventory is unavailable.");
    const groups = new Map();
    for (const {kind, name, status} of data.rows) {
      if (!groups.has(kind)) groups.set(kind, []);
      groups.get(kind).push(name + " · " + status);
    }
    if (!groups.size) message(box, "Windows reported no matching connected devices.");
    for (const [name, rows] of groups) {
      const details = element("details");
      details.append(element("summary", name + " (" + rows.length + ")"));
      list(details, rows);
      box.append(details);
    }
    limited(box, data);
  }

  function drawBatteries(box, data, ui, actions) {
    settings(ui, actions, "Bluetooth settings", "quick_open", "bluetooth");
    if (!data) return message(box, "Battery readings are unavailable.");
    const {pc, bluetooth} = data;
    const charge = level => level == null ? "Charge unknown" : level + "%";
    message(box, pc ? "This PC · " + charge(pc.level) + " · " +
      (pc.plugged ? "Plugged in" : "On battery") : "Windows reported no PC battery reading.");
    if (!bluetooth) return message(box, "Bluetooth readings are unavailable.");
    if (!bluetooth.rows.length) message(box, "Windows reported no paired Bluetooth devices.");
    else list(box, bluetooth.rows.map(device => {
      const connection = device.connected == null ? "Connection unknown" :
        device.connected ? "Connected" : "Disconnected";
      return [device.name, connection, charge(device.level)].join(" · ");
    }));
    limited(box, bluetooth);
  }

  function drawProfiles(box, data, ui, actions) {
    if (data?.mouse?.name) {
      const mouse = data.mouse;
      const current = mouse.desktop ? "Desktop control" : "Onboard slot " + mouse.slot;
      message(box, mouse.name + " · " + current + " · Enabled slots " + mouse.enabled.join(", "));
    } else {
      message(box, data?.mouse ? "No compatible onboard mouse profile found." :
        "Mouse profile reading is unavailable.");
    }
    navigation(ui, actions, "Mouse profiles", "mouse", "Mouse profiles", "#onboard-read");
    navigation(ui, actions, "Mouse activity rules", "mouse", "Mouse for each activity", "#slot-load");
    navigation(ui, actions, "Audio profiles", "pc", "Device controls", "#out-device");
    const activities = data?.activities;
    if (!activities) return message(box, "Saved activity profiles are unavailable.");
    if (!activities.rows.length) message(box, "No saved mouse or audio settings by activity.");
    else {
      for (const profile of activities.rows) {
        const details = element("details");
        details.append(element("summary", profile.name));
        list(details, profile.settings);
        box.append(details);
      }
    }
    limited(box, activities);
  }

  function drawFirmware(box, data, ui, actions) {
    navigation(ui, actions, "Direct hardware controls", "pc", "Device controls", "#hw-v2-card");
    if (!data) return message(box, "Firmware readings are unavailable.");
    const {charge, keyboard, fan, cooling} = data;
    const features = [];
    if (charge != null) features.push("Charge mode · " + charge);
    if (keyboard != null) features.push("Keyboard brightness · Level " + keyboard);
    if (fan) features.push("Thermal mode · " + fan);
    if (cooling != null) {
      features.push("Legion fan cooling · " + (cooling ? "On" : "Off"));
      settings(ui, actions, "Legion cooling controls", "thermal_panel", true);
    }
    if (features.length) list(box, features);
    else message(box, "No supported firmware features could be read on this PC.");
  }

  async function read(section, cancelled) {
    let timer;
    try {
      const timeout = new Promise(resolve => { timer = setTimeout(() => resolve(null), 30000); });
      return await Promise.race([bridge().devices210_read(section), timeout, cancelled]);
    } catch {
      return null;
    } finally {
      clearTimeout(timer);
    }
  }

  function open() {
    if (active?.open) return;
    const focus = document.activeElement;
    const dialog = element("dialog", null, "modal");
    dialog.id = "devices210-dialog";
    dialog.setAttribute("aria-labelledby", "devices210-title");
    const title = element("h2", "Device Centre");
    title.id = "devices210-title";
    const header = element("div", null, "card-head");
    const close = button("Done", () => dialog.close());
    close.autofocus = true;
    const refresh = button("Refresh", load);
    refresh.hidden = true;
    header.append(title, element("div", null, "spacer"), refresh, close);
    const status = element("p", null, "small muted");
    const actionStatus = element("p", null, "small muted");
    status.setAttribute("role", "status");
    actionStatus.setAttribute("role", "status");
    const grid = element("div", null, "devices210-grid");
    dialog.append(header, status, actionStatus, grid);
    const ui = {dialog, actionStatus, returnFocus: true};
    const cards = sections.map(([key, heading, draw]) => {
      const card = element("section", null, "power-card");
      const title = element("h3", heading);
      title.id = "devices210-" + key;
      card.setAttribute("aria-labelledby", title.id);
      const box = element("div");
      const actions = element("div", null, "toolrow");
      card.append(title, box, actions);
      grid.append(card);
      return {key, box, actions, draw};
    });

    // A lost bridge reply must never block another refresh or a new dialog.
    let cancel;
    async function load() {
      if (!dialog.open) return;
      cancel?.();
      const cancelled = new Promise(resolve => { cancel = resolve; });
      const current = cancel;
      if (typeof bridge()?.devices210_read !== "function") {
        status.textContent = "Device Centre readings require the Lanes desktop connection.";
        return;
      }
      refresh.hidden = false;
      actionStatus.textContent = "";
      status.textContent = "Reading devices…";
      await Promise.all(cards.map(async ({key, box, actions, draw}) => {
        box.replaceChildren();
        actions.replaceChildren();
        box.setAttribute("aria-busy", "true");
        message(box, "Reading…");
        const result = await read(key, cancelled);
        if (!dialog.open || current !== cancel) return;
        box.replaceChildren();
        draw(box, result, ui, actions);
        box.removeAttribute("aria-busy");
      }));
      if (dialog.open && current === cancel) status.textContent = "Device refresh complete.";
    }

    dialog.addEventListener("close", () => {
      cancel?.();
      window.removeEventListener("pywebviewready", load);
      dialog.remove();
      if (active === dialog) {
        active = null;
        if (ui.returnFocus && focus?.isConnected) focus.focus({preventScroll: true});
      }
    }, {once: true});
    active = dialog;
    document.body.append(dialog);
    dialog.showModal();
    window.addEventListener("pywebviewready", load, {once: true});
    void load();
  }

  window.Lanes210_devices = {open};
})();
