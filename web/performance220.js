window.addEventListener("pywebviewready", async () => {
  const bridge = window.pywebview.api;
  const row = document.getElementById("performance220-release");
  if (!row || typeof bridge.performance220_release !== "function" ||
      typeof bridge.performance220_set_release !== "function") return;
  const checkbox = row.querySelector("input");
  const status = row.querySelector("[role=status]");
  try {
    const enabled = await bridge.performance220_release();
    if (typeof enabled !== "boolean") return;
    checkbox.checked = enabled;
  } catch { return; }
  checkbox.addEventListener("change", async () => {
    const wanted = checkbox.checked;
    const focused = document.activeElement === checkbox;
    checkbox.disabled = true;
    status.textContent = "";
    try {
      if (await bridge.performance220_set_release(wanted) !== wanted) throw new Error();
      status.textContent = "Saved. Applies the next time Lanes goes to the tray.";
    } catch {
      checkbox.checked = !wanted;
      status.textContent = "Could not save the setting. Try again.";
    } finally {
      checkbox.disabled = false;
      if (focused && document.activeElement === document.body && checkbox.getClientRects().length) {
        checkbox.focus({preventScroll: true});
      }
    }
  });
  row.hidden = false;
}, {once: true});
