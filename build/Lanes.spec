# -*- mode: python ; coding: utf-8 -*-


from pathlib import Path
src = Path(SPECPATH).parent
vendor = src / 'audio_vendor'
licences = [(str(file), 'licenses/'+file.parents[1].name) for file in vendor.glob('*.dist-info/licenses/LICENSE*')]
a = Analysis(
    [str(src / 'lanes_app.pyw')],
    pathex=[str(vendor), str(src)],
    binaries=[],
    datas=licences+[(str(f),str(f.parent.relative_to(vendor))) for f in vendor.rglob("*.pywinrt")]+[(str(src / 'rawaccel.ps1'), '.'), (str(src / 'lanes.ico'), '.'), (str(src / 'lanes.png'), '.'), (str(src / 'tools/PresentMon.exe'), 'tools'), (str(src / 'web'), 'web'), (str(src / 'rawaccel'), 'rawaccel'), (str(src / 'browser'), 'browser')],
    hiddenimports=['quick','winrt.windows.foundation','winrt.windows.foundation.collections','winrt.windows.storage.streams','controls','system_tools','weather','shots','recorder','filer','convert','apphub','torrents','phone','aihelp','proxies','qr','nextup','oldoffice', 'papers', 'filekit','sound_modes','polling','pycaw.utils','pycaw.pycaw','comtypes', 'lanes', 'vibrance', 'tweaks', 'gpu', 'pystray._win32', 'PIL.Image', 'updater', 'store', 'hw', 'startup', 'cleaner', 'checkup', 'monitors', 'mousecurve', 'gamescreen', 'storage', 'disks', 'battery', 'modelook', 'temps', 'netuse', 'events', 'installed', 'dupes', 'tobin', 'junk', 'leftovers', 'storeapps', 'finder', 'ramkeep', 'winapps', 'filedl', 'dltools', 'tune', 'boxes', 'tidy', 'cli', 'appreport','pagecache','reddit','siteview','speed','browserlink', 'lanelook', 'tkinter', 'fetch', 'pypdf', 'yt_dlp', 'yt_dlp_ejs', 'mousedpi', 'machine', 'ai_launch', 'pc_report', 'webview', 'webview.platforms.winforms', 'clr', 'hardware_controls', 'mouse_prog', 'audio_dsp', 'gpu_vendors', 'native_tray', 'service_cleanup', 'ai_manager'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='Lanes',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=[str(src / 'lanes.ico')],
)

