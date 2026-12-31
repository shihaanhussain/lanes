# Lanes Device Centre

Open **All tools → Device Centre**. Lanes reads devices when you open the panel or select **Refresh**. You can retry while a reading is pending. The panel stops waiting for each reading after 30 seconds. A provider still busy with a previous request may remain unavailable until it finishes.

- **Connected devices** groups up to 120 named Windows devices, including vendor classes, excluding system infrastructure, and shows their status or Windows error code. Open **Windows device settings** to manage them.
- **Battery levels** shows the PC's charge and power source, plus charge and connection status for paired Bluetooth devices. Windows may report a pairing without a battery level or connection state. Select **Bluetooth settings** to manage pairings.
- **Device profiles** shows the compatible Logitech mouse's current control mode and enabled slots, plus saved mouse and audio settings by activity. The list shows up to 120 saved activities. Open the linked Lanes editors even if a reading fails or you have no saved profiles. Select **Read profiles** in the Mouse profiles editor before assigning an onboard slot to an activity.
- **Firmware features** reports charge mode, keyboard brightness, thermal mode and Legion fan cooling when the existing checks can read them. The existing hardware panels handle changes and any Windows approval. Some readings require the Lanes admin helper to have been enabled.

The panel does not poll, change devices or settings, flash firmware, or install drivers. Hardware and battery coverage depends on Windows and the existing Lanes providers. Windows may list a Bluetooth peripheral in both the connected-device inventory and the paired-device battery list.

The entry point is `window.Lanes210_devices.open()`. The desktop bridge uses `devices210_read(section)` with `inventory`, `batteries`, `profiles`, or `firmware`.

Run the isolated checks with `python -B tests/run_checks.py devices210` and `node tests/devices210.cjs`.
