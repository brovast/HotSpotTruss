# -*- mode: python ; coding: utf-8 -*-

import os

# 获取项目根目录
project_root = os.path.dirname(os.path.abspath(SPEC))

a = Analysis(
    ['src\\main.py'],
    pathex=[project_root],
    binaries=[('D:\\software\\miniforge3\\envs\\pyansys-reader\\Lib\\site-packages\\vtk.libs\\*.dll', '.')],
    datas=[
        ('src/resources/icons/app_icon.ico', 'resources/icons/'),
        ('src/resources/style1.qss', 'resources/'),
        ('src/resources/', 'resources/'),
    ],
    hiddenimports=['vtkmodules.all', 'vtk'],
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
    name='HotSpotTruss_v1.0.6',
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
    icon='src/resources/icons/app_icon.ico'
)
