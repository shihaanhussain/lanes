const assert = require("node:assert/strict");
const {period,records,shortcuts} = require("../web/productivity.js");
const rule={enabled:true,light:"07:00",dark:"19:00"};
for(const [hour,minute,expected] of [[6,59,"dark"],[7,0,"light"],[18,59,"light"],[19,0,"dark"],[0,0,"dark"]]){
  const date=new Date(2026,0,1,hour,minute);
  assert.equal(period(rule,date),expected);
  assert.notEqual(period({...rule,light:"19:00",dark:"07:00"},date),expected);
}
for(const invalid of [null,{}, {...rule,light:"24:00"}, {...rule,dark:"07:00"}, {...rule,enabled:false}])assert.equal(period(invalid),null);
// The header override also expires when the next boundary is tomorrow.
{
  const {schedule,overrideSchedule}=require("../web/productivity.js");
  const Clock=Date;
  let time;
  global.Date=class extends Clock {
    constructor(...args){ super(...(args.length ? args : [time])); }
    static now(){return time;}
  };
  global.localStorage={getItem:()=>JSON.stringify(rule)};
  try {
    for (const [hour,day,next,expected] of [[12,1,19,"dark"],[23,2,7,"light"]]) {
      time=+new Clock(2026,0,1,hour);
      overrideSchedule(true);
      time=+new Clock(2026,0,day,next)-1;
      assert.equal(schedule(),null);
      ++time;
      assert.equal(schedule(),expected);
    }
  } finally { global.Date=Clock; delete global.localStorage; }
}
const row={key:"sig",text:"Line 1\nLine 2"};
assert.deepEqual(records([null,{},row,{...row,text:" "},{...row,key:"a".repeat(49)}]),[row]);
assert.equal(records(Array(101).fill(row)).length,100);

// Exercise the dialog with stand-ins for DOM, storage and clipboard. No desktop APIs.
async function testShortcuts() {
  let active, copied, writes = 0, blocked = false, closed = false;
  const node = () => ({
    value: "", children: [], attributes: {},
    setAttribute(name, value) { this.attributes[name] = value; },
    append(child) { this.children.push(child); },
    replaceChildren() { this.children = []; },
    focus() { active = this; },
  });
  const query = node(), key = node(), field = node(), list = node(), status = node();
  const undo = node(), remove = node(), save = node(), fresh = node(), close = node();
  const body = node(), title = node(), box = node();
  Object.assign(box, {
    showModal() { this.open = true; },
    close() { this.open = false; this.onclose(); },
    remove() { closed = true; },
  });
  const selectors = new Map([
    ["h3", title], ["[data-close]", close], [".pd-content", body], ["textarea", field],
    [".pd-list", list], ["[role=status]", status], ["[data-undo]", undo],
    ["[data-remove]", remove], ["[data-save]", save], ["[data-new]", fresh],
  ]);
  global.$ = selector => selectors.get(selector);
  global.$$ = (selector, root) => selector === "input" ? [query, key] : root.children;
  global.document = {
    body: node(),
    createElement: tag => tag === "dialog" ? box : Object.assign(node(), {children: [node(), node()]}),
  };
  Object.defineProperty(global, "navigator", {
    configurable: true,
    value: {clipboard: {writeText: async text => { copied = text; }}},
  });
  const original = [row, {key: "<other>", text: "Other text"}];
  let stored = JSON.stringify(original);
  global.localStorage = {
    getItem(name) { assert.equal(name, "lanes-text-shortcuts"); return stored; },
    setItem(name, value) {
      assert.equal(name, "lanes-text-shortcuts");
      if (blocked) throw new Error("Storage unavailable");
      writes++;
      stored = value;
    },
  };
  const fill = (name, text) => {
    key.value = name;
    field.value = text;
    field.oninput();
  };
  const contents = () => JSON.parse(stored);
  shortcuts();
  assert.match(body.innerHTML, /<button[^>]*data-undo hidden>Undo<\/button>/);
  assert.equal(active, query);
  assert.ok(undo.hidden && remove.hidden && save.disabled);
  assert.equal(writes, 0);
  assert.equal(list.children[1].children[1].attributes["aria-label"], "Copy <other>");

  query.value = " SIG ";
  query.oninput();
  query.onkeydown({key: "Enter", preventDefault() {}});
  await Promise.resolve();
  assert.equal(copied, row.text);
  assert.equal(writes, 0);

  list.children[0].children[0].onclick();
  assert.equal(active, key);
  fill("signature", "<b>Updated</b>\n");
  assert.ok(!save.disabled && !remove.hidden);
  save.onclick();
  assert.deepEqual(contents(), [{key: "signature", text: "<b>Updated</b>\n"}, original[1]]);
  assert.ok(!undo.hidden && save.disabled && remove.hidden);
  assert.equal(key.value + field.value + query.value, "");
  assert.equal(active, query);
  undo.onclick();
  assert.deepEqual(contents(), original);
  assert.equal(status.textContent, "Shortcut change undone.");
  assert.equal(active, query);
  assert.ok(undo.hidden);

  // Remove and restore a row in its original position, even after a failed write.
  list.children[1].children[0].onclick();
  remove.onclick();
  assert.deepEqual(contents(), [row]);
  blocked = true;
  undo.onclick();
  assert.deepEqual(contents(), [row]);
  assert.ok(!undo.hidden);
  assert.match(status.textContent, /could not be saved/);
  blocked = false;
  undo.onclick();
  assert.deepEqual(contents(), original);

  fill("new", "New text");
  save.onclick();
  assert.deepEqual(contents(), [{key: "new", text: "New text"}, ...original]);
  fill("draft", "Unsaved text");
  assert.ok(undo.hidden);
  fresh.onclick();
  undo.onclick();
  assert.deepEqual(contents(), original);

  fill("another", "Another text");
  save.onclick();
  stored = JSON.stringify([{key: "outside", text: "Saved from another window"}]);
  const before = writes;
  undo.onclick();
  assert.equal(writes, before);
  assert.match(status.textContent, /Reopen Text shortcuts/);
  close.onclick();
  assert.ok(closed && !box.open);
  shortcuts();
  assert.ok(undo.hidden);
  assert.equal(list.children[0].children[0].textContent, "outside");
  close.onclick();

  // Legacy arrays can have invalid entries before the 100th usable shortcut.
  const legacy = Array.from({length:100}, (_,i) => ({key:String(i),text:"item " + i}));
  stored = JSON.stringify([null, ...legacy]);
  shortcuts();
  assert.equal(list.children.length, 100);
  fill("extra", "Do not overwrite the last item");
  save.onclick();
  assert.match(status.textContent, /Limit of 100/);
  assert.deepEqual(contents(), [null, ...legacy]);
  list.children[99].children[0].onclick();
  remove.onclick();
  undo.onclick();
  assert.deepEqual(contents(), legacy);
  close.onclick();

  // Search limits apply after stripping pasted whitespace.
  stored = JSON.stringify(original);
  shortcuts();
  copied = null;
  query.value = " ".repeat(254) + "SIG";
  query.oninput();
  query.onkeydown({key:"Enter", preventDefault() {}});
  await Promise.resolve();
  assert.equal(copied, row.text);
  query.value = "";
  close.onclick();

  const count = writes;
  for (const unreadable of ['[{"key":"sig","text":"Line 1"}', "null", "{}", "blocked"]) {
    stored = unreadable;
    const get = localStorage.getItem;
    if (stored === "blocked") localStorage.getItem = () => { throw new Error("Blocked"); };
    shortcuts();
    assert.match(status.textContent, /could not be read/);
    fresh.onclick();
    fill("sig", "No replacement");
    assert.match(status.textContent, /could not be read/);
    assert.ok(save.disabled && undo.hidden);
    save.onclick();
    undo.onclick();
    assert.equal(writes, count);
    assert.equal(stored, unreadable);
    close.onclick();
    localStorage.getItem = get;
  }

  // Absence of the storage key is a valid first run.
  stored = null;
  shortcuts();
  fill("first", "First shortcut");
  assert.ok(!save.disabled);
  save.onclick();
  assert.deepEqual(contents(), [{key:"first", text:"First shortcut"}]);
  close.onclick();
}
testShortcuts().then(() => console.log("PASS schedule, shortcut limits, dialog controls, copy and undo"))
  .catch(error => { console.error(error); process.exitCode = 1; });
