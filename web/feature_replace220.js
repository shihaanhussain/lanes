/* The live Advisor extends the on-demand App Replacement dialog. */
(() => {
  "use strict";

  function element(tag, text = "", className = "") {
    const node = document.createElement(tag);
    node.textContent = text;
    node.className = className;
    return node;
  }

  function mount(dialog, before, focusAdvisor) {
    if (dialog.querySelector("#replace220-title")) return;
    const api = window.pywebview?.api;
    if (!["state", "enable", "check", "checkpoint"].every(name => typeof api?.["replace220_" + name] === "function")) return;
    const section = element("section", "", "replace210-app");
    const title = element("h3", "App Replacement Advisor");
    title.id = "replace220-title";
    title.tabIndex = -1;
    section.setAttribute("aria-labelledby", title.id);
    const intro = element("p", "Check this PC before trying a Lanes alternative. Live checks read local app and device information.");
    const toggle = element("button", "Enable live checks", "btn sm");
    const check = element("button", "Check hardware", "btn primary");
    const notice = element("p", "", "small");
    const controls = element("div");
    const choices = element("select", "", "field");
    const label = element("label", "App", "lbl");
    const results = element("div");
    const recovery = element("fieldset");
    const instructions = element("p");
    const ticks = [
      ["backup", "I have a copy or record of the original settings."],
      ["tried", "I tried the Lanes functions I need while keeping the original app available."],
    ].map(([key, text]) => {
      const line = element("p");
      const label = element("label");
      const input = element("input");
      input.type = "checkbox";
      label.append(input, " " + text);
      line.append(label);
      return {key, input, line};
    });

    toggle.type = check.type = "button";
    toggle.hidden = controls.hidden = recovery.hidden = true;
    notice.setAttribute("role", "status");
    const evidenceTitle = element("h4", "Live check results");
    evidenceTitle.tabIndex = -1;
    label.append(choices);
    recovery.append(element("legend", "Migration and recovery"), instructions, ...ticks.map(tick => tick.line));
    controls.append(label, check, results, recovery);
    section.append(title, intro, toggle, notice, controls);
    before.before(section);
    if (focusAdvisor) title.focus();

    let state, busy = "", revision = 0;
    const active = () => dialog.open && section.isConnected;

    function render() {
      if (!active() || !state) return;
      const enabled = state.enabled;
      toggle.hidden = false;
      toggle.disabled = !!busy && busy !== "check";
      toggle.textContent = enabled ? "Disable live checks" : "Enable live checks";
      controls.hidden = !enabled;
      if (!enabled) {
        results.replaceChildren();
        recovery.hidden = true;
        instructions.textContent = "";
      }
      const progress = state.progress[choices.value];
      if (enabled && progress?.backup && recovery.hidden) {
        instructions.textContent = state.products.find(product => product.id === choices.value).recovery;
        recovery.hidden = false;
      }
      choices.disabled = check.disabled = busy;
      for (const tick of ticks) {
        tick.input.checked = progress?.[tick.key] === true;
        tick.input.disabled = busy || (tick.key === "tried" && !progress?.backup);
      }
    }

    async function perform(name, args, done, message) {
      if (!active() || (busy && !(busy === "check" && name === "enable" && !args[0]))) return;
      const mine = ++revision;
      busy = name;
      notice.textContent = message || "";
      render();
      try {
        const response = await api["replace220_" + name](...args);
        if (!active() || mine !== revision) return;
        if (response?.error) notice.textContent = response.error;
        else done(response);
      } catch {
        if (active() && mine === revision) notice.textContent = "The Advisor could not complete your request. Try again.";
      } finally {
        if (mine === revision) {
          busy = "";
          render();
        }
      }
    }

    const clear = () => {
      results.replaceChildren();
      recovery.hidden = true;
      instructions.textContent = "";
    };

    function show(report) {
      const inventory = {
        listed: "Windows lists matching app metadata.",
        protected: "Windows marks a matching entry as protected. Keep it.",
        ambiguous: "Windows lists an entry with this name, but its publisher could not be confirmed.",
        not_listed: "Windows inventory did not list this app. A portable or hidden copy may still be present.",
        unknown: "The available inventory cannot confirm whether this app is installed.",
      };
      const list = element("ul");
      for (const feature of report.features) {
        const line = element("li");
        const status = feature.status === "verified" ? "Read verified" : "Unknown";
        line.append(element("strong", feature.name), " · " + status + ". " + feature.evidence);
        list.append(line);
      }
      const gaps = element("ul");
      for (const gap of report.gaps) gaps.append(element("li", gap));
      const source = ["desktop", "store"].map(key => {
        const name = key === "desktop" ? "Desktop" : "Store";
        return name + " inventory " + report.inventory.sources[key] + ".";
      }).join(" ");
      const topology = {
        stable: "The connected-device snapshot stayed stable during this check.",
        changed: "Connected devices changed. Run the check again.",
        unknown: "A connected-device snapshot was unavailable. Recheck after a device change.",
      };
      results.append(evidenceTitle, element("p", inventory[report.inventory.status]),
        element("p", source, "small"), list, element("h4", "Coverage and dependencies"), gaps,
        element("p", topology[report.topology], "small"));
      if (Number.isInteger(report.choice_count)) {
        results.append(element("p", "Devices listed by Device Centre: " + report.choice_count + ".", "small"));
      }
      results.append(element("p", report.advice === "trial" ?
        "Try the verified functions in Lanes while keeping the original app installed. Reads do not confirm that a setting can be applied." :
        "Keep the original app and its dependencies. Review the evidence and recovery steps before changing anything."));
      instructions.textContent = report.recovery;
      recovery.hidden = false;
      notice.textContent = "Check complete.";
      evidenceTitle.focus();
    }

    choices.onchange = () => {
      clear();
      notice.textContent = "";
      render();
    };
    toggle.onclick = () => perform("enable", [!state.enabled], result => {
      Object.assign(state, result);
      notice.textContent = state.enabled ? "Live checks enabled. Choose an app and check its hardware." : "Live checks disabled.";
    });
    check.onclick = () => {
      clear();
      perform("check", [choices.value], show, "Checking installed-app metadata and hardware…");
    };
    for (const tick of ticks) {
      tick.input.onchange = () => perform("checkpoint", [choices.value, tick.key, tick.input.checked], result => {
        Object.assign(state, result);
        notice.textContent = "Migration progress saved on this PC.";
      });
    }
    perform("state", [], result => {
      state = result;
      for (const product of state.products) {
        const option = element("option", product.label);
        option.value = product.id;
        choices.append(option);
      }
      const saved = state.products.filter(product => state.progress[product.id]?.backup);
      if (saved.length) {
        notice.textContent = "Saved recovery checklists are available. Run a fresh hardware check before relying on a result.";
      }
    }, "Loading App Replacement Advisor…");
  }

  window.Lanes220_replace = {
    open: () => window.Lanes210_replace.open(true),
    mount,
  };
})();
