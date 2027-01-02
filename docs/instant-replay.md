# Instant replay

Open **Screen recorder → Instant replay**. Replay starts off every time. Choose 15, 30, 60 or 120 seconds and select a layout. Only the layout choice is remembered.

- **A Quick save** keeps all available whole seconds up to the selected buffer length.
- **B Timeline** is the default. Drag the slider to keep up to a shorter interval at the end. Blue marks the selected seconds. The bars represent time, with no audio or thumbnail preview.
- **C Performance** lets you set the encoding limit before starting. The estimate describes compressed video only. FFmpeg, screen capture and saving use additional memory and CPU.

| Quality limit | Frame rate | Target | Cap for 15–60 s | Cap for 120 s |
| --- | --- | --- | --- | --- |
| 720p | 15 fps | 2 Mbit/s | 24 MiB | 32 MiB |
| 720p | 30 fps | 3 Mbit/s | 24 MiB | 48 MiB |
| 1080p | 30 fps | 4 Mbit/s | 32 MiB | 64 MiB |

The cap applies to whole seconds of compressed video. Playback can be shorter if the cap is reached. Saving can temporarily retain another copy of the clip while recording continues.

## Before starting

Replay requires FFmpeg with libx264. Close sensitive content and silence notifications. **All visible content on the primary screen can appear**, including the Lanes indicator. Replay is silent even if the regular recorder has sound enabled. Game mode, detected games and protected processes prevent capture. This version does not offer game-only capture or audio.

Select **Start replay** and review the Windows confirmation each time. The red indicator in Lanes stays across views. Keep Lanes visible. The save button becomes available after a complete second reaches the rolling memory buffer. The most recent incomplete second and encoding delay can affect clip boundaries.

Select **Save last** to write a new local MP4 to the Videos/Lanes folder under your Windows home directory. Keep at least 256 MiB free. Wait for the saved path before stopping. Stopping can interrupt a pending save.

Use **Stop replay** in Lanes or the tray to discard the unsaved buffer. Minimizing, hiding, leaving the indicator unresponsive or starting a detected game also ends replay. Already saved clips remain on disk.

## Synthetic checks

Run `node tests/replay_ui.cjs` and `python -B tests/replay_bridge_test.py` from the source directory. Both substitute simulated inputs. They never capture the screen or request a real confirmation.

For a real WebView exercise with a generated frame source, use `python -B tests/replay_window.py`. Run `python -B tests/replay_benchmark.py low` to check rolling buffer limits and decode a four-second file. The other choices are `standard` and `high`. For a two-minute buffer run `python -B tests/replay_long.py --seconds 120`. This generates just over three minutes of video and verifies the first minute rolled out before saving. Tests refuse any FFmpeg input other than a synthetic source or the test pipe.

For full-size synthetic rollover checks, add one of `--low-hd` (720p15), `--standard` (720p30) or `--high` (1080p30) to `python -B tests/replay_long.py --seconds 120`. Each checks the stream dimensions, frame rate, duration, frame count, rollover markers, buffer cap, encoder exit and temporary output cleanup. The resource measurements include frame generation and the encoder process. They exclude the cost of saving, desktop acquisition and games.
