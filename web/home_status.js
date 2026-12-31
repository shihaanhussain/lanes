// The visible Home status strip calls refresh from its existing readings loop.
// Keep only display strings, never paths, file names or individual jobs.
window.HomeStatus = (() => {
  "use strict";
  const interval = 60_000;
  let cache = new Map();

  function read() {
    const temp = typeof S !== "undefined" ? S?.kpi?.gpu?.temp : null;
    return [
      cache.get("dl_live") || "Downloads",
      cache.get("power_state") || "Backups",
      Number.isFinite(temp) ? `GPU · ${Math.round(temp)} °C` : "GPU · —",
      cache.get("home_display_count") || "Displays"
    ];
  }

  function backup(data) {
    if (typeof data?.hourly !== "boolean") return "";
    if (data.busy) return data.hourly ? "Backup · Running" : "Copy · Running";
    return data.hourly ? "Backup · Hourly" : "Backup · Off";
  }

  async function sample(bridge, method, format) {
    try {
      return [method, format(await bridge[method]())];
    } catch {
      return [method, ""];
    }
  }

  let last = -Infinity;
  async function refresh() {
    const now = performance.now();
    if (document.hidden || (typeof tab !== "undefined" && tab !== "overview")
        || (window.HomePrefs && window.HomePrefs.mode() !== "status")
        || now - last < interval || !window.pywebview?.api) return;
    last = now;
    const bridge = window.pywebview.api;
    // S.jobs is the program queue. Only dl_live counts running downloads.
    const batch = await Promise.all([
      sample(bridge, "dl_live", rows => Array.isArray(rows)
        ? `${rows.length} transfer${rows.length === 1 ? "" : "s"}` : ""),
      sample(bridge, "power_state", backup),
      sample(bridge, "home_display_count", count => Number.isSafeInteger(count) && count > 0
        ? `${count} display${count === 1 ? "" : "s"}` : "")
    ]);
    // Publish a single sampling cycle. A slow response must never roll back a newer batch.
    if (last === now) cache = new Map(batch);
  }

  return {read, refresh};
})();
