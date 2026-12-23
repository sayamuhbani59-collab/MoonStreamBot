# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller-Spec fuer MoonStreamBot (--onefile)."""
from pathlib import Path

HERE = Path(SPECPATH).resolve()

datas = [
    (str(HERE / 'resources' / 'stream_cloudflare'), 'resources/stream_cloudflare'),
    (str(HERE / 'resources' / 'moonlight'), 'resources/moonlight'),
    (str(HERE / 'resources' / 'ort'), 'resources/ort'),
]

hiddenimports = [
    'discord',
    'discord.ext.commands',
    'win32crypt',
    'win32timezone',
    'win32clipboard',
    'PIL.ImageGrab',
    'PIL.Image',
    'psutil',
    'sounddevice',
    'soundfile',
    'cv2',
    'mss',
    'mss.tools',
    'mss.windows',
    'pycaw',
    'pycaw.pycaw',
    'pycaw.api',
    'pycaw.api.audioclient',
    'pycaw.api.audiopolicy',
    'pycaw.api.endpointvolume',
    'pycaw.api.mmdeviceapi',
    'comtypes',
    'comtypes.stream',
    'comtypes.gen',
    'numpy',
]

a = Analysis(
    [str(HERE / 'launcher.py')],
    pathex=[str(HERE)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'unittest', 'pydoc_data'],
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
    name='MoonStreamBot',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
