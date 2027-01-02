# Progress

## January integration 87b21e1

The three parallel workstreams were reviewed and integrated locally. The crash test terminates a synthetic writer process and verifies that only the original staging folder appears. Tests cover live jobs and a blocked journal. The first packaged PDF choice comparison found seven differing gray pixels in synthetic text. Keep that failure with the follow-up evidence.

Replayed the original synthetic choice images, corrected the comparator and ran the complete packaged suite from the same CRLF checkout that produced the ZIP. A preflight from a second LF checkout correctly refused a byte mismatch. All 11 checks passed on the original package. The test-only commits are d63cbf9 and 12ab4b8.

The January tray test used the native icon branch on fcc7833 with a disposable profile. Home averaged 1.111% of one core. The page closed by 596 seconds. At 600.001 seconds the process tree used 119.92 MB private and 175.23 MB resident. Reopen took 0.50 seconds. Private memory passed, but resident use exceeded 160 MB by 15.23 MB. Other tests ran concurrently. This is a source measurement, not a signed package measurement.

## Earlier checkpoints

- Created local/next-integration from eb24cde. Reviewed the 1.69 handoff and the 2.2 release record. The 1.69 window patch is superseded.
- Dispatched dev/next-metrics, dev/next-thermal and dev/next-mouse. Baseline Toolbox catalogue passed with 240 unique entries across 12 categories.

## Integration checkpoint

- Confirmed both v2.2.0 tag checks and main succeeded. The optional SignPath job skipped. Release verification updated outside this tree.
- Merged f190098 (CPU lifetimes), 48c724a and 022fcd4 (thermal verification and ownership), df147a4 (Logitech), 172471b (Home sampling). Follow-up mouse recovery remains under review.
- Added CSV bar charts, JSON Schema inference and PDF booklet printing to the existing local workers and bridge. Catalogue has 243 entries in 12 categories.
- Corrected two invalid test harnesses and added clipboard exclusions for Toolbox-generated passwords. No personal clipboard or hardware changes.
- First integrated run found two issues in 157 Python checks. The refresh test failed its setup while simulating a crash and the page walk expected 30 Data tools after two were added. Updated the evidence checks and scheduled a full rerun.

- Merged the evidence review at d0e2ca5. See [source coverage](docs/next-coverage.md). Validated both public tag checks, confirmed optional SignPath did not run.
- Completed real WebView checks for the generated Letter PDF and copy bridge using a fake clipboard writer. The first 157-suite run had two failures. Both were test assumptions, one obsolete catalogue count and one unchecked crash scenario. The corrected crash probe passed independently.
- Added exact phrase masking with overlap, bounds, case and missing-pattern tests. No masking guarantee for text the user did not explicitly select.

## Integrated local code through 9409d47

- User selected all three delayed-startup layouts with Timeline as default. Integrated the planner, Windows bridge, Settings selection and installer argument handling. Cancellation covers pending shutdown, a disabled shortcut and a changed app. A temporary Windows shortcut verified the COM reader. Existing Startup entries were not touched.
- Merged mouse recovery follow-ups through c9683f6, foreground sampling through ed4a2de and display work through 54d130b. The first broad Python run failed two checks. The next 157 passed. The expanded 159-suite run also passed. These runs exclude the signing key suite. Concurrent merges were followed by focused checks, as recorded in BENCHMARK_RESULTS.
- Six new local Toolbox utilities brought the count from 240 to 246. All six were exercised through the isolated desktop harness.
- The installer shortcut fixture initially indexed a description-only fake call incorrectly. Corrected the fixture and reran installer and startup_launch successfully.
- Preserved local test extracts in the Codex workspace under outputs/Lanes-next. The public website, repository and existing Windows installation were not changed during this batch.

- Froze application code at 9409d47 for a separate checkout. The 5.967% peak failed the Home CPU criterion. Opened separate investigations into attributing that cost, backend work and the hosted runtime warnings. No change to the threshold.

- Detached checkout 9409d47 finished with 159 passing Python suites, 49 passing frontend suites and 70 valid scripts. Signed update testing remained excluded.
- Follow-up branches added separate process totals and Node 24 actions. Review caught failure masking in CI. A real WebView reproduced the hidden heartbeat, then confirmed the closed panel had no animations. The baseline remains 2.2.0.

- Checked the three layouts separately. The diagnostic sweep passed. Consecutive Home intervals still exceeded the CPU budget once. Verified both sides of the heartbeat gate after tray wake.
- Completed the conversion changes through a36103f, including a real Windows decode check using generated files. Merged the Business, Media and Developer branches in 35385b2. The 251-entry catalogue, direct desktop exercise and UI follow-up are recorded in BENCHMARK_RESULTS.

- The 159-suite rerun at a36103f passed. After the added key approval, the immutable ae21c79 checkout passed 160/160 suites including signed_update. The temporary WebView in the aligned Toolbox test initially observed a new document before its state existed. Added a readiness check and verified a complete retest with no edits to live data.
- Rendered all three options for Write, PDF and image comparison across 375, 960 and 1440 pixels in Edge. Only Write has user approval to become an interface. PDF and comparison are samples, with no access to real files.
- Integrated Write in 83768b1 with a bounded desktop capture, cancellation handshake, correction editor and standalone extension. The original desktop entry test caught the launch button race. The integrated exercise passed after the button became available only when ready. A later test opened on Apps and failed the inherited Home precondition. The standalone exercise now navigates directly to Toolbox and retains the wake and shutdown checks. A prior failed run timed out draining replies during shutdown. This deserves monitoring on slower systems.
- The user authorized disposable test keys only. No approval for signing or publishing a new version was inferred.

- Application snapshot 83768b1 passed 164/164 Python, 73 syntax checks and 50/50 frontend suites. The standalone Write test at 5878a5e passed its complete exercise. The local update ZIP was not signed and no new deployment occurred. Preserved the optional developer extension and verification summaries in outputs/Lanes-next.

## File tools integrated at 66c595d

Both B defaults and all six approved layouts are wired into Toolbox. The Windows test first used a simulated stream, then a real browser-private disk file. Both round trips succeeded. The Write window also passed correction, undo, simulated speech, late replies and draft protection.

## 6590575 integration

Convert custom limits now pass validation in both the live preferences and backup recovery. Resizing handles still pictures, bounded animations, icons and video GIFs. A 400 × 200 generated PNG converted to 160 × 80 in the Windows window. An odd limit was rejected and the input remained byte-identical. The combined test reran the image comparison and PDF copy after renaming the PDF fixture to avoid colliding with the new media benchmark fixture. Accelerated release used 142.90 MB private and reopened in 1.47 s.

## Acceptance freeze at a01f85b

Final GIF disposal test, opacity blending and negative visibility test added. Performance diagnostics for all six combinations completed under 5% at 174d65f. Single-sample results remain separate from repeat acceptance. Detached clean checkout Lanes-qa-final167 started the 167-suite run and QA packaging at a01f85b.

## Instagram lookup

Reproduced the signed-out login requirement on the supplied permalink. A clean Edge session restricted to page metadata returned “Post isn't available” with no video, article or Open Graph media. The revised lookup offered the explicit Instagram option. A disposable Windows WebView with synthetic post data confirmed the click, selection and queue arguments. No Instagram content was downloaded. No personal browser session was used.

## Integrated checks

At 8910c1b, all 168 Python suites passed with the eleven load-sensitive suites run separately and three workers for the rest. This includes signed_update using disposable keys. At 0e7ebe3 a new regression in the fetch suite caught a changed sign-in message for another provider. Commit 18e23d6 scoped the change to the Instagram worker.

At 18e23d6 the cross-provider regression passed with the original YouTube assertion. The QA ZIP, installer checksum, packaged workers and frontend passed. Started an isolated three-sample Home and full ten-minute tray check.

Full tray cycle passed on 18e23d6. Started a complete 169-suite Python check on the same detached checkout after the cycle.

d4ea264 passed all 169 distinct Python suites across the interrupted run and its continuation. Rebuilt and checked the local package.

The isolated installer lifecycle passed. The Home CPU matrix passed all 18 valid intervals. One additional attempt failed the visibility guard and remains recorded. See BENCHMARK_RESULTS.md. No new deployment.

The rehearsed version upgrade and both rollback paths passed, including the rerun after review. The next release still needs actual signed updater acceptance.

Delayed startup now checks the sign-in shortcut target and handles blank process names. A live 30-second timer test confirmed launch, rule removal, changed-file rejection and stop while waiting.

Completed the 40-case writing review, privacy and state fixes. Packaged the reviewed six-file extension separately from the earlier preview.

3682edc adds confirmation of speech worker exit and job-based crash cleanup. Real engine synthetic speech and silence passed. Temporary Chrome and Edge profiles passed restricted page and ordinary page tests.

Integrated commit 3682edc passed 169/169 in one run. Both packaged Python runtimes passed the speech lifecycle and recognition trial. No new release or installation.

457b749 integrates native PDF publication and tests. The isolated WebView exercised cancellation, occupied targets, native dialog acceptance and content readback. Began complete 171-suite validation after independent review.

171/171 integrated tests passed. Packaged PDF tests passed on python.exe and pythonw.exe with captured output. The real Windows picker test passed and the output was independently parsed. No release, installation or user PDF changes.

## Local recovery and Instagram checkpoint

35126bd protects independent partial copies and scheduled snapshot publication. 27c5afb and 0ba240e protect Instagram metadata, add lookup after expiry and retain post association on direct carousel items. 13f605a and 0ba240e implement one-batch center crops with active size feedback. eb529fc preserves numbered labels and explains retry sizing.

A signed-out lookup and isolated Windows UI checks are distinct. No account sign-in or genuine media download occurred. The local QA ZIP and setup are unsigned development outputs with the existing version identifier. They must stay separate from release files.

The complete 13f605a run finished with 172 distinct passes and zero failures. The final two refinements received focused reruns, package checks, two Windows UI runs and the full frontend pass.

## 8135a2e

Completed recorded speech, pointer selection fixes and five Toolbox additions. The first sweep failed shots. After reproducing and fixing it the full rerun passed. Rebuilt and checked local QA packages, exercised installer recovery and tested scaled Home. Three offline design previews passed Edge checks and the owner selected all nine layouts. Their implementations are separate from this baseline.

Local contributor preview refreshed from the 8135a2e interface. The 49-second H.264 export contains 1,176 captioned frames at 1920 by 1080 with no soundtrack. A first preview revealed a blank GPU shot. The corrected export was sampled across the timeline. Demo PC data and mode changes are simulated, with real local JSON formatting. Saved alongside a draft post outside the repository. Nothing posted.

## d970374 and 41bf332

Combined PDF comparison, PowerPoint remote and a separate browser filter. Exercised two actual Open dialogs, simulated cancellation, tested local browser request filtering and phone sessions. All nine approved designs have implementations. Side panel is the filter's default layout inside the extension popup. The final browser build corrects inherited exceptions and provides an explicit recovery action when disabled settings are corrupt.

The combined 177-suite run passed with matching suite names. Both affected archive suites passed after the test-only addition 99264bc. All 59 frontend suites passed after browser review. Rerun full checks if release code changes.

Implemented replay lifecycle, indicator, consent and three quality choices. Added a disposable WebView exercise with a generated-only guard, a separate performance benchmark and explicit skip reporting. Established rollover and frame counts on every preset. The first stalled-guard test observed four seconds still buffered. A separate timeout now discards that data and the regression passed.

## Local handoff after 655d2fc

181 registered suites passed on a3db6af. Seven affected Python suites, 60 frontend suites, packaged checks and disposable installation and migration passed after replay and crop hardening. The current local release remains on hold. Old logs and QA artifacts are historical, not downloadable releases.


## 55fcb65 validation checkpoint

- Reviewed Windows sign-in, report integrity, replay retention, tray timing and English review suggestions. Changes committed locally. The latest Write extension was built separately from the desktop app. No installation in the user's browser.
- The first 184-suite run on 3a6ad0e marked two aggregate summaries as failures. Both printed zero failures. Reproduced and fixed the runner, verified both suites and started a clean run with individual verdicts.
- An early installed-window trial failed while reporting non-ASCII diagnostics. The updated harness uses UTF-8 and printable diagnostics. An extracted bundle and a temporary installed copy then passed. The original child error was obscured, so its precise cause remains unknown.
- The first 590-second suspended measurement ended without its timer and is invalid. A new check rejects changed timer identity or wake before sampling. The next run uses a separate profile and checkout.


## Local validation results

The clean checkout remained at 55fcb65. Individual strict results reconciled to the aggregate 184 passes. No test suite used a hosted exception. A repeat tray run completed without interruption. All 74 changed application files matched the ZIP. See BENCHMARK_RESULTS for the exact 600 s miss. Benchmarks used the local Windows laptop and a disposable profile. The longer replay used synthetic input only.


## Compatibility verification

Local Edge and Chrome 159 both passed the same five offline storefront cases. Each of the 21 configured hosts was requested with filtering disabled, then blocked with filtering enabled. Ordinary first-party scripts, images, CSS and local checkout submission continued. No real profile, customer data or live site was used. Renderer and browser-native network traffic were not measured by packet capture.

Rotation and codec tests generated H.264, HEVC, VP9, AV1 and MPEG-4 samples and checked outputs. The tiny two-volume RAR5 fixture now extracts correctly without changing either source. The initial workaround passed all 105 truncated prefixes without output. Follow-up review added malformed metadata cases.


## Latest integrated results

Frozen application 3469f2c passed 184 strict local suites, 80 JS syntax checks, 60 JS suites, ten isolated package suites, disposable Setup and ZIP rehearsals, interrupted upgrade recovery and the installed WebView probe. Verified individual suite JSON against the start and end Git revision. No tracked or untracked changes remained in that test checkout. No version promotion, laptop update or public distribution.

## Local validation after 9431a55

The 595-second tray timer was still asleep at 595.001 s, closed at 596 s and used 129.09 MB private at 600.000 s. Resident size was 179.54 MB. A separate first-run Windows WebView check passed all three top-bar theme layouts and protected a Unicode Write draft through the accelerated timer. Clearing the draft allowed release and a 0.82 s reopen.

The 125% Windows playback run passed 9/9 intervals. The first 150% Sidebar interval exceeded 5% of one CPU core. It measured 1.596% for the root and 4.302% for descendants. We cannot retrospectively attribute that to one child. Further measurements now break down child CPU without retaining identities.

## Recovery remediation

The 604eb5b package passed the installed smoke and lifecycle tests, but the strict Python run reported wired and recover failures. The wiring helper moved to its caller. The delayed-start race was reproduced, guarded with per-parent ownership, then extended to serialize same-session recovery with replacement startup. The focused synthetic recovery, busy faults, wiring and mode look cases passed. The exact integration candidate for the next validation is 56ede97.

## Final checkpoint

The 56ede97 validation passed 184 strict suites, 80 script checks, 60 JavaScript suites, ten packaged checks and the isolated installer and installed idle checks. Each JSON result was verified. Keep the initial failure log. See FINAL_REPORT.md for sign-off boundaries.

## Write and replay

Added bounded 15-minute recording transcription, desktop and browser language rules and an optional 120-second silent replay. Independent review identified inverted questions being rewritten incorrectly and the two-minute timeline using the wrong spacing. Added regression fixtures, corrected both, and made the transcript status flag possible missing words. Chrome and Edge temporary profiles passed native action, selection, review, accept, undo and sensitive field tests. The 15-minute native PCM test passed at 16 kHz. Preserve the separate default-voice omission as a recognition limitation.

## Windows acceptance on 4434a78

The reviewed application passed all 184 strict Python suites, 80 script checks, 61 JS suites and ten package checks. The change to the opt-in replay probe after that checkout added 720p choices only. Both were exercised. The application source is identical to the tested tree. The new evidence includes six page startup cases, ten recovery handoffs and the separate delayed-startup lifecycle. Full native and live device approval gates remain open.

## 3709c8f

Recovered two native Windows failures. The renderer returned 2164 by 2800 for a 1400-pixel request. The corrected page measured 1082 by 1400. Clearing a pending preview allowed a second selection before the worker lock was free. After correction, all four generated Windows selections, amount changes in three layouts, clear and reopen passed. Started fresh combined acceptance including a full timed tray interval.

Verified the current full-length tray interval and recovery after wake. All 184 strict reports, 62 JS suites and ten packaged checks passed at 3709c8f. See BENCHMARK_RESULTS.md.

## Shortcut, startup, Write and crop changes

Reproduced a screenshot action after Quit in the fake message loop. Testing delayed worker execution then exposed additional capture and link races. Corrected dispatch, interrupted requests and worker entry and rechecked after blocking reads. The installed idle trial now includes header theme switching, protected Write text and the optional 30-second tray preference.

The initial media review found a wrong scene on transport streams. Additional review exposed subsecond selection errors on sparse Theora. Write review caught ambiguous seasonal verbs. Both issues have regression coverage.

Combined acceptance verified at a71b36f. The final detached checkout was clean. Installed and source check results are in BENCHMARK_RESULTS.md. No production deployment actions taken.

## Device recovery and speech follow-up

Cross-review reproduced late DPI changes during a sector read, AC loss during fan validation, an interrupted Undo that could select a stale target, and a refused request leaving a misleading Undo. Added corrective guards and simulated regressions. A separate review reproduced copy redirection at the destination root, then a nested folder and direct selection of that folder under different capitalization. The final changes also handle missing legacy partials.

The regional selector ran with generated recognizer inventories. An in-memory phrase requested New Zealand English on a machine with only US English. The local recognizer reported en-US and returned the seven expected words.

Final safety checkout c82ee9a passed combined acceptance. Exact results and scope are in BENCHMARK_RESULTS.md. Older intermediate builds are superseded. Personal installs and release channels remain untouched.

## Windows follow-up

Integrated private Windows shortcut queue coverage (5236d79), installer error cleanup (7f45125), linked audio safeguards (5a002c6, 517c98d, eb4ed3f, 2f05bce), time field protection (1f3d7e0) and release preflight (2da30f3, 38632f0, 4c4aaf1). The independent ten-minute timer ran against 38632f0. Subsequent audio and publisher edits are separate from the idle code. Use the GateQA records for final package and source evidence.

## Local transcription through ef3fed1

9f9b577 updates duration, worker timeout and transcript transport. 9c9ed3b extends the desktop editor and replaces repeated scanning of unfinished tags. ef3fed1 exercises real selection, exact length, spaced phrases and the byte boundary. Direct browser checks passed on fresh Chrome and Edge profiles. Separate speech comparisons and a three-choice interactive design preview are in the local handover.

## Recovery and archives through aa4f2c6

0ab6c3a and 2708e2d reconcile verified copies after interruption between final rename and journal cleanup. 6f72738 and 7c16e6f rearm daily backups after transient locks and unexpected errors. aa4f2c6 reads large split RAR5 files with a short last volume through bounded callbacks. Independent and generated fixtures, the queue, and the three WebView extraction layouts passed.

## Optional filter through ea525cd

4d6dc02 extended browser compatibility tests, 9b396a2 added storage regressions and 3a64ec2 hardened the package builder. ea525cd corrected rule recovery and stale UI state. The 1.0.2 QA ZIP was built twice with matching bytes and tested in both browsers from the archive. No desktop source changed from 209c252.

## Inline PDF comparison through aaafde6

Reproduced the whole-token problem, added an independently authored WebView fixture, implemented bounded highlighting, corrected three review findings and passed both picker variants. Confirmed that the temporary Chrome filter test cannot prove persistent use.

## PDF export pairs and QA packaging

20dcbac added choice handling after independent failing tests. 0be3bf2 extends the disposable WebView test to undo an initial selection and read back the selected code from disk. The new unsigned local QA archive used 20dcbac application files. The later change affects tests only. No personal installation or publication.

## Integration through 16aed60

Independent branches added multiline input and rendering tests, then radio parsing, controls and rejection tests. Both combined snapshots passed the full strict Python run. The latest checkout fast-forwarded to 16aed60 and matched the final recorded test hash. Nothing was deployed.

## Multi-selection and preview diagnosis through 4b5fe64

Multiple selections are implemented locally. Source checks and real Windows Save As passed. A packaged single-choice pixel comparison failed and an instrumented run later hit a renderer timeout. Hold release acceptance. The isolated worker now reports a preview timeout accurately. A native renderer experiment remains outside the application. No signing, installation to a personal profile or publication.

## 50a0ad3

The package runner continued through both WebViews and confirmed all eight fixtures. An independent reviewer rechecked the final diff and the six expected filenames. Full comparison output replayed successfully through the stricter verifier. Source recheck passed after adding image retention.

## Integrated follow-up

Built an unsigned QA package from b405dc6. Both packaged launchers passed bridge tests. The first native cancellation harness rejected its own Save As success message. Rebuilt tests now check the exact line and retain a failed run for comparison. All eight packaged PDF tests passed on the new build. Frontend checks passed for 80 scripts and 64 suites. A separate local 1.0.1 Write ZIP matched the six sources byte for byte.

The new packaged Write editor passed correspondence edits, explicit acceptance, Undo, synthetic dictation, cancellation, draft protection and reopen. Installation, same-version update, repair and removal passed in a disposable profile, including shell launches, appearance controls and early tray release. No personal install or signing.

Verified all 184 per-suite reports for b405dc6. The 368 previous reports in this handover cover two older snapshots and are not additional coverage of the current build.

## ee5baee

Integrated archive verification, camera orientation validation and Write popup limits on local/next-integration. Verified all three tools in the Windows WebView with generated content and the popup in a headless test page. Built Lanes-Write-ee5baee.zip. No browser installation, release signing, remote push or laptop update.

## Post-integration verification at 509579b

Integrated the release evidence checks in e37480f and archive protections in 7e4cb7e. Fixed a false positive in the wiring audit in 509579b. Verified the failure returns when both calls are removed from a disposable copy. Windows still registers 2.2.0.
