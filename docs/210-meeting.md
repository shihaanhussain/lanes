# Meeting Mode

Open **All tools → Meeting Mode** before a call. The panel shows the active Lanes mode, Windows default console input and output, their mute states, and Windows Do Not Disturb. Use **Refresh Windows status** after changing a setting. **Quick controls** and **Modes** open the existing Lanes controls.

- **Preview camera** shows a local webcam preview for up to 10 seconds.
- **Check microphone** shows the browser-selected input label when available and measures every audio block for five seconds. The meter reports the peak. Opening Meeting Mode stops any Audio Studio microphone check. **Play test tone** plays a short tone through the WebView's current output. Listen to verify that the intended headphones or speakers are playing.
- **Check local connection** sends up to three one-hop ICMP echo requests to the private IPv4 default gateway. Lanes checks that the gateway is directly reachable on the selected interface before each send and discards the result if the route check fails. It shows replies, average round-trip time, and average delay variation when available. A gateway can block echo requests. This check measures the local path, and the meeting app can use a different internet path or audio device.

Opening the panel reads status once. Camera and microphone access, playback, and gateway checks each require their own button press. **Stop check**, closing the panel, minimizing Lanes, or hiding the page releases active media. Minimizing or hiding closes the panel. If a permission prompt is still open, dismiss it to finish cancelling the request. A late stream is stopped immediately. A pending camera prompt does not block the microphone check. No audio or video is recorded, no history is saved, and there is no external test service.

Standalone entrypoint is `window.Lanes210_meeting.open()`. The Windows bridge exposes `meeting210_status()` and `meeting210_connection()`. Run isolated checks with `python -B tests/run_checks.py meeting210` and `node --test tests/meeting210.cjs`.
