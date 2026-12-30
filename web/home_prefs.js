// Home shortcuts are local preferences. Only registered tools can become pins.
window.HomePrefs = (() => {
  const key = "lanes-home-extras";
  const modes = [
    ["quick", "Quick actions", "Open everyday tools · Default"],
    ["status", "Live status", "See transfers, backups, GPU and displays"],
    ["pins", "Custom pins", "Choose three Home shortcuts"]
  ];
  const defaults = ["Focus timer", "Screen recorder", "Screenshots"];
  const tools = ALL.map(([name]) => name).sort((a, b) => a.localeCompare(b));
  const knownMode = value => modes.some(([id]) => id === value);
  const validPins = list => Array.isArray(list) && list.length === 3 &&
    new Set(list).size === 3 && list.every(name => tools.includes(name));

  let saved;
  try { saved = JSON.parse(localStorage.getItem(key)); } catch {}
  let mode = knownMode(saved?.mode) ? saved.mode : "quick";
  let pins = validPins(saved?.pins) ? saved.pins : defaults;
  const field = document.createElement("fieldset");
  field.id = "home-extras-choices";
  field.className = "utility-choices";
  field.innerHTML = "<legend>Home extras</legend>" + modes.map(([id, title, hint], index) =>
    `<button type="button" data-home-mode="${id}"><b>${"ABC"[index]} · ${title}</b><small>${hint}</small></button>`
  ).join("");
  const buttons = Array.from(field.querySelectorAll("button"));
  const selects = defaults.map((_, index) => {
    const label = document.createElement("label");
    label.textContent = "Pin " + (index + 1);
    const select = document.createElement("select");
    select.className = "field";
    select.style.cssText = "display:block; width:100%; margin-top:6px";
    for (const name of tools) select.add(new Option(name, name));
    label.append(select);
    field.append(label);
    select.onchange = () => {
      const next = pins.slice();
      next[index] = select.value;
      save(mode, next);
    };
    return select;
  });
  document.getElementById("workspace-choices").after(field);

  function draw() {
    for (const b of buttons) b.setAttribute("aria-pressed", String(b.dataset.homeMode === mode));
    selects.forEach((select, index) => {
      select.parentElement.hidden = mode !== "pins";
      select.value = pins[index];
      for (const option of select.options) {
        option.disabled = option.value !== pins[index] && pins.includes(option.value);
      }
    });
  }
  function save(nextMode, nextPins) {
    if (!knownMode(nextMode) || !validPins(nextPins)) return draw();
    try {
      localStorage.setItem(key, JSON.stringify({mode: nextMode, pins: nextPins}));
    } catch {
      draw();
      toast("Could not save Home extras.");
      return;
    }
    mode = nextMode;
    pins = nextPins;
    draw();
    window.dispatchEvent(new Event("home-prefs-change"));
  }
  for (const b of buttons) b.onclick = () => save(b.dataset.homeMode, pins);
  function edit() {
    shellGo("settings");
    openSection("Page layouts");
    field.scrollIntoView({block:"center"});
    (mode === "pins" ? selects[0] : buttons[2]).focus({preventScroll:true});
  }
  draw();
  return {mode: () => mode, pins: () => pins.slice(), edit};
})();
