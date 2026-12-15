@echo off
rem Build dist\Lumina-Setup.exe: the branded installer with the app packed inside.
setlocal
cd /d "%~dp0"
if not defined LUMINA_DIST set "LUMINA_DIST=dist"
for %%D in ("%LUMINA_DIST%") do set "LUMINA_DIST=%%~fD"

call "%~dp0build_exe.bat" || exit /b 1

echo [A] Packing the app into the installer payload...
python tools\make_payload.py || goto :error

echo [B] Building Lumina-Setup.exe...
python -m PyInstaller ^
  --noconfirm --onefile --windowed ^
  --name Lumina-Setup ^
  --icon "%~dp0assets\lumina.ico" ^
  --add-data "%~dp0assets\lumina-logo.png;assets" ^
  --version-file "%~dp0build\setup_version_info.txt" ^
  --add-data "%LUMINA_DIST%\payload.zip;." ^
  --distpath "%LUMINA_DIST%" ^
  --workpath "build\pyinstaller-setup" ^
  --specpath "build" ^
  --exclude-module tkinter ^
  --exclude-module unittest ^
  --exclude-module pydoc ^
  --exclude-module PIL ^
  --exclude-module numpy ^
  --log-level WARN ^
  setup_main.py || goto :error

echo.
echo   %LUMINA_DIST%\Lumina-Setup.exe
echo.
goto :eof

:error
echo.
echo Build failed.
exit /b 1
