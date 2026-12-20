# Lanes 1.36.0 · Private build and 2.0 readiness

## Where to find Wi-Fi and Bluetooth

Open Overview. The new Wi-Fi and Bluetooth buttons sit above Mode. Each opens Quick controls with the corresponding section highlighted. Opening the section leaves radio power unchanged. The status updates on focus and every 15 seconds while Overview is visible. Radio on means the adapter is enabled. Use the panel to see saved Wi-Fi profiles or paired devices. The original Quick controls button remains available.

## Evidence for the next release

| Work | Current evidence | Still needed |
|---|---|---|
| Firmware | Balanced was restored in the previous Legion test. The fan designer previews a curve and exports CSV. | A verified way to apply fan curves, charge limits, rapid charge and GPU switching. The separate cooling switch reported no support. |
| Mouse | The physical slot backup and comparison matched. Explorer shortcut registration passed. | Safe device writes, hardware mapping, macros and live side-button checks. |
| Audio | Windows mute status was readable. Channel mixing and EQ configuration passed isolated file tests. | Live system-wide playback, noise suppression and spatial processing. |
| Network | Four TLS connections succeeded over Ethernet and four over Wi-Fi. Windows preferred Ethernet. Lanes correctly declined repair while both gateways were reachable. | A real failover and recovery test. The healthy-path check did not exercise automatic repair. |
| Devices and games | Radio checks and protected process recognition passed. | Bluetooth reconnection with a paired device and in-game compatibility testing. |
| Other features | Existing per-app GPU settings, cleanup and launcher checks passed their automated tests. | Additional GPU tuning, provider runs, native tray controls and service cleanup. |
| Installer | 1.35.0 was verified running from its installed location. Its Desktop and Start shortcuts pointed to the matching executable. | Clean-machine verification. The current installer is unsigned. Signing and distribution are outside the private release target. |

## Verification

96 of 96 packaged checks and all 25 source suites passed. The two new packaged checks examine dashboard navigation. The isolated 1.35.0 upgrade exercises shortcut resolution, forced rollback, file copies and registry cleanup. Elevated helper removal and delayed deletion are simulated. The running copy has not been replaced.

