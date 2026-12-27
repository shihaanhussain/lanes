// Internet speed. Only the page poll reads live measurements.
const loadSpeed = (() => {
  const root = $("#v-speed .bp"), find = q => $(q, root);
  const put = (q, html) => { const el = find(q); if (el.innerHTML !== html) el.innerHTML = html; };
  const dialog = find("dialog"), filter = find("#sp-filter");
  const digits = (n, places = 1) => n == null ? "—" : Number(n).toFixed(places);
  const loss = v => v == null ? "not measured" : Number(v.toFixed(2)) + "%";
  const dates = t => {
    const d = new Date(t * 1000);
    return new Date(+d - d.getTimezoneOffset()*60000).toISOString().slice(0, 16).replace("T", " ");
  };
  const fields = rows => rows.map(([k,v]) => `<span class="d">${esc(k)}</span><span>${esc(v || "Unknown")}</span>`).join("");
  const grades = {"A+":"g", A:"g", B:"b", C:"y", D:"y", F:"r"};
  const marks = {"A+":"★", A:"●", B:"◐", C:"▲", D:"!", F:"✖"};
  const hints = {Home:"Likely your Wi-Fi or router", Provider:"Likely your provider or modem", Both:"Likely both home and provider", Clean:"Little added delay"};
  const rating = {Good:["g","●"], Fair:["y","◐"], Poor:["r","○"]};
  const sorts = [["Newest","t"],["Oldest","t"],["Download","down"],["Upload","up"],["Lowest delay","ping"],["Score","grade"]];
  const buttons = [["r","Run"],["b","Lag test"],["s","Length"],["Enter","Details"],["ArrowUp","Prev"],["ArrowDown","Next"],["p","Private"],["d","Delete"],["t","Trend"],["c","Colours"],["?","Help"]];
  const keys = {ArrowUp:"↑",ArrowDown:"↓"};
  let s = {log:[]}, seconds = 8, limit = 0, privateMode = true, order = 0, selected, rows = [], pending = false;
  const current = () => rows.find(r => r.t === selected);
  const duration = n => ({4:"Quick",8:"Standard",12:"Extended"})[n] || "Earlier test";
  const logo = ["#..", "#..", "#..", "#..", "###"].map((l,i) =>
    [l,["...","##.","..#","###","###"][i],["...","##.","#.#","#.#","#.#"][i],
      ["...","###","###","#..","###"][i],["...","###","#..","..#","###"][i]].join(".").padEnd(23,".")).join("");
  put(".logo", [...logo].map(x => x === "#" ? "<i></i>" : "<span></span>").join(""));
  put(".keys", buttons.map(([key,label]) => `<button data-sp="${key}" ${key === "r" ? 'id="sp-go"' : ""}><kbd>${keys[key] || (key.length === 1 ? key.toUpperCase() : key)}</kbd><span>${label}</span></button>`).join(""));

  // Blip's xterm accent, download, upload and warning colours. Adjust for the page background.
  const sets = {Default:[], Catppuccin:[117,114,183,216], Dracula:[117,84,141,215], "Tokyo Night":[111,114,176,215],
    Nord:[110,108,139,222], "Rosé Pine":[109,152,183,216], Kanagawa:[110,108,140,179],
    Gruvbox:[108,142,175,214], "Solarized Dark":[33,64,61,136], "Solarized Light":[33,64,61,166]};
  function colours(name) {
    const vals = [0,95,135,175,215,255];
    ["b","g","p","y"].forEach((key,i) => {
      root.style.removeProperty("--dark-" + key);
      root.style.removeProperty("--light-" + key);
      if (!Object.hasOwn(sets,name) || !sets[name].length) return;
      const n = sets[name][i]-16, rgb = [36,6,1].map(v => vals[Math.floor(n/v)%6]);
      const luminance = a => a.reduce((sum,v,j) => sum + [.2126,.7152,.0722][j] * ((v/255+.055)/1.055)**2.4,0);
      const light = rgb.slice(), dark = rgb.slice();
      while (luminance(light) > .16) light.forEach((v,j) => light[j] = Math.floor(v*.95));
      while (luminance(dark) < .24) dark.forEach((v,j) => dark[j] = Math.min(v+5,255));
      root.style.setProperty("--dark-"+key, "rgb(" + dark + ")");
      root.style.setProperty("--light-"+key, "rgb(" + light + ")");
    });
    root.dataset.palette = name;
  }
  colours(localStorage.getItem("speedColours") || "Default");

  function trends(all) {
    if (!s.log.length) return '<span class="d">Run a test to start your chart.</span>';
    const pick = current() || s.log[0];
    return ["down","up"].map((way,i) => {
      const data = s.log.slice(0,all ? 200 : 12).reverse().map(r => r[way]), peak = Math.max(...data);
      const bars = data.map(n => `<i title="${digits(n,2)} Mbps" style="height:${Math.max(5,100*n/(peak || 1))}%"></i>`).join("");
      const name = i ? "Upload" : "Download";
      return `<div class="trend"><span class="${i ? "p":"g"}">${i ? "↑":"↓"} <span class="spark" role="img" aria-label="${name}, oldest to newest, ${data.length} results">${bars}</span></span><span class="d">max</span><span>${digits(peak,0)}</span></div>`;
    }).join("") + `<div class="trend-foot"><span class="b">#${s.log.length-s.log.indexOf(pick)}</span> <span class="g">↓${digits(pick.down,0)}</span> <span class="p">↑${digits(pick.up,0)}</span></div>`;
  }

  function history() {
    const query = filter.value.trim().toLowerCase(), [label, key] = sorts[order];
    rows = s.log.filter(x => [dates(x.t), x.hint, x.grade, x.lag ? "Lag test" : ""].join(" ").toLowerCase().includes(query));
    const rank = x => Object.keys(grades).concat(undefined).indexOf(x.grade);
    rows.sort((a,b) => key === "grade" ? rank(a) - rank(b) :
      (order === 1 || key === "ping" ? 1 : -1) * (a[key]-b[key]));
    if (!current()) selected = rows[0]?.t;
    put("#sp-trends", trends(false));
    put('[data-sp="o"]', "[O] " + label + " ▾");
    const avg = k => digits(rows.reduce((n,x) => n+x[k],0)/rows.length);
    put("#sp-stats", rows.length ? `<b>${rows.length} test${rows.length === 1 ? "" : "s"}</b> <span class="d">· avg</span> <span class="g">↓${avg("down")}</span> <span class="p">↑${avg("up")}</span> <span class="d">· peak</span> <span class="g">↓${digits(Math.max(...rows.map(x=>x.down)))}</span>` : "");
    const head = ["", "#", "Date & time", "Ping", "Jitter", "↓ Down", "↑ Up", "↓/↑ MB", "↓/↑ Lag", "Loss", "Hint", "Score"];
    put("#sp-log", rows.length ? `<table aria-label="Speed history. Rates in Mbps, delays in ms"><thead><tr>${head.map(x=>`<th scope="col">${esc(x)}</th>`).join("")}</tr></thead><tbody>${rows.map(x => {
      const on = x.t === selected, stamp = dates(x.t);
      const number = (k,cls,unit) => `<td><span class="${cls}">${x.cpu_limit?.includes(k) ? "≥" : ""}${digits(x[k], unit === "ms" ? 1:2)}<span class="suffix">${x[k] == null ? "" : " "+unit}</span></span></td>`;
      return `<tr data-time="${Number(x.t)}" class="${on ? "on":""}"><td><span class="b">${on?"▸":""}</span></td><td>${s.log.length-s.log.indexOf(x)}</td>
        <td><button aria-label="Details for ${stamp}" aria-current="${on}">${stamp}</button></td>${number("ping","y","ms")}${number("jitter","b","ms")}${number("down","g","Mbps")}${number("up","p","Mbps")}
        <td><span class="d">${x.down_mb == null ? digits(x.used,0) : digits(x.down_mb,0)+"/"+digits(x.up_mb,0)}</span></td>
        <td>${x.down_lag == null ? "—" : "+"+digits(x.down_lag,0)+"/+"+digits(x.up_lag,0)}</td>
        <td><span class="${x.loss ? "y":"d"}">${x.loss == null ? "—" : loss(x.loss)}</span></td>
        <td><span class="${x.hint === "Clean" ? "g":"y"}">${esc(x.hint || "—")}</span></td>
        <td><b class="${grades[x.grade] || "d"}">${marks[x.grade] || ""} ${esc(x.grade || "—")}</b></td></tr>`;
    }).join("")}</tbody></table>` : s.log.length ? "No matches. Change the filter." : "No tests yet. Results stay on this PC.");
  }

  function summary(r) {
    const gradesText = Object.entries(r.ratings || {}).map(([name,[level,why]]) => {
      const [c,mark] = rating[level] || ["d","—"];
      return `<span title="${esc(level+" "+why)}">${esc(name)} <span class="${c}" aria-label="${level}" role="img">${mark}</span></span>`;
    }).join(" ");
    return (r.grade ? ` · Score <b class="${grades[r.grade]}">${esc(r.grade)}</b> (+${digits(r.down_lag,0)}/+${digits(r.up_lag,0)} ms) · ${hints[r.hint] || (r.lag ? "Router did not reply" : "Lag test can locate the delay")} · ${gradesText}` : " · No lag score") +
      (r.tail_spike ? '<b class="r note">Brief lag spikes may interrupt games or calls.</b>' : "") +
      (r.caution ? '<span class="y note">The line may not have filled. Try a longer test or a higher data limit.</span>' : "") +
      (r.cpu_limit?.length ? '<b class="y note">This PC may be the limit. Marked speeds are lower bounds.</b>' : "");
  }

  function draw(changed = true) {
    if (changed) history();
    const live = s.running, r = live ? s : s.log[0] || {}, n = live ? s.seconds : seconds;
    const tag = privateMode ? "PRIVATE" : "PRIVATE OFF", meta = privateMode ? {} : s.profile || {};
    const hidden = privateMode ? "hidden" : (live ? "Checking…" : "Next test");
    put("#sp-info", `<span class="tag">${tag}</span><div class="d">bandwidth &amp; delay</div><div>Connection: <span class="b">${esc(s.link || "Unknown")}</span></div>
      <div>Data limit: ${limit ? limit + " MB" : "Auto"}</div><div>Duration &nbsp;: ${live && s.lag ? "Lag test" : duration(n)} (${n}s)</div>`);
    put("#sp-profile", fields([["Provider",meta.provider || hidden],["Link",s.link],["Place",meta.place || hidden]]));
    put("#sp-route", fields([["Server","speed.cloudflare.com"],["Protocol",s.protocol],["Public IP",meta.ip || hidden]]));
    const card = (title, c, value, unit, line) => `<fieldset><legend class="${c}">${title}</legend><div><big class="${c}">${value}</big> <span class="d">${unit}</span></div><div class="d">${line}</div></fieldset>`;
    put("#sp-cards", card("LATENCY","y",digits(r.ping),"ms",`jitter ${digits(r.jitter)} ms · loss ${loss(r.loss)}`)+
      ["down","up"].map((way,i) => {
        const val = live && s.phase === way ? s.now : r[way], delay = r[i ? "up_loaded":"loaded"] ?? r[way+"_live"];
        return card((i ? "UPLOAD" : "DOWNLOAD") + (r.seconds ? " ("+r.seconds+"s)" : ""), i?"p":"g",
          (r.cpu_limit?.includes(way) ? "≥" : "")+digits(val,2),live && val == null ? "waiting":"Mbps",`load ping <b class="y">${digits(delay)} ms</b>`);
      }).join(""));
    const pct = live ? s.progress : s.error || s.stopped || !s.log.length ? 0 : 100;
    find(".full i").style.setProperty("--at", pct+"%");
    find(".full i").setAttribute("aria-valuenow", pct);
    put(".full b", pct+"%");
    const what = live ? (s.lag ? "Lag test · " : "") + ({ping:"Measuring quiet delay and loss",down:"Downloading",up:"Uploading"})[s.phase] :
      s.error || (s.stopped ? "Stopped. No partial result saved." : s.log.length ? "● Done" : "Run a test with Cloudflare. Fast lines can use several GB. Set a limit under Length.");
    find("#sp-what").className = s.error ? "r" : "";
    if (find("#sp-what").textContent !== what) find("#sp-what").textContent = what;
    put("#sp-summary", live ? (s.phase === "ping" ? "" : ` · <span class="b">${digits(s.now,0)} Mbps</span> · ${digits(s.elapsed)}s of ${n}s`) :
      !s.log.length ? "" : s.error || s.stopped ? " Cards show the previous result." : summary(r));
    put("#sp-go span", live ? "Stop" : "Run");
    put('[data-sp="s"] span', "Length: "+seconds+"s");
    put('[data-sp="p"] span', "Private: "+(privateMode?"on":"off"));
    for (const b of $$("[data-sp]", root)) {
      const k = b.dataset.sp;
      b.disabled = (live && ["s","b","p","d"].includes(k)) || (!rows.length && ["Enter","ArrowUp","ArrowDown","d"].includes(k)) || (!s.log.length && ["e","t"].includes(k));
    }
  }

  const poll = pagePoll("speed", 200, () => call("speed_state"), next => {
    if (!next) return false;
    const changed = !s.running || !next.running || next.log.length !== s.log.length;
    if (s.running && !next.running && !next.error && !next.stopped) selected = next.log[0]?.t;
    s = next;
    draw(changed);
    return s.running;
  });
  function show(title, html) {
    find("#sp-title").textContent = title;
    put("#sp-body", html);
    dialog.showModal();
  }
  function details(r) {
    const line = (way, name, mid) => `<p><b>${name}</b> · ${r.cpu_limit?.includes(way) ? "≥" : ""}${digits(r[way],2)} Mbps · ${digits(r[way+"_mb"])} MB<br>
      Busy delay · middle ${digits(mid)} · p95 ${digits(r[way+"_p95"])} · worst ${digits(r[way+"_max"])} ms<br>Packet loss · ${loss(r[way+"_loss"])}</p>`;
    show((r.lag ? "Lag test" : "Test details") + " · " + dates(r.t),
      `Quiet delay ${digits(r.ping)} ms · jitter ${digits(r.jitter)} ms · loss ${loss(r.loss)}
      ${line("down","Download",r.loaded)}${line("up","Upload",r.up_loaded)}
      <p>${digits(r.used)} MB used${r.home_lag == null ? "" : " · Router added "+digits(r.home_lag)+" ms"}${summary(r)}</p>
      <div class="kv">${fields(Object.entries(r.ratings || {}).map(([app,[level,why]]) => [app === "Remote" ? "Remote work" : app, level + (why ? " · "+why : "")]))}</div>
      <p class="d">p95 means 95% of trips took this long or less. A dash means unavailable.${r.loss == null ? " Ratings exclude missing loss." : ""}</p>`);
  }
  find(".close").onclick = () => dialog.close();
  async function action(key) {
    if (pending || dialog.open) return;
    const r = current();
    if (key === "r" || key === "b") {
      pending = true;
      try {
        if (s.running) await call("speed_stop");
        else {
          const why = await call("speed_start", seconds, key === "b", privateMode, limit);
          if (why) { s.error = why; draw(); return; }
        }
        await poll();
      } finally { pending = false; }
    } else if (key === "p") {
      privateMode = !privateMode;
      s.profile = {};
      draw();
    } else if (key === "s") {
      show("Test length", `<form><label>Time each way <select>${[4,8,12].map(n=>`<option value="${n}" ${seconds === n ? "selected":""}>${duration(n)} · ${n}s</option>`).join("")}</select></label>
        <p><label>Total data limit (MB) <input type="number" min="0" max="10000" required value="${limit}"></label></p>
        <p>Half each way, excluding headers and probes. Zero means automatic, up to 10 GB each way on fast lines.</p><button>Apply</button></form>`);
      find("form").onsubmit = e => {
        e.preventDefault();
        seconds = +find("select").value;
        limit = +find("dialog input").value;
        dialog.close(); draw();
      };
    } else if (key === "Enter" && r) details(r);
    else if (key.startsWith("Arrow") && r) {
      selected = rows[(rows.indexOf(r)+(key === "ArrowDown" ? 1:-1)+rows.length)%rows.length].t;
      history();
      find("tr.on").scrollIntoView({block:"nearest"});
    } else if (key === "d" && r) {
      show("Delete one test?", `<p>${dates(r.t)} · ${digits(r.down,2)} Mbps down</p><button>Delete result</button>`);
      find("#sp-body button").onclick = async () => {
        dialog.close();
        await call("speed_delete", r.t);
        await poll();
      };
    } else if (key === "t") show("Speed trends · Mbps", trends(true) + "<p>Oldest to newest. Each row has its own scale.</p>");
    else if (key === "c" && window.Styles?.on()) window.Styles.next();
    else if (key === "c") {
      show("Colours", Object.keys(sets).map(name => `<button aria-pressed="${root.dataset.palette === name}">${name}</button>`).join(""));
      for (const b of $$("#sp-body button",root)) b.onclick = () => {
        colours(b.textContent);
        localStorage.setItem("speedColours", b.textContent);
        dialog.close();
      };
    } else if (key === "?") show("Internet speed · Blip", `<p>Lag test fills the line for 12 seconds each way and checks where the delay starts.</p>
      <p>Cloudflare sees your address. Private keeps provider, place and address hidden. Turn it off before Run to show them for that test. They are never saved.</p>
      <p>Score measures added delay, from A+ to F. ● Good · ◐ Fair · ○ Poor. Open Details for the number that limits each activity.</p>
      <p>Based on Blip by Soumitri Pattnaik, MIT licence.</p>`);
    else if (key === "o") { order = (order+1)%sorts.length; draw(); }
    else if (key === "/") {
      filter.hidden = !filter.hidden;
      if (filter.hidden) { filter.value = ""; draw(); } else filter.focus();
    } else if (key === "e") {
      show("Export all tests", "<button>CSV</button><button>JSON</button>");
      for (const b of $$("#sp-body button",root)) b.onclick = async () => {
        dialog.close();
        const count = await call("speed_export", b.textContent.toLowerCase());
        if (count != null) toast("Exported "+count+" tests.");
      };
    }
  }
  filter.oninput = () => draw();
  root.addEventListener("click", e => {
    const b = e.target.closest("[data-sp]"), row = e.target.closest("[data-time]");
    if (b && !b.disabled) action(b.dataset.sp);
    if (row) {
      selected = +row.dataset.time;
      const r = current();
      if (r) { history(); details(r); }
    }
  });
  document.addEventListener("keydown", e => {
    if (tab !== "speed" || document.hidden || !root.getClientRects().length || e.defaultPrevented || e.repeat || e.isComposing ||
        e.altKey || e.metaKey || e.ctrlKey || (e.shiftKey && e.key !== "?") || $("dialog[open], .modal-bg, .pop, .app.tools-on, .app.look-on") ||
        e.target.closest("input, textarea, select, [contenteditable], [role=textbox]") || (e.key === "Enter" && e.target.closest("button, a"))) return;
    const key = e.key.length === 1 ? e.key.toLowerCase() : e.key;
    const b = $$("[data-sp]",root).find(el => el.dataset.sp === key);
    if (b && !b.disabled) { e.preventDefault(); b.click(); }
  });
  return poll;
})();
