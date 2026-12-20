Fixes for the admin task (pausing Windows Update, upload caps during games, all-users startup apps):
- Requests no longer wait minutes on a busy PC. Windows starts scheduled tasks at low priority; the task now runs at normal priority (it fixes its own setting the first time it runs). Requests take about 5 to 10 seconds instead of 1 to 3 minutes.
- Requests now run in order, one at a time. Before, a request could be overwritten by the next one, or a "remove the caps" request could finish before the caps went on, leaving them on until reboot.
- When a mode ends, Lanes now always puts back what it asked for (update services, upload caps), even if the admin task answered too late while the mode was starting.
