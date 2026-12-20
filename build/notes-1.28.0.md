# Lanes 1.28.0 private PC build

Keep 2.x and 3.x reserved. No public distribution.
- Per-adapter DXGI identities and dedicated VRAM checks, per-card 30 second startup reservations and explicitly armed game rules for recording, light or normal Gaming. Queue checks do not bind the workload to a GPU.
- Classic Bluetooth audio reconnection on compatible Windows drivers. A one-shot request needs a verified active endpoint. Optional retries expire on exit or five consecutive failures.
- Speaker bass, midrange and treble when a compatible hardware path is present. Readback and conditional undo. Local EQ and microphone previews remain separate.
- Binary keyboard switch in the approved Legion panel if driver metadata and readback support it. No charging, MUX or custom fan table writes.
- Reversible task disabling only for eligible user-level tasks with missing executables. Services remain review-only.
- Run tests/run_checks.py, tests/setup_smoke.py and tests/isolated_install.py with the two private builds. The last test uses an isolated key, links and directory. No physical cross-brand or clean-PC certification.
- Continue tracking ACCEPTANCE.md, especially physical testing, firmware controls, peripheral profile writes, live driver and network recovery, system audio processing, application compatibility and signing.
