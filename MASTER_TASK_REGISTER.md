# Lanes task register

## January integration 87b21e1

Q1 covers native ICO loading. The archive queue now identifies interrupted folders after a crash. Crop export checks orientation on each reported video frame. Write 1.0.2 passed disposable native toolbar acceptance in two browsers. All three changes are local.

R2 now includes a disposable upgrade and rollback rehearsal on the integrated code. A new signed public update remains untested. Earlier dated entries below record prior states.

## Earlier checkpoints

Baseline eb24cde, released as 2.2.0. See BENCHMARK_RESULTS for evidence and REMAINING_TASKS for boundaries. Open means evidence or implementation is missing. This register groups historic requests by acceptance criteria.

|ID|Priority / complexity|Acceptance|Dependencies and status|
|---|---|---|---|
|R1|P0 M|Five published hashes, signature, upgrade, shortcuts and UI|Verified locally for 2.2.0. Both tag checks passed. SignPath skipped|
|R2|P0 L|Fresh install, repair, update, uninstall, rollback, backup, denial of changed updates|2.2.0 lifecycle and signing tested. Disposable 2.2.0 upgrade rehearsal and two rollback paths passed. Repeat for the real signed candidate|
|Q1|P0 M|Home under 5% of a core, ten-minute tray under 160 MB private, wake, quit, no negative readings|First CPU retest passed after Home optimization. Long tray private memory under 160 MB. Latest 18 valid simulated-media and quiet samples passed on this laptop. Earlier failures retained. Real media and other machines remain open|
|H1|P0 L|Desktop and laptop thermal safety, charging limits, GPU switching, keyboard light, RPM and recovery|NVML and Legion verification hardened in 48c724a, 022fcd4 and 93ef68e. Physical coverage open|
|H2|P0 L|Logitech DPI, polling, button maps, onboard slots, per-game curve restoration, protected game checks|Bound unit and slot checks merged. Journal recovery fixes and mixed legacy evidence merged. Hardware tests open|
|H3|P1 L|App replacement readiness for G HUB, Vantage, vibranceGUI, Raw Accel with driver retention|docs/220-replace.md. Depends on H1/H2 and live vendor evidence|
|H4|P1 L|AMD, Intel and NVIDIA profiles, per-game FPS, replay, HDR, display, brightness and monitoring|Simulated HDR only. Physical matrix open|
|A1|P1 L|Headset, mic, EQ, spatial effects, suppression, virtual routing, per-app audio, meetings|Hardware and audio provider coverage open|
|N1|P1 L|Wi-Fi, Bluetooth reconnect and battery, route recovery, failover, DNS, VPN and proxy transparency|External/device checks open. No volunteer traffic|
|D1|P1 L|Scheduled folder backup and restore, sync, resilient copies, download integrity, torrent and phone transfers|Local suites exist. Physical interruption and live endpoints open|
|D2|P1 L|Drive health, safe cleanup, leftover tasks and services, startup delay, privacy, restore checks|Delayed startup implemented locally with three layouts and an isolated WebView test. Disposable Windows session and test drives required for live trials|
|P1|P1 M|Quick Search, clipboard privacy, layouts, archives, image viewer, screen text, lock detection, text shortcuts and workspaces|Quick Search and 7z WebView probes repaired and passed. Added private clipboard flags to password copies. No hooks|
|T1|P1 M|CSV chart and inferred JSON Schema in existing Toolbox|Implemented and tested through workers and WebView. Also added PDF booklets|
|T2|P2 L|Remaining directory comparisons and local utilities|256 local tools plus separately opened tools. Added masking, JPEG review, shift totals, timesheet file import, purchase orders, JSON exports and WAV peaks. See docs/TOOLBOX-180.md and live catalogue. Do not infer equivalence by count|
|M1|P1 L|Automation, recovery, advisor, workspaces, health, timeline, gaming, meetings, privacy and device centre|docs/210-*.md and docs/220-*.md. Shipped scope only|
|M2|P1 L|Universal AI launch, RAM and VRAM queue, provider testing, transcription|Real model/provider checks open|
|U1|P1 M|Theme switch at top, Sidebar, Dock and Compact, typography, quick controls, tray quit and layouts|2.2.0 header and window evidence. No redesign|
|S1|P0 L|Review legacy handoff, state ownership, admin, database migration, signing and recovery|See docs/next-coverage.md and startup-delay.md under docs. No history deletion|
|C1|P2 M|Contributor video, guide, release notes, beta and distribution|Existing local Reddit MP4. No posting. Windows trust outstanding|
|Q2|P0 M|Independent review of actual changes, fixes and integrated validation|Independent reviews and corrective passes recorded in PEER_REVIEW. Version-specific release validation remains open|
|W1|P1 L|Writing editor, paste, rule explanations, individual edits, regional English and tone choices|Implemented locally with all three layouts, Review panel default. See [Write](docs/write.md). Limited rules and coverage.|
|W2|P0 L|Opt-in spoken dictation with cancellation, no background listener|Installed en-US recognizer, synthetic recognition and mocked Windows UI passed. No live microphone test.|
|W3|P1 M|Original local browser extension, explicit selection, no hidden page access|Manifest V3 ZIP verified in Edge extension origin. Edge action and real page selection passed via DevTools. Manual Chrome UI unverified.|
|F1|P1 M|Compare images locally|Split, Side by side (default), Overlay. Windows synthetic pixel, zoom, reset and tray guard checks passed.|
|F2|P1 L|Fill PDF and place a visual mark|On page, Side panel (default), Steps. Windows preview, actual Save As with a temporary target, disk readback, empty and populated destination refusal and retry passed.|
|F3|P1 M|Custom long side for conversion batches, compatible backup restore|Implemented locally. Real WebView, synthetic media and recovery tests passed. See [guide](docs/local-files.md).|
|D3|P1 M|Instagram post lookup and explicit recovery|[Guide](docs/instagram.md). Anonymous request reproduced denial. Synthetic post-to-queue checks passed. No authenticated download proof for the supplied post.|

D2 update. The real timer and marker, cancellation, changed-file rejection, sign-in link identity and rollback checks passed. A Windows login with live startup entries is still pending.

Write follow-up. Both engines pass the 40-case shared corpus. Isolated Edge and Windows UI tests cover retained reviews and privacy cases. Disposable Chrome and Edge passed the native action and internal-page denial checks. The US engine passed three synthetic phrases and silence. Live microphone accuracy and broader language coverage remain open.

## Recovery, conversion and Downloads follow-up

|ID|Priority|Scope|Evidence|
|---|---|---|---|
|B4|P0|Independent interrupted copies and safe publication|35126bd. Verified fresh-process resume, competing destination, descriptor failure, tampered prefix and Windows download marker on local NTFS. USB reattach pending.|
|B5|P0|Reconcile interrupted daily snapshots|35126bd. 21 schedule cases including both publication boundaries, disk corruption and stage substitution. No physical power loss test.|
|F4|P1|Exact width and height for still-picture batches|13f605a through eb529fc. Existing size menu and dialog, single batch, saved preference retained.|
|D3 follow-up|P0|Temporary link privacy, carousel attribution, expired-link recovery|27c5afb through eb529fc. Synthetic MP4 metadata readback, Windows UI and queue checks. No live account or real download.|

## W4 · Recorded speech

P1, local implementation 34555c9. The existing Write layouts offer an explicit file picker and a separate microphone choice. The file workflow supports WAV and four formats with installed FFmpeg, appends recognized text and retains review controls. [Limits and usage](docs/write.md). Controlled tests cover short phrases, silence, the decoded duration boundary, cancellation and dialog selection. Natural speech accuracy is open.

## Integration after 8135a2e

|ID|Scope|State|
|---|---|---|
|Q3|Screenshot selection under pointer movement|7d27bd4, regression and full suite passed|
|T3|Barcode, font pairing and subtitle utilities|8135a2e, five new entries verified in Windows|
|N4|Browser ad filter|All designs approved, default B Site panel. Implemented in 44b3810. [Browser-only permissions and scope](browser/lanes-filter/README.md)|
|F5|Rendered PDF comparison|All designs approved, default A Facing pages. Implemented in 6b7c031. [Visual comparison limits](docs/pdf-compare.md)|
|P2 remote|Phone presentation remote|All designs approved, default A Thumb pad. Implemented in c03c74b. [PowerPoint restrictions and live checklist](docs/presentation.md)|

## Media scope after 6706ae3

|ID|Priority|Task|Acceptance|
|---|---|---|---|
|F6|P1|Local video and GIF cropping, all three layouts, Free frame default|Synthetic pixel checks, loop and timing, audio track, rotation and stale input checks. [Guide](docs/media-crop.md)|
|H5|P0|Opt-in desktop replay with three layouts and Timeline default|Explicit consent, stop on hide and game, expiry, rolling memory budget, silent clip decode, no real captures. [Guide](docs/instant-replay.md)|


## Release evidence and local reliability

|ID|Review target|Proof required|
|---|---|---|
|Q4|Report rejected on crash, wrong version, missing checks or skipped required tests|bundle_report, runner_policy, source summary and installed UI smoke|
|D2a|One delayed start per Windows sign-in|Competing claims, stale selection, missing shortcut, old or foreign backup and one real marker process|
|W4|Write advice across browser and Windows|Identical curated English outcomes and protection of quotations in both engines|
|Q1a|Distinguish tray release timing from settled footprint|Samples at 600, 601, 603 and 606 seconds plus a second 35-second measurement|
|H5a|Extended replay retention|Two minutes of generated input, latest 60 seconds retained, decoded duration and cleanup|


## Deadline and compatibility pass

|ID|Required proof|Status|
|---|---|---|
|Q1b|Start releasing an eligible page at 595 s. Check the actual ten-minute sample without accepting a later success.|4a7c28b, 6853d42. The 30-second option remains separate.|
|F6b|Rotated crops, wrong HDR positives, selected video track and changes midstream|39bc1d8 and d4d0894. Guard against midstream pixel-shape changes separately.|
|F7|Small split RAR5 volumes|2209104, 041e009 and 096956a. Stored files only for the compatibility case.|
|N4b|Offline site interference and exception inheritance|e6f2821. Local Edge and Chrome profiles, 21 domains. Live-site checks outstanding.|


The application checkpoint 3469f2c includes the reviewed mixed aspect guard and final helper deadline fix. Q1b passed on the laptop at 129.09 MB private. F6b passed selected stream, midstream transfer and mixed transport pixel cases. F7 and N4b passed the defined fixtures. The remaining physical and distribution gates in REMAINING_TASKS still apply.

## Acceptance update through 604eb5b

|ID|Latest evidence|Remaining|
|---|---|---|
|Q1|The 595 s release passed at 600 s under the private-memory definition. 125% sustained playback passed. 150% had one failure before the playback update.|Keep both 150% logs with the final result. RSS exceeded 160 MB.|
|Q2, R2|The real theme toggle and protected draft passed. The publisher requires at least 128 ordered results, lifecycle completion and matching assets. The test driver skips install cleanup and process boosts.|Run the full driver in a disposable Windows desktop on the actual release artifacts.|
|H1, A1|Independent read-only Windows comparison passed charger, display, devices, endpoints and GPU. The GPU exposed zero NVML fan channels.|Obtain supported devices before control testing. Keep HDR unchanged.|
|Automation|Studio retries transient ledger failures in the same minute with bounded waits and fresh inputs. Simulated time jumps and a SQLite write lock passed.|Verify physical device events in an isolated environment.|

## Write and replay follow-up at f5ecbbc

|Area|Implemented and exercised|Remaining acceptance|
|---|---|---|
|Write and extension|Local agreement and auxiliary corrections, formal and casual request phrasing, 20 extra shared positive and negative examples, explicit selection with accept and undo in two browsers.|General grammar coverage, independent natural-language evaluation and voluntary real-user testing.|
|Recorded speech|30 minutes, 64 MiB and up to 36,000 UTF-16 units including the draft. Native file selection and local recognition checked with generated speech.|Long natural recordings, unsupported language packs, timestamps and speaker separation. No live microphone.|
|Replay|Optional 120-second selection in all three layouts. Local generated stream saved and decoded, with consent and navigation guards.|Real capture on suitable hardware, sustained high-resolution cost and protected-game testing.|

## Native verification follow-up

|ID|New evidence|Still open|
|---|---|---|
|Q2|Startup script diagnostics and six isolated browser cases. Clean initial, pre-hide, reopened and post-Tools checks in the disposable WebView.|The real installed hotkey, system inventory and tray trial in a disposable Windows session.|
|D2|Temporary shortcut validation, 30/60/120 s launches and cross-process duplicate suppression. Changed identity, quit and missing shortcut exercised.|True Windows sign-in, live startup registration and profile upgrade on a test account.|
|H1, H2|Ten profile handoff trials with real state journals and mutexes. Both contenders observed pending restoration data.|Device effects were simulated. Physical interrupted recovery remains open.|
|H4|Synthetic full-resolution capture pipeline, frame-count and rollover checks.|Real desktop and protected-game tests require explicit consent and compatible hardware.|

## Document and browser follow-up at 3709c8f

|Area|Evidence|Still open|
|---|---|---|
|Compare PDFs|Explicit local word comparison in all layouts, native picker and Edge tests, bounded diff and isolated extraction|Scans need OCR. No semantic inference. Fractional DPI tolerance is calculated.|
|RAR5|Stored split fixture with 3, 4, 33 and 130 parts, independent 8-part compressed and 4-part solid fixtures|Other Windows builds, unusual compressed tails and wider encoder compatibility|
|Browser filter|Disposable browser compatibility and rule migration checks|Manual live browsing and distribution|
|Tray|Deadline starts at 595 seconds and 600 seconds remains the independent measurement point|Repeat on the release package and other machines|

## Shortcut and media follow-up

|Area|Change|Proof boundary|
|---|---|---|
|Quit and shortcuts|Owner thread releases registrations. Ignore queued actions after Quit and stop delayed capture and link callbacks.|Simulated Windows messages, blocked reads and interrupted shortcuts. Real ownership requires an isolated interactive session.|
|D2 delayed startup|Installed trial covers the timer, cancellation, upgrade, rollback, repair, duplicate prevention and uninstall.|Generated marker and temporary shortcut. Windows sign-in and approval are simulated.|
|Write|Optional contextual spelling for payment, vehicle and licence terms across both editors.|160 shared cases. No general accuracy guarantee.|
|Crop|Correct the displayed scene for transport streams and sparse Theora. Include reflected rotation and additional encoding combinations.|Synthetic FFmpeg fixtures. Other versions and real camera files remain open.|

## Device and copy safety at f21222c

|ID|Implemented|Outstanding evidence|
|---|---|---|
|H1|Persist Legion mode or fan table Undo before mutation. Recheck AC at the write boundary. Distinguish definite preflight refusal from loss of the reply. Protect retries against stale Undo.|Physical mode and curve changes on a supported device.|
|H2|Revalidate the mouse, slot and live desktop values near programming. Stop on an unconfirmed backup or a changed device.|Physical unit identification and interruption. A last read is not an atomic transaction.|
|D1|Preserve paused copy identity across manual restart, nested folder replacement and case changes. Upgrade compatible old records after verification.|Physical removable-media change. Filesystem clones can share identifiers.|
|Write|Route both speech actions to an installed English recognizer and display the one used.|Only US English was available for real recognition. No live microphone test.|

## Tray, recovery and release safeguards

|Item|Acceptance|Evidence|
|---|---|---|
|Q1|Start idle disposal after 595 seconds, measure private and resident memory at 600 and reopen. Protect unsaved schedule edits.|See BENCHMARK_RESULTS and tests/tray_dates.cjs.|
|Q2|Quit the shortcut worker without losing a reply or hanging. Cover failure cleanup in installer trials.|tests/shortcut_queue.py and tests/bundle_report_test.py. Native acceptance remains separate.|
|AUDIO|Check all linked defaults and mute state before clearing recovery data.|tests/firmware_audio_test.py uses simulated endpoints.|
|C1|Require a matching tag for optional signing. Bind staged files to the tested ZIP.|build/ci_release.py and tests/release_assets_test.py. Hosted execution pending.|

## N4 browser filter 1.0.2

All three approved layouts remain available with Site panel as default. Active-rule consistency, preservation of distinct saved and active exceptions, recovery over 100 entries, stale popup safety and storage failures received local coverage. Offline browser fixtures cover all seven declared request types. Unattended Chrome persistence, managed browsers and live site coverage remain open.

## PDF comparison refinement aaafde6

Single-word replacements now support local character-level comparison of long IDs, selected unspaced scripts, joined emoji and combining accents. Existing layouts, opt-in extraction, word comparison, text limits and preview fallback remain. Semantic and cross-page alignment are outstanding.

## PDF choice support through 0be3bf2

Editable single-selection AcroForm fields now handle separate option codes and labels, mixed plain entries, explicit blank selections and undo to an unselected state. Includes independent renderer and worker checks. Keep multi-selection, editable combo text, radio groups and complex forms open.

## Multiline and radio fields

e57128d supports bounded multiline text in all three PDF form views. 16aed60 adds single-page radio groups across the same views. Source, UI and Windows checks include failure cases. Remaining form work includes multiple selections, editable combo boxes and complex group structures. Continue to refuse password fields, rich text, executable content and signed originals.

## Multiple-selection PDF lists through 8a76bb6

All three existing layouts now handle plain and paired options, disjoint selections, ranges, clearing and undo. Option order controls the saved labels, export values and selection indices. Verify visual results on other Windows versions.

## PDF package acceptance on 4b5fe64 app code

Eight packaged checks passed. Native file opening and Save As used generated files. Cancellation was simulated. Check 50a0ad3 adds exact native filename validation, confirmed by replaying captured results. The historical mismatch remains unexplained. See checks/packagedProofPDF.log in the handover.

## Local follow-up b405dc6

| ID | Scope | Evidence |
|---|---|---|
| Q1 | Tray artwork | 77cb0be uses the bundled 64 px image. Regression test saw 1024 px before the change. Both memory measures remain separately tracked. |
| F2 | Native cancellation | The Windows picker and Save As checks now require an actual Cancel click in the disposable process, preservation of state and successful continuation. |
| W1, W3 | Correspondence and spelling | Desktop and extension share 184 acceptance cases and 104 typo pairs. Review remains opt-in. Extension 1.0.1 built locally. No browser installation. |

## Source checkpoint ee5baee

| Area | Evidence | Remaining |
|---|---|---|
| P1 archive volumes | e4157d9 validates membership at preview completion, extraction start and publication. Checks cover new, duplicate and legacy sibling naming. | Forced termination can leave private temporary extraction folders. Recovery needs verified ownership before offering any cleanup. |
| W1, W3 | ee5baee brings the optional browser popup to 36,000 UTF-16 units. The new DOM test and serialized selection checks passed. | Live toolbar and selection tests for the new version require a disposable browser trial. |
| Video and GIF | e19e891 checks track orientation before preview and export. Portrait H.264 and HEVC previews, crops and audio passed. | Real camera files and dynamic frame-level orientation remain unverified. |

## Post-integration verification at 509579b

Archive staging at 7e4cb7e now verifies file identity, content and available space before publication. Recovery after abrupt process loss remains open. Release validation now includes the previous updater and packaged tool checks. See the 509579b test correction in PEER_REVIEW.
