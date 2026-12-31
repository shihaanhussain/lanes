### Mode exit recovery

When a mode closes, Lanes saves unresolved Windows changes in its dashboard state and backup undo file before switching modes. The session history still records the original changes. If a restore failed, open **Check restore** under **Optimized** with Enter or Space for guidance. This warning describes the end of that session. The engine retries pending Windows changes on startup and before applying a new mode.

Run `python -B tests/mode_exit_recovery.py` to simulate a normal stop and an interruption during mode exit using fake settings and temporary state files.
