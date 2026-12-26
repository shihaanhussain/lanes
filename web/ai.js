/* AI: what Claude, Codex and other AI apps may do through Lanes. Three layouts of the same choices, picked in Settings. */
// How a page is laid out: kept in this page's own storage on this PC, like the look.
const Layouts = (() => {
  const ALL = { ai: ["lanes", { words: "In words", lanes: "Three lanes", diary: "Diary" }], px: ["wires", { route: "The route", columns: "Columns", wires: "Wires" }] };
  // tiny drawings of each, for Settings: [x, y, width, height, how dark]
  const PIC = { words: [[8, 10, 60, 6, 1], [8, 20, 78, 6, 1], [8, 30, 44, 6, 1], [8, 46, 84, 2, 0], [8, 53, 84, 2, 0]], lanes: [[8, 8, 84, 13, 1], [8, 24, 84, 13, 0], [8, 40, 84, 13, 0]],
    diary: [[8, 8, 52, 18, 1], [8, 32, 52, 2, 0], [8, 40, 52, 2, 0], [8, 48, 52, 2, 0], [68, 8, 24, 44, 0]], route: [[8, 8, 84, 26, 0], [16, 18, 8, 6, 1], [46, 18, 8, 6, 1], [76, 18, 8, 6, 1], [8, 41, 84, 2, 0], [8, 50, 84, 2, 0]],
    columns: [[8, 8, 18, 44, 0], [30, 8, 36, 10, 1], [30, 22, 36, 10, 0], [30, 36, 36, 10, 0], [70, 8, 22, 44, 0]], wires: [] };
  const pic = k => `<svg viewBox="0 0 100 60" aria-hidden="true">${PIC[k].map(([x, y, w, h, d]) => `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${Math.min(3, h / 2)}" class="${d ? "d" : ""}"/>`).join("")}${k === "wires" ? `<path d="M22 14C50 14 50 40 72 40M22 30C50 30 50 14 72 14M22 46C50 46 50 40 72 40"/>${[14, 30, 46].map(y => `<circle cx="16" cy="${y}" r="4"/>`).join("")}<rect x="72" y="6" width="22" height="16" rx="4"/><rect x="72" y="32" width="22" height="16" rx="4" class="d"/>` : ""}</svg>`;
  let has = {};
  try { has = JSON.parse(localStorage.getItem("lanes-ui-layouts")) || {}; } catch { /* first run, or storage is off */ }
  const get = p => Object.hasOwn(ALL[p][1], has[p]) ? has[p] : ALL[p][0];
  const draw = () => { for (const p in ALL) $(`#lay-${p}`).innerHTML = Object.entries(ALL[p][1]).map(([k, n]) => `<button data-lay="${p}" data-k="${k}" aria-pressed="${k === get(p)}">${pic(k)}<span>${n}</span></button>`).join(""); };
  const set = (p, k) => {
    has[p] = k; draw();
    try { localStorage.setItem("lanes-ui-layouts", JSON.stringify(has)); } catch { toast("This layout will last until Lanes closes."); }
    p === "ai" ? aiDraw() : pxDraw();
  };
  const menu = (p, b) => popMenu(b, Object.entries(ALL[p][1]).map(([k, n]) => ({ label: n, on: k === get(p), run: () => set(p, k) })));
  $("#layouts-card").addEventListener("click", e => { const b = e.target.closest("[data-lay]"); if (b) { set(b.dataset.lay, b.dataset.k); $(`[data-lay="${b.dataset.lay}"][data-k="${b.dataset.k}"]`).focus({ preventScroll: true }); } });
  return { get, set, menu, draw };
})();

const AI = { s: null, app: "", work: "", ask: null, open: new Set() };
// each thing: icon, "may ...", "asks before it ...", in the diary's side
const AI_DO = { search: ["search", "search my files", "searches my files"], pc: ["monitor", "see how the PC is doing", "looks at how the PC is doing"], downloads: ["download", "see my downloads", "looks at my downloads"],
  disk: ["hdd", "see disk space", "looks at disk space"], add: ["plus", "add a download", "adds a download"], mode: ["layers", "change mode", "changes mode"], pause: ["pause", "pause and resume downloads", "pauses or resumes a download"],
  busy: ["activity", "see which apps are busy", "looks at which apps are busy"], tidy: ["folder", "tidy my Downloads", "tidies my Downloads"] };
const AI_LANE = { yes: ["By itself", "No question"], ask: ["Asks me first", "Every time"], no: ["Never", "It can't even try"] };
const aiBtn = (act, text, cls = "", id = "") => `<button class="btn ${cls}" data-do="${act}"${id ? ` data-id="${esc(id)}"` : ""}>${text}</button>`;
const aiTxt = (act, text, id = "") => `<button class="u-txt" data-do="${act}"${id ? ` data-id="${esc(id)}"` : ""}>${text}</button>`;
const aiSwitch = (act, on, label, off = false, tag = "label") => `<${tag} class="switch"><input type="checkbox" data-sw="${act}" aria-label="${esc(label)}"${on ? " checked" : ""}${off ? " disabled" : ""}><span></span></${tag}>`;
const aiNow = () => AI.s.apps.find(a => a.id === AI.app) || AI.s.apps[0];
const aiClock = t => new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
const aiWhen = t => { const d = new Date(t * 1000), day = Math.round((new Date().setHours(0, 0, 0, 0) - new Date(t * 1000).setHours(0, 0, 0, 0)) / 864e5); return day < 1 ? aiClock(t) : day === 1 ? "Yesterday" : d.toLocaleDateString([], { day: "numeric", month: "short" }); };
const AI_NOTE = `<p class="u-note">AI apps can't delete, uninstall or change Windows, and Lanes doesn't answer them during a game. What they look up may be sent to the company that makes them.</p>`;
const aiFoot = () => `<div class="u-foot">${aiTxt("lines", `How to connect ${esc(aiNow().name)}`)}${aiTxt("forget", `Remove ${esc(aiNow().name)}`)}<span class="spacer"></span>${aiTxt("layout", "Layout")}</div>`;
function aiWho() {
  const a = aiNow();
  return `<div class="ai-who"><div role="group" aria-label="AI apps">${AI.s.apps.map(x => `<button data-do="app" data-id="${esc(x.id)}" aria-pressed="${x === a}">${esc(x.name)}</button>`).join("")}</div>${aiTxt("add", "Connect another")}<span class="spacer"></span><span>Let AI apps in</span>${aiSwitch("on", AI.s.on, "Let AI apps in")}</div>${aiState(a)}`;
}
const aiState = a => AI.s.error ? `<p class="u-say">${esc(AI.s.error)}</p>` : !AI.s.on ? `<p class="u-say">Switched off. No AI app can reach Lanes.</p>` : AI.s.game ? `<p class="u-say">A game is running, so Lanes answers no AI app until it ends.</p>`
  : !a.seen ? `<p class="u-say">${esc(a.name)} hasn't asked for anything yet. ${aiTxt("lines", "Show how to connect it")}</p>` : "";
const aiLog = most => { const r = AI.s.log.filter(x => x.app === aiNow().name).slice(0, most); return `<section class="ai-last"><h2>Last asked</h2>${r.map(x => `<div><small>${aiWhen(x.t)}</small><span class="el" title="${esc(x.did)}">${esc(x.did)}</span><small>${esc(x.end)}</small></div>`).join("") || `<p class="u-note">Nothing since Lanes opened.</p>`}</section>`; };
const aiList = (xs, and) => xs.length < 2 ? xs.join("") : `${xs.slice(0, -1).join(", ")} ${and} ${xs.at(-1)}`;
const AI_PAGE = {
  lanes() {
    const l = aiNow().lanes;
    return `${aiWho()}<div class="ai-lanes">${Object.entries(AI_LANE).map(([k, [name, what]]) => `<div class="ai-lane ${k}" data-lane="${k}"><div><h2>${name}</h2><small>${what}</small></div><div>${Object.keys(AI.s.actions).filter(a => l[a] === k)
      .map(a => `<button class="ai-chip" draggable="true" data-may="${a}" aria-haspopup="menu" aria-label="${esc(AI.s.actions[a])}. ${name}">${icon(AI_DO[a][0])}${esc(AI.s.actions[a])}</button>`).join("") || `<small>Nothing here</small>`}</div></div>`).join("")}</div>${AI_NOTE}${aiLog(4)}${aiFoot()}`;
  },
  words() {
    const a = aiNow(), part = (k, i, and) => aiList(Object.keys(AI.s.actions).filter(x => a.lanes[x] === k).map(x => `<button class="${k}" data-may="${x}" aria-haspopup="menu">${AI_DO[x][i]}</button>`), and);
    const y = part("yes", 1, "and"), q = part("ask", 2, "or"), n = part("no", 1, "or");
    return `${aiWho()}<p class="ai-say">${[y && `${esc(a.name)} can ${y}.`, q && `${y ? "It" : esc(a.name)} asks me before it ${q}.`, n && `${y || q ? "It" : esc(a.name)} can't ${n}.`].filter(Boolean).join(" ")}</p><p class="u-note">Click any part to change it.</p>${aiLog(5)}${AI_NOTE}${aiFoot()}`;
  },
  diary() {
    const s = AI.s, a = aiNow(), days = {};
    s.log.forEach((x, i) => { const d = new Date(x.t * 1000).setHours(0, 0, 0, 0); (days[d] ??= []).push([x, i]); });
    const today = new Date().setHours(0, 0, 0, 0), q = AI.ask;
    return `${aiState(a)}<div class="ai-diary"><div>${q ? `<div class="ai-wait" role="group" aria-label="${esc(q.title)}"><small>${esc(q.app)} is waiting for you</small><h2>${esc(q.title)}</h2>${aiRows(q)}<div>${aiBtn("yes", esc(q.yes), "primary")}${aiBtn("no", "Don't", "ghost")}</div></div>` : ""}
      ${Object.entries(days).map(([d, xs]) => `<h2>${+d === today ? "Today" : new Date(+d).toLocaleDateString([], { weekday: "long", day: "numeric", month: "long" })}</h2>${xs.map(([x, i]) => { const id = `${x.t}`, on = AI.open.has(id); return `<div class="ai-day"><small>${aiClock(x.t)}</small><div><b class="el" title="${esc(x.did)}">${esc(x.did)}</b><small>${esc(x.app)}. ${esc(x.end)}</small>${on ? `<ul>${x.sent.map(t => `<li>${esc(t)}</li>`).join("")}</ul>` : ""}</div>${x.sent.length ? `<button class="u-txt" data-do="sent" data-id="${id}" aria-expanded="${on}">${on ? "Hide" : "What was sent"}</button>` : ""}</div>`; }).join("")}`).join("") || `<h2>Today</h2><p class="u-note">Nothing yet. What an AI app asks for shows up here, with what it was sent. Lanes forgets it when it closes.</p>`}</div>
      <aside><h2>AI apps</h2>${s.apps.map(x => `<button class="ai-side" data-do="app" data-id="${esc(x.id)}" aria-pressed="${x === a}"><b>${esc(x.name)}</b><span>${x.here ? "Here now" : x.seen ? aiWhen(x.seen) : "Not yet"}</span></button>`).join("")}${aiTxt("add", "Connect another")}
      <h2>What ${esc(a.name)} may do</h2>${Object.keys(s.actions).map(x => `<button class="ai-side" data-may="${x}" aria-haspopup="menu"><span>${esc(s.actions[x])}</span><span>${{ yes: "Yes", ask: "Asks", no: "No" }[a.lanes[x]]}</span></button>`).join("")}
      <label class="ai-side"><span>Let AI apps in</span>${aiSwitch("on", s.on, "Let AI apps in", false, "span")}</label></aside></div>${AI_NOTE}${aiFoot()}`;
  },
  first() {
    const s = AI.s, row = (id, name, what, cls) => `<div class="u-row"><span class="ap-ic">${icon("ai")}</span><div><b>${name}</b><small>${what}</small></div><button class="btn ${cls}" data-do="connect" data-id="${id}" aria-label="Connect ${name}"${s.error ? " disabled" : ""}>Connect</button></div>`;
    return `<div class="u-first"><div><h1>Let an AI app use Lanes</h1><p>Ask Claude or Codex to find a file, check on your PC or start a download, and it does it through Lanes.</p><p>You choose what it may do, and it asks you here before it changes anything. Lanes opens nothing to the internet.</p>${AI_NOTE}</div>
      <div><h2>Pick your app</h2>${row("claude", "Claude", "The desktop app", "primary")}${row("claude-code", "Claude Code", "In a terminal", "")}${row("codex", "Codex", "In a terminal", "")}${aiTxt("other", "Another app that uses MCP")}${s.error ? `<p class="u-say">${esc(s.error)}</p>` : ""}${s.apps.length ? `<div class="u-foot">${aiBtn("back", "Back")}</div>` : ""}</div></div>`;
  },
  lines() {
    const a = aiNow(), line = AI.s.setup[a.id], term = ["claude-code", "codex"].includes(a.id);
    if (!line) return `<p class="u-say">${esc(AI.s.error)}</p><div class="u-foot">${aiBtn("back", "Back")}</div>`;
    const steps = term ? ["Open a terminal, such as PowerShell.", "Paste this line and press Enter.", `Start ${esc(a.name)} again, then ask it how your PC is doing.`]
      : a.id === "claude" ? ["In Claude, open Settings, then Developer, then Edit Config. A file opens.", "Paste these lines into it and save. If the file already has a part called mcpServers, add only the lanes part inside it.", "Close Claude fully and open it again, then ask it how your PC is doing."]
        : ["Open the place where this app keeps its MCP servers.", "Add these lines.", "Start the app again, then ask it how your PC is doing."];
    return `<div class="ai-lines"><ol><li>${steps[0]}</li><li>${steps[1]}<pre tabindex="0">${esc(line)}</pre>${aiBtn("copy", "Copy", "primary")}</li><li>${steps[2]}</li></ol><p class="u-note">Lanes doesn't change the app's own files. Lanes must be open for it to work.</p><div class="u-foot">${aiBtn("back", a.seen ? "Back" : "Done")}</div></div>`;
  },
};
const aiRows = q => `<dl class="ai-rows">${q.rows.map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join("")}</dl>`;
function aiDraw() {
  if (!AI.s) return;
  if (AI.ask && AI.s.ask?.id !== AI.ask.id && !AI.box) AI.ask = AI.s.ask;
  if (!AI.ask && AI.s.ask && Layouts.get("ai") === "diary") AI.ask = AI.s.ask;
  const work = !AI.s.apps.length || AI.work === "add" ? "first" : AI.work === "lines" ? "lines" : Layouts.get("ai");
  if (tab === "ai") $("#place-title").textContent = work === "lines" ? `Connect ${aiNow().name}` : "AI";
  const el = $("#ai-body"), on = document.activeElement, keep = el.contains(on) && ["may", "do", "sw"].map(k => on.dataset[k] && `[data-${k}="${CSS.escape(on.dataset[k])}"]${on.dataset.id ? `[data-id="${CSS.escape(on.dataset.id)}"]` : ""}`).find(Boolean);
  setVal(el, AI_PAGE[work]());
  if (keep && !el.contains(document.activeElement)) $(keep, el)?.focus({ preventScroll: true });
}
const loadAi = pagePoll("ai", 1500, () => call("ai_state"), s => { AI.s = s; aiDraw(); return s.apps.length > 0; });
async function aiMove(act, lane) {
  const a = aiNow(); if (a.lanes[act] === lane) return;
  const why = await call("ai_lane", a.id, act, lane);
  if (why) toast(why, 5000); else a.lanes[act] = lane;
  aiDraw(); $(`#ai-body [data-may="${act}"]`)?.focus({ preventScroll: true }); loadAi();
}
const aiPick = b => { const act = b.dataset.may, now = aiNow().lanes[act], fixed = AI.s.fixed.includes(act); popMenu(b, [{ head: AI.s.actions[act] }, ...Object.entries(AI_LANE).map(([k, [name]]) => ({ label: k === "yes" && fixed ? "By itself: it moves files, so it always asks" : name, on: k === now, off: k === "yes" && fixed, run: () => aiMove(act, k) }))]); };
const aiAnswer = async (yes, q = AI.ask) => { if (AI.ask === q) AI.ask = null;  // only the question that was on screen
  if (q && !await call("ai_answer", q.id, yes) && yes) toast(`${q.app} stopped waiting, so nothing happened.`, 5000); };
const aiDo = {
  app: b => { AI.app = b.dataset.id; }, add: () => { AI.work = "add"; }, back: () => { AI.work = ""; }, lines: () => { AI.work = "lines"; }, layout: b => Layouts.menu("ai", b),
  async connect(b, name = "") {
    const before = AI.s.apps.map(a => a.id), id = b?.dataset.id || "", why = await call("ai_connect", id, name);
    if (why) return toast(why, 5000);
    AI.s = await call("ai_state"); AI.app = id || AI.s.apps.find(a => !before.includes(a.id))?.id || AI.app; AI.work = "lines";
  },
  async other() { const r = await modal({ title: "Which app?", body: "Any app that can use an MCP server on this PC.", fields: [{ label: "Name", placeholder: "Cursor" }], ok: "Next" }); if (r) await aiDo.connect(null, r[0]); },
  copy: async () => { await navigator.clipboard.writeText(AI.s.setup[aiNow().id]); toast("Copied"); },
  async forget() { const a = aiNow(); if (!await modal({ title: `Remove ${a.name}?`, body: "It can't reach Lanes any more. The lines you pasted into it stay there until you take them out.", ok: "Remove", danger: true })) return; const why = await call("ai_forget", a.id); if (why) toast(why, 5000); AI.app = ""; },
  sent: b => { AI.open.has(b.dataset.id) ? AI.open.delete(b.dataset.id) : AI.open.add(b.dataset.id); }, yes: () => aiAnswer(true), no: () => aiAnswer(false),
};
$("#v-ai").addEventListener("click", e => {
  const act = e.target.closest("[data-may]"), b = e.target.closest("[data-do]");
  if (act) return aiPick(act);
  if (!b) return;
  if (["layout", "app", "sent", "add", "back", "lines"].includes(b.dataset.do)) { aiDo[b.dataset.do](b); if (b.dataset.do !== "layout") { aiDraw(); $("#v-ai").scrollTop = b.dataset.do === "sent" || b.dataset.do === "app" ? $("#v-ai").scrollTop : 0; } return; }
  busy(b, async () => { await aiDo[b.dataset.do](b); await loadAi(); aiDraw(); });
});
$("#v-ai").addEventListener("change", async e => { if (e.target.dataset.sw !== "on") return; const why = await call("ai_switch", e.target.checked); if (why) toast(why, 5000); loadAi(); });
// moving a thing to another lane by hand; a click opens the same choice as a menu
let aiDrag = "";
$("#v-ai").addEventListener("dragstart", e => { const b = e.target.closest?.(".ai-chip"); if (!b) return; aiDrag = b.dataset.may; e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", b.textContent); b.classList.add("lift"); });
$("#v-ai").addEventListener("dragend", () => { aiDrag = ""; $$("#v-ai .lift, #v-ai .over").forEach(x => x.classList.remove("lift", "over")); });
$("#v-ai").addEventListener("dragover", e => {
  const lane = aiDrag && e.target.closest("[data-lane]"), ok = lane && !(lane.dataset.lane === "yes" && AI.s.fixed.includes(aiDrag));
  $$("#v-ai .over").forEach(x => x.classList.toggle("over", ok && x === lane));
  if (ok) { e.preventDefault(); e.stopPropagation(); lane.classList.add("over"); } else if (aiDrag) { e.preventDefault(); e.stopPropagation(); e.dataTransfer.dropEffect = "none"; }
});
$("#v-ai").addEventListener("drop", e => { const lane = aiDrag && e.target.closest("[data-lane]"); if (!lane) return; e.preventDefault(); e.stopPropagation(); aiMove(aiDrag, lane.dataset.lane); });
// The question, over whatever is open. Nothing is chosen beforehand, so a stray Enter or click says nothing.
window.aiAsk = q => {
  AI.shut?.(false);  // Lanes asks one at a time, so an older box is over
  AI.ask = q;
  if (tab === "ai" && Layouts.get("ai") === "diary" && AI.s && !document.hidden) return loadAi();
  const bg = document.createElement("div"); bg.className = "modal-bg"; AI.box = q.id;
  bg.innerHTML = `<div class="modal ai-ask" role="dialog" tabindex="-1"><h3>${esc(q.title)}</h3>${aiRows(q)}<div class="ai-acts"><button class="btn primary" data-a="1" disabled>${esc(q.yes)}</button><button class="btn" data-a="0">Don't</button><span class="spacer"></span><button class="u-txt" data-a="off">Stop AI apps</button></div><div class="ai-left"><i></i></div><small></small></div>`;
  const end = Date.now() + q.seconds * 1000, bar = $("i", bg), said = $("small", bg);
  const off = mountModal(bg, () => close(false), $(".modal", bg));
  const close = async yes => { if (!bg.isConnected) return; clearInterval(tick); off(); AI.box = ""; AI.shut = null; await aiAnswer(yes === true, q); if (yes === "off") { const why = await call("ai_switch", false); toast(why || "AI apps are switched off. The AI page turns them on again.", 5000); } if (tab === "ai") loadAi(); };
  const step = () => { const left = Math.max(0, end - Date.now()); bar.style.transform = `scaleX(${left / q.seconds / 1000})`; const t = `No answer counts as a no. ${Math.ceil(left / 1000)} seconds left.`; if (said.textContent !== t) said.textContent = t; if (!left) close(false); };
  const tick = setInterval(step, 250); step();
  AI.shut = close;
  setTimeout(() => { $("[data-a='1']", bg).disabled = false; }, 600);  // a click meant for something else lands on nothing
  bg.addEventListener("click", e => { const b = e.target.closest("[data-a]"); if (b) close({ 1: true, 0: false, off: "off" }[b.dataset.a]); });
};
Layouts.draw();
