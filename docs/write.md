# Lanes Write

Open **Toolbox → Write** in the local development build. Paste a draft, type it, or select **Dictate** to capture one short phrase through Windows. Press **Check text** and review each proposed change. Clicking the original phrase selects it in the editor. Accept, Ignore or Undo keep the decision with you. Copy the draft before closing Lanes. Clear removes the editor text and undo history. Copy places text on the system clipboard, which may retain it according to your Windows settings.

**Review panel** is the default. **Inline** marks issues below the editable original. **Compare** shows the proposed revision next to it. Change the layout in the editor. The desktop remembers the layout locally. The extension starts each session with Review panel.

## Transcribe a recording on this PC

1. Choose **Transcribe audio** next to **Dictate** and select one recording in the Windows file picker. Only the desktop app offers this option.
2. Wait for the transcript or choose **Cancel transcription**. Windows prefers the installed offline recognizer for the selected English region. If unavailable, it tries US English, then another installed English recognizer. Keep my spelling starts with US English. The success message shows which recognizer was used. The recording stays on this PC. File transcription never falls back to the microphone.
3. Review the appended words alongside your draft. Spoken cleanup turns on and the text checker runs automatically. Compare the result with the recording before accepting edits. Use **Undo** to remove an unwanted import.

Choose a local file up to 64 MiB with up to 60 minutes of decoded sound. WAV must be ordinary PCM, 8 or 16 bits, one or two channels, 8 to 48 kHz. A full hour of 16 kHz mono PCM fits the file limit at 8 bits per sample. MP3, M4A, FLAC and OGG require an existing FFmpeg installation. Some encoders add padding that counts toward the duration limit. If you get a duration error for a clip at the limit, trim a second in a copy. Encrypted files, links and cloud placeholders are unsupported.

Transcripts are limited to 36,000 UTF-16 units (some symbols count twice) and must fit the editor alongside your draft. If a limit is exceeded, Lanes leaves the draft intact and reports the error. The original recording stays unchanged. Speech recognition can miss words or entire phrases, particularly in noisy recordings or conversations with several speakers. This tool does not add timestamps or identify speakers.

## What the checks cover

- The local rules flag a limited set of common misspellings, repeated words, agreement errors and spacing or capitalization mistakes. Each suggestion shows a reason. “No suggestions” is not a guarantee.
- Polish, More formal, Less formal and Shorten add optional phrase substitutions. They cannot paraphrase an arbitrary sentence. The tools do not call AI services.
- Keep my spelling is the starting choice. Both editors offer US, UK, Canada, Australia, New Zealand and India. A small shared list suggests regional variants such as harbour/harbor and rumour/rumor. In payment and permit contexts, Canadian English can suggest “cash the cheque” and “fishing licence” while keeping “tire pressure”. UK English can also suggest “tyre pressure”. Ordinary verbs such as “check the list” and “license the software” stay unchanged. Capitalized names and ambiguous changes such as meter/metre are left for you. This is deliberately limited. Neither vocabulary nor accent identifies a person's nationality. Many valid alternatives are left alone.
- Dictate follows the same local English selection and fallback rules as recordings. Changing the English selector does not install a language pack or change Windows settings. It listens for one phrase only after a click, with a bounded timeout. Cancel or close the panel to stop. If Lanes cannot confirm worker shutdown, check the Windows microphone indicator. The worker is also tied to the Lanes process so it exits if Lanes unexpectedly closes. Spoken text adds suggestions for some hesitation words. It does not evaluate accents or pronunciation.
- Both the desktop editor and the browser popup accept 36,000 UTF-16 units. Some symbols count twice. Pasting a longer draft is rejected in full. Long texts should be checked in sections. The desktop suggests up to 100 edits per pass. Repeat after accepting changes.
- Recognition accuracy depends on the selected Windows engine, input hardware, language and surroundings. Lanes does not write audio files or submit drafts to a remote proofreading service.

For example, a review can suggest “Does she know?” for “Does she knows?” while leaving “The work they did went well” unchanged. A formal review can suggest “Please inform me” for “Please let me know”. In a less formal review, “We have finished” can become “We've finished”, while “Will they have finished?” should remain a question without a contraction. Suggestions require your approval.

## Example corrections

| Draft | Suggestion | Explanation |
| --- | --- | --- |
| We have went home. | We have gone home. | Use the past participle after have. |
| When did they wrote this? | When did they write this? | Use the base verb after did in a question. |
| A honest answer is an useful start. | An honest answer is a useful start. | Choose the article by the first sound of the next word. |

These checks cover selected verbs, article contexts and sentence openings. They avoid guessing in phrases such as “Did you saw the board?”, “We insist that she have time” and “The car I had ran well”. Quoted passages and code can suppress suggestions. Use **Check text** again after accepting edits.

## Optional browser extension

Build with `python -B build/write_extension.py lanes-write.zip`. Extract it into a separate folder. See the [extension instructions](../browser/lanes-write/README.md). The popup reads page text only on **Use selection**. It intentionally avoids form fields and editable regions. Use manual paste instead. Text is never written back into a page. Closing the popup discards the draft. No desktop connection or microphone permission is required.

## Design references

The [Wikipedia style guide](https://en.wikipedia.org/wiki/Wikipedia:Manual_of_Style#National_varieties_of_English) informed the decision to preserve regional English by default. [Google's writing controls](https://support.google.com/mail/answer/13955415) and [Scramble](https://github.com/zlwaterfield/scramble) informed the choice of optional actions. [LanguageTool](https://github.com/languagetool-org/languagetool) illustrates broader multilingual checking. Its [older browser add-on](https://github.com/languagetool-org/languagetool-browser-addon) is marked outdated by the project. Lanes uses its own implementation. No extension, grammar server, third-party rule files or models from these projects are bundled.

## Reviewing a draft

If importing a selection fails or you cancel dictation, the suggestions for the unchanged draft stay available. Windows line endings count as a single line break in the editor. The desktop and extension share acceptance examples for questions, contractions, repeated words and protected text. Their rule sets differ. Read each proposed change before accepting it.

## Correspondence checks

For example, paste “Please confirm my absense. I look forward to hear from you.” Select **Check text** to review two suggestions. The first changes “absense” to “absence”. The second suggests “hearing” because “to” in “look forward to” is a preposition. Select **Accept** on either suggestion or **Ignore** to leave it alone. Use **Undo** to reverse an accepted edit in the current draft.

The same check handles some forms of “meet you” and “see them” after “look forward to”. It skips quoted text and avoids guessing when a capitalized word may be a name. Both editors have regression cases for 104 common misspellings. These are targeted suggestions and can miss valid corrections.

## Longer drafts

Browser Write 1.0.2 and desktop Write use the same 36,000-unit limit. The browser can show up to 500 suggestions and the desktop up to 100 at once. Paste plain text instead of dropping files or text on the editor. A rejected paste or selection leaves the current draft intact.
