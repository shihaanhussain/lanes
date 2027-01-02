/* Look and feel: the light, the colour, the mood, the finish and the backdrop, and what the home screen shows.
   One colour (--a) tints everything. The backdrop is drawn once; one mood moves at a time, on the home screen only.
   Nothing moves in a game, behind another window, with the setting off or with Windows' reduced motion.
   The choices are kept in this page's own storage on this PC. A picture never leaves it. */
const Look = (() => {
  const THEMES = { Lanes: "#2f55d8", Bronze: "#8d5a2a", Ember: "#b8431f", Veil: "#55701f", Aurora: "#0c7564", Haze: "#6a55b0", Glacier: "#1c6a96", Bloom: "#b03a6c", Mono: "#3d4048", Gilded: "#7f6210" };
  const MOODS = ["Road lights", "Live weather", "Snow", "Christmas", "Storm", "Cosy", "Cinema night", "Autumn", "Off"];
  const BACKS = ["Plain", "Colour", "Night sky", "Northern lights", "Paper hills"];
  const L = { theme: "Lanes", own: "", finish: "Frost", mood: "Road lights", back: "Plain", move: true, days: false,
    layout: "One row", size: "Normal", used: false, read: true, clock: true, ctl: true, dock: true, top: true, dnames: true, pins: null };
  const reduced = matchMedia("(prefers-reduced-motion: reduce)"), root = document.documentElement, app = $(".app"), panel = $("#look");
  let photo = null, weather = null, bits = null, cap = 0, flash = 0, nextFlash = 5, bulbs = 0, raf = 0, last = 0, arrived = 0;
  try {
    if (!localStorage.getItem("lanes-ui-look") && JSON.parse(localStorage.getItem("lanes-style"))?.style === "Matrix") L.own = "#181818";
    Object.assign(L, JSON.parse(localStorage.getItem("lanes-ui-look")) || {}); } catch { /* first run, or storage is off */ }

  const save = () => { try { localStorage.setItem("lanes-ui-look", JSON.stringify(L)); } catch { toast("This look will last until Lanes closes."); } };
  const light = () => localStorage.getItem("lanes-theme") || "auto";
  const colour = () => /^#[0-9a-f]{6}$/i.test(L.own) ? L.own : THEMES[L.theme] || THEMES.Lanes;
  const rgb = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));
  const lum = c => { const v = c.map(x => (x /= 255) <= .03928 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4); return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]; };
  const ratio = (a, b) => (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
  const darkInk = c => ratio(lum(c), lum([20, 22, 27])) > ratio(lum(c), 1);  // dark or white words, whichever reads better on it
  const css = c => `rgb(${c.map(Math.round).join(" ")})`;
  function readable(c, on) {  // the colour itself where it reads on the page, or the nearest shade that does
    const to = lum(on) > .4 ? 0 : 255;
    for (let k = 0; k <= 1; k += .05) { const m = c.map(v => v + (to - v) * k); if (ratio(lum(m), lum(on)) >= 4.8) return m; }
    return [to, to, to];
  }
  const isDark = () => {
    if (L.manualBackdrop === L.back && ["light", "dark"].includes(light())) {
      const scheduled = typeof Productivity !== "undefined" && Productivity.schedule();
      return (scheduled || light()) === "dark";
    }
    if (L.back === "Yours" && photo) return !!photo.dark;
    const scheduled = typeof Productivity !== "undefined" && Productivity.schedule();
    if (scheduled) return scheduled === "dark";
    const t = light();
    return t === "dark" || t === "black" || (t === "auto" && matchMedia("(prefers-color-scheme: dark)").matches)
      || L.back === "Night sky" || L.back === "Northern lights";
  };
  function mood() {
    const d = new Date(), m = d.getMonth(), n = d.getDate();
    if (L.days && m === 11 && n >= 20) return "Christmas";
    if (L.days && m === 9 && n === 31) return "Storm";
    return L.mood !== "Live weather" ? L.mood : { rain: "Rain", snow: "Snow", storm: "Storm", cloud: "Clouds", clear: "Sun" }[weather?.kind] || "Off";
  }

  function apply() {
    const a = colour(), c = rgb(a), dark = isDark(), ink = darkInk(c), black = (typeof Productivity === 'undefined' || !Productivity.schedule()) && light() === "black" && dark;
    root.dataset.theme = dark ? "dark" : "light";
    root.toggleAttribute("data-black", black);
    const toggle = $("#header-theme");
    if (toggle) {
      toggle.setAttribute("aria-checked", String(dark));
      toggle.title = dark ? "Switch to light mode" : "Switch to dark mode";
    }
    root.style.setProperty("--a", a);
    root.style.setProperty("--accent", css(readable(c, dark ? [56, 59, 68] : [224, 227, 234])));
    root.style.setProperty("--on-a", ink ? "#14161b" : "#fff");
    root.style.setProperty("--fill-2", `color-mix(in oklab, ${a} 86%, ${ink ? "#fff" : "#000"})`);
    root.style.setProperty("--go-ink", ink ? "#fff" : css(readable(c, [255, 255, 255])));
    for (const f of ["Frost", "Crystal", "Basalt"]) app.classList.toggle(f.toLowerCase(), f === L.finish);
    for (const [k, v] of Object.entries({ pic: L.back !== "Plain", photo: L.back === "Yours", row: L.layout === "One row" && !window.Home?.picking, names: L.layout === "Just names" && !window.Home?.picking, picking: !!window.Home?.picking && L.layout !== "One at a time", "dock-shown": L.dock, "no-read": !L.read,
      "no-ctl": !L.ctl, "no-dock": !L.dock, "no-top": !L.top, "no-names": !L.dnames, clock: L.clock })) app.classList.toggle(k, v);
    document.body.classList.toggle("pulse-off", reduced.matches || !L.move);
    sync(); backdrop(c, dark); clock(); bits = null;
    window.syncHomeControls?.();
    window.Home?.layout(); window.Workspace?.readings(); play();
  }

  // ---------- the backdrop, drawn once when it changes ----------
  function sized(cv, most = 1e9) {  // most: the pixels a moving picture may use, so a 4K window costs no more than a small one
    const W = cv.offsetWidth, H = cv.offsetHeight, d = Math.min(2, devicePixelRatio || 1, Math.max(1, Math.sqrt(most / (W * H || 1)))), w = Math.round(W * d), h = Math.round(H * d);
    if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
    const g = cv.getContext("2d");
    g.setTransform(d, 0, 0, d, 0, 0); g.clearRect(0, 0, W, H);
    return [g, W, H];
  }
  function backdrop(c, dark) {
    const [g, W, H] = sized($("#back"));
    if (!W || L.back === "Plain") return;
    let seed = 5;
    const rnd = () => (seed = seed * 16807 % 2147483647) / 2147483647, k = Math.max(1, W / 1200);
    const down = (...s) => { const q = g.createLinearGradient(0, 0, 0, H); s.forEach(([o, col]) => q.addColorStop(o, col)); return q; };
    const ridge = (y, h, f, col) => { g.fillStyle = col; g.beginPath(); g.moveTo(0, H);
      for (let x = 0; x <= W + 6; x += 6) { const u = x / k; g.lineTo(x, y - h * (.5 * Math.sin(u * f) + .3 * Math.sin(u * f * 2.3 + 1) + .2 * Math.sin(u * f * 5.1 + 2))); }
      g.lineTo(W, H); g.fill(); };
    if (L.back === "Colour") for (const [x, y, s, o] of [[.12, .1, .7, .3], [.92, .3, .6, .2], [.45, 1.05, .75, .25]]) {
      const q = g.createRadialGradient(x * W, y * H, 0, x * W, y * H, s * W);
      q.addColorStop(0, `rgba(${c},${o * (dark ? 1 : .8)})`); q.addColorStop(1, `rgba(${c},0)`); g.fillStyle = q; g.fillRect(0, 0, W, H);
    }
    if (L.back === "Night sky") {
      g.fillStyle = down([0, "#070b18"], [.6, "#16213c"], [1, "#2a3150"]); g.fillRect(0, 0, W, H);
      for (let i = 0; i < 420 * k; i++) {
        const band = rnd() < .55, x = rnd() * W, y = band ? H * .75 - x * .35 * H / W * 1.6 + (rnd() + rnd() - 1) * H * .25 : rnd() * H * .8;
        g.fillStyle = `rgba(${rnd() < .2 ? "255,220,200" : "220,230,255"},${.2 + rnd() * .7})`; g.beginPath(); g.arc(x, y, .4 + rnd() * 1.1, 0, 7); g.fill();
      }
      ridge(H * .83, 70, .006, "#0b1020"); ridge(H * .93, 46, .009, "#060914");
    }
    if (L.back === "Northern lights") {
      g.fillStyle = down([0, "#04101c"], [.7, "#0b2a33"], [1, "#06151c"]); g.fillRect(0, 0, W, H);
      g.globalCompositeOperation = "lighter";
      for (let x = -40; x < W + 40; x += 5) {
        const u = x / k, y = H * .5 + 70 * Math.sin(u * .006) + 34 * Math.sin(u * .017 + 1), h = (150 + 130 * (.5 + .5 * Math.sin(u * .011 + .6)) * (.7 + .3 * Math.sin(x * .19))) * H / 750;
        const q = g.createLinearGradient(0, y - h, 0, y + 24);
        q.addColorStop(0, "rgba(90,70,200,0)"); q.addColorStop(.45, "rgba(50,150,150,.13)"); q.addColorStop(.9, "rgba(70,230,150,.24)"); q.addColorStop(1, "rgba(70,230,150,0)");
        g.fillStyle = q; g.fillRect(x, y - h, 9, h + 24);
      }
      g.globalCompositeOperation = "source-over"; ridge(H * .8, 60, .005, "#041016");
    }
    if (!dark && (L.back === "Night sky" || L.back === "Northern lights")) {
      g.fillStyle = "#ffffffb8"; g.fillRect(0, 0, W, H);
    }
    if (L.back === "Paper hills") {
      const mix = n => `color-mix(in oklab, ${colour()} ${n}%, ${dark ? "#0c0d11" : "#fbfaf8"})`;
      g.fillStyle = mix(8); g.fillRect(0, 0, W, H);
      for (const [y, h, f, n] of [[.42, 70, .004, 16], [.56, 60, .006, 26], [.7, 54, .005, 38], [.84, 40, .008, 54]]) { g.shadowColor = "#0002"; g.shadowBlur = 18; g.shadowOffsetY = -3; ridge(H * y, h, f, mix(n)); }
      g.shadowColor = "transparent";
    }
    if (L.back === "Yours" && photo) {
      const s = Math.max(W / photo.im.width, H / photo.im.height), w = photo.im.width * s, h = photo.im.height * s;
      g.drawImage(photo.im, (W - w) / 2, (H - h) / 2, w, h); g.fillStyle = dark === photo.dark ? (dark ? "#0000004d" : "#ffffff59") : (dark ? "#000000b8" : "#ffffffb8"); g.fillRect(0, 0, W, H);
    }
  }
  function usePhoto(url) {  // its own brightness decides between light and dark words
    return new Promise(done => {
      const im = new Image();
      im.onerror = () => done(false);
      im.onload = () => {
        const c = Object.assign(document.createElement("canvas"), { width: 16, height: 16 }), g = c.getContext("2d");
        g.drawImage(im, 0, 0, 16, 16);
        const d = g.getImageData(0, 0, 16, 16).data; let s = 0;
        for (let i = 0; i < d.length; i += 4) s += d[i] * .3 + d[i + 1] * .59 + d[i + 2] * .11;
        photo = { im, dark: s / 256 < 140 }; done(true);
      };
      im.src = url;
    });
  }
  async function pickPhoto(file) {
    const url = URL.createObjectURL(file), ok = await usePhoto(url);
    URL.revokeObjectURL(url);
    if (!ok) return toast("Lanes couldn't open that picture. Try a JPG or PNG.");
    const { im } = photo;
    delete L.manualBackdrop; L.back = "Yours"; apply(); save();
    for (const most of [2560, 1920, 1280]) {  // kept as large as this page's storage allows
      const s = Math.min(1, most / Math.max(im.width, im.height)), c = Object.assign(document.createElement("canvas"), { width: Math.round(im.width * s), height: Math.round(im.height * s) });
      c.getContext("2d").drawImage(im, 0, 0, c.width, c.height);
      try { localStorage.setItem("lanes-ui-photo", c.toDataURL("image/jpeg", .86)); return; } catch { /* too big: try smaller */ }
    }
    toast("This picture will last until Lanes closes.");
  }

  // ---------- moods ----------
  const COUNT = { Rain: 110, Snow: 120, Christmas: 90, Storm: 230, Cosy: 34, "Cinema night": 46, Autumn: 20, Clouds: 7, Sun: 0 };
  function moods(dt) {
    const m = mood(), n = COUNT[m], cv = $("#mood");
    if (n === undefined) { if (cv.width > 1) cv.width = 1; return; }
    const [g, W, H] = sized(cv, 2.6e6), dark = root.dataset.theme === "dark";
    if (!W) return;
    const dot = (x, y, r) => { g.beginPath(); g.arc(x, y, r, 0, 7); g.fill(); };
    if (!bits || bits.m !== m || bits.W !== W) {
      bits = Array.from({ length: Math.round(n * Math.max(1, Math.min(2, W / 1200))) }, () => ({ x: Math.random() * W, y: Math.random() * H, s: Math.random(), a: Math.random() * 6.3 }));
      bits.m = m; bits.W = W;
    }
    if (m === "Rain" || m === "Storm") {
      const st = m === "Storm", lean = st ? .24 : .08;
      g.strokeStyle = dark ? "rgba(200,215,240,.3)" : "rgba(70,90,130,.26)"; g.lineCap = "round";
      const paths = [new Path2D(), new Path2D(), new Path2D()];  // three thicknesses, drawn in three strokes instead of hundreds
      for (const b of bits) {
        const v = (st ? 900 : 520) * (.7 + b.s * .6), l = (st ? 26 : 15) * (.7 + b.s);
        b.y += v * dt; b.x -= v * lean * dt;
        if (b.y > H + 30) { b.y = -30; b.x = Math.random() * (W + 200); }
        const p = paths[Math.min(2, b.s * 3 | 0)]; p.moveTo(b.x, b.y); p.lineTo(b.x + l * lean, b.y - l);
      }
      paths.forEach((p, i) => { g.lineWidth = .85 + i * .3; g.stroke(p); });
      if (st) {  // a soft, slow brightening, never a hard flash
        nextFlash -= dt; if (nextFlash < 0) { nextFlash = 8 + Math.random() * 7; flash = .13; }
        flash *= Math.exp(-dt * 3); g.fillStyle = `rgba(225,232,255,${flash})`; g.fillRect(0, 0, W, H);
      }
    }
    if (m === "Snow" || m === "Christmas") {
      for (const b of bits) {
        b.y += (26 + b.s * 44) * dt; b.a += dt * (.5 + b.s);
        if (b.y > H + 6) { b.y = -6; b.x = Math.random() * W; }
        g.fillStyle = dark ? `rgba(255,255,255,${.35 + b.s * .55})` : `rgba(134,152,190,${.3 + b.s * .4})`; dot(b.x + Math.sin(b.a) * 14, b.y, 1 + b.s * 2.2);
      }
      cap = dt ? Math.min(1, cap + dt / 22) : Math.max(cap, .6);  // it settles on the tiles
      if (!app.matches(".tools-on, .look-on")) (window.Home?.ledges() || []).forEach((e, i) => {
        const q = e.getBoundingClientRect(); if (!q.width) return;
        const rad = Math.min(28, q.height * .2), x = q.left + rad * .45, wide = q.width - rad * .9, y = q.top;
        g.fillStyle = dark ? "#f3f6fc" : "#fff"; g.strokeStyle = dark ? "transparent" : "rgba(120,140,185,.4)"; g.lineWidth = 1;
        g.beginPath(); g.moveTo(x, y + 4);
        for (let s = 0; s <= 40; s++) { const u = s / 40, px = x + u * wide; g.lineTo(px, y + 3 - cap * (i ? 9 : 14) * Math.sin(Math.PI * u) ** .35 * (.72 + .28 * Math.sin(px * .045 + i))); }
        g.lineTo(x + wide, y + 4); g.quadraticCurveTo(x + wide / 2, y + 7, x, y + 4); g.fill(); g.stroke();
      });
    }
    if (m === "Christmas") {
      const c = ["#e2553f", "#f2b63c", "#3c9a5f", "#4a7fe0"], q = W / 8; bulbs += dt;
      g.strokeStyle = dark ? "#ffffff30" : "#00000026"; g.lineWidth = 1.2;
      for (let i = 0; i < 8; i++) {
        g.beginPath(); g.moveTo(i * q, 0); g.quadraticCurveTo(i * q + q / 2, 34, i * q + q, 0); g.stroke();
        for (let j = 1; j < 5; j++) { const u = j / 5; g.globalAlpha = .55 + .45 * Math.sin(bulbs * 1.3 + i * 2 + j * 1.7); g.fillStyle = c[(i + j) % 4]; g.beginPath(); g.ellipse((i + u) * q, 68 * u * (1 - u) + 7, 3.6, 5.4, 0, 0, 7); g.fill(); }
        g.globalAlpha = 1;
      }
    }
    if (m === "Cosy") {
      const q = g.createRadialGradient(W / 2, H * 1.1, 0, W / 2, H * 1.1, W * .75);
      q.addColorStop(0, "rgba(255,150,60,.3)"); q.addColorStop(1, "rgba(255,150,60,0)"); g.fillStyle = q; g.fillRect(0, 0, W, H);
      for (const b of bits) {
        b.y -= (9 + b.s * 20) * dt; b.a += dt * .8; if (b.y < -10) { b.y = H + 10; b.x = Math.random() * W; }
        g.fillStyle = `rgba(${dark ? "255,196,120" : "224,128,40"},${Math.max(0, (.3 + .35 * Math.sin(b.a * 1.7)) * Math.min(1, b.y / H + .15))})`; dot(b.x + Math.sin(b.a) * 20, b.y, 1.4 + b.s * 2.2);
      }
    }
    if (m === "Cinema night") {
      const v = g.createRadialGradient(W / 2, H * .4, W * .25, W / 2, H * .4, W * .78), q = g.createLinearGradient(0, 0, 0, H * .62);
      v.addColorStop(0, "rgba(0,0,0,0)"); v.addColorStop(1, `rgba(0,0,0,${dark ? .5 : .24})`); g.fillStyle = v; g.fillRect(0, 0, W, H);
      q.addColorStop(0, "rgba(255,244,220,.2)"); q.addColorStop(1, "rgba(255,244,220,0)"); g.fillStyle = q;
      g.beginPath(); g.moveTo(W / 2 - 14, -10); g.lineTo(W / 2 + 14, -10); g.lineTo(W * .82, H * .62); g.lineTo(W * .18, H * .62); g.fill();
      for (const b of bits) {
        b.a += dt * .4; b.x += Math.sin(b.a) * 5 * dt; b.y += (3 + b.s * 5) * dt; if (b.y > H * .6) b.y = 0;
        const s = b.y / (H * .6); if (Math.abs(b.x - W / 2) < s * W * .32) { g.fillStyle = `rgba(255,246,226,${.5 * (1 - s) + .1})`; dot(b.x, b.y, .8 + b.s); }
      }
    }
    if (m === "Autumn") bits.forEach((b, i) => {
      b.y += (24 + b.s * 26) * dt; b.a += dt * (.6 + b.s * .5); if (b.y > H + 20) { b.y = -20; b.x = Math.random() * W; }
      const s = 7 + b.s * 7;
      g.save(); g.translate(b.x + Math.sin(b.a) * 38, b.y); g.rotate(Math.sin(b.a * .9) * 1.2 + i); g.scale(1, .55 + .45 * Math.cos(b.a));
      g.fillStyle = ["#c4622d", "#d9962f", "#a23c2a", "#8b7a2e"][i % 4]; g.globalAlpha = .8;
      g.beginPath(); g.moveTo(0, -s); g.bezierCurveTo(s * .9, -s * .5, s * .7, s * .6, 0, s); g.bezierCurveTo(-s * .7, s * .6, -s * .9, -s * .5, 0, -s); g.fill();
      g.strokeStyle = "#0003"; g.lineWidth = .8; g.beginPath(); g.moveTo(0, -s); g.lineTo(0, s * 1.35); g.stroke(); g.restore();
    });
    if (m === "Clouds") for (const b of bits) {
      b.x += (5 + b.s * 8) * dt; const r = W * (.14 + b.s * .12); if (b.x > W + r) b.x = -r;
      const q = g.createRadialGradient(b.x, b.y * .4, 0, b.x, b.y * .4, r), col = dark ? "190,205,235" : "120,135,170";
      q.addColorStop(0, `rgba(${col},.11)`); q.addColorStop(1, `rgba(${col},0)`); g.fillStyle = q; g.fillRect(0, 0, W, H);
    }
    if (m === "Sun") {
      const q = g.createRadialGradient(W * .86, 0, 0, W * .86, 0, W * .55);
      q.addColorStop(0, "rgba(255,196,90,.3)"); q.addColorStop(1, "rgba(255,196,90,0)"); g.fillStyle = q; g.fillRect(0, 0, W, H);
    }
  }

  // ---------- when things may move ----------
  const gaming = () => S?.live && /^(Gaming|Baseline)$/.test(S.armed || "");
  const still = () => reduced.matches || !L.move || document.hidden || !document.hasFocus() || app.dataset.view !== "overview" || app.classList.contains("tools-on")
    || !!(typeof NOW !== "undefined" && NOW?.game) || (gaming() && performance.now() > arrived);
  let roadUntil = performance.now() + 10000;
  const restartRoad = () => { roadUntil = performance.now() + 10000; play(); };
  const moves = () => mood() === "Road lights" ? performance.now() < roadUntil : COUNT[mood()] > 0;
  const next = () => { raf = 1; setTimeout(requestAnimationFrame, 28, frame); };  // about 30 pictures a second is plenty for light and snow, also on a 240 Hz screen
  function frame(ms) {
    raf = 0;
    if (document.hidden) return;
    if (still() || !moves()) return draw();
    last = Math.min(last, ms);
    const dt = Math.min(.06, (ms - last) / 1000); last = ms; window.Home?.paint(dt); moods(dt); next();
  }
  const draw = () => { if (app.dataset.view !== "overview") { $("#mood").width = 1; return; } window.Home?.paint(0); moods(0); };
  const play = () => { if (raf || document.hidden) return; if (still() || !moves()) return draw(); last = performance.now(); next(); };
  const arrive = () => { arrived = performance.now() + 5000; restartRoad(); };  // turning Gaming on may move for five seconds, then it stands still

  // ---------- the clock and the weather ----------
  function clock() {
    if (!L.clock || document.hidden) return;
    const d = new Date(), f = /^en-US/i.test(navigator.language), t = weather && `${Math.round(f ? weather.temp * 1.8 + 32 : weather.temp)}°`;
    // Keep checking time and weather every tick. Format only a changed display.
    const key = [Math.floor(d.getTime() / 60000), d.getTimezoneOffset(), navigator.language, t].join("|");
    if (clock.key === key) return;
    clock.key = key;
    setVal($("#h-clock"), `${d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}<small>${t ? t + " · " : ""}${d.toLocaleDateString([], { weekday: "long", day: "numeric", month: "long" })}</small>`);
  }
  let clkT = 0, wthT = 0, wthAt = 0, wthRev = 0, askingPlace = false;
  async function readWeather() {
    if (document.hidden || (L.mood !== "Live weather" && !L.clock) || !window.pywebview?.api) return;
    const mine = ++wthRev;
    wthAt = Date.now();
    try { const w = await api.weather(); if (mine !== wthRev) return; weather = w?.place ? w : null; } catch { if (mine !== wthRev) return; weather = null; }
    sync(); clock(); play();
  }
  async function askPlace() {
    if (askingPlace) return false;
    askingPlace = true;
    try {
      const r = await modal({ title: "Your town", ok: "Use this town", body: "Lanes asks Open-Meteo, a free weather service, about this town and nothing else. Your exact location isn't used.", fields: [{ label: "Town or city", placeholder: "Lisbon", value: weather?.place || "" }] });
      if (!r || !r[0].trim()) return false;
      const mine = ++wthRev;
      const w = await call("weather", r[0].trim());
      if (mine !== wthRev) return false;
      if (w?.error) { toast(w.error, 6000); return false; }
      weather = w; sync(); clock(); play(); return true;
    } finally { askingPlace = false; }
  }

  // ---------- the panel ----------
  const set = (k, list, cls = "") => `<div class="set ${cls}">${list.map(v => `<button data-k="${k}" data-v="${v}">${v}</button>`).join("")}</div>`;
  const sw = (k, name) => `<button class="sw" role="switch" data-s="${k}">${name}<i></i></button>`;
  panel.innerHTML = `<h2>Look and feel</h2><button class="x" aria-label="Close">${icon("x")}</button>
    <button class="lstyles" id="look-styles"><b>Styles and themes</b><span>Terminal, Pixel, Glass and more</span></button>
    <div class="ltabs" role="tablist"><button role="tab" data-t="0" aria-selected="true">Look</button><button role="tab" data-t="1" aria-selected="false">Home</button></div>
    <section><h3>Light</h3><div class="set four" id="theme">${[["auto", "Windows"], ["light", "Light"], ["dark", "Dark"], ["black", "True black"]].map(([v, n]) => `<button data-v="${v}">${n}</button>`).join("")}</div>
      <h3>Theme</h3><div class="set th">${Object.entries(THEMES).map(([n, c]) => `<button data-k="theme" data-v="${n}" style="--c:${c}"><i></i>${n}</button>`).join("")}<label id="own"><input type="color" id="own-colour" aria-label="Your own colour"><i></i>Yours</label></div>
      <h3>Mood</h3>${set("mood", MOODS)}<p class="lnote" id="look-weather" hidden></p>
      <h3>Finish</h3>${set("finish", ["Frost", "Crystal", "Basalt"])}
      <h3>Backdrop</h3><div class="set">${BACKS.map(v => `<button data-k="back" data-v="${v}">${v}</button>`).join("")}<button id="own-photo">Your picture</button></div><input type="file" id="photo-file" accept="image/*" hidden>
      <div class="sws">${sw("move", "Moving effects")}${sw("days", "Change the mood on special days")}</div><p class="lnote">Everything stands still while you play, and when Lanes isn't in front.</p></section>
    <section hidden><h3>Layout</h3>${set("layout", ["One row", "One at a time", "Just names"])}<h3>Size</h3>${set("size", ["Compact", "Normal", "Large"])}
      <h3>Show</h3>${sw("used", "Most used modes first")}${sw("read", "CPU, GPU and memory")}${sw("clock", "Clock and weather")}${sw("top", "What's playing, internet and disk")}${sw("ctl", "Quick controls")}${sw("dock", "Dock")}${sw("dnames", "Names in the dock")}
      <button class="btn sm" id="look-dock">Choose the dock's tools</button></section>`;
  function sync() {
    $$("[data-k]", panel).forEach(b => b.setAttribute("aria-pressed", L[b.dataset.k] === b.dataset.v && !(b.dataset.k === "theme" && L.own)));
    $$("[data-s]", panel).forEach(b => b.setAttribute("aria-checked", !!L[b.dataset.s]));
    $$("#theme button").forEach(b => b.setAttribute("aria-pressed", b.dataset.v === light()));
    $("#own").dataset.on = !!L.own; $("#own-colour").value = colour(); $("#own-photo").setAttribute("aria-pressed", L.back === "Yours");
    const w = $("#look-weather"); w.hidden = L.mood !== "Live weather";
    if (!w.hidden) setVal(w, weather?.place ? `${esc(weather.place)}: ${esc(weather.words)}. <button class="link" data-place>Change town</button><br>Weather by Open-Meteo.` : `No town yet, or no internet. <button class="link" data-place>Choose a town</button>`);
  }
  panel.addEventListener("click", async e => {
    const b = e.target.closest("button"); if (!b) return;
    if (b.classList.contains("x")) return open(false);
    if (b.dataset.t) { $$("section", panel).forEach((s, i) => { s.hidden = i !== +b.dataset.t; }); $$("[data-t]", panel).forEach(x => x.setAttribute("aria-selected", x === b)); return; }
    if ("place" in b.dataset) return askPlace();
    if (b.dataset.k === "back") delete L.manualBackdrop;
    if (b.id === "own-photo") return photo && L.back !== "Yours" ? (L.back = "Yours", apply(), save()) : $("#photo-file").click();
    if (b.id === "look-styles") { open(false); window.shellGo("settings"); return window.openSection("Look"); }
    if (b.id === "look-dock") { open(false); return window.toolsOpen(true, true); }
    if (b.closest("#theme")) return window.Styles.chooseLight(b.dataset.v);
    if (b.dataset.k === "mood" && b.dataset.v === "Live weather" && !weather?.place) { await readPlace(); if (!weather?.place && !await askPlace()) return; }
    if (b.dataset.k === "layout") window.Home.picking = false;
    if (b.dataset.s) { L[b.dataset.s] = !L[b.dataset.s]; if (b.dataset.s === "clock" && L.clock) readWeather(); }
    else if (b.dataset.k) { L[b.dataset.k] = b.dataset.v; if (b.dataset.k === "theme") L.own = ""; } else return;
    apply(); if (b.dataset.k === "mood") restartRoad(); save();
  });
  const readPlace = async () => { const mine = ++wthRev; try { const w = await api.weather(); if (mine === wthRev && w?.place) weather = w; } catch { /* asked for instead */ } };
  $("#own-colour").oninput = e => { L.own = e.target.value; apply(); save(); };
  $("#photo-file").onchange = e => { const f = e.target.files[0]; if (f) pickPhoto(f); e.target.value = ""; };
  function open(on = !app.classList.contains("look-on")) {
    window.toolsOpen?.(false);
    const was = app.classList.contains("look-on");
    if (on && !was) open.from = document.activeElement;
    app.classList.toggle("look-on", on); panel.inert = !on; window.Home?.layout();
    if (!on && was) open.from?.focus({ preventScroll: true });
    if (on) $(".x", panel).focus({ preventScroll: true, focusVisible: false });
  }
  panel.inert = true;

  const kept = localStorage.getItem("lanes-ui-photo");
  if (L.back === "Yours") { if (kept) usePhoto(kept).then(apply); else L.back = "Plain"; } else if (kept) usePhoto(kept);
  function syncTimers() {
    clearInterval(clkT); clearInterval(wthT); clkT = wthT = 0;
    if (document.hidden) return;
    clkT = setInterval(() => { clock(); play(); }, 5000);
    wthT = setInterval(readWeather, 30 * 60e3);
    if (wthAt && Date.now() - wthAt >= 30 * 60e3) readWeather();
  }
  addEventListener("focus", play); addEventListener("resize", () => { clearTimeout(apply.t); apply.t = setTimeout(apply, 120); });
  document.addEventListener("visibilitychange", () => { clock(); if (!document.hidden) restartRoad(); syncTimers(); }); reduced.addEventListener("change", apply);
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", apply);
  syncTimers();
  addEventListener("pywebviewready", readWeather);
  return { L, apply, save, open, play, arrive, restartRoad, mood, still, colour, rgb, darkInk };
})();
window.Look = Look;
