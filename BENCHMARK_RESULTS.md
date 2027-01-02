# Measurement record

## January integration 87b21e1

The fcc7833 baseline passed all 186 strict suites without skips. Chrome and Edge 159 each passed six native toolbar checks on Write 1.0.2, including sensitive selections, private pages and the length limit. The extended crop test passed including midstream rotation in MP4 and TS. The new QA ZIP fbd3bbdd8a98ba47560048e7d037c4a6a74d51ee305577a8b5a7439597788039 passed CRC and path checks on 2,793 entries, 81 asset comparisons and two packaged Python bridges.

At 87b21e1 the second strict run also passed 186 of 186 with zero skips. The corrected packaged trial passed all 11 checks including real dialog cancellation. Setup dc93e481dc4c646a65b16aaeea4cf4062bec1198b9f51892fd94a57618ee838b passed the disposable lifecycle. A separate trial verified the original signed 2.2.0 ZIP and a synthetic 2.2.1 upgrade with two induced rollbacks. Eleven strict suites passed after test updates. The queue suite now has 41 tests.

The January tray test used the native icon branch on fcc7833 with a disposable profile. Home averaged 1.111% of one core. The page closed by 596 seconds. At 600.001 seconds the process tree used 119.92 MB private and 175.23 MB resident. Reopen took 0.50 seconds. Private memory passed, but resident use exceeded 160 MB by 15.23 MB. Other tests ran concurrently. This is a source measurement, not a signed package measurement.

## Earlier checkpoints

2.2.0 only. See the local outputs/Lanes-2.2.0/Verification.md for sources. Three 45-second Home intervals used 3.192%, 2.256% and 2.637% of one logical core. Ten-minute tray private memory was 128.54 MB. Resident memory was 184.41 MB. Reopen took 0.62 s. The private memory target was met. Total resident memory exceeded 160 MB.

The old snapshot subtraction can report negative CPU as children exit. The external baseline sampled per process and can miss brief children. Recheck with revised accounting.

2.2.0 passed 157 Python suites, 49 frontend suites, 69 JS syntax checks, 140 installed window checks, 15 header combinations and the local lifecycle. Of 3,911 walkthrough actions, 1,255 unavailable, 41 blocked and 10 ambiguous responses limit coverage. Zero automated findings does not certify every path.

## Development evidence

- At 6061b6a, Home read 4.441%, 3.573%, 6.592% of one logical core including sampler overhead. The maximum failed the 5% limit. Test ran while development was active. Do not discard this result.
- Home memory operation on a busy Windows machine (560–579 processes, twelve paired warm reads per revision) used 337.766 vs 166.431 million median thread cycles, about 50.7% lower in 172471b. Elapsed median 141.36 to 69.46 ms. This measurement covers a single operation.
- Real isolated Windows WebViews passed archive extraction in review, quick and queue layouts, Quick Search hotkey registration, result lookup and wake, and Toolbox save guards, PDF inspection and both new data tools. The simulated save picker avoids writing personal files.
- 15 s process sampling includes measured sampler overhead. PID and creation time track process lifetimes. It still misses unseen short-lived child work. Later checks reject inaccessible child CPU readings and suppress incomplete memory totals.

### After the process-list fix

At 6903cbc, three successive 45-second samples used 4.787%, 4.302% and 4.266% of one logical core including 0.278, 0.278 and 0.277 percentage points of measurement CPU. A separate observer sampled the tree every three seconds and reported 4.787%, 4.266% and 4.370%. This meets the 5% limit in that run. The maximum was only 0.213 percentage points below the threshold. These measurements alone do not prove a consistent bound on arbitrary PCs.

Accelerated tray release on this build measured 130.02 MB private and 185.23 MB resident with a 1.44-second reopen. The 11-second test timeout exercises the same release path but is not a ten-minute measurement.

### Reproduction on Windows

Use a quiet interval with the interactive desktop available. Run `python -B tests/idle_laptop.py --repeat-home` for the default delay. Add `--quick` only for accelerated release. The test uses an isolated profile with the real engine and WebView. Global hotkeys, startup maintenance, updates, proxies, phone server and real profile recovery are disabled. Compare the maximum of all three intervals to 5% and private bytes after release to 160,000,000. A denied process read is not evidence of zero usage.

### Long timer and variability

The original long run at 6061b6a completed with 129.17 MB private and 185.23 MB resident after release. It reopened in 2.27 seconds. The run returned exit 1 because of Home CPU. A later default-delay run after the first process-list change recorded 5.031%, 4.714% and 4.822%. A separate foreground lookup optimization at ed4a2de reduced the measured median time for an expired foreground cache from 28.54 ms to 0.78 ms for an external foreground process in twelve paired reads. The accelerated whole-app retest still measured 4.923%, 6.658% and 4.092%. The external observer measured 5.022%, 6.623% and 4.162%. A WebView child used 2.847% in the second interval. Consistent Home CPU remains an open gate. The accelerated release measured 129.68 MB private, 185.16 MB resident and 1.89 seconds to reopen.

### Desktop integration

- Delayed startup preview passed 9 layout and width combinations (375, 960 and 1440 pixels), with theme and reset checks. The live WebView test exercised all three layouts, Cancel, confirmation and removal using synthetic Windows entries, no real registry writes or launches.
- The file identity bridge checked synthetic stamps before confirmation and again before launch. COM read a real temporary test shortcut for both the old and new argument forms. Disabled status was simulated.
- Toolbox verified 246 entries. The desktop probe ran CSV charts, timesheet totals, JSON Schema inference, exact masking, JPEG review with a generated JPEG, PDF booklet generation and the fake private clipboard writer. The simulated JPEG review also covered 24 generated files across three color modes. No personal files were used.

## Integrated test boundary

The second long run reached 129.30 MB private and 185.26 MB resident after ten minutes and reopened in 1.82 seconds. It returned exit 1 because its 5.031% maximum failed the CPU test. Both long timer runs met the private memory target. Neither tested the final Home rendering code.

At 54d130b the frontend reviewer counted 13 to 1 chart clears, 39 to 3 chart accessibility writes and 5 to 1 app-list rebuilds in a one-minute synthetic replay with constant data. Five samples ran in both cases. The live timer test changed complete mode redraws from 11 to 1 in ten seconds. These are operation counts, not a CPU estimate.

- The Python run started at 088d742 and completed 159 suites using individual temporary profiles in five parallel workers. The signed_update test was omitted. While tests ran, mouse recovery, Home and startup fixes were integrated. This was not an immutable release run. Focused checks then passed for activity_mouse, mouse_prog, hid_guard, startup_launch, startup_delay, home_cpu, installer and performance220. The last startup cancellation and shortcut assertions also passed in standalone startup_launch and installer checks.
- After the Home merge, 70 JS syntax checks and all 49 suites passed. The API audit passed all 14 checks. All 73 referenced page assets were present in source. This does not prove an installed package.
- Review results and trigger conditions are in PEER_REVIEW. Historical results are retained above to distinguish failures from corrected runs.

## Frozen application code at 9409d47

Three consecutive 45-second intervals measured 4.822%, 5.967% and 3.156% of one core. Sampler costs were 0.416%, 0.312% and 0.208% respectively, included in the totals. The maximum failed. The accelerated tray check reached 132.62 MB private and 188.85 MB resident after release. Reopen took 1.77 seconds. This shortened run tests transitions only. It cannot replace the ten-minute measurement.

The separate checkout passed 70 script syntax checks and 49 JS suites.

- Frozen Python result at 9409d47 was TOTAL 159 failures []. No signed_update invocation. The later changed metrics tests and release_assets suite passed separately.
- Before dd3ea22, the WebView reported lanes-beat and lanes-halo behind closed tools. With dd3ea22, the initial list was empty. Tests separate animation presence from actual CPU use.
- A paired hardware counter probe collected 16 forced samples for each query in alternating order. The median query used 3.118 million thread cycles with GPU counters included and 0.564 million for thermal-only. This microbenchmark bypasses the one-second cache. At a five-second interval the difference alone does not explain whole-app peaks. The shared query remains unchanged to avoid losing GPU rate warmup or doubling collection on non-NVIDIA devices.

### Home across layouts

After dd3ea22, the real Settings controls selected each workspace in a disposable Windows WebView, 1104 × 861 CSS pixels, scale factor 1, focused at the beginning of each interval. The page used Road lights. Each layout settled for 15 seconds and was observed for 45 seconds.

|Layout|Total % of one core|Parent|Descendants|Sampler included in parent|
|---|---:|---:|---:|---:|
|Sidebar|3.989|2.844|1.145|0.382|
|Dock|3.533|2.598|0.935|0.416|
|Compact|3.434|2.463|0.971|0.277|

One sample per layout is diagnostic only. The accelerated tray released to 130.40 MB private, 186.93 MB resident and reopened in 1.66 seconds. The test did not switch media playback or display scale.

### Follow-up tests

- Post-fix repeat run measured 3.952%, 5.376% and 3.608% of one core. The parent accounted for 2.253%, 2.220% and 2.810%. Its descendants accounted for 1.699%, 3.156% and 0.798%. The middle interval failed. An accelerated tray release and wake took the process tree to 133.76 MB private and 189.60 MB resident, reopening in 1.46 s. The real window reported both heartbeat animations when All tools opened after waking and none after closing the panel.
- A synthetic native PowerShell guard test checked success and failure branches for four workflow commands. All returned the expected result. No hosted run occurred. The real Windows decoder preflight refused a 64×64 PNG with a deliberately tiny limit and accepted the same file with the normal limit. The converter, idle_metrics, home_cpu, performance220 and release_assets checks passed separately.
- On-demand worker isolation checks found 251 unique entries in 12 categories. The worker catalogue checked discovery, isolation and file requirements. The Windows WebView exercised a generated eight-frame WAV, an uploaded same-day timesheet, currency arithmetic and structured YAML and XML. See PEER_REVIEW for compatibility boundaries.

## Verification after the second freeze

- a36103f passed 159 selected Python suites, excluding the disposable-key test. The full ten-minute tray exercise at that revision measured 131.01 MB private and 187.55 MB resident after browser release, with a 2.67-second reopen. Three preceding Home intervals measured 4.890%, 6.451% and 5.133% of one core. The parent contributed 2.532%, 2.324% and 2.081%, with child processes contributing 2.359%, 4.127% and 3.052%. The command exited 1 because the Home budget failed. The other tests began after suspension. Treat the tray result as measured under concurrent work, not an isolated system idle baseline.
- The aligned 251-tool WebView visit passed its feature checks but the first wake attempt failed reading S in a document that was still starting. At ae21c79 the full exercise passed with the readiness guard. The combined Python run completed 160/160 at that revision, including signed_update after explicit approval.
- Write, PDF and image comparison previews rendered in Edge at widths 375, 960 and 1440. Nine layout and viewport combinations per preview had no document overflow. Only Write has a functioning product integration.
- 83768b1 passed 73 JS syntax checks and 50 frontend suites. The standalone editor test was then isolated from an unrelated Home tab requirement. The real WebView passed Accept, Undo, Ignore, Clear, Unicode indexing, literal markup, all layouts, simulated speech, cancellation, rejection of a late response, draft preservation, wake and closing. The native recognizer was separately exercised with synthetic speech. No live microphone input or accuracy claim.
- The final headless Edge smoke used an extension-origin page in a temporary profile. It produced three suggestions from an example with spelling, a regional variant and a repeated word. Review, Compare and Inline worked. The packaged six files matched those loaded by Edge byte for byte. No Chrome toolbar click, real page selection grant or permanent installation. The preview ZIP SHA-256 is 9524F6A535B5CB150D815E582DC012972FC5AC998E6614412D59FE385B176989.
- A QA-only Windows build from 83768b1 passed the bundle's own startup verification. The ZIP CRC and seven relevant application files were verified against source. The Windows executable and ZIP retain the existing internal version. These artifacts must not be published or used for upgrades. No new release credentials were used.

## Combined result

At 83768b1 the immutable checkout ran 164 unique Python suites with zero failures, including signed_update, writing_assistant, writing_style, speech_dictation and write_bridge. All 73 JS syntax checks and 50 frontend suites passed. The standalone desktop test in 5878a5e was the only later code change and exercises the same application. The final editor visit released to 131.93 MB private and 187.09 MB resident, then reopened in 2.02 seconds on the accelerated timer. This is not the long timer result.

## Home and local utilities

- At b6c7802, three 45-second samples used 4.682%, 5.377% and 2.911% of a logical core. The second missed the strict 5% limit.
- At 57d0995 the same isolated Windows harness measured 4.613%, 3.364% and 3.815%. Private memory after accelerated release measured 131.26 MB, resident 187.78 MB, reopen 2.12 s. This quick run did not wait ten minutes.
- Over 14 paired process-list samples at 637 processes the median thread cycle count fell from 172.345 million to 138.150 million. A 135-second synthetic Home replay reduced attempted writes from 265 to 4 and formatting calls from 54 to 4 with 14 reads. These are component measurements.
- With the new tools exercised at 66c595d the accelerated tray release used 140.17 MB private and 196.28 MB resident. Reopen took 1.90 s.
- Edge 159.0.4402.78 triggered the extension action with activeTab. Selection, review, accept, undo, sensitive content exclusion, 12,000 UTF-16 units and unchanged host markup passed.

## QA artifact at 66c595d

All 166 Python suites, 75 JavaScript syntax checks and 53 JS suites passed. The QA ZIP measured 47,624,359 bytes with SHA-256 483e49eb6a3891e1015b4037d2a400e750209a7163131fdcd85f08a6d99c3900. Its 2,768 entries passed CRC and path checks. 20 selected assets matched source. Extracted python.exe and pythonw.exe passed synthetic PDF editing and rendering. This predates the custom-size and uninstall changes.

## Home layout diagnostics at 174d65f

Real maximized Windows WebView2, 1920 × 1009 CSS pixels, scale 1, Road lights, one 45-second sample per cell after settling. Synthetic playback state only. No live media control. Percentages represent the whole measured process tree relative to one logical core.

|Layout|Quiet|Playing|
|---|---:|---:|
|Sidebar|3.815%|3.398%|
|Dock|3.122%|3.017%|
|Compact|3.017%|3.329%|

The playing test observed 11 playback polls per interval, quiet 4. Focus varied. No sampled window was hidden. An earlier 1104 × 861 quiet sidebar sample at 2.151% lost its required state and is excluded. At that width a playing fixture returned a title but lacked visible controls, so that trial was invalid too. The maximized harness checks visibility throughout each interval.

Accelerated tray release measured 132.26 MB private, 179.37 MB resident and a 1.56 s reopen with playback. Quiet measured 129.97 MB private, 180.57 MB resident and a 2.05 s reopen. Quiet reported hidden at the initial sleep check and subsequently released the page.

## a01f85b QA

The frontend passed 75 syntax checks and 53 JS suites. Windows verified custom dimensions and source preservation, two generated image pixels, layout switching and overlay, PDF field persistence and the disk round trip. Reopen succeeded in 1.46 s. A separate demonstration captured the panels and passed the PDF readback but later timed out waiting for the tray release. This is a failed diagnostic.

The unsigned local QA bundle retained the old version. ZIP SHA-256 is 95c76667457d0712e5a81a9fe99847f37beecf43835163a71d180f75d388b31e. Setup SHA-256 is a17befd0d7bb02a81b6e033a86a7faecdf199646fb1eafb501ccae0e00b3c4ec. Both matched their sidecars. 2,768 entries passed CRC and path checks. All 46 changed app files matched the checkout. Both packaged Python runtimes passed the PDF worker suite. Not a release candidate.

## Failure accounting

At a01f85b, 160 of 167 Python suites passed in the concurrent run. The failed suites were apps, kinds, convert, papers, office, window and fetch. All seven passed individually at 1a56e76 along with papers_edge. The earlier failures remain recorded. Isolated success does not establish the cause of the Office, page and download failures.

At 6ad15ce the Instagram regression suite passed. The real Windows interface with a simulated article requested one site window on demand and one explicit queued download. The subsequent accelerated tray cycle measured 129.48 MB private and 185.21 MB resident and reopened in 1.60 s.

## 8910c1b baseline and Instagram verification

The 168-suite run passed with the serial group described in EXECUTION_PLAN.md. This includes the Windows installer fixtures, synthetic PDF truncation and delayed publication checks, actual Office, conversion and local download fixtures, and signature rejection tests. The later Instagram changes affected fetch.py, siteview.py and web/find.js plus test code. Added instagram to the register. At 0e7ebe3 fetch passed 78 of 79 internal assertions. The previously expected YouTube sign-in guidance was replaced by a generic private-video message. The correction in 18e23d6 scopes this behavior to Instagram.

At 18e23d6 the four suites instagram, fetch, siteview and download_guard passed. All 75 frontend syntax checks and 53 JavaScript suites passed. The unsigned test package still uses the earlier version label and must stay out of distribution. The ZIP (47,630,113 bytes) matched SHA-256 de3ea085b42a5bbfe29a196c563586c05f380b0e3a16777521df9caf1d10c8e4 and Setup (47,744,000 bytes) matched c71a2521f2310e1a8b8ee6fa671e28a11e0fb42f9313d3bfc6eda95a24c131f1. ZIP integrity, path containment and uniqueness passed for 2,768 entries. All 50 changed app files matched source. Both packaged Python runtimes passed the PDF bridge check.

## 18e23d6 full tray interval

An isolated Windows session ran python -B tests/idle_laptop.py --repeat-home. Three 45-second Home intervals measured 3.746%, 2.947% and 3.329% of one logical core. During suspension, the reported private memory was 381.24 MB. After the ten-minute page release, the process group used 130.61 MB private, 186.98 MB resident and 0.714% of one core. Reopening took 1.02 seconds. The private memory and Home CPU targets passed in this run. This is one layout and a test session with background services isolated. Resident memory exceeds 160 MB.

The first complete 169-suite run at 18e23d6 passed 168. The boxes focus comparison failed. That test compared foreground window handles before and after loading icons and did not capture ownership. It cannot establish what caused the switch. A separate focused run with owner sampling passed.

## d4ea264 rebuilt package

All 169 distinct Python suites passed on the same detached commit across two logs. After an interruption at 72 recorded passes, the harness verified membership against the declared list and ran the other 97. This includes the corrected boxes tests. The only app change since the frontend checks and full tray measurement is boxes.py.

The ZIP SHA-256 is 8b4aff779f4e3565b11d17b0e4a3acdb88f79381470bec621840da91156b6b2d. Setup SHA-256 is 6e9016759228ef49386d32b6b5d3d2e61f820f59fcdb3dd99c53e39af3b83a24. Both matched their sidecars. CRC, unique paths and path containment passed for 2,768 entries. All 51 changed application assets matched source, and the packaged PDF bridge passed in python.exe and pythonw.exe. These are unsigned QA artifacts with the existing version label.

## Windows lifecycle and Home matrix at d4ea264

The Setup executable unpacked in a temporary profile. The packaged runtime passed install, same-version update, repair, CLI with its bundled Python and uninstall including shortcut and registry cleanup. This exercises the installer runtime, not a user interaction with the wizard or a new version through the updater.

Each maximum is over three 45-second intervals in a visible 1920 x 1009 Home viewport at scale 1 with Road lights settled. Units are percent of one logical core.

|Layout|Quiet|Simulated playback|
|---|---:|---:|
|Sidebar|3.193|1.736|
|Dock|2.013|1.979|
|Compact|1.770|2.986|

The first Compact playback attempt lost visibility and failed after a 0.347% reading. That number is invalid. A separate invocation restricted the layout loop to Compact and preserved the original timing and assertions. All three replacement samples passed. Verified 4 to 5 quiet and 11 to 12 playing polls per interval. The quick flag only shortens tray timing in this matrix. Use the earlier full interval for memory. Synthetic playback excludes decoding and actual system media provider cost.

## Upgrade rehearsal from 2.2.0 at 7c2a375

The original signed 2.2.0 ZIP passed verification against the pinned digest. A temporary test build labelled 2.2.1 exercised the packaged update runtime on a disposable copy. Both injected installed-location probe failure and simulated registration failure restored 2.2.0 and its shortcut. The successful update checked startup, shortcut files, a stored setting, one synthetic session and SQLite integrity in the profile and all three backups. Registration and helper actions were mocked. Both the first run and the reviewed, profile-isolated rerun passed. No signed updater download was exercised.

## Delayed startup on Windows

Four invalid shortcut cases failed on the previous implementation. Real temporary Windows links passed after the fix. Startup, delay and installer suites and the three-layout WebView test passed. The migration rehearsal at 92ec8c7 checked the old startup link after both injected failures and opened the restored setup-generated link with the packaged runtime.

The first real timer trial skipped even an unchanged marker. psutil returned an empty name for Secure System. The Windows process snapshot identified it. With that fallback, the marker ran once at 30.16 s and again in an independent expanded test at 30.09 s. Removed and modified rows never launched. Calling stop interrupted the pending 60-second wait. Both startup suites passed with the new process tests. Windows startup entries and their enabled states were simulated. No real sign-in occurred.

## Write review and privacy follow-up

Both engines passed 40 shared examples with exact final text, including ten inversion and ambiguity examples that initially failed on desktop. Four Python suites passed (writing_assistant, writing_style, write_bridge, speech_dictation), along with all 75 JS syntax checks and 53 JS suites. The isolated Edge action passed activeTab, accept and undo, private field rejection, selection failure, stale replies, Windows newline and 12,000-unit boundary checks. Windows WebView passed review, layouts, Unicode offsets, synthetic microphone cancellation, delayed replies, tray draft retention and Clear. No real microphone, personal clipboard or signed-in page was used. Lanes-Write-Reviewed.zip passed six-file asset checks. SHA-256 3d0353eede7f22866eb295cc317b9d4f00746d4a7f451baf457f25b70a6e5d08.

## Local speech and browser tests at 3682edc

Chrome 159.0.8154.113 and Edge 159.0.4402.78 passed the same native extension action, selection, approval, undo, private-field rejection, late replies, normalized paste limit and 12,000-unit tests. On each browser's internal version page the ordinary extension script request was explicitly rejected and the popup returned no text. Both browsers used temporary headless profiles. Manual clicks and store installation are outside this check.

The Windows en-US offline recognizer reported silence and returned all three fixed synthetic phrases correctly with case and trailing period normalized. Audio came from memory. A separate waiting test process exited on explicit cancellation and after its disposable parent ended abruptly. No real microphone or external service was used.

At 3682edc the full Python check finished in one run with 169 unique passing suites and no failures. The isolated desktop Write WebView also passed. A fresh local temporary package passed ZIP CRC verification and the bundled speech module matched source. The offline test ran from that package under both python.exe and pythonw.exe. Both returned success.

## Native PDF copy checks

Two regression tests initially failed. Clearing while a preview was active left the previous approval usable. A simulated failure creating the buffered stream left a staging file. The corrected implementation passed both. The destination suite includes exact size limits, Unicode, protected paths, occupied names, junctions, a competing file created during publication, stage collisions, flush failure and buffer setup failure. The bridge suite checks changed content, stale tickets, repeated requests, hidden windows and revocation while the picker is open.

The Windows file tools test used an isolated profile, supplied cancellation and occupied choices through a picker stub, then separately exercised the real Windows Save As dialog. A test-only helper accepted the temporary filename for that process. Independent PDF readback found the field value and visual mark. Nine affected Python suites and all 75 JavaScript syntax checks and 53 frontend suites passed.

At 457b749 the integrated check reported 171 distinct Python suite passes and no failures. The opt-in real native dialog check passed again with picker activation restricted to the test window. A new QA ZIP passed CRC and all six PDF-related source comparisons. In the first package trial pythonw.exe failed to print unittest progress because stderr was None. Setting stderr to None reproduced the same failure during addSuccess. With subprocess output captured the save bridge, destination and editor suites passed on both packaged runtimes without changing application code.

## 35126bd through eb529fc

A synthetic 64 MiB file was copied to five different temporary destinations on the same fixed drive. New copies with verification took 212.0, 233.4, 242.0, 210.6 and 225.6 ms (median 225.6). Unchanged checks took 125.2, 123.8, 113.1, 98.3 and 100.3 ms (median 113.1). Every output passed independent SHA-256 readback. Cache effects apply and these numbers do not predict USB speed.

A real disposable process was terminated after a flushed 1 MiB prefix. The replacement folder was rejected. Returning the original folder let a fresh process resume exactly 1 MiB. Final contents, SHA-256 and Zone.Identifier matched. The Windows WebView confirmed copy verification and real Restart Manager lock reporting.

At eb529fc, the local QA archive and setup checksums matched. All 2,770 ZIP entries passed CRC, containment and duplicate checks. All 56 changed app assets matched. Packaged tests passed for Instagram including MP4 metadata readback, 21 daily scheduling tests, 5 journal tests, File Power and 92 conversion checks. PDF bridge checks passed with both packaged runtimes. The isolated Instagram and file-tools WebView probes released to 129.37 and 142.92 MB private, 181.28 and 199.77 MB resident. Reopen took 0.62 and 0.75 s. These are accelerated checks. The measured ten-minute result above remains historical.

On eb529fc the 75 scripts and 53 frontend suites passed. The focused Python run passed instagram, siteview, fetch and convert. The extra name web_faults was incorrectly passed to the Python runner, which reported a missing test file. Its actual Node suite passed 48/48 separately.

The integrated 13f605a run reported TOTAL 172 failures [] and 172 distinct pass lines. Eleven timing-sensitive suites ran serially. The remaining suites ran in isolated subprocesses with up to three concurrent workers. The subsequent source delta through eb529fc affected Convert and Downloads. Results for those reruns appear above.

## 8135a2e local checkpoint

- Clean checkout, 174 of 174 registered Python suites including disposable update signatures and local hardware reads. First attempt on earlier source failed shots only. 75 JavaScript syntax checks and 57 JS suites passed.
- Controlled offline speech passed in five formats including an end marker at five minutes, also in the unpacked build. Native WAV picker verified. The browser add-on has no transcription.
- Local unsigned QA ZIP 47,651,484 bytes, SHA-256 df160c07706f9f54146d9fea8ca6f2aba1f1399f3478624016634771595ea9a1. Setup 47,764,992 bytes, SHA-256 39730c23b07d6b1250f7d0f9ba5a72b0ef0d1eae9c1ce24fe5ea5594f2644dd7. 2,772 ZIP entries passed CRC and path checks. All 60 changed assets matched. Both PDF interpreter bridges passed.
- Disposable install, same-version refresh, repair, shortcut, CLI, startup and removal passed. Registry isolated, PATH and elevation helpers simulated. Migration from 2.2.0 to temporary test version 2.2.1 retained settings and history, verified three backups and two induced rollbacks. No actual signed self-update.
- WebView scale 125%, mixed Windows media, Sidebar/Dock/Compact 3.610 / 2.013 / 2.118 percent of one core. Accelerated tray private 131.82 MB, resident 185.37 MB, reopen 0.54 s. At 150%, paused media, 1.493 / 1.632 / 1.805 percent. Each layout used a 45-second interval. No monitor settings changed.

### Full tray and optional checks

At 150% scale after ten real minutes in the tray, private use fell from 451.76 to 131.66 MB and resident use from 232.63 to 185.93 MB. Released idle CPU measured 0.223 percent of a core including 0.134 for the sampler. Reopen was 0.51 s. Private memory met the 160 MB goal. Resident memory did not. Five rounds with bounded CPU workers and a real local loopback torrent transfer passed separately from the 174 suites. Used the hash-verified cached engine in a temporary directory.

## Combined frontend, independent tests and live observation

After 41bf332, 77 scripts and 59 JS suites passed. Chrome 159.0.8154.113 and Edge 159.0.4402.78 passed in disposable profiles with local traffic, selected domains, lookalikes, exceptions, disable, counts and damaged-state recovery. Lanes-Ad-Filter-Reviewed.zip contains seven checked files. SHA-256 8a167ded7859272fab7909d64f0367cb56304929bd0e16b83b6910da05e27474.

Separate 125% observation on the earlier desktop baseline with the new observer measured 1.770, 2.118 and 2.430% of a core. Only Sidebar had sustained visible playing at both boundaries and all 11 polls. Dock started paused and Compact had one non-playing poll. These are CPU samples only for the latter two. The earlier full ten-minute tray read is a 35-second measurement after browser release with final private bytes read at the end, about 641 seconds from hiding.

### Desktop QA artifacts at d970374

Unsigned QA archive 47,695,388 bytes, SHA-256 34b4abec093792899e945950fdebcb1f3aa8b5b8dbe364f4c18bd701cd1a0a79. Setup 47,809,024 bytes, SHA-256 011f08f49cb9c3c27de5f01931788b7acd65820541eb53be04ed5db1baec4574. Verified CRC, path uniqueness and containment on 2,785 entries, all 67 changed app assets and both interpreter entry points for PDF work. Packaged recording, format boundary, remote grant and PDF comparison tests passed. 41bf332 changes only the standalone browser add-on and its tests.

Windows temporary bundle trial passed setup extraction, install, update, repair, CLI, startup without Python in PATH and uninstall. The isolated installer also restored the old program and shortcuts after forced registry failure. From the verified public 2.2.0 ZIP, a disposable version increase to 2.2.1 retained shortcuts, settings, history and three backups, including after induced registration and startup failures. No elevation, actual account migration or signed new release. This version number is solely for testing.

Instagram rerun used the supplied permalink, simulated provider denial and a simulated queue. Windows showed Open Instagram and required explicit action to queue. Refreshing an expired entry rechecked the permalink without opening the site or duplicating the job. The test transfers no media.

### Final combined run

d970374 completed with exit 0 and 177 passes, covering every distinct --all suite including disposable-key rejections. Parallel logging joined devices210 and privacy210 on one line. A token-level check matched all 177 names and both affected suites passed again sequentially. The add-on-only corrections at 41bf332 passed the entire frontend run. The test-only 99264bc change passed archive_reader and archive_policy a second time. The last full sweep predates this test addition.

## Synthetic replay performance

Desktop capture was never opened. Each 18-second run generated 1920 by 1080 frames, used a 15-second buffer and saved four seconds. CPU includes synthetic frame generation and the sampler, so it cannot estimate live desktop overhead by itself. Memory is final private use of the test process tree, not a peak or the buffer size.

|Preset|CPU as percent of one core|Private MB|Clip bytes|Decoded frames|
|---|---:|---:|---:|---:|
|720p 15|16.128|86.03|1,007,141|60|
|720p 30|28.438|94.27|1,511,151|120|
|1080p 30|42.567|131.06|2,005,802|120|

All three stopped in approximately 3 ms in these trials. The WebView exercised the three layouts, simulated refusal and acceptance, actual local clip export with generated frames, navigation and tray stop. The measurement preceded the stalled-poll fix. No real recording benchmark is claimed.

## Integrated media checks

a3db6af passed the full 181 Python suites. Checked against the --all registry, 181 distinct matches and no emitted skips. Only media_crop.py, replay.py and their tests changed between that run and 655d2fc. Replay, replay_lifecycle, replay_bridge, recorder, media_crop, convert and window passed again on 655d2fc. The frontend on 655d2fc passed 79 scripts and 60 suites.

Local unsigned QA artifacts on 655d2fc carry the 2.2.0 label solely for internal tests.

|Artifact|Bytes|SHA-256|
|---|---:|---|
|ZIP|47,716,424|6b002672b4a92478c8a18c4082dc7f8c16436cbda8b9b9573c6f86bc6c751e25|
|Setup|47,830,016|40fb1d307b2cf37f31ca6feb5d93aab7d3c11700bfe5cbe47b6aa5b3ad222529|

2,791 archive entries passed CRC, path and collision checks. 74 changed desktop assets matched. Both PDF bridges passed. Nine packaged recording, format, presentation, PDF, crop and replay checks passed. Temporary install, update, repair, shortcut, isolated CLI, uninstall, registration fault rollback and migration from the signed public ZIP to a disposable 2.2.1 with two rollback checks passed. Admin integration, actual user login and production updater remain outside these trials.


## Reproduction and scope

- The final Write corpus has 117 examples shared between Python and the browser. A prior 94-example revision measured 21.82 ms median for regular text and 23.91 ms for dense input on 20 runs of a 12,000-character desktop review with US spelling. These timings do not cover every later masking change.
- Startup passed a six-contender single-winner test. A local test executable ran once at 30.40 seconds. A changed executable, a removed preference and a cancelled timer did not launch. The test used a synthetic sign-in.
- Two 122-second generated replay trials exercised a 60-second retention setting. The final silent MP4 held 900 frames over 60.000300 s and used 8,372,604 bytes. No first-minute luminance marker survived. Peak sampled encoded ring 8,366,205 bytes against 24 MiB, partial input 149,769 bytes against 2 MiB. The second trial confirmed collection of the old ring, exit of both helpers and temporary directory cleanup. These are buffer measurements, not whole-process memory.
- Reproduction commands include `python -B tests/replay_long.py`, `python -B tests/run_frontend.py`, `python -B tests/run_checks.py --all --strict --report=local.json` with a fresh report name, and `python -B tests/bundle_trial.py <local-zip> --idle-window` in a disposable Windows test environment. The full local suite uses system capabilities and disposable signing keys. The in-app self-test is separate.


## Frozen source and package at 55fcb65

All 184 unique local Python suites passed, including signed_update, with no reported skips and no hosted exemptions. The initial SHA, final SHA and 184 individual results matched. All 80 JS scripts parsed and 60 suites passed. Test-only changes in ca0a2d8 tighten the deadline completion and wake checks. The four affected harness suites passed separately. The updated browser Write ZIP passed six-file validation. SHA-256 d21121340985230e76f0f6547d30bd6eda39b68275e3cf396bf3c21c3fff1683.

On Windows at 988ac60, a 45 s Home sample used 2.013% of one core. The 590 s suspended interval used 0.572%. The timer had not finished at exactly 600.000 s. No claim of a sub-160 MB footprint at exactly ten minutes.

|Seconds hidden|Phase|Private MB|Resident MB|
|---:|---|---:|---:|
|600|Asleep|365.77|242.41|
|601|Closed|130.27|181.01|
|603|Closed|130.27|181.01|
|606|Closed|130.27|181.01|
|641 approx.|Closed|130.17|180.98|

The 601 s sample finished at 601.007 s. All four samples finished within 14 ms of their respective targets. The settled interval used 0.268% of one core. Home returned in 0.81 s and Tools animations started and stopped as expected. The long run predates the final measurement harness checks and the last Write mask change. Independent private memory and resident totals are measured over the process tree. Neither is an installer size.

Verified both checksums, ZIP containment and CRC on 2,791 entries, 74 changed app files, PDF through python.exe and pythonw.exe, nine packaged feature suites and isolated setup install, update, repair, CLI startup and uninstall. The separate temporary 2.2.1 rehearsal verified the original signed 2.2.0 ZIP, upgrade, settings, history, three backups and rollback. The temporary name is for testing only.


## 595-second timer verification

The normal release timer at 4a7c28b now starts after 595 seconds. The long Windows run used the real application window and tray with a disposable profile. As with previous idle runs, automatic hardware integrations were disabled. Home measured 2.603% of one core for 45 seconds. The 585-second suspended interval averaged 0.897%, including 0.152% for the sampler. The settled interval averaged 0.58%. Home rendered again in 1.54 seconds. The Tools heartbeat ran on open and stopped on close.

|Seconds|State|Private MB|Resident MB|
|---:|---|---:|---:|
|595.001|Asleep|387.56|279.63|
|596.000|Closed|129.09|179.54|
|600.000|Closed|129.09|179.54|
|601, 603, 606|Closed|129.09|179.54|
|After 35 more seconds|Closed|129.06|179.74|

The 600-second sample finished at 600.024 seconds. The earlier deadline miss of 365.77 MB fell to 129.09 MB, a reduction of 236.68 MB at that specific moment. Settled memory stayed close to the previous measurement. The private budget passed. Resident memory remains above 160 MB.

The real Settings checkbox in an isolated profile enabled early release. The harness observed closure at 30.104 s, verified the saved value after WebView reload and switched it off. This demonstrates WebView persistence within a session. The separate normal release timing above did not rely on that opt-in.

Transport stream audit at dac6502 used a six-second synthetic 1080p30 H.264 TS crop to 720p. Three alternating trials per version measured 2.252 s median before and 3.276 s with the validation, including a separate probe measured at 0.655 s. All six files were 465,545 bytes. Timing reflects a busy test laptop. The additional companion scan applies only to TS, MTS and M2TS.


## Final integrated run at 3469f2c

184 unique local Python suites, no failures or reported skips. All individual records use strict mode without hosted exceptions. All 80 JS syntax checks and 60 frontend suites passed. ZIP and installer checksums passed, all 2,792 ZIP entries passed path and CRC checks, and all 75 changed desktop files matched the frozen source. Ten packaged features passed including the archive reader and extended crop tests. The temporary installer and ZIP both passed install, update, repair and uninstall. The ZIP also passed installed Home, sleep, release, reopen and tool animations. Temporary upgrade rehearsal verified settings, history, shortcuts, three backups and rollback. There was no full native integration self-test or installation on the real profile.

## Sustained Windows playback and appearance

Isolated WebView2 on this laptop with generated silence. Each run measured three 45 s intervals per layout with a 5% ceiling on one core, including sampler CPU. Each run observed 101 playing responses, with visible playing controls before and after every interval. 125% used the source identity. The 150% runs also checked a unique title. These are sampled states. The test cannot prove continuous playback between polls.

|Run|Sidebar max|Dock max|Compact max|Mean across 9|Passed|
|---|---:|---:|---:|---:|---:|
|125% before playback change|2.499%|1.736%|1.840%|1.755%|9/9|
|150% before playback change|5.898%|3.367%|3.574%|3.320%|8/9|
|150% after 68d2c4e|4.547%|2.395%|2.776%|2.788%|9/9|

The first 150% run failed the CPU gate. The second used unchanged polling and avoided repeated DOM writes. Machine load can vary, so the difference cannot be attributed entirely to this change. Accelerated tray release in the latter run used 131.47 MB private and 182.40 MB resident. Reopening took 1.02 s. Separately the full tray595.log recorded 129.09 MB private and 179.54 MB resident at exactly 600 s.

The top-bar switch passed hit testing, accessibility state and native and local storage checks in all layouts. A test draft survived the accelerated idle deadline. Clearing it allowed release, with 129.11 MB private and 0.82 s reopening. See appearanceLive.log.

Read-only device checks passed five groups. One active 1920×1080 240 Hz output had advanced colour off. Four render endpoints, three capture endpoints and 26 USB nodes were enumerated. The NVIDIA GPU reported zero fan channels. There was no HDR change, physical fan command or recording.

## Final integration validation at 56ede97

The original 604eb5b strict run passed 182/184. The first watcher revision fd9fda0 and the final recovery revision 56ede97 each passed 184/184. All 184 final individual JSON files matched their suite name, exit code 0, strict local mode and zero skips. This includes the disposable signature suite. The clean detached final checkout passed 80 script checks and 60 JavaScript suites.

Ten packaged checks passed. The ZIP contained 2,792 entries and matched all 76 changed runtime assets. Checksums, CRC, path containment and the PDF bridge in both Python hosts passed. The 2.2.0-labelled development bundle ran in disposable locations only. Forced registry failure, upgrade, repair, startup, rollback, shortcut cleanup and uninstall passed. A temporary 2.2.1 upgrade fixture retained history, settings and three backups. Helper and delayed deletion steps were simulated. The basic trial skipped native window testing by design. The separate installed idle smoke passed. Neither is the full 128-check native trial.

## Write and two-minute replay at f5ecbbc

The preliminary ea5a9ee and reviewed f5ecbbc checkouts both passed 184/184 strict Python suites. On f5ecbbc each individual result was inspected for the correct name, zero exits and no skips. All 80 frontend scripts, 60 JavaScript suites and ten packaged checks passed. The fresh QA package matched 76 changed app assets and 2,792 ZIP entries. Install, repair, upgrade, rollback, removal and the separate installed WebView idle smoke passed. The full native trial remained excluded.

- The latest extension matched all six files in the clean checkout exactly. Temporary Chrome and Edge profiles passed normal selection, review, accept, undo, sensitive selection refusal and restricted pages. Desktop and browser tests use 137 common examples.
- Generated speech passed five formats, a phrase at the end of a 900 s WAV and 15/15 repeated phrases over a second file. The decoder accepted 900 s of FLAC and rejected one extra frame. One native default voice fixture missed the word “Please”. Explicit 16 kHz mono PCM passed the native picker and draft check. These probes do not estimate general accuracy.
- A synthetic 180 s stream rolled off the first minute and saved 1,800 frames lasting 120.0006 s. Workers exited and temporary output was removed. The 320×180, 15 fps synthetic workload measured 1.908% of one core and 63.652 MB peak private over 45.032 s. The WebView confirmed all layouts, 120 segments and a computed 1 px gap. No real desktop, game or audio was captured.

## Native and HD acceptance on 4434a78

All 184 individual local Python suite reports passed with zero skips. The frontend passed 80 script checks and 61 JavaScript suites. Ten packaged tests passed. The installer bundle contained 2,792 entries and matched 76 changed application files. Temporary installation, upgrade, repair, installed CLI, clean Home and tray reopen, rollback, and uninstall passed. The ordinary bundle trial skipped the full native self-test. The separate installed WebView smoke used accelerated timing.

|Generated source|Decoded frames|Saved duration|One-core CPU|Peak private MB|
|---|---:|---:|---:|---:|
|1280×720 at 15 fps|1800|120.0006 s|5.269%|106.013|
|1280×720 at 30 fps|3600|119.9988 s|10.778%|125.706|
|1920×1080 at 30 fps|3600|119.9988 s|26.737%|188.674|

Each run sampled test Python and FFmpeg together 909 times over about 182 seconds. The marker in the first minute disappeared and all saved frames were decoded. The figures exclude saving and physical screen capture. Other work could run concurrently. The two 720p modes were added to the test harness after the integrated run without changing application code.

Ten isolated Windows recovery handoffs passed in 5.471 seconds. Each checked 18 simulated effects once and both journals. Delayed startup launched three test markers at 30.06, 60.10 and 120.07 seconds. Fresh interpreters refused duplicate claims. Previous and subsequent Windows sessions were not actually switched.

## Document QA at 3709c8f

- Verified each of 184 independent strict Python reports against the detached commit. No failures or skipped lines. The frontend runner passed 80 script checks and 62 JavaScript suites.
- Ten packaged suites passed. The bundle contained 2,792 unique entries with valid CRCs. All 76 changed runtime assets matched source bytes. Both packaged Python executables passed form and preview checks.
- Clean installation, same-version update, repair, installed WebView release/reopen, CLI and removal passed. Public 2.2.0 to a temporary 2.2.1 test label preserved shortcuts, settings, history and three backups. The rollback checks passed. The separate full installed self-test was omitted.
- Four native PDF selections, Windows rendering and all layouts passed on the final code. The PDF session used an accelerated tray timer. Its 146.28 MB private sample is excluded from the ten-minute measurement.
- Chrome and Edge disposable profiles passed the filter tests against loopback sites. They exercised all 21 domains and retained checkout styles, fonts and exceptions. No live-site claims.

### Full tray interval at 3709c8f

The isolated real WebView used 2.013% of one core on Home and 0.598% while suspended. Other QA ran concurrently. At 595.000 s the page was still asleep. At 596.001 s it was closed. At 600.000 through 600.007 s the process tree used 129.54 MB private and 180.59 MB resident. Identical readings at 601, 603 and 606 s. The private-memory threshold passed by 30.46 MB. Resident usage exceeded 160 MB by 20.59 MB. Reopened in 0.50 s. See checks/trayDocumentQA.log in the handover.

## Combined acceptance at a71b36f

- Verified 184 unique strict Python reports with zero failures and zero skips. Frontend passed 80 scripts and 62 JavaScript suites. The ten packaged suites passed, including all 26 extended media checks.
- The unsigned local ZIP SHA-256 was f3709599cd380576bb28552a86030ced56f5ae17eac3ffebde5e112f90277a05. Verified 2,792 contained paths and every changed runtime asset (77). The local Setup SHA-256 was 05f7051b0e1f1e68424de34ed50de9e307a983c113af26cef7ce1a3d2d4c6a73.
- Two installed trials passed install, update, repair and removal. The first intentionally skipped window testing. The second exercised the installed WebView, theme switching in three layouts, Unicode draft survival and the 30-second preference. The full native shortcut report remains separate and unavailable.
- The prior signed 2.2.0 payload upgraded to the temporary 2.2.1 test label. Backup count was three. Rollback and shortcut checks passed. The separate delayed startup trial launched the generated marker once at 30.26 s. Windows sign-in and approval were simulated.
- Write passed in a disposable desktop session and both Chrome and Edge. No live dictation was used. The timed 600-second memory benchmark remains the one at 3709c8f.

## Safety acceptance at c82ee9a

The final detached checkout passed all 184 strict Python reports with zero skips, 80 script checks, 62 JS suites and 15 packaged suites. The extra packaged suites include 40 simulated hardware cases, 29 mouse cases, file copying, eight journal cases and speech lifecycle checks. Both packaged Python executables passed PDF checks. All 77 changed runtime files matched the bundle. All six Write extension assets matched source.

The final unsigned QA ZIP SHA-256 was 028984ce8d03d5478060b31d89cb1857aec67792fe907d2363cab75a4b7a529e. The Setup SHA-256 was 9f0ec9ed9147be9cec93a9ebead5ea67342697272ad1e937d76c0f4855fe869e. An earlier ad-hoc reader attempted to read an intermediate build before packaging completed. The reader failed. The corrected checks wait for completed package verification. These digests cover local QA, with no release signature.

Installed idle, three themes/layout round trips, draft protection, install, update, repair, rollback and removal passed in isolation. Prior-version settings, history, shortcuts and three backups verified under the temporary 2.2.1 label. The full native report was not attempted.

The copy review reproduced 2,097,664 bytes reaching a replacement directory. The changed-timestamp regression now refuses both file and folder attempts. Eight independent scratch cases passed on the final correction. An earlier 64 MiB local benchmark at 78005c5 measured 166.0 ms median to copy and 110.9 ms for unchanged content over five trials each. Physical drives were not part of that measurement.

## Final local checks at 2f05bce

Two detached checkouts passed all 184 strict Python suites, first eb4ed3f and then 2f05bce. The latter has 184 individual result files with zero failures and zero skipped lines in checks/gateqa-results. All 80 browser scripts parsed and all 63 JavaScript suites passed. The standalone test completed 20 private Windows queue cycles, including 10 idle and 10 interrupted saves, with simulated hotkey bindings.

The final QA package contained 2,792 ZIP entries. Both checksums, CRC, paths, 79 changed runtime files and both packaged PDF bridge invocations passed. Six device, audio, backup and speech suites and ten media, archive, presentation and PDF suites passed under bundled Python. The temporary installation passed install, update, repair, CLI and removal. Isolated upgrade used a scratch 2.2.1 label and the verified public 2.2.0 payload. Three database backups, settings, history and shortcuts were checked. The separate installed idle smoke passed with Unicode drafts and three layouts. Full native self-test skipped, see docs/native-integration-qa.md.

Local staging accepted the tested digest. It rejected a wrong tag, missing installer and unsigned installer. The Authenticode check accepted a trusted Windows OS executable as a positive control. No signing service ran. See checks/stagingGateQA.log.

### Full 595-second release timer on 38632f0

The real isolated WebView averaged 1.284% of one CPU core on Home and 0.726% while suspended. Other QA ran concurrently. At 595.000 s the browser was asleep, at 596.000 s it was closed. Sampling from 600.000 to 600.013 s showed 130.83 MB private and 182.26 MB resident. Private passed by 29.17 MB. Resident exceeded 160 MB by 22.26 MB. The same figures held through 606 s. Reopened in 0.72 s and exited with code 0. Raw evidence in checks/trayPublisherQA.log. The final code delta covers audio recovery, release preflight and their tests.

## Desktop Write at ef3fed1

The disposable WebView selected a synthetic 30-minute PCM WAV and returned its last spoken phrase in 2.334 seconds. A separate simulated recognizer returned exactly 36,000 characters to the real review bridge in 0.106 seconds. An oversized addition left the entire draft unchanged. In the bundled interpreter, WAV, MP3, M4A, FLAC and OGG fixtures passed. The final phrase at 1,800 s took 0.052 s to decode and 1.385 s to recognize. All 30 spaced phrases were recognized. The compressed test rejected one excess frame, and the WAV test rejected one byte over 64 MiB.

For 36,000-character synthetic input with unfinished tags, five-run median combined grammar and style time dropped from 549.96 ms to 44.47 ms. The prior engine used its original rules with the size guard raised solely for comparison. Median ordinary text time was 34.01 ms before and 33.82 ms after. Suggestions matched in all four samples.

### Synthetic speech quality

- A 30-minute en-US Windows test of six generated phrases repeated 100 times took 26.83 s with 247.03 MB peak sampled private memory in the test process tree. All 3,200 normalized words matched.
- A separate 30-minute sample mixed two Windows voices, four rates and 20 different sentences repeated 20 times. It took 23.09 s, peaked at 250.99 MB and produced 21.97% word error against 2,740 reference words. Memory was sampled every 250 ms, so brief peaks can be missed.
- The controlled matrix used the same 137 words at every voice and speed, eight trials per engine. Word error counts substitutions, insertions and deletions over lowercased words, ignoring punctuation. Digits and number words count as different. Windows averaged 21.72%, ranging from 1.46% to 41.61%. Two locally cached models ran with CPU int8, two threads, beam size five and no downloads. Tiny English averaged 1.28% and multilingual tiny averaged 1.37%. The initial direct filename test failed because the installed PyAV binding rejected metadata_errors. Passing decoded mono PCM worked. These short, repeated synthetic samples cannot establish performance for natural speakers, meetings, accents or background noise. The models are research comparisons only.

See checks/nativeLongQA.log, pkgLongQA.log, benchmarkLongQA.log, denseLongQA.log, mixedLongQA.log, matrixLongQA.log and alternativePCMLongQA.log in the handover.

## Files and recovery at aa4f2c6

- Before the fix a valid split file of 2,100,004 bytes triggered a checksum error. The final detached tree extracted 33,554,436 bytes in 33 parts through the real queue in 0.397 s including 257.74 ms for review. Peak Python allocation traced during the job was 2,169,035 bytes, excluding fixture creation, native allocations and OS cache. Final SHA-256 matched, all part sizes and timestamps stayed unchanged. Corrupting a middle part caused refusal and left the previous output alone. See largeSplitRed.log and largeVolumeQA.log.
- Real isolated Windows WebView passed Review via part 1, Quick via part 2 and Queue via part 3 on a generated 3,000,004-byte stored RAR5 file. Byte equality passed in each layout. The same three layouts passed the existing 7z workflow. See nativeVolumeQA.log.
- Windows archiveint 10.0.26100.9711 read an independent eight-part compressed RAR5 with two files and 510,280 decoded bytes. CRCs matched the [upstream test](https://github.com/libarchive/libarchive/blob/966197bf41eda81a26be9848b33af6df1f154caa/libarchive/test/test_read_format_rar5.c). Omitting part 1, 4 or 8 failed. A four-part solid RAR5 produced nine entries and 117,398 bytes. Selecting its final 90,808-byte entry alone also passed. Three-part RAR4 produced a 20,111-byte file. A separate mixed RAR4 listing blocked a link. Only generated data was extracted to disk. Upstream data went to in-memory checksums. See archiveUpstreamLongQA.log, compressedVolumeQA.log and matrixVolumeQA.log. Inputs are excluded from the handover.
- Three trials of two independent scheduler processes sharing a locked marker produced one verified database each, never a duplicate. The recheck interval was shortened to 150 ms. Each snapshot passed SQLite quick_check and retained the expected session. See scheduleVolumeQA.log.
- Three separate child processes deliberately exited after publishing a synthetic 1 MiB file and before journal cleanup. A new process after each exit found exactly one pending row. After a source timestamp change each retry verified the completed file, cleared that row and kept all versions. A fresh backup succeeded after the test folder was archived. The packaged fixture saw three journal reads for 13 unchanged files and one cleanup. See lossVolumeQA.log and profileVolumeQA.log.

## Optional browser filter 1.0.2 at ea525cd

The detached tree passed 80 script checks and 64 JavaScript suites. All six packaging regressions passed. Two separate builds were byte-identical, with seven files, verified ZIP CRC and SHA-256 88be41a7c7ffd538fbfb66d0d344eedc3e08b83be7f13eecd706d9f812a22553. The delivered file matched the tested ZIP.

Edge 159 passed 15 browser checks and Chrome 159 passed 13. Every test hostname was mapped to loopback. All 21 configured domains were reachable when off and filtered when on. The test checked images, scripts, fetch requests, media, pings, embedded objects and subframes, plus CSS, fonts, first-party behavior, top-level navigation, nested frame exceptions, checkout, rule migration and recovery. See EdgeFinalFilterQA.log and ChromeFinalFilterQA.log.

Edge retained enabled and disabled state across separate restarts and an extension reload. The temporary Chrome installation disappeared on restart. The test protocol returned an empty matching extension list and loading again created a new instance. An explicit runtime reload also removed the test extension. Chrome therefore has a same-process toolbar reopen result only. Neither result proves real-site compatibility.

## PDF detail acceptance at aaafde6

The browser regression first failed on Chinese (graphemeRed.log). Edge and Chrome passed the expanded tests including long tokens, joined emoji, flags, Korean, markup, grouped edits and missing segmentation. 80 script checks and all 64 JavaScript suites passed. PDF selection and extraction tests passed. Both isolated Windows runs exited successfully, including six native Open selections, simulated cancellation, all three layouts and four Unicode cases. Quick tray reopens were 0.73 s and 0.65 s. These are accelerated checks, not ten-minute benchmarks. See checks/grapheme*.log.

## PDF and installer verification at 20dcbac with 0be3bf2 checks

Ten form tests passed, plus the Windows pixels check, five strict Python suites, 80 script checks and 64 JavaScript suites. The updated bridge test passed separately under source Python and both packaged Python executables. The native source Save As trial wrote the expected code to a new file. Packaged WebView comparison and form trials used generated files and simulated dialogs. Both passed. Real installed idle-window trial passed all three layouts, draft retention, release preference, wake and uninstall. Installation, same-version update and repair used a disposable profile, redirected shortcuts and a stubbed admin helper. No real global hotkeys or version migration were tested.

The QA archive contained 2,793 entries with valid CRCs and safe unique paths. All 79 changed application files matched. ZIP SHA-256 9cb84d8df9e36dda4e3e6240f4f7af7c6051056775be769880a03298741fe58e. See pair*.log, checkFilesPairQA.log and windowPairQA.log.

## Multiline and radio acceptance

e57128d and 16aed60 each passed 184 strict Python suites without skips, 80 script checks and 64 JavaScript suites. The 368 per-suite JSON reports were individually checked. Counts refer to the same tests at two revisions. See checks/linesqa-results and checks/radioqa-results. The final revision passed 20 PDF form unit cases. The real source WebView saved a copy in a disposable folder using Windows Save As. The synthetic over-limit paste was cancelled and the original draft remained intact.

Windows rendered 75 glyphs on four soft-wrapped lines and preserved an empty line. The radio centres returned grayscale [0,255], [255,0], [0,255] across two saves. A separate 10,000-case wrapping check took 0.25 s. One hundred radio round trips took 5.41 s and 100 multiline round trips took 0.64 s on this PC. These timings include parsing and writing in memory.

The final unsigned ZIP SHA-256 is 269dfb2b3aa9d579473d70cff4f1737148a9147ebef116648b7e798e67ed8854. All 2,793 entries and 79 changed runtime files passed verification. Both Python launchers passed the packaged worker. Five packaged renderer and viewer scripts and eleven other packaged checks passed. Both development builds passed isolated install, update, repair, idle-window and uninstall. The separate 2.2.0 upgrade rehearsal used a temporary 2.2.1 label, verified the original signature and digest, recovered from a failed probe and preserved settings, history, shortcuts and three backups. Staging rejected an incorrect tag, missing files and an unsigned installer. No live signing or publishing was attempted.

## PDF multi-selection results

At 4775b7b, 80 script checks, 64 JavaScript suites and five strict PDF suites passed. Native WebView Save As and disk checks passed for disjoint labels and codes. Windows confirmed the selected rows, changes, clearing and compact list. After 8a76bb6, 28 PDF form tests and five strict suites passed. All 256 transitions on a four-item list with a blank label passed in 3.17 seconds. The earlier 184-suite runs predate this batch.

Both QA archives passed checksum, path and CRC checks on 2,793 entries and matched 79 runtime files. Both bundled Python launchers passed the PDF bridge. The first archive at 4775b7b failed the separate single-choice pixel equality check. The test did not preserve the failed image. In nine separate diagnostic renders all label images matched each other and differed from all code images. The original mismatch is unresolved.

A low-priority build timed out in the 60-second installation probe. Normal priority passed at 8a76bb6 with unchanged deadlines. ZIP SHA-256 afa50aefc664a55d813343942ce9efefa2cefc3ba531b7bf2d1cad57af669af8. The packaged run passed 28 form tests and Windows multi-select, radio and multiline rendering but stopped at the 15-second single-choice renderer timeout. Neither packaged viewer script ran. Heavy Blender load was concurrent. A separate sample measured 100% system CPU. Concurrency does not prove the cause of the earlier pixel mismatch.

The experimental direct renderer at 3d62a6b matched three synthetic reference image hashes in a bounded worker. Under contention one cold direct run hit 25 seconds and one completed in 21.574 seconds. The existing path timed out at 25 and 15 seconds. No reliable speedup demonstrated. The experiment stays separate. At 4b5fe64 an isolated timeout regression and lock-release checks passed. Full packaging of that error-message change remains pending. See manyCold.log, manyTimeoutGreen.log and narrowPackaged.log.

## Packaged Windows PDF acceptance

Development ZIP dd6f5647bda21bebb405ad1aad93f86e1f534fc144790cf0d76727bb18788b12. All 2,793 entries checked, 79 asset matches, both Python launchers passed. All eight package checks passed including 28 form tests. The comparison viewer took 89.34 seconds and Files took 43.33 seconds for their complete scenarios, including sleep and reopen. Six native file selections and one native Save As succeeded. The three 933 by 1400 choice previews matched where expected. The only changed pixels between the code and label were in (109,363,291,386) inside (93,350,560,397). Five strict PDF suites and eight offline harness tests passed. A synthetic mismatch produced three recoverable PNGs. Prior full suites are historical.

Isolated Setup 7ea4aea67cc35637b402fa0051badc0f9a733b88a8a6502b55855c815aabbd96 returned zero for the same-version lifecycle including installed window checks. See checks/windowProofPDF.log.

## Local b405dc6 build

ZIP 31826fcb1afe42493c549aa58fedb6da6afd7fa3d81d844930dad4b42f36af04. Setup ef0c988163b924638e65aeedb18e4a57b79a1f60517441ca85d079cd5b5a4063. CRC and containment passed on 2,793 entries. All 79 changed app assets matched. Both embedded Python launchers passed PDF bridge checks. The native PDF suite passed 8/8. Comparison and form scenarios took 75.31 s and 37.76 s, including file dialogs and release checks. Reopen times were 0.91 and 0.74 s. Six native Open selections, Open cancellation, Save As cancellation and a successful save with independent readback passed.

The separate 1.0.1 Write ZIP SHA-256 is 4f9a90472194ffac252604a0beae0eddd5b5d2b0c848388d0671c10f0a41ca68. Node ran its bundled checker against 184 examples and 104 spelling pairs. With a clean repetitive synthetic draft and 13 runs at each length, median checker time on 440 and 33,000 characters was 0.16 and 9.34 ms in Node, 1.01 and 71.56 ms in desktop Python. These measure only the rule engines. There was no browser installation or microphone input.

The real source WebView launched after the tray icon edit and before the writing updates. Other QA ran concurrently. Home used 2.569% of one core. Suspended use was 0.636%. The browser was asleep at 595 s and closed at 596 s. The 600.000 to 600.009 s process-tree sample measured 122.31 MB private and 173.86 MB resident. The previous sample was 130.83 and 182.26 MB. The 8.52 and 8.40 MB differences include run-to-run variation. After release the 35 s sample averaged 0.357% of one core with 122.22 MB private and 173.84 MB resident. Reopen took 0.83 s and the process exited normally. See checks/idleIcon.log. The installed package exercised shortened tray intervals separately.

On b405dc6 all 184 strict Python suites passed with zero skips, including disposable-key signature rejection tests. Each result is saved under checks/correspondqa-results. The separate frontend run passed all 64 suites and 80 syntax checks. Eight offline packaged runner tests passed. The earlier 7/8 native gate log is retained as a historical failure, superseded by checks/packagedCorrespond.log (8/8).

## ee5baee source checks

Eight strict suites passed for media crop, archive policy, reader and queue, writing assistant, style, bridge and replay lifecycle. The full frontend run passed 80 script checks and 65 suites. All three archive layouts extracted synthetic files in the real WebView. Desktop Write and Crop WebView tests passed. The extended media run returned 30 PASS markers and exit zero including portrait AVC and HEVC quarter turns, seeking, crop pixels, audio, refusal of skewed and 45-degree display matrices and FFmpeg-only GIF operation.

The Write 1.0.2 archive SHA-256 is 00a6ea6c8c1a15af11e8a6f2a15f486f193c3fe3fd73101a02c166fadac9f69b. Six packaged files matched source. Node verified 184 shared examples and 104 spelling pairs. A simulated popup DOM checked the full 36,000 UTF-16 units, 500 edits, CRLF replacement, rejection of oversized appends and drops, and Undo. No live add-on loaded. The 184-suite desktop regression and installer results above predate this checkpoint.

## Post-integration verification at 509579b

The earlier 184-suite run passed before archive integration. At 7e4cb7e, 185 of 186 strict suites passed with zero skipped lines. Only wired failed. The test-only correction passed all six focused suites including wired and a separate negative control. All 11 packaged checks and disposable install, same-version update, repair and uninstall passed. The QA ZIP 42d7e4a5490ca6d707bce7260d1dcff4f9e8e9ba4c3b2abae0499bdb8eb00bb3 passed 2,793 entry checks, 81 changed asset comparisons and both Python bridges. The historical signed 2.1.0 to 2.2.0 loopback trial passed.
