(() => {
  "use strict";
  const metrics = [
    ["cpu", "CPU load", "%", 100],
    ["gpu", "GPU load", "%", 100],
    ["ram", "RAM used", "%", 100],
    ["gpuTemp", "GPU temperature", "°C", 150],
    ["zoneTemp", "Firmware thermal zone", "°C", 150]
  ];
  const date = new Intl.DateTimeFormat(undefined, {dateStyle: "medium", timeStyle: "long"});
  const when = t => date.format(t * 1000);
  const measure = (value, unit) => value === null ? "Unavailable" : `${value}${unit === "%" ? "" : " "}${unit}`;
  const side = 42;
  const top = 16;
  const bottom = 20;

  function draw(canvas, rows, report, index, selected) {
    const paint = canvas.getContext("2d");
    if (!paint) return;
    const theme = getComputedStyle(canvas);
    const {width, height} = canvas;
    const right = width - 12;
    const base = height - bottom;
    const [, , unit, max] = metrics[index];
    const x = t => side + (right - side) * (t - report.from) / Math.max(1, report.until - report.from);
    const y = value => base - (base - top) * value / max;
    paint.clearRect(0, 0, width, height);
    paint.font = "12px system-ui";
    paint.fillStyle = theme.getPropertyValue("--muted").trim() || theme.color;
    paint.strokeStyle = theme.getPropertyValue("--line").trim() || theme.color;
    paint.lineWidth = 1;
    for (const tick of [0, max / 2, max]) {
      paint.fillText(measure(tick, unit), 4, y(tick) + 4);
      paint.beginPath();
      paint.moveTo(side, y(tick));
      paint.lineTo(right, y(tick));
      paint.stroke();
    }
    paint.strokeStyle = paint.fillStyle = theme.color;
    paint.lineWidth = 2;
    paint.beginPath();
    let previous = null;
    for (const row of rows) {
      const value = row[index + 1];
      if (value === null) {
        previous = null;
        continue;
      }
      const px = x(row[0]), py = y(value);
      if (previous !== null && row[0] - previous <= report.step * 1.5) {
        paint.lineTo(px, py);
      } else {
        paint.fillRect(px - 1, py - 1, 3, 3);
      }
      paint.moveTo(px, py);
      previous = row[0];
    }
    paint.stroke();
    const row = rows[selected];
    const px = x(row[0]);
    paint.beginPath();
    paint.setLineDash([3, 4]);
    paint.moveTo(px, top);
    paint.lineTo(px, base);
    paint.stroke();
    paint.setLineDash([]);
    if (row[index + 1] !== null) {
      paint.beginPath();
      paint.arc(px, y(row[index + 1]), 4, 0, Math.PI * 2);
      paint.fill();
    }
  }

  function compare(container, result, pivot, minutes) {
    if (!result.before || !result.after) {
      container.replaceChildren();
      return;
    }
    const sides = [result.before, result.after];
    const renderValue = (stats, key, kind, unit) => esc(measure(stats.metrics[key][kind], unit));
    const dates = [when(pivot - minutes * 60), when(pivot), when(pivot + minutes * 60)];
    const appList = stats => stats.apps.length
      ? `<ul>${stats.apps.map(([name, count]) => `<li>${esc(name)} (${esc(count)})</li>`).join("")}</ul>`
      : "Unavailable";
    container.innerHTML = `<h4>Before and after</h4>
      <p>${esc(dates[0])} to ${esc(dates[1])} (${esc(result.before.samples)} samples)<br>
         ${esc(dates[1])} to ${esc(dates[2])} (${esc(result.after.samples)} samples)</p>
      <div class="timeline220-table"><table>
        <caption>Metric averages, peaks and sample counts</caption>
        <thead><tr><th scope="col">Metric</th><th scope="col">Before average</th><th scope="col">After average</th>
          <th scope="col">Change</th><th scope="col">Before peak</th><th scope="col">After peak</th>
          <th scope="col">Before samples</th><th scope="col">After samples</th></tr></thead>
        <tbody>${metrics.map(([key, label, unit]) => {
          const [before, after] = sides.map(stats => stats.metrics[key].average);
          const delta = before === null || after === null ? null : Math.round((after - before) * 10) / 10;
          return `<tr><th scope="row">${label}</th>
            ${sides.map(stats => `<td>${renderValue(stats, key, "average", unit)}</td>`).join("")}
            <td>${delta > 0 ? "+" : ""}${esc(measure(delta, unit === "%" ? "pp" : unit))}</td>
            ${sides.map(stats => `<td>${renderValue(stats, key, "peak", unit)}</td>`).join("")}
            ${sides.map(stats => `<td>${esc(stats.metrics[key].count)}</td>`).join("")}</tr>`;
        }).join("")}</tbody>
      </table></div>
      <div class="timeline220-apps">
        <section><h5>Foreground apps before (${esc(result.before.appSamples)} samples)</h5>${appList(result.before)}</section>
        <section><h5>Foreground apps after (${esc(result.after.appSamples)} samples)</h5>${appList(result.after)}</section>
      </div>`;
  }

  function showApps(container, result) {
    const recent = result.points.filter((row, index, rows) => {
      if (!row[6]) return false;
      const prior = rows[index - 1];
      return !prior || prior[6] !== row[6] || row[0] - prior[0] > result.step * 1.5;
    }).slice(-15).reverse();
    container.hidden = !recent.length;
    container.innerHTML = recent.length ? `<summary>Recent foreground app observations</summary>
      <ul>${recent.map(row => `<li>${esc(when(row[0]))} · ${esc(row[6])}</li>`).join("")}</ul>` : "";
  }

  function open() {
    if (document.getElementById("timeline220")) return;
    const bg = document.createElement("div");
    bg.id = "timeline220";
    bg.className = "modal-bg";
    bg.innerHTML = `<section class="modal wide ar" role="dialog" aria-label="Performance Timeline" aria-describedby="timeline220-consent">
      <div class="card-head"><h3>Performance Timeline</h3><div class="spacer"></div><button type="button" class="btn sm" data-close>Close</button></div>
      <p id="timeline220-consent">Recording is off by default. When enabled, Lanes saves a local sample every minute while it runs.
        Samples can include hardware readings, the foreground app’s executable name, and available device connection status.
        Recording resumes when Lanes restarts and pauses when history fills.</p>
      <div class="toolrow">
        <button type="button" class="btn primary" data-record hidden></button>
        <button type="button" class="btn sm" data-clear hidden>Clear saved history</button>
      </div>
      <p role="status"></p>
      <form data-history hidden>
        <fieldset class="toolrow">
          <legend>History and comparison</legend>
          <label class="lbl">History period <select class="field" data-period>
            <option value="1h">Last hour</option><option value="24h" selected>Last 24 hours</option>
            <option value="7d">Last 7 days</option><option value="all">All saved samples</option>
          </select></label>
          <label class="lbl" data-device-row hidden>Connected device <select class="field" data-device>
            <option value="">Any device</option>
          </select></label>
          <label class="lbl">Compare around <input class="field" type="datetime-local" data-pivot></label>
          <label class="lbl" data-fold-row hidden>Repeated time <select class="field" data-fold>
            <option value="first">First occurrence</option><option value="last">Second occurrence</option>
          </select></label>
          <label class="lbl">Time on each side <select class="field" data-minutes>
            <option value="15">15 minutes</option><option value="60" selected>1 hour</option>
            <option value="360">6 hours</option><option value="1440">24 hours</option>
          </select></label>
          <button type="submit" class="btn sm">Refresh history</button>
        </fieldset>
      </form>
      <section data-chart hidden aria-label="Recorded readings">
        <label class="lbl">Chart metric <select class="field" data-metric>
          ${metrics.map(([, label], i) => `<option value="${i}">${label}</option>`).join("")}
        </select></label>
        <canvas width="780" height="228" aria-hidden="true"></canvas>
        <p class="small muted" data-dates></p>
        <label class="lbl">Inspect a recorded sample <input type="range" min="0" step="1" data-sample></label>
        <output data-detail aria-live="polite"></output>
        <p class="small muted" data-gap></p>
      </section>
      <details data-apps hidden></details>
      <div data-comparison></div>
    </section>`;
    const find = selector => bg.querySelector(selector);
    const close = find("[data-close]");
    const status = find('[role="status"]');
    const form = find("[data-history]");
    const fields = find("fieldset");
    const record = find("[data-record]");
    const clear = find("[data-clear]");
    const device = find("[data-device]");
    const pivotInput = find("[data-pivot]");
    const minutesInput = find("[data-minutes]");
    const metric = find("[data-metric]");
    const sample = find("[data-sample]");
    const canvas = find("canvas");
    const chart = find("[data-chart]");
    const detail = find("[data-detail]");
    let result, busy = false, enabled = false;
    const fold = find("[data-fold]");
    function comparisonTime() {
      const text = pivotInput.value;
      find("[data-fold-row]").hidden = true;
      if (!text) return null;
      const first = new Date(text);
      const wall = Date.parse(text + "Z");
      // Local date parsing normalizes nonexistent times. Reject this instead.
      if (!Number.isFinite(wall) || first.getTime() - first.getTimezoneOffset() * 60000 !== wall) return NaN;
      const next = new Date(first.getTime() + 86400000);
      const later = wall + next.getTimezoneOffset() * 60000;
      const repeated = later > first.getTime() && later - new Date(later).getTimezoneOffset() * 60000 === wall;
      find("[data-fold-row]").hidden = !repeated;
      const pivot = Math.floor((repeated && fold.value === "last" ? later : first.getTime()) / 1000);
      return pivot >= 0 && pivot <= 253402300799 ? pivot : NaN;
    }
    pivotInput.oninput = () => { fold.value = "first"; comparisonTime(); };

    function controls(data) {
      enabled = data.enabled;
      record.textContent = enabled ? "Stop recording" : "Start recording";
      record.hidden = !enabled && data.count >= data.capacity;
      clear.hidden = enabled || !data.count;
    }

    async function refreshDevices(api, hasHistory) {
      let choices = [];
      try {
        if (hasHistory && typeof api.device_choices220 === "function") choices = await api.device_choices220();
      } catch { return; }
      if (!Array.isArray(choices)) return;
      if (!bg.isConnected) return;
      const previous = hasHistory ? device.value : "";
      if (previous && !choices.some(row => row.id === previous)) {
        choices = [...choices, {id: previous, label: (device.selectedOptions?.[0]?.text || previous)}];
      }
      device.replaceChildren(new Option("Any device", ""), ...choices.map(row => new Option(row.label, row.id)));
      device.value = previous;
      find("[data-device-row]").hidden = !choices.length;
    }

    function inspect() {
      if (chart.hidden) return;
      const row = result.points[Number(sample.value)];
      const index = Number(metric.value);
      const label = `${when(row[0])} · ${metrics[index][1]} ${measure(row[index + 1], metrics[index][2])}`;
      sample.setAttribute("aria-valuetext", label);
      detail.textContent = `${label} · Foreground app ${row[6] || "unavailable"}`;
      draw(canvas, result.points, result, index, Number(sample.value));
      find("[data-gap]").textContent = result.points.some(point => point[index + 1] !== null)
        ? "Gaps indicate missing readings or time without samples." : "No readings for this metric in the selected period.";
    }

    function render(data, pivot, minutes) {
      const selectedTime = result?.points[Number(sample.value)]?.[0];
      result = data;
      const full = data.count >= data.capacity;
      controls(data);
      const state = full ? "History is full." : data.active ? "Recording." :
        data.enabled ? "Recording paused. Stop and start recording to retry." : "Recording is off.";
      status.textContent = `${state} ${data.count} of ${data.capacity} samples saved.` +
        (data.points.length ? "" : " No samples in this view.");
      form.hidden = false;
      chart.hidden = !data.points.length;
      if (!chart.hidden) {
        sample.max = data.points.length - 1;
        sample.disabled = data.points.length === 1;
        const previous = data.points.findIndex(row => row[0] === selectedTime);
        sample.value = previous === -1 ? sample.max : previous;
        find("[data-dates]").textContent = `${when(data.from)} to ${when(data.until)}`;
        inspect();
      }
      showApps(find("[data-apps]"), data);
      compare(find("[data-comparison]"), data, pivot, minutes);
    }

    async function perform(action, recording) {
      if (busy || !bg.isConnected) return;
      const focused = document.activeElement;
      busy = fields.disabled = record.disabled = clear.disabled = true;
      status.textContent = "Reading performance history…";
      const api = window.pywebview.api;
      try {
        const reply = action ? await action(api) : null;
        if (!bg.isConnected) return;
        if (reply?.error) {
          status.textContent = reply.error;
          return;
        }
        if (recording !== undefined) controls({enabled: recording, count: result?.count || 0, capacity: Infinity});
        if (action && recording === undefined) {
          result = undefined;
          chart.hidden = find("[data-apps]").hidden = clear.hidden = true;
          find("[data-comparison]").replaceChildren();
          device.value = "";
        }
        if (typeof api.timeline220_status === "function") {
          const state = await api.timeline220_status();
          if (!bg.isConnected) return;
          if (!state.error) controls(state);
        }
        const period = find("[data-period]").value;
        const pivot = comparisonTime();
        if (Number.isNaN(pivot)) {
          status.textContent = "Choose an existing local time from 1970 onward or clear the comparison date.";
          return;
        }
        const minutes = Number(minutesInput.value);
        const data = await api.timeline220_read(period, pivot, minutes, device.value || null);
        if (!bg.isConnected) return;
        if (data.error) {
          status.textContent = data.error;
          return;
        }
        render(data, pivot, minutes);
        await refreshDevices(api, Boolean(data.count));
      } catch {
        if (bg.isConnected) status.textContent = "Performance Timeline could not read local history. Try again.";
      } finally {
        busy = fields.disabled = record.disabled = clear.disabled = false;
        if (bg.isConnected && document.activeElement === document.body && (focused === record || focused === clear || form.contains(focused))) {
          (focused.hidden ? close : focused).focus({preventScroll: true});
        }
      }
    }

    form.onsubmit = e => {
      e.preventDefault();
      return perform();
    };
    record.onclick = () => {
      const requested = !enabled;
      return perform(api => api.timeline220_record(requested), requested);
    };
    clear.onclick = () => perform(api => api.timeline220_clear(true));
    metric.onchange = sample.oninput = inspect;
    canvas.onclick = e => {
      if (chart.hidden) return;
      const x = e.offsetX * canvas.width / canvas.clientWidth;
      const target = result.from + (result.until - result.from) * (x - side) / (canvas.width - side - 12);
      let nearest = 0;
      result.points.forEach((row, i) => {
        if (Math.abs(row[0] - target) < Math.abs(result.points[nearest][0] - target)) nearest = i;
      });
      sample.value = nearest;
      inspect();
    };
    function connect() {
      const api = window.pywebview?.api;
      if (["timeline220_read", "timeline220_record", "timeline220_clear"].every(key => typeof api?.[key] === "function")) {
        window.removeEventListener("pywebviewready", connect);
        form.hidden = false;
        perform();
      } else {
        status.textContent = "Performance Timeline is available in the Lanes desktop app.";
      }
    }
    function dismiss() {
      window.removeEventListener("pywebviewready", connect);
      unmount();
    }
    const unmount = mountModal(bg, dismiss, close);
    close.onclick = dismiss;
    window.addEventListener("pywebviewready", connect);
    connect();
  }

  window.Lanes220_timeline = {open};
})();
