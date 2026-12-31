# Lanes App Replacement

Open **All tools → Lanes App Replacement**, then choose **Scan installed apps**.

The scan reads desktop app registrations for this PC and Windows user, plus
eligible Store apps in this user's Start menu. It runs on demand and keeps the
results in the open dialog. Filter by app or publisher, or choose **Scan again**
to reread the inventory. Store publisher search uses the package publisher's
common name when available. Different package families remain separate even
when their display names and versions match.

Matches list individual functions, where to find them in Lanes, and known gaps.
Desktop matches require a known product name and publisher. Store matches require
a known package family. A match describes what the tool supports under the stated
conditions. The scan does not verify connected hardware or enable any feature.
It makes no removal recommendations or changes to apps, settings, or devices.

Portable, unregistered, hidden and protected Windows or anti-cheat entries can
be absent. Apps outside the verified catalogue show **No verified Lanes match**.
The page reports incomplete results if a source fails, reaches its scan limit,
or contains unreadable or oversized registry metadata.

The UI entry point is `window.Lanes210_replace.open()`. The read-only desktop
bridge method is `replace210_scan`. Run the isolated backend checks with
`python -B tests/run_checks.py replace210`. Run `node tests/replace210.cjs` to
check the dialog with an isolated Chromium profile and a simulated desktop bridge.
