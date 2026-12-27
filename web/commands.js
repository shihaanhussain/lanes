/* The command line (Settings) and the question a command may ask. Uses app.js' helpers. */
let cliRev = 0;
async function loadCli() {
  const mine = ++cliRev, s = await call("cli_state");
  if (mine !== cliRev) return;
  $("#cli-on").checked = s.wanted;
  $("#cli-body").innerHTML = (s.error ? `<div class="small bad">${esc(s.error)}</div>` : "") + (!s.on ? "" : `
    <div class="small">Open a new terminal and try one of these. An AI app that can run commands can use them too; tell it to start with <code>lanes help</code>.</div>
    <div class="cli-ex">lanes status\nlanes find invoice\nlanes mode gaming\nlanes tidy</div>
    <div class="muted small">What <code>find</code> and <code>app</code> return goes to whoever asked, so an AI app may send it to its own servers.${s.kind === "script" ? " Windows blocked Lanes' small lanes.exe, so a script is used. For links with & in them, use lanes download - and give the link as input." : ""}</div>
    <details class="td-more"><summary>Recent commands</summary>${s.recent.map(r => `<div class="cli-row"><code>${esc(r.line)}</code><span class="muted">${r.ok ? "" : `${esc(r.said)} `}${ago(r.t)}</span></div>`).join("") || `<div class="muted small">None since Lanes opened.</div>`}</details>`);
}
$("#cli-on").onchange = async e => {
  e.target.disabled = true;
  try { const why = await call("cli_set", e.target.checked); if (why) toast(why, 6000); }
  catch { /* call already showed the error */ }
  finally { e.target.disabled = false; loadCli(); }
};
window.cliAsk = async q => {
  const yes = !!(await modal({ title: q.title, body: q.text, ok: q.yes, cancel: "Don't" }));
  if (!(await call("cli_answer", q.id, yes)) && yes) toast("That command stopped waiting, so nothing moved.", 5000);
  if (tab === "downloads") loadTidy();
};
