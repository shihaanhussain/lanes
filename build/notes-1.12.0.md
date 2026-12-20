Lanes 1.12.0: more Task Manager in the Lanes memory manager.

**Three new views**
- **Processes**: every process on its own row, like Task Manager's Details: name, process ID, CPU, memory, whether it has a window, and the program that started it. Click a column to sort; search by name or ID. **End task** ends that one process. Windows' own and protected processes are shown with nothing to press; Valorant, Riot Client and Claude get Close only.
- **Services**: every Windows service, whether it runs, how it starts (automatic, delayed, manual, disabled) and its process ID. Search, or show running ones only. Lanes only lists services; **Open Services** opens Windows' own window to start, stop or change one.
- **Performance**: live graphs over the last minute for CPU (with a bar for each thread), memory, the graphics card and its memory, disk and network, plus process count and uptime.
- Riot, Vanguard and other anti-cheat processes and services are never listed. Lists are read from Windows' own tables; nothing is opened to list it.

This release also contains everything from 1.11.0 (vibrance), 1.10.0 (mouse curves), 1.9.0, 1.8.0 and 1.7.0.
