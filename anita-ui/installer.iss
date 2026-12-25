#ifndef AppVersion
  #define AppVersion "2.9.0"
#endif

[Setup]
AppId={{8D6E4A72-5E1B-4C93-9B11-A7E5F4C2D900}
AppName=Anita VPN
AppVersion={#AppVersion}
AppPublisher=Anita VPN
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
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "dist\AnitaVPN\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Anita VPN"; Filename: "{app}\AnitaVPN.exe"
Name: "{autodesktop}\Anita VPN"; Filename: "{app}\AnitaVPN.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\AnitaVPN.exe"; Description: "{cm:LaunchProgram,Anita VPN}"; Flags: nowait postinstall skipifsilent runascurrentuser
