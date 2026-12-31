# Lanes Game Intelligence

Open **All tools → Play & focus → Game Intelligence**. Select a game, then choose the two consecutive measured runs in Baseline or Gaming that bracket your optimization. The earlier run is **Before**. The selector shows local start times and saved session IDs. A missing start time sorts first, and IDs break ties. You can also compare all available Baseline measurements against Gaming measurements, regardless of when you played.

Each side needs five measured minutes. Shorter comparisons are marked **Incomplete** and show no percentage changes. Repeat the same scene with the same in-game settings and change one optimization at a time. Lanes cannot tell which settings changed from session history alone.

Average FPS is total frames divided by total measured time. Older summaries use whole seconds. The panel shows the recorded 1% low only when a side has one measured session. Saved percentiles cannot yield a combined 1% low, so comparisons with multiple runs on either side use average FPS alone for performance advice. Recorded thermal slowing adds a cooling recommendation.

The panel reads up to the latest 1,000 saved Lanes sessions when opened. It does not start recording, interact with the game, or change settings.

The desktop bridge is `game210_comparisons()` and the web entry point is `window.Lanes210_game.open()`. Run `python -B tests/run_checks.py game210` and `node tests/game210.cjs` for the isolated regression checks.
