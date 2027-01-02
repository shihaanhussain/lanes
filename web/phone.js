/* Phone: files to the phone on the left, files to this PC on the right, the phones underneath. Off until it is turned on,
   and a phone joins only with a code from here and a yes from here. */
const PH = { s: null, to: "", work: "", code: null, left: 0, edit: "", asked: "" };
const PH_RIGHTS = [["state", "See how the PC is doing"], ["mode", "Change the mode"], ["sound", "Play, pause and volume"], ["downloads", "Add and pause downloads"], ["files", "Send files without asking"]];
const phTo = () => PH.s.phones.find(p => p.id === PH.to) || PH.s.phones[0], phName = id => PH.s.phones.find(p => p.id === id)?.name || "A phone";
const phIcon = n => icon(/\.(jpe?g|png|gif|webp|heic|avif)$/i.test(n) ? "image" : /\.(mp4|mov|mkv|webm|avi)$/i.test(n) ? "film" : /\.(mp3|m4a|flac|wav|ogg)$/i.test(n) ? "music" : "file");
const phBtn = (d, name, kind = "ghost", id = "") => `<button class="btn ${kind}" data-do="${d}"${id ? ` data-id="${esc(id)}"` : ""}>${name}</button>`;
const phSwitches = on => `<div class="ph-rights">${PH_RIGHTS.map(([k, name]) => `<label><span>${name}</span><span class="switch"><input type="checkbox" data-right="${k}" ${on.includes(k) ? "checked" : ""}><span></span></span></label>`).join("")}</div>`;
const phCan = p => { const has = PH_RIGHTS.filter(r => p.rights.includes(r[0])).length; return (has === 5 ? "All five standing permissions" : !has ? "Can only send files, after asking" : `${has} of 5 things allowed`) + (p.rights.includes("files") || !has ? "." : ". Asks before it sends a file."); };
function phFile(f, out) {
  const pct = f.size ? Math.min(100, (f.done || 0) / f.size * 100) : 0, many = PH.s.phones.length > 1, who = many ? phName(f.phone) + ", " : "";
  const note = { waiting: `Press Save on ${esc(phName(f.phone))}`, done: esc(`${who}${ago(f.at)}, ${fmtB(f.size)}`), stopped: "Stopped", failed: "Didn't arrive. Send it again from the phone.", gone: "That file isn't there any more" }[f.state];
  return `<div class="ph-r"><span class="ap-ic">${phIcon(f.name)}</span><div class="n"><b data-tip="${esc(f.name)}">${esc(f.name)}</b>${f.state === "moving" ? `<span class="st-track" role="progressbar" aria-label="${esc(f.name)}" aria-valuenow="${Math.round(pct)}"><i style="width:${pct}%"></i></span>` : `<small>${note}</small>`}</div>${f.state === "moving" ? phBtn("halt", "Stop", "sm ghost", f.id) : f.state === "waiting" ? phBtn("halt", "Take back", "sm ghost", f.id) : !out && f.state === "done" ? phBtn("show", "Show", "sm ghost", f.id) : ""}</div>`;
}
function phMain() {
  const s = PH.s, to = phTo(), q = s.ask?.kind === "receive" ? s.ask : null, rows = (a, out, none) => a.slice(0, 4).map(f => phFile(f, out)).join("") || `<p class="ph-none">${none}</p>`;
  const put = (el, html) => {
    const ae = document.activeElement, keep = ae && el.contains(ae) && ae.dataset.do ? [ae.dataset.do, ae.dataset.id || ""] : null;
    setVal(el, html);
    if (keep && !el.contains(document.activeElement)) $$("[data-do]", el).find(b => b.dataset.do === keep[0] && (b.dataset.id || "") === keep[1])?.focus({ preventScroll: true });
  };
  put($("#ph-out"), `<h2>${s.phones.length > 1 ? `<button data-do="to" aria-haspopup="menu">To ${esc(to.name)}${icon("chev")}</button>` : `To ${esc(to.name)}`}</h2><p>Drop files anywhere here</p>${phBtn("pick", "Choose files", "primary")}`);
  put($("#ph-in"), q ? `<h2>${esc(q.name)} wants to send ${q.files === 1 ? "a file" : `${q.files} files`}</h2><p>${q.files === 1 ? esc(q.first) + ", " : ""}${fmtB(q.size)}</p><div>${phBtn("yes", "Accept", "ph-yes")}${phBtn("no", "Refuse", "ph-no")}</div>`
    : `<h2>To this PC</h2><p>${s.ready ? "Send from the phone, and it lands in " + esc(s.folder) : esc(phWhy()[0])}</p>${!s.ready && s.why === "public" ? phBtn("network", "Open network settings", "ph-yes") : ""}`);
  $("#ph-in").classList.toggle("asks", !!q);
  put($("#ph-outs"), rows(s.out, true, "Nothing sent yet.")); put($("#ph-ins"), rows(s.in, false, "Nothing has arrived yet."));
  const live = s.slides;
  const remote = live ? `<div class="ph-r"><div class="n"><b>Presentation remote · ${esc(phName(live.owner))}</b><small>${esc(live.name)} · Stops after two minutes without a slide change</small></div>${phBtn("endSlides", "Stop remote", "sm ghost", live.grant)}</div>` : s.ready ? `<p class="tr-note">To present, open one saved PowerPoint deck as read-only, start the full show, then choose Present on a connected phone’s row.</p>` : "";
  put($("#ph-list"), remote + s.phones.map(p => `<div class="ph-r"><span class="ap-ic">${icon("phone")}</span><div class="n"><b>${esc(p.name)}</b><small>${p.here ? "Connected" : "Away"}. ${phCan(p)}</small></div>${!live && s.ready ? phBtn("slides", "Present…", "sm ghost", p.id) : ""}${phBtn("edit", "Change", "sm ghost", p.id)}</div>`).join(""));
}
const phWhy = () => ({ public: ["Windows calls this network public, so phones can't connect.", "If this is your home network, open network settings, choose your connection, and pick Private network. Lanes carries on by itself."],
  none: ["This PC isn't on a home network right now.", "Join your home Wi-Fi or plug in its cable. Lanes carries on by itself."], taken: ["Another program is using the phone page's place.", "Restart the PC, then open Lanes first."],
  failed: ["Windows didn't let Lanes open the page.", "Turn it off and on again."] }[PH.s.why] || ["Opening the page…", ""]);
function phWork(html, key) {  // built once for each step, so switches and focus stay put
  const w = $("#ph-work"); if (w.dataset.key === key) return false;
  w.dataset.key = key; w.innerHTML = html;
  const sc = w.closest?.(".scroll");
  if (sc) sc.scrollTop = 0; else w.scrollTop = 0;
  return true;
}
function phDraw() {
  const s = PH.s; if (!s) return;
  const pair = s.ask?.kind === "pair" ? s.ask : null, edit = s.phones.find(p => p.id === PH.edit);
  const work = pair ? "pair" : !s.on ? "first" : edit ? "edit" : PH.work === "add" || !s.phones.length ? "add" : "";
  $("#ph-body").hidden = !!work; $("#ph-work").hidden = !work;
  if (tab === "phone") $("#place-title").textContent = { pair: "Let this phone in?", edit: edit?.name }[work] || "Phone";
  if (work !== "add") PH.code = null;
  if (!work) { $("#ph-work").dataset.key = ""; return phMain(); }
  if (work === "first") return phWork(`<div class="tr-first"><p>Send files between this PC and your phone, and run the PC from the sofa. Your phone opens a page in its own browser, so there's nothing to install on it.</p>
    <ul><li><b>Only at home</b>Files go straight across your home network and are never uploaded. It doesn't work from outside.</li><li><b>You let each phone in</b>A phone needs a code from this page and your yes. No phone can open your folders, install anything or change Windows.</li>
    <li><b>Windows Firewall may ask once</b>It calls Lanes Python. Allow private networks only, or phones can't connect.</li></ul><div class="ap-go">${phBtn("on", "Turn on", "primary")}${phBtn("later", "Not now")}</div></div>`, "first");
  if (work === "pair") return phWork(`<div class="ph-ask"><p>${esc(pair.name)} typed the right code. Choose what it may do, then let it in. You can change this later.</p>${phSwitches(["state", "mode", "sound", "downloads"])}<div class="ap-go">${phBtn("let", "Let it in", "primary")}${phBtn("no", "Refuse")}</div><p class="tr-note">Not your phone? Press Refuse. Nothing has been shared with it.</p></div>`, "pair" + pair.id);
  if (work === "edit") {
    if (phWork(`<div class="ph-ask"><p>What this phone can do. Turn something off and it leaves the phone's screen.</p>${phSwitches(edit.rights)}<div class="ap-go">${phBtn("back", "Done", "primary")}${phBtn("rename", "Rename")}${phBtn("remove", "Remove")}</div></div>`, "edit" + edit.id)) {
      $("#ph-work [data-right]").focus({ preventScroll: true });
    } else if (!PH.savingRight) {
      $$("#ph-work [data-right]").forEach(c => { c.checked = edit.rights.includes(c.dataset.right); });
    }
    return;
  }
  if (!s.ready) { const [a, b] = phWhy(); return phWork(`<div class="tr-first"><h1 class="ph-h">${a}</h1><p>${b}</p><div class="ap-go">${s.why === "public" ? phBtn("network", "Open network settings", "primary") : ""}${phBtn("off", "Turn off")}</div></div>`, "why" + s.why); }
  if (!PH.code) { phWork(`<p>Getting a code…</p>`, "code"); return phCode(); }
  const c = PH.code;
  if (!c?.code) { PH.code = null; return phWork(`<p>Couldn't get a code. Try again.</p><div class="ap-go">${s.phones.length ? phBtn("back", "Back") : phBtn("off", "Turn off")}</div>`, "nocode"); }
  phWork(`<div class="ph-add"><div><h1 class="ph-h">Point your phone's camera here</h1><p>It opens a page on your phone. The phone warns you the first time, because the page comes from your own PC and not from a company. Choose Advanced or Show details, then carry on.</p>
    <dl><div><dt>Or open this address</dt><dd>${esc(c.address)}</dd></div><div><dt>and type this code</dt><dd class="ph-code">${c.code.slice(0, 4)} ${c.code.slice(4)}</dd></div></dl><p class="tr-note" id="ph-left"></p><div class="ap-go">${s.phones.length ? phBtn("back", "Back") : phBtn("off", "Turn off")}</div></div>
    <div class="ph-qr"><svg viewBox="0 0 29 29" shape-rendering="crispEdges" role="img" aria-label="Code for your phone's camera"><path d="${esc(c.qr)}"/></svg></div></div>`, "add" + c.code);
  const left = Math.round((PH.left - Date.now()) / 1000);
  if (left < 1) {
    if (Date.now() - (PH.codeAt || 0) >= 1500) { PH.code = null; return phCode(); }
    $("#ph-left").textContent = "Getting a fresh code…";
    return;
  }
  $("#ph-left").textContent = `The phone must be on your home Wi-Fi. This code works once, for ${left > 90 ? `${Math.ceil(left / 60)} minutes` : `${left} seconds`}.`;
}
let phGetting = false;
async function phCode() { if (phGetting) return; phGetting = true; try { PH.code = await call("phone_code"); PH.codeAt = Date.now(); PH.left = PH.codeAt + Math.max(0, (PH.code?.seconds || 0) * 1000 - 5000); } finally { phGetting = false; } if (PH.code) phDraw(); }
const loadPhone = pagePoll("phone", 1500, () => call("phone_state"), s => {
  const had = PH.s?.phones.length || 0; PH.s = s;
  if (s.phones.length > had && PH.work === "add") PH.work = "";
  phDraw(); return s.on;
});
const phSend = async paths => { if (!PH.s?.phones.length) return toast("Add a phone first."); const why = await call("phone_send", phTo().id, paths); if (why) toast(why, 5000); loadPhone(); };
const phRights = () => $$("#ph-work [data-right]").filter(e => e.checked).map(e => e.dataset.right);
const phDo = {
  on: async () => { PH.work = "add"; await call("phone_switch", true); }, later: () => goTab("overview"), add: () => { PH.work = "add"; }, back: () => { PH.work = PH.edit = ""; },
  off: async () => { PH.work = PH.edit = ""; await call("phone_switch", false); }, network: () => call("phone_network"),
  pick: async () => { const why = await call("phone_pick", phTo().id); if (why) toast(why, 5000); },
  let: async () => { const ask = PH.s?.ask; if (!ask) return; const n = ask.name; if (await call("phone_answer", ask.id, phRights())) { PH.work = ""; toast(`${n} is in.`); } else toast("The phone stopped waiting. Press Connect on it again."); },
  yes: async () => { const ask = PH.s?.ask; if (!ask) return; if (!await call("phone_answer", ask.id, true)) toast("The phone stopped waiting."); }, no: () => { const ask = PH.s?.ask; if (ask) return call("phone_answer", ask.id, false); },
  halt: b => call("phone_halt", b.dataset.id), edit: b => { PH.edit = b.dataset.id; },
  show: async b => { const why = await call("phone_show", b.dataset.id); if (why) toast(why); }, clear: () => call("phone_clear"),
  async slides(b) {
    const owner = b.dataset.id, name = phName(owner);
    const r = await call("phone_slides", "prepare", owner, "", "");
    if (!r?.grant) return toast(r?.why || "Couldn't find PowerPoint.", 6000);
    const options = ["A · Thumb pad (numbers only)", "B · Speaker cues (notes and titles)", "C · Slide grid (all titles and jump)"];
    const answer = await modal({ title: `Allow ${name} to change slides?`, body: `Only “${r.name}” (${r.count} slides). Stop on either device. Access ends after two minutes without a slide change. Only share notes with a phone you trust.`,
      fields: [{ type: "select", label: "What the phone can see", options }], ok: "Allow once" });
    const layout = answer && ["pad", "cues", "grid"][options.indexOf(answer[0])];
    const result = await call("phone_slides", layout ? "approve" : "stop", owner, r.grant, layout || "");
    if (layout) toast(result?.ok ? "Remote enabled. Refresh the phone page if the controls are missing." : result?.why || "Remote unavailable.");
  },
  async endSlides(b) {
    const live = PH.s.slides;
    if (live && live.grant === b.dataset.id) await call("phone_slides", "stop", live.owner, live.grant, "");
  },
  async rename() { const p = PH.s?.phones.find(x => x.id === PH.edit); if (!p) return; const r = await modal({ title: "Rename this phone", fields: [{ label: "Name", value: p.name }], ok: "Rename" }); if (r && !await call("phone_rename", p.id, r[0])) toast("Use up to 40 letters, numbers and spaces."); },
  async remove() { const p = PH.s?.phones.find(x => x.id === PH.edit); if (!p) return; if (!await modal({ title: `Remove ${p.name}?`, body: "It can't connect any more, and its list here is cleared. Files that already arrived stay.", ok: "Remove", danger: true })) return; await call("phone_remove", p.id); PH.edit = ""; },
};
$("#v-phone").addEventListener("click", e => {
  const b = e.target.closest("[data-do]"); if (!b) return;
  if (b.dataset.do === "to") return popMenu(b, PH.s.phones.map(p => ({ label: p.name, on: p.id === phTo().id, run: () => { PH.to = p.id; phDraw(); } })));
  busy(b, async () => { await phDo[b.dataset.do](b); await loadPhone(); phDraw(); });
});
$("#v-phone").addEventListener("change", async e => {
  if (!e.target.dataset.right || !PH.edit) return;
  const box = e.target; box.disabled = true; PH.savingRight = true;
  try { await call("phone_allow", PH.edit, phRights()); }
  catch { /* call already showed the error */ }
  finally { box.disabled = false; PH.savingRight = false; await loadPhone(); phDraw(); }
});
