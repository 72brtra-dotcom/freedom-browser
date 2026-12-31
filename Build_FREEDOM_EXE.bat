@echo off
setlocal
cd /d "%~dp0"

REM Avoid inherited hash enforcement and discard possibly incomplete cached downloads.
set PIP_REQUIRE_HASHES=
set PIP_NO_CACHE_DIR=1
set PIP_DISABLE_PIP_VERSION_CHECK=1

echo Building FREEDOM for Windows...
echo.
echo [1/3] Installing required packages with clean downloads...
py -m pip install --no-cache-dir --retries 20 --timeout 180 -r requirements.txt
if errorlevel 1 goto failed_pip

echo.
echo [2/3] Creating FREEDOM.exe (onedir build - required for the embedded web engine)...
if exist dist\FREEDOM rmdir /s /q dist\FREEDOM
py -m PyInstaller --noconfirm --clean --onedir --windowed --name FREEDOM --icon freedom.ico --add-data "freedom.ico;." --collect-all PySide6 main.py
if errorlevel 1 goto failed_build
if not exist dist\FREEDOM\FREEDOM.exe goto failed_build

echo.
echo [3/3] Building the Windows installer (FREEDOM_Setup.exe)...
set ISCC="%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist %ISCC% set ISCC="%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not exist %ISCC% goto no_inno

%ISCC% installer.iss
if errorlevel 1 goto failed_installer

echo.
echo =====================================================================
echo SUCCESS
echo   App files:     dist\FREEDOM\FREEDOM.exe  (can be run directly)
echo   Installer:     installer_output\FREEDOM_Setup.exe
echo =====================================================================
pause
exit /b 0

:no_inno
echo.
echo =====================================================================
echo The app was built successfully: dist\FREEDOM\FREEDOM.exe
echo.
echo The installer (FREEDOM_Setup.exe) was NOT created because Inno Setup 6
echo is not installed on this PC. Install it (free) from:
echo     https://jrsoftware.org/isdl.php
echo then run this file again to also produce FREEDOM_Setup.exe.
echo =====================================================================
pause
exit /b 0

:failed_pip
echo.
echo Build did not complete: package installation failed.
echo If your internet disconnects, run this file again; completed
echo packages will not need to be downloaded again.
pause
exit /b 1

:failed_build
echo.
echo Build did not complete: PyInstaller step failed.
echo Scroll up to see the actual error printed above.
pause
exit /b 1

:failed_installer
echo.
echo FREEDOM.exe was built successfully in dist\FREEDOM\, but creating
echo FREEDOM_Setup.exe failed. Scroll up to see the Inno Setup error.
pause
exit /b 1
