# -*- mode: python ; coding: utf-8 -*-
import sys
from PyInstaller.utils.hooks import collect_data_files
from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable,
                                                 VarFileInfo, VarStruct, VSVersionInfo)

sys.path.insert(0, SPECPATH)
from grabby import __version__

numbers = tuple(int(n) for n in __version__.split('.')) + (0,)
version = VSVersionInfo(
    ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
    kids=[StringFileInfo([StringTable('041604B0', [
              StringStruct('FileDescription', 'Grabby'), StringStruct('ProductName', 'Grabby'),
              StringStruct('FileVersion', __version__), StringStruct('ProductVersion', __version__),
              StringStruct('OriginalFilename', 'Grabby.exe'), StringStruct('LegalCopyright', 'MIT License')])]),
          VarFileInfo([VarStruct('Translation', [0x0416, 1200])])])

a = Analysis(['main.py'], pathex=[], binaries=[],
             datas=[('ui', 'ui'), ('licenses', 'licenses')] + collect_data_files('webview'),
             hiddenimports=['webview.platforms.edgechromium', 'webview.platforms.winforms'],
             hookspath=[], hooksconfig={}, runtime_hooks=[],
             excludes=['PyQt5', 'PyQt6', 'PySide2', 'PySide6'], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='Grabby', debug=False,
          bootloader_ignore_signals=False, strip=False, upx=False, console=False,
          icon='ui/grabby.ico', version=version)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='Grabby')
