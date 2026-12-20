# Lanes 1.32.0 · Private Windows build

**91 of 91 packaged checks and 22 of 22 source suites passed.** The scan exported 22 rows. The isolated upgrade from 1.31.0, forced rollback, shortcut resolution and registry cleanup passed. The test simulated elevated helper removal and delayed file deletion.

## What changed

- **PC → Device controls → GPU for a game or app → NVIDIA frame rate limit**. Choose an executable and check its existing [NVIDIA driver profile](https://docs.nvidia.com/nvapi/group__drsapi.html). Only single-program profiles are accepted. A limit of 20–1,000 FPS, Off or Undo is available when supported. Driver settings persist between modes and can affect matching copies of the program. A second read checks for outside edits. Restart the target app after a change.
- **Quick controls → App volume mixer**. Refresh the playing apps, then adjust an individual session on the default output. Changing volume leaves mute unchanged. The [taskbar visibility control](https://learn.microsoft.com/en-us/windows/win32/shell/abm-setstate) can switch auto-hide on or off. This stays in Windows until reversed.
- **Missing programs → Check tasks I can disable**. Review and disable a qualifying task first. Then **Back up and remove** offers a separate confirmation. Lanes checks the task again, saves and verifies an XML backup, and refuses deletion if anything changed. It only handles eligible non-elevated tasks for the current user with a missing executable. For restoration, inspect the XML and use Import Task in Task Scheduler. Keep the backup before uninstalling. No Windows service is deleted.

## Development priorities and remaining tests

| Priority | Area | Evidence and next requirement |
|---|---|---|
| 1 | Cooling, charging and GPU switching | The RTX 4090 Laptop reports GPU power but no measured fan RPM. Firmware tables require elevated access. The fan viewer is read-only. Custom curve writes, charge limits, rapid charge and graphics switching remain open. |
| 2 | Mouse, keyboard and onboard memory | Live read confirmed PRO X3 desktop mode, 1,600 DPI, 1,000 Hz and slot 1 enabled out of five. Direct mapping, advanced macros and writing onboard profiles remain open. |
| 3 | Audio processing | Silent-session volume adjustment and restoration passed. Default devices exposed no compatible tone or gain switches. Full system-wide EQ, noise suppression and spatial processing remain open. |
| 4 | GPU optimization | NVIDIA profile reads, staging an 83 FPS cap and discarding it passed on two profiles. Fresh read confirmed no change to the Chrome profile. Persisting a cap, measuring in-game FPS and driver installation still require live tests. |
| 5 | Windows tray | App mixer passed on a real silent audio session. Taskbar state read succeeded. Switching auto-hide was simulated. Some controls still open Windows settings. |
| 6 | Leftover cleanup | Live scan found no eligible tasks. Simulated disabled-task deletion, backup verification and refusal on mismatched XML passed. Service cleanup remains review-only. |
| 7 | Physical tests | See results below. No live Wi-Fi failure, headset, game session or separate Windows environment was available. |

## Physical results

- **Activity recovery**. A separate test process wrote a Code-mode recovery record and changed only a disposable worker's priority. After an abrupt exit, the Lanes watcher restored the original priority, kept the worker alive and cleared the stale state. This tests one real recovery path. A crash during combined display, audio and firmware changes remains unverified.
- **Local AI**. The Lanes queue chose a CPU job first when the GPU memory threshold was unmet. A local test harness started both jobs in turn using Windows ML and a digest-verified [ONNX Model Zoo MNIST classifier](https://github.com/onnx/models/blob/main/validated/vision/classification/mnist/README.md). CPU completed 1,133 classifications in 60.05 seconds. DirectX high-performance completed 1,065 in 60.03 seconds. Both used one repeated synthetic digit and a 50 ms pause between calls. These counts show sustained execution, not comparative performance or LLM compatibility. No cloud model calls were made.
- **Network and Bluetooth**. Ethernet was active, Wi-Fi off and no redundant route available. Lanes correctly withheld failover. Bluetooth was on with no paired devices or Classic playback endpoints. No connection or pairing was changed.
- **Anti-cheat**. Vanguard's driver was running. Three live Riot or Vanguard processes were recognized as protected. No game was launched and no protection was disabled. Compatibility during a match remains untested.
- **Installation**. Setup is private and unsigned. Keep Windows protections enabled. Choose Check this PC before installing. The existing installation stayed untouched.


Setup SHA-256 is DC2D0E133DD127DD8327207385FA0A212C102DD8BFAF0FA15A4B23E4EFC13E2A.
