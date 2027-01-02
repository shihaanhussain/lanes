# Lanes Write

A local English writing assistant for Chrome and Edge. It runs in the extension popup and makes suggestions for you to review. It works independently of the Lanes desktop app and the Download with Lanes extension.

## Try the unpacked extension

1. From the project root, run `python -B build/write_extension.py lanes-write.zip` with a new destination. Extract the ZIP into its own folder. It includes the shared editor from web/.
2. Open chrome://extensions in Chrome or edge://extensions in Edge. Turn on Developer mode.
3. Choose **Load unpacked** and select the lanes-write folder that contains manifest.json.
4. Pin Lanes Write on the toolbar. On a regular webpage, highlight a short passage, open the popup and use its selection button. Opening the popup alone does not read text.
5. Review the suggestions before using them. Copy the revised text manually if you want to keep it. Closing the popup discards its working state.

Try this example with British spelling enabled.

> teh color of the the sky is beautiful.

Expected result: The colour of the sky is beautiful.

The popup starts with **Keep my spelling**. Optional spelling suggestions cover selected words for the US, UK, Canada, Australia, New Zealand and India. Use **Check text** to review examples such as “When did they wrote this?” and “We have a hour.” Each suggestion explains the change. **Accept** applies it only to the draft.

## Permissions and privacy

- **activeTab** grants temporary access to the tab where you invoked Lanes Write.
- **scripting** runs a selection reader in the top frame only when requested. It leaves the page unchanged.
- The reader skips form fields, editable regions, selections spanning form controls and marked private areas. Restricted pages, embedded frames and inaccessible selections may return no text. Paste ordinary text into the popup instead. Avoid sensitive information.
- There is no background process, persistent site grant, automatic clipboard access, account, network request or saved review history.

## Limits

The default **Keep my spelling** avoids regional suggestions. Choose **Canada** to try “Please cash the check and renew my fishing license. Check the tire pressure.” Expect “cheque” and “licence”. Choose **UK** to also suggest “tyre”. These rules use the surrounding words and can miss other meanings.

The engine checks up to 36,000 UTF-16 code units in the popup and returns at most 500 suggestions per pass. Split longer documents into sections. It uses a small original set of English rules. It can miss errors and suggest unwanted changes, especially in names or technical writing. It skips common quoted passages, links and code patterns. Check the result before using it.

Spoken cleanup handles hesitation words in existing text. The extension does not use a microphone.

To remove it, choose **Remove** on the browser's extensions page. For local development, run the checks with Node using the command below from this folder.

    node tests/write.cjs

## Version 1.0.1

Try “We look forward to meet you.” The editor suggests “meeting” with a short explanation. The popup and desktop editor share tests for 104 spelling pairs. You can review a pasted draft without granting access to a page. The popup discards its draft on close.

## Version 1.0.2

Paste or import up to 36,000 UTF-16 units. The editor counts Windows line breaks as one unit and some symbols as two. The total includes the existing draft and any space inserted before selected text. Oversized additions leave the draft alone. Paste plain text instead of dragging it into the editor. At 500 suggestions, review the current set and check the draft again.
