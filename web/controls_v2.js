"use strict";
/* 1.41–1.46 UI controls wired cleanly onto window.pywebview.api without disturbing existing modules. */
const ControlsV2 = (() => {
  const byId = id => document.getElementById(id);
  const msg = (id, text) => { const el = byId(id); if (el) el.textContent = text; };
  const errText = e => (e && e.message) ? e.message : String(e || "Request failed.");
  const call = async (fn, ...args) => {
    const a = window.pywebview && window.pywebview.api;
    if (!a || typeof a[fn] !== "function") throw new Error("Lanes API unavailable.");
    return await a[fn](...args);
  };

  let driverBase = null;
  let writingSlot = false;
  const revs = {}, busyBtns = new WeakSet();
  const nextRev = k => (revs[k] = (revs[k] || 0) + 1);
  const isCur = (k, n) => revs[k] === n;
  const once = (btn, fn) => async (...a) => {
    if (!btn || btn.disabled || busyBtns.has(btn)) return;
    const focused = document.activeElement === btn;
    busyBtns.add(btn);
    btn.disabled = true;
    try { return await fn(...a); }
    finally {
      busyBtns.delete(btn);
      if (btn.dataset.v2Off !== "1") btn.disabled = false;
      if (focused && document.activeElement === document.body && !btn.disabled) btn.focus({ preventScroll: true });
    }
  };
  const setDis = (el, off) => { if (!el) return; el.dataset.v2Off = off ? "1" : ""; el.disabled = !!off || busyBtns.has(el); };

  // --- 1.41 Hardware controls -----------------------------------------------
  let gpuOptions = new Map(), fanTable = null;
  const draftKey = fn => "lanes.fanDraft.1." + JSON.stringify([fn.model, fn.temps]);
  function validLevels(levels, fn) {
    return Array.isArray(levels) && levels.length === 10 && levels.every((v, i) =>
      Number.isInteger(v) && v >= fn.minimum[i] && v <= 10 && (!i || v >= levels[i - 1]));
  }
  function savedLevels(fn) {
    try {
      const levels = JSON.parse(localStorage.getItem(draftKey(fn)));
      return validLevels(levels, fn) ? levels : null;
    } catch { return null; }
  }
  const fanInputs = () => [...document.querySelectorAll("#hw-fan-levels input")];
  function editedLevels() {
    const levels = fanInputs().map(i => Number(i.value));
    if (!fanTable?.custom || !validLevels(levels, fanTable)) {
      throw new Error("Enter ten whole levels in ascending order, from each minimum to 10. Equal levels are fine.");
    }
    return levels;
  }
  function fanDraft(save) {
    try {
      if (!fanTable?.custom || !fanTable.model) return;
      if (save) {
        localStorage.setItem(draftKey(fanTable), JSON.stringify(editedLevels()));
        setDis(byId("hw-fan-load"), false);
        msg("hw-fan-status", "Draft saved locally. Cooling unchanged.");
      } else {
        const levels = savedLevels(fanTable);
        if (!levels) throw new Error("No valid draft for this model and temperature table.");
        fanInputs().forEach((input, i) => { input.value = levels[i]; });
        msg("hw-fan-status", "Draft loaded. Review levels before applying.");
      }
    } catch (e) { msg("hw-fan-status", errText(e)); }
  }
  async function loadHardware() {
    const mine = nextRev("hw");
    try {
      const s = await call("hardware_summary");
      if (!isCur("hw", mine)) return;
      const ch = s.charge || {};
      const chStatus = byId("hw-charge-status");
      if (chStatus) {
        chStatus.textContent = ch.supported
          ? `Mode: ${ch.mode} (Conservation ${ch.conservation ? "on" : "off"} · Rapid ${ch.rapid ? "on" : "off"})`
          : "Firmware charge controls unavailable on this PC.";
      }
      for (const id of ["hw-charge-normal", "hw-charge-cons", "hw-charge-rapid"]) {
        setDis(byId(id), !ch.supported);
      }
      const chUndo = byId("hw-charge-undo"); if (chUndo) chUndo.hidden = !ch.undo;

      const kb = s.keyboard_light || {};
      const kl = byId("hw-kbd-level");
      if (kl) { kl.max = kb.max_level || 0; kl.disabled = !kb.supported; if (kb.supported) kl.value = kb.level; }
      setDis(byId("hw-kbd-apply"), !kb.supported);
      const ku = byId("hw-kbd-undo"); if (ku) ku.hidden = !kb.undo;
      msg("hw-kbd-status", kb.supported ? `Level ${kb.level} of ${kb.max_level}` : "Keyboard brightness not available on this PC.");

      const gs = s.gpu_switch || {};
      const mux = gs.gsync_pending ?? gs.gsync;
      const last = gs.mux_result && Date.now() / 1000 - gs.mux_result.t < 600 ? gs.mux_result : null;
      msg("hw-gpu-sw-status", !gs.supported ? (gs.reason || "Firmware GPU switching is not available.")
        : `Graphics: ${gs.gsync ? "Discrete GPU only (MUX)" : gs.igpu_label || "Hybrid"}`
          + (gs.gsync_pending !== null && gs.gsync_pending !== undefined
            ? ` · Restart Windows to switch to ${gs.gsync_pending ? "Discrete GPU only" : "Hybrid"}.` : "")
          + (last ? (last.ok ? " · The switch was applied." : " · The firmware did not apply the last switch.") : ""));
      const gm = byId("hw-gpu-mode");
      gpuOptions = new Map();
      const hasMux = gs.gsync === 0 || gs.gsync === 1;
      if (gs.supported && hasMux) gpuOptions.set("d", [null, 1]);
      if (gs.supported && Number.isInteger(gs.igpu)) {
        for (const value of [0, 1, 2]) gpuOptions.set("h" + value, [value, hasMux ? 0 : null]);
      } else if (gs.supported && hasMux) gpuOptions.set("h0", [null, 0]);
      if (gm) {
        gm.disabled = !gpuOptions.size;
        for (const opt of gm.options || []) opt.disabled = !gpuOptions.has(opt.value);
        if (gs.supported) gm.value = mux ? "d" : "h" + (gs.igpu ?? 0);
      }
      setDis(byId("hw-gpu-apply"), !gpuOptions.size);
      const gu = byId("hw-gpu-undo"); if (gu) gu.hidden = !gs.undo;

      const fn = s.fan || {};
      fanTable = fn;
      const canApply = fn.supported && fn.custom && fn.temps?.length === 10;
      const canDraft = canApply && fn.model;
      setDis(byId("hw-fan-save"), !canDraft);
      setDis(byId("hw-fan-load"), !canDraft || !savedLevels(fn));
      const fm = byId("hw-fan-mode");
      if (fm) { fm.disabled = !fn.supported; if (fn.supported) fm.value = String(fn.mode); }
      setDis(byId("hw-fan-mode-apply"), !fn.supported);
      const fmu = byId("hw-fan-mode-undo"); if (fmu) fmu.hidden = !fn.mode_undo;
      msg("hw-fan-status", fn.supported ? `${fn.mode_label} mode` +
        (fn.custom ? (canApply ? " · Applying a curve requires AC power." : " · Fan levels or temperature steps could not be verified.") : "")
        : (fn.reason || "Firmware fan control is not available."));
      const box = byId("hw-fan-levels");
      if (box) {
        box.textContent = "";
        if (fn.supported) {
          fn.levels.forEach((v, i) => {
            const lab = document.createElement("label"); lab.className = "small";
            lab.textContent = fn.temps && fn.temps.length === 10 ? `${fn.temps[i]}°` : `#${i + 1}`;
            const inp = document.createElement("input"); inp.className = "field num"; inp.type = "number";
            inp.min = fn.minimum[i]; inp.max = 10; inp.value = v; inp.style.width = "52px"; inp.disabled = !canApply;
            lab.appendChild(inp); box.appendChild(lab);
          });
        }
      }
      setDis(byId("hw-fan-apply"), !canApply);
      const fu = byId("hw-fan-undo"); if (fu) fu.hidden = !canApply || !fn.undo;

      const gf = s.gpu_fan || {};
      msg("hw-gpufan-status", gf.supported
        ? (gf.auto ? "Automatic" : "Manual") + " · Targets (not RPM): " + (gf.targets || []).map(t => t + "%").join(" / ")
          + " · GPU " + gf.temp + " °C · Restore auto at " + gf.limit + " °C or if temperature is lost."
        : (gf.reason || "Desktop GPU fan control unavailable."));
      const ack = byId("hw-gpufan-ack");
      if (ack) {
        ack.checked = false;
        ack.disabled = !gf.supported;
        ack.onchange = () => setDis(byId("hw-gpufan-apply"), !gf.supported || !ack.checked);
      }
      const pct = byId("hw-gpufan-pct");
      if (pct) { pct.min = gf.minimum ?? 30; pct.max = gf.maximum ?? 100; }
      setDis(pct, !gf.supported);
      setDis(byId("hw-gpufan-apply"), true);
      const gfUndo = byId("hw-gpufan-undo"); if (gfUndo) gfUndo.hidden = !gf.undo;
    } catch (e) {
      if (isCur("hw", mine)) msg("hw-charge-status", errText(e));
    }
  }

  async function setCharge(mode, undo = false) {
    try {
      await call("charge_mode", undo ? null : mode, undo);
      await loadHardware();
    } catch (e) {
      await loadHardware();
      msg("hw-charge-status", errText(e));
    }
  }

  async function setKeyboard(undo = false) {
    try {
      const level = undo ? null : parseInt(byId("hw-kbd-level")?.value || "0", 10);
      await call("keyboard_light_level", level, undo);
      await loadHardware();
    } catch (e) {
      msg("hw-kbd-status", errText(e));
    }
  }

  async function setGpuMode(undo = false) {
    try {
      if (undo) { await call("gpu_switch", null, null, true); }
      else {
        const args = gpuOptions.get(byId("hw-gpu-mode")?.value);
        if (!args) throw new Error("Choose an available graphics mode.");
        await call("gpu_switch", ...args, false);
      }
      await loadHardware();
    } catch (e) {
      msg("hw-gpu-sw-status", errText(e));
    }
  }

  async function setFanMode(undo = false) {
    try {
      await call("fan_mode", undo ? null : parseInt(byId("hw-fan-mode")?.value || "2", 10), undo);
      await loadHardware();
    } catch (e) {
      msg("hw-fan-status", errText(e));
    }
  }

  async function setFanLevels(undo = false) {
    try {
      const lv = undo ? null : editedLevels();
      await call("apply_fan_curve", lv, undo, { levels:fanTable.levels, temps:fanTable.temps });
      await loadHardware();
    } catch (e) {
      msg("hw-fan-status", errText(e));
    }
  }

  async function applyDesktopFan(undo = false) {
    try {
      const ack = byId("hw-gpufan-ack");
      if (!undo && (!ack?.checked || ack.disabled)) return;
      if (ack) ack.checked = false;
      setDis(byId("hw-gpufan-apply"), true);
      const pct = undo ? null : Number(byId("hw-gpufan-pct")?.value);
      await call("desktop_gpu_fan", pct, undo);
      await loadHardware();
    } catch (e) {
      await loadHardware();
      msg("hw-gpufan-status", errText(e));
    }
  }

  // --- 1.42 Mouse & keyboard programming ------------------------------------
  async function loadMouseButtons() {
    const mine = nextRev("mouseBtn");
    try {
      const r = await call("mouse_buttons");
      if (!isCur("mouseBtn", mine)) return;
      const box = byId("remap-list");
      if (!box) return;
      box.replaceChildren();
      if (!r.supported || !r.buttons.length) {
        box.textContent = "This mouse doesn't report remappable buttons to Lanes.";
        return;
      }
      for (const b of r.buttons) {
        const row = document.createElement("div");
        row.className = "toolrow";
        const lbl = document.createElement("span");
        lbl.className = "small";
        lbl.textContent = `${b.label} → ${b.remap_label}${b.protected ? " (protected)" : ""}`;
        row.append(lbl);
        if (b.remappable) {
          const sel = document.createElement("select");
          sel.className = "field";
          sel.setAttribute("aria-label", b.label);
          for (const target of r.buttons.filter(t => !t.protected)) {
            const opt = document.createElement("option");
            opt.value = String(target.cid);
            opt.textContent = target.label + (b.cid === target.cid ? " (default)" : "");
            opt.selected = target.cid === b.remap;
            sel.append(opt);
          }
          const btn = document.createElement("button");
          btn.className = "btn sm"; btn.textContent = "Apply";
          const change = async undo => {
            try {
              await call("mouse_buttons", b.cid, undo ? null : Number(sel.value), undo,
                {device:r.device, remap:b.remap});
              await loadMouseButtons();
            } catch (e) { msg("remap-status", errText(e)); }
          };
          const sync = () => setDis(btn, Number(sel.value) === b.remap || !r.buttons.some(t=>t.cid===b.remap && !t.protected));
          sel.onchange = sync; sync();
          btn.onclick = once(btn, () => change(false));
          row.append(sel, btn);
          if (b.undo) row.append(studioButton("Undo", () => change(true), "Undo " + b.label));
        }
        box.append(row);
      }
      msg("remap-status", `${r.buttons.length} button(s) read.`);
    } catch (e) {
      if (isCur("mouseBtn", mine)) msg("remap-status", errText(e));
    }
  }

  async function writeOnboardSlot(restore = false) {
    if (writingSlot) return;
    writingSlot = true;
    try {
      // The backend checks this exact displayed device against a fresh read.
      const lastOnboard = window.displayedOnboardProfile?.();
      if (!lastOnboard?.mode) throw new Error("Read onboard profiles first.");
      if (restore) {
        const r = await call("mouse_restore_slot", lastOnboard);
        msg("backup-result", `Restored onboard slot ${r.slot} from backup.`);
        return;
      }
      const slot = Number(byId("onboard-slot")?.value);
      if (!lastOnboard.enabled.includes(slot)) throw new Error("Choose an enabled onboard slot.");
      const dpi = byId("onboard-write-dpi")?.valueAsNumber;
      const hz = Number(byId("onboard-write-hz")?.value);
      if (!Number.isInteger(dpi) || !hz) throw new Error("Enter a whole DPI and select a polling rate.");
      const r = await call("mouse_write_slot", slot, lastOnboard, [dpi], 0, hz);
      msg("backup-result", `Wrote slot ${r.slot} (${dpi} DPI, ${hz} Hz). Backup saved: ${r.backup}`);
    } catch (e) {
      msg("backup-result", errText(e));
    } finally { writingSlot = false; }
  }

  const draft = [];
  let savedMacros = {}, runningMacro = false, lights = {};
  function studioButton(label,fn,aria=label){
    const b = document.createElement("button");
    b.className="btn sm"; b.textContent=label; b.setAttribute("aria-label",aria);
    b.onclick=once(b,fn); return b;
  }
  function describeStep(step){
    if(step.kind==="delay") return step.ms+" ms";
    return Array.from(byId("macro-action").options).find(o=>o.value===step.action)?.textContent || step.action;
  }
  function drawSteps(){
    window.lanesMacroDraft = draft.length > 0;
    const box=byId("macro-steps");
    box.replaceChildren();
    if(!draft.length) box.textContent="Add up to 16 actions and delays. Macros run only when you choose Run.";
    draft.forEach((step,i)=>{
      const row=document.createElement("div"), text=document.createElement("span");
      row.className="toolrow"; text.textContent=(i+1)+". "+describeStep(step);
      const move=delta=>{
        [draft[i+delta],draft[i]]=[draft[i],draft[i+delta]];drawSteps();
      };
      row.append(text);
      if(i>0) row.append(studioButton("Up",()=>move(-1),"Move step "+(i+1)+" up"));
      if(i+1<draft.length) row.append(studioButton("Down",()=>move(1),"Move step "+(i+1)+" down"));
      row.append(studioButton("Remove",()=>{draft.splice(i,1);drawSteps();},"Remove step "+(i+1)));
      box.append(row);
    });
    setDis(byId("macro-add"),draft.length>=16);
    setDis(byId("macro-wait"),draft.length>=16);
    setDis(byId("macro-save"),!draft.some(s=>s.kind==="action"));
  }
  function pushStep(wait){
    const ms=Number(byId("macro-delay").value);
    if(wait && (!Number.isInteger(ms)||ms<10||ms>5000)) return msg("macro-status","Use a delay of 10 to 5000 ms.");
    if(draft.length<16) draft.push(wait?{kind:"delay",ms}:{kind:"action",action:byId("macro-action").value});
    drawSteps();
  }
  async function editMacro(name="",steps=[],imported=false){
    if(draft.length && !await modal({title:"Replace the current draft?",body:"Unsaved steps will be lost.",ok:"Replace draft"})) return;
    byId("macro-name").value=name; draft.splice(0,draft.length,...steps); drawSteps();
    msg("macro-status",imported?"Preview only. Review the steps and choose Save macro to keep them.":"");
    byId("macro-name").focus();
  }
  async function importMacro(event){
    const file=event.target.files[0]; event.target.value="";
    if(!file) return;
    try {
      if(file.size>16384) throw Error("Choose a file up to 16 KiB.");
      const m=await call("preview_lanes_macro",await file.text());
      await editMacro(m.name,m.steps,true);
    } catch(e){ msg("macro-status",errText(e)); }
  }
  async function exportMacro(name,steps){
    try {
      const target=await window.showSaveFilePicker({suggestedName:"Lanes-macro.json"});
      const raw=JSON.stringify({format:"lanes-macro-v1",name,steps},null,2);
      await call("preview_lanes_macro",raw);
      const out=await target.createWritable();
      try { await out.write(raw); await out.close(); }
      catch(e){await out.abort().catch(()=>{});throw e;}
      msg("macro-status","Saved a portable macro file.");
    } catch(e){if(e.name!=="AbortError")msg("macro-status",errText(e));}
  }

  async function refreshMacros() {
    const mine = nextRev("macros");
    try {
      const data = await call("lanes_macros");
      if (!isCur("macros", mine)) return;
      const box = byId("macro-list");
      if (!box) return;
      box.replaceChildren();
      savedMacros=data;
      const keys = Object.keys(data);
      if (!keys.length) {
        box.textContent = "No saved macros yet.";
        return;
      }
      for (const name of keys) {
        const row = document.createElement("div");
        row.className = "toolrow";
        const lbl = document.createElement("span");
        lbl.textContent = `${name} (${data[name].length} step${data[name].length === 1 ? "" : "s"})`;
        const runBtn = document.createElement("button");
        runBtn.className = "btn sm"; runBtn.textContent = "Run";
        runBtn.onclick = once(runBtn, async () => {
          if(runningMacro) return;
          try {
            runningMacro=true; byId("macro-stop").hidden=false;
            msg("macro-status","Running "+name+"...");
            const ran = await call("run_lanes_macro", name);
            msg("macro-status", `Ran "${name}": ${ran.join(", ") || "done"}.`);
          } catch (e) { msg("macro-status", errText(e)); }
          finally {runningMacro=false;byId("macro-stop").hidden=true;}
        });
        const delBtn = document.createElement("button");
        delBtn.className = "link"; delBtn.textContent = "Delete";
        delBtn.onclick = once(delBtn, async () => {
          try {
            if(!await modal({title:"Delete this macro?",body:name,ok:"Delete",danger:true})) return;
            await call("lanes_macros", name, null, true);
            msg("macro-status", `Deleted macro "${name}".`);
            await refreshMacros();
          } catch (e) { msg("macro-status", errText(e)); }
        });
        row.append(lbl, runBtn, studioButton("Edit",()=>editMacro(name,data[name])),
          studioButton("Export",()=>exportMacro(name,data[name])),delBtn);
        box.append(row);
      }
    } catch (e) {
      if (isCur("macros", mine)) msg("macro-list", errText(e));
    }
  }

  function syncRGB(){
    const mode=byId("rgb-mode-name").value;
    const saved=lights[mode], select=byId("rgb-mode-dev");
    select.value=saved?.key||"";
    if(saved) byId("rgb-mode-color").value=saved.color;
    setDis(byId("rgb-mode-save"),!select.value);
    setDis(byId("rgb-mode-clear"),!saved);
    msg("rgb-mode-status",saved?(select.value?"Current colour "+saved.color:"Saved device is unavailable. Connect it and refresh."):"Choose a device to set its colour for "+mode+".");
  }
  async function discoverLights(){
    try{
      const modes=byId("rgb-mode-name"), selected=modes.value;
      const [devices,profiles]=await Promise.all([call("device_lights"),call("rgb_mode_profiles")]);
      lights=profiles;
      const names=(S?.modes||[]).map(m=>m.name).filter(n=>n!=="Baseline");
      if(names.length){
        modes.replaceChildren(...names.map(n=>new Option(n,n)));
        if(names.includes(selected)) modes.value=selected;
      }
      const select=byId("rgb-mode-dev");
      select.replaceChildren(new Option("Choose a lighting device",""),...devices.map(d=>new Option(d.name,d.id)));
      syncRGB();
      if(!devices.length)msg("rgb-mode-status","No Windows Dynamic Lighting devices found. Check device access in Windows.");
    }catch(e){ msg("rgb-mode-status",errText(e)); }
  }

  async function saveModeRGB(clear = false) {
    try {
      const mode = byId("rgb-mode-name")?.value || "Code";
      const dev = (byId("rgb-mode-dev")?.value || "").trim();
      const color = clear ? null : (byId("rgb-mode-color")?.value || "#3e63dd");
      const r = await call("rgb_mode_profiles", mode, clear ? null : dev, color);
      lights=r;
      if(byId("rgb-mode-name").value!==mode)return;
      syncRGB();
      msg("rgb-mode-status", clear ? `Cleared RGB profile for ${mode}.` : `Saved ${color} for ${mode} (${Object.keys(r).length} mode(s) configured).`);
    } catch (e) {
      msg("rgb-mode-status", errText(e));
    }
  }

  async function saveMacro() {
    try {
      const name = (byId("macro-name")?.value || "").trim();
      const steps=draft.slice();
      if(Object.hasOwn(savedMacros,name) && !await modal({title:"Update saved macro?",body:name,ok:"Update"})) return;
      await call("lanes_macros", name, steps, false);
      if(name===byId("macro-name").value.trim() && JSON.stringify(steps)===JSON.stringify(draft)){
        draft.length=0;byId("macro-name").value="";drawSteps();
      }
      msg("macro-status", "Saved "+name+".");
      await refreshMacros();
    } catch (e) {
      msg("macro-status", errText(e));
    }
  }

  // --- 1.43 System-wide audio DSP -------------------------------------------
  async function loadAudioDSP() {
    const mine = nextRev("dsp");
    try {
      const s = await call("audio_dsp_status");
      if (!isCur("dsp", mine)) return;
      const encoders = (s.windows_spatial || []).map(x => x.name).join(", ") || "None detected";
      msg("dsp-status", s.apo_installed
        ? `Equalizer APO found (${s.config_dir}) · Playback include: ${s.playback_attached ? "attached" : "detached"} · Capture include: ${s.capture_attached ? "attached" : "detached"} · Windows Spatial: ${encoders}`
        : `Equalizer APO not installed. Windows Spatial encoders: ${encoders}.`);
      const sp = byId("dsp-spatial"); if (sp && s.active_spatial) sp.value = s.active_spatial;
      const mc = byId("dsp-mic-mode"); if (mc && s.active_mic) mc.value = s.active_mic;
    } catch (e) {
      if (isCur("dsp", mine)) msg("dsp-status", errText(e));
    }
  }

  async function toggleDSPInclude(kind, enable) {
    try {
      await call("audio_dsp_attach", kind, enable);
      await loadAudioDSP();
    } catch (e) {
      msg("dsp-status", errText(e));
    }
  }

  async function applyPlaybackDSP() {
    try {
      const gains = [...document.querySelectorAll("#eq-bands input")].map(i => Number(i.value || 0));
      const mix = byId("eq-mix")?.value || "stereo";
      const spatial = byId("dsp-spatial")?.value || "off";
      const r = await call("audio_dsp_playback", gains, mix, spatial);
      msg("dsp-status", r.override
        ? "Default saved. " + r.override + " keeps its own EQ until the mode ends."
        : "Default playback EQ saved to " + r.path);
    } catch (e) {
      msg("dsp-status", errText(e));
    }
  }

  async function applyCaptureDSP() {
    try {
      const mode = byId("dsp-mic-mode")?.value || "off";
      const preamp = Number(byId("dsp-mic-preamp")?.value || 0);
      const r = await call("audio_dsp_capture", mode, preamp);
      msg("dsp-status", `Applied microphone DSP (${r.mode}, ${r.preamp_db} dB) to ${r.path}`);
    } catch (e) {
      msg("dsp-status", errText(e));
    }
  }

  // --- 1.44 GPU multi-vendor, per-game tuning & driver verification ---------
  async function loadGPUVendors() {
    const mine = nextRev("gpuV");
    try {
      const o = await call("gpu_vendors_overview");
      if (!isCur("gpuV", mine)) return;
      const amd = o.amd?.available ? `AMD ADL ready (${o.amd.adapters.length})` : "AMD ADL unavailable";
      const intel = o.intel?.available ? `Intel IGCL ready (${o.intel.adapters.length})` : "Intel IGCL unavailable";
      msg("gpu-vendor-status", `${o.adapters.length} adapter(s) · ${amd} · ${intel}`);
    } catch (e) {
      if (isCur("gpuV", mine)) msg("gpu-vendor-status", errText(e));
    }
  }

  async function applyNvidiaTune(setting, undo = false) {
    try {
      const el = byId("gpu-program");
      const prog = (el && (el.title || el.dataset?.path || el.textContent)) || "";
      if (!prog || !prog.toLowerCase().endsWith(".exe")) throw new Error("Choose a game executable first.");
      const val = undo ? null : parseInt(byId("nv-tune-" + setting)?.value || "0", 10);
      const r = await call("nvidia_game_tune", prog, setting, val, undo);
      msg("nv-tune-status", `${undo ? "Restored" : "Updated"} ${r.profile}: ${setting} = ${r.values[setting] ?? "default"}`);
    } catch (e) {
      msg("nv-tune-status", errText(e));
    }
  }

  async function captureDriverBase() {
    try {
      driverBase = await call("driver_baseline");
      msg("driver-verify-status", `Captured baseline for ${driverBase.length} GPU(s): ` +
        driverBase.map(d => `${d.name} (${d.version})`).join(" · "));
      const vb = byId("driver-verify-check"); if (vb) vb.disabled = false;
    } catch (e) {
      msg("driver-verify-status", errText(e));
    }
  }

  async function verifyDriverUpdate() {
    try {
      const r = await call("driver_verify", driverBase);
      msg("driver-verify-status", r.verified
        ? "Driver update verified healthy and version advanced."
        : (r.healthy ? "Adapters healthy, no version change detected yet." : "Warning: adapter reported a PnP error."));
    } catch (e) {
      msg("driver-verify-status", errText(e));
    }
  }

  // --- 1.45 Native Windows tray controls & orphan service cleanup -----------
  // The engine only tries a new rate and takes it back by itself. This shows how long is left and passes on the answer.
  let hzTimer = 0, hzAsking = false;
  function hzState(rr) {
    const undo = byId("q-hz-undo"), sel = byId("q-hz-select"), d = byId("hz-dialog");
    if (undo) { undo.hidden = !rr.undo || !!rr.trying; undo.textContent = rr.back ? `Undo, back to ${rr.back} Hz` : "Undo"; }
    const pick = () => setDis(byId("q-hz-apply"), !rr.supported || !!rr.trying || Number(sel?.value) === rr.current);
    if (sel) sel.onchange = pick;
    pick();
    msg("q-hz-note", !rr.current ? "Windows didn't say which rates this screen has." : !rr.supported ? `This screen only has ${rr.current} Hz.` : "");
    clearInterval(hzTimer);
    hzAsking = !!rr.trying;
    if (!d) return;
    if (!rr.trying) { if (d.open) d.close(); return; }
    msg("hz-title", `Keep ${rr.current} Hz?`); msg("hz-back", `Back to ${rr.back} Hz`); msg("hz-keep", `Keep ${rr.current} Hz`);
    const end = performance.now() + rr.left * 1000;
    const tick = () => {
      const s = Math.max(0, (end - performance.now()) / 1000);
      byId("hz-left").value = s;
      msg("hz-count", `Going back to ${rr.back} Hz in ${Math.ceil(s)} s`);
      if (s <= 0) {
        clearInterval(hzTimer);
        const mine = trayRevision;
        hzTimer = setTimeout(async () => {
          if (mine !== trayRevision || !d.open) return;
          await loadNativeTray();
          if (!d.open && Number(sel?.value) === rr.back) msg("q-hz-note", `Nobody kept it, so it went back to ${rr.back} Hz.`);
        }, 600);
      }
    };
    hzTimer = setInterval(tick, 200); tick();
    if (!d.open) { d.showModal(); byId("hz-back").focus(); }
  }
  async function hzDo(note, ...args) {
    msg("q-hz-note", note);
    let said = "";
    try { await call("native_refresh_rate", ...args); } catch (e) { said = errText(e); }
    await loadNativeTray();
    if (said) msg("q-hz-note", said);
  }

  let trayRevision = 0;
  async function loadNativeTray() {
    const mine = ++trayRevision;
    try {
      const st = await call("native_tray_state");
      if (mine !== trayRevision) return;
      const pm = st.power_mode || {};
      const pmSel = byId("q-power-mode");
      if (pmSel) { if (pm.current) pmSel.value = pm.current; pmSel.disabled = !pm.supported; }
      const pmApply = byId("q-power-apply"); setDis(pmApply, !pm.supported);
      const pmUndo = byId("q-power-undo"); if (pmUndo) pmUndo.hidden = !pm.undo;

      const th = st.theme || {};
      const thBtn = byId("q-theme-toggle");
      if (thBtn) {
        thBtn.textContent = th.current === "dark" ? "Switch Windows to Light" : "Switch Windows to Dark";
        thBtn.dataset.next = th.current === "dark" ? "light" : "dark";
        setDis(thBtn, false);
      }
      const thUndo = byId("q-theme-undo"); if (thUndo) thUndo.hidden = !th.undo;

      const rr = st.refresh_rate || {};
      const rrSel = byId("q-hz-select");
      if (rrSel) {
        rrSel.replaceChildren();
        for (const hz of (rr.rates || [])) {
          const o = document.createElement("option");
          o.value = String(hz); o.textContent = hz === rr.current ? `${hz} Hz (now)` : `${hz} Hz`;
          if (hz === rr.current) o.selected = true;
          rrSel.append(o);
        }
        rrSel.disabled = !rr.supported;
      }
      hzState(rr);

      const dnd = st.dnd || {};
      const dndBtn = byId("q-dnd-toggle");
      if (dndBtn) {
        dndBtn.textContent = dnd.enabled ? "Turn Do Not Disturb off" : "Turn Do Not Disturb on";
        dndBtn.dataset.next = dnd.enabled ? "0" : "1";
        setDis(dndBtn, !dnd.supported);
      }
      msg("q-native-status", `Power: ${pm.current || "—"} · Theme: ${th.current || "—"} · Display: ${rr.current || "—"} Hz`);
    } catch (e) {
      if (mine === trayRevision) msg("q-native-status", errText(e));
    }
  }

  async function scanOrphanServices() {
    const mine = nextRev("svc");
    try {
      const rows = await call("orphan_services");
      if (!isCur("svc", mine)) return;
      const box = byId("svc-list");
      if (!box) return;
      box.replaceChildren();
      const entries = Object.entries(rows || {});
      if (!entries.length) {
        box.textContent = "No eligible stopped orphan services found.";
        return;
      }
      for (const [tok, row] of entries) {
        const div = document.createElement("div");
        div.className = "toolrow";
        const span = document.createElement("span");
        span.textContent = `${row.display || row.name} (${row.name}) — missing ${row.exe}`;
        const btn = document.createElement("button");
        btn.className = "btn sm"; btn.textContent = "Back up & remove";
        btn.onclick = once(btn, async () => {
          try {
            const res = await call("orphan_services", tok);
            msg("svc-backup", `Removed ${res.removed}. Registry backup: ${res.backup}`);
            await scanOrphanServices();
          } catch (e) { msg("svc-backup", errText(e)); }
        });
        div.append(span, btn);
        box.append(div);
      }
    } catch (e) {
      if (isCur("svc", mine)) msg("svc-backup", errText(e));
    }
  }

  // --- 1.46 AI provider verification & VRAM manager -------------------------
  async function loadAIProviders() {
    const mine = nextRev("aiProv");
    try {
      const p = await call("ai_providers", true);
      if (!isCur("aiProv", mine)) return;
      const o = p.ollama?.online ? `Ollama online (${p.ollama.models.length} models, ${p.ollama.vram_gb} GB VRAM)` : "Ollama offline";
      const l = p.lmstudio?.online ? `LM Studio online (${p.lmstudio.models.length} models)` : "LM Studio offline";
      const clis = (p.tools || []).filter(t => t.exe).map(t => t.label).join(", ") || "None found";
      msg("ai-provider-status", `${o} · ${l} · Detected: ${clis}`);
    } catch (e) {
      if (isCur("aiProv", mine)) msg("ai-provider-status", errText(e));
    }
  }

  async function loadAIVRAM() {
    const mine = nextRev("aiVram");
    try {
      const b = await call("ai_vram_budget");
      if (!isCur("aiVram", mine)) return;
      const lines = (b.adapters || []).map(a =>
        `${a.name}: ${a.usable_gb ?? "—"} GB usable / ${a.total_gb} GB total (load ${a.load_pct ?? "—"}%)`
      );
      msg("ai-vram-status", lines.join(" · ") || "No GPU VRAM telemetry available.");
      const box = byId("ai-loaded-list");
      if (box) {
        box.replaceChildren();
        for (const m of (b.ollama_loaded || [])) {
          const row = document.createElement("div");
          row.className = "toolrow";
          const lbl = document.createElement("span");
          lbl.textContent = `${m.name} (${m.vram_gb} GB VRAM)`;
          const btn = document.createElement("button");
          btn.className = "btn sm"; btn.textContent = "Unload from VRAM";
          btn.onclick = once(btn, async () => {
            try {
              const r = await call("ai_unload_ollama", m.name);
              msg("ai-vram-status", r.unloaded ? `Unloaded ${r.model}.` : `Unload requested for ${r.model}.`);
              await loadAIVRAM();
            } catch (e) { msg("ai-vram-status", errText(e)); }
          });
          row.append(lbl, btn);
          box.append(row);
        }
      }
    } catch (e) {
      if (isCur("aiVram", mine)) msg("ai-vram-status", errText(e));
    }
  }

  async function recommendGGUF() {
    const mine = nextRev("gguf");
    try {
      const gb = parseFloat(byId("ai-rec-gb")?.value || "6");
      const layers = parseInt(byId("ai-rec-layers")?.value || "32", 10);
      const r = await call("ai_recommend_gguf", gb, layers, null, 1.5);
      if (!isCur("gguf", mine)) return;
      msg("ai-rec-result", `${r.placement.toUpperCase()} (${r.gpu_layers} GPU layers) — ${r.reason}`);
    } catch (e) {
      if (isCur("gguf", mine)) msg("ai-rec-result", errText(e));
    }
  }

  function wire() {
    const on = (id, fn) => { const el = byId(id); if (el) el.onclick = once(el, fn); };
    on("hw-refresh", loadHardware);
    on("hw-charge-normal", () => setCharge("normal"));
    on("hw-charge-cons", () => setCharge("conservation"));
    on("hw-charge-rapid", () => setCharge("rapid"));
    on("hw-charge-undo", () => setCharge(null, true));
    on("hw-gpu-apply", () => setGpuMode(false));
    on("hw-gpu-undo", () => setGpuMode(true));
    on("hw-fan-mode-apply", () => setFanMode(false));
    on("hw-fan-mode-undo", () => setFanMode(true));
    on("hw-fan-save", () => fanDraft(true));
    on("hw-fan-load", () => fanDraft(false));
    on("hw-fan-apply", () => setFanLevels(false));
    on("hw-fan-undo", () => setFanLevels(true));
    on("hw-kbd-apply", () => setKeyboard(false));
    on("hw-kbd-undo", () => setKeyboard(true));
    on("hw-gpufan-apply", () => applyDesktopFan(false));
    on("hw-gpufan-undo", () => applyDesktopFan(true));

    on("onboard-write", () => writeOnboardSlot(false));
    on("onboard-restore", () => writeOnboardSlot(true));
    on("remap-read", loadMouseButtons);
    on("macro-save", saveMacro);
    on("macro-add",()=>pushStep(false));
    on("macro-wait",()=>pushStep(true));
    on("macro-new",()=>editMacro());
    on("macro-import",()=>byId("macro-file").click());
    on("macro-stop",async()=>{
      try {await call("cancel_lanes_macro");}catch(e){msg("macro-status",errText(e));}
    });
    if(byId("macro-file")){
      byId("macro-file").onchange=importMacro;
      drawSteps();
    }
    on("rgb-refresh",discoverLights);
    if(byId("rgb-mode-dev")){
      byId("rgb-mode-name").onchange=syncRGB;
      byId("rgb-mode-dev").onchange=()=>setDis(byId("rgb-mode-save"),!byId("rgb-mode-dev").value);
    }
    on("rgb-mode-save", () => saveModeRGB(false));
    on("rgb-mode-clear", () => saveModeRGB(true));

    on("dsp-refresh", loadAudioDSP);
    on("dsp-attach-play", () => toggleDSPInclude("playback", true));
    on("dsp-detach-play", () => toggleDSPInclude("playback", false));
    on("dsp-apply-play", applyPlaybackDSP);
    on("dsp-attach-cap", () => toggleDSPInclude("capture", true));
    on("dsp-detach-cap", () => toggleDSPInclude("capture", false));
    on("dsp-apply-cap", applyCaptureDSP);

    on("gpu-vendor-read", loadGPUVendors);
    on("nv-tune-apply", () => applyNvidiaTune("low_latency", false));
    on("nv-tune-undo", () => applyNvidiaTune("low_latency", true));
    on("nv-tune-power-apply", () => applyNvidiaTune("power_mode", false));
    on("nv-tune-power-undo", () => applyNvidiaTune("power_mode", true));
    on("driver-verify-base", captureDriverBase);
    on("driver-verify-check", verifyDriverUpdate);

    // Auto-load sections on expand for snappy zero-click-friction UX
    const autoLoad = (id, fn) => {
      const el = byId(id);
      if (el && !el.dataset.v2Bound) {
        el.dataset.v2Bound = "1";
        el.addEventListener("toggle", () => { if (el.open) fn(); });
      }
    };
    autoLoad("hw-v2-card", loadHardware);
    autoLoad("dsp-v2-details", loadAudioDSP);
    autoLoad("gpu-v2-details", loadGPUVendors);

    on("q-native-refresh", loadNativeTray);
    on("q-power-apply", async () => {
      try { await call("native_power_mode", byId("q-power-mode").value, false); await loadNativeTray(); }
      catch (e) { msg("q-native-status", errText(e)); }
    });
    on("q-power-undo", async () => {
      try { await call("native_power_mode", null, true); await loadNativeTray(); }
      catch (e) { msg("q-native-status", errText(e)); }
    });
    on("q-theme-toggle", async () => {
      try { await call("native_theme", byId("q-theme-toggle").dataset.next, false); await loadNativeTray(); }
      catch (e) { msg("q-native-status", errText(e)); }
    });
    on("q-theme-undo", async () => {
      try { await call("native_theme", null, true); await loadNativeTray(); }
      catch (e) { msg("q-native-status", errText(e)); }
    });
    on("q-hz-apply", async () => {
      await hzDo("Switching…", parseInt(byId("q-hz-select").value, 10), false);
    });
    on("q-hz-undo", async () => {
      await hzDo("Putting it back…", null, true);
    });
    on("hz-keep", () => hzDo("Keeping it…", null, false, true));
    on("hz-back", () => hzDo("Putting it back…", null, false, false));
    const hzDialog = byId("hz-dialog");
    if (hzDialog) {
      // WebView2 may swallow a native Escape dismissal. Keep the dialog open until rollback completes.
      hzDialog.onkeydown = e => {
        if (e.key === "Escape") {
          e.preventDefault();
          if (!e.repeat && hzAsking) hzDo("Putting it back…", null, false, false);
        }
      };
      hzDialog.onclose = () => { if (hzAsking) hzDo("Putting it back…", null, false, false); };
    }
    on("q-dnd-toggle", async () => {
      try { await call("native_dnd", byId("q-dnd-toggle").dataset.next === "1"); await loadNativeTray(); }
      catch (e) { msg("q-native-status", errText(e)); }
    });

    on("svc-scan", scanOrphanServices);
    on("ai-provider-check", loadAIProviders);
    on("ai-vram-refresh", loadAIVRAM);
    on("ai-rec-run", recommendGGUF);
  }

  document.addEventListener("DOMContentLoaded", wire);
  window.addEventListener("pywebviewready", () => {
    wire();
    refreshMacros();
  });

  return { loadHardware, loadAudioDSP, loadGPUVendors, loadNativeTray, loadAIProviders, loadAIVRAM };
})();
