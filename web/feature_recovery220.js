/* Backup recovery controls for the existing Recovery Centre. */
(() => {
  function mount(card, data, setBusy = () => {}) {
    if (typeof api?.recovery220_status !== "function") return;
    const panel = document.createElement("div");
    panel.className = "stack";
    card.append(panel);

    function element(tag, text, parent = panel) {
      const node = document.createElement(tag);
      if (text) node.textContent = text;
      parent.append(node);
      return node;
    }

    const last = element("p", "");
    last.hidden = true;
    const devices = element("p", "");
    devices.hidden = true;
    const status = element("p", "");
    status.setAttribute("role", "status");
    status.tabIndex = -1;
    const controls = element("div", "");
    controls.className = "stack";
    const review = element("div", "");
    review.className = "stack";
    let token;

    function validReceipt(receipt) {
      return Number.isInteger(receipt?.at) && receipt.at > 0 && receipt.at < 253402300800 &&
        typeof receipt.safety === "string" && /^before-restore-[0-9]{8}-[0-9]{6}-[a-z0-9_]{8}\.db$/.test(receipt.safety);
    }

    function verified(receipt) {
      const when = new Date(receipt.at * 1000).toLocaleString();
      last.textContent = `Last verified settings restore · ${when}. Safety backup · ${receipt.safety}`;
      last.hidden = false;
    }

    async function loadStatus() {
      try {
        const result = await api.recovery220_status();
        if (!panel.isConnected) return;
        if (validReceipt(result.last) && last.hidden) verified(result.last);
        if (result.devices?.length) {
          devices.textContent = `Connected devices · ${result.devices.join(", ")}`;
          devices.hidden = false;
        }
      } catch {
        // Optional context. Backup controls remain available.
      }
    }
    loadStatus();

    const canValidate = typeof api.recovery220_validate === "function";
    const canRestore = ["preview", "restore", "discard"].every(name =>
      typeof api[`recovery220_${name}`] === "function");
    if (!data.backups.length || !(canValidate || canRestore)) return;

    const inventory = card.querySelector("ul");
    const backups = element("fieldset", "", controls);
    backups.className = "stack";
    element("legend", "Choose a local backup", backups);
    for (const { name, kind } of data.backups.slice(0, 25)) {
      const label = element("label", "", backups);
      const radio = element("input", "", label);
      radio.type = "radio";
      radio.name = "recovery220-backup";
      radio.value = name;
      label.append(document.createTextNode(
        kind === "safety" ? " " + name + " · Before restore" : " " + name + " · Automatic"
      ));
    }
    if (inventory) inventory.hidden = true;
    const selected = () => backups.querySelector("input:checked");

    const actions = element("div", "", controls);
    actions.className = "acts";
    function button(text, parent, run) {
      const node = element("button", text, parent);
      node.className = "btn sm";
      node.type = "button";
      node.onclick = run;
      return node;
    }

    function discard(value) {
      if (value) void api.recovery220_discard(value).catch(() => {});
    }

    function clearReview() {
      const previous = token;
      token = undefined;
      review.replaceChildren();
      discard(previous);
    }

    let busy = false;
    function update() {
      backups.disabled = busy;
      for (const action of actions.children) {
        action.hidden = !selected();
        action.disabled = busy;
      }
    }

    async function run(message, work) {
      const backup = selected()?.value;
      if (busy || !backup) return;
      busy = true;
      setBusy(true);
      update();
      status.textContent = message;
      try {
        await work(backup);
      } catch {
        if (panel.isConnected) status.textContent = "Could not finish the recovery request. Check the recovery details before trying again.";
      } finally {
        busy = false;
        setBusy(false);
        if (panel.isConnected) update();
      }
    }

    function preview(result) {
      if (!Array.isArray(result.changes)) throw new Error();
      if (!result.changes.length) {
        status.textContent = "The backup matches your current supported preferences.";
        return;
      }
      if (typeof result.token !== "string" || !/^[a-f0-9]{32}$/.test(result.token) ||
          !result.changes.every(row => [row?.label, row?.before, row?.after].every(v => typeof v === "string" && v.length))) {
        throw new Error();
      }
      token = result.token;
      const group = element("fieldset", "", review);
      element("legend", "Restore saved preferences", group);
      const list = element("ul", "", group);
      for (const { label, before, after } of result.changes) {
        element("li", `${label} · ${before} → ${after}`, list);
      }
      const consent = element("label", "", group);
      const check = element("input", "", consent);
      check.type = "checkbox";
      consent.append(document.createTextNode(" I confirm these changes to my saved preferences."));
      const confirm = button("Restore previous preferences", group, () => {
        if (!token || !check.checked) return;
        const accepted = token;
        token = undefined;
        review.replaceChildren();
        status.focus();
        run("Saving a safety backup and verifying the restore…", async () => {
          const outcome = await api.recovery220_restore(accepted, true);
          if (outcome?.error || !validReceipt(outcome?.verified)) {
            status.textContent = outcome?.error || "Restore could not be verified. Check the recovery details.";
            return;
          }
          verified(outcome.verified);
          status.textContent = "Preferences restored and verified.";
          if (["auto", "dark", "light", "black"].includes(outcome.theme)) {
            try {
              localStorage.setItem("lanes-theme", outcome.theme);
              window.Look.apply();
              window.Styles?.apply();
            } catch {
              status.textContent += " The display could not refresh. Review Look and feel.";
            }
          }
        });
      });
      confirm.hidden = true;
      check.onchange = () => { confirm.hidden = !check.checked; };
      button("Cancel preview", group, () => {
        clearReview();
        status.textContent = "Preview cancelled.";
        selected()?.focus();
      });
      status.textContent = "Backup validated. Review the changes before restoring.";
      check.focus();
    }

    if (canValidate) button("Validate backup", actions, () => {
      clearReview();
      run("Validating backup…", async backup => {
        const result = await api.recovery220_validate(backup);
        if (panel.isConnected) {
          status.textContent = result?.error || (result?.valid === true
            ? "Backup passed integrity and preference checks." : "Backup validation failed.");
        }
      });
    });
    if (canRestore) button("Preview settings changes", actions, () => {
      clearReview();
      run("Validating backup and comparing preferences…", async backup => {
        const result = await api.recovery220_preview(backup);
        if (!panel.isConnected) discard(result.token);
        else if (result.error) status.textContent = result.error;
        else preview(result);
      });
    });
    backups.onchange = () => {
      clearReview();
      status.textContent = "";
      update();
    };
    update();
    return clearReview;
  }

  window.Lanes220_recovery = Object.freeze({
    open: () => window.Lanes210_recovery.open(),
    mount
  });
})();
