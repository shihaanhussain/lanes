# Local file tools

## Compare two pictures

In **Toolbox → Compare images**, choose Original and Edited. **Side by side** is selected on first use. Switch to **Split view** and drag the divider to compare edges. In **Overlay**, move the opacity slider to inspect an edit. Focus the images and press + or − to zoom, use arrows to pan, or press 0 to fit both.

The viewer accepts local PNG, JPEG and WebP files up to 24 MiB, 8,192 pixels per side and 16 megapixels each. It shows a still frame of an animation. Different sizes fit independently. For an accurate alignment check, use the same dimensions and crop. Reset releases both images.

## Fill a simple PDF

In **Toolbox → Fill and mark a PDF**, choose an unsigned document. **Side panel** shows the fields beside the page. Choose **On the page** for direct placement or **Step by step** to work through one field at a time. Switching between these views keeps your changes.

1. Enter text, check boxes and choose available options. Use printable ASCII for edits. Single-line and multiline fields accept up to 512 characters or the form's own smaller limit. In multiline fields each line break counts as one character. An over-limit paste is cancelled.
2. Optionally type a name of up to 80 characters and place it on the page away from form fields. Press Enter to place it centrally. This visible mark cannot authenticate the signer.
3. Choose **Save a copy** and a new PDF filename. Use a local folder such as Downloads. The editor refuses existing files, including empty ones, even if you accept a Windows overwrite prompt. It also refuses links, network locations and unsupported cloud folders. If you cancel or a file already exists, choose **Save prepared copy** to try another name.
4. Reopen the copy to check text, mark position and layout. Text appearance can change to Courier. Multiline text wraps to the field width in the saved copy. Explicit blank lines are preserved. If the text cannot fit at 4 points, shorten it or remove extra line breaks. Use **Clear** when finished.

For a single-choice list, select the visible label. If the PDF stores a separate code, Lanes saves that code and draws the label. In a list that starts unselected, **No selection** undoes your choice. **(Blank)** selects an actual empty option. Duplicate labels or codes and editable dropdowns are unsupported.

For a list that accepts several choices, hold **Ctrl** while clicking to select or deselect individual items. Use **Shift** to select a range. Selected rows are highlighted in the saved copy. A short box shows only selected labels when the entire list does not fit. The other options are retained. If even the selected items cannot fit at 4 points, Lanes refuses the save. Lists with conflicting selections are rejected before editing.

Select a radio button to change the whole group. A group that started empty has an **Undo selection** button. Step by step treats the group as one field. Lanes supports 2 to 100 non-overlapping buttons on one page with distinct printable option names and matching selection states. Custom export lists and buttons that must change together are unsupported. Review the saved appearance before sharing.

The input and result must each fit 8 MiB. Documents are limited to 400 pages and 200 controls, counting each radio button. The editor supports a subset of simple PDF forms. It refuses encrypted files, signed forms, active content and unsupported structures. It processes files locally. Layout preferences can survive closing Lanes. Drafts have no automatic disk backup.

## Limit batch size

In **Convert**, add pictures or videos, open the size menu and choose **Custom size**. The limit applies to the longer side and preserves proportions. Use an even integer from 64 through 8192. The existing Full size, 4K, 1920 and 1280 options remain available. Icon files use standard square sizes. Video GIF quality can impose a lower width. Large animated picture resizes stop above 300 frames or 24 million total source pixels.

This limit is part of the conversion preferences available in Recovery. Choose **Full size** to remove it for the next batch.

## Exact center crop for a batch

In **Convert**, add still pictures and choose **Exact center crop** in the size menu. Set the output width and height in pixels. Use even numbers from 64 to 8192 with at most 16 million pixels in total. A 1200 × 1200 square, for example, trims equal amounts from the longer dimension before resizing. The center stays in view. Check subjects near the edges in the output.

This choice applies only to the pending batch. It leaves originals and your saved longest-side limit alone. If the list changes, choose the crop again. Choose a smaller target for undersized pictures. For animations, video, icons or pictures that need Windows camera decoding, use the normal size controls or convert a still to PNG first.

## Interrupted copies

Choose the same source and destination again. Lanes checks the partial file against the source before it continues. You can finish an unrelated copy in between. If the drive or file has changed, check that the original is connected and the partial is intact. A different file with the same name is never overwritten.

A Windows drive letter or folder name can be reused. A paused copy records the volume and the folder that contains its partial file. If Lanes says a folder changed, reconnect the original drive or put the original folder back at the same location. Keep the partial file in place. An older copy record may rely on that file to identify the folder, even if the source file has changed. If the original is unavailable, choose another destination for a fresh copy.

A daily database backup interrupted during the final rename is reconciled at the next schedule check. Lanes checks the snapshot file identity before counting that attempt. Keep the backups folder intact.

## Interrupted archive extractions

For archives up to 8 MiB, Lanes checks the source bytes automatically. For larger archives up to 100 GiB across all parts, choose **Enable restart after interruption** before extracting if you want this check. It reads the entire archive once before extraction. Leaving it unchecked avoids that extra read. You can still open the original with **Add archive**.

Open **Archives → Queue** after a crash. When Lanes can verify the temporary folder, the failed job shows its path. Treat those files as incomplete. If the job offers **Restart**, choose it to check the original archive and all its parts. Lanes opens the full review with no files selected and suggests the original output location. Select the files you want, check the destination, and submit the new job.

The new job uses a fresh temporary folder and keeps the usual 512 MiB free-space reserve. The earlier temporary files stay in place. Lanes verifies the identity and bytes of every archive part before review and again when the new job starts. Large archives can take a while to check. Choose **Cancel verification** while Lanes checks the source, or cancel the new job from the queue after submitting it. Missing, added, replaced or edited parts block restart. Restart supports up to 100 GiB of source data across all parts. If the original is unavailable or the reminder lacks a verification receipt, use **Add archive** to review a fresh selection.

Lanes keeps recovery paths in a journal beside the local database. The current Windows account’s registry holds verification digests and recent job IDs. Settings exports include neither. Disposable profiles with a custom LANES_DB or LANES_HOME keep verification receipts only in memory. If the journal is busy or unreadable, extraction can continue without saving a reminder. Successful extraction normally removes its record. The journal retains up to 512 entries within its size limit. Reopening the queue shows up to 128 verified reminders, checks recent restart receipts first, and clears obsolete entries once their original parent is available and the temporary folder is absent or replaced. A disconnected drive or busy folder can delay detection.
