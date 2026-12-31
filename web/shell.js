/* The frame: a dock of tools under every page, and a sheet with all of them. One thing is open at a time.
   The old tabs are still there underneath (#tabs, hidden), so links, search and tests keep working. */
const PLACES = { overview: ["Home", ["overview"]], pc: ["This PC", ["pc"]], modes: ["Modes", []], optimize: ["Optimizer", []], settings: ["Settings", ["settings"]] };
const AREAS = { mouse: ["Mouse"], vibrance: ["Vibrance"], monitors: ["Display"], smooth: ["Smoothness"], focus: ["Focus timer"], clean: ["Clean up"], search: ["Search"], files: ["Files"], memory: ["Memory"], apps: ["Apps"], torrents: ["Torrents"], phone: ["Phone"], ai: ["AI"], proxies: ["Proxies"], toolbox: ["Toolbox"], convert: ["Convert"], shots: ["Screenshots"], record: ["Screen recorder"], downloads: ["Downloads"], speed: ["Internet speed"] };
// Every tool: [name, icon, page, section on it or what to run, short name for the dock]. A tool is listed once it exists.
const TOOLS = [
  ["Workspace", [
    ["Files", "folder", "files"],
    ["Apps", "apps", "apps"],
    ["Toolbox", "layers", "toolbox"],
    ["Archives", "folder", "", () => {shellGo("files");fxArchives();}],
    ["Text shortcuts", "file", "", () => Productivity.shortcuts()],
    ["Read screen text", "crop", "", () => { shellGo("shots"); $("#sh-go [data-take=words]").click(); }],
    ["Clipboard history", "file", "", () => openUtility("clips"), "Clipboard"],
    ["Window layouts", "monitor", "", () => openUtility("windows"), "Layouts"],
    ["Image viewer", "crop", "", () => openUtility("viewer"), "Viewer"],
    ["Convert", "swap", "convert"],
    ["Search", "search", "search"],
    ["AI", "ai", "ai"],
    ["Screenshots", "crop", "shots", null, "Screenshot"],
    ["Screen recorder", "rec", "record", null, "Record"]
  ]],
  ["System", [
    ["This PC", "cpu", "pc"],
    ...(typeof window.Lanes210_health?.open === "function" ? [["Lanes Health", "activity", "", () => window.Lanes210_health.open()]] : []),
    ...(window.Lanes210_devices ? [["Device Centre", "monitor", "", () => window.Lanes210_devices.open()]] : []),
    ["Disk space", "hdd", "clean", "Disk space"],
    ["Memory", "ram", "memory"],
    ["Clean up", "broom", "clean"],
    ["Optimizer", "gauge", "optimize"],
    ["Installed apps", "layers", "pc", "Installed apps", "Installed"],
    ...(window.Lanes210_replace ? [["Lanes App Replacement", "layers", "", () => window.Lanes220_replace ? window.Lanes220_replace.open() : window.Lanes210_replace.open()]] : []),
    ["Temperatures", "thermo", "pc", "Temperatures", "Heat"],
    ...(window.Lanes210_timeline ? [["Lanes Timeline", "clock", "", window.Lanes210_timeline.open]] : []),
    ...(window.Lanes220_timeline ? [["Performance Timeline", "activity", "", window.Lanes220_timeline.open]] : []),
    ["Startup apps", "power", "settings", "Startup apps", "Startup"],
    ...(window.Lanes210_privacy ? [["Privacy Dashboard", "shield", "", window.Lanes210_privacy.open]] : []),
    ["Quick controls", "sliders", "", () => window.openQuick?.(), "Controls"]
  ]],
  ["Connections", [
    ["Downloads", "download", "downloads"],
    ["Torrents", "magnet", "torrents"],
    ["Phone", "phone", "phone"],
    ["Internet speed", "net", "speed", null, "Speed test"],
    ["VPN", "shield", "", () => window.openLanesVPN()],
    ["Proxies", "route", "proxies"]
  ]],
  ["Play & focus", [
    ["Mouse", "mouse", "mouse"],
    ["Vibrance", "palette", "vibrance"],
    ["Display", "monitor", "monitors"],
    ["Smoothness", "activity", "smooth"],
    ...(window.Lanes210_game ? [["Game Intelligence", "activity", "", () => window.Lanes210_game.open()]] : []),
    ["Add a game", "plus", "", () => $("#add-game").click(), "Add game"],
    ["Focus timer", "timer", "focus"],
    ...(typeof window.Lanes210_meeting?.open === "function"
      ? [["Meeting Mode", "monitor", "", () => window.Lanes210_meeting.open()]] : [])
  ]],
  ["Lanes", [
    ["Modes", "zap", "modes"],
    ["Lanes Automations", "zap", "", () => window.Lanes210_rules.open()],
    ...(window.Lanes220_studio ? [["Automation Studio", "zap", "", window.Lanes220_studio.open]] : []),
    ["Queue", "clock", "modes", () => { shellGo("modes"); $("#jobs-card").scrollIntoView({ block: "start" }); }],
    ["Look and feel", "spark", "", () => Look.open(true), "Look"],
    ["Hotkeys", "code", "settings", "Hotkeys"],
    ...(window.Lanes220_recovery ? [["Recovery Centre 2.0", "shield", "", () => window.Lanes220_recovery.open()]] : []),
    ["Settings", "sliders", "settings"]
  ]]
];
// The dock runs from edge to edge: as many of these as the window has room for, the everyday ones first.
const DOCK = ["Files", "Apps", "Downloads", "Torrents", "Phone", "AI", "Proxies", "Search", "Screenshots", "Convert", "Internet speed", "Disk space", "Memory", "Clean up", "Mouse", "Display", "Look and feel", "Installed apps", "Screen recorder", "Optimizer", "Vibrance", "Temperatures", "Startup apps", "Focus timer", "Smoothness", "This PC", "Modes", "Settings"];
// Preserve the original dock ordering independently of the All tools groups.
const dockOrder = ["Files", "Apps", "Convert", "Downloads", "Torrents", "Phone", "AI", "Proxies", "Search", "Screenshots", "Screen recorder", "Internet speed", "Focus timer", "Quick controls", "This PC", "Disk space", "Memory", "Clean up", "Optimizer", "Installed apps", "Temperatures", "Startup apps", "Mouse", "Vibrance", "Display", "Smoothness", "Add a game", "Modes", "Queue", "Look and feel", "Hotkeys", "Settings"];
const dockMost = () => Math.max(12, Math.floor((innerWidth - 56) / 84) - 2);
// Optimizer gathers what makes the PC faster, wherever it lives: [name, what for, page, section]
const OPTIMIZE = [["Performance check", "What holds your frame rate back, and the fix.", "pc", "Performance check"],
  ["Smoothness", "Compare frame rates and check frame pacing in Graphics Studio.", "smooth"],
  ["Startup apps", "Choose what opens when the PC starts.", "settings", "Startup apps"],
  ["Keep memory free", "Free memory on its own when it runs low.", "settings", "Keep memory free"],
  ["Network during games", "Hold back downloads while you play.", "settings", "Network during games"],
  ["Apps that came with Windows", "What each one is for, and which are safe to remove.", "pc", "Apps that came with Windows"]];
// a section's id, or its heading, or "main" for one with neither -> [name, what it is for]
const SECTIONS = {
  mouse: { "Curve": ["Curve", "How far the pointer moves when your hand moves fast or slow."],
    "Windows mouse and keyboard": ["Windows mouse and keyboard", "The speed settings Windows itself uses."],
    "Mouse profiles": ["Mouse profiles", "The settings kept inside your mouse."],
    "mouse-prog-card": ["Buttons", "Choose what each mouse button does."],
    "Mouse profile by activity": ["Mouse for each activity", "Switch mouse settings with what you're doing."],
    "poll-box": ["Report rate", "How often the mouse tells the PC where it is."],
    "dpi-card": ["Sensitivity (DPI)", "How sensitive the mouse sensor is."],
    "Everyday mouse": ["Everyday and modes", "The feel for daily use, and for each mode."],
    "Per game": ["Per game", "A different feel for each game."],
    "main": ["Driver and licence", "The Raw Accel driver behind the curve."] },
  clean: { "main": ["Free up space", "Temporary files and leftovers that are safe to clear."], "cl-groups": ["Free up space", ""],
    "bat-card": ["Battery", "How worn it is and how long it lasts."],
    "dh-card": ["Drive health", "Whether your drives are in good shape."],
    "st-card": ["Disk space", "What fills each drive, biggest first."],
    "pj-card": ["Project leftovers", "Folders that coding tools can make again."],
    "oi-card": ["Old installers", "Setup files you've already used."],
    "kl-card": ["Never clean these", "Folders Lanes must always leave alone."],
    "Left out on purpose": ["Left out on purpose", "What other cleaners do that Lanes won't, and why."] },
  pc: { "machine-card": ["About this PC", "What's inside, and what could run better."],
    "tune-card": ["Performance check", "What holds your frame rate back, and the fix."],
    "maker-card": ["Maker apps", "Control apps from the companies that made your parts."],
    "tools-card": ["Device controls", "Power, fans, sound and other hardware settings."],
    "link-card": ["Connection check", "How steady your internet is."],
    "tp-card": ["Temperatures", "How hot your parts are running."],
    "nu-card": ["Network use", "Which apps are using the internet."],
    "ev-card": ["Crashes and errors", "What Windows noted when something went wrong."],
    "ia-card": ["Installed apps", "See what's installed and remove what you don't need."],
    "wa-card": ["Apps that came with Windows", "What each one is for, and which are safe to remove."],
    "du-card": ["Duplicate files", "The same file saved more than once."] },
  settings: { "main": ["General", "How Lanes looks, starts and behaves."],
    "layouts-card": ["Page layouts", "Sidebar, Dock or Compact for Lanes, plus AI and Proxies layouts."],
    "Keep RAM free": ["Keep memory free", "Free memory on its own when it runs low."],
    "Network during games": ["Network during games", "Hold back downloads while you play."],
    "Startup apps": ["Startup apps", "Choose what opens when the PC starts."],
    "Drivers and updates": ["Drivers", "Whether your graphics driver is up to date."],
    "Backup": ["Backup", "Save all your Lanes settings to one file."],
    "Updates": ["Lanes updates", "Get the newest version of Lanes."],
    "Help": ["Help", "Report a problem or check that Lanes works."],
    "bl-card": ["Browser button", "Right-click anything online and download it with Lanes."],
    "cli-card": ["Command line", "For scripts and AI apps."],
    "Hotkeys": ["Hotkeys", "Keys that work anywhere, even in a game."],
    "Custom shortcuts": ["Custom shortcuts", "Run several actions with one key."] } };
const FIRST = { pc: [["Memory", "What is running now, what it does, and what you can close.", () => showHogs("all")]] };

const placeOf = v => Object.keys(PLACES).find(p => p === v || PLACES[p][1].includes(v)) || "overview";
const unitKey = u => u.id || $("h2", u)?.textContent.trim() || "main";
const units = v => $$(`#v-${v} > .stack > *`).filter(u => !u.matches(".banner, .sec-list"));
const secOf = (v, u) => SECTIONS[v][unitKey(u)] || [$("h2", u)?.textContent.trim() || "More", ""];
let shellAt = "overview", shellSec = "", shellDirect = false;
const listRow = (name, what, attr) => `<button class="sec-row" ${attr}><span><b>${esc(name)}</b><small>${esc(what)}</small></span><span class="sec-go" aria-hidden="true"></span></button>`;

function shellList(v) {  // one row for each section, in the page's order; two parts with one name share a row
  const stack = $(`#v-${v} > .stack`);
  const box = $(":scope > .sec-list", stack) || stack.insertAdjacentElement("afterbegin", Object.assign(document.createElement("div"), { className: "sec-list" }));
  const seen = new Set((FIRST[v] || []).map(f => f[0]));
  setVal(box, (FIRST[v] || []).map(([n, w], i) => listRow(n, w, `data-first="${i}"`)).join("")
    + units(v).filter(u => !u.hidden).map(u => secOf(v, u)).filter(([n]) => !seen.has(n) && seen.add(n)).map(([n, w]) => listRow(n, w, `data-sec="${esc(n)}"`)).join(""));
  return box;
}

// ---------- the dock and All tools ----------
const frame = $(".app"), dock = $("#dock"), tools = $("#tools"), ALL = TOOLS.flatMap(g => g[1]);
const order = ALL.map(t => t[0]);
const dockPicked = () => Array.isArray(Look.L.pins) ? Look.L.pins.filter(n => order.includes(n)) : DOCK.slice(0, dockMost()).sort((a,b) => dockOrder.indexOf(a) - dockOrder.indexOf(b));
const pins = () => dockPicked().slice(0, dockMost());
$("#tools-list").innerHTML = TOOLS.map(([name, list]) => `<div role="group" aria-label="${name}"><h3>${name}</h3>${list.map(t => `<div class="tl"><button data-tool="${esc(t[0])}"${t[0] === "Quick controls" ? ' id="quick-button"' : ""}>${icon(t[1])}${esc(t[0])}</button><button class="pin" data-pin="${esc(t[0])}"></button></div>`).join("")}</div>`).join("");
function addAlertsTool() {
  if (!window.Lanes220_alerts?.available() || $("#alerts220-tool")) return;
  const group = $('#tools-list [aria-label="Lanes"]');
  const entry = document.createElement("div");
  entry.className = "tl";
  entry.innerHTML = `<button type="button" id="alerts220-tool">${icon("activity")}Notification Centre</button>`;
  $("button", entry).onclick = event => {
    event.stopPropagation();
    toolsOpen(false);
    window.Lanes220_alerts.open();
  };
  group.append(entry);
}
addAlertsTool();
window.addEventListener("pywebviewready", addAlertsTool);
window.addEventListener("pywebviewready", () => {
  if (!window.Lanes220_profiles?.available()) return;
  const modesButton = $("#smart-profiles220");
  modesButton.onclick = () => window.Lanes220_profiles.open(picked);
  modesButton.hidden = false;
  const entry = document.createElement("div");
  entry.className = "tl";
  const button = document.createElement("button");
  button.type = "button";
  button.setAttribute("aria-haspopup", "dialog");
  button.innerHTML = icon("sliders") + "Smart Profiles";
  button.onclick = () => {
    toolsOpen(false);
    window.Lanes220_profiles.open();
  };
  entry.append(button);
  $('#tools-list [aria-label="Lanes"]').append(entry);
});
window.addEventListener("pywebviewready", () => {
  if (!window.Lanes210_workspace?.available()) return;
  const group = $('#tools-list [aria-label="Workspace"]');
  const entry = document.createElement("div");
  entry.className = "tl workspace210-entry";
  const plus = window.Lanes220_workspace?.available();
  const label = plus ? "Workspace Plus" : "Lanes Workspaces";
  entry.innerHTML = `<button type="button" data-tool="${label}">${icon("layers")}${label}</button>`;
  $("button", entry).onclick = event => {
    event.stopPropagation();
    toolsOpen(false);
    (plus ? window.Lanes220_workspace : window.Lanes210_workspace).open();
  };
  group.append(entry);
});
function dockDraw() {
  const mine = dockPicked(), rows = [["Home", "layers", "overview"], ...pins().map(n => ALL.find(t => t[0] === n))];
  dock.style.setProperty("--n", rows.length + 1);
  setVal(dock, rows.map(t => `<button data-tool="${esc(t[0])}" aria-label="${esc(t[0])}">${icon(t[1])}<span>${esc(t[4] || t[0])}</span></button>`).join("") + `<button data-all aria-label="All tools" aria-expanded="false">${icon("plus")}<span>All tools</span></button>`);
  $$(".pin", tools).forEach(b => { const on = mine.includes(b.dataset.pin); b.setAttribute("aria-pressed", on); b.textContent = on ? "In dock" : "Add"; b.setAttribute("aria-label", on ? `Take ${b.dataset.pin} out of the dock` : `Put ${b.dataset.pin} in the dock`); });
  $("[data-all]", dock).setAttribute("aria-expanded", frame.classList.contains("tools-on"));
  dockMark();
}
function dockMark() {  // the tool you're in; a section's own tool wins over its page's
  const mine = [["Home", "", "overview"], ...ALL].filter(t => t[2] === shellAt && typeof t[3] !== "function"), hit = mine.find(t => t[3] && t[3] === shellSec) || mine.find(t => !t[3]);
  window.Workspace?.mark(hit?.[0]);
  $$("button", dock).forEach(b => { const on = "all" in b.dataset ? frame.classList.contains("tools-on") : b.dataset.tool === hit?.[0]; b.classList.toggle("s", on); on && b.dataset.tool ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current"); });
}
function runTool(name) {
  toolsOpen(false);
  const t = ALL.find(x => x[0] === name);
  if (name !== "Look and feel") Look.open(false);
  if (name === "Home") { Home.pick(false); return shellGo("overview"); }
  if (typeof t[3] === "function") return t[3]();
  if (name === "Memory") return showHogs("all");
  shellGo(t[2]); if (t[3]) openSection(t[3]);
}
function toolsOpen(on = !frame.classList.contains("tools-on"), choose = false) {
  const was = frame.classList.contains("tools-on");
  if (on) Look.open(false);
  frame.classList.toggle("tools-on", on); frame.classList.toggle("choosing", on && choose); tools.inert = !on; $("#sheet").inert = on;
  $("[data-all]", dock)?.setAttribute("aria-expanded", on);
  $("#tools-pins").textContent = on && choose ? "Done" : "Choose the dock's tools"; dockMark(); Look.play();
  if (was && !on) (window.Workspace?.launcher() || $("#tools-open"))?.focus({ preventScroll: true });
  if (on) { renderNow(); $("#srch-all").focus({ preventScroll: true, focusVisible: false }); }
  if (was !== on) {
    window.syncHomeControls?.();
    if (on && api) loadNow();
  }
}
window.toolsOpen = toolsOpen;
dock.addEventListener("click", e => { const b = e.target.closest("button"); if (b) "all" in b.dataset ? toolsOpen() : runTool(b.dataset.tool); });
tools.addEventListener("click", e => {
  if (e.target === tools) return toolsOpen(false);
  const b = e.target.closest("button"); if (!b) return;
  if (b.dataset.pin) {
    const mine = dockPicked(), at = mine.indexOf(b.dataset.pin);
    if (at >= 0) mine.splice(at, 1); else if (mine.length >= dockMost()) return toast(`The dock holds ${dockMost()} tools here. Take one out first.`); else mine.push(b.dataset.pin);
    Look.L.pins = mine; Look.save(); return dockDraw();
  }
  if (b.id === "tools-pins") return toolsOpen(true, !frame.classList.contains("choosing"));
  if (b.id === "srch-all") { toolsOpen(false); return showSearch(); }
  if (b.id === "quick-button") return toolsOpen(false);  // it opens its own window
  if (b.dataset.tool) return runTool(b.dataset.tool);
  if (b.dataset.now && !/^(mode|mouse|vib|look)$/.test(b.dataset.now)) toolsOpen(false);  // those four open a small menu here
});
$("#tools-open").onclick = () => toolsOpen();
$("#logo").onclick = () => runTool("Home");
document.addEventListener("keydown", e => {
  if (e.key !== "Escape" || $("dialog[open], .modal-bg, .pop")) return;
  if (frame.classList.contains("tools-on")) toolsOpen(false);
  else if (frame.classList.contains("look-on")) Look.open(false);
  else if (Home.picking) Home.pick(false);
  else return;
  e.preventDefault();
});

function shellDraw() {
  const v = shellAt, listed = v in SECTIONS;
  frame.dataset.view = v;
  if (listed) {
    shellList(v).hidden = !!shellSec;
    units(v).forEach(u => { const on = shellSec && secOf(v, u)[0] === shellSec; u.classList.toggle("sec-off", !on); u.classList.toggle("sec-on", !!on); });
  }
  const area = AREAS[v]?.[0] || PLACES[placeOf(v)][0], back = shellSec ? area : "";
  $("#place-title").textContent = shellSec || area;
  $("#place-back").hidden = !back;
  $("#place-back").setAttribute("aria-label", back ? `Back to ${back}` : "");
  $("#place-back span").textContent = back;
  dockMark();
}
function shellTab(v, directSection = "") {
  window.Worksets?.visit(v);
  shellAt = v; shellSec = directSection; shellDirect = !!directSection;
  shellDraw();
  $(".scroll").scrollTop = 0;
  window.syncHomeControls?.();
  if (v === "overview") { Home.layout(); window.Workspace?.readings(); }
  if (v === "overview") Look.restartRoad(); else Look.play();
}
function openSection(name) {
  shellSec = name;
  shellDraw();
  $(".scroll").scrollTop = 0;
  window.dispatchEvent(new Event("resize"));  // charts measure themselves once they can be seen
}
function revealSection(el) {  // a link to something inside a closed section opens it
  if (!(shellAt in SECTIONS) || !el) return;
  const u = units(shellAt).find(u => u === el || u.contains(el));
  if (u) openSection(secOf(shellAt, u)[0]);
}
function shellGo(v, directSection) { seg($("#tabs"), v, showTab); showTab(v, directSection); }
function shellBack() {
  if (!shellSec) return;
  const was = shellSec;
  if (shellDirect) shellGo(shellAt);
  else openSection("");
  $$(".sec-row").find(b => b.dataset.sec === was)?.focus();
}

$(".scroll").append(Object.assign(document.createElement("div"), { className: "view", id: "v-optimize", innerHTML: `<div class="sec-list">${OPTIMIZE.map(([n, w, v, sec]) => listRow(n, w, `data-area="${v}" data-to="${esc(sec || "")}"`)).join("")}</div>` }));
$("#place-back").onclick = shellBack;
$(".scroll").addEventListener("click", e => {
  const b = e.target.closest(".sec-row");
  if (!b || b.closest(".view")?.id !== "v-" + shellAt) return;
  if (b.dataset.area) { shellGo(b.dataset.area); if (b.dataset.to) openSection(b.dataset.to); }
  else if (b.dataset.first) FIRST[shellAt][+b.dataset.first][2]();
  else { openSection(b.dataset.sec); $("#place-back").focus({ focusVisible: false }); }
});
document.addEventListener("keydown", e => { if (e.altKey && e.key === "ArrowLeft" && !$("dialog[open], .modal-bg, .pop") && !$(".app")?.matches(".tools-on, .look-on")) { e.preventDefault(); shellBack(); } });
for (const v in SECTIONS) new MutationObserver(() => { if (shellAt === v && !shellSec) shellDraw(); })
  .observe($(`#v-${v} > .stack`), { attributes: true, attributeFilter: ["hidden"], subtree: true });
tools.inert = true;
dockDraw(); addEventListener("resize", () => { if (dockDraw.most !== dockMost()) { dockDraw.most = dockMost(); dockDraw(); } });
Look.apply();
shellTab(document.querySelector(".view.on")?.id.slice(2) || "overview");
