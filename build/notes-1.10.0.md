Lanes 1.10.0: mouse curves.

**New: curve editor in the Mouse tab** (uses Raw Accel's own driver)
- **Formula curves**: Off, Linear, Classic, Jump, Natural, Motivity and Power, each with its own settings, plus Gain or Sensitivity and the sensitivity multiplier.
- **Draw your own curve**: click the graph to add a point, drag to move it, double-click to remove it. Start from the formula you had to tweak it. Up to 257 points, Raw Accel's limit. It is sent as Raw Accel's lookup-table curve.
- **The graph is exact**: it is drawn with Raw Accel's own maths, run inside Lanes, with the curve in the driver now dashed underneath. Nothing reaches the driver until you press Apply, and Raw Accel checks the curve before it does.
- **Saved curves**: name a curve, come back to it with one click. Everyday, per-mode and per-game curves work as before.
- **Live speed**: click the test pad and move your mouse to see your hand speed, its peak and the sensitivity at that speed as a dot on the curve. A histogram of the speeds you use sits under the graph, so you can shape the curve where your hand actually moves. The pointer is held inside Lanes while you test; nothing outside Lanes is read.
- **FACEIT**: while FACEIT's client or anti-cheat runs, Lanes changes nothing on the mouse (no curve, no mode or game curve) and says so. Raw Accel is not on FACEIT's list of allowed programs.
- Lanes still needs Raw Accel's folder (Mouse tab, bottom). It never installs another mouse driver, never hooks the mouse and never touches a game.

This release also contains everything from 1.9.0 (Monitors tab), 1.8.0 and 1.7.0.
