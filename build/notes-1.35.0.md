# Lanes 1.35.0 · Private Windows build

**2.0 is still pending.** The checklist below separates verified functions from untested or unavailable controls. Automated passes only cover the checks listed.

## Try the new controls

- **Settings → Custom shortcuts → Mouse back or forward · File Explorer.** Assign up to six Lanes actions. Both the active window and the pointer must be in File Explorer. This replaces normal navigation there for every mouse. Remove both mappings to release the [Windows mouse hook](https://learn.microsoft.com/en-us/windows/win32/winmsg/lowlevelmouseproc). This is opt-in and does not write to the device.
- **Device controls → Fan curve designer.** Enter five rising temperatures and nondecreasing fan percentages. Save per activity or export a CSV. The NVIDIA sample checks a sensor and estimates the requested fan percentage. Actual fan speeds stay under firmware control.
- **Playback EQ → Playback channel mix.** Choose original stereo, headphone blend, mono or swap left and right. Save with the mode or export the configuration. These options require a configured [Equalizer APO playback device](https://sourceforge.net/p/equalizerapo/wiki/Configuration%20reference/). The browser preview does not process the channel mix.

## Verification and 2.0 requirements

| Area | What passed | Open requirement |
|---|---|---|
| Cooling | NVIDIA read 62 °C and the sample curve calculated 64%. The viewer parsed 15 curves from the previous elevated capture. | Actual curve writes and live RPM. This Legion reported zero support for the separate boost switch. |
| Battery and graphics | Previous administrator check read the charge and iGPU codes. | Verified charge-limit, rapid-charge and GPU switching commands. Use Lenovo Vantage for these controls. |
| Mouse | Live slot 1 backup and comparison matched. Desktop control, 1,600 DPI and 1,000 Hz stayed unchanged. Both Explorer bindings registered and released on a real Windows message loop. Scope and event handling used fixtures. | Physical side-button activation, device-specific remapping, macro storage and writing profiles to mouse memory. |
| Audio | Temporary playback configurations verified all three mixes, mode changes and neutral restoration. Both default mute states were readable. | No default Equalizer APO installation or endpoint effects were detected. Live playback, system-wide suppression and spatial processing remain open. |
| Network and devices | Ethernet up. Wi-Fi off. Bluetooth on with no paired endpoint. The repair logic declined to change a healthy single route. | Bluetooth reconnection skipped as agreed. No failed redundant route was available for live repair testing. |
| Game protection | Three active Riot or Vanguard processes matched the protection rules. | A protected game was not running. In-match compatibility, frame limits and live GPU optimization remain unverified. |
| Tray and cleanup | Regression suites passed. | Some controls still depend on Windows settings. Leftover service removal remains manual. |
| Installation and recovery | Isolated 1.34.0 upgrade, shortcut and registry cleanup, forced rollback and disposable crash recovery passed. | No clean-machine installation. Elevated helper removal and delayed executable deletion were simulated. |

## Build checks

94 of 94 packaged checks and all 25 source suites passed. The tests used isolated settings. The installed app was left untouched. This build remains unsigned and may be blocked by Windows. Leave security protections enabled. Signing, public distribution and cross-brand certification are outside this release target.

