# Lanes 1.29.0 private PC build

## Mouse profile by activity

In the Mouse tab, click **Read profiles**. Select an existing enabled slot, then choose a Lanes activity and **Use selected slot**. You do not need to press Switch to save a rule. Baseline stays excluded. When a mode ends, Lanes attempts to restore the previous selection if the current slot still matches what Lanes applied. If the mouse is disconnected, reconnect it, end the activity and choose **Retry restore**.

Rules match model, connection and profile format. Identical devices can match. Changing slots can change buttons, DPI and polling. No new device profile or button assignment is written. Keep a second input device available. Check the slot in your device utility after an interrupted session.

## EQ export

Under **PC → Device controls → Equalizer preview**, adjust the ten bands or load a saved preview and click **Export for Equalizer APO**. Lanes writes a new text file with preamp headroom and a GraphicEQ line. To use this file outside Lanes, an existing Equalizer APO installation needs to be configured for the output. Review the [Equalizer APO configuration reference](https://sourceforge.net/p/equalizerapo/wiki/Configuration%20reference/) before importing the file in its editor. Lower playback volume first. Lanes does not install a processor or modify your audio configuration.

## Verification limits

The PRO X3 reported onboard profile support, but a later slot read failed while G HUB was running. No physical profile was switched. Simulated tests covered mode changes, manual override, failed switching, reconnection and recovery. File export was tested locally. System playback was not tested. The installer is unsigned. Physical cross-brand validation, custom fan curves, charge limits, wider peripheral programming, system-wide processing and trusted signing remain open. Keep public distribution out of scope.
