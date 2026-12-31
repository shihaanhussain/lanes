(() => {
  "use strict";
  const names = {
    boot: "Windows startup measurements",
    fps: "Lanes game measurements",
    apps: "Windows Installer apps",
    updates: "Windows Update installs",
    settings: "Windows power plan changes"
  };
  const date = new Intl.DateTimeFormat(undefined, {dateStyle: "medium", timeStyle: "short"});
  const when = t => date.format(t * 1000);
  const stamp = t => `<time datetime="${new Date(t * 1000).toISOString()}">${esc(when(t))}</time>`;
  const day = 86400;

  function coverage(kind, info, since) {
    if (info.status === "unavailable") return "Source unavailable.";
    if (info.status === "empty") return "No local Lanes session database found.";
    const notes = [info.count ? `${info.count} usable records.` : "No usable records in this period."];
    if (kind !== "fps") {
      if (info.oldest === null) notes.push("Log coverage is unknown.");
      else if (info.oldest > since) notes.push(`The earliest retained log entry is ${when(info.oldest)}.`);
    }
    if (info.disabled) notes.push("Logging is disabled. Only retained events are available.");
    if (info.unmeasured) notes.push(`${info.unmeasured} sessions had no FPS measurement.`);
    if (info.capped) notes.push("Only the most recent records were scanned.");
    if (info.skipped) notes.push(kind === "fps"
      ? `${info.skipped} incomplete or too-short session records skipped.`
      : `${info.skipped} unreadable event records skipped.`);
    return notes.join(" ");
  }

  function changeRow(row) {
    const source = Object.hasOwn(names, row.kind) ? names[row.kind] : "Local history";
    return `<li>${stamp(row.t)} · ${esc(source)} · ${esc(row.label)}</li>`;
  }

  function comparison(row, changes, since, until) {
    const unit = row.kind === "boot" ? "s" : "FPS";
    const nearby = changes.filter(change => Math.abs(change.t - row.t) <= day)
      .sort((a, b) => Math.abs(a.t - row.t) - Math.abs(b.t - row.t));
    const listed = nearby.slice(0, 8).sort((a, b) => b.t - a.t);
    return `<details>
      <summary><b>${esc(row.label)}</b> · ${stamp(row.t)} · ${esc(row.before)} → ${esc(row.after)} ${unit}</summary>
      <p>Compared with the measurement at ${stamp(row.baseline)}.</p>
      <p>${nearby.length ? "Recorded changes within 24 hours before or after this measurement" :
        "No matching changes found in the available history within 24 hours."}
      ${row.t - day < since || row.t + day > until ? " The search window is limited to the selected history period." : ""}</p>
      ${listed.length ? `<ul>${listed.map(changeRow).join("")}</ul>` : ""}
      ${nearby.length > listed.length ? `<p>Showing the 8 closest of ${nearby.length} matches.</p>` : ""}
    </details>`;
  }

  function render(result) {
    return `<section aria-labelledby="timeline210-worse">
      <h4 id="timeline210-worse">Slower measurements</h4>
      ${result.comparisons.length
        ? result.comparisons.map(row => comparison(row, result.changes, result.since, result.until)).join("")
        : "<p>No comparable slowdown found. Each comparison needs at least two usable measurements in the selected period.</p>"}
      ${result.comparisonCount > result.comparisons.length
        ? `<p>Showing the latest ${result.comparisons.length} of ${esc(result.comparisonCount)} slower measurements.</p>` : ""}
      <p class="small muted">Timing alone cannot establish cause. Startup types and game scenes can differ between measurements.</p>
    </section>
    <section aria-labelledby="timeline210-coverage">
      <h4 id="timeline210-coverage">Evidence and gaps</h4>
      <ul>${Object.keys(names).map(kind =>
        `<li><b>${esc(names[kind])}</b> · ${esc(coverage(kind, result.coverage[kind], result.since))}</li>`).join("")}</ul>
      <p class="small muted">Other installers, update tools, settings, and general desktop performance may leave no evidence here.</p>
    </section>
    <details>
      <summary>All recorded changes (${result.changes.length})</summary>
      ${result.changes.length ? `<ul>${result.changes.map(changeRow).join("")}</ul>` : "<p>No matching changes found in the available history.</p>"}
    </details>`;
  }

  function open() {
    if (document.getElementById("timeline210")) return;
    const bg = document.createElement("div");
    bg.id = "timeline210";
    bg.className = "modal-bg";
    bg.innerHTML = `<section class="modal wide ar" role="dialog" aria-label="Lanes Timeline" aria-describedby="timeline210-local">
      <div class="card-head"><h3>Lanes Timeline</h3><div class="spacer"></div><button type="button" class="btn sm" data-performance hidden>Performance Timeline</button><button type="button" class="btn sm" data-close>Close</button></div>
      <p id="timeline210-local">Read existing Windows and Lanes history for this view. Timeline saves no copy and reads only when you ask.</p>
      <form class="toolrow" hidden>
        <label class="lbl">History period
          <select class="field"><option value="7d">Last 7 days</option><option value="30d" selected>Last 30 days</option></select>
        </label>
        <button type="submit" class="btn primary">Read local history</button>
      </form>
      <p role="status"></p>
      <div data-results></div>
    </section>`;
    const close = bg.querySelector("[data-close]");
    const form = bg.querySelector("form");
    const period = bg.querySelector("select");
    const submit = bg.querySelector('[type="submit"]');
    const status = bg.querySelector('[role="status"]');
    const results = bg.querySelector("[data-results]");
    function connect() {
      form.hidden = typeof window.pywebview?.api?.timeline210_read !== "function";
      status.textContent = form.hidden ? "Local history is available in the Lanes desktop app." : "";
    }
    window.addEventListener("pywebviewready", connect);
    connect();
    form.onsubmit = async event => {
      event.preventDefault();
      if (submit.disabled || form.hidden) return;
      const selected = period.value;
      submit.disabled = period.disabled = true;
      close.focus({preventScroll: true});
      results.replaceChildren();
      status.textContent = "Reading local history…";
      try {
        const result = await window.pywebview.api.timeline210_read(selected, true);
        if (!bg.isConnected) return;
        if (result.error) {
          status.textContent = result.error;
          return;
        }
        results.innerHTML = render(result);
        status.textContent = `${when(result.since)} to ${when(result.until)} · ${result.comparisons.length} shown.`;
      } catch {
        status.textContent = "Timeline could not read local history. Try again.";
      } finally {
        if (bg.isConnected) {
          submit.disabled = period.disabled = false;
          if (document.activeElement === close) submit.focus({preventScroll: true});
        }
      }
    };
    function dismiss() {
      window.removeEventListener("pywebviewready", connect);
      unmount();
    }
    const unmount = mountModal(bg, dismiss, close);
    close.onclick = dismiss;
    const performance = bg.querySelector("[data-performance]");
    if (typeof window.Lanes220_timeline?.open === "function") {
      performance.hidden = false;
      performance.onclick = () => { dismiss(); window.Lanes220_timeline.open(); };
    }
  }

  window.Lanes210_timeline = {open};
})();
