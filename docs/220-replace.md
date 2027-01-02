# App Replacement Advisor

Open **All tools → Lanes App Replacement**. In **App Replacement Advisor**, enable live checks, choose an app, and select **Check hardware**. The installed-app catalogue below the Advisor remains available for general comparisons.

The Advisor reads local Windows app metadata and current hardware only when you request a check. It reports the source of each observation and flags missing or ambiguous evidence. A verified read means the provider answered. Before relying on a replacement function, try it manually while the original app is available. Recheck after a device, display, driver or app change.

| App | Live evidence | Keep available |
| --- | --- | --- |
| Logitech G HUB | Active Logitech mouse DPI and report rate via HID++ | Logitech drivers and services, plus G HUB for profile, headset, lighting and firmware workflows |
| Lenovo Vantage | Charge-mode response from the Lenovo Energy driver on supported Legion models | Lenovo drivers and services, plus Vantage for update and diagnostics workflows |
| vibranceGUI | Saturation readbacks on displays listed by the responding NVIDIA or AMD driver | GPU driver and control panel, plus the original game rules |
| Raw Accel | Running Windows driver service and, where available, a read of one displayable active curve through Lanes' bundled wrapper | Raw Accel driver and service, plus a matching app and a copy of the settings |

Windows app metadata can miss portable apps or list ambiguous entries. The Advisor withholds trial advice if either inventory is incomplete. For display saturation, every driver-listed display must respond before the Advisor suggests a trial.

Select **Disable live checks** even during a check to discard the results. An active hardware read may finish. The Advisor waits up to two seconds for each optional device reading and up to 35 seconds for a full check.

A connected-device snapshot is optional. If the device provider exposes a snapshot, the Advisor compares it before and after the check and sets positive findings to unknown if the connection set changed or only one snapshot succeeded. Devices, display handles, curves and probe results are kept out of the saved checklist. The Advisor does not apply settings, stop services, install anything, or offer to uninstall an app.

Before trying a function, save or record its original settings and tick the recovery checklist. The second checkbox records your own trial. The checklist and opt-in belong to this PC and survive restart and restoration over an existing profile. Restoring onto a new profile starts with live checks disabled and an empty checklist. A trial checkbox is a reminder and does not carry forward live evidence or authorize removal.

Run the synthetic checks with `python -B tests/run_checks.py replace220`. The optional browser fixture `node tests/replace220.cjs` uses Chromium with a temporary browser profile and fake bridge.

## Before changing hardware

On supported Legion models, plug in the laptop before changing fan controls. Lanes records the previous setting before submitting a change. If Windows loses the reply, refresh the hardware reading before using Undo. A different current setting can make the saved Undo unavailable.

For a supported Logitech device, keep the same receiver and profile selected until programming finishes. Pause changes from other utilities. If Lanes reports that the device or desktop settings changed, refresh the profile and check its values before trying again. A software check cannot guarantee that a device will stay connected throughout a write.
