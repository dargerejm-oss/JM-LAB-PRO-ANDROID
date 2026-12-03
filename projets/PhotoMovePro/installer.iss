; Installateur de PHOTO MOVE PRO (Inno Setup) - par JM.DARGERE
#define AppName "PHOTO MOVE PRO"
#define AppVer GetEnv("PMP_VERSION")
[Setup]
AppId={{7B1E6C52-5A0D-4C1F-9B7E-0A1B2C3D4E5F}
AppName={#AppName}
AppVersion={#AppVer}
AppPublisher=JM.DARGERE
DefaultDirName={autopf}\PHOTO MOVE PRO
DefaultGroupName=PHOTO MOVE PRO
PrivilegesRequired=lowest
OutputDir=..\..\dist
OutputBaseFilename=PhotoMovePro_Installation
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\PhotoMovePro.exe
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
Source: "..\..\dist\PhotoMovePro\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "PHOTO_MOVE_PRO_mode_emploi.pdf"; DestDir: "{app}"; Flags: ignoreversion
Source: "PHOTO_MOVE_PRO_user_guide.pdf"; DestDir: "{app}"; Flags: ignoreversion
[Icons]
Name: "{autoprograms}\PHOTO MOVE PRO"; Filename: "{app}\PhotoMovePro.exe"; IconFilename: "{app}\PhotoMovePro.exe"
Name: "{autoprograms}\PHOTO MOVE PRO - Mode d'emploi"; Filename: "{app}\PHOTO_MOVE_PRO_mode_emploi.pdf"
Name: "{autodesktop}\PHOTO MOVE PRO"; Filename: "{app}\PhotoMovePro.exe"; Tasks: desktopicon
[Run]
Filename: "{app}\PhotoMovePro.exe"; Description: "Lancer PHOTO MOVE PRO / Start PHOTO MOVE PRO"; Flags: nowait postinstall skipifsilent
