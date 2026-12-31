/* Read-only comparison of saved Lanes game measurements. */
window.Lanes210_game = (() => {
  let dialog;
  const number = new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 });
  const percent = new Intl.NumberFormat(undefined, { maximumFractionDigits: 1, signDisplay: "exceptZero" });

  function element(tag, text) {
    const node = document.createElement(tag);
    node.textContent = text;
    return node;
  }

  function draw(panel, game) {
    const find = name => panel.querySelector(`[data-game210=${name}]`);
    const { before, after, change_percent: change } = game;
    find("left").textContent = game.labels[0];
    find("right").textContent = game.labels[1];
    find("pooled").hidden = before.measured <= 1 && after.measured <= 1;
    find("state").textContent = game.complete ? "Complete comparison" : "Incomplete comparison";
    find("reasons").textContent = game.reasons.join(" ");
    const measured = row => {
      const seconds = Math.floor(row.seconds);
      return `${row.measured} of ${row.sessions} · ${Math.floor(seconds / 60)} min ${seconds % 60} s`;
    };
    const fps = value => value === null ? "Unavailable" : number.format(value);
    const rows = [["Measured sessions and time", measured(before), measured(after), "—"]];
    for (const [key, label] of [["average_fps", "Average FPS"], ["low1_fps", "1% low FPS"]]) {
      rows.push([label, fps(before[key]), fps(after[key]), change?.[key] != null ? `${percent.format(change[key])}%` : "Unavailable"]);
    }
    find("metrics").replaceChildren(...rows.map(([label, ...values]) => {
      const row = document.createElement("tr");
      const heading = element("th", label);
      heading.scope = "row";
      row.append(heading, ...values.map(value => element("td", value)));
      return row;
    }));
    find("advice").replaceChildren(...game.recommendations.map(hint => element("li", hint)));
  }

  async function open() {
    if (dialog?.open) return;
    const panel = document.createElement("dialog");
    panel.id = "game210-dialog";
    panel.className = "modal wide";
    panel.setAttribute("aria-labelledby", "game210-title");
    panel.innerHTML = `<h3 id="game210-title">Game Intelligence</h3>
      <p>Choose consecutive runs in the same profile that bracket your change, or compare Baseline and Gaming averages. Play the same scene with the same in-game settings for a fair comparison.</p>
      <p data-game210="status" role="status">Loading saved game sessions…</p>
      <div data-game210="results" hidden>
        <label for="game210-game">Game</label> <select id="game210-game"></select>
        <div><label for="game210-pair">Comparison</label> <select id="game210-pair"></select></div>
        <p data-game210="pooled" hidden>1% lows are available for individual runs only. Saved session summaries cannot provide a combined low.</p>
        <p data-game210="state" role="status"></p>
        <p data-game210="reasons"></p>
        <div class="game210-metrics">
          <table aria-label="Measured game performance">
            <thead><tr><th scope="col">Metric</th><th scope="col" data-game210="left">Baseline</th><th scope="col" data-game210="right">Gaming</th><th scope="col">Change</th></tr></thead>
            <tbody data-game210="metrics"></tbody>
          </table>
        </div>
        <h4>Recommended next steps</h4><ul data-game210="advice"></ul>
      </div>
      <div class="acts"><button class="btn" type="button" autofocus>Close</button></div>`;
    panel.querySelector("button").onclick = () => panel.close();
    panel.addEventListener("close", () => {
      panel.remove();
      if (dialog === panel) dialog = undefined;
    }, { once: true });
    dialog = panel;
    document.body.append(panel);
    panel.showModal();

    const status = panel.querySelector("[data-game210=status]");
    try {
      const result = await window.pywebview.api.game210_comparisons();
      if (!panel.open || dialog !== panel) return;
      if (result.error) {
        status.textContent = result.error;
        return;
      }
      const notes = [];
      if (!result.games.length) notes.push("No saved Baseline or Gaming game sessions were found.");
      if (result.limited) notes.push("Showing results from the latest 1,000 saved sessions.");
      if (result.skipped) notes.push("Some saved records could not be read and were excluded.");
      status.textContent = notes.join(" ");
      status.hidden = !notes.length;
      if (!result.games.length) return;
      const game = panel.querySelector("select");
      game.replaceChildren(...result.games.map((row, index) => new Option(row.game, String(index))));
      const pair = panel.querySelector("#game210-pair");
      game.onchange = () => {
        const primary = result.games[game.selectedIndex];
        const options = [primary, ...primary.alternatives];
        pair.replaceChildren(...options.map((row, index) => new Option(row.title, String(index))));
        pair.onchange = () => draw(panel, options[pair.selectedIndex]);
        pair.onchange();
      };
      game.onchange();
      panel.querySelector("[data-game210=results]").hidden = false;
    } catch {
      if (panel.open && dialog === panel) status.textContent = "Game session history is unavailable. Open Game Intelligence from the Lanes desktop app and try again.";
    }
  }

  return { open };
})();
