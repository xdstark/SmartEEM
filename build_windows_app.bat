@echo off
setlocal EnableExtensions EnableDelayedExpansion

cd /d %~dp0

set "USE_CURRENT_ENV=%USE_CURRENT_ENV%"
set "USE_CN_PYPI=%USE_CN_PYPI%"
set "USE_CN_NPM=%USE_CN_NPM%"
set "SKIP_FRONTEND_BUILD=%SKIP_FRONTEND_BUILD%"
set "PYTHON_EXE=%PYTHON_EXE%"
set "PYI_CONFIG_DIR=%CD%\.pyinstaller-cache"
set "PIP_INSTALL_ARGS="
set "NPM_INSTALL_ARGS="

if "%USE_CN_PYPI%"=="1" (
    echo Use Tsinghua PyPI mirror for packaging dependencies...
    set "PIP_INSTALL_ARGS=-i https://pypi.tuna.tsinghua.edu.cn/simple --trusted-host pypi.tuna.tsinghua.edu.cn"
)

if "%USE_CN_NPM%"=="1" (
    echo Use npmmirror registry for frontend dependencies...
    set "NPM_INSTALL_ARGS=--registry=https://registry.npmmirror.com"
)

if not defined PYTHON_EXE (
    py -3.11 -c "import sys" >nul 2>&1
    if not errorlevel 1 set "PYTHON_EXE=py -3.11"
)

if not defined PYTHON_EXE (
    python -c "import sys" >nul 2>&1
    if not errorlevel 1 set "PYTHON_EXE=python"
)

if not defined PYTHON_EXE (
    py -c "import sys" >nul 2>&1
    if not errorlevel 1 set "PYTHON_EXE=py"
)

if not defined PYTHON_EXE (
    echo No suitable Python interpreter found.
    echo Install Python 3.11 or set PYTHON_EXE manually, for example:
    echo   set PYTHON_EXE=py -3.11
    echo   build_windows_app.bat
    exit /b 1
)

for /f "delims=" %%V in ('%PYTHON_EXE% -c "import sys; print(str(sys.version_info[0])+'.'+str(sys.version_info[1]))"') do set "PYTHON_VERSION=%%V"
if not "%PYTHON_VERSION%"=="3.11" (
    echo Warning: SmartEEM packaging is tested with Python 3.11, but %PYTHON_EXE% reports Python %PYTHON_VERSION%.
)

if not exist "%PYI_CONFIG_DIR%" mkdir "%PYI_CONFIG_DIR%"
set "PYINSTALLER_CONFIG_DIR=%PYI_CONFIG_DIR%"

if "%USE_CURRENT_ENV%"=="1" (
    echo [1/6] Use current Python environment...
    %PYTHON_EXE% -c "import PyInstaller, PIL" >nul 2>&1
    if errorlevel 1 (
        echo Current environment is missing PyInstaller or Pillow.
        echo Install requirements-packaging.txt first or run without USE_CURRENT_ENV=1.
        exit /b 1
    )
    set "RUN_PYTHON=%PYTHON_EXE%"
) else (
    echo [1/6] Create virtual environment if needed...
    if not exist .venv-packaging (
        %PYTHON_EXE% -m venv .venv-packaging
        if errorlevel 1 (
            echo Failed to create packaging virtual environment with %PYTHON_EXE%.
            exit /b 1
        )
    )

    call .venv-packaging\Scripts\activate
    if errorlevel 1 exit /b 1

    set "RUN_PYTHON=python"

    echo [2/6] Install packaging dependencies...
    !RUN_PYTHON! -m pip install --upgrade pip !PIP_INSTALL_ARGS!
    if errorlevel 1 exit /b 1
    !RUN_PYTHON! -m pip install -r requirements-packaging.txt !PIP_INSTALL_ARGS!
    if errorlevel 1 exit /b 1
)

echo [3/6] Generate application icons...
!RUN_PYTHON! src\tools\generate_app_icon.py
if errorlevel 1 exit /b 1

if not "%SKIP_FRONTEND_BUILD%"=="1" (
    echo [4/6] Build frontend...
    cd src\frontend
    for /f "delims=" %%V in ('node -v 2^>nul') do set "NODE_VERSION=%%V"
    for /f "delims=" %%V in ('npm -v 2^>nul') do set "NPM_VERSION=%%V"
    if not defined NODE_VERSION (
        echo Node.js was not found in PATH.
        exit /b 1
    )
    if not defined NPM_VERSION (
        echo npm was not found in PATH.
        exit /b 1
    )
    echo Node version: !NODE_VERSION!
    echo npm version: !NPM_VERSION!
    echo SmartEEM frontend build is validated with Node.js 20 LTS and npm 10.x. Other versions may work but are not guaranteed.
    call npm ci !NPM_INSTALL_ARGS!
    if errorlevel 1 exit /b 1
    call npm run build
    if errorlevel 1 exit /b 1
    cd ..\..
) else (
    echo [4/6] Check frontend bundle...
    if not exist src\frontend\dist\index.html (
        echo src\frontend\dist\index.html was not found.
        echo SKIP_FRONTEND_BUILD=1 was set, so the script expected an existing frontend build.
        echo Either remove SKIP_FRONTEND_BUILD and rerun for one-click packaging,
        echo or build the frontend manually first:
        echo   cd src\frontend
        echo   npm ci
        echo   npm run build
        echo   cd ..\..
        exit /b 1
    )
)

echo [5/6] Build standalone Windows app...
!RUN_PYTHON! -m PyInstaller --noconfirm --clean src\SmartEEM.spec
if errorlevel 1 exit /b 1

echo [6/6] Done.
echo Output: %cd%\dist\SmartEEM\SmartEEM.exe

endlocal
