// The grooves in the Mode panel: one set of lines that takes a new shape for each mode, with light running along them.
// They stand still while a game runs, while Lanes isn't in front, with Heartbeat off and with Windows' reduced motion.
const Grooves = (() => {
  const N = 15, STEPS = 56, TAU = Math.PI * 2, sin = Math.sin;
  // y(x, i, t): x runs 0..1 to the right, i 0..1 from the first line to the last, t in seconds. speed: how fast light travels.
  const SHAPES = {
    lanes: { speed: .10, lights: 3, y: (x, i, t) => 1.25 - x * 1.15 + (i - .5) * 1.1 + .035 * sin(t * .5 + x * 3 + i * 2) },
    road: { speed: .75, lights: 7, y: (x, i, t) => .34 + (i - .32) * 2.6 * Math.pow(1 - x * .97, 1.7) + .05 * sin(t * .45) * x },
    calm: { speed: .05, lights: 1, y: (x, i, t) => .5 + (i - .5) * (.78 + .1 * sin(t * .55)) },
    sound: { speed: .22, lights: 4, y: (x, i, t) => .5 + (i - .5) * .3 + sin(x * 15 - t * 2.1 + i * .9) * (.06 + .3 * i) * sin(Math.PI * x) * (.65 + .35 * sin(t * 1.3 + x * 5)) },
    weave: { speed: .18, lights: 4, y: (x, i, t) => .5 + (i - .5) * .95 * sin(x * 4.4 + t * .32) + .1 * sin(x * 3 + t * .5) },
    steps: { speed: .42, lights: 6, y: (x, i) => { const at = .18 + i * .55, k = Math.min(1, Math.max(0, (x - at) / .09)); return .1 + i * .55 + .3 * k * k * (3 - 2 * k); } },
    fan: { speed: .16, lights: 4, y: (x, i, t) => .5 + (i - .5) * (.12 + 2.1 * x * x) + .025 * sin(t * .7 + i * 4) },
  };
  const FOR = { "Gaming": "road", "Baseline": "road", "Focus": "calm", "Battery Saver": "calm", "Music": "sound", "Streaming": "sound", "Meetings": "sound",
    "Code": "steps", "Local AI": "steps", "Presenting": "fan", "Photo Editing": "fan" };  // anything else, own modes too, weaves
  const shapeOf = name => !name ? "lanes" : FOR[name] || "weave";
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  let cv, cx, w = 0, h = 0, raf = 0, last = 0, t = 0, flow = 0, from = "lanes", to = "lanes", mix = 1, real = "lanes", look = null, timer = 0, state = {};

  const still = () => document.hidden || !document.hasFocus() || reduced.matches || state.game || !state.running ||
    document.body.classList.contains("pulse-off") || !cv?.offsetParent;
  const y = (x, i) => { const b = SHAPES[to].y(x, i, t); if (mix >= 1) return b; const a = SHAPES[from].y(x, i, t), e = 1 - Math.pow(1 - mix, 4); return a + (b - a) * e; };

  function draw() {
    if (!w || !h) return;
    cx.clearRect(0, 0, w, h);
    cx.lineWidth = 1.3; cx.lineJoin = "round";
    cx.strokeStyle = `rgba(179,208,255,${state.live ? .42 : .26})`;
    for (let n = 0; n < N; n++) {
      const i = n / (N - 1);
      cx.beginPath();
      for (let s = 0; s <= STEPS; s++) { const x = s / STEPS; cx[s ? "lineTo" : "moveTo"](x * w, y(x, i) * h); }
      cx.stroke();
    }
    const S0 = SHAPES[to];
    cx.lineCap = "butt"; cx.lineWidth = 2;
    for (let k = 0; k < S0.lights; k++) {  // each light keeps its line for one trip, then takes another
      const trip = flow + k * .618, n = (Math.floor(trip) * 7 + k * 4) % N, i = n / (N - 1), head = (trip % 1) * 1.3 - .05;
      const x = to === "road" ? 1 - head : head, back = to === "road" ? 1 : -1;  // on the road the lights come towards you
      for (let s = 0; s < 14; s++) {
        const a = x + back * s * .014, b = a + back * .014;
        if (Math.min(a, b) < 0 || Math.max(a, b) > 1) continue;
        cx.strokeStyle = `rgba(${state.hot ? "255,190,120" : "235,244,255"},${(.95 * (1 - s / 14)).toFixed(3)})`;
        cx.beginPath(); cx.moveTo(a * w, y(a, i) * h); cx.lineTo(b * w, y(b, i) * h); cx.stroke();
      }
    }
  }
  function frame(now) {
    raf = 0;
    const dt = Math.min(.1, (now - last) / 1000);
    if (dt >= .03) {  // about 30 a second is plenty for lines this calm
      last = now; t += dt; flow += dt * SHAPES[to].speed * (state.busy ? 1.6 : 1); mix = Math.min(1, mix + dt / .8);
      draw();
    }
    go();
  }
  function go() {
    if (raf) return;
    if (still()) { mix = 1; draw(); return; }
    raf = requestAnimationFrame(frame);
  }
  function wake() { if (!raf) { last = performance.now(); go(); } }
  function shape(name) { if (name !== to) { from = to; to = name; mix = 0; } wake(); }

  return {
    SHAPES, shapeOf, moving: () => !!raf, now: () => to,
    // the page's own state, every refresh
    set(s) {
      const m = Math.max(s.kpi.cpu, s.kpi.gpu?.load || 0);
      state = { running: s.running, live: s.live, busy: m >= 80, hot: !!s.heat?.gpu_hot, game: !!(s.live && (s.armed === "Gaming" || s.armed === "Baseline")) };
      real = shapeOf(s.armed);
      if (!look) shape(real); else wake();
    },
    init() {
      cv = $("#grooves"); cx = cv.getContext("2d");
      new ResizeObserver(() => {
        const d = Math.min(2, devicePixelRatio || 1);
        w = cv.clientWidth; h = cv.clientHeight; cv.width = Math.round(w * d); cv.height = Math.round(h * d);
        cx.setTransform(d, 0, 0, d, 0, 0); draw(); wake();
      }).observe(cv);
      for (const e of ["focus", "blur"]) addEventListener(e, wake);
      document.addEventListener("visibilitychange", wake);
      reduced.addEventListener("change", wake);
      // rest on a mode in the list and the grooves show its shape
      const list = $("#tiles"), peek = b => { clearTimeout(timer); timer = setTimeout(() => { look = b ? b.dataset.name : null; shape(b ? shapeOf(look) : real); }, b ? 120 : 260); };
      for (const e of ["pointerover", "focusin"]) list.addEventListener(e, ev => peek(ev.target.closest(".tile")));
      for (const e of ["pointerleave", "focusout"]) list.addEventListener(e, () => peek(null));
    },
  };
})();
