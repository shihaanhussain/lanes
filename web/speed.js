// Internet speed: one press, one number.
const SP = { s: null, timer: 0 };
const spNum = n => n >= 100 ? Math.round(n).toLocaleString() : (n || 0).toFixed(n >= 10 ? 0 : 1);
async function loadSpeed() {
  clearTimeout(SP.timer);
  const s = SP.s = await call("speed_state");
  drawSpeed();
  if (s.running && tab === "speed") SP.timer = setTimeout(loadSpeed, 150);
}
function drawSpeed() {
  const s = SP.s, r = s.running ? null : s.log[0], big = s.running ? s.now : r?.down;
  $("#sp-num").textContent = big === undefined ? "—" : spNum(big);
  $("#sp-num").classList.toggle("off", big === undefined);
  $("#sp-unit").textContent = big === undefined ? "" : "Mbps";
  $("#sp-what").textContent = s.running ? { ping: "Finding the test server", down: "Download", up: "Upload" }[s.phase] || "" : s.error || (r ? s.words : "Press Test speed to see how fast your internet is.");
  $("#sp-what").classList.toggle("bad", !s.running && !!s.error);
  const b = $("#sp-go"); setVal(b, s.running ? "Stop" : r ? "Test again" : "Test speed"); b.classList.toggle("primary", !s.running);
  const p = s.points, top = Math.max(1, ...p), W = 600, H = 90;
  $("#sp-line path").setAttribute("d", s.running && p.length > 1 ? p.map((v, i) => `${i ? "L" : "M"}${(i / Math.max(60, p.length - 1) * W).toFixed(1)},${(H - 4 - v / top * (H - 8)).toFixed(1)}`).join("") : "");
  $("#sp-line").classList.toggle("on", s.running);
  const cell = (n, v, u, tip) => `<div data-tip="${tip}"><span>${n}</span><b>${v ? spNum(v) : "—"}</b><small>${v ? u : ""}</small></div>`;
  const live = s.running ? { down: s.down, up: s.up, ping: s.ping, loaded: 0 } : r || {};
  $("#sp-cells").innerHTML = cell("Download", live.down, "Mbps", "How fast things arrive") + cell("Upload", live.up, "Mbps", "How fast you send: video calls, backups, streaming")
    + cell("Delay", live.ping, "ms", "One trip to the test server and back. Lower is better for games") + cell("Delay when busy", live.loaded, "ms", "The same while the line is full. Much higher means games lag while something downloads");
  const old = s.running ? [] : s.log.slice(1);
  $("#sp-log").innerHTML = old.length ? `<h3>Earlier</h3><table><tbody>${old.map(x => `<tr><td>${esc(new Date(x.t * 1000).toLocaleString([], { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }))}</td><td class="num">${spNum(x.down)} down</td><td class="num">${spNum(x.up)} up</td><td class="num">${x.ping} ms</td></tr>`).join("")}</tbody></table>` : "";
}
$("#sp-go").onclick = async () => { const why = SP.s?.running ? (await call("speed_stop"), "") : await call("speed_start"); if (why) toast(why, 6000); loadSpeed(); };
