/* Home: one mode at a time with its neighbours at the sides, and the quick controls under it.
   Drawn on a 1200-wide board and scaled to the window, so it looks the same on a laptop and on a 4K screen. */
const Top = (() => {  // the space beside the clock: what's playing on the left, internet and disk on the right
  const box = $("#top-l"), np = $("#np"), view = $("#v-overview"), note = $("#h-note"), app = $(".app"), img = $("img", np), keys = $(".np-b", np);
  let timer = 0, rev = 0, actions = 0, track = "", controls = "";
  const say = (e, v) => { if (e.textContent !== v) e.textContent = v; };
  const seen = () => !document.hidden && window.Look?.L.top && app.dataset.view === "overview";
  function place() {  // nothing playing: Home's one line takes the spot. True when that line needs room under the cards.
    const up = np.hidden && window.Look?.L.top && box.clientWidth > 400;
    if (note.parentNode !== (up ? box : view)) (up ? box : view).append(note);
    if (!timer && seen() && window.pywebview?.api) read();  // back on Home, or just switched on
    return !up && note.childElementCount > 0;
  }
  function numbers() {
    if (NET_RATE) { say($(".t-down b"), rate(NET_RATE[0])); say($(".t-up b"), rate(NET_RATE[1])); }
    const d = NOW?.disk, disk = $(".t-disk");
    if (disk.hidden !== !d) disk.hidden = !d;
    if (d) { say($(".t-disk span"), d.root); say($(".t-disk b"), `${d.free >= 1024 ** 3 ? Math.floor(d.free / 1024 ** 3) + " GB" : fmtB(d.free)} free`); }
  }
  async function read() {
    // Focus, layout and visibility can request the same WinRT session together.
    if (seen() && (timer === -1 || actions)) return;
    clearTimeout(timer); timer = 0; if (!seen()) { ++rev; return; }
    timer = -1; const mine = ++rev; let m; try { m = await api.playback(); } catch { m = null; }
    if (mine !== rev) return;
    if (!seen()) { timer = 0; return; }
    const on = !!m?.available, visibilityChanged = np.hidden === on;
    if (visibilityChanged) np.hidden = !on;
    if (on) {
      say($("b", np), m.title); say($("small", np), m.artist || "");
      const title = [m.title, m.artist].filter(Boolean).join(" · ");
      if (np.title !== title) np.title = title;
      // Only the visible actions affect the buttons. A new track can reuse them.
      const middle = m.playing ? "pause" : "play";
      const state = [middle, m.actions.includes("previous"), m.actions.includes(middle), m.actions.includes("next")].join("/");
      if (state !== controls) {
        const had = keys.contains(document.activeElement) ? document.activeElement.dataset.play : "";
        setVal(keys, [["previous", "prev", "Previous"], m.playing ? ["pause", "pause", "Pause"] : ["play", "play", "Play"], ["next", "skip", "Next"]].map(([k, i, n]) => `<button data-play="${k}" aria-label="${n}" ${m.actions.includes(k) ? "" : "disabled"}>${icon(i)}</button>`).join(""));
        if (had) (keys.querySelector(`[data-play="${had}"]`) || (had === "pause" || had === "play" ? keys.querySelector('[data-play="play"],[data-play="pause"]') : null))?.focus({ preventScroll: true });
        controls = state;
      }
      if (keys.dataset.source !== m.source) keys.dataset.source = m.source;
      const now = JSON.stringify([m.source, m.title, m.artist]);
      if (now !== track) { track = now; img.hidden = true; api.playback_art(m.source).then(u => { if (u && track === now) { img.src = u; img.hidden = false; } }).catch(() => {}); }
    } else if (track) { track = ""; img.hidden = true; img.removeAttribute("src"); }
    if (visibilityChanged) Home.layout();
    timer = seen() ? setTimeout(read, on ? 4000 : 10000) : 0;
  }
  keys.addEventListener("click", e => {
    const b = e.target.closest("button"); if (!b) return;
    busy(b, async () => {
      ++actions; ++rev; clearTimeout(timer); timer = 0;
      try { await call("playback", b.dataset.play, keys.dataset.source); } catch { /* call() has said what went wrong */ }
      --actions;
      if (!actions && seen()) timer = setTimeout(read, 350);
    });
  });
  img.onerror = () => { img.hidden = true; };
  $("#top-r").addEventListener("click", e => { const b = e.target.closest("[data-top]"); if (b) runTool(b.dataset.top); });
  addEventListener("focus", read); document.addEventListener("visibilitychange", read);
  return { place, numbers, read };
})();
const Home = (() => {
  // one short line each; a mode without one here uses its own description
  const SHORT = { Gaming: "Turns on when a game starts, off when it closes", Baseline: "Measures your frame rate and changes nothing", Code: "Your tools stay fast, the rest stays quiet",
    "Motion design": "After Effects and Cinema 4D come first", Animation: "Blender, Maya and Harmony come first", "3D & Rendering": "Renders run without interruptions", "Video editing": "Your editor gets the PC to itself",
    Streaming: "A steady picture while you go live", Music: "Your studio software first, no interruptions", Focus: "Nothing interrupts you", "Battery Saver": "Lasts longer away from the plug",
    Meetings: "Calls first, notifications off", "Local AI": "Makes room for AI models", Presenting: "Your slides first, notifications off", "Photo Editing": "Your photo editor comes first" };
  const app = $(".app"), board = $("#h"), stage = $("#h-stage"), alt = $("#h-alt"), ctl = $("#h-ctl");
  let cur = "", uses = {}, picking = false, half = 600, wheelAt = 0, downX = null, dragged = false, turning = 0;
  const list = () => { const L = window.Look?.L, m = Dashboard.order(S?.modes || []); return L?.used ? m.slice().sort((a, b) => (uses[b.name] || 0) - (uses[a.name] || 0)) : m; };
  const line = m => m.name === S.armed
    ? S.live && S.since ? `On for ${ago(S.since)}. Everything goes back when you stop` : m.auto && S.running ? "Ready. It turns on when a game starts" : !S.running ? "Lanes is stopped, so this mode is waiting" : "Turning on…"
    : SHORT[m.name] || m.desc || "Your own mode";
  const ago = t => { const s = Math.max(0, Math.floor(Date.now() / 1000 - t)), h = Math.floor(s / 3600), p = n => String(n).padStart(2, "0"); return h ? `${h}:${p(Math.floor(s % 3600 / 60))}:${p(s % 60)}` : `${Math.floor(s / 60)}:${p(s % 60)}`; };
  const word = m => m.name === S.armed ? "Turn off" : S.armed ? "Switch to this" : "Turn on";
  const isOn = m => m.name === S.armed && (S.live || !m.auto);
  const say = (el, v) => { if (el.textContent !== v) el.textContent = v; };

  function render() {
    if (!S?.modes) return;
    const modes = list(), sig = JSON.stringify(modes.map(m => [m.name, m.icon]));
    if (!modes.some(m => m.name === cur)) cur = S.armed || modes[0]?.name || "";
    if (render.armed !== undefined && render.armed !== S.armed && S.armed) cur = S.armed;  // a hotkey or a game turned one on
    if (render.live === false && S.live) window.Look?.arrive();
    else if (render.armed !== S.armed) window.Look?.restartRoad();
    render.armed = S.armed; render.live = S.live;
    if (stage.dataset.sig !== sig) {
      draw.key = null;
      stage.dataset.sig = sig;
      stage.innerHTML = modes.map(m => `<div class="ht" data-name="${esc(m.name)}"><div class="fill"></div><canvas></canvas><div class="tx">${icon(m.icon)}<h2${m.name.length > 15 ? ' class="long"' : ""}>${esc(m.name)}</h2><p></p><button class="go"></button></div></div>`).join("");
      alt.innerHTML = `<canvas id="h-road" aria-hidden="true"></canvas><div class="tx2"><div id="ws-status"></div><h2></h2><p></p><button class="go"></button><button class="ws-detail"></button><button class="more">Browse modes</button></div><div class="li">${modes.map(m => `<button class="row-tile" data-name="${esc(m.name)}">${icon(m.icon)}<span>${esc(m.name)}</span></button>`).join("")}<button class="ws-all">All modes ${icon("chev")}</button></div>`;
    }
    draw();
    if (alt.lastChild && !alt.lastChild.onscroll) alt.lastChild.onscroll = more;
  }
  function draw() {
    const modes = list(), n = modes.length, at = modes.findIndex(m => m.name === cur), m0 = modes[at];
    if (!m0) return;
    // Elapsed time changes every second, independently of card layout and mode state.
    const timed = S.live && S.since ? modes.findIndex(m => m.name === S.armed) : -1;
    // Workspace keeps the selected tile pinned while keyboard focus is in the row.
    const onRow = alt.lastChild?.contains(document.activeElement);
    const key = JSON.stringify([cur, half, !!turning, app.className, S.armed, S.live, S.running,
      timed, timed >= 0 && onRow, window.Look?.L.used,
      modes.map((m, i) => [m.name, m.auto, i === timed ? null : line(m), isOn(m)])]);
    if (draw.key === key) {
      if (timed >= 0) {
        const text = line(modes[timed]);
        say($("p", stage.children[timed]), text);
        if (timed === at) say($("p", alt), text);
      }
      return;
    }
    draw.key = key;
    const onCard = stage.contains(document.activeElement);
    modes.forEach((m, i) => {
      const t = stage.children[i]; let d = ((i - at) % n + n) % n; if (d > n / 2) d -= n;
      const a = Math.abs(d), inner = a * 600 - 269, outer = Math.min(a * 600 + 269, half), seen = !a || outer - inner > 60;
      t.style.transform = `translateX(${d * 600}px) scale(${a ? .84 : 1})`;
      t.style.opacity = !seen ? 0 : a ? .62 : 1; t.inert = !seen;
      t.style.setProperty("--shift", a && seen ? `${Math.sign(d) * ((inner + outer) / 2 - a * 600) / .84}px` : "0px");
      t.style.setProperty("--room", a && seen ? `${(outer - inner) / .84 / .72 - 24}px` : "560px");
      t.classList.toggle("c", !a); t.classList.toggle("on", isOn(m)); t.classList.toggle("wait", m.name === S.armed && !isOn(m));
      say($("p", t), line(m)); const b = $(".go", t), w = word(m); say(b, w); b.setAttribute("aria-label", `${w}: ${m.name}`); b.tabIndex = a ? -1 : 0; b.disabled = !a && !!turning;
      const s = alt.lastChild.children[i]; s.classList.toggle("s", !a); s.classList.toggle("o", isOn(m)); s.setAttribute("aria-current", !a);
    });
    if (onCard && !$(".ht.c .go", stage).matches(":focus")) $(".ht.c .go", stage).focus({ preventScroll: true });
    if (onRow && !$(".s", alt.lastChild)?.matches(":focus")) $(".s", alt.lastChild)?.focus({ preventScroll: true });
    window.Workspace?.mode(m0, modes);
    const w0 = word(m0);
    say($("h2", alt), m0.name); say($("p", alt), line(m0)); say($(".go", alt), w0); $(".go", alt).setAttribute("aria-label", `${w0}: ${m0.name}`); $(".go", alt).disabled = !!turning; alt.classList.toggle("on", isOn(m0));
    if (draw.seen !== cur + app.className) { draw.seen = cur + app.className;
      const centre = how => { const s = $(".s", alt), box = alt.lastChild; if (s && s.offsetParent) box.scrollTo({ left: s.offsetLeft - box.clientWidth / 2 + s.offsetWidth / 2, top: s.offsetTop - box.clientHeight / 2 + s.offsetHeight / 2, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : how }); more(); };
      centre(draw.ready ? "smooth" : "instant"); draw.ready = true; clearTimeout(draw.t); draw.t = setTimeout(centre, 420, "smooth"); }  // once more when the sizes have settled
  }
  function layout() {
    if (app.dataset.view !== "overview" || !board.parentElement.clientWidth) return;
    window.Workspace?.place();
    const L = window.Look.L, box = board.parentElement, side = app.classList.contains("look-on") ? 414 : 0, W = box.clientWidth, H = box.clientHeight - (Top.place() ? 34 : 0);  // the line under the cards has its own room
    const tall = L.ctl ? 516 : 372, fit = Math.min(W / 1200, (H - 26) / tall, 1.7) * { Compact: .84, Normal: 1, Large: 1.12 }[L.size];
    const k = Math.max(.6, Math.min(fit, (H - 14) / tall)), wide = Math.min(1200, (W - side) / k);  // beside the look panel the board gets narrower, not smaller
    half = (W - side) / 2 / k;
    board.style.width = wide + "px"; board.style.height = tall + "px"; board.style.transform = `translate(${(W - side - wide * k) / 2}px, ${Math.max(6, (H - tall * k) / 2)}px) scale(${k})`;
    render();
  }
  function pick(on) {  // the big card, one mode at a time, opened from the row and closed once a mode is on
    if (picking === on) return;
    picking = on; window.Look.apply();
    if (tab === "overview" && !$("dialog[open], .modal-bg, .pop")) (on ? $(".ht.c .go", stage) : $(".more", alt))?.focus({ preventScroll: true, focusVisible: false });
  }
  const more = () => { const b = alt.lastChild; if (!b) return; b.classList.toggle("more-l", b.scrollLeft > 4); b.classList.toggle("more-r", b.scrollLeft + b.clientWidth < b.scrollWidth - 4); };
  const go = d => { const m = list(), n = m.length; if (n) { cur = m[((m.findIndex(x => x.name === cur) + d) % n + n) % n].name; draw(); window.Look.restartRoad(); } };
  async function turn() {
    if (turning) return;
    turning = 1; const want = S.armed === cur ? null : cur;
    try {
      S.armed = await call("activate", want); S.live = false; S.since = null; S.status = S.armed ? "waiting" : "off"; if (S.armed) S.running = true;
      uses[want] = (uses[want] || 0) + (want ? 1 : 0); window.Look.arrive(); if (picking && S.armed) setTimeout(() => { if (picking && tab === "overview" && !app.matches(".tools-on, .look-on")) pick(false); }, 1700);
    } catch { /* call() has said what went wrong */ } finally { turning = 0; renderTiles(); render(); renderNow(); }
  }

  // ---------- quick controls ----------
  const WIFI = icon("net"), BT = `<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M7 7l10 10-5 5V2l5 5L7 17"/></svg>`;
  ctl.innerHTML = [["dash-wifi", WIFI, "Wi-Fi"], ["dash-bluetooth", BT, "Bluetooth"]].map(([id, i, n]) => `<button id="${id}" aria-haspopup="dialog" aria-controls="quick">${i}<span><b>${n}</b><small>Checking…</small></span></button>`).join("")
    + `<button id="h-dnd" aria-pressed="false">${icon("target")}<span><b>Do Not Disturb</b><small>Checking…</small></span></button>`
    + [["sound", "Sound"], ["vib", "Vibrance"]].map(([id, n]) => `<div class="hs"><span><button id="${id === "sound" ? "dash-audio" : "h-vib-open"}" ${id === "sound" ? 'aria-haspopup="dialog" aria-controls="quick"' : ""}>${n}</button><small></small></span><input type="range" id="h-${id}" min="${id === "vib" ? 50 : 0}" max="100" aria-label="${n}" disabled></div>`).join("");
  const put = (id, v, text) => {
    const e = $("#h-" + id), min = +e.min;
    if (+e.value !== v) e.value = v;
    // During a drag the native thumb has moved but its painted fill may not have.
    const fill = String((e.value - min) / (100 - min));
    if (e.style.getPropertyValue("--v") !== fill) e.style.setProperty("--v", fill);
    say(e.parentNode.querySelector("small"), text);
  };
  const vibText = v => v <= 50 ? "Normal" : `${v}%`;
  let busyUntil = 0, controlsRevision = 0, controlRetry = 0;
  const controlsVisible = () => !!api && !document.hidden && tab === "overview" &&
    !$("#sheet")?.inert && !app.classList.contains("no-ctl") && !$("#quick")?.open;
  async function readControls() {
    clearTimeout(controlRetry);
    controlRetry = 0;
    if (!controlsVisible()) return;
    const remaining = busyUntil - performance.now();
    if (remaining > 0) {
      controlRetry = setTimeout(readControls, Math.ceil(remaining));
      return;
    }
    const mine = ++controlsRevision;
    let c; try { c = (await api.home_controls()) || {}; } catch { c = {}; }
    if (mine !== controlsRevision || !controlsVisible() || performance.now() < busyUntil) return;
    const d = $("#h-dnd"), enabled = !!c.dnd?.enabled;
    if (d.disabled !== !c.dnd?.supported) d.disabled = !c.dnd?.supported;
    d.classList.toggle("y", enabled);
    if (d.getAttribute("aria-pressed") !== String(enabled)) d.setAttribute("aria-pressed", enabled);
    say($("small", d), !c.dnd?.supported ? "Not available" : enabled ? "On" : "Off");
    const sound = $("#h-sound"), vib = $("#h-vib"), v = c.vib;
    if (sound.disabled !== (c.volume == null)) sound.disabled = c.volume == null;
    put("sound", c.volume ?? 0, c.volume == null ? "No sound device" : c.mute ? "Muted" : `${c.volume}%`);
    if (vib.disabled !== (v == null)) vib.disabled = v == null;
    if (vib.parentNode.hidden !== (v === null)) vib.parentNode.hidden = v === null;
    ctl.classList.toggle("one", v === null);
    put("vib", v ?? 50, v == null ? "" : vibText(v));
  }
  const send = (id, fn) => { const e = $("#h-" + id); let t = 0;
    e.addEventListener("input", () => { ++controlsRevision; busyUntil = performance.now() + 2500; put(id, +e.value, id === "vib" ? vibText(+e.value) : `${e.value}%`); clearTimeout(t); t = setTimeout(async () => { try { await call(fn, +e.value); } catch { busyUntil = 0; readControls(); } }, 180); }); };
  send("sound", "home_volume"); send("vib", "home_vibrance");
  $("#h-vib-open").onclick = () => shellGo("vibrance");
  $("#h-dnd").onclick = e => busy(e.currentTarget, async () => { const on = e.currentTarget?.getAttribute("aria-pressed") !== "true"; try { await call("native_dnd", on); } catch { /* said */ } busyUntil = 0; readControls(); });

  // ---------- moving between modes ----------
  stage.addEventListener("click", e => { const t = e.target.closest(".ht"); if (!t || dragged) return; if (e.target.closest(".go") && t.dataset.name === cur) turn(); else if (t.dataset.name !== cur) { cur = t.dataset.name; draw(); window.Look.restartRoad(); } });
  alt.addEventListener("click", e => { const b = e.target.closest("button"); if (!b) return; if (b.matches(".ws-detail,.ws-all")) return window.Workspace?.panel(b.matches(".ws-all"), list(), cur);
    if (b.dataset.name) { cur = b.dataset.name; draw(); } else if (b.classList.contains("more")) pick(true); else if (b.matches(".go")) turn(); });
  $("#h-done").onclick = () => pick(false);
  stage.addEventListener("pointerdown", e => { downX = e.clientX; dragged = false; });
  addEventListener("pointerup", e => { if (downX !== null && Math.abs(e.clientX - downX) > 40) { dragged = true; go(e.clientX < downX ? 1 : -1); } downX = null; });
  for (const el of [stage, alt]) el.addEventListener("wheel", e => { if (el === alt && app.classList.contains("names")) return; e.preventDefault(); const d = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY; if (Math.abs(d) < 8 || performance.now() < wheelAt) return; wheelAt = performance.now() + 170; go(d > 0 ? 1 : -1); }, { passive: false });
  document.addEventListener("keydown", e => {
    if (tab !== "overview" || e.ctrlKey || e.altKey || e.metaKey || e.target.matches?.("input, textarea, select") || $("dialog[open], .modal-bg, .pop") || app.matches(".tools-on, .look-on")) return;
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
    if (step) { e.preventDefault(); return go(step); }
    if (/^[a-z0-9]$/i.test(e.key)) {  // a letter jumps to the next mode that starts with it
      const m = list(), at = m.findIndex(x => x.name === cur), hit = [...m.slice(at + 1), ...m.slice(0, at + 1)].find(x => x.name.toLowerCase().startsWith(e.key.toLowerCase()));
      if (hit) { cur = hit.name; draw(); }
    }
  });

  // ---------- lights in the lanes: slow and pale at rest, bright and fast while a mode is on ----------
  let seed = 91; const rnd = () => (seed = seed * 16807 % 2147483647) / 2147483647;
  const cars = Array.from({ length: 46 }, (_, i) => ({ l: i % 23, p: rnd(), v: .05 + rnd() * .07, n: .22 + rnd() * .34, w: rnd() }));
  let speed = .35, glow = 0;
  function paint(dt) {
    const wide = !app.classList.contains("names") && app.classList.contains("row"), t = wide ? alt : $(".ht.c", stage), cv = wide ? $("#h-road") : t && $("canvas", t);
    if (wide && !app.classList.contains("look-on") && !app.classList.contains("classic-home") && window.Workspace) return Workspace.paint(dt);
    if (wide && cv) cv.style.width = 2 * half + "px";
    const W = cv?.offsetWidth, H = cv?.offsetHeight;
    if (!W) return;
    if (window.Look.mood() !== "Road lights") { cv.width = 1; return; }
    const r = Math.min(3, (devicePixelRatio || 1) * Math.max(1, cv.getBoundingClientRect().width / W)), w = Math.round(W * r), h = Math.round(H * r), g = cv.getContext("2d");
    if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
    g.setTransform(r, 0, 0, r, 0, 0); g.clearRect(0, 0, W, H); g.lineCap = "round";
    const live = t.classList.contains("on"), load = Math.max(S?.kpi?.cpu || 0, S?.kpi?.gpu?.load || 0) / 100;  // the harder the PC works, the faster they drive
    if (dt) { speed += ((live ? 2.2 + load * 1.6 : .35 + load * .5) - speed) * Math.min(1, dt * 1.6); glow += ((live ? 1 : 0) - glow) * Math.min(1, dt * 2.5); } else glow = live ? 1 : 0;
    const c = window.Look.rgb(window.Look.colour()), dark = document.documentElement.dataset.theme === "dark";
    const col = glow > .5 && !wide ? (window.Look.darkInk(c) ? "20,22,27" : "255,255,255") : (dark ? c.map(v => Math.round(v + (255 - v) * .4)) : c).join(",");
    for (const q of cars) {  // every light keeps to its own lane
      q.p = (q.p + dt * q.v * speed) % 1.6;
      const at = p => [-80 + p * (W + 160), H * 1.42 - q.l * H * .062 - p * H * (wide ? 1.1 : .72)], s = Math.max(0, q.p - q.n * (.7 + glow * .6));
      if (s >= 1) continue;
      const A = at(s), B = at(Math.min(1, q.p)), e = g.createLinearGradient(...A, ...at(q.p));
      e.addColorStop(0, `rgba(${col},0)`); e.addColorStop(1, `rgba(${col},${glow > .5 ? .2 + .6 * q.w : .08 + .26 * q.w})`);
      g.strokeStyle = e; g.lineWidth = 1.2 + q.w * 2.2; g.beginPath(); g.moveTo(...A); g.lineTo(...B); g.stroke();
    }
    g.globalCompositeOperation = "destination-out"; g.save(); g.translate(W / 2, H * .52); g.scale(1, .62);  // the words keep a clear space
    if (wide) {  // here they drive behind the title, and fade out before the words and the tiles
      g.restore(); const x = g.createLinearGradient(W * .3, 0, W * .68, 0), y = g.createLinearGradient(0, 0, 0, H), z = g.createLinearGradient(W * .9, 0, W, 0);
      x.addColorStop(0, "#000"); x.addColorStop(1, "transparent"); y.addColorStop(0, "#000"); y.addColorStop(.3, "transparent"); y.addColorStop(.62, "transparent"); y.addColorStop(1, "#000"); z.addColorStop(0, "transparent"); z.addColorStop(1, "#000");
      for (const s of [x, y, z]) { g.fillStyle = s; g.fillRect(0, 0, W, H); }
      g.globalCompositeOperation = "source-over"; return;
    }
    const m = g.createRadialGradient(0, 0, W * .2, 0, 0, W * .44); m.addColorStop(0, "rgba(0,0,0,.94)"); m.addColorStop(1, "rgba(0,0,0,0)");
    g.fillStyle = m; g.fillRect(-W, -W, 2 * W, 2 * W); g.restore(); g.globalCompositeOperation = "source-over";
  }
  const ledges = () => [...(app.classList.contains("row") ? (alt.lastChild?.children || []) : app.classList.contains("names") ? [] : $$(".ht.c", stage)), ...(app.classList.contains("no-ctl") ? [] : ctl.children)];
  let ctlTimer = 0;
  function syncControls() {
    if (!controlsVisible()) {
      ++controlsRevision;
      clearTimeout(controlRetry); controlRetry = 0;
      clearInterval(ctlTimer); ctlTimer = 0;
      return;
    }
    if (ctlTimer) return;
    ctlTimer = setInterval(readControls, 10000);
    readControls();
  }
  addEventListener("focus", readControls);
  document.addEventListener("visibilitychange", syncControls);
  addEventListener("pywebviewready", async () => { syncControls(); try { uses = await api.mode_uses(); render(); } catch { /* the usual order */ } });
  return { selectMode(name) { if(list().some(m=>m.name===name)){ cur=name; draw(); window.Look.restartRoad(); } }, render, layout, paint, ledges, readControls, syncControls, go, turn, pick, get picking() { return picking; }, set picking(v) { picking = v; }, get current() { return cur; } };
})();
window.Home = Home;
