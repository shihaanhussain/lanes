# Install help

The [front page](../README.md#get-lanes) has the normal install. This page covers everything else.

## Which way is mine?

| Your PC | Use |
|---|---|
| Not sure, or Windows said "Smart App Control blocked an app" | [The Python way](../README.md#the-python-way) |
| You already have Lanes | [Update or repair](../README.md#update-repair-or-uninstall) |
| Smart App Control is off and you want to double-click | [The Setup file](#the-setup-file) |
| Python is already there | [The Python way](../README.md#the-python-way), from step 2 |
| No administrator, or a work or school PC | [No administrator](#no-administrator) |
| No internet | [Without internet](#without-internet) |
| Snapdragon (ARM), Windows 10 or S mode | [Not supported or not tested](#not-supported-or-not-tested) |

To check Smart App Control: **Windows Security > App & browser control > Smart App Control settings**.

The brand of PC, processor or graphics card doesn't change anything here. Lanes looks at the hardware when it opens and shows what it can control.

## The Setup file

For PCs with Smart App Control off. No Python needed.

1. Open [Releases](https://github.com/shihaanhussain/lanes/releases/latest) and download `Lanes-Setup-<version>.exe`.
2. Open it and choose **Install**. If Lanes is already there, from version 1.55 on it offers **Update**, **Repair** and **Uninstall** instead.

Windows may say it doesn't know the publisher, because the file isn't signed yet. If Smart App Control blocks it, leave Smart App Control on and use the Python way. The Python way also gives you the newest version: the latest published Setup file can be older.

## No administrator

Lanes never needs one to install. If Python asks for one, install it for your account only, then carry on from step 2:

```powershell
winget install --id Python.Python.3.14 -e --source winget --scope user
```

A work or school PC can block new programs altogether. Only its IT team can allow Lanes there. Without an administrator, Lanes works, and the few tweaks that need one stay off.

## Without internet

On a PC with internet and Python 3.14, do steps 3 and 4, then collect the parts:

```powershell
py -3.14 -m pip download -r build\requirements.txt -d parts
```

Copy the whole `lanes-main` folder and the Python installer to the other PC. Install Python there, open a terminal in `lanes-main`, and run:

```powershell
py -3.14 -m pip install --no-index --find-links parts -r build\requirements.txt
py -3.14 -B build\install_runtime.py
```

## If something goes wrong

| What you see | What to do |
|---|---|
| `py is not recognized` | Close the terminal and open a new one. Still there? Install Python again from step 1. |
| `No suitable Python runtime found` | You have a different Python. Do step 1. |
| `winget is not recognized` | Update **App Installer** in the Microsoft Store, or get Python from python.org. |
| `Smart App Control blocked an app` | You opened the Setup file or `Lanes.exe`. Use the Python way. |
| `No such file or directory: build\requirements.txt` | You're in the wrong folder. Run the last line of step 3 again. |
| Lanes asks for WebView2 | Install Microsoft's free [WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/) (Evergreen). Windows 11 normally has it. |
| `The update signature is invalid` | Nothing was installed. Get the file again from [Releases](https://github.com/shihaanhussain/lanes/releases/latest). |
| Lanes asks to refresh its administrator helper | Normal after an update if you use the tweaks that need an administrator. They wait until you say yes. |
| Old screens after an update | Press **Quit** in Lanes and open it again. |

Still stuck? [Open an issue](https://github.com/shihaanhussain/lanes/issues) with the message you saw. Leave out personal details.

## Not supported or not tested

- **Windows 10:** not supported.
- **Windows 11 in S mode:** only runs Store apps, so Lanes can't install.
- **Snapdragon and other ARM PCs:** not tested. Hardware controls may be missing.
- **AMD and Intel graphics:** Lanes has support for them, but it's been tried on NVIDIA PCs only.
