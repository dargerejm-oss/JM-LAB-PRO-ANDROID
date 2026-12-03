; Installateur de LIVRE ANNEE PRO (Inno Setup) - par JM.DARGERE
#define AppName "LIVRE ANNEE PRO"
#define AppVer GetEnv("LAP_VERSION")
[Setup]
AppId={{3C9A2F10-7E44-4B8D-A1C6-5D2E8F90B731}
AppName={#AppName}
AppVersion={#AppVer}
AppPublisher=JM.DARGERE
DefaultDirName={autopf}\LIVRE ANNEE PRO
DefaultGroupName=LIVRE ANNEE PRO
PrivilegesRequired=lowest
OutputDir=..\..\dist
OutputBaseFilename=LivreAnneePro_Installation
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\LivreAnneePro.exe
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
Source: "..\..\dist\LivreAnneePro\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "LIVRE_ANNEE_PRO_mode_emploi.pdf"; DestDir: "{app}"; Flags: ignoreversion
[Icons]
Name: "{autoprograms}\LIVRE ANNEE PRO"; Filename: "{app}\LivreAnneePro.exe"; IconFilename: "{app}\LivreAnneePro.exe"
Name: "{autoprograms}\LIVRE ANNEE PRO - Mode d'emploi"; Filename: "{app}\LIVRE_ANNEE_PRO_mode_emploi.pdf"
Name: "{autodesktop}\LIVRE ANNEE PRO"; Filename: "{app}\LivreAnneePro.exe"; Tasks: desktopicon
[Run]
Filename: "{app}\LivreAnneePro.exe"; Description: "Lancer LIVRE ANNEE PRO / Start LIVRE ANNEE PRO"; Flags: nowait postinstall skipifsilent
