# Lanes Automations

1. In **Modes**, set up the activity you want Lanes to use. The rule uses that mode's saved audio, mouse, power and display settings, along with the mode's other actions.
2. Open **All tools → Lanes Automations → Add rule**. Enter the exact executable name shown in Task Manager's **Details** tab, such as `VALORANT-Win64-Shipping.exe`. Select the mode, check **Enable this rule**, and save.
3. Launch the app or leave it running. Lanes checks for a match on its next desktop engine tick. Use **Refresh status** to see the current selection.

Rules match executable filenames in your Windows session without regard to case. Two copies with the same filename count as the same app, even if installed in different folders. Each filename can have one rule, with up to 32 saved rules. The named app is the trigger for the automatic session, including for modes such as Gaming that have their own triggers when armed manually.

A manually armed mode takes priority. When it turns off, an enabled app that's still running can take over on the next tick. Among automatic rules, the current match keeps its mode while the app runs. If it ends and several matches remain, the earliest saved rule wins. Editing a rule keeps its place.

When the last instance exits, the rule is disabled or removed, or the engine stops, Lanes ends the automatic session through its normal mode restore logic. If another enabled app matches, its mode takes over. Rules are saved locally and resume when the desktop engine runs again. Restoring a backup keeps this PC’s current rules. A failed process scan holds the current automatic session for up to two ticks. A third consecutive failure ends it until a new scan finds a match. To pause monitoring, disable each enabled rule. Apps that start and stop between engine ticks can be missed. Existing device support and mode safety restrictions still apply.

Run `python -B tests/run_checks.py rules210` and `node tests/rules210.cjs` to check the engine and keyboard controls with simulated actions.
