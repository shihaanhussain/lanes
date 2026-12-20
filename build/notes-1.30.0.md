# Lanes 1.30.0 · Private Windows build

The scope of this review is the current PC and local development. Signing, publication and cross-brand testing are excluded. A test marked simulated exercised the software using substitute readings.

## Setup and new controls

Keep the filename **Lanes-Setup-1.30.0.exe**. Choose **Check this PC** to scan before installation. If Windows blocks this unsigned file, keep the protections enabled. No installed app was replaced during development.

- **PC → Device controls → Cooling, processor, screen and sleep settings**. Choose a mode, review Quiet, Balanced or Responsive, then save. The presets edit cooling, boost and energy preference together. Clearing a field keeps the plan's value. Baseline stays unchanged. Lanes records prior values and checks each change before restoring it at mode exit. The active hardware decides whether to honor [Windows cooling policy](https://learn.microsoft.com/en-us/windows-hardware/drivers/kernel/passive-and-active-cooling-modes), [processor boost](https://learn.microsoft.com/en-us/windows-hardware/customize/power-settings/options-for-perf-state-engine-perfboostmode) and [energy preference](https://learn.microsoft.com/en-us/windows-hardware/customize/power-settings/options-for-perf-state-engine-perfenergypreference).
- **PC → Read PC sensors**. Fan targets and measured speeds have separate labels. The [NVIDIA fan speed interface](https://docs.nvidia.com/deploy/nvml-api/620/api/structnvmlFanSpeedInfo__v1__t.html) returned no accessible fans here. A missing result is distinct from a reported speed of zero.
- **Privacy review → Recent camera, microphone and location use**. Read seven days of local Windows records on request. Hide results or collapse the panel to clear the displayed list. Lanes does not retain this history. A missing end time does not confirm live capture.
- **Queue → AI session → llama.cpp**. Choose a local GGUF model and leave placement at the runner default or select CPU only, a GPU memory margin or a layer limit. Context size is optional. The margin is a target per GPU. The separate queue limit checks free memory at launch. These options need a [compatible llama-cli](https://github.com/ggml-org/llama.cpp/blob/master/tools/cli/README.md).

## Updated feature table

| Area | Implemented or tested | Still open on this setup |
|---|---|---|
| Hardware detection | PC scan, DxDiag, components, displays, peripherals, adapters and capability checks | No further local scan issue identified |
| PC and laptop | Per-mode power, cooling, boost, battery saver, reminders, Lenovo thermal and keyboard panel | Fan curves, charge caps, rapid charging and GPU switching. Elevated firmware controls remain unverified |
| Mouse and keyboard | PRO X3 slot 1 live round trip from 1,600 to 800 and back to 1,600 DPI at 1,000 Hz. Activity rules, shortcut actions and Windows settings | Direct button assignments, advanced macros and profile programming |
| GPU | Per-adapter readings, Windows graphics preferences, game rules and driver workflow | Live driver update, recovery and vendor-specific tuning |
| Monitoring | FPS, frame times, temperature, performance window, optional board and NVIDIA fan readings | Physical fan readings unavailable here |
| Network | Wi-Fi, diagnostics, bandwidth controls and guarded failover | Live failure and recovery with a redundant gateway |
| Audio | Device switching, app volume, mic checks, hardware tone controls when available, preview and EQ export | System-wide processing and live confirmation of hardware effects |
| Bluetooth | Pair, remove, LE and Classic audio reconnect logic | Real headset, reconnect and removal test |
| Windows tray | Sound, display, radio, playback, power and device controls | Some actions still open Windows settings. Live device transitions remain unverified |
| Cleanup and privacy | Protected cleanup, startup and limited task disabling, permission and access review | Orphan services and tasks are not automatically deleted |
| AI integration | Five launcher queues checked previously, per-GPU memory checks and GGUF resource options | Real model inference and sustained workload measurements |
| Activity modes | Presets, custom modes, per-game rules and restore logic | Full crash recovery with physical hardware under load |
| Installer | Setup and isolated upgrade, rollback and removal tests | Clean installation and full uninstall on a separate Windows environment |
| Anti-cheat | Process exclusions and safeguards | Live protected-game compatibility |

## Test boundaries

The native power test wrote and read back three AC and three battery policy values on a disposable, inactive plan, restored them and removed the clone. It did not switch the active power plan or measure actual fan response. Tests for missing fan data, three fan channels, manual power overrides, privacy filtering and GGUF argument generation used simulated inputs. The live PRO X3 test used the profile selector in 1.29.1. It did not rewrite onboard profiles. No paid service was used.
