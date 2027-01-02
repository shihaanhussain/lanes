# Toolbox development audit for 1.80

Historical snapshot. Later local development adds CSV bar charts, JSON Schema inference and PDF booklet printing. Run the catalogue test for the current count.

The [public Jellykit directory](https://jellykit.site/tools/) lists 552 tools. The table counts the individual tool headings under each section, because the site's overlapping navigation badges add up to more than 552. Lanes counts unique category and name pairs from `node tests/kit_catalog.cjs --list`. Categories and feature boundaries differ. These are inventory counts, not a percentage of parity. For instance, Lanes already merges PDFs in Files and converts documents in Convert. Neither counts as a Toolbox entry.

| Group | Directory | Lanes 1.78 | This branch | Examples still outside Toolbox |
| --- | ---: | ---: | ---: | --- |
| Images | 88 | 19 | 19 | Multi-file resizing, side-by-side comparison |
| PDF | 63 | 8 | 19 | Form filling, signature placement, annotation, booklet assembly |
| Data | 25 | 28 | 30 | CSV charting and JSON schema generation |
| Developer | 91 | 34 | 40 | XML and YAML tools, formatting SQL |
| Text | 61 | 33 | 37 | Markdown preview and rendered document comparisons |
| Design | 33 | 18 | 18 | Font pairing, SVG preview and export |
| Files | 12 | 4 | 4 | Archive inspection and duplicate search are separate Lanes tools |
| Utilities | 79 | 19 | 29 | QR tools, barcode generation and timers |
| Business | 23 | 10 | 16 | Purchase orders and timesheet imports |
| Social | 17 | 16 | 20 | Caption formatting and image composition |
| Security | 20 | 2 | 2 | Sensitive text masking and photo metadata review |
| Media | 40 | 4 | 6 | Waveform display and frame extraction |
| **Total** | **552** | **195** | **240** | |

The reference supplied the feature list. Lanes uses its own code and the existing pypdf dependency. No site source, assets or third-party scripts are bundled.

## Using the new tools

Open Toolbox, search for a tool or choose a category, then follow its example. New entries work in all three layouts and support favourites and Quick Search. Nothing starts on login.

- For PDFs, select a local file up to 8 MiB and 400 pages. Inspect document information, reorder a selection, omit or duplicate pages, reverse, take odd or even pages, rotate, compress streams, add page numbers or stamp text. Use **Save a copy** to write a result. The original file stays unchanged.
- Plain page copies can lose outlines and interactive features. Encrypted PDFs are refused. Form and signature containers are refused for edits. Stamping overlays text and does not remove underlying content. Check for overlap before sharing. Watermarks accept printable ASCII. Compression returns a file only when it gets smaller.
- PDF processing uses the desktop bridge in memory, one request at a time. It has no mid-operation cancellation or independent process sandbox. Test large and malformed inputs further before release.
- Media includes gain and fade controls for mono or stereo 16-bit PCM WAV. Social includes four additional image sizes. The remaining new tools cover date arithmetic, statistics, business calculations, text and developer conversions. These use on-demand workers.

## Verification

Run `python -B tests/run_frontend.py`, `python -B tests/run_checks.py toolbox_pdf` and, on an interactive Windows desktop, `python -B tests/kit_window.py`. The latter uses a temporary profile, a generated PDF and a simulated save picker.
