# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['olive.py'],
    pathex=['./'],
    binaries=[],
    datas=[
        ('yacpdb/resources', 'yacpdb/resources'),
        ('yacpdb/schemas', 'yacpdb/schemas'),
        ('yacpdb/indexer/indexer.md', 'yacpdb/indexer'),
        ('yacpdb/ocr_models', 'yacpdb/ocr_models'),
    ],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
# Olive uses still-image processing and DNN inference, not video decoding.
# Keep OpenCV's standard loader hook; omit only its optional FFmpeg DLL.
a.binaries = [
    entry for entry in a.binaries
    if not entry[0].replace('\\', '/').rsplit('/', 1)[-1].lower().startswith('opencv_videoio_ffmpeg')
]
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='olive',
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
    icon=['resources\\icons\\olive.ico'],
)

