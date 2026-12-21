@echo off
rem Build DeceiveIncServer.exe (single file, no console window)
cd /d %~dp0
python -m pip install --upgrade pyinstaller
python -m PyInstaller --onefile --windowed --name DeceiveIncServer deceive-windows.py
echo.
echo Done: dist\DeceiveIncServer.exe
echo Share that one file. First run downloads the server (~1 GB).
pause
