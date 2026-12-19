# -*- mode: python ; coding: utf-8 -*-

import os
import sys

from PyInstaller.utils.hooks import collect_all, collect_submodules, copy_metadata

from version import __version__

datas = [('static', 'static'), ('templates', 'templates'), ('core', 'core')]
binaries = []
hiddenimports = [
    'uvicorn', 'uvicorn.logging', 'uvicorn.loops', 'uvicorn.loops.auto', 'uvicorn.loops.asyncio',
    'uvicorn.protocols', 'uvicorn.protocols.http', 'uvicorn.protocols.http.auto', 'uvicorn.protocols.http.h11_impl',
    'uvicorn.protocols.websockets', 'uvicorn.protocols.websockets.auto',
    'uvicorn.lifespan', 'uvicorn.lifespan.on', 'uvicorn.lifespan.off',
    'fastapi', 'starlette', 'starlette.routing', 'starlette.responses', 'starlette.middleware',
    'openpyxl', 'jinja2', 'pydantic', 'truststore', 'PIL', 'defusedxml', 'xlrd',
    'pypdf', 'pytesseract', 'multipart', 'python_multipart', 'version',
]

hiddenimports.extend(collect_submodules('core'))

for pkg in ('liteparse', 'reportlab', 'fitz', 'httpx', 'anyio', 'httpcore', 'certifi'):
    try:
        pkg_datas, pkg_bins, pkg_hidden = collect_all(pkg)
        datas.extend(pkg_datas)
        binaries.extend(pkg_bins)
        hiddenimports.extend(pkg_hidden)
    except Exception:
        pass

if sys.platform == 'darwin':
    try:
        pkg_datas, pkg_bins, pkg_hidden = collect_all('ocrmac')
        datas.extend(pkg_datas)
        binaries.extend(pkg_bins)
        hiddenimports.extend(pkg_hidden)
    except Exception:
        pass
    hiddenimports.extend(['Vision', 'Quartz', 'Foundation', 'AppKit', 'objc'])
elif sys.platform == 'win32':
    try:
        hiddenimports.extend(collect_submodules('winrt'))
    except Exception:
        pass
    for winrt_pkg in (
        'winrt-runtime',
        'winrt-Windows.Foundation',
        'winrt-Windows.Foundation.Collections',
        'winrt-Windows.Globalization',
        'winrt-Windows.Graphics.Imaging',
        'winrt-Windows.Media.Ocr',
        'winrt-Windows.Storage.Streams',
    ):
        try:
            datas.extend(copy_metadata(winrt_pkg))
        except Exception:
            pass

if os.path.isdir('models/ocria-nano'):
    datas.append(('models/ocria-nano', 'models/ocria-nano'))

a = Analysis(
    ['run.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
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
    [],
    exclude_binaries=True,
    name=f'API-5L-Pipe-v{__version__}',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='static/icon/app_icon.ico',
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name=f'API-5L-Pipe-v{__version__}',
)
app = BUNDLE(
    coll,
    name=f'API-5L-Pipe-v{__version__}.app',
    icon='static/icon/app_icon.icns',
    bundle_identifier='com.sledgehammer.api5lpipe',
)
