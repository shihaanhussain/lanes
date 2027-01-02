# Lanes coverage at 6903cbc

This is a source review of the local integration branch against [the task register](../MASTER_TASK_REGISTER.md) and the separate 1.69 handoff. Paths below start at the repository root. A test reference identifies a fixture to inspect or run. This review ran no application, device, network or installation tests. [The benchmark record](../BENCHMARK_RESULTS.md) now includes subsequent development results.

**Implementation gaps found in this snapshot** include ad blocking, instant replay, delayed startup, virtual audio routing and transcription. T1 already has implementations and worker tests. Hardware, installed builds and external providers need separate evidence even when a control exists.

## Changes after this snapshot

Local integration added the [delayed-startup adapter](startup-delay.md), optional layouts and settings. The desktop workflow used an isolated WebView with fake apps. A real interactive sign-in was not tested. Selected-phrase masking, JPEG metadata indicators and same-day timesheet summaries increased the local catalogue to 246. Read the [review record](../PEER_REVIEW.md) for corrective work on firmware, fan control, Logitech restoration and CPU measurement. The snapshot below records what was present at 6903cbc.

The post-2.2.0 branch also includes [local writing and dictation](write.md), [media cropping](media-crop.md), [replay](instant-replay.md), [browser filtering](../browser/lanes-filter/README.md) and [installed checks](native-integration-qa.md). The installed scheduler was tested with temporary programs, a real timer and simulated sign-in. Use the [remaining work](../REMAINING_TASKS.md) for the current release gates.

## Handoff reconciliation

| Request | Evidence in this tree | Remaining work |
| --- | --- | --- |
| Q1 · Idle Home and hidden window | `web/look.js` rests Road lights after ten seconds. `tray_page.py` sets WebView2 visibility, attempts suspension after three seconds and normally releases the page after 9 minutes 55 seconds. Early release is optional at 30 seconds. Pending replies keep it awake. Drafts, dialogs and busy work can delay release. `tests/rest_test.py` checks main-window access and wake behavior. `tests/page_walk.mjs` includes `roadTest`. | The historical failing walk on 1.69 is unconfirmed here. Recheck wake, drafts, transfers, pending replies and Quit on the integrated build. |
| Q1 · Process budgets | The recorded 2.2.0 Home intervals used 3.192%, 2.256% and 2.637% of one logical core. Tray private memory was 128.54 MB and resident memory was 184.41 MB. `tests/idle_metrics.py` tracks CPU by PID and creation time and ignores negative deltas. | Repeat three settled 45-second intervals below 5% and measure the tree after ten minutes below 160 MB **private**. Polling can miss short-lived children. `tests/idle_laptop.py` substitutes several services, so also check the whole app on the target laptop. |
| S1 · One change owner | `change.py` implements trial, readback, Keep, timed rollback, undo and recovery. `native_tray.py` uses `Change` for refresh rate. See `tests/change_test.py`. | Refresh rate demonstrates the pattern. Other settings still have separate journals, including mode changes in `tweaks.py`. Review ownership and interrupted restore for each changed setting. |
| S1 · Database and history | `store.py` sets SQLite `user_version`. `build/install_runtime.py` calls `db_safety.before_upgrade`. History defaults to Keep all, with optional limits of 100, 500 or 1,000. Setting a limit that immediately trims takes a backup first. See `tests/db_safety_test.py`. | Keep existing history intact. Check migration, failed backup, recovery and optional limits on disposable profiles. Performance Timeline has a separate capacity. |
| S1 / D2 · Elevated operations | `tweaks.py` places priority state, logs and cleaner jobs under the Program Files helper's state directory. `cleaner.py` claims the named job. `service_cleanup.py` checks eligibility again and requests elevation after backing up the service key. See `tests/native_cleanup_test.py`. | Verify the installed helper's permissions, denial, stale jobs and manual recovery in a disposable Windows account. A registry export alone cannot establish successful restoration. |
| S1 / A1 · Playback ownership and mic detach | `audio_dsp.py` delegates playback to `mode_eq.save_default`. `mode_eq.py` owns the playback include and rejects unfamiliar bytes. Explicit Equalizer APO changes can request elevation. `web/index.html` and `web/controls_v2.js` expose Detach mic include. See `tests/audio_dsp_test.py`. | Automatic mode writes require a writable directory. Custom installation paths can need manual setup. Verify backup, attach, switching, detach and audible results on real endpoints. |
| S1 / D1 · Download addresses and Windows marks | `fetch.py` checks resolved addresses and socket connections in direct workers, restricts proxy workers to their relay and attempts to write `Zone.Identifier` before renaming completed downloads, including media. See `tests/download_guard_test.py`. | Marking is best effort on write failure. Check the final stream on supported volumes and verify interrupted, redirected, proxied and resumed downloads separately. |
| H2 / H4 · Second game and work triggers | `lanes.py` uses `game_mode` and `current_game`. `tests/game_handoff_test.py` covers FPS switch, the second game's mouse rule and a work trigger. | Exercise overlapping sessions, exit and failed restore with stand-ins. Keep protected games and services untouched. |
| R1 / R2 · Authenticated updates and bundle | `updater.py` checks the digest and detached signature before replacing the download, then rechecks the file before use. `update_signature.py` contains the verifier. `build/release_assets.py` checks Setup, ZIP, both checksums, ZIP signature and the embedded ZIP. `.github/workflows/build-and-sign.yml` retains the ZIP and checksums. | Sign the ZIP separately on the release machine. Publication through `build/release.py` requires Windows publisher trust and [private native trial evidence](native-integration-qa.md#evidence-for-a-future-approved-release) for the final Setup and ZIP. Confirm the tag and all five artifacts independently before release. |
| R2 / Q2 · Lifecycle and review | `tests/signed_update_test.py`, `tests/upgrade_recovery_test.py` and `tests/bundle_trial.py` address different failure and packaging paths. The 2.2.0 walk recorded 1,255 unavailable actions, 41 blocked and 10 ambiguous. | Review the integrated diff and rerun isolated suites. A future authorized package needs clean install, upgrade, repair, shortcuts, launch, altered-update refusal, backup, forced interruption, rollback and uninstall checks. |

## Ten product groups in M1

The [2.1](../build/notes-2.1.0.md) and [2.2](../build/notes-2.2.0.md) notes describe overlapping features. Each row identifies what can be inferred from the current source and a limit to retain in acceptance checks.

| Group | Source and behavior | Limit or evidence needed |
| --- | --- | --- |
| Automation | `rules210.py` matches app names. `studio220.py` supports app, device and schedule triggers with conditions. `profiles220.py` edits mode preferences. | Manually armed modes take priority. The engine can miss brief transitions or a scheduled minute. Verify failed reads, restart and undo. |
| Recovery | `recovery210.py` lists interruptions. `recovery220.py` validates local snapshots and previews selected appearance, conversion and RAM reserve changes. | Confirmation expires after five minutes. Session and folder recovery have separate flows. Check stale previews and failed safety copies. |
| App Replacement Advisor · H3 | `replace210.py` provides catalogue matches. `replace220.py` adds opt-in hardware probes and a local recovery checklist. | Inventory and readback support a trial only. See the four product limits below. |
| Workspaces | `workspace210.py` and `workspace220.py` support confirmed launch of up to eight local apps and eight folders with optional layout, mode and device requirements. | Backup restore clears pick approvals. Verify changed files, slow Explorer windows and partial launch recovery. |
| Health | `health210.py` and `health220.py` sample CPU, RAM, disk capacity and startup context. `alerts220.py` collects review items on request. | Optional visible-panel repeats stop when hidden. A short sample can miss spikes. Disk capacity alone says little about hardware health. |
| Timeline | `timeline210.py` relates local events to slower boots and FPS. `timeline220.py` offers opt-in samples at most once per minute. | Timing cannot establish cause. Recording pauses at 10,080 samples. Check sensor gaps, consent and restore. |
| Game Intelligence | `game210.py` compares recorded sessions. Each side needs five measured minutes for percentage comparisons. | Multiple runs cannot supply an aggregate 1% low from stored summaries. Compare equivalent scenes. |
| Meetings | `meeting210.py` reads Windows status and checks the local gateway. `web/feature_meeting.js` offers requested camera, mic and playback checks. | Check refusal, late permission responses, headset changes and stream release on hide. Gateway reachability cannot certify call quality. |
| Privacy | `privacy210.py` reviews saved permissions and up to 64 entries per Run location, then opens Windows Settings. | Effective device policy and per-app grants can differ. Review incomplete inventories separately. |
| Device Centre | `devices210.py` reads inventory, batteries, profiles and firmware. `device_events220.py` exposes headphone, monitor, USB and AC presence to Studio. | Drivers may retain disconnected endpoints or change IDs by port. Verify real disconnect and reconnect across devices. |

## Replacement decisions

[Advisor guidance](220-replace.md) and `tests/replace220_test.py` cover the four probes. Keep original apps, settings, drivers and required services available throughout any trial. The checklist supplies no removal authorization.

| Product | Readable evidence | Unproven workflows |
| --- | --- | --- |
| Logitech G HUB | HID++ active DPI and report rate | Profiles, macros, headset controls, lighting and firmware updates |
| Lenovo Vantage | Charge mode on supported Legion hardware | BIOS, updates, diagnostics and other firmware controls |
| vibranceGUI | Saturation on responding NVIDIA or AMD driver displays | Per-game transitions, restoration and displays outside that driver's list |
| Raw Accel | Running driver service and, where readable, one active curve | Profile import, device rules and custom wrappers. Lanes still requires the driver and service. |

## Other register items and handoff requests

| Request | Source and behavior | Remaining work |
| --- | --- | --- |
| H1 · Thermal and power | `hardware_controls.py` includes supported Legion charging, GPU switching, keyboard light, thermal modes and fan curves plus desktop NVIDIA fan control. `local_tools.py` reads available sensors. | Compare measured RPM and temperatures against vendor readings on desktops and laptops. Check AC and battery, unavailable sensors, limits, reboot and interrupted recovery. A target percentage cannot establish RPM. |
| H2 · Mouse and input | `mousedpi.py`, `polling.py`, `mouse_prog.py` and `mousecurve.py` cover supported DPI, report rate, mapping, known onboard layouts, action macros, LampArray colors and curves. `tests/faceit_guard_test.py` covers guard behavior. | Hardware-specific readback, slot restoration, keyboard coverage, reconnect and per-game recovery remain open. Simulated guards cannot certify compatibility. |
| H4 · GPU, display and replay | `nvidia_caps.py` and `gpu_vendors.py` implement NVIDIA FPS and profile settings. AMD ADL and Intel IGCL status probes report availability. `monitors.py` reads HDR status and manages supported display controls. `recorder.py` starts and stops recordings. | AMD and Intel profile writers need evidence beyond capability flags. Verify brightness, multi-display recovery, telemetry and driver rollback. Live HDR was declined. No rolling replay buffer or save-last-interval action was found. |
| A1 · Audio | `sound_modes.py` handles endpoint selection, mic state and per-app volume. `endpoint_tools.py` accesses available driver controls. `audio_dsp.py` builds EQ, crossfeed and mic filters. `web/studio.js` checks WebView suppression locally. | No virtual audio device or arbitrary per-app output router was found. Verify headset handoff, mic gain, spatial effects, suppression in other apps and recovery after unplugging. |
| N1 · Connectivity | `quick.py` covers Wi-Fi. `endpoint_tools.py` supports Classic Bluetooth reconnect. `system_tools.py` clears DNS cache. `path_check.py` checks paths. `failover.py` offers a temporary metric change for two eligible adapters sharing a private gateway. | Verify pairing, LE battery readings, reconnect and a controlled Ethernet/Wi-Fi outage and rollback. DNS cache clearing leaves server choices unchanged. |
| N1 · VPN, proxy and ad blocking | `vpn_panel.py` and `vpn_retry.py` handle existing Windows profiles. `proxies.py` manages proxy routes. `browser/manifest.json` declares download integration. | Verify scope, bypass behavior, disconnect and recovery on controlled connections. No volunteer traffic. No ad filtering rules, allowlist or blocking control were found. |
| D1 · Sync and transfers | `file_power.py` implements resumable copies, hourly additive one-way folder backup while running and individual file recovery. `backup_schedule.py` schedules database copies. `filedl.py`, `torrents.py` and `phone.py` handle transfers. | Changed files get separate versions. Bidirectional conflict handling and full-tree restore remain outside that flow. Check interrupted media, replacement drives, integrity, phone disconnect and torrent resume. |
| D2 · Cleanup and startup | `disks.py`, `cleaner.py`, `task_cleanup.py` and `service_cleanup.py` cover drive reporting and cleanup. `startup.py` reads Run and Startup folders and toggles StartupApproved entries. | No per-app delayed launch scheduler was found. Verify physical drive reports and protected exclusions, refusal, backups and restoration in a disposable Windows environment. |
| P1 · Productivity | `quick_search.py`, `clipboard_history.py`, `window_layouts.py`, `archive_reader.py`, `image_viewer.py`, `shots.py`, `file_power.py` and `web/productivity.js` cover search, clipboard, layouts, archives, images, OCR, lock reporting and copy-based shortcuts. | Test combined flows across layouts, disappearing displays, unavailable OCR languages, locked files and malformed archives. Clipboard filtering can miss unmarked secrets. Shortcuts are stored locally in plain text. |
| T1 / T2 · Toolbox | `web/kit_tables.js` includes a text CSV chart for 1–200 nonnegative rows and sample-based JSON Schema inference with depth and field limits. `tests/kit_catalog.cjs` and `tests/kit_tables.cjs` exercise them. `toolbox_pdf.py` includes booklet output. | Check integrated worker limits, malformed inputs and UI results. Review inferred required fields. Compare capabilities individually against [the historical inventory](TOOLBOX-180.md). Counts cannot establish parity. |
| M2 · AI | `ai_launch.py` discovers launchers and submits jobs. `lanes.py` selects jobs against resource estimates. `ai_manager.py` probes local providers and estimates GGUF placement. | Verify actual queue order, VRAM pressure, cancellation and provider responses without paid usage. No integrated transcription pipeline was found. |
| U1 · Interface | `web/index.html`, `web/look.js` and `web/styles.js` provide the three layouts, appearance settings and header switch. `tests/performance220.cjs` exercises the early tray release preference. | Recheck Sidebar, Dock and Compact at different scales, typography, schedule overrides, quick controls, tray wake and Quit on the combined build. |
| C1 · Distribution | `docs/INSTALL.md`, `docs/FEATURES.md` and `build/notes-2.2.0.md` provide user guidance. The register reports a local Reddit MP4. | The video was outside this review. Confirm its content, contributor instructions, beta evidence, release notes and Windows trust before distribution. No posting or publishing occurred. |

## Addendum after the original audit

At the previous checkpoint the combined catalogue had 251 unique tools in 12 groups. The additional five entries are Import CSV timesheet and Purchase order in Business, JSON to YAML and JSON to XML in Developer, and WAV waveform in Media. The waveform is a text peak trace for 16-bit mono or stereo PCM WAV, up to 24 MiB, with 8–64 columns. Purchase orders produce plain text and assume no extra shipping or tax. Timesheet import accepts UTF-8 CSV up to 256 KiB with the same same-day restrictions as the pasted summary.

[Convert](local-files.md) accepts batches with 1280, 1920 and 3840 longest-side presets or a custom even limit from 64 through 8192. File checksums and line-by-line pasted text comparison exist separately. Toolbox now compares two local images. Rendered document comparison remains open.

## Write addendum

See [the editor guide](write.md) for W1–W3, regional rules, desktop dictation limits, and the separate extension. The editor entry is outside the catalogue count. Synthetic speech tests do not represent a microphone or an accuracy evaluation. The processor result for a36103f precedes this addition. The final complete source suite is tracked separately from hardware acceptance.

## File handling follow-up

The existing single-picture Toolbox crop takes left, top, width and height. Convert now supports [one-batch center crop](local-files.md) with a separate width and height for still pictures. The same guide covers resume after another job. [Instagram recovery](instagram.md) has explicit lookup after link expiry and permalink attribution for supported carousel entries.

## 256 utilities at 8135a2e

The Toolbox search includes Code 128-B for 1 to 64 printable ASCII characters, Font pairing with six styles and a PNG preview, SRT to WebVTT, WebVTT to SRT and subtitle timing shifts up to 24 hours in either direction. Use plain UTF-8 subtitles up to 2 MiB and 20,000 cues. Styled tracks are outside this subset. The cap applies to converted data as well. Separately, [Write](write.md) now accepts short recordings through its native file picker.

## Three additional tools

- [Lanes Ad Filter](../browser/lanes-filter/README.md) is a separate optional Chromium extension, off by default. It uses browser request rules for 21 selected domains. A Toolbar popup, B Site panel and C Dashboard are views inside its popup.
- [Compare PDFs](pdf-compare.md) shows rendered changes. Four Windows selections, three layouts and optional embedded-word changes passed in a disposable session.
- [Present from your phone](presentation.md) limits access to one authorized slide show. The consent, expiry and revocation checks used loopback and simulated Office objects.

## Local media

[Video and GIF cropping](media-crop.md) is a per-file action inside Convert with Free frame by default. [Instant replay](instant-replay.md) is in Screen recorder with Timeline by default. The tests use generated content and explicit input guards. The performance table in BENCHMARK_RESULTS reports synthetic cost only.

The strict runner now includes upgrade_evidence and packaged_pdf. Run tests/packaged_pdf.py with the exact ZIP path, independently recorded SHA-256, --native-dialogs and --include-tools to cover archive extraction, Write and Crop alongside PDFs. Separately exercise the signed upgrade path in docs/native-integration-qa.md.
