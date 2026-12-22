@echo off
rem Build DeceiveIncServer.exe for Windows and Wine/Proton (single file, no console window)
setlocal
cd /d %~dp0

where python >nul 2>nul
if errorlevel 1 (
  echo Python was not found. Install Python 3 for Windows from python.org
  echo and tick "Add python.exe to PATH", then run this again.
  pause
  exit /b 1
)

python -c "import sys; raise SystemExit(0 if sys.platform == 'win32' else 1)"
if errorlevel 1 (
  echo This build must run on Windows.
  pause
  exit /b 1
)

python -m pip install --upgrade pyinstaller
if errorlevel 1 goto :failed

python -m PyInstaller --clean --onefile --windowed --name DeceiveIncServer deceive-windows.py
if errorlevel 1 goto :failed

echo.
echo Done: dist\DeceiveIncServer.exe
echo Share that one file. First run downloads the Windows server (~1 GB).
pause
exit /b 0

:failed
echo.
echo Build failed. Read the error above.
pause
exit /b 1
