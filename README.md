# Lanes

> **Windows 11 only.** There is no Mac or Linux version.

**A free, open-source app that sets up your PC for what you're doing, then puts your settings back when you stop.**

![Lanes' Home screen: Gaming mode off, then on](docs/lanes-home.gif)

<sub>Home, with sample readings.</sub>

Say you start a game. Lanes can notice, pause the heavy apps in the background, free up memory, switch to the fastest power plan and turn on Do Not Disturb. When you close the game, your settings go back to how they were.

There are 15 modes like that, for coding, rendering, streaming, meetings, battery saving and more, and you can make your own.

[**Get Lanes**](#get-lanes) · [Everything it does](docs/FEATURES.md) · [Install help](docs/INSTALL.md) · [Privacy](#privacy) · [Report a problem](https://github.com/shihaanhussain/lanes/issues)

## What you can do with it

- **Check that a mode helped.** Baseline mode measures your frame rate and changes nothing, so you can compare it with Gaming.
- **Safe with anti-cheat.** Nothing is injected into games and Lanes adds no kernel driver of its own. Vanguard, FACEIT, EAC and BattlEye are left alone.
- **Control your hardware.** Fan curves, laptop charge limits, mouse acceleration, monitor refresh rate and an equalizer, where your PC supports them.
- **Do everyday jobs in one app.** Find files, download, convert, take screenshots, record the screen, clean up a drive, and send files to your phone.
- **Undo.** Lanes changes Windows settings only when you choose it, and puts them back where Windows allows it. If Lanes crashes, a watcher restores what was paused or changed.

[See everything it does](docs/FEATURES.md)

## Get Lanes

You need **64-bit Windows 11**. Lanes installs for your account only and doesn't need an administrator.

| Install | Good to know |
|---|---|
| **[With Python](#the-python-way)** | Five steps to paste. Gives you the newest version, and works where Windows blocks the Setup file. |
| **[Setup file](https://github.com/shihaanhussain/lanes/releases/latest)** | Double-click `Lanes-Setup-<version>.exe`. No Python needed, and it also updates, repairs or uninstalls Lanes. It can be a little older than the Python way. |

The Setup file isn't signed yet, so Smart App Control blocks it on some PCs. If that happens, leave Smart App Control on and use Python. Windows trusts the signed Python that runs Lanes, so nothing in Windows' security has to be turned off.

### The Python way

Open **Terminal** or **PowerShell** from the Start menu. Paste one block at a time and wait for it to finish.

**1. Get Python**, from python.org through Windows' own installer:

```powershell
winget install --id Python.Python.3.14 -e --source winget
```

Close the window and open a new one, so Windows finds Python. No `winget`? Download Python 3.14 (64-bit) from [python.org](https://www.python.org/downloads/windows/).

**2. Check it's there.** This should print `Python 3.14` and a number:

```powershell
py -3.14 --version
```

**3. Download Lanes and unpack it:**

```powershell
cd $HOME\Downloads
curl.exe -L -o lanes.zip https://github.com/shihaanhussain/lanes/archive/refs/heads/main.zip
Expand-Archive lanes.zip -DestinationPath lanes-source -Force
cd lanes-source\lanes-main
```

**4. Get the parts Lanes uses:**

```powershell
py -3.14 -m pip install -r build\requirements.txt
```

**5. Install:**

```powershell
py -3.14 -B build\install_runtime.py
```

Open **Lanes** from the Desktop or the Start menu. You can delete `lanes.zip` and `lanes-source` from Downloads. Keep Python: Lanes needs it.

<details><summary>With Git instead of the zip (step 3)</summary>

```powershell
git clone https://github.com/shihaanhussain/lanes.git
cd lanes
```
</details>

### Update, repair or uninstall

Press **Quit** in Lanes first (the X only hides it). Your modes and settings are kept.

**Update or repair with Python:** do steps 3, 4 and 5 again.

**Update or repair with the Setup file:** download the [newest one](https://github.com/shihaanhussain/lanes/releases/latest), open it and choose **Update** or **Repair**.

**Uninstall:** press **Quit** in Lanes, then open **Settings > Apps > Installed apps > Lanes > Uninstall**. Your settings stay in the `.lanes` folder in your user folder. Delete that folder to remove them too.

**No administrator, no internet, or an error message?** See [Install help](docs/INSTALL.md).

## Help improve Lanes

Found a bug, or have an idea? [Open an issue](https://github.com/shihaanhussain/lanes/issues). It helps to know which PC you have: so far Lanes has been tried on NVIDIA graphics only, so reports from AMD, Intel and Snapdragon PCs are especially useful.

<details><summary><b>Build and test from source</b></summary>

Build the download with Python included: `python -B build/make_bundle.py`. Signing through [SignPath Foundation](https://signpath.org) is prepared in [`.github/workflows/build-and-sign.yml`](.github/workflows/build-and-sign.yml).

```powershell
# Run the isolated Python source test suites (add --all for the ones that read this PC)
python -B tests/run_checks.py

# Run JS syntax checks and network watcher unit tests
node --check web/app.js
node --check web/controls_v2.js
node tests/network_watch_test.cjs

# Run full live WebView2 end-to-end self-test (uses throwaway temp profile)
pythonw -B lanes_app.pyw --selftest report.json
```

</details>

## Recover an interrupted download

In **Downloads**, choose **Resume** or **Try again**. Lanes carries on from the saved bytes when the site
confirms the same file version (a strong ETag, or a Last-Modified date) and the same size, and checks that every
piece it gets back is the piece it asked for. Saved bytes that were damaged on the drive are fetched again. If the old link has run out, **New link** carries on the same way.

If the site says the file changed, Lanes keeps what you have and offers **Start a fresh copy**, which downloads
again beside it. A site that can't resume starts again from 0. Use **Check** on a finished download to compare it locally
with a checksum from its publisher. Paste one MD5, SHA-1, SHA-256, SHA-384 or SHA-512 digest, or paste a checksum list
of up to 65,536 characters with one line per file. Use two spaces between the digest and filename, or a space and an
asterisk. In a list, exactly one entry must match the saved filename, including case. If you renamed the download,
paste just its digest. A match confirms the file agrees with what you pasted.

## Privacy

Lanes has no account, adverts or usage tracking, and nothing about you or your PC is sent to its makers.

Lanes connects to the internet by itself for one thing: at start and every 6 hours it asks GitHub whether a newer version is out. GitHub sees your IP address, as with any visit. Nothing is installed until you choose to, and since 1.71.0 Lanes refuses an update that doesn't carry Lanes' own signature.

Everything else goes out only when you use or switch on that feature:

- **Downloads, torrents and proxies** connect to the sites, people and servers you pick. In a torrent, others sharing the same file can see your IP address.
- **Weather** sends the town you type to Open-Meteo.
- **Speed test** uses Cloudflare (speed.cloudflare.com, and stun.cloudflare.com to count lost data). It sees your internet address, as any website does. The connection check uses microsoft.com.
- **Apps and drivers** ask winget, NVIDIA or your PC maker's site.
- **AI** gives an AI app only what you allow in Lanes. What that app then does with it is covered by its own privacy policy.

Lanes changes Windows settings only when you choose it, and Undo puts them back where Windows allows it. To remove Lanes, see [Update, repair or uninstall](#update-repair-or-uninstall).

## Code signing policy

There are two kinds of signature, and Lanes has one of them so far:

- **Lanes' own update signature: yes, since 1.71.0.** Lanes checks it before it installs an update.
- **A Windows publisher signature: not yet.** This is the one Windows looks for, so it may still warn about the Setup file or block it.

For the second, Lanes is preparing to ask SignPath Foundation for a free certificate for open source projects. Once it is accepted, this will apply:

Free code signing provided by [SignPath.io](https://about.signpath.io), certificate by [SignPath Foundation](https://signpath.org).

- Committer, reviewer and approver: [shihaanhussain](https://github.com/shihaanhussain)
- Only files built from this repository by its own GitHub build are signed, and each release is approved by hand.
- Privacy: see [Privacy](#privacy).

## License

MIT — see [`LICENSE`](LICENSE). The download also holds libtorrent (BSD) for Torrents, with [its own licence](build/libtorrent-license.txt).

Internet speed uses [Blip](https://picogeeks.com/tools/blip/) by Soumitri Pattnaik, copyright 2026, under the [MIT licence](web/blip-license.txt). The fonts for the styles (Inter, VT323, Chakra Petch, Source Serif 4, Archivo and Manrope) are under the [Open Font License](web/fonts).
