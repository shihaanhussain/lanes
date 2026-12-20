# Lanes 1.40.1

Choose Quit from the tray or the main window to exit. The X still hides Lanes to the tray.

The old installer could replace the file used by a running session. Loading additional code during shutdown then failed. Setup now asks compatible sessions to quit, waits for exit and refuses to replace an active executable. Close older sessions before upgrading.

Tray Quit runs independently of queued actions. Lanes loads its shutdown dependencies at startup, guards against duplicate quit requests and logs individual cleanup errors while continuing to close.

104 of 104 packaged checks and all 28 source suites passed. The packaged test hides the window, invokes the Quit menu callback and checks engine shutdown after the window loop returns. This personal build is unsigned.


