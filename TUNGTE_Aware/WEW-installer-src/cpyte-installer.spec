# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the Cpyte Ecosystem Installer.

Why a spec file (instead of a plain `pyinstaller ... app.py` command):

* PyInstaller bundles the C libraries it resolves on the *build* machine.
  The GitHub runners ship an older `libfontconfig` than newer target distros
  (Bazzite/Fedora 45 use `<const xsi:nil>`, which older fontconfig releases
  reject), so the packaged app spammed "invalid attribute 'xsi:nil'" warnings
  for every `/etc/fonts/conf.d` file on those systems.
* We therefore drop the bundled `libfontconfig` and let the host's copy parse
  the host's configuration. The fontconfig ABI is stable, so this is safe.

Build: `pyinstaller --noconfirm cpyte-installer.spec`
"""

from PyInstaller.utils.hooks import collect_all

datas, binaries, hiddenimports = collect_all("installer")

a = Analysis(
    ["installer/app.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

# Use the target machine's fontconfig instead of the build machine's.
_DROP_BINARY_TOKENS = ("fontconfig",)
a.binaries = [
    entry
    for entry in a.binaries
    if not any(tok in entry[0].lower() for tok in _DROP_BINARY_TOKENS)
]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="cpyte-installer",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
)
