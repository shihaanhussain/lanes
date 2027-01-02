# Compare PDFs

Open **Toolbox → Compare PDFs**. Pick an original and a revision using the Windows file chooser. The comparison works offline on the selected files and never edits either original. Lanes remembers the layout on this device. Select **Clear** to discard both snapshots and let the tray release the window. Switching tools retains your comparison until you clear it or quit.

- **A · Facing pages** is the default. It shows both previews side by side and outlines changed areas.
- **B · Swipe** overlays the two pages. Drag the divider or focus it and use the arrow keys. The original is on the left.
- **C · Change list** shows the revision, or the original if that page was removed. Choose an area to see both crops. Its position is a percentage measured from the top of the page.

Use **Previous**, **Next** or the page number to compare the same numbered page. A page beyond either file's length is labelled added or removed. Inserting a page in the middle can shift all later comparisons. A cancelled replacement leaves the current files in place.

## Limits

- Local, regular, single-link PDFs up to 8 MiB and 400 pages each. Maximum page proportions are 10 to 1 in either direction. Use unsigned and unencrypted files without actions, active links, embedded files, XFA or unsupported annotations. The existing PDF form inspector can also decline complex forms.
- Windows renders one pair on demand at 1,400 pixels along each page's longer side. Previews align at the top left on white. Page sizes are checked separately. Nearby rows with different pixels are grouped into up to 50 areas. A single area can cover several edits.
- The default comparison checks visible previews only. Rendering and font differences can create highlights. Tiny details, metadata, hidden text and changes that produce identical pixels can be missed. Review important documents in their original form.

## Compare text

Choose **Compare text** on a page shared by both PDFs to check embedded words locally. Strikeout marks removals and underlining marks additions. This can reveal hidden text. Spacing and line breaks are ignored. Short amounts and dates normally stay together. When a single word replaces another, Lanes can highlight individual changes inside long identifiers and unspaced text, including Chinese, Japanese, Korean and Thai. Combined accents and joined emoji stay together. Unchanged letters on either side help you find the edit. Multiword replacements, large edits and older browsers without character segmentation can show whole words instead. Reading order, images and form values can differ from what is shown on screen. No OCR runs.

The limit is 12,000 characters per page. Large edits are grouped. Choose **Hide text changes**, change pages or clear the documents to discard the comparison. Only the layout preference is saved.

## Local checks

Run `python -B tests/pdf_compare_test.py` for selection and refusal cases, then `python -B tests/pdf_compare_window.py` for a disposable WebView session. Both use generated files and substitute the file chooser result. The second check uses the real bridge and Windows renderer. Add `--native-picker` to test six real Open dialogs against generated files. Cancellation is simulated in both variants.
