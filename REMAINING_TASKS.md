# Remaining tasks

## January integration 87b21e1

This supersedes the pending 1.0.2 browser toolbar check and archive independent review. Native toolbar tests used disposable profiles. Frame checks depend on decoder metadata. Hardware, physical phones, live game, microphone and service tests remain separate. A new release still needs an authorized version, signing, previous-updater verification, device installation and publication approval.

Outstanding engineering includes automatic resumption of interrupted extraction, virtual audio mixing, vendor-specific device programming, richer grammar and longer recording workflows. These remain distinct from hardware and authorization blockers. Older entries below are historical when superseded by this checkpoint.

Investigate the 15.23 MB resident overage using component allocation measurements before changing the tray policy again. The January private-memory result passed. Keep the release on hold pending a signed candidate, device validation and approval.

## Earlier checkpoints

The released product is 2.2.0. Code in local/next-integration is development work. Use [the evidence matrix](docs/next-coverage.md) to locate implementations and [the register](MASTER_TASK_REGISTER.md) for the original scope.

## Before packaging

|Priority|IDs|Acceptance evidence still needed|
|---|---|---|
|P0|Q1|125% playback passed 9/9. 150% passed 8/9 before 68d2c4e and 9/9 afterward. Keep both runs. The exact 600 s private budget passed at 129.09 MB and again at 129.54 MB on 3709c8f. Repeat on the final signed candidate and other hardware. The 9:55 release run recorded 130.83 MB private and 182.26 MB resident at 600 s. Resident use remains above the target.|
|P0|H1, H2|The laptop reported zero NVML channels. On suitable hardware test fan readback, AC loss, Legion power/curve Undo and interrupted Logitech programming on suitable physical devices. Do not change the user's monitor HDR setting. Keep vendor tools until readback and recovery are demonstrated.|
|P0|D2|Test delayed startup through real sign-in, disable, quit, restart, an updated executable and uninstall in a disposable Windows account. A manually opened Startup shortcut may also start a timer.|
|P0|R2, Q2|Local QA installer lifecycle passed at the same version. Freeze a release candidate, confirm applicable test approval and obtain release signing authorization for that version, exercise the actual bundle and installer, upgrade a clean 2.2.0 profile and repeat repair, shortcut and removal checks. Verify signature rejection and database rollback in that candidate.|
|P0|R1, C1|Ask before installing on the laptop, pushing or publishing a new version. Windows publisher trust remains separate from Lanes ZIP verification. Prior public approval was for 2.2.0. Verify updated Actions on a hosted run. Optional SignPath is pinned and locally preflighted. Confirm the publisher identity, protected tags, hosted policy and signed installer in a dedicated trial before enabling distribution.|

## Engineering backlog

|Area|Remaining work and constraints|
|---|---|
|Device coverage|Cross-brand fan and battery controls, keyboard lighting, motherboard fan curves, headset wireless battery and headset-specific controls need verified vendor interfaces. Desktop GPU fan targets are distinct from motherboard fan curves. Two same-model mice with no readable unit IDs can be indistinguishable on one connection.|
|Audio and display|Virtual mixing, complete spatial audio and mic suppression, deeper AMD and Intel tuning and gameplay replay are incomplete. Do not inject into games or add a kernel driver. Physical protected-game, camera, Bluetooth and headset acceptance is outstanding.|
|Network and privacy|[Optional browser filtering](browser/lanes-filter/README.md) covers 21 selected ad domains locally. Wider site compatibility, actual browsing and add-on distribution are unverified. No system-wide filtering. Verify safe recovery with independent wired and wireless connections. VPN and proxy volunteer availability is external. Do not use volunteer routes for verification without permission.|
|Files and productivity|Review the [historic Toolbox comparison](docs/TOOLBOX-180.md) by feature. The local catalogue has 256 entries, not confirmed directory parity. Remaining examples include complex forms, broader video codec support, meaning-aware document comparison beyond the new word comparison, recordings beyond 30 minutes, natural speech quality and physical PowerPoint remote verification. Archive checks now include independently produced multipart RAR4 and RAR5 fixtures. Verify other Windows reader versions and any additional decoder licences before expanding support.|
|Backups, storage and cleanup|Synthetic fixed-disk process loss and folder replacement passed. Physical removal during transfer and reattachment still need disposable removable media. Use test apps for Windows service, task and startup removal. Recovery Centre restores a limited set of settings, not an entire computer.|
|Automation and AI|Run multi-device preference changes and rollbacks under workload. Test real installed providers with consent before any model download or API use. Keep activity tracking opt-in.|
|Release communications|Refresh the contributor preview before release if the 8135a2e interface changes. It uses simulated PC data. No network posting or paid services authorized here. No private keys in source or logs.|

## Boundaries

The user excluded the player, upscaler and unrelated Odysseus work. Standalone antivirus, credential management, browser replacement, a general driver updater and raw deleted-file recovery remain outside the agreed scope. Do not delete history, disable Windows protections or change live firmware as part of routine tests.

## Write preview

- Verify an opted-in real microphone with silence, interruptions and multiple accents. Test installed speech packs individually. No live microphone was opened during this batch.
- Manual toolbar use in an interactive session remains open. Disposable Chrome and Edge tests exercised the native extension action on a local page, sensitive fields and restricted browser pages. The add-on remains an unpacked preview.
- The review engine offers targeted suggestions, not comprehensive proofreading. Broader grammar, dialect and context-aware rewrites, natural recorded speech accuracy and pronunciation coaching remain unverified or unavailable. The editor does not rewrite text directly in external apps.
- All six approved layouts are integrated. The actual Windows Save As dialog passed with an automated temporary destination. Existing files and unsupported locations are intentionally refused. Advanced, signed and encrypted PDFs remain outside the supported subset.

## Instagram

Signed-out Edge reported the supplied post unavailable. End-to-end download of that post is unverified. Checking whether it is available to a specific account requires its owner to sign in voluntarily. Only authorized, complete video files attributed to the chosen post are supported. Photo-only posts, protected content, segmented streams and ambiguous candidates may not be available. Retry and carousel work has synthetic coverage. Expiry and permalink metadata still need an authorized real-world post.

## Upgrade evidence

The packaged migration and two injected rollbacks passed with a test-only version bump. R2 still requires a real signed release candidate downloaded through the old updater.

D2 still needs a real disposable account login. The timer test uses a real Windows shortcut and synthetic startup rows. Opening the correct startup shortcut manually can still trigger its normal behavior.

Write now has 40 shared acceptance examples. These targeted tests do not establish general English accuracy. Live microphone accuracy and manual toolbar interaction remain outstanding.

## Combined release boundary

Real Office and phone acceptance remains open. Use [the pairing and revocation checklist](docs/presentation.md) on a test deck only. Verify ordinary page compatibility before distributing [the optional ad filter](browser/lanes-filter/README.md). Four native PDF selections passed, while cancellation used a simulated return. Review the visual limitations [here](docs/pdf-compare.md). The unsigned package still carries the 2.2.0 label for QA. Do not distribute it as 2.2.0 or confuse it with the public release.

The Windows reader now accepts the generated nine-byte two-volume stored RAR5 fixture. Compatibility handling covers one verified stored file in two or more small volumes and leaves the input files untouched. Independent compressed and solid volumes now have separate coverage. Compressed archives with unusually short tails remain unproven.

## Media release limits

[Desktop replay](docs/instant-replay.md) needs explicit live acceptance on representative displays and a separate test environment for game detection. Only generated input has been used. This implementation does not record games, audio, a specific window or a second display. The 120-second buffer passed synthetic tests. Real screen capture and audio remain untested. Game capture would require revisiting the existing stop-on-game rule. [Video and GIF cropping](docs/media-crop.md) requires local FFmpeg, excludes HDR, non-square pixels and changing dimensions. Verify wider codec and rotation compatibility. Do not record personal screens for unattended testing.


## Review follow-ups

The 120-second selectable replay passed a generated three-minute source. Real gameplay and live full-resolution tests are still open. A temporary installed WebView smoke does not exercise live hotkey ownership or prove the full 128 mandatory window checks. The English rules remain heuristic. Verify real profile sign-in and disabled startup entries with an isolated Windows account. A review build needs its own release and installation approvals.


The prior 600 s release timer missed the exact deadline. The user approved a 595 s timer on eligible pages, implemented in 4a7c28b. Keep the private-memory gate fixed at 600 s and keep all active-work protections. Resident memory after release remained above 160 MB. The packaged smoke is a short functional trial. Do not replace the timed measurement with that trial.


## Latest tray and media status

The 595 s timer passed at exactly 600 s under the isolated laptop harness. The underlying ten-minute private-memory miss is resolved in that test. Wider live playback and machine coverage are still open. The newer playback runs used generated silent WAVs in Windows MediaPlayer. Transport stream crops now need ffprobe.exe beside ffmpeg.exe. Test long and variable-rate sources on additional FFmpeg builds. Mixed and untagged content cannot be guaranteed by a finite fixture set.

## Recovery and native retest

Test the real detached watcher under process termination, a same-profile restart and a failed device restore in a disposable interactive environment. Verify sign-in and shortcut registration there. Live hardware changes and changes to the user's working installation remain outside this QA pass. See docs/native-integration-qa.md. The synthetic worker and the installed idle test do not substitute for that evidence.

## Latest follow-up

The 30-minute file limit, broader local suggestions and optional 120-second replay are implemented. Natural speech accuracy remains open. One synthetic recognition missed a word. The 36,000-unit desktop draft may fill before a recording reaches 30 minutes. The browser limit remains 12,000 UTF-16 units. Replay still needs real gameplay and high-resolution tests with explicit consent. Browser packaging was verified from the clean checkout. No extension was installed in a personal browser. The native hotkey, device, sign-in and release gates above still apply.

## Latest Windows verification boundary

Synthetic replay now covers 720p15, 720p30 and 1080p30 at the full two-minute duration. Actual capture cost and gameplay remain unverified. Startup lifecycle coverage uses marker programs and temporary shortcuts. Real sign-in, update and removal in a disposable account remain open. Two-process recovery covered both orders of lock acquisition with simulated hardware. The full installed-window evidence still needs an isolated interactive Windows session. No authority to release beyond 2.2.0 was assumed.

## Document QA follow-up

The packaged app and installed idle session passed on 3709c8f. The full system-wide shortcut scenario remains open. Existing filter users should open its popup once to migrate enabled rules. Verify extreme and custom display scales on other hardware. The PDF workaround was physically tested at the current scale only. The RAR5 short-tail workaround covers one simple stored file with a last volume below 512 bytes. Preceding data above the small snapshot cap uses Windows streaming callbacks when available. No public deployment was attempted.

## Shortcut and installed follow-up

The installed timer and marker exercise uses a simulated sign-in identity. It does not satisfy the real Windows account gate. Shortcut tests cover simulated conflicts, fallback and concurrent shutdown. Verify OS ownership, actual key delivery and clean release in a disposable desktop. The new English contexts and FFmpeg fixtures do not establish unrestricted dialect or format coverage.

## Device safety follow-up

No live firmware or onboard flash was requested during this pass. Last-moment readback narrows the race with other utilities. The device protocol does not provide atomic compare-and-set. Keep hardware acceptance open. Confirm removable-drive interruption with a disposable physical drive. Cloned filesystem IDs can be indistinguishable. An older journal without parent identity needs its exact partial restored or another destination. Verify non-US recognizers on machines where they are installed, plus live microphone consent and cancellation.

## Follow-up after 2f05bce

Check paired input and output role changes on physical Windows devices, including independent communications defaults and endpoint removal during Undo. Keep recovery data and mute if a safe result cannot be verified. The 20 private queue trials do not exercise actual global shortcut registration. Complete that test in an interactive guest. The package and its 2.2.0 label are for local testing only.

## Archive and recovery acceptance limits

The new short-tail adapter is restricted to simple stored RAR5 files and depends on Windows archive_read_open2. Compressed and solid fixtures passed on this reader through the regular path. Further Windows versions, compressed short tails and unusual archive flags still need coverage. No UnRAR code, upstream archive binaries or decoded executables are included. Shell policy prevented cleanup of test inputs outside the repository. The local folders are work/upstreamRar-966197bf and two temporary directories named lanes-independent-3jfovfg_ and lanes-independent-q_qyda7g. Recovery tests used disposable local storage. Actual removal and reattachment of physical media, real overnight suspension and full native user-session acceptance remain open.

## N4 browser filter

Chrome's temporary extension loader could not prove persistence through browser restart or extension reload. Verify with an approved persistent installation. Test live websites and browser management policies before distribution. Filtering is deliberately limited to third-party requests to the listed hosts. Recovery of damaged settings may require disabling the add-on in Extensions while restoring browser storage. No personal extension installation or publication was performed.

## PDF follow-up aaafde6

The new detail view compares extracted characters, including accents and selected unspaced scripts. It does not infer semantic equivalence, match moved pages or OCR scans. Multiword substitutions can remain grouped. Verify the changed WebView again in the final packaged candidate. Chrome filtering persistence still requires approval for a normal disposable-profile installation.

## Form and package limitations

Support now extends to single-select lists with separate labels and export values. Multi-select lists were added later. Editable dropdown text and password fields remain unsupported. See the latest limits below for radio groups and multiline fields. The QA bundle passed desktop comparison and form checks and the isolated lifecycle. Repeat on the final versioned package, including the full regression suite, actual upgrade and independent native hotkey trial.

## Latest form limits

Single-page radio groups require 2 to 100 separate widgets, distinct readable state names, consistent normal appearances and no custom export list. Cross-page groups and linked choices are unsupported. Verify saved artwork visually. Multiline fields use printable ASCII and up to 512 characters including line breaks. Editable combo boxes, rich text and non-ASCII form editing remain outside this implementation. Repeat release tests with the authorized final build and physical acceptance environment.

## Current PDF acceptance hold

Retest 4b5fe64 or newer under ordinary load with the diagnostic single-choice pixel check and both packaged viewers. Capture dimensions, ink bounds and pixel and appearance hashes on mismatch. Investigate before release. Verify final installation, upgrade, repair and removal, plus the complete suite on the release candidate. Keep the experimental renderer separate until cold startup and process shutdown are reliable. Current multi-selection support requires unique options and space for all selected rows. Editable combos and rich text remain open.

## PDF retest outcome

The retest requested above passed with both viewers and all six real Windows file picks plus Save As. The original unexplained pixel mismatch could not be reproduced. The new synthetic failure path retains PNGs. Recheck on a frozen candidate, including real version upgrade, native cancellation and all suites. The current disposable lifecycle was same-version. Hardware and other release gates above remain.

## Superseding verification at b405dc6

The Open and Save As cancellation gap above has been tested in the local package. The installer lifecycle also passed in an isolated profile with the same version label. Verify a real release upgrade in the approved environment when a candidate is authorized. The 600-second check reached 122.31 MB private and 173.86 MB resident, leaving 13.86 MB above the resident target. Recheck with the release binaries and measure actual startup and reopen effects before any further memory policy.

The Write 1.0.1 archive was tested locally with Node. It needs a live browser trial before release. Dictation UI testing used synthetic input. External browser installation, signed distribution and physical acceptance still require their own evidence.

## Latest scope after 55d706d

The 12,000-unit browser limit mentioned in earlier notes has been replaced by 36,000 units in Write 1.0.2. Native Chrome and Edge toolbar tests of this build are outstanding. Verify camera files with frame-level orientation changes. Confirm cleanup and recovery of interrupted archive staging using disposable paths with strong ownership checks. Rebuild desktop binaries and repeat the full candidate gates before release. Other live and approval gates remain.

## Post-integration verification at 509579b

Recheck the final archive reserve and long path changes independently. Directory rename is separate from content verification. Hard termination may leave staged files without a durable journal. Run the complete suite together on the release candidate. The signed previous-updater test needs a newer authorized build. Resident memory at ten minutes still exceeds the 160 MB target by 13.86 MB.
