@echo off
echo ========================================
echo  OpenOSC Image Converter v1.0 - Build
echo ========================================
echo.

python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python is not in PATH. Install Python 3.8+ from python.org
    pause
    exit /b 1
)

echo Installing dependencies...
pip install -r requirements.txt pyinstaller
if errorlevel 1 (
    echo ERROR: pip install failed
    pause
    exit /b 1
)

echo.
echo Building single-file executable...
pyinstaller --noconfirm --onefile --windowed --name "OpenOSC Image Converter" image_converter.py

if exist "dist\OpenOSC Image Converter.exe" (
    echo.
    echo SUCCESS: dist\OpenOSC Image Converter.exe
) else (
    echo.
    echo Build may have failed – check the output above.
)

echo.
pause
