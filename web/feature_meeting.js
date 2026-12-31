/* Lanes Meeting Mode. Capture and playback exist only for a selected check. */
"use strict";

window.Lanes210_meeting = (() => {
  let panel = null;
  let disposePanel;
  const pending = new Set();

  // Measure every render block. Send only levels to the UI, never audio samples.
  const meterSource = `
    class MeetingMeter extends AudioWorkletProcessor {
      process(inputs) {
        let level = 0;
        for (const channel of inputs[0]) {
          for (const sample of channel) level = Math.max(level, Math.abs(sample));
        }
        this.peak = Math.max(this.peak || 0, level);
        if (this.peak > (this.reported || 0) || currentFrame >= (this.next || 0)) {
          this.port.postMessage({level, peak: this.peak});
          this.reported = this.peak;
          this.next = currentFrame + sampleRate / 20;
        }
        return true;
      }
    }
    registerProcessor("meeting-meter", MeetingMeter);`;

  const copy = {
    camera: "Camera access failed. Check Windows permissions or close another app using the camera.",
    mic: "Microphone access failed. Check Windows permissions and the selected input.",
    tone: "Playback is unavailable. Check your output in Quick controls."
  };

  function endpoint(device, fallback) {
    if (!device) return fallback;
    const mute = device.muted === true ? " · Muted" :
      device.muted === false ? " · Unmuted" : " · Mute status unavailable";
    return device.name + mute;
  }

  function connectionMessage(result) {
    if (result.state === "no_gateway") return "No private IPv4 gateway found on the default route.";
    if (result.state === "redirected") return "The gateway route changed or uses a different interface. No local result is available.";
    if (result.state === "busy") return "A gateway check is already running. Try again shortly.";
    if (result.state !== "sampled") return "The gateway check is unavailable.";
    const replies = result.sent - result.lost;
    if (!replies) return "0 of 3 replies. The gateway may block these checks.";
    const jitter = result.jitter === null ? "" : " · " + result.jitter + " ms average variation";
    return replies + " of 3 replies · " + result.mean + " ms average" + jitter;
  }

  function open() {
    if (panel?.open) return;
    disposePanel?.();
    window.dispatchEvent(new Event("lanes-meeting-open"));
    const previous = document.activeElement;
    let bridge;
    const media = navigator.mediaDevices;
    const Audio = window.AudioContext;
    const dialog = document.createElement("dialog");
    dialog.className = "modal meeting210";
    dialog.setAttribute("aria-labelledby", "meeting210-title");
    dialog.innerHTML = `
      <header class="toolrow">
        <h2 id="meeting210-title">Meeting Mode</h2>
        <button type="button" class="btn sm" data-close autofocus>Close</button>
      </header>
      <p class="small muted" data-mode role="status"></p>
      <section aria-labelledby="meeting210-camera">
        <h3 id="meeting210-camera">Webcam</h3>
        <button type="button" class="btn sm" data-start="camera" hidden>Preview camera</button>
        <video hidden autoplay muted playsinline aria-label="Local webcam preview"></video>
        <p class="small" data-note="camera" role="status">Local preview lasts up to 10 seconds.</p>
      </section>
      <section aria-labelledby="meeting210-mic">
        <h3 id="meeting210-mic">Microphone</h3>
        <p class="small muted" data-input></p>
        <button type="button" class="btn sm" data-start="mic" hidden>Check microphone</button>
        <meter min="0" max="100" value="0" hidden aria-label="Microphone peak level"></meter>
        <p class="small" data-note="mic" role="status">Speak during the five-second check. Only the sound level is shown.</p>
      </section>
      <section aria-labelledby="meeting210-output">
        <h3 id="meeting210-output">Headphones or speakers</h3>
        <p class="small muted" data-output></p>
        <button type="button" class="btn sm" data-start="tone" hidden>Play test tone</button>
        <p class="small" data-note="tone" role="status">Listen for a short tone on your output.</p>
      </section>
      <div class="toolrow" data-stop-row hidden><button type="button" class="btn sm" data-stop>Stop check</button></div>
      <section aria-labelledby="meeting210-connection">
        <h3 id="meeting210-connection">Connection quality</h3>
        <button type="button" class="btn sm" data-network hidden>Check local connection</button>
        <p class="small" data-network-note role="status"></p>
        <p class="small muted">Measures the local gateway only. Call service quality may differ.</p>
      </section>
      <section aria-labelledby="meeting210-notify">
        <h3 id="meeting210-notify">Notifications</h3>
        <p class="small" data-dnd role="status">Checking Do Not Disturb…</p>
      </section>
      <footer class="toolrow">
        <button type="button" class="btn sm" data-refresh hidden>Refresh Windows status</button>
        <button type="button" class="btn sm" data-controls hidden>Quick controls</button>
        <button type="button" class="btn sm" data-modes hidden>Modes</button>
      </footer>`;
    const find = selector => dialog.querySelector(selector);
    const video = find("video"), meter = find("meter");
    const stop = find("[data-stop]"), stopRow = find("[data-stop-row]");
    const buttons = [...dialog.querySelectorAll("[data-start]")];
    const refresh = find("[data-refresh]"), network = find("[data-network]");
    const networkNote = find("[data-network-note]");
    const mode = find("[data-mode]"), dnd = find("[data-dnd]");
    const input = find("[data-input]"), output = find("[data-output]");
    let current = null;
    const alive = () => panel === dialog && dialog.open;
    const note = (kind, message) => { find('[data-note="' + kind + '"]').textContent = message; };

    function finish(job, message, restoreFocus = true) {
      if (!job || current !== job) return;
      current = null;
      clearTimeout(job.timeout);
      job.stream?.getTracks().forEach(track => track.stop());
      if (job.node) {
        job.node.port.onmessage = null;
        job.node.disconnect();
      }
      if (job.url) URL.revokeObjectURL(job.url);
      job.audio?.close().catch(() => {});
      if (job.kind === "camera") {
        video.srcObject = null;
        video.hidden = true;
      }
      meter.hidden = true;
      meter.value = 0;
      stopRow.hidden = true;
      buttons.forEach(button => { button.disabled = false; });
      if (message) note(job.kind, message);
      if (restoreFocus && document.activeElement === stop && alive()) job.button.focus();
    }

    async function capture(job) {
      const camera = job.kind === "camera";
      if (pending.has(job.kind)) {
        finish(job, "A device permission request is still open. Respond to it and try again.");
        return;
      }
      note(job.kind, "Waiting for device access…");
      job.timeout = setTimeout(() => finish(job, "Device access timed out."), 20000);
      let resumed;
      if (!camera) {
        job.audio = new Audio();
        // Resume while the button's user activation is still available.
        resumed = job.audio.resume().then(() => true, () => false);
      }
      let stream;
      pending.add(job.kind);
      try {
        stream = await media.getUserMedia({ video: camera, audio: !camera });
      } finally {
        pending.delete(job.kind);
      }
      if (!alive() || current !== job) {
        stream.getTracks().forEach(track => track.stop());
        return;
      }

      job.stream = stream;
      const track = (camera ? stream.getVideoTracks() : stream.getAudioTracks())[0];
      if (!track || track.readyState !== "live") throw new Error();
      track.addEventListener("ended", () => finish(job, "The device disconnected."), {once: true});
      clearTimeout(job.timeout);
      if (camera) {
        video.srcObject = stream;
        video.hidden = false;
        job.timeout = setTimeout(() => finish(job, "Camera preview ended."), 10000);
        await video.play();
        if (current === job) note("camera", "Preview running. Check your framing.");
        return;
      }

      job.timeout = setTimeout(() => finish(job, copy.mic), 3000);
      if (!await resumed) throw new Error();
      if (current !== job) return;
      const graph = job.audio;
      job.url = URL.createObjectURL(new Blob([meterSource], {type: "text/javascript"}));
      await graph.audioWorklet.addModule(job.url);
      if (current !== job) return;
      clearTimeout(job.timeout);
      const node = job.node = new AudioWorkletNode(graph, "meeting-meter", {numberOfOutputs: 0});
      let peak = null;
      node.port.onmessage = ({data}) => {
        if (current !== job) return;
        meter.value = Math.min(100, Math.round(data.level * 100));
        peak = data.peak;
      };
      node.onprocessorerror = () => finish(job, copy.mic);
      graph.createMediaStreamSource(stream).connect(node);
      meter.hidden = false;
      note("mic", track.label ? "Speak now. Testing " + track.label : "Speak now.");
      job.timeout = setTimeout(() => finish(job, peak === null ? copy.mic : peak > 0
        ? "Sound detected. Peak " + Math.min(100, Math.ceil(peak * 100)) + "%."
        : "No sound detected. Check microphone mute and permissions."), 5000);
    }

    async function playTone(job) {
      const graph = job.audio = new Audio();
      job.timeout = setTimeout(() => finish(job, copy.tone), 3000);
      await graph.resume();
      if (current !== job) return;
      const tone = graph.createOscillator(), gain = graph.createGain();
      const now = graph.currentTime;
      tone.frequency.value = 440;
      gain.gain.setValueAtTime(0, now);
      gain.gain.linearRampToValueAtTime(0.08, now + 0.04);
      gain.gain.setValueAtTime(0.08, now + 0.48);
      gain.gain.linearRampToValueAtTime(0, now + 0.55);
      tone.connect(gain);
      gain.connect(graph.destination);
      tone.onended = () => finish(job, "Tone finished. If you heard it, this output is working.");
      note("tone", "Playing test tone…");
      tone.start(now);
      tone.stop(now + 0.55);
    }

    for (const button of buttons) {
      const kind = button.dataset.start;
      button.hidden = kind === "tone" ? !Audio : !media?.getUserMedia || (kind === "mic" && !Audio);
      if (button.hidden) {
        note(kind, "This check is unavailable in this window.");
        continue;
      }
      button.onclick = async () => {
        if (!alive() || document.hidden || current) return;
        const job = current = {kind, button};
        buttons.forEach(action => { action.disabled = true; });
        stopRow.hidden = false;
        stop.focus();
        try {
          await (kind === "tone" ? playTone(job) : capture(job));
        } catch {
          finish(job, copy[kind]);
        }
      };
    }
    stop.onclick = () => finish(current, "Check stopped.");

    function showStatus(result) {
      mode.textContent = result
        ? "Active Lanes mode: " + (result.mode || "None")
        : "Lanes mode status unavailable.";
      dnd.textContent = "Do Not Disturb: " +
        (result?.dnd === true ? "On" : result?.dnd === false ? "Off" : "Unavailable");
      input.textContent = result?.audio
        ? "Windows default · " + endpoint(result.audio.input, "No Windows default input found.")
        : "Windows input status unavailable.";
      output.textContent = result?.audio
        ? "Windows default · " + endpoint(result.audio.output, "No Windows default output found.")
        : "Windows output status unavailable.";
    }

    refresh.onclick = async () => {
      if (!alive() || refresh.hidden || refresh.disabled) return;
      refresh.disabled = true;
      try {
        const result = await bridge.meeting210_status();
        if (alive()) showStatus(result);
      } catch {
        if (alive()) showStatus(null);
      } finally {
        refresh.disabled = false;
      }
    };

    function connect() {
      if (!alive()) return;
      bridge = window.pywebview?.api;
      refresh.hidden = typeof bridge?.meeting210_status !== "function";
      network.hidden = typeof bridge?.meeting210_connection !== "function";
      networkNote.textContent = network.hidden
        ? "Local connection checks are available in the Windows app."
        : "Sends up to three checks to your private IPv4 gateway.";
      if (refresh.hidden) showStatus(null);
      else refresh.onclick();
    }
    network.onclick = async () => {
      if (!alive() || network.hidden || network.disabled) return;
      network.disabled = true;
      networkNote.textContent = "Checking the local gateway…";
      try {
        const result = await bridge.meeting210_connection();
        if (alive()) networkNote.textContent = connectionMessage(result);
      } catch {
        if (alive()) networkNote.textContent = "The gateway check is unavailable.";
      } finally {
        network.disabled = false;
      }
    };

    function close() {
      finish(current, "", false);
      if (dialog.open) dialog.close();
      cleanUp();
    }
    let disposed = false;
    function cleanUp() {
      if (disposed) return;
      disposed = true;
      finish(current, "", false);
      panel = null;
      disposePanel = null;
      window.removeEventListener("lanes-media-hide", close);
      window.removeEventListener("pywebviewready", connect);
      document.removeEventListener("visibilitychange", visibility);
      window.removeEventListener("pagehide", close);
      dialog.remove();
      if (previous?.isConnected) previous.focus({preventScroll: true});
    }
    function visibility() {
      if (document.hidden) close();
    }

    const controls = find("[data-controls]"), modes = find("[data-modes]");
    controls.hidden = typeof window.openQuick !== "function";
    controls.onclick = () => { close(); window.openQuick(); };
    modes.hidden = typeof shellGo !== "function";
    modes.onclick = () => { close(); shellGo("modes"); };
    find("[data-close]").onclick = close;
    dialog.addEventListener("cancel", event => { event.preventDefault(); close(); });
    dialog.addEventListener("close", cleanUp);
    document.addEventListener("visibilitychange", visibility);
    window.addEventListener("pagehide", close);
    window.addEventListener("lanes-media-hide", close);
    if (!window.pywebview?.api?.meeting210_status || !window.pywebview?.api?.meeting210_connection) {
      window.addEventListener("pywebviewready", connect, {once: true});
    }
    panel = dialog;
    disposePanel = cleanUp;
    document.body.append(dialog);
    dialog.showModal();
    connect();
  }

  return {open};
})();
