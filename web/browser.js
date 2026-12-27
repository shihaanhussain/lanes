/* Settings, Browser button: the right-click "Download with Lanes" and how to add it. Uses app.js' helpers. */
const BL_STEPS = { Chrome: "chrome://extensions", Edge: "edge://extensions", Brave: "brave://extensions" };
let blRev = 0;
async function loadBrowser() {
  const mine = ++blRev, s = await call("browser_state");
  if (mine !== blRev) return;
  $("#bl-on").checked = s.wanted;
  const row = n => `<tr><td><b>${n}</b></td><td>${s.seen[n] ? `Working. Last used ${ago(s.seen[n])}.` : "Not heard from yet."}</td></tr>`;
  $("#bl-body").innerHTML = (s.error ? `<div class="small bad">${esc(s.error)}</div>` : "") + (!s.on ? "" : `
    <h3>Add it to Chrome, Edge or Brave</h3>
    <ol class="bl-steps">
      <li>Copy the address for your browser and open it there: ${Object.entries(BL_STEPS).map(([n, u]) => `<button class="btn sm" data-copy="${u}">Copy for ${n}</button>`).join(" ")}</li>
      <li>Turn on <b>Developer mode</b> on that page.</li>
      <li>Press <b>Load unpacked</b> and pick this folder: <button class="btn sm" id="bl-folder">Copy the folder's address</button></li>
    </ol>
    <p class="small muted">Then right-click a page, link, picture or video and choose <b>Download with Lanes</b>. It reads nothing until you choose it, and sends only that link to Lanes on this PC.</p>
    <p class="small muted">It isn't in the browsers' stores yet, so it's added by hand, and your browser may remind you that Developer mode is on. Firefox only keeps it until Firefox closes; use Ctrl+Alt+D there.</p>
    <table><tbody>${Object.keys(BL_STEPS).map(row).join("")}</tbody></table>`);
  const copy = async (text, said) => { await navigator.clipboard.writeText(text); toast(said); };
  $$("#bl-body [data-copy]").forEach(b => b.onclick = () => copy(b.dataset.copy, "Copied. Paste it in your browser's address bar."));
  if ($("#bl-folder")) $("#bl-folder").onclick = () => copy(s.folder, "Copied. Paste it in the folder window.");
}
$("#bl-on").onchange = async e => {
  e.target.disabled = true;
  try { const why = await call("browser_set", e.target.checked); if (why) toast(why, 6000); }
  catch { /* call already showed the error */ }
  finally { e.target.disabled = false; loadBrowser(); }
};
