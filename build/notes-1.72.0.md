# Lanes 1.72.0 release candidate

## Changes

- Home lets the Road lights rest after ten seconds. When you close to the tray, Lanes tells the page it is hidden, pauses it after three seconds and releases it after ten idle minutes. Open questions, pending replies, drafts and active work can delay this.
- Refresh rate uses a timed trial. Lanes reads the setting back and remembers how to recover after an interruption. Reconnecting a display cannot turn an expired trial into a permanent change.
- Game measurements and mouse curves follow the foreground game. A custom work trigger alone no longer counts as a game.
- Windows can ask for administrator permission when you explicitly remove an orphan service or set up supported Equalizer APO files. You can detach microphone processing. Automatic mode EQ requires a writable configuration folder.
- Phone transfers handle a delayed request body without losing the refusal. Internet-origin marks now follow supported media downloads on Windows filesystems that provide them.
- The updater trusts the current and recovery verification keys. Lanes update signatures and Windows publisher certificates are separate.

## Updating

Lanes backs up its database before upgrading. Session history stays unlimited unless you choose a limit. Refresh the administrator helper when prompted if you use elevated controls. Those controls wait until the helper matches your installed version.
