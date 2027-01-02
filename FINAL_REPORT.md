# Lanes development handoff

## January integration 87b21e1

Local integration 87b21e1 covers interrupted archive reminders, video frame orientation and native tray artwork. See the latest evidence below. This is an unsigned QA build using the development baseline version. Do not distribute as 2.2.0.

Both baseline and integrated code passed all 186 strict suites. The 11 packaged checks passed after correcting the PDF test. Installation, same-version update, repair, uninstall and two migration rollback exercises passed in disposable profiles. Changes after 87b21e1 are confined to tests and records.

The January tray test used the native icon branch on fcc7833 with a disposable profile. Home averaged 1.111% of one core. The page closed by 596 seconds. At 600.001 seconds the process tree used 119.92 MB private and 175.23 MB resident. Reopen took 0.50 seconds. Private memory passed, but resident use exceeded 160 MB by 15.23 MB. Other tests ran concurrently. This is a source measurement, not a signed package measurement.

## Earlier checkpoints

**Hold the next release.** The installed and public build remains [2.2.0](https://github.com/shihaanhussain/lanes/releases/tag/v2.2.0), commit eb24cde. The following changes are on local/next-integration. No new version was signed, installed, pushed or published. Startup settings, user history and firmware were left alone.

## Multi-select lists through 4b5fe64

The three PDF layouts now support multiple selections. All 256 four-item selection transitions, 28 form tests and five strict PDF suites passed after the narrow-box correction. All 64 frontend suites passed on the unchanged UI. Real Windows Save As passed at 4775b7b. A later worker change now reports preview timeouts accurately.

**Release acceptance failed.** The first packaged run failed the single-choice pixel check. The next passed the multi-select, radio and multiline checks but timed out during single-choice rendering under heavy CPU load. The two packaged viewer checks were not reached. New diagnostics retain synthetic pixel and drawing hashes. The direct renderer under checks/experiments is a separate trial, excluded from the application. See BENCHMARK_RESULTS.md for the evidence and REMAINING_TASKS.md for the next checks.

## Previous local acceptance at 16aed60

All three form layouts support multiline answers and single-page radio groups. Real Windows rendering, worker readback, a generated paste event and native Save As passed. The combined source passed 184 strict Python suites with zero skips and 64 JavaScript suites. The isolated installer passed install, update, repair, window checks and uninstall. An upgrade rehearsal from the signed 2.2.0 archive also passed rollback and data preservation. The 2.2.1 label was temporary. The QA installer lacks a publisher signature and release staging refused it as intended.

See BENCHMARK_RESULTS.md for the exact QA ZIP digest. The full native global shortcut test, hardware acceptance and authorized versioned release remain open. No changes were made to the personal installation.

## Earlier PDF choices and local installer through 0be3bf2

Single-choice PDF fields can display a label and store a different export code. Undo preserves unselected fields and explicit blanks. Ten form tests, Windows pixel comparison, native Save As, all 64 frontend suites and five targeted Python suites passed. Both bundled Python executables passed the updated PDF bridge test. The packaged viewer passed PDF comparison and form checks. A disposable installer trial passed install, same-version update, repair, idle-window checks and uninstall. This is unsigned QA using the existing version number. The full 184-suite result below predates these edits.

## PDF comparison at aaafde6

Compare text now highlights changed characters in long identifiers and eligible unspaced text. The new test failed on the original code. All 64 frontend suites and the real Windows viewer passed, including six native file selections. Cancellation was simulated. The new QA archive also passed the packaged viewer check. Page matching and semantic comparison remain open.

## Latest optional filter acceptance at ea525cd

Lanes Ad Filter 1.0.2 keeps site exceptions if a partial browser restore leaves inconsistent rules. It also handles stale controls, quota failures and unreadable storage. The add-on starts off. The standalone ZIP passed 15 loopback checks in Edge and 13 in Chrome. Six packaging regressions and 64 JavaScript suites passed. Edge passed full browser restarts with filtering enabled and disabled. Chrome passed only toolbar reopening. Its temporary extension disappeared after a browser restart and runtime reload. Live websites, persistent Chrome installation and distribution remain unverified. The filter batch alone made no desktop runtime changes. No personal browser installation, signing or publication.

## Tray timing on Windows

The idle release starts at 9:55. The isolated WebView had closed by 9:56. At 10:00 private memory passed the 160 MB goal at 130.83 MB. Resident memory missed it at 182.26 MB. Reopening took 0.72 seconds. Hardware integrations were disabled. See checks/trayPublisherQA.log and repeat both metrics on the release candidate.

## Previous local acceptance at aa4f2c6

Fixed missed daily backup retries, recovery after the final file rename and large split RAR5 extraction with a short last part. Three real process-exit trials and three independent two-owner scheduler trials passed on temporary data. All three archive layouts extracted the right bytes. A separate compressed RAR5 fixture matched the [upstream expected checksums](https://github.com/libarchive/libarchive/blob/966197bf41eda81a26be9848b33af6df1f154caa/libarchive/test/test_read_format_rar5.c). No archive binaries or extracted executable files are in this handover.

The final detached checkout passed 184 strict Python suites without skips, 80 script checks, 63 JavaScript suites and 17 packaged feature checks. Installer lifecycle, isolated upgrade and rollback, and the separate installed WebView smoke test passed. See checks/volumeqa-results in the handover. The full interactive self-test, physical media and hardware testing, and version-specific signing and deployment remain open. Test archive inputs remain outside the repository because shell cleanup was blocked. See REMAINING_TASKS.md.

## Earlier local acceptance at ef3fed1

Desktop Write accepts up to 30 minutes and 64 MiB per recording. The draft and transcript together can contain up to 36,000 UTF-16 units. The browser extension remains at 12,000. The real Windows picker, local speech engine and two disposable browser profiles passed. The combined checkout passed 184 strict Python suites with no skips, 80 script checks, 63 JavaScript suites, 16 packaged feature checks, isolated install, upgrade, repair, rollback and removal, plus the installed idle-window smoke test. See checks/longqa-results in the handover. The 2.2.1 number was only a temporary upgrade rehearsal. The full native shortcut test still needs an interactive guest.

Speech accuracy varies by voice. In the synthetic eight-condition comparison Windows averaged 21.72% word error, cached Tiny English 1.28% and cached multilingual tiny 1.37%. Neither model ships with Lanes. No microphone or personal recordings were used. The three local transcription designs are an interactive preview only. See BENCHMARK_RESULTS.md for caveats and REMAINING_TASKS.md for release boundaries.

## Previous local acceptance at 2f05bce

The page can close after 9 minutes 55 seconds in the tray. Unsaved time and date edits now participate in the draft check. The isolated 38632f0 run measured 130.83 MB private and 182.26 MB resident at exactly ten minutes. Only private usage met 160 MB. Reopening took 0.72 seconds. Home averaged 1.284% of one CPU core.

The final checkout passed 184 strict Python suites, 63 JavaScript suites, 16 packaged checks, isolated upgrade and installer lifecycle and installed idle-window smoke. Audio rollback now verifies linked defaults before unmuting. Physical devices remain unverified. The native global shortcut and sign-in scenarios still need a dedicated interactive guest. Hosted signing was disabled. The QA package is not a release. See BENCHMARK_RESULTS.md, PEER_REVIEW.md and REMAINING_TASKS.md.

## Earlier local acceptance at c82ee9a

Interrupted backups verify the destination and older partials before resuming. Legion fan Undo distinguishes confirmed preflight refusal from an ambiguous reply. Logitech writes recheck identity and desktop settings after reading the slot. Both Write speech actions prefer an installed English recognizer matching the selected region and report the engine used.

The clean source and isolated package passed 184 strict Python suites, 62 JS suites and 15 packaged suites. Installed idle and installer lifecycle checks passed. Hardware mutations were simulated and no microphone was opened. Only en-US was installed. Read [the evidence](BENCHMARK_RESULTS.md) and [open release gates](REMAINING_TASKS.md) before using any local artifact. The extra Write ZIP is an unpacked-extension preview. No permission to publish or install it has been assumed.

## Earlier local acceptance at a71b36f

Shortcut shutdown now guards against delayed screenshot and download actions. Installed tests cover protected drafts and changing the header theme. The delayed startup trial used a generated marker with simulated sign-in. Write includes new regional suggestions. Media cropping now selects the requested scene on the tested transport streams and sparse Theora videos.

Verified 184 strict Python suites, 62 JavaScript suites, ten packaged suites and the isolated installer lifecycle. The installed idle test is separate from the full native shortcut test, which still needs an isolated interactive guest. See [benchmarks](BENCHMARK_RESULTS.md) and [remaining work](REMAINING_TASKS.md). No new version is authorized for release.

## Earlier local acceptance at 3709c8f

The idle release threshold is 9:55. The real Windows page was closed by 9:56. At 10:00 private memory was 129.54 MB and resident memory was 180.59 MB. Only the private metric met 160 MB. Reopening took 0.50 s. Measurements used an isolated source profile.

All 184 strict Python suites, 62 JavaScript suites and ten packaged checks passed. The isolated installer lifecycle, rollback, upgrade rehearsal and installed idle window passed. The full native shortcut test still needs a disposable interactive Windows environment. See [remaining work](REMAINING_TASKS.md) before release.

PDF comparison gained optional word changes, corrected high-DPI previews and safer clearing. Stored RAR5 split-file coverage increased. The optional filter preserved storefront styles and fonts in local browser checks. Open its popup once to migrate enabled rules. The handover contains private QA records and both optional extension previews.

## Earlier local acceptance at 4434a78

The startup check now detects early script and style failures and verifies each Home document before and after tray release. Six browser scenarios passed. The two-process recovery test passed ten races with real journals and simulated effects. The delayed-startup trial verified 30, 60 and 120 second delays using temporary marker applications. Full-length synthetic replay passed all three HD presets. See [measured results](BENCHMARK_RESULTS.md).

The clean checkout passed 184/184 strict Python suites without skips, 80 script checks, 61 JS suites, ten package checks and the isolated installer lifecycle including the separate WebView idle smoke. The final 720p choices affect only the optional replay test. Individual Python reports are in checks/nativeqa-results.

Release remains on hold for the [remaining gates](REMAINING_TASKS.md). The full native shortcut and tray driver was not run on the user's active Windows account. Real Windows sign-in, physical crash recovery and game capture remain unverified.

## Prior local acceptance at f5ecbbc

This earlier build added optional two-minute replay, 15-minute recording transcription, and grammar and tone suggestions in both Write editors. The 184 strict Python suites, 80 script checks, 60 JavaScript suites, ten packaged tests and isolated Windows installer cycle passed. The installed idle smoke passed. The full native hotkey trial still needs a disposable interactive desktop. The extension is an unpacked preview. See [the benchmarks](BENCHMARK_RESULTS.md) and the 184 JSON records in checks/speechqa-results.

The synthetic replay saved the last 120 seconds of a three-minute stream. No real game or desktop capture ran. Generated speech tests passed in five audio formats and at 15 minutes with 16 kHz mono PCM. Another test lost the first word of a phrase. Users still need to review transcripts. [Remaining work](REMAINING_TASKS.md) lists these limitations and the hardware and release requirements. No publication or installation in the user's profile occurred.

## Prior local acceptance at 56ede97

The user-approved 9:55 idle release met the 10:00 private-memory budget on this laptop. It reached 129.09 MB private and 179.54 MB resident by ten minutes. The separate Windows playback runs passed 9/9 at 125% and 8/9 at 150% before the change. At 150% after the playback update all nine passed, with a 4.547% maximum of one core. These were development measurements before the final recovery changes. The installed smoke on the final package used accelerated timing.

A full run caught a wiring issue and a slow-start watcher race. The code now checks recovery ownership, preserves outstanding process restoration and defers device startup until recovery. Independent review caught three startup errors that were corrected before packaging. The final clean checkout passed 184/184 strict local Python suites without skips, 80 script checks, 60 JavaScript suites and ten packaged checks. Disposable install, update, repair, rollback, installed WebView and removal passed. Check the individual result files under checks/resume-results and the failure history in fullLiveGate.log.

The full 128-check installed native trial is still open. Its report is now required for publishing. No isolated interactive guest was available. Sign-in, physical interrupted device recovery, broader hardware, and external service testing remain outstanding. The laptop exposes no NVIDIA fan channels. The Instagram post could not be verified anonymously. No permissions or credentials were borrowed. See [remaining work](REMAINING_TASKS.md) and [benchmarks](BENCHMARK_RESULTS.md). Older entries below describe earlier revisions.

## Historical checkpoint at 655d2fc

The combined desktop build a3db6af passed all 181 distinct registered Python suites, including disposable signature rejection, with no reported skips. Replay and cropping safeguards changed afterward. Seven affected suites passed on 655d2fc. The latest frontend passed 79 script checks and 60 JavaScript suites. The latest package passed isolated installation, upgrade, repair, launch, removal, data retention and rollback. The full 181 were not repeated on 655d2fc.

- **Convert** includes [video and animated GIF cropping](docs/media-crop.md) with Free frame, Format board and Precision. Generated MP4 and GIF exports passed Windows interface and file checks.
- **Screen recorder** includes [desktop replay](docs/instant-replay.md) with Quick save, Timeline and Performance. Replay starts off. It records a silent primary display and stops on detected games. Generated frames passed through the real encoder and the Windows UI. No live screen recording.
- **Instagram** recovery is in Downloads. The reported post was unavailable while signed out. Windows UI tests simulated a playable response, a user-confirmed queue and expired-link recovery. No live download verified.

See [current limits](REMAINING_TASKS.md), [test evidence](BENCHMARK_RESULTS.md) and [review](PEER_REVIEW.md). Keep the unsigned internal package out of the release channel.

## Earlier checkpoint at 177 suites

The desktop code at d970374 passed all 177 distinct registered Python suites including update rejection. After the separate browser filter was corrected at 41bf332, 77 scripts and 59 JavaScript suites passed. No new release number is assigned.

- **Downloads** now offers an explicit recovery path for Instagram lookup refusals when appropriate. [Instructions and limits](docs/instagram.md). The reported link remained unavailable signed out. A simulated provider and queue passed in the Windows interface. No Instagram media was downloaded.
- **Write** accepts short local recordings with the installed Windows English recognizer. [Guide](docs/write.md). The browser writing add-on is separate.
- **Toolbox** has 256 entries and a separate [visual PDF comparison](docs/pdf-compare.md). Two real Windows file selections passed. The comparator does not certify that documents are identical.
- **Phone** supports three [presentation layouts](docs/presentation.md). The permission and revocation tests passed with a simulated show. Physical testing is open.
- **Browser** has an optional, initially disabled [ad filter](browser/lanes-filter/README.md). Tested on local sites in disposable Edge and Chrome profiles. Its 21-domain list has limited coverage.
- **Performance** at the earlier 8135a2e checkpoint met the private memory goal at 131.66 MB after ten minutes. Resident use was 185.93 MB. Reopen took 0.51 seconds. Recheck the final build with sustained playback. [Measurement details](BENCHMARK_RESULTS.md).
- **Installation** passed disposable install, update, repair, uninstall and two rollback scenarios. A signed self-update from the published build remains open. [Outstanding checks](REMAINING_TASKS.md).

## Earlier checkpoint at 172 suites

13f605a passed 172 distinct Python suites including disposable-key rejection checks. The last two refinements through eb529fc were checked with the affected Python tests, full frontend suite, real Windows controls and a rebuilt QA package. The entire Python sweep was on 13f605a. Run it again on a frozen release candidate.

[Downloads](docs/instagram.md) now handles unavailable Instagram posts with an explicit site choice, a fresh lookup for expired links and privacy checks for exported MP4 tags. A signed-out session could not view the supplied link. Test media and site responses were synthetic. No authenticated download was performed.

[File handling](docs/local-files.md) now supports exact center crops for batches of still pictures. Independent paused jobs survived another copy. A fresh process resumed after forced interruption. Daily database snapshots withstand the tested interruption and substitution cases. Physical drive removal and Windows login testing are still pending.

## Previous checkpoint

On 457b749 all 171 distinct Python suites passed in one uninterrupted run. The 75 frontend syntax checks and 53 frontend suites passed. Both packaged Python runtimes passed PDF worker, destination and save-bridge tests after capturing test output. The real Windows Save As test used an automated temporary filename. Chrome and Edge both passed the Write action and restricted-page tests in disposable profiles. The installed Windows en-US engine recognized all three synthetic phrases and returned no text for silence. Cancellation and abrupt parent exit stopped the test worker. Both packaged Python runtimes passed the offline speech checks. Real microphone input remains untested.

Independent review confirmed the PDF revocation and temporary file cleanup fixes. An isolated installation passed install, same-version refresh, repair and uninstall. A follow-up packaged migration from signed 2.2.0 to a disposable 2.2.1 test build passed with two rollback scenarios. A real signed self-update remains pending.

All 18 valid Home samples across Sidebar, Dock and Compact stayed below 5% of one core. A hidden sample was rejected. In the full ten-minute test before the focus fix, private memory reached 130.61 MB and resident memory was 186.98 MB after release. The window reopened in 1.02 seconds. See [measurements](BENCHMARK_RESULTS.md) and [open work](REMAINING_TASKS.md).

The [Instagram recovery flow](docs/instagram.md) passed controlled tests. The supplied post was unavailable to signed-out Edge. No real file from it was downloaded.

## Lanes Write

Open **Toolbox → Write** in this development build. [The editor guide](docs/write.md) covers typed text, pasted drafts, short Windows dictation, correction explanations, optional tone suggestions and the browser extension. The layouts are Inline, Review panel (default) and Compare. The local rules can miss errors or make unwanted suggestions.

The Codex workspace under outputs/Lanes-next contains Lanes-Write-Preview.zip, an unpacked Lanes-Write folder and Write-in-Edge.png. The add-on checks typed, pasted or explicitly selected ordinary page text. It has no microphone or always-on reader. A later Edge test invoked the native extension action against a real local page. Automated Chrome and Edge action checks passed. Manual toolbar use and live microphone accuracy remain open. The Edge smoke used isolated temporary profiles. Temporary directories remain because cleanup was blocked. The normal browser profile was unchanged.

## Other changes

- Delayed startup has three layouts with Timeline as the default. Delays are opt-in. See [startup behavior](docs/startup-delay.md). A real Windows sign-in trial is outstanding.
- Toolbox gained 11 utilities covering CSV charts, timesheet summaries and imports, JSON Schema, YAML and XML exports, exact text masking, JPEG metadata, PDF booklets, purchase orders and WAV waveforms. Its 251 registered tools exclude the separate Write entry.
- Image conversion preserves Pillow safeguards, checks the size before Windows bitmap allocation and bounds icon padding.
- Mouse recovery verifies device identity and both DPI axes. NVIDIA fan and Legion controls have stronger readback and rollback checks. Physical verification remains open.
- Home samples processes more efficiently, skips repeated redraws and stops the hidden heartbeat. Windows workflows now propagate earlier failures. Hosted CI for the local changes remains untested.

## Release decision

The ten-minute tray run at a36103f measured 131.01 MB private, 187.55 MB resident and a 2.67-second reopen. The Home maximum was **6.451% of one logical core**, above the 5% target. Those measurements predate Write. The QA-only build at 83768b1 passed its startup probe and ZIP integrity check. It retains the old version number and must not be distributed. A new version requires fresh performance and installation checks, signing authorization and approval before publishing.

See [remaining tasks](REMAINING_TASKS.md), [master register](MASTER_TASK_REGISTER.md), [coverage](docs/next-coverage.md), [execution plan](EXECUTION_PLAN.md), [progress](PROGRESS.md), [independent review](PEER_REVIEW.md), [benchmarks](BENCHMARK_RESULTS.md) and [decision log](DECISION_LOG.md).

## Earlier test results

At 83768b1 all **164 Python suites**, **73 JS syntax checks** and **50 JavaScript suites** passed. The real desktop editor exercise then passed with the isolated test harness in 5878a5e. The shipped application source was unchanged between those commits. The two fixtures for live browser selection and microphone capture were simulations. Test totals do not resolve the release gates above.

## Toolbox additions

Read the [local file guide](docs/local-files.md) for layout controls, supported inputs and the custom batch size menu.

Open **Toolbox → Compare images** for Split, Side by side (default) or Overlay. PNG, JPEG and WebP support is limited to 24 MiB and 16 megapixels per image. The two images fit independently when sizes differ.

Open **Toolbox → Fill and mark a PDF** for On the page, Side panel (default) or Steps. Supported unsigned PDFs can have simple text fields, checkboxes and choices. The typed mark is visual only. Edits use printable ASCII. The input and result must each fit 8 MiB. The native Windows Save As flow requires a fresh filename on a local drive. Both empty and populated destinations were preserved. A real Save As dialog with an automated temporary choice produced a PDF with the requested field and mark confirmed by rereading the saved file.

## Instagram

The supplied post returned **Post isn't available** to an isolated, signed-out Edge session. The revised [Downloads flow](docs/instagram.md) offers **Open Instagram** when the site withholds a public link and the user can choose to open it. The live lookup returned the new action. The real Windows controls were checked with synthetic post and queue responses. No authenticated media download was verified.

## Delayed startup follow-up

Fixed stale sign-in shortcut acceptance and a process-list failure that prevented eligible programs from opening on this laptop. The 30-second timer launched one marker at 30.09 seconds. Rule removal, executable replacement and stop cancelled the other launches. The Windows account's startup settings were unchanged. This change received focused testing after the 169-suite checkpoint.

## Reviewed Write preview

Use Lanes-Write-Reviewed.zip for the latest extension. The earlier archive is stale. Both engines passed 40 common examples. The isolated Edge action and desktop WebView tests passed. Rejected imports and cancelled dictation preserve existing suggestions. The add-on remains optional and was not installed in the normal browser profile.

## Local baseline 8135a2e

174 Python suites and 57 JavaScript suites passed after a screenshot regression was fixed. Controlled recording transcription, five additional Toolbox utilities and isolated upgrade and rollback tests passed. See BENCHMARK_RESULTS.md for scope. No live Instagram sign-in, live microphone, publisher signing, installed upgrade or public release. Subsequent browser filter, presentation remote and PDF comparison development needs separate verification.


## Local review checkpoint

The latest application changes include Write quote handling through fe11393 and delayed-launch safeguards through 2d356af. The integration tree also includes runner corrections through 55fcb65. Review evidence and failed intermediate checks are retained in [PROGRESS](PROGRESS.md) and [BENCHMARK_RESULTS](BENCHMARK_RESULTS.md). No release or user-profile deployment is part of this checkpoint.


## Acceptance result

55fcb65 passed 184 Python suites without reported skips, 60 JS suites, 80 syntax checks, both package checksum checks and the isolated lifecycle. A second install from the final ZIP passed Home rendering, sleep, release, reopen, tool animations and uninstall. Four tests passed after further timing harness changes in ca0a2d8. The live in-app self-test requiring desktop integrations was not run. This is an unsigned local development checkpoint.

Home used 2.013% of one core. Private memory was 365.77 MB at the 600 s timer and 130.27 MB at 601 s, with 181.01 MB resident at 601 s. The exact 600 s ceiling remains unmet. Reopening took 0.81 s. No live replay or microphone recording, user-profile upgrade, new key, Git push or publication. Read REMAINING_TASKS.md before scheduling a release.


## Latest local verification, superseding the previous timer result

The user approved releasing eligible pages at 9:55. The isolated laptop measured 129.09 MB private and 179.54 MB resident at exactly ten minutes. Home consumed 2.603% of one core and reopened in 1.54 seconds. The optional setting released the page in about 30.1 seconds and was restored within the disposable test profile. The timed run used 4a7c28b, with the same release logic as the final application.

3469f2c passed all 184 strict Python suites, 60 JS suites, ten packaged suites, installation, upgrade, repair, rollback, uninstall and the isolated installed-window probe. Changes include the short stored RAR5 fix and video crop checks for changing HDR and pixel shape. Transport streams require the ffprobe companion. Both Edge and Chrome passed offline checks for the 21 ad rules. Remaining physical, live-service and release boundaries are documented in REMAINING_TASKS.md. No public release, personal installation or signing was performed.

## Latest local verification

The development build still uses the 2.2.0 label. All eight packaged PDF checks, five strict PDF suites and eight harness tests passed. The isolated same-version install, update, repair, command, startup imports, theme across three layouts, draft protection, 30-second option, sleep, reopen and uninstall passed. The earlier ten-minute run was separate. It recorded 130.83 MB private and 182.26 MB resident. Only private memory met 160 MB. There was no personal installation, release signing, GitHub push or publication.

## Current development checkpoint b405dc6

Desktop and browser Write now cover selected correspondence errors and 104 shared spelling pairs. The 1.0.1 extension is local and uninstalled. Both native file pickers passed cancellation and later success using generated files. The bundled Write editor passed explicit review and Undo, including synthetic dictation checks. The isolated installer passed install, same-version update, repair, installed launch and uninstall. The ten-minute source sample with the smaller tray image recorded 122.31 MB private, 173.86 MB resident and 0.83 s reopen. The resident target is still unmet. No working set purge was used.

This is an unsigned local development build. The full trial with the user's real upgrade, live hotkeys, devices and browser integration remains open. See REMAINING_TASKS.md. No release authorization was used.

Local integration passed 184 strict Python suites without skips, 64 JavaScript suites, 80 syntax checks, 8 offline package runner tests, 8 packaged PDF checks and the separate packaged Write scenario. The tests use synthetic data where indicated. Earlier results in this archive belong to separate runs.

## Source update ee5baee

Eight targeted strict suites, 65 JavaScript suites, 80 syntax checks, three real WebView scenarios and 30 extended media checks passed. Archives now recheck the volume set. The browser popup supports 36,000 units with overflow protection. Video cropping refuses unsupported track transformations and requires adjacent ffprobe for MOV and Matroska families. No versioned desktop release, live camera test or extension install was performed. The preceding full desktop suite and installer evidence apply to the earlier build.

## Post-integration verification at 509579b

Development checkpoint 509579b includes the verified archive and upgrade test changes described in PEER_REVIEW. The 186-suite run had one failure, corrected and retested in six focused suites. All 11 packaged checks and the disposable installer lifecycle passed. At 10 minutes the earlier laptop sample recorded 122.31 MB private and 173.86 MB resident. No new signing, public upload or personal installation. See REMAINING_TASKS before release.
