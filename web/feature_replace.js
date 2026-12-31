/* Lanes App Replacement. The scan only runs when requested. */
(() => {
  "use strict";
  const pageSize = 20;
  let current;

  function element(tag, text, className) {
    const node = document.createElement(tag);
    node.textContent = text;
    if (className) node.className = className;
    return node;
  }

  function appRow(app) {
    const item = element("li", "", "replace210-app");
    item.append(element("h3", app.name));
    const meta = element("p", "", "small");
    for (const value of [app.publisher, app.version]) {
      if (value) meta.append(element("bdi", value), " · ");
    }
    meta.append(element("span", app.source === "store" ? "Store app" : "Desktop app"));
    item.append(meta);
    if (app.status !== "overlap") {
      item.append(element("p", app.status === "protected" ?
        "Keep this component. It may be needed by Windows or another app." :
        "No verified Lanes match."));
      return item;
    }
    item.append(element("h4", "Functions Lanes can cover"));
    const functions = element("ul", "");
    for (const feature of app.functions) {
      const detail = element("li", "");
      detail.append(element("strong", feature.tool), " · " + feature.description);
      functions.append(detail);
    }
    item.append(functions, element("h4", "Functions still outside this match"));
    const gaps = element("ul", "");
    for (const gap of app.gaps) gaps.append(element("li", gap));
    item.append(gaps);
    return item;
  }

  function open(focusAdvisor = false) {
    if (current?.open) return;
    const launcher = document.activeElement;
    const dialog = document.createElement("dialog");
    dialog.className = "modal replace210";
    dialog.setAttribute("aria-labelledby", "replace210-title");
    dialog.innerHTML = '<div class="card-head"><h2 id="replace210-title">Lanes App Replacement</h2>' +
      '<div class="spacer"></div><button type="button" class="btn sm" data-close autofocus>Done</button></div>' +
      '<p>Compare individual functions with Lanes. Check hardware requirements before relying on an overlap.</p>' +
      '<button type="button" class="btn primary" data-scan hidden>Scan installed apps</button>' +
      '<p class="small" data-status role="status"></p>' +
      '<div data-results hidden>' +
      '<label class="lbl">Filter by app or publisher<input class="field" type="search" maxlength="100"></label>' +
      '<p class="small" data-count role="status" tabindex="-1"></p><ul class="replace210-list" data-list></ul>' +
      '<div class="acts"><button type="button" class="btn sm" data-prev hidden>Previous page</button>' +
      '<button type="button" class="btn sm" data-next hidden>Next page</button></div></div>';
    const find = selector => dialog.querySelector(selector);
    const scan = find("[data-scan]"), status = find("[data-status]"), results = find("[data-results]");
    const filter = find("input"), list = find("[data-list]"), count = find("[data-count]");
    const previous = find("[data-prev]"), next = find("[data-next]");
    const lifetime = new AbortController();
    let apps = [], page = 0;

    function render() {
      const query = filter.value.slice(0, 100).trim().toLowerCase();
      const hits = apps.filter(app => app.name.toLowerCase().includes(query) || app.publisher.toLowerCase().includes(query));
      const start = page * pageSize;
      list.replaceChildren(...hits.slice(start, start + pageSize).map(appRow));
      count.textContent = hits.length ? "Showing " + (start + 1) + "–" + Math.min(start + pageSize, hits.length) +
        " of " + hits.length + " apps." : "No apps match this filter.";
      previous.hidden = page === 0;
      next.hidden = start + pageSize >= hits.length;
    }

    function turnPage(step) {
      page += step;
      render();
      count.focus();
    }

    function checkBridge() {
      window.Lanes220_replace?.mount(dialog, scan, focusAdvisor);
      scan.hidden = typeof window.pywebview?.api?.replace210_scan !== "function";
      status.textContent = scan.hidden ? "The app scanner is unavailable in this window." : "";
    }

    scan.onclick = async () => {
      if (scan.hidden || scan.disabled) return;
      scan.disabled = true;
      results.hidden = true;
      apps = [];
      list.replaceChildren();
      filter.value = "";
      status.textContent = "Scanning installed apps…";
      try {
        const report = await window.pywebview.api.replace210_scan();
        if (!dialog.open) return;
        if (report.error) {
          status.textContent = report.error;
          return;
        }
        const notices = [];
        for (const [key, label] of [["desktop", "Desktop"], ["store", "Store"]]) {
          if (report.sources[key] === "partial") notices.push(label + " app results are incomplete.");
          if (report.sources[key] === "unavailable") notices.push(label + " apps could not be read.");
        }
        apps = report.apps;
        const overlaps = apps.filter(app => app.status === "overlap").length;
        status.textContent = [
          apps.length ? overlaps + " of " + apps.length + " apps have a function match." : "No apps were listed.",
          ...notices
        ].join(" ");
        if (apps.length) {
          page = 0;
          results.hidden = false;
          render();
        }
      } catch {
        if (dialog.open) status.textContent = "The app scan could not finish. Try again.";
      } finally {
        if (dialog.open) {
          scan.disabled = false;
          scan.textContent = "Scan again";
        }
      }
    };
    filter.oninput = () => { page = 0; render(); };
    previous.onclick = () => turnPage(-1);
    next.onclick = () => turnPage(1);
    function cleanup() {
      lifetime.abort();
      dialog.remove();
      if (current === dialog) {
        current = null;
        launcher?.focus({ preventScroll: true });
      }
    }
    function dismiss() {
      dialog.close();
      cleanup();
    }
    find("[data-close]").onclick = dismiss;
    dialog.addEventListener("cancel", event => { event.preventDefault(); dismiss(); });
    dialog.addEventListener("close", cleanup, { once: true });
    window.addEventListener("pywebviewready", checkBridge, { signal: lifetime.signal });
    current = dialog;
    document.body.append(dialog);
    dialog.showModal();
    checkBridge();
  }

  window.Lanes210_replace = { open };
})();
