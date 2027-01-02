# Crop a video or an animated GIF

In **Convert**, add a local video or GIF and choose **Crop** beside its name. Crop requires an existing ffmpeg installation. Every video export also requires ffprobe.exe beside ffmpeg.exe. GIF files need only FFmpeg. The layout is remembered on this PC.

MP4, M4V, MOV, 3GP, MKV and WebM inputs need ffprobe.exe beside ffmpeg.exe for orientation checks. Lanes checks the selected video track before preview and again before export. It supports right-angle rotations and reflections. It refuses angled, skewed or scaled display matrices that could clip the picture or misplace a crop.

- **A · Free frame** opens by default. Drag the rectangle or its blue corner. Arrow keys move the frame. Shift + arrows resize it. Hold Alt for two-pixel adjustments.
- **B · Format board** compares square, portrait, feed and wide crops. Choose the part of the frame to keep with the directional pad.
- **C · Precision** shows before and after. Enter pixel offsets and dimensions, or centre the rectangle.

Scrub or play samples to check the framing. These are individual local frame requests without sound, not full-rate playback. **Save new MP4** or **Save new GIF** converts just that row into the selected output folder. Cropping replaces the longest-side setting. Lanes leaves originals and existing names untouched. A failed or stopped row keeps its crop for retry. Changing the output type clears that crop.

## Limits

Use a local regular file on a drive with Windows change tracking. Network shares, links, offline placeholders, HDR and non-square pixels are unsupported. The source must measure 16 to 8192 pixels on each side with at most 16 megapixels and a 10 to 1 aspect ratio. Crop dimensions and offsets snap to even pixels. Previews are scaled to fit 960 × 540. The scrubber covers up to the first 24 hours when duration is available. Each sample has a 12-second timeout. Long or damaged files may fail.

Video uses H.264 and the first audio track, if present, encoded as AAC. GIF export creates a palette per frame. Colours, transparency and very short frame delays may vary. Standard GIF loop markers in the first 64 KiB are carried over. Subtitles and original metadata are omitted. The export stops after one hour or when the periodic free space check reports less than 512 MiB available. This check does not reserve disk space.

### Scrubbing TS, MTS, M2TS and OGV

Seeking directly to a time can skip a required keyframe. For these sources Lanes starts decoding up to ten seconds earlier and selects by presentation time. For Theora, it restores repeated pictures at the declared frame rate, limited to 1 through 240 fps. If the next available frame is 250 ms or more after the requested time, the preview fails. Try a nearby point. This can happen in recordings with widely spaced keyframes or repeated frames that Theora omits. The same 12-second timeout applies to the entire request.

### Transport streams

Saving a crop from TS, MTS or M2TS requires **ffprobe.exe beside ffmpeg.exe** in the same resolved FFmpeg installation. Lanes uses no separate probe from PATH and downloads nothing. Preview uses FFmpeg alone.

These streams can switch pixel shapes without changing the frame dimensions. FFmpeg can pass the first shape to its filters for the entire recording. Before saving, Lanes checks frame records from the selected track using one additional local read, skipping reconstruction work where the decoder supports it. It checks the record count and rejects non-square, unknown or incomplete aspect information. Expect a longer wait before export progress begins. You can cancel during the check. The same one-hour limit covers checking and saving together.

Other video exports check the pixel shape and colour information available to the FFmpeg filters as they encode. Before encoding, Lanes checks frame orientation in a separate pass. The extra read counts toward the same one-hour limit.

## Verification

Run `python -B tests/media_crop_test.py` and `python -B tests/media_crop_window.py` on Windows with ffmpeg. The tests generate local samples in disposable folders and exercise both output formats. The window test uses a disposable Lanes profile.

Use `python -B tests/media_crop_test.py --extended` for extra format checks on a machine with suitable FFmpeg encoders. The base suite compares decoded pixels for rotated and reflected MP4/MOV display matrices. Extended fixtures exercise H.264, HEVC, AV1, VP8, VP9, MPEG-2, MPEG-4, WMV2, FLV1, ProRes and Theora. These are small generated SDR examples. Decoder availability, real camera files and unusual timestamps can affect results. Lanes uses the first non-cover video track. PQ or HLG on another track does not disqualify the selected SDR track. Scrubbing into HDR invalidates the preview. Export checks the selected frames through the end of the video and refuses to publish if a later segment is tagged PQ or HLG. This check depends on decoder metadata. Untagged footage cannot reliably be classified.

Export compares frame display matrices reported by FFprobe with the video track and refuses inconsistent changes, including a half-turn that keeps the same dimensions. Transport streams with frame matrices are refused. Older probes and decoders may omit metadata. Check the framing after seeking and before using the result.
