# Lanes 1.39.0 · Activity mouse settings and running version

The gray version beside Lanes in the upper left identifies the running build. If an older session is open when Setup updates the installed file, quit it from the tray and reopen Lanes to use the new build.

## Save a desktop mouse rule

1. Open Mouse and find Mouse profile by activity. Select the activity.
2. Choose Read desktop settings. The mouse must be in Desktop control and support DPI, polling and profile queries.
3. Enter DPI, select one of the supported rates and choose Save for activity.
4. Start that activity. End it to restore the prior values. If the mouse disconnects, reconnect it in Desktop control and select Retry restore after the activity ends.

The rule replaces the selected activity's onboard slot rule. Both axes use the chosen DPI. Device matching uses the model and connection, so an identical replacement mouse can match. G HUB can override values. A manual change is preserved if the live value differs from the setting Lanes applied. No onboard memory is written.

## Verification

99 of 99 packaged checks and all 28 source suites passed. The isolated upgrade from 1.38.0 verified the payload, shortcuts and registry rollback. Elevated helper removal and delayed deletion were simulated.

A temporary Code rule on the physical Logitech PRO X3 SUPERSTRIKE changed 1,600 DPI and 1,000 Hz to 1,500 DPI and 500 Hz. Both axes and polling returned to their starting values. No restore remained pending and the test did not modify saved user rules. Simulated tests covered disconnection, manual DPI changes, failed rate writes, invalid settings and journal recovery. The packaged checks cover the header text and controls.

The build is unsigned. The desktop settings feature is separate from programming the device's onboard memory. The other outstanding 2.0 requirements still apply.

