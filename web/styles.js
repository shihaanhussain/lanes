/* Styles: the letters, frames, bars and movement of the whole app, chosen in Settings, Look. Normal is Lanes as it always was.
   styles.css draws them. The colour, the light and the backdrop stay with look.js. The terminal style follows Blip's dashboard (MIT, picogeeks). */
window.Styles = (() => {
const root = document.documentElement, q = (s, e = document) => e.querySelector(s), qa = (s, e = document) => [...e.querySelectorAll(s)], calm = matchMedia("(prefers-reduced-motion: reduce)");
const P = { style: "Normal", move: "Full", frame: "Square", bar: "Solid", font: "Own" };
const WRITERS = {
  "Typewriter Classic": '"Courier New",Courier,monospace',
  "Typewriter Modern": 'Consolas,"Lucida Console",monospace',
  "Typewriter Compact": '"Lucida Console",Consolas,monospace'
};
const FACES = { Own: "", Terminal: '"Cascadia Mono",Consolas,monospace', Inter: '"Inter",sans-serif', Pixel: '"VT323",monospace', "Chakra Petch": '"Chakra Petch",sans-serif', "Source Serif": '"Source Serif 4",Georgia,serif', Archivo: '"Archivo",sans-serif', Manrope: '"Manrope",sans-serif', ...WRITERS };
const on = () => P.style !== "Normal", OUT = "cubic-bezier(.16,1,.3,1)";
const quiet = () => !Look.L.move || document.hidden || !document.hasFocus();  // still while a game or another app is in front
const moving = () => on() && P.move !== "Off" && !calm.matches && !quiet();
const SHADES = { Blue: [["Lanes blue", "#2f55d8"], ["Sky", "#1c7bc0"], ["Navy", "#23408f"], ["Ice", "#5b8def"]], Teal: [["Aurora", "#0c7564"], ["Lagoon", "#0f7f8c"], ["Glacier", "#1c6a96"], ["Mint", "#2a9d7c"]], Green: [["Terminal green", "#2f8f4a"], ["Forest", "#2d6a3a"], ["Lime", "#5d8a12"], ["Veil", "#55701f"]],
  Yellow: [["Gilded", "#7f6210"], ["Honey", "#b07a08"], ["Sand", "#d8bf69"], ["Lemon", "#8f8408"]], Orange: [["Ember", "#b8431f"], ["Tangerine", "#cc5a10"], ["Bronze", "#8d5a2a"], ["Peach", "#c46a45"]], Red: [["Ruby", "#b3203a"], ["Tomato", "#c8392b"], ["Wine", "#7f2438"], ["Coral", "#d0505a"]],
  Pink: [["Bloom", "#b03a6c"], ["Neon", "#c2268f"], ["Rose", "#b85b7c"], ["Berry", "#8c2a66"]], Purple: [["Haze", "#6a55b0"], ["Violet", "#7a3fd0"], ["Indigo", "#4a45b8"], ["Lilac", "#9068c4"]], Grey: [["Mono", "#3d4048"], ["Steel", "#5a6b7d"], ["Stone", "#6f675e"], ["Silver", "#7d828c"]] };
const COLOURS = Object.fromEntries(Object.values(SHADES).flat());
const FONT = { Matrix: '"Lanes Dots",Consolas,monospace', Normal: '"Segoe UI Variable Display","Segoe UI",sans-serif', Terminal: '"Cascadia Mono",Consolas,monospace', Pixel: '"VT323",monospace', Blueprint: '"Chakra Petch",sans-serif', Print: '"Source Serif 4",Georgia,serif', Soft: '"Manrope",sans-serif', Poster: '"Archivo",sans-serif', Glass: '"Segoe UI Variable Display","Segoe UI",sans-serif', Bold: '"Inter","Segoe UI",sans-serif' }, STYLES = Object.keys(FONT);
// A theme sets everything at once; every part can still be changed below it.
// [style, colour, light, bars, frames, backdrop, page and words in the little picture]
const matrix = (accent, paper, light="Light") => ["Matrix", accent, light, "Thin", "Square", "Plain", paper, light==="Light"?"#111":"#fff"];
const THEMES = {
  "Dot Matrix": matrix("#181818","#ececec"),
  "Dot Cobalt": matrix("#2545bc","#e3e9fb"),
  "Dot Sage": matrix("#17644d","#e0eee7"),
  "Dot Rose": matrix("#9f304e","#f5e3e7"),
  "Dot Sand": matrix("#87460d","#f2e7d9"),
  "Dot Midnight": matrix("#a4bcff","#1b2130","Dark"),
  Lanes: ["Normal", "#2f55d8", "Auto", "Solid", "Square", "Plain", "#f3f4f8", "#12151c"], "Lanes terminal": ["Terminal", "#2f55d8", "Dark", "Solid", "Square", "Plain", "#0c0f17", "#e2e5ec"], "Green screen": ["Terminal", "#2f8f4a", "Black", "Blocks", "Square", "Plain", "#000", "#e2e5ec"], "Old amber": ["Terminal", "#b07a08", "Dark", "Blocks", "Square", "Plain", "#14100a", "#ece4d6"], "Midnight sand": ["Bold", "#d8bf69", "Dark", "Solid", "Square", "Plain", "#141311", "#ebe6dc", "#d8bf69"], "Paper sand": ["Bold", "#7f6210", "Light", "Solid", "Square", "Plain", "#f1ede4", "#1b1916"], Arcade: ["Pixel", "#c2268f", "Dark", "Blocks", "Square", "Plain", "#130b12", "#efe2ec"], "8-bit sky": ["Pixel", "#1c7bc0", "Light", "Blocks", "Square", "Plain", "#eaf2f8", "#10202c"],
  Blueprint: ["Blueprint", "#2f55d8", "Dark", "Solid", "Square", "Plain", "#141c3a", "#e4e9f8"], Draftsman: ["Blueprint", "#5a6b7d", "Light", "Thin", "Square", "Plain", "#eef1f4", "#1b222b"], "Morning paper": ["Print", "#b3203a", "Light", "Solid", "Square", "Plain", "#f7f5ef", "#17160f"], "Night edition": ["Print", "#b07a08", "Dark", "Solid", "Square", "Plain", "#15140f", "#f0ece1"], Candy: ["Soft", "#b03a6c", "Light", "Solid", "Square", "Plain", "#f6dde8", "#3a1526"], Lavender: ["Soft", "#7a3fd0", "Dark", "Solid", "Square", "Plain", "#241d33", "#ece6f6"],
  "Big red": ["Poster", "#b3203a", "Light", "Solid", "Square", "Plain", "#b3203a", "#fff", "#fff"], "Lanes poster": ["Poster", "#2f55d8", "Dark", "Solid", "Square", "Plain", "#2f55d8", "#fff", "#fff"], Frosted: ["Glass", "#1c7bc0", "Light", "Solid", "Square", "Plain", "linear-gradient(120deg,#a9d3f0,#e6cdf0,#c3ece6)", "#10202c"], "Night glass": ["Glass", "#4a45b8", "Dark", "Solid", "Square", "Plain", "linear-gradient(120deg,#3a3a80,#4a2a55,#1c4048)", "#eef0fa"], "Northern night": ["Normal", "#0c7564", "Dark", "Solid", "Square", "Northern lights", "linear-gradient(#0b2a33,#06151c)", "#e6f1ee"], Hills: ["Normal", "#b8431f", "Light", "Solid", "Square", "Paper hills", "linear-gradient(#fbf1ea,#eecdb9)", "#2a1a12"] };
const opts = (k, list) => `<div class="lk-o" role="group" aria-label="${k}">${list.map(v => `<button data-lk="${k}" data-to="${v}">${v}</button>`).join("")}</div>`;
SECTIONS.settings = { "lv-look": ["Look", "Styles, themes, colours and how Lanes moves."], ...SECTIONS.settings };
q("#v-settings .card").insertAdjacentHTML("beforebegin", `<div class="card" id="lv-look"><div class="card-head"><h2>Look</h2></div><div class="lk">
<span>Themes</span><div class="lk-th" role="group" aria-label="Themes">${Object.entries(THEMES).map(([n, t]) => `<button data-lk="theme" data-to="${n}"><span class="lk-pic ${t[0]} ${t[3].toLowerCase()}" style="--pf:${esc(FONT[t[0]])};--c:${t[8] || (t[2] === "Light" || t[2] === "Auto" ? t[1] : `color-mix(in srgb,${t[1]} 55%,#fff)`)};--pg:${t[6]};--tx:${t[7]}">Gaming<u></u><i></i></span>${n}</button>`).join("")}</div>
<span>Style</span>${opts("style", STYLES)}
<span>Font</span><div class="lk-o" role="group" aria-label="font">${Object.entries(FACES).map(([n, f]) => `<button data-lk="font" data-to="${n}" style="${f ? `font-family:${esc(f)}!important` : ""}">${n === "Own" ? "The style's own" : n}</button>`).join("")}<div id="lk-sample" aria-live="polite"></div></div>
<span>Colour</span><div><div class="lk-sh">${Object.entries(SHADES).map(([f, l]) => `<div role="group" aria-label="${f}"><span>${f}</span>${l.map(([n, c]) => `<button data-lk="colour" data-to="${c}" title="${n}" aria-label="${n}" style="--c:${c}"></button>`).join("")}</div>`).join("")}</div><div class="lk-line"><span id="lk-name"></span><label class="lk-own"><i style="background:conic-gradient(#e33,#ea3,#3a4,#29d,#63d,#e33)"></i>Your own<input type="color" aria-label="Your own colour"></label></div></div>
<span>Light</span>${opts("light", ["Auto", "Light", "Dark", "Black"])}
<span>Daily schedule</span><div class="pd-daily"><label><input id="pd-daily" type="checkbox"> Follow schedule</label>
<label>Light from <input class="field" type="time" id="pd-light"></label><label>Dark from <input class="field" type="time" id="pd-dark"></label>
<small role="status" id="pd-state"></small></div>
<span data-t>Bars</span>${opts("bar", ["Solid", "Blocks", "Thin"])}<span data-t>Frames</span>${opts("frame", ["Square", "Round", "None"])}<span data-t>Movement</span>${opts("move", ["Full", "Calm", "Off"])}
<span>Home</span><div class="lk-o"><button id="lk-more">Mood, backdrop and what Home shows</button></div></div></div>`);

const look = q("#lv-look"), own = q(".lk-own input"), slow = () => P.move === "Calm";
const CHOICES = { style: STYLES, move: ["Full", "Calm", "Off"], frame: ["Square", "Round", "None"], bar: ["Solid", "Blocks", "Thin"], font: Object.keys(FACES) };
try { const kept = JSON.parse(localStorage.getItem("lanes-style")) || {}; for (const k in CHOICES) if (CHOICES[k].includes(kept[k])) P[k] = kept[k]; } catch { /* first run, or storage is off */ }
const light = () => localStorage.getItem("lanes-theme") || "auto", framed = () => ["Terminal", "Blueprint"].includes(P.style);
const isTheme = t => t[0] === P.style && P.font === "Own" && t[1] === Look.colour().toLowerCase() && t[2].toLowerCase() === light() && t[5] === Look.L.back && (!on() || (t[3] === P.bar && (t[4] === P.frame || !framed())));
function apply() {
  if (on()) { root.setAttribute("data-term", ""); Object.assign(root.dataset, { style: P.style, frame: framed() ? P.frame.toLowerCase() : "own", bar: P.bar.toLowerCase() }); }
  else for (const a of ["data-term", "data-style", "data-frame", "data-bar"]) root.removeAttribute(a);
  root.toggleAttribute("data-font", P.font !== "Own"); root.style.setProperty("--face", FACES[P.font] || "inherit");
  const sample = q("#lk-sample", look);
  const face = WRITERS[P.font];
  sample.hidden = !face;
  const line = face ? face.split(",")[0].replaceAll('"', '') + "  /  The quick brown fox  0123456789" : "";
  if (sample.textContent !== line) sample.textContent = line;
  const c = Look.colour().toLowerCase();
  qa("[data-lk]", look).forEach(b => { const k = b.dataset.lk, v = b.dataset.to; b.setAttribute("aria-pressed", String(k === "theme" ? isTheme(THEMES[v]) : k === "colour" ? v === c : k === "light" ? v.toLowerCase() === light() : P[k] === v)); });
  q("#lk-name").textContent = Object.keys(COLOURS).find(n => COLOURS[n] === c) || "Your own " + c; own.value = c; own.parentElement.classList.toggle("on", !Object.values(COLOURS).includes(c));
  for (const k of ["bar", "frame", "move"]) { const g = q(`[aria-label="${k}"]`, look); g.hidden = g.previousElementSibling.hidden = !(k === "frame" ? framed() : on()); }
  if (on() && P.style !== "Matrix") beat();
  else {
    clearTimeout(next); clearTimeout(frame);
    rate = at = 0; flow.fill(0);
    lineNow.classList.remove("on"); area.classList.remove("on");
  }
}
const save = () => { try { localStorage.setItem("lanes-style", JSON.stringify(P)); } catch { toast("This look will last until Lanes closes."); } };
const paint = c => { Look.L.own = c; Look.apply(); Look.save(); apply(); };
const setLight = v => {
  localStorage.setItem("lanes-theme", v);
  call("set_theme", v).catch(() => {}); // call already reports bridge failures.
};
function chooseLight(value, fromHeader = false) {
  const custom = ["Yours", "Night sky", "Northern lights"].includes(Look.L.back);
  if (fromHeader && custom) {
    Look.L.manualBackdrop = Look.L.back;
    Look.save();
  } else if (Look.L.manualBackdrop) {
    delete Look.L.manualBackdrop;
    Look.save();
  }
  setLight(value);
  if (typeof Productivity !== "undefined") Productivity.overrideSchedule(fromHeader);
  Look.apply();
  apply();
}
q("#header-theme").onclick = () => chooseLight(root.dataset.theme === "dark" ? "light" : "dark", true);
function change(go) {  // the new look wipes down over the old one
  const all = () => { go(); Look.apply(); Look.save(); save(); apply(); dispatchEvent(new Event("resize")); };
  if (!document.startViewTransition || calm.matches || P.move === "Off" || quiet()) { all(); return enter(); }
  root.setAttribute("data-wipe", ""); const v = document.startViewTransition(all); for (const p of [v.ready, v.updateCallbackDone]) p.catch(() => {}); v.finished.catch(() => {}).finally(() => { root.removeAttribute("data-wipe"); enter(); });
}
own.oninput = () => paint(own.value); q("#lk-more").onclick = () => Look.open(true);
look.addEventListener("click", e => { const b = e.target.closest("[data-lk]"); if (!b) return; const k = b.dataset.lk, v = b.dataset.to;
  if (k === "theme") return change(() => { const t = THEMES[v]; P.style = t[0]; P.bar = t[3]; P.frame = t[4]; P.font = "Own"; Look.L.own = t[1]; delete Look.L.manualBackdrop; Look.L.back = t[5]; setLight(t[2].toLowerCase()); });
  if (k === "style") return P.style === v ? 0 : change(() => { P.style = v; });
  if (k === "colour") return paint(v); if (k === "light") return chooseLight(v.toLowerCase());
  P[k] = v; save(); apply(); if (k === "move") enter(); });
q("#look").addEventListener("click", () => setTimeout(apply)); q("#look").addEventListener("input", () => setTimeout(apply));

// ---- a title types in, letter by letter; rows print from the top; bars fill
function type(el) {
  if (!el?.offsetParent || !moving()) return;
  const n = Math.max(3, el.textContent.trim().length), t = { duration: Math.min(620, n * 42) * (slow() ? 1.6 : 1), easing: `steps(${n})`, fill: "backwards" };
  el.getAnimations().forEach(a => a.cancel());
  el.animate([{ clipPath: "inset(-10% 100% -10% 0)" }, { clipPath: "inset(-10% 0 -10% 0)" }], t);
  let c = q(".lv-caret"); c?.remove(); 
  const r = document.createRange(); r.selectNodeContents(el); const b = r.getBoundingClientRect(), hgt = b.height * .72;
  c = Object.assign(document.createElement("i"), { className: "lv-caret" });
  c.style.cssText = `position:fixed;z-index:9;pointer-events:none;left:${b.left + 3}px;top:${b.top + (b.height - hgt) / 2}px;width:${hgt * .5}px;height:${hgt}px;background:var(--g)`;
  document.body.append(c); c.animate([{ transform: "none" }, { transform: `translateX(${b.width}px)` }], { ...t, fill: "both" });
  c.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 480, delay: t.duration, iterations: 3, easing: "steps(2, jump-none)" }).onfinish = () => c.remove();
}
const ROWS = ".card-head,.sec-row,.toolrow,.setting,.fd-box,.st-row,.tn-row,.dl-row,tbody tr,.tile,.tr-first>*,.lay,.ap-r,.ph-r,.fx-r,.st-track,.bar,#bp>*,#lv-dl>*,.lk>*,.lbl,.muted.small";
function rows(view) {
  if (slow()) return bars(view);
  const box = q(".scroll")?.getBoundingClientRect(); if (!box) return;
  qa(ROWS, view).filter(e => { const r = e.getBoundingClientRect(); return r.height && r.top < box.bottom && !e.parentElement.closest(".sec-row,.tn-row,.dl-row,.tile,.st-row,#bp>*"); }).slice(0, 34)
    .forEach((e, i) => e.animate([{ opacity: 0, clipPath: "inset(0 100% 0 0)" }, { opacity: 1, clipPath: "inset(0 0 0 0)" }], { duration: 260, delay: 40 + i * 24, easing: OUT, fill: "backwards" }));
  bars(view);
}
const bars = v => qa(".bar>i,.st-track>i,.hog-bar>i,.st-bar", v).filter(e => e.offsetParent).slice(0, 30).forEach((e, i) => e.animate([{ clipPath: "inset(0 100% 0 0)" }, { clipPath: "inset(0 0 0 0)" }], { duration: 850, delay: 180 + i * 35, easing: OUT, fill: "backwards" }));
let wait = 0;
function enter() { clearTimeout(wait); wait = setTimeout(() => { if (!moving()) return; const v = qa(".view").find(e => e.offsetParent); if (!v) return;
  if (v.id === "v-overview") { type(q("#h .tx2 h2")); qa("#h .row-tile,#h-ctl>*").forEach((e, i) => e.animate([{ opacity: 0, clipPath: "inset(0 0 100% 0)" }, { opacity: 1, clipPath: "inset(0 0 0 0)" }], { duration: 300, delay: 60 + i * 30, easing: OUT, fill: "backwards" })); }
  else { type(q("#place-title")); rows(v); } }, 40); }
new MutationObserver(enter).observe(q("#place-title"), { childList: true, characterData: true, subtree: true });
new MutationObserver(enter).observe(q(".app"), { attributes: true, attributeFilter: ["data-view"] });

// ---- numbers run to their new value instead of jumping
const seen = new WeakMap();
const run = el => { const t = [...el.childNodes].find(n => n.nodeType === 3 && /\d/.test(n.data)); if (!t) return; const m = t.data.match(/[\d.]+/)[0], to = +m, from = seen.get(el); seen.set(el, to); if (!moving() || from === undefined || from === to) return;
  const t0 = performance.now(), dec = (m.split(".")[1] || "").length, full = t.data, step = now => { if (!t.isConnected) return; const k = Math.min(1, (now - t0) / 450); t.data = k === 1 ? full : full.replace(m, (from + (to - from) * (1 - (1 - k) ** 3)).toFixed(dec)); if (k < 1) setTimeout(step, 90, performance.now() + 90); }; step(t0 + 90); };  // five steps, not every frame: Lanes stays light
const B8 = "▁▂▃▄▅▆▇█", spark = (a, top) => a.map(v => B8[Math.max(0, Math.min(7, Math.round(v / top * 7)))]).join("");
for (const id of ["k-cpu", "k-gpu", "k-ram"]) { const v = q(`#${id} .val`), hist = Array.from({ length: 9 }, () => 0); let sp; if (id !== "k-ram") { sp = Object.assign(document.createElement("span"), { className: "lv-sp", ariaHidden: "true" }); v.after(sp); }
  const go = () => { run(v); if (sp && on()) { hist.push(parseFloat(v.textContent) || 0); hist.shift(); { const lo = Math.max(0, Math.min(...hist) - 3); sp.textContent = spark(hist.map(x => x - lo), Math.max(9, Math.max(...hist) - lo)); } } }; new MutationObserver(go).observe(v, { childList: true }); go(); }
new MutationObserver(() => qa(".top-n b").forEach(run)).observe(q("#top-r"), { childList: true, subtree: true });


// ---- what is downloading: one line above the dock, and big numbers on the Downloads page
const lineNow = Object.assign(document.createElement("button"), { id: "lv-now", title: "Open Downloads" }); lineNow.innerHTML = `<span class="lv-w"></span><span class="g lv-s" aria-hidden="true"></span><i></i><b></b>`; q("#dock").before(lineNow); lineNow.onclick = () => runTool("Downloads");
const area = Object.assign(document.createElement("div"), { id: "lv-dl" }); q("#dl-list").before(area);
area.innerHTML = `<div class="three"><fieldset><legend class="g">SPEED NOW</legend><div><big class="g"></big> <span class="d">MB/s</span></div><div class="g lv-wide" aria-hidden="true"></div></fieldset><fieldset><legend class="y">TIME LEFT</legend><div><big class="y"></big></div><div class="d" data-n></div></fieldset><fieldset><legend class="p">ARRIVED</legend><div><big class="p"></big> <span class="d">MB</span></div><div class="d" data-of></div></fieldset></div><div class="full"><i></i><b class="g"></b></div>`;
const flow = Array(44).fill(0), bigs = qa("big", area); let rate = 0, at = 0, frame = 0, next = 0, asking = false;
const clock = s => s == null ? "—" : s >= 3600 ? `${Math.floor(s / 3600)}h ${Math.floor(s % 3600 / 60)}m` : `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, 0)}`;
async function beat() {  // a reading a second while something downloads, one every four when nothing does; none when hidden or Normal
  clearTimeout(next); if (!on() || P.style === 'Matrix' || document.hidden || asking || !window.pywebview?.api) return;
  let live = null; asking = true; try { live = await call("dl_live"); } catch { /* the next reading tries again */ } finally { asking = false; }
  if (!on() || P.style === 'Matrix' || document.hidden) return;
  const busyNow = !!live?.length; next = setTimeout(beat, busyNow ? 1000 : 4000);
  lineNow.classList.toggle("on", busyNow); area.classList.toggle("on", busyNow);
  if (!busyNow) { rate = at = 0; flow.fill(0); clearTimeout(frame); return; }
  const known = live.every(j => j.size && j.pct != null), size = known ? live.reduce((n, j) => n + j.size, 0) : 0, got = live.reduce((n, j) => n + (j.size || 0) * (j.pct ?? 0) / 100, 0);
  const to = live.reduce((n, j) => n + (j.speed || 0), 0) / 1e6, end = known ? got / size * 100 : 0, r0 = rate, a0 = at > end ? end : at, t0 = performance.now(), left = live.some(j => j.eta == null) ? null : Math.max(...live.map(j => j.eta));
  flow.push(to); flow.shift(); const top = Math.max(...flow, .1) * 1.05; q(".lv-s").textContent = spark(flow.slice(-14), top); q(".lv-wide").textContent = spark(flow, top);
  q("[data-n]", area).textContent = `${live.length} running`; q("[data-of]", area).textContent = known ? `of ${(size / 1e6).toFixed(0)} MB` : "size not known yet"; bigs[1].textContent = clock(left);
  clearTimeout(frame); const seen = q(".app").dataset.view === "downloads" ? area : lineNow;
  const step = now => { const k = moving() ? Math.min(1, (now - t0) / 380) : 1; rate = r0 + (to - r0) * k; at = a0 + (end - a0) * k; bigs[0].textContent = rate.toFixed(1); bigs[2].textContent = (got / 1e6).toFixed(0);
    q(".lv-w").textContent = `Downloading ${live.length} · ${rate.toFixed(rate < 10 ? 1 : 0)} MB/s`; q("i", seen).style.setProperty("--at", at.toFixed(2) + "%"); q("b", seen).textContent = known ? Math.floor(at) + "%" : ""; if (k < 1) frame = setTimeout(step, 95, performance.now() + 95); }; step(t0 + 95);
}
document.addEventListener("visibilitychange", beat);
new MutationObserver(() => { if (on() && !lineNow.classList.contains("on")) beat(); }).observe(q("#dl-list"), { childList: true });  // a new download shows at once

// ---- Home: the thick bar fills while a mode turns on or off, and ends when it really has
q("#h").insertAdjacentHTML("beforeend", `<div id="lv-boot" role="status"><i></i><span></span></div>`);
document.addEventListener("click", e => { const g = e.target.closest("#h-alt .go"); if (!g || !moving()) return;
  const box = q("#lv-boot"), fill = q("i", box), say = q("span", box), was = S?.armed || "", name = q("#h .tx2 h2")?.textContent.trim() || "", start = performance.now();
  box.style.top = g.offsetTop - 6 + "px"; box.classList.add("on"); say.textContent = was ? "Putting your settings back" : `Turning ${name} on`;
  const wait = () => { const t = performance.now() - start, done = (S?.armed || "") !== was, k = done ? 100 : 92 * (1 - Math.exp(-t / 900)); fill.style.setProperty("--at", k + "%");
    if (done) { say.textContent = S.armed ? `${S.armed} is on` : "Your settings are back"; return setTimeout(() => { box.classList.remove("on"); type(q("#h .tx2 h2")); }, 600); }
    if (t > 15000) return box.classList.remove("on"); setTimeout(wait, 90); }; wait(); }, true);

if (typeof Productivity !== 'undefined') Productivity.mountSchedule();
addEventListener("pywebviewready", apply); apply(); if (shellAt === "settings") shellDraw();
return { P, apply, enter, chooseLight, next() { const all = Object.values(COLOURS); paint(all[(all.indexOf(Look.colour().toLowerCase()) + 1) % all.length]); }, on };
})();
