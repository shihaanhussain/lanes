/* App report: what an installed app is, what it does on this PC and what could drive it. Uses app.js' helpers. */
const AR_KIND = { open: ["Open source", "done"], free: ["Free", "done"], paid: ["Paid", ""], closed: ["Closed source", ""] };
function arRows(r) {
  const wait = `<span class="muted">Reading…</span>`, loading = p => r.loading.includes(p), none = t => `<span class="muted">${t}</span>`;
  const code = xs => xs.map(x => `<code>${esc(x)}</code>`).join(" ");
  const s = r.signed || {}, l = r.licence || {}, run = r.running, net = r.net;
  const signed = s.state === "yes" ? `Signed by ${esc(s.by || "its maker")}` : s.state === "package" ? "Installed by Windows as an app package"
    : s.state === "bad" ? `<span class="bad">Changed after ${esc(s.by || "its maker")} signed it.</span> Damage or a patch can do that. A fresh copy from the maker settles it.`
    : s.state === "no" ? "Not signed. Common for small and open source apps, but Windows can't confirm who made it." : none(r.exe ? "Windows couldn't confirm the signature" : "Not known");
  const licence = l.name ? `${AR_KIND[l.kind] ? `<span class="chip ${AR_KIND[l.kind][1]}">${AR_KIND[l.kind][0]}</span> ` : ""}${esc(l.name)} <span class="muted small">· from ${esc(l.from)}</span>${l.kind === "closed" ? `<div class="muted small">This doesn't say whether it costs money.</div>` : ""}` : none("Not known");
  const starts = [...r.startup.map(x => `${esc(x.name)}${x.on === false ? " (off)" : x.on === null ? " (can start with Windows)" : ""}`), ...r.services.map(x => `${esc(x.name)} (service${x.auto ? "" : ", when needed"})`),
    ...(r.tasks || []).map(x => `${esc(x)} (scheduled task)`)];
  const drive = [
    r.commands.length && ["Commands", `${code(r.commands.map(c => c.name))}${r.more_commands ? ` <span class="muted">and ${r.more_commands} more</span>` : ""}${r.commands.some(c => c.path) ? `<div class="muted small">Works in any terminal: ${esc(r.commands.filter(c => c.path).map(c => c.name).join(", "))}</div>` : ""}`],
    r.automation.length && ["Windows automation", `${code(r.automation)}<div class="muted small">Scripts can open and control it by this name.</div>`],
    r.scripts.length && ["Scripts", code(r.scripts)], r.plugins.length && ["Plug-ins", code(r.plugins)],
    r.links.length && ["Links", code(r.links.map(x => x + ":"))],
    r.ports?.length && ["Local ports", `${code(r.ports.map(String))}<div class="muted small">It's listening here now. Other programs may be able to talk to it.</div>`]].filter(Boolean);
  const known = r.folder || r.store;
  return [["About", [
      ["Made by", esc(r.publisher) || none("Not known")], ["Version", `${esc(r.version) || none("Not known")}${loading("licence") ? "" : r.update ? ` <span class="chip warn">${esc(r.update)} is out</span>` : r.catalogue ? ` <span class="muted small">· no newer one in winget's catalogue</span>` : ""}`],
      ["Signature", loading("signed") ? wait : signed], ["Licence", loading("licence") ? wait : licence], ["Size", r.size ? fmtB(r.size) : none("Not known")],
      ["Folder", r.folder ? `<span class="ar-path">${esc(r.folder)}</span>${r.found === "name" ? `<div class="muted small">Found by its name; Windows doesn't say.</div>` : ""}` : none("Windows doesn't say where it is")]]],
    ["On this PC", !known ? [["Use", none("Not known without its folder")]] : [
      ["Runs by itself", starts.length || !loading("signed") ? starts.join("<br>") || "Nothing" : wait],
      ["Right now", loading("running") ? wait : !run ? none("Not known") : run.n ? `${run.n} process${run.n > 1 ? "es" : ""}, ${fmtB(run.ram)} RAM, ${run.cpu}% processor` : "Not running"],
      ["Internet, 30 days", loading("net") ? wait : net ? `${fmtB(net.down)} down, ${fmtB(net.up)} up` : none("Windows didn't share its records")]]],
    ["What can drive it", drive.length ? drive : [["", none(loading("running") ? "Reading…" : known ? "Lanes found nothing: no commands, automation, scripts, plug-ins or links." : "Not known without its folder")]]]];
}
function openReport(id, name) {
  const bg = document.createElement("div");
  bg.className = "modal-bg";
  bg.innerHTML = `<div class="modal ar" role="dialog" aria-modal="true" aria-label="Report on ${esc(name)}"><h3>${esc(name)}</h3><div class="ar-body"><span class="muted">Reading…</span></div>
    <div class="muted small">Lanes only looks: the app isn't started and its code isn't read. Licence and updates come from winget, which asks Microsoft's catalogue about this app.</div>
    <div class="acts"><button class="btn" data-x>Close</button></div></div>`;
  let timer = 0, rev = 0, closed = false, more = true, last = "";
  const onVis = () => { if (closed) return; clearTimeout(timer); timer = 0; ++rev; if (!document.hidden && more) tick(); };
  const close = () => { closed = true; ++rev; clearTimeout(timer); timer = 0; document.removeEventListener("visibilitychange", onVis); unmount(); };
  bg.addEventListener("click", e => { if (e.target === bg || e.target.closest("[data-x]")) close(); });
  const unmount = mountModal(bg, close);
  const tick = async () => {
    clearTimeout(timer); timer = 0;
    if (closed || document.hidden) return;
    const mine = ++rev;
    let r;
    try { r = await call("app_report", id); } catch {
      if (closed || mine !== rev) return;
      if (!last) $(".ar-body", bg).innerHTML = `<p class="muted">Couldn't read the report. Retrying…</p>`;
      if (!document.hidden) timer = setTimeout(tick, 1500);
      return;
    }
    if (closed || mine !== rev) return;
    if (!r) { if (!last) $(".ar-body", bg).innerHTML = `<p class="muted">Report unavailable.</p>`; more = false; return; }
    const html = r.error ? `<p>${esc(r.error)}</p>` : arRows(r).map(([h, rows]) => `<h4>${h}</h4><dl>${rows.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join("")}</dl>`).join("");
    if (html !== last) $(".ar-body", bg).innerHTML = last = html;
    more = !r.error && r.loading.length > 0;
    if (more && !document.hidden) timer = setTimeout(tick, 600);
  };
  document.addEventListener("visibilitychange", onVis);
  tick();
}
