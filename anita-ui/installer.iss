#ifndef AppVersion
  #define AppVersion "3.1.0"
#endif

[Setup]
AppId={{8D6E4A72-5E1B-4C93-9B11-A7E5F4C2D900}
AppName=Anita VPN
AppVersion={#AppVersion}
AppPublisher=Anita VPN
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DefaultDirName={autopf}\AnitaVPN
DefaultGroupName=Anita VPN
OutputDir=release
OutputBaseFilename=AnitaVPN_Setup_v{#AppVersion}
SetupIconFile=assets\app.ico
Compression=lzma2/normal
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=admin
CloseApplications=force
CloseApplicationsFilter=*.exe,*.dll
RestartApplications=no
UsePreviousAppDir=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "dist\AnitaVPN\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Anita VPN"; Filename: "{app}\AnitaVPN.exe"
Name: "{autodesktop}\Anita VPN"; Filename: "{app}\AnitaVPN.exe"; Tasks: desktopicon

[UninstallRun]
Filename: "taskkill.exe"; Parameters: "/F /IM AnitaVPN.exe"; Flags: runhidden; RunOnceId: "KillAnitaVPN"
Filename: "taskkill.exe"; Parameters: "/F /IM xray.exe"; Flags: runhidden; RunOnceId: "KillXray"
Filename: "taskkill.exe"; Parameters: "/F /IM sing-box.exe"; Flags: runhidden; RunOnceId: "KillSingbox"
Filename: "taskkill.exe"; Parameters: "/F /IM PattN.exe"; Flags: runhidden; RunOnceId: "KillPattN"
Filename: "taskkill.exe"; Parameters: "/F /IM aether.exe"; Flags: runhidden; RunOnceId: "KillAether"
Filename: "taskkill.exe"; Parameters: "/F /IM mihomo.exe"; Flags: runhidden; RunOnceId: "KillMihomo"
Filename: "reg.exe"; Parameters: "add ""HKCU\Software\Microsoft\Windows\CurrentVersion\Internet Settings"" /v ProxyEnable /t REG_DWORD /d 0 /f"; Flags: runhidden; RunOnceId: "DisableProxy"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\patten"

[Run]
Filename: "{app}\AnitaVPN.exe"; Description: "{cm:LaunchProgram,Anita VPN}"; Flags: nowait postinstall skipifsilent

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
begin
  Exec('taskkill.exe', '/F /IM AnitaVPN.exe', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Exec('taskkill.exe', '/F /IM xray.exe', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Exec('taskkill.exe', '/F /IM sing-box.exe', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Exec('taskkill.exe', '/F /IM PattN.exe', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Exec('taskkill.exe', '/F /IM aether.exe', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Exec('taskkill.exe', '/F /IM mihomo.exe', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Sleep(600);
  Result := '';
end;
