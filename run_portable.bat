@echo off
setlocal
cd /d "%~dp0"

if exist "%~dp0portable_python\python.exe" (
    echo [Sales DM Copilot] Launching with Portable Python...
    "%~dp0portable_python\python.exe" -m streamlit run src/app.py
) else (
    echo [Sales DM Copilot] portable_python not found. Falling back to system python...
    python -m streamlit run src/app.py
)
endlocal
