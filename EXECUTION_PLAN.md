# Execution plan

## January integration 87b21e1

The fcc7833 baseline passed all 186 strict suites. Integrate 7f0ab9b, 3bbfa2f and 87b21e1 together. Retest source, installer lifecycle, packaged tools and the real ten-minute deadline separately. Keep signed release verification separate from local packaging.

Integration and local package gates passed. Use the package-producing checkout for byte-level checks. Verify publication identity, native controls and signed upgrade evidence in a dedicated release run once authorized.

## Earlier checkpoints

1. Compare the shipped commit and actual tests to the handoff, release evidence, feature docs and historical roadmap.
2. Work concurrently in separate worktrees for thermal controls, mouse recovery, measurement and Toolbox. Use four active slots including orchestration.
3. Require reproducible failures or explicit new behavior, regression tests, scoped commits and independent diff review. Resolve findings before acceptance.
4. Validate the combined source in isolated profiles. Reserve a quiet interval for performance. Separate simulated coverage from live device evidence.
5. Refresh records after each batch. Release requires a new version decision, explicit signing, installation and publication authorization.

## Resuming safely

Use the local/next-integration worktree. Compare the source diff against eb24cde. Read the [coverage matrix](docs/next-coverage.md) and [remaining tasks](REMAINING_TASKS.md). Start the next milestone with a frozen commit, then rerun test suites against that single revision. Run the Home benchmark separately from build jobs. Keep real hardware testing and approvals distinct from local simulations. Do not infer production readiness from test totals.

## Completed integration and repeat procedure

The first frozen source pass used a detached checkout of 9409d47. Historical runs evaluated only the declaration prefix of tests/run_checks.py up to the line beginning tests=[a for a, with --all in sys.argv. They removed signed_update and passed explicit names to individual invocations with up to five workers. The runner itself has no list-only switch. The user subsequently approved disposable keys, so python -B tests/run_checks.py --all is authorized on this branch. Each suite receives its own temporary profile. Launch tests/run_frontend.py once for JS. Keep tests/idle_laptop.py separate from these workloads. Use --compare-layouts to compare navigation choices in one session and --repeat-home to assess three consecutive windows. Combine these flags for three samples per layout. Add --media=quiet or --media=playing for a maximized window with a synthetic playback session. Exclude any failed visibility checks. The --quick option changes tray timing and cannot prove the ten-minute budget.

For the next release repeat the complete run on its own immutable commit with version-specific key approval. The existing public build did not include the new source.

## Write integration

The desktop editor and extension share web/write.js and web/write.css. The desktop uses local Python checks and opt-in System.Speech. The extension has a self-contained JS rule set, requires no local server and has no microphone permission. Test through tests/run_frontend.py, tests/run_checks.py --all, tests/write_window.py and an isolated browser. Build the extension separately as described in docs/write.md. An editor test opens its own isolated application. Do not run it against the user's working instance.

## Local file tools

Run python -B tests/file_tools_window.py on Windows with WebView2. It opens an isolated profile, creates two PNGs and a one-field PDF, refuses an occupied target, saves to browser-private storage, rereads values and checks the tray cycle. Run node tests/write_selection_edge.mjs separately for the browser extension. Review unattended tests before any live device or user profile changes.

## Post-lookup checks

Use python -B tests/run_checks.py instagram siteview fetch download_guard and node tests/web_faults_test.cjs. Run python -B tests/instagram_window.py separately in a disposable profile. It replaces the network, site opener and queue writer with controlled responses, using the real Downloads controls. Keep signed-in checks separate from automated testing.

For 8910c1b, the serial group was papers_edge, convert, papers, office, apps, kinds, window, fetch, installer, pdf_editor and speech_dictation. Run other suites in isolated profiles with up to three workers. Run performance and QA packaging separately. Retain the earlier failed samples.

The 18e23d6 verification uses the same serial group and three-worker limit as 8910c1b with the additional instagram suite. Measure the ten-minute interval without concurrent suite or packaging activity.

Keep QA packaging separate from release promotion. For the Home matrix run tests/idle_laptop.py --compare-layouts --repeat-home --quick with --media=quiet and then --media=playing. Collect full tray timing separately. Reject hidden samples. Preserve invalid attempts in evidence.

On Windows from a clean checkout, run python -B tests/upgrade_from_220.py with the original release ZIP path and adjacent .sig file. This trial checks the migration decision and rollback in the packaged runtime. It leaves the release version and profile unchanged.

Use python -B tests/startup_timer.py on an unelevated Windows desktop for the live timer check. It uses disposable marker programs and redirects the profile. Keep the sign-in test separate.

Run the shared examples through both tests/write_bridge_test.py via run_checks.py and browser/lanes-write/tests/write.cjs. Also run tests/write_selection_edge.mjs and tests/write_window.py for the real controls.

Run python -B tests/speech_offline.py for an opt-in Windows integration check with installed en-US speech support. Run node tests/write_selection_edge.mjs with no argument for Edge and with --chrome for Chrome. Both checks use isolated fixture data.

For local Windows PDF acceptance run python -B tests/file_tools_window.py --native-save in an interactive desktop session. It opens a real Windows Save As dialog for a synthetic document and checks the output in a temporary folder. Without that flag it tests the native bridge with simulated choices only. Run pdf_destination and pdf_save_bridge via tests/run_checks.py.

## Reproduce the recovery and Downloads checks

Use an isolated Windows test profile and a local NTFS temporary folder. Run `python -B tests/run_checks.py file_power file_power_journal backup_schedule db_safety instagram siteview fetch convert` and `python -B tests/run_frontend.py`. The opt-in scripts `tests/copy_interruption.py`, `tests/file_power_window.py`, `tests/instagram_window.py` and `tests/file_tools_window.py` exercise synthetic process loss and real Windows controls. The interruption test kills its own disposable child. The Instagram test simulates site responses. A physical reattach or signed-in download is a separate check.

## Recorded audio and scaling

With Windows offline en-US speech installed, run `python -B tests/recording_test.py --exact` and `python -B tests/recording_formats.py`. The second check requires FFmpeg and generates its own speech. Run `python -B tests/recording_window.py` to accept the generated WAV in a real Windows Open dialog scoped to the temporary test process. Run `python -B tests/write_window.py` separately to cover existing editing and simulated microphone behavior. Neither test requests microphone input.

Use `python -B tests/idle_scale.py 1.25` for a WebView-only scale check with three 45-second Home intervals. Check each observed devicePixelRatio and media state. There is no Windows display setting change. The tray delay in this harness is shortened.

## Next integration

Preserve 8135a2e as the tested baseline. Implement the separate optional browser filter, phone presentation control and PDF comparison concurrently. Review changes across feature boundaries, register tests, rerun combined checks and keep existing user profiles isolated. The design decision does not authorize installing an extension or granting access to a personal phone.

## Combined acceptance

d970374 freezes the desktop code, 41bf332 updates the separate add-on. Run all 177 named checks in a clean worktree, validate local payloads, repeat the signed-source to disposable upgrade and replay the Instagram scenario. Repeat the frontend suite and disposable Chrome and Edge checks after the add-on corrections. Avoid a live PowerPoint session or account use.

## Media acceptance

Review frame selection, changed-source refusal, output bounds and screen privacy independently. Use generated images and FFmpeg test sources only. Do not record any live window, desktop or microphone. Test on the combined code and rebuild unsigned QA packages in isolation. Collect any cases the runner omits separately.


## Review and verification order

1. Freeze 3a6ad0e in a separate checkout for 184 distinct suites including 16 local suites. Each process receives its own temporary profile. Preserve any failures.
2. Build 2d356af independently after startup and writing review. Repeat the changed suites, compare changed application files against ZIP contents, check the installer and exercise the embedded interpreter. Keep QA artifacts out of release channels.
3. Use the disposable installed Home smoke for rendering, wake and tools. Measure ten-minute memory independently. Keep the full native self-test with its live integration requirements separate.
4. Rerun review findings and attach evidence. Check the final patch against the public baseline using an isolated index.


## Updated ten-minute gate

Run the standard Home and tray clock in a separate checkout at 4a7c28b. Require a complete reading beginning at 600 s and ending no later than 600.5 s. Reject missing children, unresolved pages, earlier or later substitute readings and interrupted timing. After this run, exercise the actual Settings checkbox in a separate profile followed by the installed WebView smoke. Do not overlap these native windows. Recheck the integrated release source at d4d0894 and record any subsequent changes separately.


For the final integration repeat, freeze 3469f2c. Include ten package feature probes, verify every changed desktop asset, test the setup executable and exercise the installed ZIP window separately. Validate summary counts against individual verdicts and confirm a clean detached checkout. Retain the desktop application and browser extension under the existing release approval boundary.

## Follow-up acceptance

Keep each foreground window measurement isolated from competing QA windows. Measure nine 45-second Windows playback intervals per scale with a synthetic silent file. Track each miss, verify active playback at both boundaries and at least eight matching system observations. Recheck the CPU budget against unrounded process-tree totals. Only the full tray run can demonstrate the 600-second memory target.

Freeze the source revision, build in an independent checkout and retain each strict result alongside packaged checks. The next release requires separate native lifecycle evidence in a disposable interactive Windows environment using the exact assets. See docs/native-integration-qa.md.

## Extended recording and replay checks

Use generated voices and frames only. Test 15 minutes of decoded audio and one excess frame, a 12,000-unit draft, explicit cancellation and UI feedback. Check matching grammar and tone edits in desktop and extension, with protected spans and examples that must stay unchanged. Use separate temporary Chrome and Edge profiles. Confirm the 120-second buffer rolls over, decodes to the requested length and leaves no active workers. Rebuild and validate on the reviewed revision.

## Native verification order

Run delayed-launch and recovery trials under separate temporary profiles. The recovery trial must demonstrate both mutex acquisition orders and confirm pending restores in both journals. The delayed startup trial must count attempts and marker writes separately. Verify clean page startup and reopening, including browser-level fault injection. Exercise 120-second replay with a generated moving pattern and verify the saved clip by decoding it. Retain the independent runtime, package and frontend results by source revision.

## Combined verification for 3709c8f

Freeze the five local commits since aa21462 in a detached worktree. Exercise the Python checks with per-suite records, the frontend, generated PDF inputs and packaged interpreter. Verify installer operations in isolation. Measure the full tray interval with a live window. Concurrent QA makes this run unsuitable for a quiet CPU baseline. Keep release gates separate.

## Installed acceptance at a71b36f

Check a fresh detached worktree against the complete local runner. Require per-suite exit and skip counts, application byte matching, packaged media exercises and installation checks. Run the delayed-startup trial only on the locally generated ZIP after archive verification. Separate sign-in substitution from the real timer. Keep full native shortcut acceptance in a disposable interactive environment.

## Safety acceptance

Run firmware and HID tests with fake device calls. Confirm explicit refusal, ambiguous timeout, recovered mode and curve, and no flash under changed settings. For backups use temporary directory substitutions, alternate path casing and an old copy journal. Test both Write actions with generated speech or a fake microphone provider. Exercise the final code in a detached checkout with the standard runner, installed checks and five extra packaged suites for these changes.

## Windows follow-up

Run private thread queue tests and linked endpoint simulations independently. Use a real disposable WebView for the unaccelerated tray gate. Freeze reviewed sources before strict Python, JavaScript, package and lifecycle checks. Reject an unsigned QA installer and compare with a trusted Windows executable as a positive control. Keep optional hosted signing disabled.

## Longer recordings

Verify the file parser and recognizer worker separately from the desktop editor. Recheck the 15-minute boundary before testing 30 minutes, one extra frame, the existing 64 MiB cap and rejection of one extra byte. Use an isolated WebView and generated speech for the file dialog. Exercise both browser engines independently. Keep comparative speech model experiments separate from the release package.

## Multipart archives and recovery

Reproduce interrupted backup publication and lock failures in temporary profiles. Verify missed timers and stale callbacks independently. Test archive handling against generated short final volumes, malformed input and pinned upstream fixtures, with no third-party binaries extracted to disk. Run the actual desktop layouts against generated data. Repeat strict, packaged and lifecycle checks on the combined tree.

## N4 package verification

Reproduce storage failures with disposable extension API simulations. Exercise network behavior through both browsers with loopback-only fixtures and compare page results to server receipts. Run the full frontend suite, build twice from a detached tree, compare bytes, retest with the packaged files and verify delivery. Keep the optional add-on separate from the desktop installer.

## PDF acceptance sequence

Use two independent fixtures, a browser bridge stub with markup and size extremes and a real Windows WebView with generated PDF Unicode mappings. Check both word and character boundaries, review alignment costs and test all frontend suites. Retain desktop packaging and native user-session gates.

## Form fidelity checks

Test PDF internals and Windows appearance independently. Verify existing choices, changed choices, Undo, original data and blank fields. Exercise the real viewer and native Save As on synthetic documents. Verify the isolated QA bundle against the source and compare saved and reopened values.

## Windows PDF acceptance

Hold the multiline snapshot fixed for all Python suites. Isolate the radio parser, renderer, interface and fixtures on a second checkout. Review the combined diff and rerun affected tests, including actual Save As, renderer checks and bundle asset verification. Record which snapshot produced each result.

## Multi-select verification

Preserve selectable labels separately from export values. Test all transitions on a mixed four-item list, including a blank option. Compare visible highlights against Windows pixels for disjoint, changed, cleared and short lists. Save an editable document in a disposable profile and reopen it. Keep prior failed QA logs alongside the latest evidence.

## Package regression sequence

Check installer and archive hashes, then verify app assets and both embedded launchers. Run tests/packaged_pdf.py with the trusted archive, digest and --native-dialogs. Inspect each result before isolated installer lifecycle testing. Reserve sign-in, hardware and global shortcut tests for a dedicated session.

## Integrated local build b405dc6

Verify the 184 strict source suites separately from frontend, actual packaged Open and Save cancellation, Write and isolated installer checks. Keep the ten-minute benchmark distinct from accelerated release checks. Verify extension contents and execute its bundled review code with synthetic inputs. Leave live profile installation, signing and distribution outside this run.

## Track and volume validation

Use generated media and disposable archive sets. Exercise both selected-track preview and export. Re-resolve volumes before accepting a scan, starting extraction and publishing. Keep popup DOM testing separate from browser installation. Rebuild the desktop package and repeat candidate acceptance after the source freeze.

## Post-integration verification at 509579b

Keep the 186-suite results and correction separate. Before distribution run all checks together on an approved candidate and obtain both private reports described in docs/native-integration-qa.md. Recheck resident memory and physical acceptance separately.
