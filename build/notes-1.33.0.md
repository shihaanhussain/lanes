# Lanes 1.33.0 · Private Windows build

## New controls

- **Legion controls → Temperature boost** is available only when the firmware reports its extra cooling switch is off. The panel checks CPU and GPU temperatures about every 20 seconds. Either sensor can start boost at 80 °C by default. Both must fall to 65 °C or lower before release. You can adjust both thresholds. Stop and close requests restoration and verifies the switch when Lanes turned it on. A crash or unreadable sensor can leave extra cooling enabled. Check the firmware switch manually after an error. This feature does not set fan RPM.
- **Settings → Custom shortcuts** supports Mouse back and Mouse forward inside the Lanes window. F13 through F24 work as global triggers while Lanes runs, including from devices already configured to send those keys. Assign up to three built-in actions. Remove releases the shortcut. No mouse memory is written.
- **Playback EQ** saves ten bands and preamp headroom by mode. Use bands for mode writes Lanes-playback.txt in the default Equalizer APO config folder if writable. In the [Equalizer APO editor](https://sourceforge.net/p/equalizerapo/wiki/Configuration%20reference/), add one Include directive for Lanes-playback.txt under the intended playback device. Check playback EQ verifies the file only. Remove mode EQ clears that mode. Unassigned modes write a neutral file. If the folder is unavailable use manual export. Leave folder permissions intact. No processor is installed by Lanes.

## Remaining work

| Priority | Area | Still open |
|---|---|---|
| 1 | Hardware | This Legion was detected but the fan switch returned no state in the normal session. Live boost, custom fan curves on desktops and laptops, charge limits, rapid charge and GPU switching remain unverified or unavailable. |
| 2 | Peripherals | Read-only PRO X3 check returned 1,600 DPI and 1,000 Hz. Physical side button and F-key testing, device remapping, macro programming and onboard writes remain open. |
| 3 | Sound | No driver effect controls or default Equalizer APO configuration detected. Live audio, system noise suppression and spatial processing remain open. |
| 4 | GPU | Live driver changes, in-game optimization and additional AMD and Intel controls. |
| 5 | Tray | Some controls still use Windows settings. Verify physical Bluetooth reconnection and network recovery. |
| 6 | Cleanup | Service deletion remains manual. Task removal needs an eligible real-world test. |
| 7 | Recovery | Clean Windows installation, protected game compatibility and combined hardware recovery. |

## Scope of verification

92 of 92 packaged checks and 23 of 23 source suites passed, including six new cases. Simulated firmware, a temporary EQ configuration and mock shortcut registration were used. A real disposable process crash restored the test worker priority and neutral EQ. The first run could not locate the simulated configuration in the child process. The passing run explicitly directed both processes to that temporary location.

The isolated 1.32.0 upgrade verified shortcuts, disposable registry cleanup and rollback after a forced error. Elevated helper removal and delayed executable deletion were simulated. The current installation was left in place. This build is unsigned and Windows may block it. Keep Windows security enabled.

