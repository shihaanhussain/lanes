# Acceptance checks for desktop PCs and laptops

Keep the work private and free of charge. Major versions wait for end-to-end evidence. Track physical results separately from simulations, and identify unsupported hardware in the interface. Never label a Windows settings link or a local preview as a system-wide replacement.

- Compare detection on physical desktops, laptops and multiple brands against Windows. Include towers with UPS, custom motherboards and multiple GPUs.
- Confirm power changes and recovery on AC and battery. Verify supported thermal controls, custom curves, charging limits, rapid charging, GPU switching and keyboard backlight on applicable hardware.
- Validate mouse and keyboard assignments, macros, RGB, onboard save, reconnect and rollback on multiple supported devices.
- Verify NVIDIA, AMD and Intel tuning, per-game optimization, applicable display driver install and recovery on test machines.
- Compare fan RPM, motherboard readings, temperatures and alerts with manufacturer readings. Distinguish targets from measurements.
- Exercise network repair, failover and rollback on a controlled dual-adapter network.
- Verify EQ, noise suppression and spatial processing in other apps. Test physical microphones and speakers.
- Test Classic Bluetooth reconnection, LE, pairing, removal and battery reporting with real peripherals.
- Check tray hardware actions, displays, media and sleep timers on both PC classes.
- Verify safe orphan service and task cleanup, privacy controls, rollback and protected component checks.
- Test local and hosted AI sessions, GPU memory pressure and queue order without paid usage.
- Verify activity-specific tuning, all mode changes and restoration during normal exit and crash recovery.
- Verify clean installation, upgrade, rollback, uninstall and Windows trust status without disabling protections.
- Verify compatibility during real protected games without injection or changes to anti-cheat services.

## Upgrade recovery fixtures

Run `python -B tests/upgrade_recovery_test.py` from the project root on Windows. Check that an interrupted download preserves the prior file, an interrupted final launch check restores the previous app, and failed registration restores shortcut bytes and registration values. Setup should focus Back after a failure so Space returns to the options.

The fixtures use temporary files, simulated probes and an in-memory registry. On a disposable Windows machine, separately verify forced termination between swaps and during registration, retry and repair, actual keyboard navigation, uninstall and Windows trust. A killed process cannot run Python cleanup.
