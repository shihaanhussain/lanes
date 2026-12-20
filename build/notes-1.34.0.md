# Lanes 1.34.0 · Private Windows build

## Results on this PC

| Area | Verified | Remaining |
|---|---|---|
| Legion cooling | Elevated read found 20 tables. 15 had distinct increasing temperature points. Five had repeated 127 values and were excluded. The fan boost capability reported zero. | No supported boost switch or live RPM on this unit. Fan tables stay read-only. |
| Thermal presets | Started Balanced. A read of Quiet triggered the restore path. The final read confirmed Balanced. Both writes returned a negative acknowledgement. | The updated logic uses independent readback. It passed a simulated replay of that response. It has not been retested with another physical write. |
| Battery and graphics | Charge and iGPU status codes are readable in the administrator panel. | No verified charge-limit, rapid-charge or graphics switching commands. No changes made. |
| Mouse and keyboard | PRO X3 slot 1 produced a 255-byte snapshot with valid checksum and matching repeat reads. Desktop mode, 1,600 DPI and 1,000 Hz remained unchanged. Windows registered and released F13 through F24. | Direct remapping, custom device macros, memory writing and physical side-button activation. |
| Audio | Windows exposed microphone and speaker mute states. Simulated mute actions passed. | No endpoint effects exposed and no default Equalizer APO installation. System EQ, noise suppression and spatial processing remain unverified or unavailable. |
| GPU and monitoring | RTX 4090 Laptop detected. Elevated CPU and GPU temperature reads returned 78 °C and 60 °C at the time of the check. | In-game testing, broader GPU controls and desktop fan control. |
| Connectivity and tray | Bluetooth on, no paired endpoints returned. Wi-Fi off, no repair offered. | Live pairing, reconnection and route recovery. Some controls still open Settings. |
| Cleanup and protection | Three running Riot or Vanguard processes recognized as protected. | No live game session or service deletion. |
| Installation | Isolated upgrade from 1.33.0, shortcut resolution, forced rollback and registry cleanup passed. | Elevated helper removal and delayed deletion were simulated. No clean PC test. The installer remains unsigned. |

## Using the changes

- In **Mouse → Logitech onboard profiles**, read profiles, choose an enabled slot and select **Back up slot**. Compare with the latest backup checks the slot without switching. The binary file is a private copy of that slot only. Lanes cannot write it back.
- In **Settings → Custom shortcuts**, assign up to six built-in actions. Microphone and speaker mute actions require a separate shortcut from mode changes. Side triggers work inside Lanes. Global keys require a device that sends the corresponding key.
- In **Legion controls**, check the current preset before changing it. An independent read now checks the result even if the firmware setter returns false. If verification fails, refresh and check the actual mode.

## Test scope

93 of 93 packaged checks and all 24 source suites passed. A disposable worker survived its controller's forced exit. The watcher restored priority, cleared stale state and returned a temporary EQ file to neutral. No real audio processor was involved. The existing installation was left untouched. Keep Windows protections enabled.

