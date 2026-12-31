# Smart Profiles

Open **Smart Profiles** in **Modes** or **All tools**. Choose an existing mode, edit its preferences, and select **Preview changes**. The preview compares saved and proposed preferences. Turn the selected mode off and choose **Save for next start**. A mode uses the saved preferences when it next starts through the existing mode lifecycle. The editor starts with the mode’s existing choices, and a preview leaves them untouched.

| Preference | Options |
| --- | --- |
| Audio | Connected output and microphone, plus optional output volume. Changing the microphone clears its previous gain and mute overrides. |
| Mouse | An enabled onboard slot on a supported mouse. An existing Desktop control rule can be kept or cleared. Use **Mouse** to configure a Desktop DPI and polling-rate rule. |
| Power | An available Windows power plan or the mode default. |
| Display | An existing monitor look. A screen applies the look if it supports it. |
| Network | The existing mode setting for limiting background traffic. Upload caps require the existing Windows admin approval. |
| Apps | Executable names to prioritize while the mode runs. The mode engine excludes protected processes. |

The Smart Profiles editor creates no activation rules. Saving is local and takes effect on a subsequent mode start through the user’s existing activation choices. The same preferences appear in their existing Lanes panels. Mouse changes still use the FACEIT guard and the saved device identity. The mode engine keeps its existing undo records and recovery behavior across restarts.

Restoring a database preserves this PC’s Smart Profile choices for modes in the restored database and the existing undo records. These protections also cover Baseline and modes created in the advanced editor. Output volume, call routing, volume ceilings, output mute, power plan, display look, mouse rules, network limits and app priorities stay local. The backup cannot authorize these settings. A volume edit leaves your saved microphone and gain alone, even if the microphone is unplugged. Restored audio devices without a local selection remain inactive until you review and save them in the Audio panel. Local Smart Profile approvals for modes absent from the backup are cleared.

If the optional device events module is available, the editor lists its connected device labels. Device presence does not start modes. A preview validates selectable choices at the time it runs. Device availability, monitor support and admin approval are checked by the existing mode code at activation.

Run the isolated checks with `python -B tests/run_checks.py profiles220` and `node tests/profiles220.cjs`. The tests use synthetic modes, fake Windows adapters and temporary databases.
