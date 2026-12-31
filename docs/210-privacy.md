# Lanes Privacy Dashboard

Open **All tools → Privacy Dashboard** in the Lanes desktop app. Select **Refresh** to reread local Windows settings after a change.

- **App permissions** shows the current account’s saved choices for camera, microphone, location, contacts, calendar and app diagnostics. Device policy and per-app permissions can differ. Use **Review** to see the effective controls in Windows.
- **Startup behaviour** shows names and approval states from the current-user, all-users and 32-bit `Run` registry locations. It checks up to 64 entries per location. Empty commands, unsupported types and commands larger than 4 KiB are skipped and flagged as an incomplete review. Commands stay off the dashboard. Use **Open Startup settings** to review additional apps, including entries outside these registry locations. Windows applies startup choices at sign-in. Use the same switch to reverse a change.
- **Windows privacy settings** opens General privacy or Diagnostics & feedback. Available controls depend on your Windows build and policy. To reverse a privacy change, return to its Windows page and restore the previous choice.

Lanes reads on open and on refresh. It opens only the selected Windows Settings page and stores no dashboard data. If a reading fails, the Windows Settings buttons remain available. Windows handles all changes and access checks.

The desktop entry point is `window.Lanes210_privacy.open()`. Run `python -B tests/run_checks.py privacy210` and `node tests/privacy210.cjs` for isolated regressions.
