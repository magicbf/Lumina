@echo off
rem Build the one-folder Lumina app: dist\Lumina\Lumina.exe + its DLLs.
setlocal
cd /d "%~dp0"
if not defined LUMINA_DIST set "LUMINA_DIST=dist"

tasklist /fi "imagename eq Lumina.exe" 2>nul | find /i "Lumina.exe" >nul
if not errorlevel 1 (
  echo Lumina.exe is running - close it before building.
  exit /b 1
)

echo [1/3] Rendering the icon...
python tools\make_icon.py || goto :error

rem Optional image-format plugins are imported by name at runtime, so
rem PyInstaller can only find them if we ask - and only if they are installed.
set "EXTRA="
python -c "import pillow_heif" 2>nul
if not errorlevel 1 set "EXTRA=%EXTRA% --collect-all pillow_heif"
python -c "import pillow_jxl" 2>nul
if not errorlevel 1 set "EXTRA=%EXTRA% --collect-all pillow_jxl"
python -c "import rawpy" 2>nul
if not errorlevel 1 set "EXTRA=%EXTRA% --collect-all rawpy"

echo [2/3] Packaging with PyInstaller...
python -m PyInstaller %EXTRA% ^
  --noconfirm --clean --onedir --windowed ^
  --name Lumina ^
  --icon "%~dp0assets\lumina.ico" ^
  --add-data "%~dp0assets\lumina-logo.png;assets" ^
  --version-file "%~dp0build\version_info.txt" ^
  --distpath "%LUMINA_DIST%" ^
  --workpath "build\pyinstaller" ^
  --specpath "build" ^
  --exclude-module tkinter ^
  --exclude-module unittest ^
  --exclude-module pydoc ^
  --exclude-module scipy ^
  --log-level WARN ^
  main.py || goto :error

rem Trim what a QPainter-only app never loads: the software OpenGL fallback
rem (20 MB) and Qt's translation files.
del /q "%LUMINA_DIST%\Lumina\_internal\PyQt6\Qt6\bin\opengl32sw.dll" 2>nul

echo [3/3] Building Explorer thumbnails...
python tools\make_thumbnail_provider.py "%LUMINA_DIST%\Lumina" || goto :error
echo.
echo   %LUMINA_DIST%\Lumina\Lumina.exe
echo.
goto :eof

:error
echo.
echo Build failed.
exit /b 1
