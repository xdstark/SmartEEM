# SmartEEM

SmartEEM is a browser-based workbench for post-processing fluorescence excitation-emission matrix (EEM) datasets. It combines fluorescence descriptors, PARAFAC, PCA, HCA, Stern-Volmer fitting, machine-learning export, reporting, and an optional AI copilot in one desktop-oriented application.

This repository is the source-code distribution of SmartEEM. To satisfy repository archival requirements, the application source code is organized under [`src/`](src), while documentation, licensing files, build scripts, and example data remain at the repository root.

## Purpose

SmartEEM is designed for researchers who need a reproducible environment for downstream EEM analysis after primary spectral preprocessing has already been completed.

Typical use cases include:

- batch calculation of fluorescence indices such as `FI`, `BIX`, `HIX`, Coble peaks, and `FRI`
- multi-component PARAFAC analysis with random starts, split-half validation, and `CORCONDIA`
- PCA and HCA in spectral mode or feature mode
- Stern-Volmer fitting from metadata-linked concentration series
- export of ML-ready feature tables, tensors, and starter artifacts
- optional AI-assisted interpretation with project-context injection

## Scope and Input Assumptions

SmartEEM expects **post-processed** EEM data. Blank subtraction, Raman normalization, inner-filter correction, and scatter handling should be finished upstream before importing data into SmartEEM.

Supported inputs:

- generic `CSV` / `TSV` / `TXT` tables with excitation wavelengths in the first row and emission wavelengths in the first column
- Horiba Aqualog `.dat`

Bundled example data:

- [`data/OrganicMicroPollutants_PARAFAC_model`](data/OrganicMicroPollutants_PARAFAC_model)

## Repository Layout

- [`README.md`](README.md): project overview, installation, usage, and publication notes
- [`LICENSE.txt`](LICENSE.txt): MIT license text required for archival submission
- [`LICENSE`](LICENSE): duplicate MIT license file kept for standard GitHub license detection
- [`src/backend`](src/backend): FastAPI API layer, workspace state, serialization, and in-app documentation payloads
- [`src/core`](src/core): loaders, preprocessing, analysis, persistence, report generation, and export workflows
- [`src/frontend`](src/frontend): Vue 3 + TypeScript frontend source
- [`src/run_desktop.py`](src/run_desktop.py): local launcher that serves the API and bundled frontend together
- [`src/SmartEEM.spec`](src/SmartEEM.spec): PyInstaller spec used for standalone desktop builds
- [`src/tools`](src/tools): helper utilities used during packaging
- [`data`](data): example dataset for demonstration and validation
- [`build_macos_app.sh`](build_macos_app.sh), [`build_windows_app.bat`](build_windows_app.bat), [`build_linux_app.sh`](build_linux_app.sh): root-level packaging entry points

## Quick Start

### Option 1: Use a prebuilt release

If you do **not** want to compile SmartEEM from source, download the prebuilt packages from GitHub Releases. GitHub Releases provide:

- a macOS desktop app bundle
- a Windows desktop build

Use the release artifacts when you only need to run the software and do not plan to modify the source code.

### Option 2: Run from source

#### Requirements

- Python `3.11`
- Node.js `20 LTS`
- `npm 10.x`

Moving the source code into `src/` does **not** change SmartEEM's dependencies, but it **does** change the source-build paths:

- frontend build directory is now `src/frontend`
- launcher path is now `src/run_desktop.py`
- PyInstaller spec path is now `src/SmartEEM.spec`

#### Clone the repository

```bash
git clone <your-repository-url>
cd SmartEEM
```

#### macOS

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cd src/frontend
npm ci
npm run build
cd ../..

python src/run_desktop.py
```

#### Windows

```powershell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt

cd src/frontend
npm ci
npm run build
cd ../..

python src/run_desktop.py
```

If PowerShell blocks activation, run:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
```

#### Ubuntu / Linux

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cd src/frontend
npm ci
npm run build
cd ../..

python src/run_desktop.py
```

After startup, SmartEEM is served locally at:

```text
http://127.0.0.1:8000
```

## Packaging Standalone Apps

Root-level packaging scripts remain unchanged as the public entry points, but they now build from the `src/` tree internally.

### macOS

```bash
./build_macos_app.sh
```

Output:

```text
dist/SmartEEM.app
```

### Windows

```bat
build_windows_app.bat
```

Output:

```text
dist\SmartEEM\SmartEEM.exe
```

Distribute the whole `dist\SmartEEM` folder, not only the `.exe`.

### Linux

```bash
./build_linux_app.sh
```

Output:

```text
dist/SmartEEM/SmartEEM
```

Detailed packaging notes are available in [`STANDALONE_APP_PACKAGING.md`](STANDALONE_APP_PACKAGING.md).

## Docker

The Dockerfile also follows the new `src/` layout internally. Build and run:

```bash
docker build -t smarteem .
docker run --rm -p 8000:8000 smarteem
```

## Optional AI Copilot

The AI copilot is optional and is **not** required for the main EEM workflow.

To use the AI panel inside SmartEEM:

1. enter your Doubao API key at runtime
2. enter the corresponding endpoint/model ID
3. optionally enable web search if that capability is available in your Doubao account

Privacy behavior in this repository version:

- API keys are requested at runtime only
- API keys are **not** written into exported `.smarteem` project files
- local attachment filesystem paths are **not** serialized into project files or frontend state

## Notes
Operational note:

- SmartEEM stores temporary caches and autosave data under the system temporary directory, not inside this repository
- exported project files may intentionally contain uploaded datasets, attachments, and analysis results, so review those files before sharing them externally

## Troubleshooting

### `src/frontend/dist` was not found

Build the frontend first:

```bash
cd src/frontend
npm ci
npm run build
cd ../..
```

### The source build installs but the application does not start

Check that:

- Python `3.11` is being used
- `pip install -r requirements.txt` completed successfully
- `npm run build` completed successfully inside `src/frontend`

### The AI copilot is unavailable

Check that:

- the API key is valid
- the endpoint/model ID is correct
- web search is enabled for the selected account if you expect web-assisted answers

## License

SmartEEM is distributed under the MIT License. See [`LICENSE.txt`](LICENSE.txt).
