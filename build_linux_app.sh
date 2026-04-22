#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

if [ -z "${PYTHON_BIN:-}" ]; then
  for candidate in python3.11 python3 python; do
    if command -v "$candidate" >/dev/null 2>&1; then
      PYTHON_BIN="$candidate"
      break
    fi
  done
fi

if [ -z "${PYTHON_BIN:-}" ]; then
  echo "No suitable Python interpreter was found."
  exit 1
fi

VENV_DIR=".venv-packaging"
USE_CURRENT_ENV="${USE_CURRENT_ENV:-0}"
PYI_CONFIG_DIR="${PYI_CONFIG_DIR:-$(pwd)/.pyinstaller-cache}"

PYTHON_VERSION="$("$PYTHON_BIN" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
if [ "$PYTHON_VERSION" != "3.11" ]; then
  echo "Warning: SmartEEM packaging is tested with Python 3.11, but $PYTHON_BIN reports Python $PYTHON_VERSION."
fi

mkdir -p "$PYI_CONFIG_DIR"
export PYINSTALLER_CONFIG_DIR="$PYI_CONFIG_DIR"

if [ "$USE_CURRENT_ENV" = "1" ]; then
  echo "[1/6] Use current Python environment..."
  if ! "$PYTHON_BIN" -c "import PyInstaller, PIL" >/dev/null 2>&1; then
    echo "Current environment is missing PyInstaller or Pillow."
    echo "Install requirements-packaging.txt first or run without USE_CURRENT_ENV=1."
    exit 1
  fi
  RUN_PYTHON="$PYTHON_BIN"
else
  echo "[1/6] Create virtual environment if needed..."
  if [ ! -d "$VENV_DIR" ]; then
    "$PYTHON_BIN" -m venv "$VENV_DIR"
  fi

  source "$VENV_DIR/bin/activate"
  RUN_PYTHON="python"

  echo "[2/6] Install packaging dependencies..."
  python -m pip install --upgrade pip
  pip install -r requirements-packaging.txt
fi

echo "[3/6] Generate application icons..."
"$RUN_PYTHON" src/tools/generate_app_icon.py

echo "[4/6] Build frontend..."
cd src/frontend
npm ci
npm run build
cd ../..

echo "[5/6] Build standalone Linux app..."
"$RUN_PYTHON" -m PyInstaller --noconfirm --clean src/SmartEEM.spec

echo "[6/6] Done."
echo "Output: $(pwd)/dist/SmartEEM/SmartEEM"
