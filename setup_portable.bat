@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

set "PY_DIR=%~dp0portable_python"
set "PY_ZIP=%~dp0portable_python.zip"
set "GET_PIP=%~dp0get-pip.py"
set "PY_URL=https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip"
set "PIP_URL=https://bootstrap.pypa.io/get-pip.py"

if exist "%PY_DIR%\python.exe" (
    echo [INFO] portable_python already exists. Installing/updating dependencies...
    "%PY_DIR%\python.exe" -m pip install --upgrade pip -r requirements.txt
    goto :done
)

echo [1/4] Downloading Python 3.12.10 Windows Embeddable Package...
powershell -NoProfile -Command "Invoke-WebRequest -Uri '%PY_URL%' -OutFile '%PY_ZIP%'"
if errorlevel 1 (
    echo [ERROR] Failed to download Python embeddable zip.
    exit /b 1
)

echo [2/4] Extracting to portable_python\ ...
powershell -NoProfile -Command "Expand-Archive -Path '%PY_ZIP%' -DestinationPath '%PY_DIR%' -Force"
del "%PY_ZIP%" 2>nul

echo [3/4] Enabling site-packages in python312._pth ...
powershell -NoProfile -Command "$pth='%PY_DIR%\python312._pth'; (Get-Content $pth) -replace '^#import site','import site' | Set-Content $pth"
echo ..>> "%PY_DIR%\python312._pth"

echo [4/4] Installing pip and project requirements...
powershell -NoProfile -Command "Invoke-WebRequest -Uri '%PIP_URL%' -OutFile '%GET_PIP%'"
"%PY_DIR%\python.exe" "%GET_PIP%" --no-warn-script-location
del "%GET_PIP%" 2>nul
"%PY_DIR%\python.exe" -m pip install --no-warn-script-location -r requirements.txt

:done
if errorlevel 1 (
    echo [ERROR] Portable setup failed.
    exit /b 1
)
echo [OK] Portable Python environment is ready. Run run_portable.bat to launch.
endlocal
