@echo off
setlocal
cd /d "%~dp0"
echo Web2Sheet Intelligence Studio ^| Setup
echo Only the first installation may need internet to install Python and dependencies.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup_web2sheet.ps1"
set "RESULT=%ERRORLEVEL%"
if not "%RESULT%"=="0" (
  echo Setup did not complete. Read the message above.
  pause
)
exit /b %RESULT%
