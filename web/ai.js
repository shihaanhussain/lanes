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

// A redraw can replace a button while its request is still running.
async function pageWork(page, load, work) {
  if (page.saving) return;
  page.saving = true;
  load.stop();
  try { await work(); }
  catch { /* call already showed the error */ }
  finally { try { await load(); } finally { page.saving = false; } }
}
function pageScroll(el) {
  const s = el?.closest?.(".scroll") || el;
  if (s) s.scrollTop = 0;
}
function pageContent(el, html) {
  const on = document.activeElement, inside = el.contains(on);
  const key = inside && ["may", "pick", "more", "do", "sw", "for"].find(k => on?.dataset?.[k]);
  const match = b => b.dataset[key] === on.dataset[key] && b.dataset.id === on.dataset.id;
  const idx = key ? Math.max(0, $$(`[data-${key}]`, el).filter(match).indexOf(on)) : 0;
  const tag = inside && !key && /^(PRE|DD)$/.test(on?.tagName || "") ? on.tagName.toLowerCase() : "";
  const tagIdx = tag ? Math.max(0, $$(tag, el).indexOf(on)) : 0;
  const tagScroll = tag ? on.scrollTop || 0 : 0;
  setVal(el, html);
  if (!inside || el.contains(document.activeElement)) return;
  const hits = key ? $$(`[data-${key}]`, el).filter(match) : [];
  const cand = hits[idx] || hits[0];
  const same = cand && !cand.disabled ? cand : null;
  const byId = !same && on.id ? $(`#${CSS.escape(on.id)}`, el) : null;
  const byTag = !same && !(byId && !byId.disabled) && tag ? $$(tag, el)[tagIdx] || $$(tag, el)[0] : null;
  if (byTag && tagScroll) byTag.scrollTop = tagScroll;
  (same || (byId && !byId.disabled ? byId : null) || byTag || $("button:enabled:not([data-do=yes]), input:enabled, pre, [role=status]", el) || el).focus({ preventScroll: true });
}
const AI = { s: null, app: "", work: "", ask: null, open: new Set(), saving: false };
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
    const today = new Date().setHours(0, 0, 0, 0), q = !AI.box && AI.ask;
    return `${aiState(a)}<div class="ai-diary"><div>${q ? `<div class="ai-wait" role="group" aria-live="polite" aria-label="${esc(q.title)}"><small>${esc(q.app)} is waiting for you</small><h2>${esc(q.title)}</h2>${aiRows(q)}<div>${aiBtn("yes", esc(q.yes), "primary", q.id)}${aiBtn("no", "Don't", "ghost", q.id)}</div></div>` : ""}
      ${Object.entries(days).map(([d, xs]) => `<h2>${+d === today ? "Today" : new Date(+d).toLocaleDateString([], { weekday: "long", day: "numeric", month: "long" })}</h2>${xs.map(([x, i]) => { const id = `${x.t}`, on = AI.open.has(id); return `<div class="ai-day"><small>${aiClock(x.t)}</small><div><b class="el" title="${esc(x.did)}">${esc(x.did)}</b><small>${esc(x.app)}. ${esc(x.end)}</small>${on ? `<ul>${x.sent.map(t => `<li>${esc(t)}</li>`).join("")}</ul>` : ""}</div>${x.sent.length ? `<button class="u-txt" data-do="sent" data-id="${esc(id)}" aria-expanded="${on}">${on ? "Hide" : "What was sent"}</button>` : ""}</div>`; }).join("")}`).join("") || `<h2>Today</h2><p class="u-note">Nothing yet. What an AI app asks for shows up here, with what it was sent. Lanes forgets it when it closes.</p>`}</div>
      <aside><h2>AI apps</h2>${s.apps.map(x => `<button class="ai-side" data-do="app" data-id="${esc(x.id)}" aria-pressed="${x === a}"><b>${esc(x.name)}</b><span>${x.here ? "Here now" : x.seen ? aiWhen(x.seen) : "Not yet"}</span></button>`).join("")}${aiTxt("add", "Connect another")}
      <h2>What ${esc(a.name)} may do</h2>${Object.keys(s.actions).map(x => `<button class="ai-side" data-may="${x}" aria-haspopup="menu"><span>${esc(s.actions[x])}</span><span>${{ yes: "Yes", ask: "Asks", no: "No" }[a.lanes[x]]}</span></button>`).join("")}
      <label class="ai-side"><span>Let AI apps in</span>${aiSwitch("on", s.on, "Let AI apps in", false, "span")}</label></aside></div>${AI_NOTE}${aiFoot()}`;
  },
  first() {
    const s = AI.s, row = (id, name, what, cls) => `<div class="u-row"><span class="ap-ic">${icon("ai")}</span><div><b>${name}</b><small>${what}</small></div><button class="btn ${cls}" data-do="connect" data-id="${id}" aria-label="Connect ${name}"${s.error ? " disabled" : ""}>Connect</button></div>`;
    return `<div class="u-first"><div><h1>Let an AI app use Lanes</h1><p>Ask Claude or Codex to find a file, check on your PC or start a download, and it does it through Lanes.</p><p>You choose what it may do, and it asks you here before it changes anything. Lanes opens nothing to the internet.</p>${AI_NOTE}</div>
      <div><h2>Pick your app</h2>${row("claude", "Claude", "The desktop app", "primary")}${row("claude-code", "Claude Code", "In a terminal", "")}${row("codex", "Codex", "In a terminal", "")}${s.error ? "" : aiTxt("other", "Another app that uses MCP")}${s.error ? `<p class="u-say">${esc(s.error)}</p>` : ""}${s.apps.length ? `<div class="u-foot">${aiBtn("back", "Back")}</div>` : ""}</div></div>`;
  },
  lines() {
    const a = aiNow(), line = Object.hasOwn(AI.s.setup, a.id) && AI.s.setup[a.id], term = ["claude-code", "codex"].includes(a.id);
    if (!line) return `<p class="u-say">${esc(AI.s.error)}</p><div class="u-foot">${aiBtn("back", "Back")}</div>`;
    const steps = term ? ["Open a terminal, such as PowerShell.", "Paste this line and press Enter.", `Start ${esc(a.name)} again, then ask it how your PC is doing.`]
      : a.id === "claude" ? ["In Claude, open Settings, then Developer, then Edit Config. A file opens.", "Paste these lines into it and save. If the file already has a part called mcpServers, add only the lanes part inside it.", "Close Claude fully and open it again, then ask it how your PC is doing."]
        : ["Open the place where this app keeps its MCP servers.", "Add these lines.", "Start the app again, then ask it how your PC is doing."];
    return `<div class="ai-lines"><ol><li>${steps[0]}</li><li>${steps[1]}<pre tabindex="0">${esc(line)}</pre>${aiBtn("copy", "Copy", "primary")}</li><li>${steps[2]}</li></ol><p class="u-note">Lanes doesn't change the app's own files. Lanes must be open for it to work.</p><div class="u-foot">${aiBtn("back", a.seen ? "Back" : "Done")}</div></div>`;
  },
};
const aiRows = q => `<dl class="ai-rows">${q.rows.map(([k, v]) => `<div><dt>${esc(k)}</dt><dd tabindex="0">${esc(v)}</dd></div>`).join("")}</dl>`;
function aiDraw() {
  if (!AI.s) return;
  const work = !AI.s.apps.length || AI.work === "add" ? "first" : AI.work === "lines" ? "lines" : Layouts.get("ai");
  if (AI.ask && !AI.box && (work !== "diary" || tab !== "ai")) AI.promote?.();
  if (tab === "ai") $("#place-title").textContent = work === "lines" ? `Connect ${aiNow().name}` : "AI";
  const el = $("#ai-body");
  pageContent(el, AI_PAGE[work]());
  const yes = $('[data-do="yes"]', el);
  if (yes) yes.disabled = performance.now() < AI.ready;
}
const loadAi = pagePoll("ai", 1500, () => call("ai_state"), s => {
  AI.s = s;
  if (AI.ask && (!s.on || s.game || s.error || s.ask?.id !== AI.ask.id)) AI.shut?.(false);
  if (!s.apps.length || AI.work === "lines" && !s.apps.some(a => a.id === AI.app)) AI.work = "";
  if (AI.connecting) {
    const { id, before, name } = AI.connecting;
    const app = s.apps.find(a => id ? a.id === id : !before.includes(a.id) || a.name.toLowerCase() === name);
    if (app) { AI.app = app.id; AI.work = "lines"; }
    AI.connecting = null;
  }
  aiDraw();
  return s.on && s.apps.length > 0;
}, true);
function aiMove(act, lane, id = aiNow().id) {
  const a = aiNow();
  if (!a || id !== a.id || a.lanes[act] === lane || (lane === "yes" && AI.s.fixed.includes(act))) return;
  return pageWork(AI, loadAi, async () => {
    const why = await call("ai_lane", id, act, lane);
    if (why) toast(why, 5000);
  });
}
const aiPick = b => { const act = b.dataset.may, a = aiNow(), now = a.lanes[act], fixed = AI.s.fixed.includes(act); popMenu(b, [{ head: AI.s.actions[act] }, ...Object.entries(AI_LANE).map(([k, [name]]) => ({ label: k === "yes" && fixed ? "By itself: it moves files, so it always asks" : name, on: k === now, off: k === "yes" && fixed, run: () => aiMove(act, k, a.id) }))]); };
const aiDo = {
  app: b => { AI.app = b.dataset.id; }, add: () => { AI.work = "add"; }, back: () => { AI.work = ""; }, lines: () => { AI.work = "lines"; }, layout: b => Layouts.menu("ai", b),
  async connect(b, name = "") {
    const before = AI.s.apps.map(a => a.id), id = b?.dataset.id || "", why = await call("ai_connect", id, name);
    if (why) return toast(why, 5000);
    AI.connecting = { id, before, name: name.trim().replace(/\s+/g, " ").toLowerCase() };
  },
  async other() { const r = await modal({ title: "Which app?", body: "Any app that can use an MCP server on this PC.", fields: [{ label: "Name", placeholder: "Cursor" }], ok: "Next" }); if (r) await aiDo.connect(null, r[0]); },
  copy: async () => { try { await navigator.clipboard.writeText(AI.s.setup[aiNow().id]); toast("Copied"); } catch { toast("Couldn't copy. Select the lines and copy them."); } },
  async forget() { const a = aiNow(); if (!await modal({ title: `Remove ${a.name}?`, body: "It can't reach Lanes any more. The lines you pasted into it stay there until you take them out.", ok: "Remove", danger: true })) return; const why = await call("ai_forget", a.id); if (why) toast(why, 5000); AI.app = ""; },
  sent: b => { AI.open.has(b.dataset.id) ? AI.open.delete(b.dataset.id) : AI.open.add(b.dataset.id); },
};
$("#v-ai").addEventListener("click", e => {
  const act = e.target.closest("[data-may]"), b = e.target.closest("[data-do]");
  if (b && ["yes", "no"].includes(b.dataset.do)) {
    if (!AI.box && b.dataset.id === AI.ask?.id) AI.shut?.(b.dataset.do === "yes", e);
    return;
  }
  if (AI.saving) return;
  if (act) return aiPick(act);
  if (!b) return;
  if (b.dataset.do === "copy") return aiDo.copy();
  if (["layout", "app", "sent", "add", "back", "lines"].includes(b.dataset.do)) { if (b.dataset.do !== "layout") AI.connecting = null; aiDo[b.dataset.do](b); if (b.dataset.do !== "layout") { aiDraw(); if (b.dataset.do !== "sent" && b.dataset.do !== "app") pageScroll($("#v-ai")); } return; }
  pageWork(AI, loadAi, () => aiDo[b.dataset.do](b));
});
$("#v-ai").addEventListener("change", e => {
  if (e.target.dataset.sw !== "on") return;
  const wanted = e.target.checked;
  e.target.checked = AI.s.on;
  pageWork(AI, loadAi, async () => {
    const why = await call("ai_switch", wanted);
    if (why) toast(why, 5000);
  });
});
// moving a thing to another lane by hand; a click opens the same choice as a menu
let aiDrag = "", aiFrom = "";
$("#v-ai").addEventListener("dragstart", e => { const b = e.target.closest?.(".ai-chip"); if (!b) return; aiFrom = aiNow().id; aiDrag = b.dataset.may; e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", b.textContent); b.classList.add("lift"); });
$("#v-ai").addEventListener("dragend", () => { aiDrag = ""; $$("#v-ai .lift, #v-ai .over").forEach(x => x.classList.remove("lift", "over")); });
$("#v-ai").addEventListener("dragover", e => {
  const lane = aiDrag && e.target.closest("[data-lane]"), ok = lane && !(lane.dataset.lane === "yes" && AI.s.fixed.includes(aiDrag));
  $$("#v-ai .over").forEach(x => x.classList.toggle("over", ok && x === lane));
  if (ok) { e.preventDefault(); e.stopPropagation(); lane.classList.add("over"); } else if (aiDrag) { e.preventDefault(); e.stopPropagation(); e.dataTransfer.dropEffect = "none"; }
});
$("#v-ai").addEventListener("drop", e => { const lane = aiDrag && e.target.closest("[data-lane]"); if (!lane) return; e.preventDefault(); e.stopPropagation(); aiMove(aiDrag, lane.dataset.lane, aiFrom); });
// A question has a single owner, deadline and answer, including in Diary.
let aiHeldSpace = 0;
if (typeof pagePolls !== "undefined") pagePolls.add(() => { if (tab !== "ai" && AI.ask && !AI.box) AI.promote?.(); });
window.aiAsk = q => {
  if (AI.ask?.id === q.id || AI.last === q.id) return;
  AI.shut?.(false);
  popMenu.close?.();
  AI.ask = q;
  if (tab === "ai") loadAi();  // invalidate any snapshot from before this question
  let inline = tab === "ai" && Layouts.get("ai") === "diary" && AI.s?.apps.length && !AI.work && !document.hidden && !$(".modal-bg") && !$$("dialog[open]").length && !$$(".app.tools-on").length;
  let bg = null, off, tick = 0, dead = 0, readyT = 0;
  const end = performance.now() + q.seconds * 1000;
  const reduced = typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
  AI.ready = Infinity;
  const close = async (yes, event) => {
    if (AI.ask !== q) return;
    if (yes === true && (!event?.isTrusted || event.detail > 1 || (event.detail === 0 && performance.now() < aiHeldSpace) || document.hidden || performance.now() < AI.ready || performance.now() >= end)) return;
    AI.last = q.id; AI.ask = AI.shut = AI.box = AI.promote = null;
    clearInterval(tick); clearTimeout(dead); clearTimeout(readyT);
    document.removeEventListener?.("visibilitychange", onVis);
    off?.();
    if (inline) aiDraw();
    try {
      if (yes === "off") {
        let why = "";
        try { why = await call("ai_switch", false); } catch { why = "Couldn't turn AI apps off."; }
        if (why) await call("ai_answer", q.id, false).catch(() => {});
        toast(why || "AI apps are switched off. The AI page turns them on again.", 5000);
      } else if (!await call("ai_answer", q.id, yes) && yes) toast(`${q.app} stopped waiting, so nothing happened.`, 5000);
    } catch { /* an unanswered request expires */ }
    if (tab === "ai") loadAi();
  };
  const step = () => {
    const left = Math.max(0, end - performance.now());
    if (!left) return close(false);
    if (bg) {
      $("i", bg).style.transform = `scaleX(${reduced ? Math.ceil(left / 1000) / q.seconds : left / q.seconds / 1000})`;
      const t = `No answer counts as a no. ${Math.ceil(left / 1000)} seconds left.`;
      if ($("small", bg).textContent !== t) $("small", bg).textContent = t;
    }
  };
  const armReady = () => {
    if (AI.ask !== q || document.hidden || readyT || AI.ready !== Infinity) return;
    AI.ready = performance.now() + 600;
    readyT = setTimeout(() => {
      readyT = 0;
      if (AI.ask !== q) return;
      const yes = bg ? $("[data-a='1']", bg) : $('#ai-body [data-do="yes"]');
      if (yes) yes.disabled = false;
    }, 600);
  };
  const openBox = () => {
    AI.box = q.id;
    bg = document.createElement("div");
    bg.className = "modal-bg";
    bg.innerHTML = `<div class="modal ai-ask" role="dialog" tabindex="-1"><h3>${esc(q.title)}</h3>${aiRows(q)}<div class="ai-acts"><button class="btn primary" data-a="1" disabled>${esc(q.yes)}</button><button class="btn" data-a="0">Don't</button><span class="spacer"></span><button class="u-txt" data-a="off">Stop AI apps</button></div><div class="ai-left"><i></i></div><small></small></div>`;
    off = mountModal(bg, () => close(false), $(".modal", bg));
    const yes = $("[data-a='1']", bg);
    if (yes) yes.disabled = performance.now() < AI.ready;
    bg.addEventListener("click", e => { const b = e.target.closest("[data-a]"); if (b) close({ 1: true, 0: false, off: "off" }[b.dataset.a], e); });
  };
  const onVis = () => {
    clearInterval(tick); tick = 0;
    if (AI.ask !== q) return;
    if (!document.hidden) { armReady(); step(); if (AI.ask === q) tick = setInterval(step, inline || reduced ? 1000 : 250); }
  };
  AI.shut = close;
  AI.promote = () => {
    if (AI.ask !== q || !inline || bg) return;
    inline = false;
    openBox();
    onVis();
  };
  if (inline) { aiDraw(); pageScroll($("#v-ai")); }
  else openBox();
  dead = setTimeout(() => close(false), Math.max(0, end - performance.now()));
  document.addEventListener("visibilitychange", onVis);
  onVis();
};
document.addEventListener("keydown", e => {
  if (!AI.ask || !["Enter", " "].includes(e.key) || !e.target.closest?.('[data-a], .ai-wait')) return;
  if (e.repeat) { e.preventDefault(); if (e.key === " ") aiHeldSpace = performance.now() + 250; }
  else if (e.key === " ") aiHeldSpace = 0;
}, true);
document.addEventListener("keyup", e => {
  if (AI.ask && e.key === " " && aiHeldSpace && e.target.closest?.('[data-a], .ai-wait')) { e.preventDefault(); aiHeldSpace = performance.now() + 150; }
}, true);
Layouts.draw();
