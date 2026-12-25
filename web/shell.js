/* The frame: three places and every tool in the sidebar. A place opens a short list, and one thing is open at a time.
   The old tabs are still there underneath (#tabs, hidden), so links, search and tests keep working. */
const PLACES = {
  overview: ["Overview", ["overview"]], play: ["Play", ["mouse", "vibrance", "monitors", "smooth", "focus"]],
  pc: ["This PC", ["pc"]], modes: ["Modes", []], optimize: ["Optimizer", []], settings: ["Settings", ["settings"]] };
const AREAS = {
  mouse: ["Mouse", "Speed, feel and buttons, for every game or just one."],
  vibrance: ["Vibrance", "Stronger colours while a game is in front."],
  monitors: ["Display", "Brightness, contrast and boxes for your desktop icons."],
  smooth: ["Smoothness", "See your frame rate, and whether Gaming mode helps."],
  focus: ["Focus", "Silence everything and work against a timer."],
  clean: ["Clean up", "Free up space, safely."],
  search: ["Search", "Find any file, by its name or by what it says."],
  downloads: ["Downloads", "Save videos, music and files, and keep the folder tidy."],
  speed: ["Internet speed", "How fast your internet is, right now."] };
// the sidebar: [name, icon, page, section on it, or what to run]. A tool is listed once it exists.
const SIDE = [[["Overview", "layers", "overview"], ["Play", "gamepad", "play"], ["This PC", "cpu", "pc"]],
  [["Downloads", "download", "downloads"], ["Search", "search", "search"], ["Internet speed", "net", "speed"], ["Disk space", "hdd", "clean", "Disk space"],
    ["Memory manager", "ram", "", () => showHogs("all")], ["Clean up", "broom", "clean"]],
  [["Modes", "zap", "modes"], ["Optimizer", "gauge", "optimize"], ["Mouse", "mouse", "mouse"], ["Vibrance", "palette", "vibrance"], ["Display", "monitor", "monitors"]],
  [["Settings", "sliders", "settings"]]];
// Optimizer gathers what makes the PC faster, wherever it lives: [name, what for, page, section]
const OPTIMIZE = [["Performance check", "What holds your frame rate back, and the fix.", "pc", "Performance check"],
  ["Smoothness", "See your frame rate, and whether Gaming mode helps.", "smooth"],
  ["Startup apps", "Choose what opens when the PC starts.", "settings", "Startup apps"],
  ["Keep memory free", "Free memory on its own when it runs low.", "settings", "Keep memory free"],
  ["Network during games", "Hold back downloads while you play.", "settings", "Network during games"],
  ["Apps that came with Windows", "What each one is for, and which are safe to remove.", "pc", "Apps that came with Windows"]];
// a section's id, or its heading, or "main" for one with neither -> [name, what it is for]
const SECTIONS = {
  mouse: { "Curve": ["Curve", "How far the pointer moves when your hand moves fast or slow."],
    "Windows mouse and keyboard": ["Windows mouse and keyboard", "The speed settings Windows itself uses."],
    "Logitech onboard profiles": ["Logitech profiles", "Settings stored inside a Logitech mouse."],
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
const FIRST = { pc: [["Lanes memory manager", "What is running now, what it does, and what you can close.", () => showHogs("all")]] };

const placeOf = v => Object.keys(PLACES).find(p => p === v || PLACES[p][1].includes(v)) || "overview";
const unitKey = u => u.id || $("h2", u)?.textContent.trim() || "main";
const units = v => $$(`#v-${v} > .stack > *`).filter(u => !u.matches(".banner, .sec-list"));
const secOf = (v, u) => SECTIONS[v][unitKey(u)] || [$("h2", u)?.textContent.trim() || "More", ""];
let shellAt = "overview", shellSec = "";
const listRow = (name, what, attr) => `<button class="sec-row" ${attr}><span><b>${esc(name)}</b><small>${esc(what)}</small></span><span class="sec-go" aria-hidden="true"></span></button>`;

function shellList(v) {  // one row for each section, in the page's order; two parts with one name share a row
  const stack = $(`#v-${v} > .stack`);
  const box = $(":scope > .sec-list", stack) || stack.insertAdjacentElement("afterbegin", Object.assign(document.createElement("div"), { className: "sec-list" }));
  const seen = new Set((FIRST[v] || []).map(f => f[0]));
  box.innerHTML = (FIRST[v] || []).map(([n, w], i) => listRow(n, w, `data-first="${i}"`)).join("")
    + units(v).filter(u => !u.hidden).map(u => secOf(v, u)).filter(([n]) => !seen.has(n) && seen.add(n)).map(([n, w]) => listRow(n, w, `data-sec="${esc(n)}"`)).join("");
  return box;
}
function shellDraw() {
  const v = shellAt, listed = v in SECTIONS, place = placeOf(v);
  const rows = SIDE.flat(), here = rows.findIndex(r => r[2] === v && r[3] && r[3] === shellSec), at = here >= 0 ? here : rows.findIndex(r => r[2] === v && !r[3]), on1 = at >= 0 ? at : rows.findIndex(r => r[2] === place);
  $(".app").dataset.view = v;
  $$("#side button").forEach(b => { const on = +b.dataset.i === on1; b.classList.toggle("on", on); on ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current"); });
  if (listed) {
    shellList(v).hidden = !!shellSec;
    units(v).forEach(u => { const on = shellSec && secOf(v, u)[0] === shellSec; u.classList.toggle("sec-off", !on); u.classList.toggle("sec-on", !!on); });
  }
  const area = AREAS[v]?.[0] || PLACES[place][0], back = shellSec ? area : PLACES[place][1].includes(v) && v in AREAS ? PLACES[place][0] : "";
  $("#place-title").textContent = shellSec || area;
  $("#place-back").hidden = !back;
  $("#place-back span").textContent = back;
}
function shellTab(v) {
  shellAt = v; shellSec = "";
  shellDraw();
  $(".scroll").scrollTop = 0;
  if (v === "modes") shellModes();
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
function shellGo(v) { seg($("#tabs"), v, showTab); showTab(v); }
function shellBack() { if (shellSec) { const was = shellSec; openSection(""); $$(".sec-row").find(b => b.dataset.sec === was)?.focus(); } else if (!$("#place-back").hidden) shellGo(placeOf(shellAt)); }

const dynamic = (id, html) => $(".scroll").append(Object.assign(document.createElement("div"), { className: "view", id: "v-" + id, innerHTML: html }));
dynamic("play", `<div class="sec-list">${PLACES.play[1].map(v => listRow(...AREAS[v], `data-area="${v}"`)).join("")}</div>`);
dynamic("optimize", `<div class="sec-list">${OPTIMIZE.map(([n, w, v, sec]) => listRow(n, w, `data-area="${v}" data-to="${esc(sec || "")}"`)).join("")}</div>`);
dynamic("modes", `<div class="sec-list" id="mode-rows"></div>`);
function shellModes() {  // every mode with what it does, and Focus's timer
  if (shellAt !== "modes" || !S?.modes) return;
  setVal($("#mode-rows"), S.modes.map(m => `<div class="mode-row${m.name === S.armed ? " on" : ""}">${icon(m.icon)}<span><b>${esc(m.name)}</b><small>${esc(m.desc)}</small></span>
    <button class="btn sm${m.name === S.armed ? " primary" : ""}" data-turn="${esc(m.name)}" aria-label="${m.name === S.armed ? "Turn off" : "Turn on"} ${esc(m.name)}">${m.name === S.armed ? "Turn off" : "Turn on"}</button></div>`).join("")
    + listRow("Focus timer and clocks", AREAS.focus[1], 'data-area="focus"'));
}
$("#side").innerHTML = SIDE.map((g, n) => `<div role="group">${g.map(r => `<button data-i="${SIDE.slice(0, n).flat().length + g.indexOf(r)}">${icon(r[1])}${esc(r[0])}</button>`).join("")}</div>`).join("");
$("#side").addEventListener("click", e => { const b = e.target.closest("button"); if (!b) return; const [, , v, sec] = SIDE.flat()[+b.dataset.i]; if (typeof sec === "function") return sec(); shellGo(v); if (sec) openSection(sec); });
$("#place-back").onclick = shellBack;
$(".scroll").addEventListener("click", e => {
  const turn = e.target.closest("[data-turn]");
  if (turn) { busy(turn, async () => { S.armed = await call("activate", S.armed === turn.dataset.turn ? null : turn.dataset.turn); await tick(); shellModes(); }); return; }
  const b = e.target.closest(".sec-row");
  if (!b) return;
  if (b.dataset.area) { shellGo(b.dataset.area); if (b.dataset.to) openSection(b.dataset.to); }
  else if (b.dataset.first) FIRST[shellAt][+b.dataset.first][2]();
  else { openSection(b.dataset.sec); $("#place-back").focus({ focusVisible: false }); }
});
document.addEventListener("keydown", e => { if (e.altKey && e.key === "ArrowLeft" && !$(".modal-bg")) { e.preventDefault(); shellBack(); } });
for (const v in SECTIONS) new MutationObserver(() => { if (shellAt === v && !shellSec) shellDraw(); })
  .observe($(`#v-${v} > .stack`), { attributes: true, attributeFilter: ["hidden"], subtree: true });
shellTab(document.querySelector(".view.on")?.id.slice(2) || "overview");
