; Bootstrap installer: compile with Inno Setup 6 on Windows.
; The installed app and its private DB live separately in the user's profile.
[Setup]
AppName=Web2Sheet Intelligence Studio
AppVersion=3.5.0-beta
AppPublisher=Web2Sheet
DefaultDirName={localappdata}\Web2Sheet Studio
CreateAppDir=no
Uninstallable=no
PrivilegesRequired=lowest
OutputDir=dist
OutputBaseFilename=Web2Sheet_Setup
SetupIconFile=app\studio.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
DisableWelcomePage=no
VersionInfoVersion=3.5.0.0

[Files]
Source: "app\*"; DestDir: "{tmp}\Web2SheetInstall\app"; Flags: recursesubdirs createallsubdirs deleteafterinstall; Excludes: "__pycache__\*,*.pyc,*.sqlite,*.dpapi,*.key,.venv\*"
Source: "extractor_extension\*"; DestDir: "{tmp}\Web2SheetInstall\extractor_extension"; Flags: recursesubdirs createallsubdirs deleteafterinstall; Excludes: "tests\*"
Source: "install_studio.py"; DestDir: "{tmp}\Web2SheetInstall"; Flags: deleteafterinstall
Source: "setup_web2sheet.ps1"; DestDir: "{tmp}\Web2SheetInstall"; Flags: deleteafterinstall

[Code]
procedure CurStepChanged(CurStep: TSetupStep);
var ResultCode: Integer;
begin
  if CurStep = ssPostInstall then
  begin
    if not Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
        '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{tmp}\Web2SheetInstall\setup_web2sheet.ps1') + '"',
        ExpandConstant('{tmp}\Web2SheetInstall'), SW_SHOWNORMAL, ewWaitUntilTerminated, ResultCode) then
      RaiseException('Web2Sheet setup could not be started.');
    if ResultCode <> 0 then
      RaiseException('Web2Sheet setup did not complete. See the prerequisite message; no personal data is reset.');
  end;
end;
