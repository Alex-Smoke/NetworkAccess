[Setup]
AppId=NetworkAccess
AppName=NetworkAccess
AppVersion=0.5
AppPublisher=NetworkAccess
DefaultDirName={autopf}\NetworkAccess
DefaultGroupName=NetworkAccess
OutputDir=installer
OutputBaseFilename=NetworkAccess_Setup_v0.5
SetupIconFile=assets\networkaccess.ico
UninstallDisplayIcon={app}\NetworkAccess.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"

[Files]
Source: "dist\NetworkAccess\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autodesktop}\NetworkAccess"; Filename: "{app}\NetworkAccess.exe"
Name: "{group}\NetworkAccess"; Filename: "{app}\NetworkAccess.exe"
Name: "{group}\Удалить NetworkAccess"; Filename: "{uninstallexe}"

[Run]
Filename: "{app}\NetworkAccess.exe"; Description: "Запустить NetworkAccess"; Flags: shellexec nowait postinstall skipifsilent

