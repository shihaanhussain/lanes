# Present from your phone

This optional remote requires desktop PowerPoint on Windows. It uses the existing Lanes Phone connection on your private home network. No new listener, startup task or phone app is needed.

1. In Lanes, open **Phone** and pair the phone. Keep its Lanes page open. If you paired before this update, refresh the page.
2. In PowerPoint, open a saved presentation as **Read-Only** and start the full slide show. Use one show, 1–100 slides, no hidden slides or custom ranges.
3. Back in **Phone** on the PC, choose **Present…** next to the connected phone. Check the phone and file names. Only approve a trusted phone. You have a minute to decide.
4. Choose what to share, then select **Allow once**.

| Layout | Phone receives | Actions |
| --- | --- | --- |
| A · Thumb pad (default) | Current slide number and total | Previous and next |
| B · Speaker cues | Numbers, current and next titles, up to 800 characters from the current notes body | Previous and next |
| C · Slide grid | Numbers and up to 100 characters of each title | Previous, next and jump to a slide |

Use **Stop remote** on either device or Escape on the phone page. If the phone loses contact, stop on the PC. This ends remote access and leaves the presentation open. A slide change resets the two-minute idle timer. Reading status does not reset it. Changing phone permissions, removing the phone, stopping the server, detecting a game, or losing the approved show ends access. Commands already dispatched to PowerPoint cannot be recalled. A phone that has already received text could retain it.

The remote uses PowerPoint slide navigation directly. It never sends general keystrokes. It cannot start a show, step individual animation effects, edit files or control other programs. An unavailable Office connection, an unsaved edit or an unsupported show requires a new approval. Status is polled, so a physical slide change can take several seconds to appear on the phone.

## Verification

Run `python -B tests/run_checks.py presentation phone phone_refusal`, `node tests/presentation.cjs` and `node tests/phone_session.js web/onphone.html`. These use fake decks, isolated profiles, synthetic clients and loopback HTTPS. They do not establish physical PowerPoint compatibility.

Before release, verify with a non-sensitive saved test deck and a real paired phone. Check all three layouts, visibility of notes, an expired grant, stopping from either device, PowerPoint closing and permission removal. Confirm navigation still acts only on the approved show while another application has focus. If PowerPoint refuses a call, restart the remote and grant access again.
