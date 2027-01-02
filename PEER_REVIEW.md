# Independent review

## January integration 87b21e1

Independent review reproduced the missing path on initial pin failure, then caught recovery paths in settings, stale records masking valid stages, a queue snapshot race and a live extractor showing as failed. Rechecked the fixes including a sharing violation and two separate cleanup edge cases. Tray review reported stable handles after 51 icon cycles. Crop review prompted an AVI missing-probe regression and an update to the user guide.

Independent replay reproduced the PDF failure on seven antialiased pixels with 157 intensity levels of aggregate drift per channel. The new check requires exact PDF drawing bytes, identical ink at half coverage, no changes outside the field and less than 255 total shading levels per channel. It rejected deliberate ink changes and a single-level change outside the field.

## Earlier checkpoints

2.2.0 fresh review led to fixes in Baseline, recovery routing and cancelled probes. Post-release reviews are listed below.

## Post-release review and fixes

- Data reviewer reproduced decimal rounding and extreme-value underflow. The chart now preserves exact input text and rejects nonzero underflow. Fixed obsolete tool totals. Verified the 200-row chart and schema depth and field limits.
- Metrics reviewers found missing child data and two invalid window test splices. Added explicit incomplete/failed measurement handling and repaired both splices. Both real desktop probes subsequently passed.
- A separate PDF reviewer rendered four rotations using Poppler. An out-of-bounds crop exposed material beyond the original paper. The transform now refuses it. Empty indirect annotation arrays are accepted and actual annotations refused.
- Thermal review found retarget recovery could overwrite another fan controller and a failed firmware Undo could lose its marker. 022fcd4 adds ownership and final readback tests. Hardware tests here are simulated.
- Mouse review reproduced backup pointer loss during failed flash and unverified settings after disconnect. Corrective work is recorded below.

- A follow-up reviewer validated the previous-marker fan repair with a fake NVML device. Legacy interrupted writes without a progress counter can restore only matching previous targets. The fan panel warns that remaining targets may still be manual.
- Review of 5048b01 found a remaining blocked-slot path, an unverified live restore after write rejection and a same-model replacement ambiguity. All three were reproduced with fakes and returned to the mouse branch.
- Independent runs of the private clipboard, CPU counter, Home sampling and PDF checks passed after the first corrections. The installed app was not used for these tests.

## Final integration review

- Resolved a two-device journal deadlock and verified original DPI and polling before clearing an unchanged flash. Reproduced and fixed a second case involving legacy manual desktop and slot recovery. A rejected backup restore now retains the same protections as a fresh write. The final mouse branch passed 47 simulated checks. Two identical devices that consistently lack unit IDs can still be indistinguishable on one connection.
- Startup review found a COM class argument error, missed sign-out cancellation, approval of changed executables, stale shortcut status, a timing race and removal followed by reapproval reviving an old timer. The adapter uses the class GUID, validates the selected file on both sides of consent, checks local approval revisions, rechecks lateness at launch and handles shutdown. Switching automatic startup refreshes the panel. The manual Startup shortcut also starts the timer.
- Exact masking passed 7,500 overlap comparisons. Corrected the maximum 32-line limit for 256-character inputs. A separate reviewer checked 92 adjacent shifts across calendar boundaries. JPEG review omits metadata values. It does not certify safe sharing.

- The integration reviewer identified two late cancellation paths. The last guard now checks for shutdown after re-reading the shortcut and immediately before opening the file. The adapter also requires a valid Windows disabled state and refuses an unknown value. Fake-clock, shortcut and installer tests passed. A real sign-in still needs a spare Windows session.
- The final installer test checks that a new installation has no Startup shortcut by default and that upgrade adds both required flags solely to an existing Startup link. This is a synthetic transaction with a simulated writer.
- Home review verified state and fallback handling in synthetic process trees. Browser-level tests count actual writes and retain user focus. The integrated page and fault suites passed.

## Follow-up checks after the frozen pass

- The CPU reviewer found two active animation selectors inside hidden All tools. A real WebView reported both lanes-beat and lanes-halo while closed. The updated selectors require the panel to be open. Review asked for a post-wake open and close assertion, added in b647d6e.
- The timer reviewer confirmed parent and descendant values add up before rounding. The sampler remains part of the parent and the budget is applied to the raw tree total. The harness now rejects overlapping scenarios instead of silently skipping one.
- The workflow review found no permission change in ac240e7. It identified a missed PowerShell exit-code check in the previous CI workflow. Commit 40e45cd stops on earlier failures. Optional SignPath v1 still declares Node 20 and was left unchanged. Hosted execution is pending a future authorized push.

### Image conversion

Review established that Convert already accepts batches with preset longest-side limits. The single-image Toolbox utility accepts a target width or bounding box and keeps proportions. Tests added to the conversion suite check orientation, downscaling and no enlargement. Removing the process-wide Pillow override preserves image safeguards across users of the same library. Conversion now applies the limit before Windows allocates the software bitmap, and icon conversion fits a bounded 256-pixel square before padding. An independent reviewer caught that the optional HEIC test did not supply the new Windows limit. The fixture now supplies the limit and fails if the preflight unexpectedly refuses the input. A separate PNG test exercises both WinRT outcomes even without an HEIC encoder.

### Final five utilities

Independent reviewers checked each of the three module diffs. Currency arithmetic uses integer minor units and the currency's number of decimal places. UTF-8 timesheets reuse existing overlap rules. The YAML export targets 1.2 and preserves numeric spelling. Older parser rules, including PyYAML safe_load with some exponents, can read exponent notation as text. The XML export uses fixed element names and escapes user-supplied keys. A reviewer found a possible wrapping and alignment issue with stereo displays. The waveform result now uses unwrapped fixed-width text and switches back when another tool opens. The WebView probe checks this and an exact YAML result.

### Write and speech

- The reviewer identified a cancellation race before the native capture starts. The bridge now requires a unique, short-lived preparation and a matching ID to consume it. Stop invalidates the UI generation and requests native cancellation. A late result cannot replace the draft. A failed cancellation reports uncertainty. Minimize, hide and shutdown paths were reviewed. Mocked cancellation and capture passed.
- Regional checks no longer force an -ise preference or replace capitalized names. The extension rejects oversized selections. Accept checks the resulting draft length. The editor labels each suggestion button for assistive technology and returns focus after an action.
- Review also corrected stale claims about filtered suites, batch resizing and which tests exercised generated files. The English reference sources appear in docs/write.md. No claim of complete grammar checking, support for every English variety or full equivalence to another product.

## Image comparison, PDF and Home

Reviewers cross-checked the comparison and PDF implementations. Fixed retained PDF input references, focus on reopening, preview retry, locking before preview, delayed picker after leaving, stale appearances, parser message disclosure and target changes. PDF parsing and rendering now have a 512 MiB limit per process. An independent reviewer confirmed source bundle inclusion and job layout. The browser file picker cannot distinguish an existing zero-byte destination from a new file. Review caught an abrupt transition near 100% in Overlay. The isolated canvas layer now crossfades both images and tests check 99% and both endpoints.

A separate reviewer checked the read-only Home session fast path. Process ancestry indices and action eligibility checks are unchanged. The synthetic rendering test does not estimate full-window CPU.

## Recovery and uninstall

Independent review caught custom sizes rejected by Recovery, output paths bypassing size limits and startup removed before checking for a locked entry point. The revised flow stages the entry point, preserves the sign-in link on a locked entry point, and restores the original if the link is locked. A concurrent replacement is preserved. Fixtures tested both locks and concurrent replacement in scratch storage. A reviewer independently reproduced transparent GIF trails. Added pixel tests for resized, full-size and already-small GIFs. A synthetic negative test now rejects any sample interrupted by a hidden or reloaded window.

## Load-related failures

The concurrent suite reported two polite-only application failures. A deliberately delayed Tk window reproduced them. The same PID became correctly classified after readiness. A 12-second delayed setup passed with a 13.3-second observed wait, one close request and zero terminations in the revised fixture. The prior failing log lacks timing, so this reproducer cannot prove the original cause. The harness now uses a unique executable and tracks only its own test processes.

## Converter and Instagram follow-ups

A second reviewer identified a Stop operation waiting on a stalled rename and an Edge helper returning before its final PDF trailer. Stop now signals immediately. A rename already underway may finish. Staged PDFs wait for completion within the existing deadline and are validated before a final move. Nine synthetic Edge export checks exercised these cases.

The Instagram review exposed stale navigation results and contradictory sign-in errors. The revised picker invalidates candidates on navigation, bad reads and timeout. Explicit privacy, removal and protection errors take precedence. New tests cover a different post, unrelated host, malformed URL, incomplete video and cancelled navigation.

A restart could leave Try again visible after the temporary media source was gone. Review confirmed the fix at 0e7ebe3. Look up post again uses the original post, while a valid protected source keeps normal resume behavior.

A cross-provider regression detected by the original fetch suite is documented in BENCHMARK_RESULTS.md. The YouTube assertion was retained. Instagram-specific permission checks now use the validated post URL from the job.

## Desktop boxes

An independent review found that the original foreground handle could be stale when Tk finished startup. d4ea264 checks ownership of the foreground window before restoring and rechecks that it is still current. Simulated checks cover retained Tk activation, an external foreground owner and a late switch. The Windows test samples foreground owners during drawing. It cannot rule out momentary activation within Tk startup.

A fresh static reviewer checked d4ea264 and identified no blocking defects. The physical test checks retained focus. The original test did not record ownership, so the cause of that specific switch is unknown.

The installer reviewer flagged inherited environment paths during the build probe and potential drift between staged and working sources. The revised upgrade harness isolates the build environment, checks tracked changes against HEAD and runs the migration test from the snapshot. The isolated rerun passed.

The reviewer checked shortcut creation in both installers, suggested explicit negative target selection and checking redirected profile paths, and identified a false positive from an invalid test executable. The revised test uses a modified program, counts actual launch calls and verifies the exact skip reason. Review of the process snapshot fallback found no blocker.

Parallel reviewers found malformed verb suggestions in questions and compound subjects, protected span errors, uppercase ER mistaken for hesitation, private ARIA role variants, lost suggestions on cancelled imports and a CRLF length error. Added regression checks and corrected the engines and UI. Follow-up review found inversion and ambiguous word errors. Both engines now pass the additional examples.

Independent review found that cancellation acknowledged an attempted kill even if Windows denied it, and a crash could leave the worker alive. The worker now receives a token only after attachment to a Windows job. Cancellation captures the correct child and confirms exit outside the bridge lock. The follow-up review flagged a narrow timing gap before the token write. The write is now serialized with cancellation. Real child tests verify explicit stop and parent loss.

Review identified a stale save approval when Clear overlapped preview generation and a temporary file leak on buffer construction failure. New tests reproduced both. A separate lock now allows a matching ticket to be revoked during preview or selection. The stream context owns the descriptor through construction and cleanup. The reviewer independently reran both suites and reported no production blockers. The opt-in native dialog check now waits for picker entry and rechecks the button before confirming.

## Independent findings after 56a3b12

Review reproduced failure to read an existing Zone.Identifier while holding DELETE access. Read it through a sharing-compatible handle. A name swap after reserving the daily schedule published unrelated bytes. Publication now retains an exclusive handle, and cleanup checks identity. An in-place edit with unchanged timestamps prompted two digest checks. A second reviewer test showed SQLite could accept a damaged file through cached pages. A separate read-only connection now verifies disk contents. Regression tests failed before the corresponding fixes.

Instagram review reproduced a temporary address in MP4 metadata and found missing attribution on carousel results. Only approved public permalink metadata and controlled labels remain on those paths. Review also caught the inactive size label during conversion, loss of carousel numbering and misleading crop retry language. Corrected each and added automated coverage for the active size and permitted labels.

## Recording cancellation

Independent review reproduced successful cancellation while the decoder still owned the bridge. The regression failed before the fix. Each recording now has a completion event that covers file selection, decoding and recognition. Cancellation waits outside the bridge lock, reports failure if cleanup cannot be confirmed and suppresses the late response. A second visibility check prevents a cancelled request from opening a stale picker. The worker skips the separate FFmpeg version probe that could delay cancellation. The reviewer also confirmed silence between phrases and measured encoder padding at the exact MP3 duration limit.

## Capture and Toolbox

The first full run exposed a test window taking actual pointer input. An injected Tk press selected #C03020 before isolation and no colour afterward. Replacing an ineffective drag assertion exposed a second defect. Release-only drags and pointer movement during dispatch could change the selected area. Independent review checked the fix using the event's root coordinates including negative coordinates and single-pixel clicks. Ten repeat runs and a clean full run passed.

Worker review found an escaped subtitle could grow beyond the accepted input limit, preventing a round trip. The revised worker enforces the output ceiling too. Verification included FFprobe and the native Windows interface with simulated saves.

Ad filter review of 44b3810 added an independent VM test of permissions, a changed active tab, stale parallel popup, failed browser update and exception persistence. The test passed. The extension provides browser request blocking for selected third-party domains only. No install or public website test.

## Combined feature findings

- PDF. A 10 by 1,000 point fixture could stretch the swipe preview to 80,000 pixels. Limit to 10:1 and 80% of the viewport. Independent WebView checks verified both orientations and all layouts. An additional test selected two generated files via Windows.
- Presentation. Revocation during a slow read could still return slide data. Failed cleanup could retain a grant. A redraw could extend displayed access and a late status reply could repaint notes after Stop. Independently reproduced and retested server and client fixes with a synthetic slide show, blocked reads, cleanup faults and a controlled clock. Check current deck, range and visibility each time. No physical Office check.
- Ad filter. The first test matrix missed corrupt saved lists and overlapping domain exceptions. A new test failed on the old inherited state. The patch shows the broadest matching rule and requires explicit reset for damaged storage. Independent tests passed including five invalid cases and concurrent changes. Local loopback browser tests passed in Chrome and Edge.
- Performance. Plain Home omitted its limit and a mixed or unavailable sample could count as a successful benchmark. Added a strict opt-in playing gate, a full single-interval limit and raw boundary checks. Five suites independently passed. The CPU sampler can miss children that start and exit between 15-second polls. A paused indicator means the media session did not report playing.

Windows decoded 1,440 bytes from a generated two-volume stored RAR5 and rejected missing, reversed, repeated, truncated and corrupted data. Independent code review and both archive suites passed. A nine-byte sample split five plus four bytes failed without padding in an exploratory check. This does not justify rewriting user files. Compressed multipart interoperability remains unverified.

## Media acceptance after a3db6af

Three crop defects were independently reproduced. An in-place change with identical size and restored modification time could export different pixels. GIF seeks could jump to the following frame at 100 ms and fail near the end. A video switching resolution could silently move the crop. Windows ChangeTime validation, centisecond selection and refusing unstable frame dimensions passed retesting, including 299/300 and 699/700 ms. The helper is now tied to the process lifetime and excludes inherited FFREPORT settings.

Reproduced a safety poll hanging while the rolling buffer continued. Expiry now cancels the encoder independently. A second reviewer proved the stop could still wait for a writer lock. A lock contention test failed before 73c15bd and passed afterward. A separate blocked-save test proved the save thread held video references after stop. The session now clears pending references on cancellation. Independent reviewer repeated the blocked callback case. A write that has already reached the filesystem cannot be recalled. Actual operating system termination timing is unverified.


## Independent second pass

- A temporary SQLite restore allowed duplicate starts with an old backup. Protecting the local sign-in marker fixed both missing and foreign backup cases. Removing that protection reproduced the defect.
- A reviewer changed the shortcut or preference during slow process scans and supplied conflicting process IDs. The dispatcher now rechecks those choices and rejects ambiguous snapshots in 2d356af.
- A report with just two terminal checks could pass. The validator now derives 126 mandatory labels from the test driver, verifies order and requires the final tray Quit, as well as a fresh file and zero exit status.
- A reviewer demonstrated stripped assertions with PYTHONOPTIMIZE. Child processes now clear it. Separate stdout and stderr before detecting failures. Shortened installed-window tests cannot establish ten-minute memory.
- Browser and desktop rules diverged on multiline quotes, inch marks, uppercase adverbs and did questions. Shared examples and corrections landed in 8d3d590.


- Independent review caught a timer read that could start before a cutoff yet finish late and a wake during a read that could go unnoticed. ca0a2d8 checks completion time and continuity through wake. Clock and interruption regressions passed. The recorded successful closed reading finished at 601.007 s.
- Hosted Windows speech now skips synthesis only for an explicit missing en-US voice condition. Program failures fail the suite. A clean checkout at 55fcb65 isolated the final 184-suite run from concurrent test-only improvements. Final checks reconciled every named result.


## Deadline and compatibility pass

- Review of 4a7c28b identified the former 600-second assertion and Settings help. 6853d42 updates both and adds checks on either side of 595 s. The normal guard and optional release behavior were reviewed separately.
- Archive review found embedded NULs, mismatched attributes and modification times, malformed main and end headers, an over-wide integer and extra-area overlap. Corrected in 041e009 and 096956a with regressions. No new archive decoder or licence dependency.
- Crop review found two different failures. Looking at unselected tracks could block valid SDR. A switch to PQ later in the file could also be published. d4d0894 checks the selected stream's decoded transfer metadata throughout video export. A later mixed pixel aspect ratio check identified another gap.
- Both offline ad filter runs matched the 21-domain list. Independent review checked loopback request receipts, first-party exception behavior, similar names, nested frames and checkout. This is evidence for the fixtures only.


A synthetic transport stream with a switch from 1:1 to 4:3 pixel shape exposed a gap in FFmpeg frame logging. dac6502 verifies each frame with the local companion on that format. Independent review then reproduced a helper that completed after its shared deadline and repeated terminal counts. The new simulated child failed before 3469f2c. The fix bounds waits by the remaining time, checks completion again and rejects duplicate counts. The extended crop run passed afterward.

## Follow-up through 609c1cb

Independent review found that publishing five assets could bypass standalone window checks. A mocked release with a synthetic installer and embedded ZIP now accepts only the matching trial. Missing evidence, a raw window report and a repacked same-version bundle all stopped before GitHub. Ten report tests passed. No actual publication was attempted. A second review confirmed the silent playback test checks a unique random title and source, controls only its own child player and samples periodically. Playback between polls remains unobserved.

Studio follow-up covered a locked SQLite ledger, duplicate minutes, rollback and a simulated 14.9-second stall. Independent verification confirmed the late rule did not start. No old minutes are replayed.

## Native and playback follow-up

Review found a missing page-error array passed silently, temporary scratch could survive exit and frozen self-tests could run installation cleanup. The driver now requires an explicit empty array, the parent manages temporary scratch and self-tests bypass cleanup. Error monitoring begins after initial tiles load. An injected timeout test previously passed real isolated removal after the simulated timeout. A full hotkey test remains open.

The unchanged playback regression failed before 68d2c4e. All 49 browser fault cases then passed. Independent review reproduced a changed update signature reaching the mocked GitHub command during publisher verification. The new case failed before 604eb5b and passed after it. Checks also cover changes to standalone bytes and signatures. These checks detect changes during verification. The local build and upload environment must still be trusted.

## Watcher and daemon handoff

The first full run on 604eb5b failed wired and recover. The lifecycle evidence writer belonged to its sole caller in tests/bundle_trial.py. Moving it there preserved the production wiring check. Two mocks reproduced delayed watcher creation. A per-parent mutex now prevents a simultaneous second owner, and the test retains handles to its own workers. Mutex errors stop the worker before recovery. A stale PID cannot replace a current registration based on a known different daemon in state.

A second reviewer tested a profile lock with two Windows processes on a temporary path. The contender waited over 300 ms until release. Review also identified pre-ownership services, skipped device recovery when startup won the lock, lost pending restoration data, a reused PID and repeat rate recovery. Corrections in 56ede97 passed focused checks and independent code review. An interrupted startup can still check for a pending refresh trial twice, with the second normally finding no outstanding trial. The mutex covers one Windows session. A physical crash with active device changes was not induced.

## Write and replay review

An independent reviewer checked the file transcription changes with mocked 6,000-emoji inputs and overflow cases. Silence and timeout feedback now refers to recordings for file imports. A separate review reproduced incorrect contractions after inverted auxiliaries in both editors. A second pass caught the irregular negative “can't”. Shared examples now include plain and curly apostrophes. A higher-specificity base style was also overriding the new replay spacing. The WebView probe now checks the computed one-pixel gap and 120 visible segments.

The first recording-window probe clicked before the tool was enabled. The harness now waits for the enabled button and verifies its handler. A later run returned “Check the weather today” when the generated phrase began with “Please”. The status now tells the user to check the transcript. This does not correct missing words in the Windows recognizer. The controlled 16 kHz fixture passed.

## Native verification review

The review confirmed synthetic-only replay input and the isolation of the recovery and delayed-startup fixtures. It identified a window where an exception during Home sampling or Tools interaction could escape the early page checks. The harness now checks at both boundaries before discarding the document. The basic browser probe failed against the old page before the first-script monitor was added. Separate negative tests used a wrong mutex scope and intentionally dropped pending pauses. The recovery fixture rejected both mutations.

## Independent document, archive and extension checks

The PDF reviewer matched 16,129 small word comparisons against an independent reference and verified grouping at 101 edits. Restricted context to unchanged words since the previous edit. Seven additional page-size and rotation checks passed. Applied a small rounding tolerance for custom DPI. Four additional archive boundaries passed byte-for-byte. Independent filter review confirmed Node tests and all seven ZIP entries. The original browser tester ran Chrome and Edge. Real website coverage is still open.

The independent tray review distinguished the older baseline and quick tests from the current code. The new real-time run on 3709c8f met the private threshold. Resident usage is reported separately.

## Independent follow-up for a71b36f

- The shortcut reviewer reproduced a capture and a download after shutdown using delayed callbacks. The reviewer verified the fix in all 12 scheduled cases and repeated checks for interrupted media, quick controls and pending settings. A second pass checked the callback lifetime when Windows refuses release and inspected the temporary startup trial against the installer's actual side effects.
- The media reviewer exercised the one-frame-per-second Theora failure and independently passed nine probes after correction, including the 750 and 751 ms selection boundary.
- Independent language review found that “Summer tires me out” could receive a vehicle spelling. Added object-pronoun exceptions and shared negative tests.

## Safety cross-review

The mouse and firmware implementers reviewed one another's changes. Tests reproduced a settings change during the final slot read and AC loss after a preliminary check. Follow-up review covered device and polling changes, delayed responses, and a stale Undo after an explicit preflight refusal. Backup review moved a child directory without changing its selected root, then tried direct file selection using upper-case paths. Cases for both substitutions and legacy records are retained. Independent Write checks verified cancellation and Canadian fallback using generated audio on the installed en-US recognizer.

A second reviewer combined a changed file timestamp with an older partial and mixed-case destination. The reproduction wrote a fresh copy before c82ee9a. The new directory-level evidence check passed both strict suites and eight independent scratch probes covering original, missing and substituted partials.

## Windows follow-up through 2f05bce

- Initial audio tests missed linked role changes that could turn a muted microphone back on, lose a recovery record, or overwrite a manual choice on retry. After 517c98d and eb4ed3f, review found an already-selected sibling omitted from the journal. Six regression cases failed before 2f05bce. The independent reviewer then reported 24 test methods and 32 additional in-memory permutations passing, including lost acknowledgements and calls. No physical endpoint test.
- Tray review checked the independent monotonic deadline in idle_metrics and identified time fields missing from the trusted draft guard. The failing test now passes. This covers connected edits and schedule saves, with no claim for arbitrary form replacement.
- Review found optional signing accessible from a manual branch and ambiguous version assignments. The job now requires a matching tag. Tests cover suffixes, duplicate assignments, shadowed names, deletion and line endings. A real unsigned QA installer failed staging, while the OS signature check recognized Windows PowerShell. This checks signature validity, without pinning a publisher identity.
- Isolated installer cleanup received 16 report tests and six simulated runtime scenarios. Check watcher exit and Windows sign-in behavior separately before releasing.

## Longer recording review

An independent reviewer identified the PowerShell wait limit, astral character counting, shared popup limit and costly unfinished-tag matching. The implementation uses the same bounded worker deadline in Python and PowerShell with ten seconds reserved for exit. The desktop bridge rejects excessive UTF-16 length before running rules. The reviewer reran the generated phrase and transport tests, three writing suites, desktop DOM test and disposable browser tests. Both browsers returned six passing groups including sensitive and restricted page handling. No live user profiles or microphone were involved.

## Recovery and archive follow-up

- A timestamp-only change left a stale journal after interruption. A separate reviewer verified the correction and checked competing copies, hard links, inaccessible partials, folder identity and content changes. The journal stayed available when cleanup could not be proved safe.
- Daily scheduler review reproduced an unhandled exception leaving a permanent saving status. The revised worker reports a failed attempt and schedules a retry. A stale callback cannot overwrite a newly enabled schedule.
- Independent review reproduced an archive scan hang on cancellation inside a Windows native skip. Returning zero allows the subsequent read to propagate the original exception. A time-limited child test guards the regression. Review then reported 70 passes over 2, 3, 4, 18 and 131 volumes with no remaining open handles.

## Filter recovery

An independent VM reproduction confirmed that different per-rule exceptions could be dropped, layout read failures could hide enabled filtering, a full store could block disabling an empty list and stale popups could retain counts and the wrong switch position. Each storage regression failed against 209c252. Review of the first fix identified two additional cases involving a separate saved exception and 101 recovered entries. The reviewer then verified preservation of both sources, trimming the overflow, stale UI recovery and the explicit fallback for unavailable storage.

## Character-level PDF comparison

Independent QA provided c200ae8 (integrated as e426d9a) and observed the original failure on Chinese text, then verified the new Windows result. The independent reviewer found missing grouping notices within a token and missed short flags and Korean. aaafde6 propagates grouping, handles both classes, and tests each. The reviewer's 10,000 synthetic alignment cases are supplemental to the browser and WebView tests.

## Choice lists

Independent tests from bb92a09 and 638635b failed on 3fe7854. Both passed with the implementation. Read-only review reproduced an explicitly selected blank losing its index when another field changed. The parser now distinguishes a missing selection from an empty selected string. Regression tests cover both, plus a blank export with a nonempty label. Windows pixels for the paired field matched a label-only reference and differed from a code-only reference.

## Multiline and radio corrections

The multiline reviewer reproduced an exact-width word pushing the next word onto an extra line. A 13 by 11 point box now fits Hello world as two lines at 4 points. An oversized paste is cancelled before the browser can truncate it. Independent follow-up reported 20,000 deterministic wrap cases and 504 selection/paste combinations passed.

A separate reviewer found that selected and unselected radio states could reuse one appearance stream. Windows then drew both buttons blank even though the value had changed. The reviewer also demonstrated a radio covering a checkbox. 16aed60 rejects shared streams and positive-area intersections with other controls on that page. Touching edges are accepted. Distinct streams can still draw similar artwork. Verify important copies visually.

## Multi-select review

Independent tests on the prior commit failed for valid list data. Review of the first implementation exposed a 200 by 35 point list that blocked unrelated edits, ambiguous settings on a child widget and noncanonical export order. 4775b7b corrected all three. Follow-up reproduced clearing failure when a 30 by 20 point box was too narrow for the placeholder. 8a76bb6 uses a blank appearance in that case. A regression selects, clears and reselects the same item.

## Packaged viewer review

Independent checks found that full-page byte differences alone could pass the negative control on a size change. The new check requires matching dimensions, ink inside the Plan rectangle, exact label equality and a difference confined to that rectangle. A second review requested final worker markers, native picker support and an exact unittest count floor. The runner now checks both native selections and Save As when requested. The historical failed image was never captured.

The reviewer revisited 9bc0cba through 50a0ad3 and confirmed the native filenames, order and Save As markers. No further material findings in that diff. Dialog cancellation remains simulated.

## b405dc6 independent review

A reviewer found an incomplete negative test that could fail because a Cancel marker was missing even when a duplicate filename went undetected. Every negative sample now removes or changes an individual expected event. The first package run also rejected a correct Save As because the expected line ended too early. The exact native output now has a literal regression. Package source matching includes the main app, tray code and icon.

The same reviewer reported false positives on ADN, Grammer and the noun calender. Added unchanged cases and independently rechecked the actual changes from bdefa6e to b405dc6. The desktop and browser regression suites passed.

## Review of archive, crop and Write changes

The independent reviewer checked FFmpeg and ffprobe stream selection, orientation rechecks and failure handling. Review also confirmed 4096 consecutive synthetic volume entries accepted and 4097 refused. An oversized page selection could have been normalized unnecessarily. The fix rejects more than 72,000 units before CRLF conversion, with tests for 36,000 line breaks and overflow. Both outdated editor limits in the guides were corrected.

## Post-integration verification at 509579b

Archive review identified same-size edits with restored timestamps and free space falling during verification. Added digest comparison on pinned files, a final reserve check and full retained paths. All three WebView layouts passed. The last independent follow-up hit a usage limit. The wiring audit now counts calls on imported build modules in the real trial. Removing both verifier calls in a temporary copy made the audit fail as expected.
