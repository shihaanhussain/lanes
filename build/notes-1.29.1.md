# Lanes 1.29.1 private build

PRO X3 SUPERSTRIKE, format 8, one of five slots enabled. The device retained 800 DPI on return from onboard slot 1 to desktop control. The first test required explicit restoration of 1600 DPI. The fixed profile selector captures desktop X/Y DPI and supported polling rate, restores inherited values, and verifies them. The second live test confirmed automatic restoration to desktop mode at 1600 DPI on both axes and 1000 Hz. Polling stayed constant throughout. No profile programming, hardware button edits or firmware writes. Retry restore is available in Mouse profile by activity. This test covered direct slot selection and restoration, with activity transitions tested separately by simulation.

Keep 2.x and 3.x reserved. ACCEPTANCE.md tracks physical test requirements. No signing or public release.
