# SmartEEM Standalone App Packaging

This document explains how to package SmartEEM as a standalone desktop application from the source repository.

## General Notes

- packaging must be performed on the target operating system
- cross-compilation is not supported in this repository
- the packaged desktop app still runs the local SmartEEM backend and serves the bundled frontend internally
- the runtime source tree now lives under [`src/`](src), but the packaging entry scripts remain at the repository root

## Files Used for Packaging

- [`src/SmartEEM.spec`](src/SmartEEM.spec)
- [`requirements-packaging.txt`](requirements-packaging.txt)
- [`src/tools/generate_app_icon.py`](src/tools/generate_app_icon.py)
- [`build_macos_app.sh`](build_macos_app.sh)
- [`build_windows_app.bat`](build_windows_app.bat)
- [`build_linux_app.sh`](build_linux_app.sh)

## Prerequisites

- Python `3.11`
- Node.js `20 LTS`
- `npm 10.x`

## macOS

```bash
./build_macos_app.sh
```

Output:

```text
dist/SmartEEM.app
```

Notes:

- the generated result is a standard macOS `.app` bundle
- the application is unsigned by default
- on first launch, use Finder `Open` if Gatekeeper blocks the app

## Windows

```bat
build_windows_app.bat
```

Output:

```text
dist\SmartEEM\SmartEEM.exe
```

Notes:

- the Windows output is a `onedir` bundle
- distribute the whole `dist\SmartEEM` directory
- the script builds the frontend in `src\frontend` before invoking PyInstaller
- set `SKIP_FRONTEND_BUILD=1` only if `src\frontend\dist` already exists

## Linux

```bash
./build_linux_app.sh
```

Output:

```text
dist/SmartEEM/SmartEEM
```

Notes:

- Linux portability depends on the target runtime environment
- build on the same Linux family and architecture you intend to distribute to

## Internal Workflow

The packaging scripts now perform the following steps:

1. create or reuse a packaging Python environment
2. install `requirements-packaging.txt`
3. generate packaging icons into `src/assets/`
4. build the frontend in `src/frontend/`
5. run PyInstaller with `src/SmartEEM.spec`

## Common Problems

### `src/frontend/dist` does not exist

Build the frontend manually:

```bash
cd src/frontend
npm ci
npm run build
cd ../..
```

### `pyinstaller` is missing

Install packaging dependencies:

```bash
pip install -r requirements-packaging.txt
```

### The packaged app starts but shows no interface

Verify that the packaged output contains:

```text
frontend_dist/index.html
frontend_dist/assets/
```
