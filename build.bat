@echo off
REM ============================================================
REM  Elite Dangerous Engineer Pin Planner - Windows build script
REM
REM  Packages app.py (+ its bundled data/*.json files) into a
REM  single standalone ElitePinsPlanner.exe using PyInstaller.
REM  You do NOT need this to just run the app - "python app.py"
REM  works fine on its own. This is only for producing a .exe you
REM  can hand to someone (or run) without a Python install.
REM
REM  Usage: double-click this file, or run it from a command
REM  prompt in this folder.
REM ============================================================

setlocal enabledelayedexpansion
cd /d "%~dp0"

echo ============================================
echo  Elite Dangerous Engineer Pin Planner
echo  Windows executable build
echo ============================================
echo.

where python >nul 2>&1
if errorlevel 1 (
    echo ERROR: "python" was not found on PATH.
    echo Install Python 3 from https://www.python.org/downloads/ ^(check
    echo "Add python.exe to PATH" during setup^) and run this again.
    exit /b 1
)

echo Checking for PyInstaller...
python -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
    echo PyInstaller not found - installing it now...
    python -m pip install --upgrade pyinstaller
    if errorlevel 1 (
        echo.
        echo ERROR: failed to install PyInstaller. Check your internet
        echo connection / pip setup and try again.
        exit /b 1
    )
) else (
    echo PyInstaller is already installed.
)

echo.
echo Cleaning up any previous build output...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
if exist ElitePinsPlanner.spec del /q ElitePinsPlanner.spec

echo.
echo Building ElitePinsPlanner.exe ...
echo (this can take a minute or two the first time)
echo.

python -m PyInstaller --noconfirm --onefile --windowed ^
    --name ElitePinsPlanner ^
    --add-data "data;data" ^
    app.py

if errorlevel 1 (
    echo.
    echo ============================================
    echo  Build FAILED - see the errors above.
    echo ============================================
    exit /b 1
)

echo.
echo ============================================
echo  Build succeeded!
echo  Your executable is at: dist\ElitePinsPlanner.exe
echo.
echo  Your plan is still saved to
echo  %%LOCALAPPDATA%%\elitepins\wishlist.json regardless of where
echo  you move or run the .exe from.
echo ============================================

endlocal
