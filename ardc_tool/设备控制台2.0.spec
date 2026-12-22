# -*- mode: python ; coding: utf-8 -*-
import os
from PyInstaller.utils.hooks import collect_submodules

hiddenimports = ['serial', 'tftpy']
hiddenimports += collect_submodules('serial')
hiddenimports += collect_submodules('tftpy')


a = Analysis(
    ['app.py'],
    pathex=[],
    binaries=[],
    datas=[('platform-tools', 'platform-tools'), ('scrcpy', 'scrcpy'),
           ('mars_xlog_decoder', 'mars_xlog_decoder')],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)

# PyInstaller 会把 datas 里的工具（scrcpy/mars_xlog_decoder）当作二进制做依赖分析，
# 把它们的 DLL 又复制一份到 _internal 根目录（约 30MB 重复）。这些工具进程都是
# 以自身目录为工作目录启动、从自身目录加载 DLL，根目录副本无意义，予以剔除。
_TOOL_DIRS = ('scrcpy', 'mars_xlog_decoder')
_tool_names = set()
for _d in _TOOL_DIRS:
    if os.path.isdir(_d):
        for _dp, _dn, _fn in os.walk(_d):
            for _f in _fn:
                _tool_names.add(_f.lower())
_KEEP_ROOT = ('vcruntime', 'msvcp', 'api-ms-')
a.binaries = [
    b for b in a.binaries
    if not (
        os.sep not in b[0]
        and b[0].lower() in _tool_names
        and not b[0].lower().startswith(_KEEP_ROOT)
    )
]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='设备控制台2.0',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='设备控制台2.0',
)
