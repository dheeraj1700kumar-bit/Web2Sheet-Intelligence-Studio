@echo off
setlocal
cd /d "%~dp0"
set "ISCC="
for /f "delims=" %%I in ('where ISCC.exe 2^>nul') do if not defined ISCC set "ISCC=%%I"
if not defined ISCC if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not defined ISCC (
  echo Install Inno Setup from https://jrsoftware.org/isdl.php first.
  echo Then reopen this builder. No files have been changed.
  pause
  exit /b 1
)
"%ISCC%" "%~dp0Web2Sheet_Setup.iss"
if errorlevel 1 (
  echo Build failed. Review the compiler messages.
  pause
  exit /b 1
)
echo Created dist\Web2Sheet_Setup.exe
echo Test on a clean Windows computer before distribution.
explorer.exe "%~dp0dist"
pause
