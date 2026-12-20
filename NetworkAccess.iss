[Setup]
AppId=NetworkAccess
AppName=NetworkAccess
AppVersion=0.6
AppPublisher=NetworkAccess
DefaultDirName={autopf}\NetworkAccess
DefaultGroupName=NetworkAccess
OutputDir=installer-v0.6
OutputBaseFilename=NetworkAccess_Setup_v0.6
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
Source: "dist-v0.6\NetworkAccess\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autodesktop}\NetworkAccess"; Filename: "{app}\NetworkAccess.exe"
Name: "{group}\NetworkAccess"; Filename: "{app}\NetworkAccess.exe"
Name: "{group}\Удалить NetworkAccess"; Filename: "{uninstallexe}"

[Run]
Filename: "{app}\NetworkAccess.exe"; Description: "Запустить NetworkAccess"; Flags: shellexec nowait postinstall skipifsilent

