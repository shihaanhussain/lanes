@echo off
setlocal
set "PY=%LOCALAPPDATA%\Programs\Python\Python314\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" -B "%~dp0install_runtime.py"
if errorlevel 1 (
    echo.
    echo Lanes installation failed. Press any key to close.
    pause >nul
    exit /b 1
)
echo.
echo Lanes 1.47.0 installed cleanly via signed Python runtime.
echo Updated Desktop\Lanes.lnk, Start Menu\Lanes.lnk, and Settings ^> Apps (1.40.0 backup kept).
exit /b 0
