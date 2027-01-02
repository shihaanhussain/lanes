# Delayed startup

## Using delayed startup

In **Startup apps**, choose up to eight familiar, optional apps. The normal Windows startup switch for each app must already be off. Choose **30**, **60** or **120 seconds** for each app you want Lanes to open. Saving a delay does not change that switch or open the app immediately. Remove the delay to stop Lanes opening it. If you want Windows to start the app directly again, turn the normal switch back on separately.

Lanes must be set to start with Windows and remain open without administrator privileges. Set up automatic startup with this version of Lanes or let its installer upgrade the shortcut. Older shortcuts with only `--min` do not trigger delays. The new Startup shortcut passes both `--sign-in` and `--min`. Manually opening that shortcut can also trigger delays if this sign-in has not yet been handled. Opening the normal window does not start a countdown.

Timing begins when the minimized Lanes startup worker starts, so a delay is approximate relative to sign-in. All delays share the same start time.

Lanes reserves one schedule per Windows sign-in before starting its timer. Restarting Lanes, opening the shortcut twice or reconnecting to the same session does not repeat that schedule. If Lanes quits or crashes, missed launches wait until the next sign-in. A missing or inactive Windows session, an invalid shortcut or an unavailable local database prevents a new schedule. This is a safety check, not a guarantee that an app will start.

Changes take effect at the next qualifying start. Removing or changing a delay cancels the previous pending choice. Quitting Lanes stops pending work. A running app, a failed check, a changed file or entry, or a check more than 20 seconds late can cause a skip. Review the app and save the delay again after an update. For a missing entry, remove its delay. Windows startup remains off even if Lanes skips the app, quits or is removed.

## How the Windows adapter works

`startup_launch.py` reads `startup.apps()` and binds each review to the current entry and previous choice. It saves the local selection, file identity and delay in `local_startup_delays`. Database restore keeps this machine's choices. The adapter rechecks the saved selection and entry, pins the file through `workspace210._checked_exe`, checks running names and opens only a due executable without arguments or shell parsing. The adapter asks Windows to identify the pinned file as a 32-bit or 64-bit application during review, when saving and when launching. An empty or malformed process snapshot prevents launching. A check cannot prevent another process starting the app immediately afterward. Identical executable names in different locations deliberately count as the same app.

`startup_delay.py` makes the decisions from caller-supplied snapshots. It has no Windows, file, process or timer operations. It never changes StartupApproved, saves a preference or opens an app. An empty selection produces an empty schedule.

The timer owner reads only the session number and logon time from the current active [Windows session](https://learn.microsoft.com/en-us/windows/win32/api/wtsapi32/ns-wtsapi32-wtsinfow). It keeps one digest per session number under `local_startup_signin`. A SQLite write transaction prevents simultaneous Lanes instances sharing the same local database from taking the same sign-in twice. Separate profiles do not share this guard.

### Selection

Use rows from `startup.apps()` and a separate dictionary of explicitly selected entry IDs and whole-second delays. The planner accepts up to eight entries with delays of 1 through 3,600 seconds. The Windows adapter offers the three choices above.

`candidate(row)` returns an exact path for verification or raises `ValueError`. It requires current-user Run or Startup folder entries with the normal Windows switch already off. This avoids asking both Windows and Lanes to start the same entry. Enabling or disabling the Windows entry is a separate user decision.

Only direct local-drive `.exe` paths qualify. Run entries with spaces require quotes around the entire path. Arguments, environment expansion, shortcuts, scripts, URLs, protected entries, known command hosts and ambiguous paths are excluded. The planner also refuses duplicate IDs, matching executable names and aliases with the same file identity.

### Trusted inputs

Use current backend data for the startup rows, running names and checked files. Never accept these snapshots from a page or a restored backup. A path string alone cannot establish that a drive is local, that no component is a link or that the binary is the one the user chose.

`verified` maps each exact candidate path to a fresh six-field list in the format returned by `workspace210._checked_exe`. The fields are volume ID, high and low file index, size, modification time in nanoseconds and SHA-256. Only check explicitly selected files. If an entry or file has changed since an earlier approval, require a new review before constructing a schedule. A newly constructed schedule has no knowledge of previous approvals.

### Timing and outcomes

Use `DelaySchedule(rows, selected, verified)` with a single owner. Supply nonnegative whole seconds from the same monotonic start time. The Windows adapter keeps one timer loop and builds a one-entry schedule when each choice comes due.

- `preview(elapsed)` returns the pending IDs, names, delays and seconds remaining, sorted by delay then ID. Reading it leaves the schedule unchanged.
- `take_due(elapsed, rows=rows, selected=selected, verified=verified, running=running)` consumes all entries whose delay has elapsed. Supply fresh snapshots, including verification of the due files. Pass a mapping such as `lanes.by_name()`, a collection of executable names or paths, or `None` if the scan failed.
- Each decision is final for this schedule, including skips. A late check returns overdue decisions once. Discard the schedule when the session ends.

| State | Meaning |
| --- | --- |
| `stale` | The selection, delay, entry or verified file changed, disappeared or became ineligible. |
| `unavailable` | Process data is missing or malformed. |
| `already_running` | A process with the same executable name is running. This conservative match can skip a different installation of the same app. |
| `due` | The supplied snapshots passed the checks. The planner took no external action. |

## Verification

Run `python -B tests/run_checks.py startup_delay startup_launch` for deterministic coverage with synthetic snapshots. The tests read the source constants to check protected-name coverage without loading the Windows app. Adapter tests simulate sign-in, race six independent SQLite connections, use scratch shortcuts and renamed invalid files, and replace app launches with a spy. Actual sign-in, shutdown, restart, file replacement and recovery require separate checks in a disposable Windows account.

Run `python -B tests/startup_lifecycle.py` in a standard Windows session for the optional three-minute lifecycle check. It creates temporary .lnk files and local marker programs, uses real timers and checks duplicate suppression from separate interpreters. It substitutes startup inventory and approval state. The initial claim uses the current Windows sign-in identifier in a temporary database. Later sign-ins are simulated. It never installs or executes the shortcut in a real Startup folder.

### Installer and delayed startup

Run `python -B tests/startup_upgrade_trial.py path/to/Lanes-2.2.0-win64.zip` with a trusted post-2.2.0 development bundle that includes delayed startup and still carries the QA label 2.2.0. Keep its matching `.sha256` file beside it. The checksum detects accidental changes. It does not authenticate the publisher. The trial requires a standard Windows session and the .NET Framework C# compiler.

The trial installs the bundle under a temporary profile and creates a temporary sign-in link. Only its extracted source advances to the trial version 2.2.1. Separate installed Python processes check that a quit before launch, a forced registration failure with rollback and a successful update preserve the original sign-in claim. A disabled shortcut skips scheduling. A later simulated sign-in launches one generated marker after a real 30-second delay. Repair must preserve duplicate suppression. Uninstall must remove the shortcut and program while retaining the disposable database until cleanup.

Windows sign-in identifiers, startup inventory, approval switches, registration, helper maintenance and external integration changes are simulated. The test invokes the installed scheduler directly. It never executes a sign-in link or verifies a real Windows logoff and login.
