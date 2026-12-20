# Lanes 1.26.0 internal test build

Keep public distribution out of scope. Reserve 2.x and 3.x until outstanding work is complete and verified.
- Windows mouse and keyboard controls with conditional undo. Logitech format 7/8 onboard directory inspection and enabled slot selection only. No flash writes. Descriptor read live. Slot operations tested with stand-ins only.
- Isolated elevated Legion thermal preset panel with manual confirmation and verification. No custom fan curves, charging or MUX writes. Firmware methods require a live test.
- Optional queue VRAM threshold with 30 seconds of conservative startup headroom. Does not allocate GPU memory to a program.
- Ten-band local EQ profiles and headphone spatial previews. Five second microphone suppression test when supported. No system-wide audio processor.
- Verify missing startup targets again before disabling a selected current-user entry. No automatic task or service deletion.
- Still outstanding: hardware and game verification, charge and lighting control, advanced mouse configuration, native system audio effects, broader driver tuning, Classic Bluetooth reconnect, multi-provider workloads and clean machine testing.
