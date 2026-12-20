# Lanes 1.27.0 internal build

Keep public distribution out of scope. Reserve 2.x and 3.x until open work is complete.
- PC > Device controls now saves separate plugged-in and battery maximum CPU state, screen idle and sleep values by activity mode. Blank means inherit. Changes are journaled before each write. Restore skips values changed manually.
- Optional Battery Saver automation follows the next unplug event only if the engine is running and no mode is selected. A manual mode change releases automation ownership.
- Battery readings and optional once-per-charge reminders. The reminder cannot cap charging. Firmware controls still depend on the maker app. The Lenovo Vantage link appears only if its Start entry is detected.
- Native read, write and restore passed for all six settings on a disposable inactive Windows plan. The temporary copy was deleted. Physical power-source changes, sleep and firmware changes were not exercised.
- Open work from the previous internal build still applies.
- Chassis detection is independent of battery presence. The PC page and portable check identify tower, workstation, notebook and mini PC cases. UPS-equipped desktops keep AC controls.
- Quick controls includes a 15-minute to four-hour idle sleep timer. System and display requests run on a dedicated thread and are released on cancellation or exit.
- Read PC sensors queries existing LibreHardwareMonitor or OpenHardwareMonitor WMI providers when available. No sensor driver installation. See ACCEPTANCE.md for the full private checklist.
