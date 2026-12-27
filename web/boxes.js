/* Desktop boxes (Monitors tab). Uses app.js' helpers. */
let BX = null, bxRev = 0;
const BX_KIND = { folder: "Folder", note: "Note", todo: "To-do", clock: "Clock" };
async function loadBoxes() { const mine = ++bxRev, r = await call("boxes"); if (mine !== bxRev) return; BX = r; renderBoxes(); }
function renderBoxes() {
  const r = BX; if (!r || !Array.isArray(r.list)) return;
  const n = r.list.length;
  $("#bx-on").checked = r.on;
  $("#bx-on").disabled = !n;
  $("#bx-sub").textContent = !n ? "" : r.paused ? "Away while you play" : r.on ? "On your desktop, behind your windows" : "Off";
  $("#bx-body").innerHTML = (r.error ? `<div class="small bad">${esc(r.error)}</div>` : "")
    + (n ? r.list.map(b => `<div class="tn-row"><div class="st-n"><b>${esc(b.title)}</b> <span class="muted small">${BX_KIND[b.kind]}</span>
        ${b.path ? `<div class="muted small">${esc(b.path)}${b.missing ? " · not here right now" : ""}</div>` : ""}</div>
        <button class="btn sm ghost" data-bx-name="${esc(b.id)}">Rename</button><button class="btn sm ghost" data-bx-gone="${esc(b.id)}">Remove</button></div>`).join("")
      : `<div class="muted small">Keep a folder, a note, a to-do list or the time on your desktop. Boxes stay behind your windows, remember their place for each set of screens, and close while you play.</div>`)
    + `<div class="bx-add"><button class="btn sm" data-bx-add="folder">Add a folder</button><button class="btn sm" data-bx-add="note">Add a note</button><button class="btn sm" data-bx-add="todo">Add a to-do list</button><button class="btn sm" data-bx-add="clock">Add a clock</button></div>`
    + (n ? `<div class="muted small pc-foot">Drag a box by its name, and size it from its bottom corner. A folder box only shows the folder: your files stay where they are.</div>` : "");
}
async function boxDo(what, ...a) {
  const why = await call(what, ...a);
  if (why) toast(why, 4500);
  await loadBoxes();
  return !why;
}
$("#bx-on").onchange = async e => {
  const box = e.target; box.disabled = true;
  try { await boxDo("boxes_on", box.checked); }
  catch { await loadBoxes(); }
  finally { box.disabled = !BX?.list?.length; }
};
$("#bx-body").addEventListener("click", e => {
  const btn = e.target.closest("button"), d = btn?.dataset; if (!d) return;
  busy(btn, async () => {
    if (d.bxAdd) {
      let path = "";
      if (d.bxAdd === "folder" && !(path = await call("pick_folder"))) return;
      if (await boxDo("box_add", d.bxAdd, "", path)) toast(BX.paused ? "Added. It appears when your game's mode is off." : "Added to your desktop.");
      return;
    }
    const b = BX.list.find(x => x.id === (d.bxName || d.bxGone)); if (!b) return;
    if (d.bxName) {
      const v = await modal({ title: "Rename this box", ok: "Rename", fields: [{ label: "Name", value: b.title }] });
      if (v) await boxDo("box_rename", b.id, v[0]);
      return;
    }
    const body = b.kind === "folder" ? "Only the box goes. The folder and its files stay." : b.filled ? "What you wrote in it is deleted too. This can't be undone." : "";
    if (await modal({ title: `Remove ${b.title}?`, body, ok: "Remove", danger: b.filled })) await boxDo("box_remove", b.id);
  });
});
