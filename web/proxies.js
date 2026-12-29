/* Proxies: what goes through which one. Three layouts of the same choices, picked in Settings. */
const PX = { s: null, sel: "", work: "", edit: "", got: null, busy: new Set(), saving: false };
const PX_USE = { apps: ["net", "Browsers and most apps", "Those that follow Windows' setting"], downloads: ["download", "Lanes downloads", "Files and videos"], torrents: ["magnet", "Torrents", "Need SOCKS5"] };
const PX_NOTE = `<p class="u-note">Sites normally see the proxy address for traffic routed through it. The proxy operator can see which sites you open. Some apps and most games don't use it. It works while Lanes is open, and closing Lanes puts Windows' own setting back.</p>`;
const pxOf = i => PX.s.proxies.find(p => p.id === i), pxKind = p => p.kind === "http" ? "HTTP" : "SOCKS5";
const pxName = i => pxOf(i)?.name || (i ? "Missing proxy" : "Direct");
const pxLand = c => { try { return c ? new Intl.DisplayNames(["en"], { type: "region" }).of(c) : ""; } catch { return ""; } };
const pxActive = u => u === "apps" && PX.s.lost ? "" : PX.s.use[u];
const pxIn = p => Object.keys(PX_USE).filter(u => pxActive(u) === p.id);
const pxSpeed = p => PX.busy.has(p.id) ? "testing…" : p.stuck || (p.said && !p.said.ok) ? "didn't answer" : p.said ? `${esc(p.said.ms)} ms` : "not tested yet";
const pxFoot = more => `<div class="u-foot">${more}${aiTxt("find", "Search and favorites")}${aiTxt("mesh", "Use my device")}<span class="spacer"></span>${aiTxt("layout", "Layout")}</div>`;
// The directory is descriptive only. A fresh proxy test supplies the exit country.
const PX_FIND = { favorites: new Set(), only: false, places: null };
const PX_STARS = "lanes-proxy-favorites";
const pxTor = p => p?.kind === "socks5" && [9050, 9150].includes(Number(p.port)) &&
  /^(localhost|127\.\d+\.\d+\.\d+|::1)$/i.test(p.host);
const pxReason = p => pxTor(p) ? "Unavailable with local Tor" : "Torrents need SOCKS5";
const PX_SETUP = `<details><summary>Free proxies from Webshare</summary>
  <p>A separate free Webshare account includes 10 HTTP or SOCKS5 proxies sharing 1 GB per month. No payment card required. Locations depend on what Webshare assigns.</p>
  <p>Copy the assigned address and port below. Choose the matching kind and enter the proxy credentials from the dashboard, never your account password. Saving and testing does not enable the proxy.</p>
  <button type="button" class="btn sm" data-do="webshare">Open Webshare in browser</button></details>
  <details id="px-mesh"><summary>Use a proxy on your own device</summary>
  <p>Connect both devices to your private network, such as an EasyTier mesh. The other device must already run an HTTP or SOCKS5 proxy that you control. A mesh alone does not provide a proxy.</p>
  <p>Restrict the proxy to trusted peers. Enter the device’s private address and proxy port (for example, 10.20.0.5:1080), select the matching kind and give it a name. Use the separate sign-in fields if required.</p>
  <p>The test checks the address Cloudflare sees. Then choose which apps use the proxy. Keep the other device and mesh connected.</p></details>
  <details><summary>Already running Tor on this PC?</summary>
  <p>Only use this if you already run Tor on 127.0.0.1 port 9050. Lanes does not start it. Ordinary browsers can still identify you. Use Tor Browser for private browsing. Never use Tor for torrents.</p>
  <button type="button" class="btn sm" data-do="tor">Fill local SOCKS5 address</button></details>`;
function pxReadStars() {
  try {
    const ids = JSON.parse(localStorage.getItem(PX_STARS) || "[]");
    if (Array.isArray(ids)) PX_FIND.favorites = new Set(ids.filter(id => pxOf(id)));
  } catch { /* Keep session favorites if local storage is unavailable. */ }
}
function pxToggleStar(id) {
  if (!pxOf(id)) return;
  const stars = PX_FIND.favorites;
  if (stars.has(id)) stars.delete(id); else stars.add(id);
  try { localStorage.setItem(PX_STARS, JSON.stringify([...stars].filter(i => pxOf(i)))); }
  catch { toast("Favorites will last until this page closes."); }
}
function pxResults(query) {
  const q = query.trim().toLowerCase(), places = PX_FIND.places;
  const lands = q && /[\p{L}\p{N}]/u.test(q) && places ? new Set(places.search(q).map(place => place.code)) : null;
  const rows = [];
  for (const p of PX.s.proxies) {
    const star = PX_FIND.favorites.has(p.id);
    if (PX_FIND.only && !star) continue;
    const code = p.said?.ok ? p.said.land : "";
    const country = code && (places?.list.find(x => x.code === code)?.name || pxLand(code));
    if (q && ![p.name, p.host, country, code].some(v => v && v.toLowerCase().includes(q)) && !lands?.has(code)) continue;
    rows.push(`<div class="u-row"><div><b class="el">${esc(p.name)}${pxIn(p).length ? "<em>In use</em>" : ""}</b>
      <small class="el">${esc([pxKind(p), p.host, country || "Unknown location"].join(" · "))} · ${pxSpeed(p)}</small></div>
      <button class="u-txt" data-do="star" data-id="${esc(p.id)}" aria-pressed="${star}">${star ? "★ Favorite" : "☆ Favorite"}</button>
      ${aiTxt("test", "Test", p.id)}${aiTxt("edit", "Change", p.id)}${aiTxt("assign", "Use for…", p.id)}</div>`);
  }
  return rows.join("") || `<p class="u-note" role="status">${PX_FIND.only ? "No matching favorites. Turn off Favorites to see other proxies." : "No saved proxies match. Clear the search and test a proxy to check its location."}</p>`;
}
function pxUpdateResults() {
  const input = $("#px-query"), results = $("#px-matches");
  if (PX.work !== "find" || !input || !results) return;
  pageContent(results, pxTop() + pxResults(input.value));
  for (const b of $$("button[data-id]", results)) {
    const p = pxOf(b.dataset.id);
    if (p) b.setAttribute("aria-label", b.textContent + " " + p.name);
  }
}
async function pxFind() {
  PX.work = "find"; PX.edit = ""; PX_FIND.only = false;
  pxReadStars();
  pxDraw();
  $("#px-query")?.focus();
  if (!PX_FIND.places && window.loadVpnPlaces) {
    try { PX_FIND.places = await window.loadVpnPlaces(); }
    catch { if (PX.work === "find" && tab === "proxies") toast("Region search is unavailable. Try a name or country."); }
    pxUpdateResults();
  }
}
function pxTop() {  // what needs the user, above every layout
  const s = PX.s, stuck = Object.keys(PX_USE).map(u => pxOf(s.use[u])).find(p => p?.stuck);
  const missing = Object.keys(PX_USE).find(u => s.use[u] && !pxOf(s.use[u]));
  if (missing) return `<div class="u-tell" role="alert"><p>${PX_USE[missing][1]}: Missing proxy</p>${aiBtn("clear", "Direct", "ghost", missing)}</div>`;
  return s.lost ? `<div class="u-tell"><p>Another program changed Windows' proxy setting, so your apps don't go through ${esc(pxName(s.use.apps))} now.</p>${aiBtn("again", `Use ${esc(pxName(s.use.apps))} again`)}${aiBtn("clear", "Leave it", "ghost", "apps")}</div>`
    : stuck ? `<div class="u-tell"><p>${esc(stuck.name)}: ${esc(stuck.stuck)} Nothing gets out through it until it answers.</p>${aiBtn("test", "Test", "", stuck.id)}${aiBtn("direct", "Everything direct", "ghost")}</div>`
      : s.other ? `<p class="u-say">Windows already uses a proxy that something else set up. Lanes notes it, and puts it back when you turn yours off.</p>` : "";
}
const pxGoes = u => { return `<button class="u-pick" data-pick="${u}" aria-haspopup="menu" aria-label="${PX_USE[u][1]}: ${esc(pxName(PX.s.use[u]))}"><span class="el">${esc(pxName(PX.s.use[u]))}</span>${icon("chev")}</button>`; };
const PX_PAGE = {
  route() {
    const s = PX.s, p = pxOf(pxActive("apps")), ip = p?.said?.ip, unknown = s.lost || s.other || (s.use.apps && !p) || p?.stuck;
    return `${pxTop()}<div class="px-route"><div><div><h2>${unknown ? "Browsers and most apps" : p ? `Going through ${esc(p.name)}` : "Going direct"}</h2><small>${unknown ? s.other ? "Windows" : esc(pxName(s.use.apps)) : "Browsers and most apps"}</small></div><span class="spacer"></span>${aiSwitch("apps", !!p, "Browsers and most apps use a proxy", !!s.lost)}</div>
      ${unknown ? "" : `<div class="px-way${p ? " on" : ""}"><i></i><div><span>${icon("monitor")}</span><b>This PC</b><small>${p ? "Using a proxy" : "Sites see your address"}</small></div>${p ? `<div class="mid"><span>${icon("server")}</span><b class="el">${esc(p.name)}</b><small>${pxSpeed(p)}</small></div>` : ""}<div><span>${icon("net")}</span><b>The internet</b><small>${p ? ip ? `Sees ${esc(ip)}` : "Sees the proxy's address" : "No proxy between"}</small></div></div>`}</div>
      <div class="px-also">${["downloads", "torrents"].map(u => `<div><span>${PX_USE[u][1]}</span>${pxGoes(u)}</div>`).join("")}</div>
      <section class="px-list"><h2>Your proxies</h2>${s.proxies.map(x => `<div class="u-row"><span class="ap-ic">${icon("server")}</span><div><b class="el">${esc(x.name)}${x === p ? "<em>In use</em>" : ""}</b><small class="el">${pxKind(x)}, ${esc(x.host)}, ${pxSpeed(x)}</small></div>${x === p ? "" : aiTxt("use", "Use this", x.id)}${aiTxt("test", "Test", x.id)}${aiTxt("edit", "Change", x.id)}</div>`).join("")}</section>${pxFoot(aiBtn("add", "Add a proxy"))}${PX_NOTE}`;
  },
  columns() {
    const s = PX.s, p = pxOf(PX.sel) || pxOf(s.use.apps) || s.proxies[0]; PX.sel = p.id;
    return `${pxTop()}<div class="px-cols"><nav aria-label="What goes through ${esc(p.name)}"><h3>Use ${esc(p.name)} for</h3>${Object.entries(PX_USE).map(([u, [i, name]]) => { const no = !pxFits(u, p.id); return `<label class="${no ? "off" : ""}"${no ? ` title="${pxReason(p)}"` : ""}>${icon(i)}<span>${name}</span>${aiSwitch("for-" + u, pxActive(u) === p.id, name, no, "span")}</label>`; }).join("")}<h3>Always direct</h3><p>Your home network</p>${aiTxt("direct", "Everything direct")}</nav>
      <div><button class="px-drop" data-do="add">${icon("plus")}<span>Add a proxy</span></button>${s.proxies.map(x => `<button class="px-it" data-do="sel" data-id="${esc(x.id)}" aria-pressed="${x === p}"><span class="ap-ic">${icon("server")}</span><span><b class="el">${esc(x.name)}</b><small class="el">${pxIn(x).length ? "In use, " : ""}${pxKind(x)}</small></span><small>${pxSpeed(x)}</small></button>`).join("")}</div>
      <aside aria-label="About this proxy"><h2 class="el">${esc(p.name)}</h2><small>${pxIn(p).length ? "In use for " + aiList(pxIn(p).map(u => ({ apps: "most apps", downloads: "downloads", torrents: "torrents" })[u]), "and") : "Not in use"}</small><div class="px-acts">${aiBtn("test", "Test", "primary", p.id)}${aiBtn("edit", "Change", "", p.id)}${aiBtn("remove", "Remove", "ghost", p.id)}</div>
      <dl class="px-kv">${[["Kind", pxKind(p)], ["Address", p.host], ["Port", p.port], ["Sign-in", p.user ? p.locked ? `${p.user}, password kept` : p.user : "None"], ["Speed", pxSpeed(p)], ["Sites see", p.said?.ok ? [p.said.ip, pxLand(p.said.land)].filter(Boolean).join(", ") : "Test it to find out"]].map(([k, v]) => `<div><dt>${k}</dt><dd>${esc(v)}</dd></div>`).join("")}</dl>${p.said && !p.said.ok ? `<p class="u-say">${esc(p.said.why)}</p>` : ""}</aside></div>${pxFoot("")}${PX_NOTE}`;
  },
  wires() {
    const s = PX.s, left = (i, name, what, u) => `<${u ? `button data-pick="${u}" aria-haspopup="menu" aria-label="${name}: ${esc(pxName(s.use[u]))}"` : "div"} class="px-from"><span class="ap-ic">${icon(i)}</span><span><b class="el">${name}</b><small class="el">${what}</small></span><i data-end="${u || i}"></i></${u ? "button" : "div"}>`;
    return `${pxTop()}<div class="px-wires"><div>${Object.entries(PX_USE).map(([u, [i, n, w]]) => left(i, n, w, u)).join("")}${left("home", "Your home network", "Always direct")}</div><div></div><div><div class="px-to${Object.values(s.use).includes("") ? "" : " idle"}" data-node="">${icon("net")}<span><b>Direct</b><small>No proxy</small></span></div>${s.proxies.map(p => `<button class="px-to${pxIn(p).length ? " on" : ""}" data-node="${esc(p.id)}" data-more="${esc(p.id)}" aria-haspopup="menu">${icon("server")}<span><b class="el">${esc(p.name)}</b><small class="el">${pxKind(p)}, ${pxSpeed(p)}</small></span></button>`).join("")}</div><svg aria-hidden="true"></svg></div>
      ${pxFoot(aiBtn("add", "Add a proxy") + aiBtn("direct", "Everything direct", "ghost") + `<small>Drag a line to another place, or click what it starts from</small>`)}${PX_NOTE}`;
  },
  find() {
    return `<div class="toolrow"><input class="field" type="search" id="px-query" spellcheck="false" autocomplete="off" maxlength="128" aria-label="Search saved proxies" placeholder="Name, address, country or region">
      <button class="btn sm" data-do="favorites" aria-pressed="false">Favorites</button>${aiBtn("back", "Back", "ghost")}</div>
      <p class="u-note">Test a proxy to see the exit location reported in this session. Searching or starring a proxy leaves routes unchanged.</p>
      <div id="px-matches"></div>`;
  },
  form() {
    const p = pxOf(PX.edit), first = !PX.s.proxies.length;
    const form = `<form class="px-form" autocomplete="off">${p ? "" : PX_SETUP}<label class="lbl">Address and port<input class="field" id="px-at" required spellcheck="false" placeholder="proxy.example.com:1080" value="${p ? esc(p.host.includes(":") ? `[${p.host}]:${p.port}` : `${p.host}:${p.port}`) : ""}"></label><p class="u-note">You can paste a whole link, or address:port:name:password.</p>
      <div class="lbl">Kind<div class="px-kind" role="radiogroup" aria-label="Kind">${[["http", "HTTP"], ["socks5", "SOCKS5"]].map(([k, n]) => `<label><input type="radio" name="px-kind" value="${k}"${(p?.kind || "http") === k ? " checked" : ""}><span>${n}</span></label>`).join("")}</div></div>
      <label class="lbl">Name<input class="field" id="px-name" maxlength="30" placeholder="London" value="${esc(p?.name || "")}"></label><div class="px-two"><label class="lbl">Sign-in name, if it has one<input class="field" id="px-user" spellcheck="false" autocomplete="off" value="${esc(p?.user || "")}"></label><label class="lbl">Password<input class="field" id="px-word" type="password" autocomplete="new-password" placeholder="${p?.locked ? "Kept. Type to change it" : ""}"></label></div>
      <p class="u-say" id="px-why" role="alert" hidden></p><div class="u-foot"><button class="btn primary" type="submit">Save and test</button>${first ? "" : aiBtn("back", "Back", "ghost").replace("<button", `<button type="button"`)}${p ? `<span class="spacer"></span>${aiBtn("remove", "Remove", "ghost", p.id).replace("<button", `<button type="button"`)}` : ""}</div>
      <p class="u-note">Windows locks the password to your account on this PC. The test asks a Cloudflare page which address it sees.</p></form>`;
    return first ? `<div id="px-warning">${pxTop()}</div><div class="u-first"><div><h1>Go out through another address</h1><p>Send your browser, your downloads or your torrents through a proxy you have, each through a different one if you like.</p><p>Lanes doesn't come with proxies. Use one from a provider you trust or from your work, or run your own.</p>${PX_NOTE}</div><div>${form}</div></div>` : form;
  },
  done() {
    const p = pxOf(PX.edit), t = p.said || PX.failed || { ok: false, why: "Test again." }, use = Object.entries(PX_USE).filter(([u]) => pxFits(u, p.id));
    if (PX.busy.has(p.id)) return `<div class="px-done"><div class="px-ok wait" role="status" tabindex="-1">${icon("net")}<div><b>Testing ${esc(p.name)}…</b><small>This can take a few seconds</small></div></div></div>`;
    return `<div class="px-done"><div role="status" class="px-ok${t.ok ? "" : " bad"}">${icon(t.ok ? "net" : "x")}<div><b>${t.ok ? `It works, ${esc(t.ms)} ms` : "It doesn't work yet"}</b><small>${t.ok ? `Sites see ${esc(t.ip)}${pxLand(t.land) ? `, ${esc(pxLand(t.land))},` : ""} instead of your own address` : esc(t.why)}</small></div></div>
      ${t.ok ? `<h2>Use it for</h2>${use.map(([u, [i, n]]) => `<label class="px-for"><span>${n}</span><span class="switch"><input type="checkbox" data-for="${u}"${PX.s.use[u] === p.id ? " checked" : ""}><span></span></span></label>`).join("")}<div class="u-foot">${aiBtn("start", "Done", "primary")}${aiBtn("later", "Not now", "ghost")}</div>`
        : `<div class="u-foot">${aiBtn("edit", "Change it", "primary", p.id)}${aiBtn("test", "Test again", "", p.id)}${aiBtn("later", "Keep it for later", "ghost")}</div>`}</div>`;
  },
};
function pxDraw() {
  if (!PX.s) return;
  const s = PX.s; if ((PX.edit || PX.work === "done") && !pxOf(PX.edit)) PX.edit = PX.work = "";
  const work = PX.work === "done" ? "done" : !s.proxies.length || PX.work === "form" ? "form" : PX.work === "find" ? "find" : Layouts.get("px"), el = $("#px-body");
  if (tab === "proxies") $("#place-title").textContent = work === "form" && s.proxies.length ? PX.edit ? `Change ${pxOf(PX.edit).name}` : "Add a proxy" : work === "done" ? pxOf(PX.edit).name : "Proxies";
  const key = work + PX.edit + (work === "form" && !s.proxies.length ? "-first" : "");
  if (work === "done" && PX.got !== pxOf(PX.edit).said?.at) PX.got = null;
  if (work === "form" && el.dataset.key === key && $("#px-warning", el)) setVal($("#px-warning", el), pxTop());
  if ((work === "form" || work === "done" && PX.got != null) && el.dataset.key === key && el.dataset.v !== "") return;  // what is typed or ticked stays
  pageContent(el, PX_PAGE[work]());
  if (el.dataset.key !== key) {
    el.dataset.key = key;
    const sc = $("#v-proxies")?.closest?.(".scroll");
    if (sc) sc.scrollTop = 0; else $("#v-proxies").scrollTop = 0;
    if (tab === "proxies" && work === "form" && s.proxies.length && el.contains(document.activeElement)) $("#px-at").focus({ preventScroll: true });
  }
  PX.got = work === "done" && !PX.busy.size ? pxOf(PX.edit).said?.at : null;
  for (const b of $$("button[data-id]", el)) {
    const p = pxOf(b.dataset.id);
    if (p && b.dataset.do !== "sel") b.setAttribute("aria-label", b.textContent + " " + p.name);
  }
  if (work === "wires") pxLines();
  if (work === "find") pxUpdateResults();
}
// ---------- wires ----------
const pxAt = (el, box, side) => { const r = el.getBoundingClientRect(); return [(side ? r.right : r.left) - box.left, r.top + r.height / 2 - box.top]; };
const pxCurve = ([a, b], [c, d]) => `M${a} ${b}C${(a + c) / 2} ${b} ${(a + c) / 2} ${d} ${c} ${d}`;
function pxLines(held, to) {
  const box = $(".px-wires"), svg = box && $(":scope > svg", box); if (!svg) return;
  const b = box.getBoundingClientRect(), near = $$(".px-to", box);
  setVal(svg, [...Object.keys(PX_USE), "home"].map(u => {
    const from = pxAt($(`[data-end="${u}"]`, box), b, true), i = PX.s.use[u] || "", node = near.find(n => n.dataset.node === i);
    if (u === "apps" && (PX.s.lost || PX.s.other)) return "";
    return `<path class="${held === u ? "held" : i ? "on" : ""}" d="${pxCurve(from, held === u ? to : node ? pxAt(node, b) : [from[0] + 60, from[1]])}"/>`;
  }).join(""));
}
new ResizeObserver(() => { if (tab === "proxies") pxLines(); }).observe($("#px-body"));
let pxPull = null;
$("#v-proxies").addEventListener("pointerdown", e => { const f = e.button === 0 && e.target.closest(".px-from[data-pick]"); if (f && !PX.saving) pxPull = { u: f.dataset.pick, x: e.clientX, y: e.clientY, id: e.pointerId, on: false }; });
addEventListener("pointermove", e => {
  if (!pxPull || e.pointerId !== pxPull.id) return;
  if (!pxPull.on && Math.hypot(e.clientX - pxPull.x, e.clientY - pxPull.y) < 6) return;
  const box = $(".px-wires"); if (!box) { pxPull = null; return; }
  pxPull.on = true; box.classList.add("pulling"); e.preventDefault();
  const n = document.elementFromPoint(e.clientX, e.clientY)?.closest(".px-to"), b = box.getBoundingClientRect(), ok = n && pxFits(pxPull.u, n.dataset.node);
  $$(".px-to", box).forEach(x => { x.classList.toggle("near", x === n && ok); x.classList.toggle("no", !pxFits(pxPull.u, x.dataset.node)); });
  pxPull.to = ok ? n.dataset.node : null;
  pxLines(pxPull.u, ok ? pxAt(n, b) : [e.clientX - b.left, e.clientY - b.top]);
});
const pxDrop = e => {
  const p = pxPull; if (p && e.pointerId !== p.id) return; pxPull = null; if (!p?.on) return;
  $(".px-wires")?.classList.remove("pulling"); $$(".px-to").forEach(x => x.classList.remove("near", "no"));
  const eat = x => { x.stopPropagation(); x.preventDefault(); };  // the click that ends a drag isn't a click
  addEventListener("click", eat, { capture: true, once: true }); setTimeout(() => removeEventListener("click", eat, true), 0);
  if (tab === "proxies" && e.type === "pointerup" && p.to != null && document.elementFromPoint(e.clientX, e.clientY)?.closest(".px-to")?.dataset.node === p.to) pxUse(p.u, p.to); else pxLines();
};
addEventListener("pointerup", pxDrop); addEventListener("pointercancel", pxDrop);
const pxFits = (u, i) => u !== "torrents" || !i || (pxOf(i)?.kind === "socks5" && !pxTor(pxOf(i)));
// ---------- doing it ----------
const loadProxies = pagePoll("proxies", 3000, () => call("px_state"), s => { PX.s = s; if (!pxPull?.on) pxDraw(); return Object.values(s.use).some(Boolean); }, true);
const pxWork = work => pageWork(PX, loadProxies, work);
const pxUse = (u, i) => pxWork(() => pxRoute(u, i));
async function pxRoute(u, i, quiet) {
  if (!pxFits(u, i)) { toast(pxReason(pxOf(i))); return false; }
  const old = PX.s.use[u], why = await call("px_use", u, i);
  if (why) toast(why, 5000);
  else if (!quiet && old !== i) toast(`${PX_USE[u][1]}: ${pxOf(i)?.name || "direct"}. ${{ apps: "Pages that are open may need loading again.", downloads: "", torrents: i ? "They only find people through trackers now." : "" }[u]}`, 5000);
  return !why;
}
const pxPick = (b, u) => popMenu(b, [{ head: PX_USE[u][1] }, { label: "Direct", on: !PX.s.use[u], run: () => pxUse(u, "") }, ...PX.s.proxies.map(p => ({ label: pxFits(u, p.id) ? p.name : `${p.name}: ${pxReason(p)}`, on: pxActive(u) === p.id, off: !pxFits(u, p.id), run: () => pxUse(u, p.id) }))]);
async function pxTest(i) {
  if (PX.busy.has(i)) return;
  PX.busy.add(i); PX.got = PX.failed = null;
  try {
    if (PX.work === "done") await loadProxies();
    else pxDraw();
    const t = await call("px_test", i), p = pxOf(i);
    if (p && PX.work !== "done") toast(t.ok ? `${p.name}: ${t.ms} ms. Sites see ${t.ip}.` : `${p.name}: ${t.why}`, 5000);
    if (p) { p.said = t; if (t.ok) p.stuck = ""; }
    if (!t.ok) PX.failed = t;
  } catch {
    PX.failed = { ok: false, why: "Test again." };
    const p = pxOf(i);
    if (p) p.said = null;
  } finally {
    PX.busy.delete(i);
    if (tab === "proxies" && pxOf(i)) pxDraw();
  }
}
const pxDo = {
  layout: b => Layouts.menu("px", b), add: () => { PX.work = "form"; PX.edit = ""; }, back: () => { PX.work = PX.edit = ""; }, later: () => { PX.work = PX.edit = ""; }, sel: b => { PX.sel = b.dataset.id; }, edit: b => { PX.edit = b.dataset.id; PX.work = "form"; },
  use: b => pxRoute("apps", b.dataset.id), again: () => pxRoute("apps", PX.s.use.apps, true), clear: b => pxRoute(b.dataset.id, "", true), test: b => pxTest(b.dataset.id),
  direct: async () => { for (const u in PX_USE) if (PX.s.use[u] && !await pxRoute(u, "", true)) return; toast("Everything goes direct."); },
  async start() {
    const checks = $$("#px-body [data-for]"), btns = $$("#px-body [data-do]"), id = PX.edit;
    const routes = checks.map(e => [e.dataset.for, e.checked]);
    [...checks, ...btns].forEach(e => e.disabled = true);
    try {
      for (const [u, checked] of routes) {
        const want = checked ? id : PX.s.use[u] === id ? "" : PX.s.use[u];
        if (want !== PX.s.use[u] && !await pxRoute(u, want, true)) return;
      }
      PX.work = PX.edit = "";
    } finally { [...checks, ...btns].forEach(e => e.disabled = false); }
  },
  async remove(b) { const p = pxOf(b.dataset.id), on = pxIn(p).length; if (!await modal({ title: `Remove ${p.name}?`, body: on ? "What goes through it goes direct from now on, with your own address." : "Its saved password goes too.", ok: "Remove", danger: true })) return; const why = await call("px_remove", p.id); if (why) return toast(why, 5000); PX.work = PX.edit = ""; },
};
$("#v-proxies").addEventListener("click", e => {
  const b = e.target.closest("[data-do]"), pick = e.target.closest("[data-pick]"), more = e.target.closest("[data-more]");
  if (PX.saving) return;
  if (pick) return pxPick(pick, pick.dataset.pick);
  if (more) { const p = pxOf(more.dataset.more); return popMenu(more, [{ head: p.said?.ok ? `Sites see ${p.said.ip}` : p.name }, { label: "Test", run: () => pxTest(p.id) }, { label: "Use it for most apps", on: pxActive("apps") === p.id, run: () => pxUse("apps", p.id) }, { label: "Change", run: () => { pxDo.edit({ dataset: { id: p.id } }); pxDraw(); } }, "-", { label: "Remove", run: () => pxWork(() => pxDo.remove({ dataset: { id: p.id } })) }]); }
  if (!b) return;
  const d = b.dataset.do;
  if (d === "webshare") return call("vpn_site", "webshare").catch(() => {});
  if (d === "tor") {
    if (PX.edit || ["#px-at", "#px-user", "#px-word"].some(id => $(id).value)) {
      toast("Clear the address and sign-in fields before filling local Tor.");
      return;
    }
    $("#px-at").value = "127.0.0.1:9050";
    $('#px-body [name=px-kind][value="socks5"]').checked = true;
    if (!$("#px-name").value) $("#px-name").value = "Local Tor";
    $("#px-at").focus();
    return;
  }
  if (d === "find") return pxFind();
  if (d === "mesh") {
    pxDo.add(); pxDraw();
    $("#px-mesh").open = true;
    $("#px-at").focus({ preventScroll: true });
    return;
  }
  if (d === "favorites") {
    PX_FIND.only = !PX_FIND.only;
    b.setAttribute("aria-pressed", String(PX_FIND.only));
    b.textContent = PX_FIND.only ? "★ Favorites" : "Favorites";
    return pxUpdateResults();
  }
  if (d === "star") { pxToggleStar(b.dataset.id); return pxUpdateResults(); }
  if (d === "assign") {
    const p = pxOf(b.dataset.id);
    if (!p) return;
    return popMenu(b, [{ head: p.name }, ...Object.entries(PX_USE).map(([u, [, label]]) => ({
      label: pxFits(u, p.id) ? label : pxReason(p), off: !pxFits(u, p.id),
      on: pxActive(u) === p.id, run: () => pxUse(u, p.id)
    }))]);
  }
  if (d === "layout") return pxDo.layout(b);
  if (d === "test") return pxTest(b.dataset.id);
  if (["add", "back", "later", "sel", "edit"].includes(d)) { pxDo[d](b); return pxDraw(); }
  pxWork(() => pxDo[d](b));
});
$("#v-proxies").addEventListener("change", e => {
  const w = e.target.dataset.sw; if (!w) return;
  const checked = e.target.checked;
  e.target.checked = !checked;
  if (PX.saving) return;
  if (w === "apps") return pxUse("apps", checked ? (pxOf(PX.last) || PX.s.proxies[0]).id : (PX.last = PX.s.use.apps, ""));
  pxUse(w.slice(4), checked ? PX.sel : "");
});
$("#v-proxies").addEventListener("input", e => { if (e.target.id === "px-query") return pxUpdateResults(); if (e.target.id !== "px-at") return; const k = /^\s*(socks5|http)[a-z]*:/i.exec(e.target.value); if (k) $(`#px-body [name=px-kind][value="${k[1].toLowerCase()}"]`).checked = true; });
$("#v-proxies").addEventListener("submit", async e => {
  e.preventDefault();
  if (e.target.hidden || PX.saving) return;
  let savedId = "";
  await pxWork(async () => {
    const p = pxOf(PX.edit), word = $("#px-word").value;
    const fields = $$("input, button", e.target), on = document.activeElement;
    fields.forEach(x => x.disabled = true);
    let r;
    try {
      r = await call("px_save", $("#px-name").value, $("[name=px-kind]:checked").value, $("#px-at").value, $("#px-user").value, p?.locked && !word ? null : word, PX.edit);
    } finally {
      fields.forEach(x => x.disabled = false);
      if (tab === "proxies" && fields.includes(on) && document.activeElement === document.body) on.focus({ preventScroll: true });
    }
    if (r.error) {
      const why = $("#px-why");
      why.hidden = false; why.textContent = r.error;
      if (tab === "proxies") $("#px-at").focus();
      return;
    }
    e.target.reset();
    e.target.hidden = true;
    $("#px-body").dataset.key = "";
    PX.edit = savedId = r.id; PX.work = "done"; PX.got = null;
    PX.busy.add(savedId);
  });
  if (savedId) { PX.busy.delete(savedId); pxTest(savedId); }
});
