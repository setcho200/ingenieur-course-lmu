; Installeur Windows de l'ingénieur de course IA (fabriqué par Inno Setup sur GitHub).
; Installe dans le dossier de l'utilisateur : aucun droit administrateur demandé.

#ifndef MyVersion
  #define MyVersion "0.2"
#endif

[Setup]
AppId={{6E2C4B1A-6A55-4C1E-9B7E-2B9F3E1D7A42}
AppName=Ingénieur de course IA
AppVersion={#MyVersion}
AppPublisher=setcho200
DefaultDirName={localappdata}\Programs\IngenieurCourseIA
DefaultGroupName=Ingénieur de course IA
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=IngenieurCourseIA-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName=Ingénieur de course IA

[Languages]
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"

[Tasks]
Name: "bureau"; Description: "Créer un raccourci sur le Bureau"; GroupDescription: "Raccourcis :"

[Files]
Source: "..\dist\IngenieurCourseIA\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Ingénieur de course IA"; Filename: "{app}\IngenieurCourseIA.exe"
Name: "{autodesktop}\Ingénieur de course IA"; Filename: "{app}\IngenieurCourseIA.exe"; Tasks: bureau

[Run]
Filename: "{app}\IngenieurCourseIA.exe"; Description: "Lancer l'ingénieur de course IA"; Flags: nowait postinstall skipifsilent
