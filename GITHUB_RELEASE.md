# SmartEEM v1.0.0

SmartEEM is a browser-based desktop workbench for post-processing fluorescence excitation-emission matrix (EEM) datasets. It integrates fluorescence indices, Coble peaks, FRI, PARAFAC, PCA, HCA, Stern-Volmer analysis, ML-ready export, reporting, and an optional AI copilot in one environment.

## Release Contents

- prebuilt macOS desktop application
- prebuilt Windows desktop application
- source repository for users who want to build from source

## Prebuilt Apps

If you do not want to compile SmartEEM yourself, use the GitHub Release assets for macOS or Windows.

Notes:

- the macOS application may be unsigned
- the Windows package should be distributed as a full folder, not only as the `.exe`

## Source Build

For source builds, see [`README.md`](README.md).

Important source-path note:

- the repository source tree is organized under `src/`
- build the frontend in `src/frontend`
- launch from source with `python src/run_desktop.py`

## Troubleshooting

- if you are running from source, make sure `src/frontend/dist` exists before launching `python src/run_desktop.py`
- runtime logs are written to the platform log directory or a system temporary fallback location

## License

SmartEEM is distributed under the MIT License. See [`LICENSE.txt`](LICENSE.txt).
