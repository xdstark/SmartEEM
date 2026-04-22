# -*- mode: python ; coding: utf-8 -*-

import json
from pathlib import Path
import sys

from PyInstaller.utils.hooks import collect_submodules

project_root = Path(SPECPATH)
assets_dir = project_root / "assets"
icon_ico = assets_dir / "SmartEEM.ico"
icon_icns = assets_dir / "SmartEEM.icns"
package_json = project_root / "frontend" / "package.json"
app_version = "1.0.0"

if package_json.exists():
    app_version = json.loads(package_json.read_text(encoding="utf-8")).get("version", app_version)

datas = []
binaries = []
hiddenimports = [
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets.auto",
] + collect_submodules("tensorly.backend") + collect_submodules("tensorly.tenalg") + collect_submodules(
    "tensorly.contrib.sparse.backend"
)

frontend_dist = project_root / "frontend" / "dist"
if frontend_dist.exists():
    datas.append((str(frontend_dist), "frontend_dist"))
else:
    raise SystemExit(
        "src/frontend/dist does not exist. Run 'npm ci' and 'npm run build' in the src/frontend directory first."
    )

a = Analysis(
    ["run_desktop.py"],
    pathex=[str(project_root)],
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
    name="SmartEEM",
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
    icon=str(icon_ico) if icon_ico.exists() else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="SmartEEM",
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="SmartEEM.app",
        icon=str(icon_icns) if icon_icns.exists() else None,
        bundle_identifier="org.smarteem.app",
        info_plist={
            "CFBundleShortVersionString": app_version,
            "CFBundleVersion": app_version,
            "NSHighResolutionCapable": True,
        },
    )
