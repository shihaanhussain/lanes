# Automation Studio

Open **All tools → Automation Studio → Add rule**. Name the rule and use **When → If → Then** to choose when a saved mode should run. New rules are disabled. Check **Enable this rule** and save when you want the Lanes engine to evaluate it.

Existing **Lanes Automations** appear below Studio rules. **Move to Studio** removes the original app rule and creates a disabled draft in one operation. Edit the draft, add conditions and enable it when ready. Until you move a rule, its original behavior remains active if enabled.

- **When** accepts up to eight triggers. Any one can start the rule. **App starts** matches an executable filename in your Windows session, without regard to case. **Device connects** watches a stable device ID. Use **Load device choices** to select a device. **Scheduled time** takes weekdays, a local start time, and a duration in minutes. Duration uses elapsed time, even across midnight and daylight-saving changes.
- **If** accepts up to eight conditions. All must hold at the start and while the mode runs. Leaving this section empty adds no conditions. A failed reading makes its conditions unavailable, including “is closed” and “is disconnected.”
- **Then** activates an existing mode with its saved settings. App and device sessions end when the triggering app's last instance exits or the triggering device disconnects. Scheduled sessions end at the configured duration. Lanes uses the normal mode restoration and crash recovery when the session ends, a rule changes or is removed, the engine stops, or a manual mode takes over.

A manual mode always takes priority. Higher priority Studio rules can take over when a fresh trigger arrives. At equal priority, the active rule keeps its mode, or the first saved rule wins when neither is active. Studio takes precedence over the existing **Lanes Automations** app rules while a Studio rule is active. Blocked triggers are not queued.

An app or device already present when monitoring starts establishes a baseline. It must leave and return to create a new trigger. A missing reading ends a session that depends on it. The first successful reading afterward establishes a new baseline. Device connect triggers pause for eight seconds after a mode transition to give devices time to settle, then establish a new baseline from a fresh reading. If a device present at the transition disappears, its first return rearms the trigger. The next disconnect and reconnect can trigger it. The engine can miss brief app or device changes between readings.

Schedules use your PC's local wall clock and require a running engine at the start minute. Lanes skips missed starts and does not resume interrupted sessions. Lanes remembers the last 8,192 observed start minutes to avoid repeating them when the clock rolls back. Other scheduled minutes remain eligible. After restart, the first tick establishes a baseline. A backup restore keeps this PC's current Studio rules and recorded scheduled start. Removing a mode disables its Studio rules. Creating another mode with the same name requires you to re-enable those rules.

The device integration is optional. `device_events220.snapshot()` returns a set of currently connected stable string IDs and raises on failure. `device_events220.choices()` returns a list of records with `id` and `label`. Device Centre exposes the choices through `device_choices220()`. App and scheduled rules work without the device provider. Studio uses local polling through the existing desktop engine and applies only saved modes.

Run `python -B tests/run_checks.py studio220 rules210` with synthetic profiles and simulated inputs. Run `node tests/studio220.cjs` for the browser workflow with a mocked desktop bridge.
