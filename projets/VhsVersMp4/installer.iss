; Installateur de VHS VERS MP4 (Inno Setup) - par JM.DARGERE
#define AppName "VHS VERS MP4"
#define AppVer GetEnv("VVM_VERSION")
[Setup]
AppId={{8D1B4E27-52C9-4F36-B0A8-6E7F31C2D954}
AppName={#AppName}
AppVersion={#AppVer}
AppPublisher=JM.DARGERE
DefaultDirName={autopf}\VHS VERS MP4
DefaultGroupName=VHS VERS MP4
PrivilegesRequired=lowest
OutputDir=..\..\dist
OutputBaseFilename=VhsVersMp4_Installation
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\VhsVersMp4.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
DisableProgramGroupPage=yes
[Languages]
Name: "french"; MessagesFile: "compiler:Languages\French.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"
[Tasks]
Name: "desktopicon"; Description: "Creer un raccourci sur le Bureau / Create a Desktop shortcut"; Flags: checkedonce
[Files]
Source: "..\..\dist\VhsVersMp4\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "VHS_VERS_MP4_mode_emploi.pdf"; DestDir: "{app}"; Flags: ignoreversion
[Icons]
Name: "{autoprograms}\VHS VERS MP4"; Filename: "{app}\VhsVersMp4.exe"; IconFilename: "{app}\VhsVersMp4.exe"
Name: "{autoprograms}\VHS VERS MP4 - Mode d'emploi"; Filename: "{app}\VHS_VERS_MP4_mode_emploi.pdf"
Name: "{autodesktop}\VHS VERS MP4"; Filename: "{app}\VhsVersMp4.exe"; Tasks: desktopicon
[Run]
Filename: "{app}\VhsVersMp4.exe"; Description: "Lancer VHS VERS MP4 / Start VHS VERS MP4"; Flags: nowait postinstall skipifsilent
