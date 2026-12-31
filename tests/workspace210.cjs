/* Windows Chromium smoke test with a disposable profile and a mocked desktop bridge. */
const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const { once } = require("node:events");
const fs = require("node:fs/promises");
const os = require("node:os");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { setTimeout: delay } = require("node:timers/promises");

async function until(read) {
  for (let attempt = 0; attempt < 100; attempt++) {
    const result = await read();
    if (result) return result;
    await delay(100);
  }
  throw new Error("Timed out waiting for the Workspace UI");
}

function commands(socket, timeoutMs = 5000) {
  let id = 0;
  return (method, params = {}) => new Promise((resolve, reject) => {
    const seq = ++id;
    const timeout = setTimeout(() => fail("Timeout"), timeoutMs);
    function cleanup() {
      clearTimeout(timeout);
      socket.removeEventListener("message", reply);
      socket.removeEventListener("close", closed);
    }
    function fail(reason) {
      cleanup();
      reject(new Error(reason + " during " + method));
    }
    function closed() { fail("Disconnected"); }
    function reply(event) {
      const message = JSON.parse(event.data);
      if (message.id !== seq) return;
      cleanup();
      if (message.error) reject(new Error(message.error.message));
      else resolve(message.result);
    }
    socket.addEventListener("message", reply);
    socket.addEventListener("close", closed);
    try { socket.send(JSON.stringify({ id: seq, method, params })); }
    catch (error) { fail(error.message); }
  });
}

async function test() {
  const stalled = Object.assign(new EventTarget(), {send() {}});
  await assert.rejects(commands(stalled, 20)("Runtime.evaluate"), /Timeout during Runtime.evaluate/);
  const chrome = process.env.LANES_WORKSPACE_BROWSER ||
    "C:/Program Files/Google/Chrome/Application/chrome.exe";
  await fs.access(chrome);
  const tmp = await fs.realpath(os.tmpdir());
  const profile = await fs.realpath(await fs.mkdtemp(path.join(tmp, "lanes-workspace-browser-")));
  assert.equal(path.dirname(profile), tmp);
  const browser = spawn(chrome, ["--headless=new", "--no-first-run", "--no-default-browser-check",
    "--disable-background-networking", "--disable-sync", "--disable-component-update",
    "--disable-gpu", "--remote-debugging-port=0", "--user-data-dir=" + profile, "about:blank"],
    { windowsHide: true, stdio: "ignore" });
  const stopped = once(browser, "exit");
  let socket;
  let send;
  try {
    const port = await until(async () => {
      try { return (await fs.readFile(path.join(profile, "DevToolsActivePort"), "utf8")).split(/\r?\n/)[0]; }
      catch (error) { if (error.code !== "ENOENT") throw error; }
    });
    const targets = await (await fetch("http://127.0.0.1:" + port + "/json/list", {signal: AbortSignal.timeout(5000)})).json();
    socket = new WebSocket(targets.find(target => target.type === "page").webSocketDebuggerUrl);
    await once(socket, "open", {signal: AbortSignal.timeout(5000)});
    send = commands(socket);
    const read = async expression => {
      const response = await send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true });
      assert.ok(!response.exceptionDetails, response.exceptionDetails?.exception.description);
      return response.result.value;
    };
    async function click(selector) {
      let point;
      try {
        point = await until(() => read("(() => {const el = document.querySelector(" + JSON.stringify(selector) +
          "); if (!el) return null; el.scrollIntoView({block:'center', behavior:'instant'}); " +
          "const r = el.getBoundingClientRect(), x = r.x+r.width/2, y = r.y+r.height/2; " +
          "return el.contains(document.elementFromPoint(x,y)) ? {x,y} : null;})()"));
      } catch {
        throw new Error("Could not click " + selector);
      }
      for (const type of ["mousePressed", "mouseReleased"]) {
        await send("Input.dispatchMouseEvent", { ...point, type, button: "left", clickCount: 1 });
      }
    }
    const action = name => '[data-workspace210="' + name + '"]';
    await send("Network.enable");
    await send("Network.setBlockedURLs", { urls: ["http://*", "https://*"] });
    const page = pathToFileURL(path.join(__dirname, "../web/index.html")).href;
    await send("Page.navigate", { url: page });
    await until(() => read('document.readyState === "complete" && !!window.Lanes210_workspace'));
    assert.equal(await read('!!$(".workspace210-entry")'), false);
    await read(String.raw`
      window.workspaceCalls = [];
      const pickedApp = {id:"app", path:"C:\\Local Apps\\Editor.exe", picked:true};
      let rows = [{id:"restored", revision:"original", name:"Restored", layout:"", mode:"",
                   apps:[{...pickedApp, picked:false}]}];
      window.pywebview = {api:{
        workspace210_state:async () => ({workspaces:rows, layouts:[{id:"desk", name:"Desk"}],
                                         modes:["Focus"], app_limit:8, workspace_limit:24}),
        workspace210_pick:async () => pickedApp,
        workspace210_save:async data => {
          workspaceCalls.push(["save", data]);
          rows = [...rows, {...data, id:"new", revision:"saved", apps:[pickedApp]}];
        },
        workspace210_remove:async id => {rows = rows.filter(row => row.id !== id);},
        workspace210_launch:async (...args) => {workspaceCalls.push(["launch", ...args]); return "Launch complete.";},
        log_error:() => {}
      }};
      window.dispatchEvent(new Event("pywebviewready"));
    `);
    assert.equal(await read('!!$(".workspace210-entry") && !!window.Worksets'), true);
    await click('[data-ws="All tools"]');
    await click(".workspace210-entry button");
    await until(() => read('!!$(".workspace210-item")'));
    assert.equal(await read('!!$("[data-workspace210=launch]")'), false);
    assert.deepEqual(await read("workspaceCalls"), []);

    await click(action("new"));
    await click(action("pick"));
    await until(() => read('$(".workspace210-apps")?.textContent.includes("Editor.exe")'));
    await read(String.raw`
      $(".workspace210-dialog input").value = "<b>Writing</b>";
      $(".workspace210-dialog [name=layout]").value = "desk";
      $(".workspace210-dialog [name=mode]").value = "Focus";
    `);
    await click(".workspace210-dialog button[type=submit]");
    await until(() => read('!!$("[data-workspace210=launch]")'));
    assert.equal(await read('$(".workspace210-dialog form") === null && !$(".workspace210-item h3 b")'), true);
    assert.equal(await read("workspaceCalls[0][1].name"), "<b>Writing</b>");
    await read('$("[data-workspace210=launch]").click()');
    assert.equal(await read("workspaceCalls.length"), 1);
    await click(action("launch"));
    await until(() => read('$(".workspace210-dialog [role=status]").textContent === "Launch complete."'));
    assert.deepEqual(await read("workspaceCalls[1]"), ["launch", "new", "saved", false]);
    await click(action("close"));
    await click('[data-ws="All tools"]');
    await click(".workspace210-entry button");
    await click(action("layout"));
    await until(() => read("workspaceCalls.length === 3"));
    assert.deepEqual(await read("workspaceCalls[2]"), ["launch", "new", "saved", true]);
    await click(action("close"));
    assert.equal(await read('$(".workspace210-bg") === null'), true);
    await read('rows.push({...rows[1], id:"other", revision:"other-revision", name:"Second"})');
    await click('[data-ws="All tools"]');
    await click(".workspace210-entry button");
    await click('[data-workspace210-id="other"] ' + action("launch"));
    await until(() => read('document.querySelectorAll("[data-workspace210=layout]").length === 2'));
    await click(action("close"));
    await read(String.raw`
      $(".workspace210-entry").remove();
      const pickedFolder = {id:"folder", path:"C:\\Notes & Drafts", picked:true};
      rows = [{id:"layout-only", revision:"layout-revision", name:"Desk only", layout:"desk", mode:"", apps:[], devices:["saved-one","saved-two"]}];
      Object.assign(pywebview.api, {
        workspace210_state:async () => ({workspaces:rows, layouts:[{id:"desk", name:"Desk"}],
          modes:["Focus"], app_limit:8, workspace_limit:24, folder_limit:8, device_limit:16}),
        workspace210_save:async data => {
          workspaceCalls.push(["savePlus", data]);
          rows.push({...data, id:"plus", revision:"plus-revision", apps:[], folders:[pickedFolder]});
        },
        workspace220_pick_folder:async () => pickedFolder,
        workspace220_restore:async (...args) => {
          workspaceCalls.push(["restore", ...args]);
          return "Restore complete.";
        },
        device_choices220:async () => [{id:"test-device", label:"<b>Test device</b>"}]
      });
      window.dispatchEvent(new Event("pywebviewready"));
    `);
    await click('[data-ws="All tools"]');
    assert.equal(await read('$(".workspace210-entry button").textContent'), "Workspace Plus");
    await click(".workspace210-entry button");
    await click(action("edit"));
    const missing = await read('$$(".workspace210-dialog input[name=device]:checked").map(box => box.labels[0].textContent.trim())');
    assert.deepEqual(missing, ["Unavailable device · saved-one", "Unavailable device · saved-two"]);
    await click(action("cancel"));
    await click(action("preview"));
    const submit = ".workspace210-dialog button[type=submit]";
    assert.equal(await read(`$('${submit}').hidden`), true);
    await click('.workspace210-dialog [name=layout]');
    assert.equal(await read(`$('${submit}').hidden`), false);
    await click(action("cancel"));
    assert.equal(await read('!$(".workspace210-dialog form")'), true);
    await click(action("new"));
    await click(action("pickfolder"));
    await until(() => read('$(".workspace210-folders")?.textContent.includes("Notes & Drafts")'));
    await read('$(".workspace210-dialog [name=name]").value = "My workspace"');
    await read('$(".workspace210-dialog [name=layout]").value = "desk"');
    await read('$(".workspace210-dialog [name=mode]").value = "Focus"');
    assert.equal(await read('!$(".workspace210-dialog fieldset b")'), true);
    await click('.workspace210-dialog [name=device]');
    await click(submit);
    await until(() => read('!!$("[data-workspace210-id=plus]")'));
    const savedPlus = await read('workspaceCalls.find(call => call[0] === "savePlus")[1]');
    assert.deepEqual(savedPlus.folders, ["folder"]);
    assert.deepEqual(savedPlus.devices, ["test-device"]);
    await click('[data-workspace210-id="plus"] ' + action("preview"));
    assert.equal(await read('$$(".workspace210-dialog input:checked").length'), 0);
    await click('.workspace210-dialog [name=layout]');
    await click(submit);
    await until(() => read('$(".workspace210-dialog [role=status]").textContent === "Restore complete."'));
    assert.deepEqual(await read('workspaceCalls.at(-1)'), ["restore", "plus", "plus-revision",
                                                            {layout:true, mode:false}]);
    assert.equal(await read('!$(".workspace210-dialog form")'), true);
    await click(action("close"));
    console.log("Workspace and Workspace Plus UI passed");
  } finally {
    if (socket?.readyState === WebSocket.OPEN && send) {
      await Promise.race([send("Browser.close").catch(() => {}), delay(500)]);
    }
    socket?.close();
    await Promise.race([stopped, delay(2000)]);
    if (browser.exitCode === null) {
      browser.kill();
      await stopped;
    }
    await fs.rm(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 });
  }
}

test().catch(error => { console.error(error); process.exitCode = 1; });
